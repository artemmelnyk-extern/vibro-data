#!/usr/bin/env python3
"""Create a STATUS_REG data-freshness report for vibing-0.csv.

The input CSV is read-only. By default, the script writes a PNG dashboard,
a metrics CSV, and a Markdown report next to this script.

Expected columns:
    sensor, status_hex, temperature_C, gx, gy, gz, ax, ay, az
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.patches import Patch
import numpy as np


STATUS_INFO = {
    0x00: ("No new data", "#9e9e9e"),
    0x02: ("Gyroscope", "#1f77b4"),
    0x03: ("Gyroscope + accelerometer", "#17becf"),
    0x04: ("Temperature", "#ff7f0e"),
    0x06: ("Temperature + gyroscope", "#9467bd"),
    0x07: ("All three", "#2ca02c"),
}
KNOWN_STATUS = tuple(STATUS_INFO)
EXPECTED_COLUMNS = 9


@dataclass
class Record:
    line_number: int
    sensor: int
    status: int
    temperature: float
    gx: float
    gy: float
    gz: float
    ax: float
    ay: float
    az: float

    @property
    def values(self) -> tuple[float, ...]:
        return (
            self.temperature,
            self.gx,
            self.gy,
            self.gz,
            self.ax,
            self.ay,
            self.az,
        )


@dataclass
class SensorMetrics:
    sensor: str
    records: int
    acc_fresh: int
    gyro_fresh: int
    temp_fresh: int
    fully_fresh: int
    no_new_data: int
    longest_no_new_run: int
    consecutive_duplicates: int
    negative_temperatures: int

    def percent(self, value: int) -> float:
        return 100.0 * value / self.records if self.records else 0.0


@dataclass
class FileResult:
    path: Path
    records: int
    rejected: list[tuple[int, str]]
    metrics: list[SensorMetrics]
    overall: SensorMetrics
    status_counts: Counter[int]


def read_records(path: Path) -> tuple[list[Record], list[tuple[int, str]]]:
    records: list[Record] = []
    rejected: list[tuple[int, str]] = []

    with path.open("r", newline="", encoding="utf-8-sig") as source:
        for line_number, row in enumerate(csv.reader(source, skipinitialspace=True), 1):
            if not row or all(not value.strip() for value in row):
                continue
            if len(row) != EXPECTED_COLUMNS:
                rejected.append(
                    (line_number, f"expected {EXPECTED_COLUMNS} columns, found {len(row)}")
                )
                continue
            try:
                sensor = int(row[0])
                status = int(row[1], 16)
                numeric = [float(value) for value in row[2:]]
            except ValueError as error:
                rejected.append((line_number, str(error)))
                continue
            if sensor not in (1, 2, 3, 4):
                rejected.append((line_number, f"sensor {sensor} is outside 1..4"))
                continue
            if not all(np.isfinite(numeric)):
                rejected.append((line_number, "contains NaN or infinite numeric data"))
                continue
            records.append(Record(line_number, sensor, status, *numeric))

    return records, rejected


def longest_run(values: list[int], target: int) -> int:
    longest = current = 0
    for value in values:
        current = current + 1 if value == target else 0
        longest = max(longest, current)
    return longest


def calculate_metrics(records: list[Record]) -> tuple[list[SensorMetrics], SensorMetrics]:
    per_sensor: list[SensorMetrics] = []

    for sensor in range(1, 5):
        rows = [record for record in records if record.sensor == sensor]
        statuses = [record.status for record in rows]
        duplicates = sum(
            current.values == previous.values
            for previous, current in zip(rows, rows[1:])
        )
        per_sensor.append(
            SensorMetrics(
                sensor=str(sensor),
                records=len(rows),
                acc_fresh=sum(bool(status & 0x01) for status in statuses),
                gyro_fresh=sum(bool(status & 0x02) for status in statuses),
                temp_fresh=sum(bool(status & 0x04) for status in statuses),
                fully_fresh=sum(status == 0x07 for status in statuses),
                no_new_data=sum(status == 0x00 for status in statuses),
                longest_no_new_run=longest_run(statuses, 0x00),
                consecutive_duplicates=duplicates,
                negative_temperatures=sum(record.temperature < 0 for record in rows),
            )
        )

    statuses = [record.status for record in records]
    all_duplicates = sum(metric.consecutive_duplicates for metric in per_sensor)
    overall = SensorMetrics(
        sensor="Overall",
        records=len(records),
        acc_fresh=sum(bool(status & 0x01) for status in statuses),
        gyro_fresh=sum(bool(status & 0x02) for status in statuses),
        temp_fresh=sum(bool(status & 0x04) for status in statuses),
        fully_fresh=sum(status == 0x07 for status in statuses),
        no_new_data=sum(status == 0x00 for status in statuses),
        longest_no_new_run=max(
            (metric.longest_no_new_run for metric in per_sensor), default=0
        ),
        consecutive_duplicates=all_duplicates,
        negative_temperatures=sum(record.temperature < 0 for record in records),
    )
    return per_sensor, overall


def combine_metrics(metrics: list[SensorMetrics], label: str) -> SensorMetrics:
    """Combine independent files/sensors without counting across-file duplicates."""
    return SensorMetrics(
        sensor=label,
        records=sum(metric.records for metric in metrics),
        acc_fresh=sum(metric.acc_fresh for metric in metrics),
        gyro_fresh=sum(metric.gyro_fresh for metric in metrics),
        temp_fresh=sum(metric.temp_fresh for metric in metrics),
        fully_fresh=sum(metric.fully_fresh for metric in metrics),
        no_new_data=sum(metric.no_new_data for metric in metrics),
        longest_no_new_run=max(
            (metric.longest_no_new_run for metric in metrics), default=0
        ),
        consecutive_duplicates=sum(
            metric.consecutive_duplicates for metric in metrics
        ),
        negative_temperatures=sum(
            metric.negative_temperatures for metric in metrics
        ),
    )


def natural_sort_key(path: Path) -> list[object]:
    return [
        int(part) if part.isdigit() else part.lower()
        for part in re.split(r"(\d+)", path.name)
    ]


def discover_csv_files(folder: Path) -> list[Path]:
    """Find source CSVs while excluding files generated by this script."""
    return sorted(
        (
            path
            for path in folder.glob("*.csv")
            if not path.name.endswith("_quality_summary.csv")
            and path.name != "all_files_quality_summary.csv"
        ),
        key=natural_sort_key,
    )


def analyze_file(path: Path) -> FileResult:
    records, rejected = read_records(path)
    metrics, overall = calculate_metrics(records)
    return FileResult(
        path=path,
        records=len(records),
        rejected=rejected,
        metrics=metrics,
        overall=overall,
        status_counts=Counter(record.status for record in records),
    )


def write_summary_csv(
    path: Path,
    metrics: list[SensorMetrics],
    overall: SensorMetrics,
    rejected_count: int,
) -> None:
    fieldnames = [
        "sensor",
        "records",
        "accelerometer_fresh_count",
        "accelerometer_fresh_percent",
        "gyroscope_fresh_count",
        "gyroscope_fresh_percent",
        "temperature_fresh_count",
        "temperature_fresh_percent",
        "fully_fresh_07_count",
        "fully_fresh_07_percent",
        "no_new_data_00_count",
        "no_new_data_00_percent",
        "longest_00_run",
        "consecutive_duplicate_count",
        "consecutive_duplicate_percent",
        "negative_temperature_count",
        "rejected_input_rows",
    ]
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        for metric in [*metrics, overall]:
            possible_duplicates = max(metric.records - 1, 0)
            duplicate_percent = (
                100.0 * metric.consecutive_duplicates / possible_duplicates
                if possible_duplicates
                else 0.0
            )
            writer.writerow(
                {
                    "sensor": metric.sensor,
                    "records": metric.records,
                    "accelerometer_fresh_count": metric.acc_fresh,
                    "accelerometer_fresh_percent": f"{metric.percent(metric.acc_fresh):.2f}",
                    "gyroscope_fresh_count": metric.gyro_fresh,
                    "gyroscope_fresh_percent": f"{metric.percent(metric.gyro_fresh):.2f}",
                    "temperature_fresh_count": metric.temp_fresh,
                    "temperature_fresh_percent": f"{metric.percent(metric.temp_fresh):.2f}",
                    "fully_fresh_07_count": metric.fully_fresh,
                    "fully_fresh_07_percent": f"{metric.percent(metric.fully_fresh):.2f}",
                    "no_new_data_00_count": metric.no_new_data,
                    "no_new_data_00_percent": f"{metric.percent(metric.no_new_data):.2f}",
                    "longest_00_run": metric.longest_no_new_run,
                    "consecutive_duplicate_count": metric.consecutive_duplicates,
                    "consecutive_duplicate_percent": f"{duplicate_percent:.2f}",
                    "negative_temperature_count": metric.negative_temperatures,
                    "rejected_input_rows": rejected_count if metric.sensor == "Overall" else "",
                }
            )


def metrics_row(
    file_name: str,
    metric: SensorMetrics,
    rejected_count: int | str,
) -> dict[str, object]:
    possible_duplicates = max(metric.records - 1, 0)
    duplicate_percent = (
        100.0 * metric.consecutive_duplicates / possible_duplicates
        if possible_duplicates
        else 0.0
    )
    return {
        "file": file_name,
        "sensor": metric.sensor,
        "records": metric.records,
        "accelerometer_fresh_count": metric.acc_fresh,
        "accelerometer_fresh_percent": f"{metric.percent(metric.acc_fresh):.2f}",
        "gyroscope_fresh_count": metric.gyro_fresh,
        "gyroscope_fresh_percent": f"{metric.percent(metric.gyro_fresh):.2f}",
        "temperature_fresh_count": metric.temp_fresh,
        "temperature_fresh_percent": f"{metric.percent(metric.temp_fresh):.2f}",
        "fully_fresh_07_count": metric.fully_fresh,
        "fully_fresh_07_percent": f"{metric.percent(metric.fully_fresh):.2f}",
        "no_new_data_00_count": metric.no_new_data,
        "no_new_data_00_percent": f"{metric.percent(metric.no_new_data):.2f}",
        "longest_00_run": metric.longest_no_new_run,
        "consecutive_duplicate_count": metric.consecutive_duplicates,
        "consecutive_duplicate_percent": f"{duplicate_percent:.2f}",
        "negative_temperature_count": metric.negative_temperatures,
        "rejected_input_rows": rejected_count,
    }


def write_all_summary_csv(
    path: Path,
    results: list[FileResult],
    combined_sensors: list[SensorMetrics],
    combined_overall: SensorMetrics,
) -> None:
    fieldnames = [
        "file",
        "sensor",
        "records",
        "accelerometer_fresh_count",
        "accelerometer_fresh_percent",
        "gyroscope_fresh_count",
        "gyroscope_fresh_percent",
        "temperature_fresh_count",
        "temperature_fresh_percent",
        "fully_fresh_07_count",
        "fully_fresh_07_percent",
        "no_new_data_00_count",
        "no_new_data_00_percent",
        "longest_00_run",
        "consecutive_duplicate_count",
        "consecutive_duplicate_percent",
        "negative_temperature_count",
        "rejected_input_rows",
    ]
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        for result in results:
            for metric in [*result.metrics, result.overall]:
                rejected = len(result.rejected) if metric.sensor == "Overall" else ""
                writer.writerow(metrics_row(result.path.name, metric, rejected))
        for metric in [*combined_sensors, combined_overall]:
            rejected = (
                sum(len(result.rejected) for result in results)
                if metric.sensor == "Overall"
                else ""
            )
            writer.writerow(metrics_row("ALL FILES", metric, rejected))


def write_markdown_report(
    path: Path,
    source: Path,
    records: list[Record],
    rejected: list[tuple[int, str]],
    metrics: list[SensorMetrics],
    overall: SensorMetrics,
) -> None:
    status_counts = Counter(record.status for record in records)
    lines = [
        f"# Data-quality report: {source.name}",
        "",
        "Status represents data freshness at the instant `STATUS_REG` was read. "
        "A `00` record is stale/not-new, but is not automatically a sensor failure.",
        "",
        "## Overall indicators",
        "",
        f"- Valid records: {overall.records}",
        f"- Rejected input rows: {len(rejected)}",
        f"- Accelerometer fresh: {overall.percent(overall.acc_fresh):.1f}%",
        f"- Gyroscope fresh: {overall.percent(overall.gyro_fresh):.1f}%",
        f"- Temperature fresh: {overall.percent(overall.temp_fresh):.1f}%",
        f"- Fully fresh (`07`): {overall.percent(overall.fully_fresh):.1f}%",
        f"- No new data (`00`): {overall.percent(overall.no_new_data):.1f}%",
        f"- Negative temperatures: {overall.negative_temperatures}",
        "",
        "## Per-sensor freshness",
        "",
        "| Sensor | Records | Acc. fresh | Gyro fresh | Temp. fresh | `07` | `00` | Longest `00` run |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for metric in metrics:
        lines.append(
            f"| {metric.sensor} | {metric.records} | "
            f"{metric.percent(metric.acc_fresh):.1f}% | "
            f"{metric.percent(metric.gyro_fresh):.1f}% | "
            f"{metric.percent(metric.temp_fresh):.1f}% | "
            f"{metric.percent(metric.fully_fresh):.1f}% | "
            f"{metric.percent(metric.no_new_data):.1f}% | "
            f"{metric.longest_no_new_run} |"
        )
    lines.extend(["", "## Status counts", ""])
    for status, count in sorted(status_counts.items()):
        label = STATUS_INFO.get(status, ("Unknown/reserved", ""))[0]
        lines.append(f"- `{status:02X}` — {label}: {count}")
    if rejected:
        lines.extend(["", "## Rejected rows", ""])
        for line_number, reason in rejected:
            lines.append(f"- Line {line_number}: {reason}")
    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "The acquisition loop may be reading faster than the configured sensor "
            "output-data rates. The freshness percentages should therefore be compared "
            "with the configured accelerometer, gyroscope, temperature, and logger rates "
            "before assigning a pass/fail grade.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def write_all_markdown_report(
    path: Path,
    folder: Path,
    results: list[FileResult],
    combined_sensors: list[SensorMetrics],
    combined_overall: SensorMetrics,
) -> None:
    rejected_total = sum(len(result.rejected) for result in results)
    empty_files = [result.path.name for result in results if result.records == 0]
    lines = [
        f"# Combined data-quality report: {folder}",
        "",
        "Status represents data freshness when `STATUS_REG` was read. "
        "A `00` record is stale/not-new, not automatically a sensor failure.",
        "",
        "## Overall indicators",
        "",
        f"- CSV files scanned: {len(results)}",
        f"- Files containing valid records: {sum(result.records > 0 for result in results)}",
        f"- Empty/no-valid-data files: {len(empty_files)}",
        f"- Valid records: {combined_overall.records}",
        f"- Rejected input rows: {rejected_total}",
        f"- Accelerometer fresh: {combined_overall.percent(combined_overall.acc_fresh):.1f}%",
        f"- Gyroscope fresh: {combined_overall.percent(combined_overall.gyro_fresh):.1f}%",
        f"- Temperature fresh: {combined_overall.percent(combined_overall.temp_fresh):.1f}%",
        f"- Fully fresh (`07`): {combined_overall.percent(combined_overall.fully_fresh):.1f}%",
        f"- No new data (`00`): {combined_overall.percent(combined_overall.no_new_data):.1f}%",
        f"- Negative temperatures: {combined_overall.negative_temperatures}",
        "",
        "## Combined per-sensor freshness",
        "",
        "| Sensor | Records | Acc. fresh | Gyro fresh | Temp. fresh | `07` | `00` | Longest `00` run |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for metric in combined_sensors:
        lines.append(
            f"| {metric.sensor} | {metric.records} | "
            f"{metric.percent(metric.acc_fresh):.1f}% | "
            f"{metric.percent(metric.gyro_fresh):.1f}% | "
            f"{metric.percent(metric.temp_fresh):.1f}% | "
            f"{metric.percent(metric.fully_fresh):.1f}% | "
            f"{metric.percent(metric.no_new_data):.1f}% | "
            f"{metric.longest_no_new_run} |"
        )

    if empty_files:
        lines.extend(["", "## Empty/no-valid-data files", ""])
        lines.extend(f"- `{name}`" for name in empty_files)

    lines.extend(
        [
            "",
            "## Per-file indicators",
            "",
            "| File | Records | Rejected | Acc. fresh | Gyro fresh | Temp. fresh | `07` | `00` | Negative temp. |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for result in results:
        metric = result.overall
        lines.append(
            f"| {result.path.name} | {metric.records} | {len(result.rejected)} | "
            f"{metric.percent(metric.acc_fresh):.1f}% | "
            f"{metric.percent(metric.gyro_fresh):.1f}% | "
            f"{metric.percent(metric.temp_fresh):.1f}% | "
            f"{metric.percent(metric.fully_fresh):.1f}% | "
            f"{metric.percent(metric.no_new_data):.1f}% | "
            f"{metric.negative_temperatures} |"
        )
    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "Freshness should be compared with the configured sensor output-data "
            "rates and logger polling rate before assigning a pass/fail grade.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def draw_all_dashboard(
    path: Path,
    folder: Path,
    results: list[FileResult],
    combined_sensors: list[SensorMetrics],
    combined_overall: SensorMetrics,
) -> None:
    fig = plt.figure(figsize=(20, 14), constrained_layout=True)
    grid = fig.add_gridspec(
        4, 2, height_ratios=(0.65, 2.25, 2.1, 1.8), width_ratios=(1, 1)
    )
    rejected_total = sum(len(result.rejected) for result in results)
    empty_count = sum(result.records == 0 for result in results)

    kpi_ax = fig.add_subplot(grid[0, :])
    kpi_ax.axis("off")
    kpis = [
        ("CSV files", f"{len(results)}", "#1565c0"),
        ("Valid records", f"{combined_overall.records:,}", "#00695c"),
        ("Empty files", f"{empty_count}", "#c62828"),
        ("Fully fresh 07", f"{combined_overall.percent(combined_overall.fully_fresh):.1f}%", "#2e7d32"),
        ("No new data 00", f"{combined_overall.percent(combined_overall.no_new_data):.1f}%", "#616161"),
        ("Rejected rows", f"{rejected_total:,}", "#ef6c00"),
    ]
    for index, (label, value, color) in enumerate(kpis):
        kpi_ax.text(
            (index + 0.5) / len(kpis),
            0.52,
            f"{value}\n{label}",
            ha="center",
            va="center",
            fontsize=13,
            color="white",
            transform=kpi_ax.transAxes,
            bbox={"boxstyle": "round,pad=0.65", "facecolor": color, "edgecolor": "none"},
        )

    # Per-file freshness trends
    trend_ax = fig.add_subplot(grid[1, :])
    x = np.arange(len(results))
    series = [
        ("Accelerometer", [r.overall.percent(r.overall.acc_fresh) for r in results], "#0097a7"),
        ("Gyroscope", [r.overall.percent(r.overall.gyro_fresh) for r in results], "#1565c0"),
        ("Temperature", [r.overall.percent(r.overall.temp_fresh) for r in results], "#ef6c00"),
        ("All fresh 07", [r.overall.percent(r.overall.fully_fresh) for r in results], "#2e7d32"),
        ("No new 00", [r.overall.percent(r.overall.no_new_data) for r in results], "#616161"),
    ]
    for label, values, color in series:
        trend_ax.plot(x, values, color=color, linewidth=0.8, alpha=0.9, label=label)
    trend_ax.set(
        title="Freshness trend across files (natural numeric order)",
        xlabel="File sequence",
        ylabel="Records (%)",
        ylim=(0, 100),
    )
    trend_ax.grid(alpha=0.25)
    trend_ax.legend(ncol=5, loc="upper center")
    if results:
        tick_positions = np.linspace(0, len(results) - 1, min(10, len(results)), dtype=int)
        trend_ax.set_xticks(
            tick_positions,
            [results[index].path.stem for index in tick_positions],
            rotation=25,
            ha="right",
        )

    # Aggregate status distribution by sensor
    status_ax = fig.add_subplot(grid[2, 0])
    sensor_x = np.arange(1, 5)
    bottoms = np.zeros(4)
    sensor_status_counts = [Counter() for _ in range(4)]
    for result in results:
        for sensor_index, metric in enumerate(result.metrics):
            # Reconstruct known counts from per-file source status counters is not
            # sensor-specific, so read sensor statuses once for this aggregate view.
            if metric.records:
                file_records, _ = read_records(result.path)
                for record in file_records:
                    sensor_status_counts[record.sensor - 1][record.status] += 1
                break
    for status in KNOWN_STATUS:
        percentages = np.array(
            [
                100.0 * counts[status] / max(sum(counts.values()), 1)
                for counts in sensor_status_counts
            ]
        )
        label, color = STATUS_INFO[status]
        status_ax.bar(
            sensor_x,
            percentages,
            bottom=bottoms,
            color=color,
            label=f"{status:02X}: {label}",
        )
        bottoms += percentages
    status_ax.set(
        title="Combined STATUS_REG composition by sensor",
        xlabel="Sensor",
        ylabel="Share of records (%)",
        xticks=sensor_x,
        ylim=(0, 100),
    )
    status_ax.grid(axis="y", alpha=0.25)
    status_ax.legend(fontsize=8, loc="center left", bbox_to_anchor=(1.01, 0.5))

    # Aggregate sensor freshness heatmap
    fresh_ax = fig.add_subplot(grid[2, 1])
    heatmap = np.array(
        [
            [
                metric.percent(metric.acc_fresh),
                metric.percent(metric.gyro_fresh),
                metric.percent(metric.temp_fresh),
                metric.percent(metric.fully_fresh),
                metric.percent(metric.no_new_data),
            ]
            for metric in combined_sensors
        ]
    )
    image = fresh_ax.imshow(heatmap, cmap="YlGnBu", vmin=0, vmax=100, aspect="auto")
    fresh_ax.set_title("Combined per-sensor freshness (%)")
    fresh_ax.set_xticks(
        range(5),
        ["Accel. fresh", "Gyro fresh", "Temp. fresh", "All fresh 07", "No new 00"],
        rotation=20,
        ha="right",
    )
    fresh_ax.set_yticks(range(4), ["Sensor 1", "Sensor 2", "Sensor 3", "Sensor 4"])
    for row in range(4):
        for column in range(5):
            value = heatmap[row, column]
            fresh_ax.text(
                column,
                row,
                f"{value:.1f}%",
                ha="center",
                va="center",
                color="white" if value > 45 else "black",
            )
    fig.colorbar(image, ax=fresh_ax, label="Percent")

    # Per-file integrity trends
    integrity_ax = fig.add_subplot(grid[3, 0])
    record_counts = [result.records for result in results]
    rejected_counts = [len(result.rejected) for result in results]
    integrity_ax.plot(x, record_counts, color="#1565c0", linewidth=0.9, label="Valid records")
    integrity_ax.set(
        title="File completeness",
        xlabel="File sequence",
        ylabel="Valid records",
    )
    integrity_ax.grid(alpha=0.25)
    rejected_ax = integrity_ax.twinx()
    rejected_ax.plot(x, rejected_counts, color="#c62828", linewidth=0.7, label="Rejected rows")
    rejected_ax.set_ylabel("Rejected rows")
    lines_1, labels_1 = integrity_ax.get_legend_handles_labels()
    lines_2, labels_2 = rejected_ax.get_legend_handles_labels()
    integrity_ax.legend(lines_1 + lines_2, labels_1 + labels_2, loc="best")

    notes_ax = fig.add_subplot(grid[3, 1])
    notes_ax.axis("off")
    nonempty = [result for result in results if result.records]
    worst = sorted(
        nonempty,
        key=lambda result: result.overall.percent(result.overall.no_new_data),
        reverse=True,
    )[:5]
    worst_text = "\n".join(
        f"  {result.path.name}: {result.overall.percent(result.overall.no_new_data):.1f}%"
        for result in worst
    )
    notes = (
        "Interpretation\n"
        "• STATUS_REG indicates freshness, not physical accuracy.\n"
        "• 00 can occur when the logger polls faster than sensor ODR.\n"
        "• Empty and malformed files are retained as integrity findings.\n"
        "• See the combined CSV for every file and sensor.\n\n"
        "Highest 00 shares\n"
        f"{worst_text if worst_text else '  No valid files'}"
    )
    notes_ax.text(
        0.02,
        0.98,
        notes,
        va="top",
        fontsize=11,
        linespacing=1.35,
        bbox={"boxstyle": "round,pad=0.7", "facecolor": "#f5f5f5", "edgecolor": "#bdbdbd"},
    )

    fig.suptitle(
        f"{folder.name} — combined LSM6DSOX STATUS_REG quality report",
        fontsize=17,
    )
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def draw_dashboard(
    path: Path,
    source: Path,
    records: list[Record],
    rejected: list[tuple[int, str]],
    metrics: list[SensorMetrics],
    overall: SensorMetrics,
) -> None:
    fig = plt.figure(figsize=(19, 13), constrained_layout=True)
    grid = fig.add_gridspec(
        4, 2, height_ratios=(0.65, 2.2, 2.0, 1.7), width_ratios=(1, 1)
    )

    # KPI cards
    kpi_ax = fig.add_subplot(grid[0, :])
    kpi_ax.axis("off")
    kpis = [
        ("Valid records", f"{overall.records}", "#1565c0"),
        ("Rejected rows", f"{len(rejected)}", "#c62828"),
        ("Fully fresh 07", f"{overall.percent(overall.fully_fresh):.1f}%", "#2e7d32"),
        ("No new data 00", f"{overall.percent(overall.no_new_data):.1f}%", "#616161"),
        ("Negative temp.", f"{overall.negative_temperatures}", "#ef6c00"),
        ("Longest 00 run", f"{overall.longest_no_new_run}", "#6a1b9a"),
    ]
    for index, (label, value, color) in enumerate(kpis):
        x = (index + 0.5) / len(kpis)
        kpi_ax.text(
            x,
            0.52,
            f"{value}\n{label}",
            ha="center",
            va="center",
            fontsize=13,
            color="white",
            transform=kpi_ax.transAxes,
            bbox={"boxstyle": "round,pad=0.65", "facecolor": color, "edgecolor": "none"},
        )

    # 100% stacked status distribution
    status_ax = fig.add_subplot(grid[1, 0])
    sensors = np.arange(1, 5)
    bottoms = np.zeros(4)
    per_sensor_records = {
        sensor: [record for record in records if record.sensor == sensor]
        for sensor in range(1, 5)
    }
    for status in KNOWN_STATUS:
        percentages = np.array(
            [
                100.0
                * sum(record.status == status for record in per_sensor_records[sensor])
                / max(len(per_sensor_records[sensor]), 1)
                for sensor in range(1, 5)
            ]
        )
        label, color = STATUS_INFO[status]
        status_ax.bar(
            sensors,
            percentages,
            bottom=bottoms,
            color=color,
            label=f"{status:02X}: {label}",
        )
        bottoms += percentages
    status_ax.set(
        title="STATUS_REG composition by sensor",
        xlabel="Sensor",
        ylabel="Share of records (%)",
        xticks=sensors,
        ylim=(0, 100),
    )
    status_ax.grid(axis="y", alpha=0.25)
    status_ax.legend(fontsize=8, loc="center left", bbox_to_anchor=(1.01, 0.5))

    # Freshness heatmap
    fresh_ax = fig.add_subplot(grid[1, 1])
    heatmap = np.array(
        [
            [
                metric.percent(metric.acc_fresh),
                metric.percent(metric.gyro_fresh),
                metric.percent(metric.temp_fresh),
                metric.percent(metric.fully_fresh),
                metric.percent(metric.no_new_data),
            ]
            for metric in metrics
        ]
    )
    image = fresh_ax.imshow(heatmap, cmap="YlGnBu", vmin=0, vmax=100, aspect="auto")
    fresh_ax.set_title("Freshness indicators (%)")
    fresh_ax.set_xticks(
        range(5),
        ["Accel. fresh", "Gyro fresh", "Temp. fresh", "All fresh 07", "No new 00"],
        rotation=20,
        ha="right",
    )
    fresh_ax.set_yticks(range(4), ["Sensor 1", "Sensor 2", "Sensor 3", "Sensor 4"])
    for row in range(4):
        for column in range(5):
            fresh_ax.text(
                column,
                row,
                f"{heatmap[row, column]:.1f}%",
                ha="center",
                va="center",
                color="white" if heatmap[row, column] > 45 else "black",
                fontsize=10,
            )
    fig.colorbar(image, ax=fresh_ax, label="Percent")

    # Dense status timeline using each sensor's own sample sequence
    timeline_ax = fig.add_subplot(grid[2, :])
    max_samples = max((len(rows) for rows in per_sensor_records.values()), default=0)
    timeline = np.full((4, max_samples), np.nan)
    for sensor in range(1, 5):
        timeline[sensor - 1, : len(per_sensor_records[sensor])] = [
            record.status for record in per_sensor_records[sensor]
        ]
    status_cmap = ListedColormap(
        [
            STATUS_INFO[0x00][1],
            "#d32f2f",  # 01 unexpected in this file
            STATUS_INFO[0x02][1],
            STATUS_INFO[0x03][1],
            STATUS_INFO[0x04][1],
            "#d32f2f",  # 05 unexpected in this file
            STATUS_INFO[0x06][1],
            STATUS_INFO[0x07][1],
        ]
    )
    status_cmap.set_bad("#ffffff")
    norm = BoundaryNorm(np.arange(-0.5, 8.5, 1), status_cmap.N)
    timeline_ax.imshow(timeline, cmap=status_cmap, norm=norm, aspect="auto", interpolation="nearest")
    timeline_ax.set(
        title="Status timeline (per-sensor sample order)",
        xlabel="Sample number for each sensor",
        ylabel="Sensor",
    )
    timeline_ax.set_yticks(range(4), ["1", "2", "3", "4"])
    timeline_ax.legend(
        handles=[
            Patch(facecolor=color, label=f"{status:02X}: {label}")
            for status, (label, color) in STATUS_INFO.items()
        ],
        ncol=3,
        fontsize=8,
        loc="upper center",
        bbox_to_anchor=(0.5, -0.18),
    )

    # Staleness/repetition
    stale_ax = fig.add_subplot(grid[3, 0])
    x = np.arange(4)
    no_new = [metric.percent(metric.no_new_data) for metric in metrics]
    duplicate = [
        100.0 * metric.consecutive_duplicates / max(metric.records - 1, 1)
        for metric in metrics
    ]
    width = 0.36
    stale_ax.bar(x - width / 2, no_new, width, label="Status 00", color="#757575")
    stale_ax.bar(
        x + width / 2,
        duplicate,
        width,
        label="Consecutive identical values",
        color="#5c6bc0",
    )
    stale_ax.set(
        title="Stale and repeated data indicators",
        xlabel="Sensor",
        ylabel="Share (%)",
        xticks=x,
        xticklabels=["1", "2", "3", "4"],
        ylim=(0, max(55, max(no_new + duplicate, default=0) + 5)),
    )
    stale_ax.grid(axis="y", alpha=0.25)
    stale_ax.legend()

    # Integrity and interpretation notes
    notes_ax = fig.add_subplot(grid[3, 1])
    notes_ax.axis("off")
    status_counts = Counter(record.status for record in records)
    unexpected = sum(
        count for status, count in status_counts.items() if status not in STATUS_INFO
    )
    notes = [
        "Integrity checks",
        f"• Valid nine-column records: {len(records)}",
        f"• Malformed/rejected rows: {len(rejected)}",
        f"• Negative temperatures: {overall.negative_temperatures}",
        f"• Unknown/reserved statuses: {unexpected}",
        "",
        "Interpretation",
        "• STATUS_REG measures freshness, not physical accuracy.",
        "• 00 means values were not new at read time.",
        "• Frequent 00 can occur when logging is faster than sensor ODR.",
        "• Compare these rates with the configured ODR before pass/fail.",
    ]
    notes_ax.text(
        0.02,
        0.98,
        "\n".join(notes),
        va="top",
        ha="left",
        fontsize=11,
        linespacing=1.35,
        bbox={"boxstyle": "round,pad=0.7", "facecolor": "#f5f5f5", "edgecolor": "#bdbdbd"},
    )

    fig.suptitle(
        f"{source.name} — LSM6DSOX STATUS_REG data-quality dashboard",
        fontsize=17,
    )
    fig.savefig(path, dpi=160, bbox_inches="tight")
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
        "--output-dir",
        type=Path,
        default=script_dir,
        help="directory for generated files (default: script directory)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="analyze every source CSV in the input file's folder",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    source = args.csv_file.resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.all:
        folder = source if source.is_dir() else source.parent
        sources = discover_csv_files(folder)
        if not sources:
            raise SystemExit(f"No source CSV files found in {folder}")

        results = [analyze_file(path) for path in sources]
        combined_sensors = [
            combine_metrics(
                [result.metrics[sensor - 1] for result in results],
                str(sensor),
            )
            for sensor in range(1, 5)
        ]
        combined_overall = combine_metrics(
            [result.overall for result in results], "Overall"
        )

        dashboard_path = output_dir / "all_files_quality_dashboard.png"
        summary_path = output_dir / "all_files_quality_summary.csv"
        report_path = output_dir / "all_files_quality_report.md"

        draw_all_dashboard(
            dashboard_path,
            folder,
            results,
            combined_sensors,
            combined_overall,
        )
        write_all_summary_csv(
            summary_path,
            results,
            combined_sensors,
            combined_overall,
        )
        write_all_markdown_report(
            report_path,
            folder,
            results,
            combined_sensors,
            combined_overall,
        )

        print(f"Input folder (read only): {folder}")
        print(
            f"CSV files: {len(results)}; valid records: "
            f"{combined_overall.records}; rejected rows: "
            f"{sum(len(result.rejected) for result in results)}"
        )
        print(f"Dashboard: {dashboard_path}")
        print(f"Metrics:   {summary_path}")
        print(f"Report:    {report_path}")
        return

    records, rejected = read_records(source)
    if not records:
        raise SystemExit(f"No valid records found in {source}")
    metrics, overall = calculate_metrics(records)

    stem = source.stem
    dashboard_path = output_dir / f"{stem}_quality_dashboard.png"
    summary_path = output_dir / f"{stem}_quality_summary.csv"
    report_path = output_dir / f"{stem}_quality_report.md"

    draw_dashboard(dashboard_path, source, records, rejected, metrics, overall)
    write_summary_csv(summary_path, metrics, overall, len(rejected))
    write_markdown_report(
        report_path, source, records, rejected, metrics, overall
    )

    print(f"Input CSV (read only): {source}")
    print(f"Valid records: {len(records)}; rejected rows: {len(rejected)}")
    print(f"Dashboard: {dashboard_path}")
    print(f"Metrics:   {summary_path}")
    print(f"Report:    {report_path}")


if __name__ == "__main__":
    main()
