#!/usr/bin/env python3
"""Analyze LSM6DSOX freshness age and status/value consistency.

This is independent of plot_vibing0.py and status_quality_report.py. Source CSV
files are read-only. Expected columns:

    sensor, status_hex, temperature_C, gx, gy, gz, ax, ay, az

Examples:
    python3 freshness_deep_analysis.py
    python3 freshness_deep_analysis.py --all
    python3 freshness_deep_analysis.py vibing-10.csv
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
import numpy as np


CHANNELS = ("temperature", "gyroscope", "accelerometer")
CHANNEL_LABELS = {
    "temperature": "Temperature",
    "gyroscope": "Gyroscope",
    "accelerometer": "Accelerometer",
}
CHANNEL_BITS = {
    "temperature": 0x04,
    "gyroscope": 0x02,
    "accelerometer": 0x01,
}
STATUS_VALUES = (0x00, 0x02, 0x03, 0x04, 0x06, 0x07)
STATUS_COLORS = ("#9e9e9e", "#1f77b4", "#17becf", "#ff7f0e", "#9467bd", "#2ca02c")


@dataclass
class Record:
    sensor: int
    status: int
    temperature: float
    gyro: tuple[float, float, float]
    accel: tuple[float, float, float]

    def value(self, channel: str) -> tuple[float, ...]:
        if channel == "temperature":
            return (self.temperature,)
        if channel == "gyroscope":
            return self.gyro
        return self.accel


@dataclass
class ChannelStats:
    ages: list[int] = field(default_factory=list)
    intervals: list[int] = field(default_factory=list)
    stale_comparisons: int = 0
    changed_without_fresh: int = 0
    fresh_comparisons: int = 0
    unchanged_with_fresh: int = 0


@dataclass
class Analysis:
    file_names: list[str]
    mean_age: np.ndarray
    max_age: np.ndarray
    stats: dict[tuple[int, str], ChannelStats]
    transitions: Counter[tuple[int, int]]
    valid_records: int
    rejected_rows: int
    empty_files: list[str]


def natural_key(path: Path) -> list[object]:
    return [
        int(part) if part.isdigit() else part.lower()
        for part in re.split(r"(\d+)", path.name)
    ]


def discover_csv_files(folder: Path) -> list[Path]:
    return sorted(
        (
            path
            for path in folder.glob("*.csv")
            if not path.name.endswith("_quality_summary.csv")
            and path.name != "all_files_quality_summary.csv"
        ),
        key=natural_key,
    )


def read_records(path: Path) -> tuple[list[Record], int]:
    records: list[Record] = []
    rejected = 0
    with path.open("r", newline="", encoding="utf-8-sig") as source:
        for row in csv.reader(source, skipinitialspace=True):
            if not row or all(not field.strip() for field in row):
                continue
            if len(row) != 9:
                rejected += 1
                continue
            try:
                sensor = int(row[0])
                status = int(row[1], 16)
                values = [float(field) for field in row[2:]]
            except ValueError:
                rejected += 1
                continue
            if sensor not in (1, 2, 3, 4) or not all(np.isfinite(values)):
                rejected += 1
                continue
            records.append(
                Record(
                    sensor=sensor,
                    status=status,
                    temperature=values[0],
                    gyro=tuple(values[1:4]),
                    accel=tuple(values[4:7]),
                )
            )
    return records, rejected


def values_changed(current: tuple[float, ...], previous: tuple[float, ...]) -> bool:
    """Compare the rounded values exactly as they are stored in the CSV."""
    return current != previous


def analyze_files(paths: list[Path]) -> Analysis:
    row_keys = [
        (sensor, channel)
        for sensor in range(1, 5)
        for channel in CHANNELS
    ]
    stats = {key: ChannelStats() for key in row_keys}
    mean_age = np.full((len(row_keys), len(paths)), np.nan)
    max_age = np.full((len(row_keys), len(paths)), np.nan)
    transitions: Counter[tuple[int, int]] = Counter()
    valid_records = 0
    rejected_rows = 0
    empty_files: list[str] = []

    for file_index, path in enumerate(paths):
        records, rejected = read_records(path)
        valid_records += len(records)
        rejected_rows += rejected
        if not records:
            empty_files.append(path.name)
            continue

        # File boundaries reset all temporal state deliberately.
        age: dict[tuple[int, str], int | None] = {
            key: None for key in row_keys
        }
        last_fresh_sample: dict[tuple[int, str], int | None] = {
            key: None for key in row_keys
        }
        previous_value: dict[tuple[int, str], tuple[float, ...] | None] = {
            key: None for key in row_keys
        }
        previous_status: dict[int, int | None] = {
            sensor: None for sensor in range(1, 5)
        }
        sensor_sample = {sensor: 0 for sensor in range(1, 5)}
        file_ages: dict[tuple[int, str], list[int]] = defaultdict(list)

        for record in records:
            sensor = record.sensor
            sample_index = sensor_sample[sensor]
            sensor_sample[sensor] += 1

            prior_status = previous_status[sensor]
            if prior_status is not None:
                transitions[(prior_status, record.status)] += 1
            previous_status[sensor] = record.status

            for channel in CHANNELS:
                key = (sensor, channel)
                fresh = bool(record.status & CHANNEL_BITS[channel])
                current_value = record.value(channel)
                prior_value = previous_value[key]

                if fresh:
                    age[key] = 0
                    if last_fresh_sample[key] is not None:
                        stats[key].intervals.append(
                            sample_index - last_fresh_sample[key]
                        )
                    last_fresh_sample[key] = sample_index
                elif age[key] is not None:
                    age[key] += 1

                if age[key] is not None:
                    stats[key].ages.append(age[key])
                    file_ages[key].append(age[key])

                if prior_value is not None:
                    changed = values_changed(current_value, prior_value)
                    if fresh:
                        stats[key].fresh_comparisons += 1
                        if not changed:
                            stats[key].unchanged_with_fresh += 1
                    else:
                        stats[key].stale_comparisons += 1
                        if changed:
                            stats[key].changed_without_fresh += 1

                previous_value[key] = current_value

        for row_index, key in enumerate(row_keys):
            if file_ages[key]:
                mean_age[row_index, file_index] = np.mean(file_ages[key])
                max_age[row_index, file_index] = np.max(file_ages[key])

    return Analysis(
        file_names=[path.name for path in paths],
        mean_age=mean_age,
        max_age=max_age,
        stats=stats,
        transitions=transitions,
        valid_records=valid_records,
        rejected_rows=rejected_rows,
        empty_files=empty_files,
    )


def selected_ticks(file_names: list[str], maximum: int = 10) -> tuple[np.ndarray, list[str]]:
    if not file_names:
        return np.array([], dtype=int), []
    positions = np.linspace(
        0, len(file_names) - 1, min(maximum, len(file_names)), dtype=int
    )
    return positions, [Path(file_names[index]).stem for index in positions]


def plot_freshness_age(
    analysis: Analysis,
    output: Path,
    title_prefix: str,
) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(20, 11), constrained_layout=True)
    labels = [
        f"S{sensor} {CHANNEL_LABELS[channel]}"
        for sensor in range(1, 5)
        for channel in CHANNELS
    ]
    finite_max = analysis.max_age[np.isfinite(analysis.max_age)]
    color_max = max(3.0, float(np.percentile(finite_max, 99))) if finite_max.size else 3.0

    for axis, matrix, heading in (
        (axes[0], analysis.mean_age, "Mean age of the last fresh value"),
        (axes[1], analysis.max_age, "Maximum age of the last fresh value"),
    ):
        image = axis.imshow(
            matrix,
            aspect="auto",
            interpolation="nearest",
            cmap="magma",
            vmin=0,
            vmax=color_max,
        )
        image.cmap.set_bad("#eeeeee")
        axis.set_title(f"{heading} (sensor-local samples)")
        axis.set_yticks(range(len(labels)), labels)
        positions, names = selected_ticks(analysis.file_names)
        axis.set_xticks(positions, names, rotation=25, ha="right")
        axis.set_xlabel("CSV file in natural numeric order")
        fig.colorbar(image, ax=axis, label="Samples since last fresh flag")

    fig.suptitle(
        f"{title_prefix} — freshness age by sensor and channel\n"
        "Age 0 = fresh now; age N = N sensor samples since the last fresh flag",
        fontsize=16,
    )
    fig.savefig(output, dpi=160, bbox_inches="tight")
    plt.close(fig)


def percentage(numerator: int, denominator: int) -> float:
    return 100.0 * numerator / denominator if denominator else np.nan


def plot_update_consistency(
    analysis: Analysis,
    output: Path,
    title_prefix: str,
) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(18, 12), constrained_layout=True)

    # Update intervals, aggregated across sensors.
    interval_ax = axes[0, 0]
    max_interval = 10
    for channel, color in zip(CHANNELS, ("#ef6c00", "#1565c0", "#00897b")):
        intervals = [
            interval
            for sensor in range(1, 5)
            for interval in analysis.stats[(sensor, channel)].intervals
        ]
        if not intervals:
            continue
        counts = Counter(min(interval, max_interval) for interval in intervals)
        x = np.arange(1, max_interval + 1)
        y = np.array([counts[value] for value in x], dtype=float)
        y = 100.0 * y / y.sum()
        interval_ax.plot(
            x,
            y,
            marker="o",
            linewidth=1.5,
            markersize=4,
            color=color,
            label=CHANNEL_LABELS[channel],
        )
    interval_ax.set(
        title="Intervals between fresh flags",
        xlabel="Sensor-local samples between updates (10 = 10+)",
        ylabel="Share of update intervals (%)",
        xticks=np.arange(1, max_interval + 1),
    )
    interval_ax.grid(alpha=0.25)
    interval_ax.legend()

    # Heatmap: value changed although its freshness bit was zero.
    changed_ax = axes[0, 1]
    changed_matrix = np.array(
        [
            [
                percentage(
                    analysis.stats[(sensor, channel)].changed_without_fresh,
                    analysis.stats[(sensor, channel)].stale_comparisons,
                )
                for channel in CHANNELS
            ]
            for sensor in range(1, 5)
        ]
    )
    changed_image = changed_ax.imshow(
        changed_matrix, cmap="Reds", vmin=0, vmax=max(1.0, np.nanmax(changed_matrix))
    )
    changed_ax.set_title("Value changed while freshness bit = 0")
    changed_ax.set_xticks(
        range(3), [CHANNEL_LABELS[channel] for channel in CHANNELS]
    )
    changed_ax.set_yticks(range(4), [f"Sensor {sensor}" for sensor in range(1, 5)])
    for row in range(4):
        for column in range(3):
            value = changed_matrix[row, column]
            changed_ax.text(
                column,
                row,
                "n/a" if np.isnan(value) else f"{value:.2f}%",
                ha="center",
                va="center",
            )
    fig.colorbar(changed_image, ax=changed_ax, label="% of non-fresh comparisons")

    # Heatmap: fresh flag set, rounded value remained identical.
    same_ax = axes[1, 0]
    same_matrix = np.array(
        [
            [
                percentage(
                    analysis.stats[(sensor, channel)].unchanged_with_fresh,
                    analysis.stats[(sensor, channel)].fresh_comparisons,
                )
                for channel in CHANNELS
            ]
            for sensor in range(1, 5)
        ]
    )
    same_image = same_ax.imshow(same_matrix, cmap="Blues", vmin=0, vmax=100)
    same_ax.set_title("Fresh flag = 1 but rounded value is unchanged")
    same_ax.set_xticks(
        range(3), [CHANNEL_LABELS[channel] for channel in CHANNELS]
    )
    same_ax.set_yticks(range(4), [f"Sensor {sensor}" for sensor in range(1, 5)])
    for row in range(4):
        for column in range(3):
            value = same_matrix[row, column]
            same_ax.text(
                column,
                row,
                "n/a" if np.isnan(value) else f"{value:.1f}%",
                ha="center",
                va="center",
                color="white" if np.isfinite(value) and value > 50 else "black",
            )
    fig.colorbar(same_image, ax=same_ax, label="% of fresh comparisons")

    # Status transition matrix.
    transition_ax = axes[1, 1]
    transition_matrix = np.zeros((len(STATUS_VALUES), len(STATUS_VALUES)))
    for row, previous in enumerate(STATUS_VALUES):
        row_total = sum(
            analysis.transitions[(previous, current)] for current in STATUS_VALUES
        )
        for column, current in enumerate(STATUS_VALUES):
            transition_matrix[row, column] = percentage(
                analysis.transitions[(previous, current)], row_total
            )
    transition_image = transition_ax.imshow(
        transition_matrix, cmap="YlGnBu", vmin=0, vmax=100
    )
    labels = [f"{status:02X}" for status in STATUS_VALUES]
    transition_ax.set_title("Next-status probability")
    transition_ax.set_xticks(range(len(labels)), labels)
    transition_ax.set_yticks(range(len(labels)), labels)
    transition_ax.set_xlabel("Current status")
    transition_ax.set_ylabel("Previous status")
    for row in range(len(labels)):
        for column in range(len(labels)):
            value = transition_matrix[row, column]
            transition_ax.text(
                column,
                row,
                "–" if np.isnan(value) else f"{value:.1f}",
                ha="center",
                va="center",
                fontsize=8,
                color="white" if np.isfinite(value) and value > 45 else "black",
            )
    fig.colorbar(transition_image, ax=transition_ax, label="Probability (%)")

    fig.suptitle(
        f"{title_prefix} — update intervals and status/value consistency\n"
        "Identical fresh values may be valid because CSV values are rounded",
        fontsize=16,
    )
    fig.savefig(output, dpi=160, bbox_inches="tight")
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
        "--all",
        action="store_true",
        help="analyze all source CSVs in the input file's folder",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=script_dir,
        help="output directory (default: script directory)",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    source = args.csv_file.resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.all:
        folder = source if source.is_dir() else source.parent
        paths = discover_csv_files(folder)
        prefix = "all_files"
        title = f"{folder.name}: {len(paths)} CSV files"
    else:
        paths = [source]
        prefix = source.stem
        title = source.name

    if not paths:
        raise SystemExit("No source CSV files found")

    analysis = analyze_files(paths)
    age_output = output_dir / f"{prefix}_freshness_age.png"
    consistency_output = output_dir / f"{prefix}_update_consistency.png"
    plot_freshness_age(analysis, age_output, title)
    plot_update_consistency(analysis, consistency_output, title)

    print(f"Source files (read only): {len(paths)}")
    print(f"Valid records: {analysis.valid_records}")
    print(f"Rejected rows: {analysis.rejected_rows}")
    print(f"Empty/no-valid-data files: {len(analysis.empty_files)}")
    print(f"Freshness age:      {age_output}")
    print(f"Update consistency: {consistency_output}")


if __name__ == "__main__":
    main()
