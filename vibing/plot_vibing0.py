#!/usr/bin/env python3
"""Plot the four LSM6DSOX sensors recorded in vibing-0.csv.

CSV columns:
    sensor, status_hex, temperature_C, gx, gy, gz, ax, ay, az

STATUS_REG bits:
    bit 0 (0x01): XLDA - new accelerometer data
    bit 1 (0x02): GDA  - new gyroscope data
    bit 2 (0x04): TDA  - new temperature data
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


COLUMNS = ("sensor", "status", "temperature", "ax", "ay", "az", "gx", "gy", "gz")


def read_csv(path: Path) -> tuple[dict[int, np.ndarray], list[tuple[int, str]]]:
    """Read valid nine-column records and report malformed rows."""
    records: dict[int, list[list[float]]] = {sensor: [] for sensor in range(1, 5)}
    rejected: list[tuple[int, str]] = []

    with path.open(newline="", encoding="utf-8-sig") as csv_file:
        for line_number, row in enumerate(csv.reader(csv_file, skipinitialspace=True), 1):
            if not row or all(not field.strip() for field in row):
                continue
            if len(row) != len(COLUMNS):
                rejected.append((line_number, f"expected 9 columns, found {len(row)}"))
                continue
            try:
                sensor = int(row[0])
                status = int(row[1], 16)
                values = [float(field) for field in row[2:]]
            except ValueError as error:
                rejected.append((line_number, str(error)))
                continue
            if sensor not in records:
                rejected.append((line_number, f"sensor {sensor} is outside 1..4"))
                continue
            records[sensor].append([float(status), *values])

    arrays = {
        sensor: np.asarray(rows, dtype=float).reshape((-1, 8))
        for sensor, rows in records.items()
    }
    return arrays, rejected


def interpolate_negative_temperature(temperature: np.ndarray) -> np.ndarray:
    """Replace negative temperature samples by linear interpolation per sensor."""
    result = temperature.astype(float, copy=True)
    invalid = result < 0
    valid = ~invalid & np.isfinite(result)
    if invalid.any() and valid.any():
        indices = np.arange(result.size)
        # np.interp uses the closest valid endpoint before/after the valid range.
        result[invalid] = np.interp(indices[invalid], indices[valid], result[valid])
    elif invalid.any():
        result[invalid] = np.nan
    return result


def describe_status(status: int) -> str:
    flags = []
    if status & 0x04:
        flags.append("temperature")
    if status & 0x02:
        flags.append("gyroscope")
    if status & 0x01:
        flags.append("accelerometer")
    return " + ".join(flags) if flags else "no new data"


def print_summary(
    source: Path,
    sensors: dict[int, np.ndarray],
    rejected: list[tuple[int, str]],
) -> None:
    print(f"Source: {source}")
    print(f"Valid records: {sum(len(data) for data in sensors.values())}")
    print(f"Rejected rows: {len(rejected)}")
    for line_number, reason in rejected[:10]:
        print(f"  line {line_number}: {reason}")

    all_statuses: Counter[int] = Counter()
    for sensor, data in sensors.items():
        statuses = data[:, 0].astype(int)
        temperatures = data[:, 1]
        all_statuses.update(statuses)
        print(
            f"Sensor {sensor}: {len(data)} records; "
            f"{np.count_nonzero(temperatures < 0)} negative temperature sample(s)"
        )

    print("Status counts:")
    for status, count in sorted(all_statuses.items()):
        print(f"  {status:02X}: {count:4d}  ({describe_status(status)})")


def make_plot(sensors: dict[int, np.ndarray], output: Path, source_name: str) -> None:
    fig, axes = plt.subplots(4, 4, figsize=(22, 14), constrained_layout=True)
    colors = ("tab:blue", "tab:orange", "tab:green")

    for sensor, row_axes in zip(range(1, 5), axes):
        data = sensors[sensor]
        sample = np.arange(len(data))
        status = data[:, 0].astype(int)
        raw_temperature = data[:, 1]
        temperature = interpolate_negative_temperature(raw_temperature)
        gyroscope = data[:, 2:5]
        acceleration = data[:, 5:8]

        status_ax, temperature_ax, acceleration_ax, gyroscope_ax = row_axes

        status_ax.step(sample, status, where="mid", color="black", linewidth=0.8)
        status_ax.scatter(sample[status == 7], status[status == 7], s=7, color="tab:green")
        status_ax.set_yticks(range(8), [f"{value:02X}" for value in range(8)])
        status_ax.set_ylim(-0.5, 7.5)
        status_ax.set_ylabel(f"Sensor {sensor}")
        status_ax.grid(alpha=0.25)

        temperature_ax.plot(sample, temperature, color="tab:red", linewidth=1.1, label="interpolated")
        invalid_temperature = raw_temperature < 0
        if invalid_temperature.any():
            valid_temperature = temperature[np.isfinite(temperature)]
            marker_level = (
                valid_temperature.min()
                if valid_temperature.size
                else 0.0
            )
            temperature_ax.scatter(
                sample[invalid_temperature],
                np.full(np.count_nonzero(invalid_temperature), marker_level),
                marker="x",
                s=28,
                color="black",
                label="interpolated position (raw < 0 °C)",
                zorder=3,
            )
        temperature_ax.grid(alpha=0.25)

        for axis_index, (label, color) in enumerate(zip(("X", "Y", "Z"), colors)):
            acceleration_ax.plot(
                sample, acceleration[:, axis_index], color=color, linewidth=0.9, label=label
            )
            gyroscope_ax.plot(
                sample, gyroscope[:, axis_index], color=color, linewidth=0.9, label=label
            )
        acceleration_ax.grid(alpha=0.25)
        gyroscope_ax.grid(alpha=0.25)

        if sensor == 1:
            status_ax.set_title("STATUS_REG (hex); green = 07")
            temperature_ax.set_title("Temperature (°C)")
            acceleration_ax.set_title("Linear acceleration (g)")
            gyroscope_ax.set_title("Angular velocity (°/s)")
            temperature_ax.legend(fontsize=8)
            acceleration_ax.legend(ncol=3, fontsize=8)
            gyroscope_ax.legend(ncol=3, fontsize=8)

        for axis in row_axes:
            axis.set_xlabel("Sample number for this sensor")

    fig.suptitle(
        f"{source_name}: LSM6DSOX measurements by sensor\n"
        "Negative temperatures are interpolated; black crosses mark their sample positions",
        fontsize=15,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=160)
    plt.close(fig)


def parse_args() -> argparse.Namespace:
    script_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "csv_file",
        nargs="?",
        type=Path,
        default=script_dir / "vibing-0.csv",
        help="input CSV (default: vibing-0.csv next to this script)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=script_dir / "vibing-0_plot.png",
        help="output PNG path",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    sensors, rejected = read_csv(args.csv_file)
    print_summary(args.csv_file, sensors, rejected)
    make_plot(sensors, args.output, args.csv_file.name)
    print(f"Plot written to: {args.output}")


if __name__ == "__main__":
    main()
