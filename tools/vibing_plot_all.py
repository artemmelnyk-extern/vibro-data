#!/usr/bin/env python3
"""vibing_plot_all.py — whole-capture figures for a 'vibing' 4-IMU run.

Usage:
  python3 tools/vibing_plot_all.py vibing-5-circular/vibing -o vibing-5-circular/plots-all

Ingests every vibing-<i>.csv in the directory (hundreds of files, tens of
minutes of wall time) and writes accel.png / gyro.png / overview.png for the
full run. Raw traces are unreadable at this scale, so each file collapses to
one point per statistic:
  * time panels: per-file DC mean (line) with a ±1 AC-RMS band — the mean
    tracks orientation/slow drift, the band width is the vibration level
  * PSD panels: Welch per file, averaged over all files, so segments never
    span the ~1.2 s dead gap between files
File format quirks (bare t0/t1 lines, stale status-00 rows) are handled by
the helpers imported from vibing_plot.py.
"""

import argparse
import glob
import os
import re
import sys

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vibing_plot import (read_file, per_sensor, welch, resample, style_axes,
                         SURFACE, INK, INK_2, AXIS_COLORS, SENSOR_COLORS,
                         SENSORS, CHANNELS)

NPERSEG = 64


def list_files(directory):
    paths = glob.glob(os.path.join(directory, "vibing-*.csv"))
    idx = re.compile(r"vibing-(\d+)\.csv$")
    keyed = [(int(m.group(1)), p) for p in paths
             if (m := idx.search(p)) and os.path.getsize(p) > 0]
    return [p for _, p in sorted(keyed)]


def collect(paths, fs):
    """One pass over every file -> per-file stats + accumulated PSDs.

    stats[sid] rows: (t_center, mean[7], rms[7]) — rms is of the AC part.
    psds[sid][col] : list of per-file Welch spectra (variable length).
    """
    stats = {sid: [] for sid in SENSORS}
    psds = {sid: {c: [] for c, _, _ in CHANNELS} for sid in SENSORS}
    span = wall_t0 = wall_t1 = 0.0
    rows = fresh = 0

    for path in paths:
        chunk = read_file(path)
        if chunk is None:
            continue
        t0, t1, ids, st, vals = chunk
        wall_t0 = min(wall_t0 or t0, t0)
        wall_t1 = max(wall_t1, t1)
        span += t1 - t0
        rows += len(ids)
        fresh += int((st != "00").sum())

        for sid, (t, v) in per_sensor(chunk).items():
            mean = v.mean(axis=0)
            stats[sid].append((0.5 * (t0 + t1), mean, (v - mean).std(axis=0)))
            for c, _, _ in CHANNELS:
                _, y = resample(t, v[:, c], fs)
                f, p = welch(y, fs, NPERSEG)
                if p is not None:
                    psds[sid][c].append((f, p))

    for sid in SENSORS:
        s = stats[sid]
        stats[sid] = (np.array([x[0] for x in s]),
                      np.array([x[1] for x in s]),
                      np.array([x[2] for x in s])) if s else None
    return stats, psds, span, wall_t1 - wall_t0, rows, fresh


def avg_psd(entries):
    if not entries:
        return None, None
    n = min(len(p) for _, p in entries)
    return entries[0][0][:n], np.mean([p[:n] for _, p in entries], axis=0)


def end_labels(ax, ends):
    for y, x, lab in sorted(ends, reverse=True):
        ax.annotate(lab, (x, y), textcoords="offset points", xytext=(5, 0),
                    fontsize=8, color=INK_2, va="center",
                    annotation_clip=False, zorder=4)


def figure_sensors(stats, psds, cols, labels, unit, title, nfiles, out):
    """4 sensor rows x (per-file mean ± AC-RMS band | run-averaged PSD)."""
    fig, axes = plt.subplots(4, 2, figsize=(13, 11), facecolor=SURFACE,
                             gridspec_kw={"width_ratios": [2, 1]}, sharex="col")
    tmin = min(s[0][0] for s in stats.values() if s)

    for r, sid in enumerate(SENSORS):
        ax_t, ax_p = axes[r]
        style_axes(ax_t)
        style_axes(ax_p)
        ends = []
        if stats[sid]:
            tc, mean, rms = stats[sid]
            tm = (tc - tmin) / 60.0
            for k, c in enumerate(cols):
                ax_t.plot(tm, mean[:, c], color=AXIS_COLORS[k], linewidth=0.9,
                          zorder=3, label=labels[k])
                ax_t.fill_between(tm, mean[:, c] - rms[:, c],
                                  mean[:, c] + rms[:, c],
                                  color=AXIS_COLORS[k], alpha=0.25, lw=0, zorder=2)
                f, p = avg_psd(psds[sid][c])
                if p is not None:
                    ax_p.semilogy(f, p, color=AXIS_COLORS[k], linewidth=1.4,
                                  zorder=3)
                    ends.append((p[-1], f[-1], labels[k]))
        end_labels(ax_p, ends)

        ax_t.set_ylabel(f"sensor {sid}   [{unit}]", color=INK, fontsize=9)
        ax_p.set_ylabel(f"PSD [{unit}²/Hz]", color=INK_2, fontsize=8)
        if r == 0:
            ax_t.set_title("per-file mean (line) ± 1 AC-RMS (band)",
                           color=INK, fontsize=10, loc="left")
            ax_p.set_title(f"Welch PSD, averaged over {nfiles} files",
                           color=INK, fontsize=10, loc="left")
            ax_t.legend(frameon=False, fontsize=8, labelcolor=INK_2, ncol=3,
                        loc="upper right")
        if r == 3:
            ax_t.set_xlabel("time since capture start [min]", color=INK_2,
                            fontsize=9)
            ax_p.set_xlabel("frequency [Hz]", color=INK_2, fontsize=9)

    fig.suptitle(title, color=INK, fontsize=13, x=0.007, ha="left")
    fig.tight_layout(rect=[0, 0, 1, 0.975])
    fig.savefig(out, dpi=140, facecolor=SURFACE)
    plt.close(fig)
    print("wrote", out)


def figure_overview(stats, psds, title, nfiles, out):
    """6 channel rows x (per-file AC-RMS, colour = sensor | averaged PSD)."""
    fig, axes = plt.subplots(6, 2, figsize=(14, 16), facecolor=SURFACE,
                             gridspec_kw={"width_ratios": [2, 1]}, sharex="col")
    tmin = min(s[0][0] for s in stats.values() if s)

    for r, (col, label, unit) in enumerate(CHANNELS):
        ax_t, ax_p = axes[r]
        style_axes(ax_t)
        style_axes(ax_p)
        ends = []
        for si, sid in enumerate(SENSORS):
            if not stats[sid]:
                continue
            color = SENSOR_COLORS[si]
            tc, _, rms = stats[sid]
            ax_t.plot((tc - tmin) / 60.0, rms[:, col], color=color,
                      linewidth=1.0, zorder=3, label=f"sensor {sid}")
            f, p = avg_psd(psds[sid][col])
            if p is not None:
                ax_p.semilogy(f, p, color=color, linewidth=1.4, zorder=3)
                ends.append((p[-1], f[-1], sid))
        end_labels(ax_p, ends)

        ax_t.set_ylabel(f"{label}  RMS [{unit}]", color=INK, fontsize=9)
        ax_p.set_ylabel(f"PSD [{unit}²/Hz]", color=INK_2, fontsize=8)
        ax_t.set_yscale("log")  # bursts sit ~100x above the resting floor
        if r == 0:
            ax_t.set_title("per-file AC-RMS, one point per file",
                           color=INK, fontsize=10, loc="left")
            ax_p.set_title(f"Welch PSD, averaged over {nfiles} files",
                           color=INK, fontsize=10, loc="left")
            ax_t.legend(frameon=False, fontsize=8, labelcolor=INK_2, ncol=4,
                        loc="upper left")
        if r == 2:  # visual break between the accel block and the gyro block
            ax_t.spines["bottom"].set_color(INK_2)
            ax_p.spines["bottom"].set_color(INK_2)
        if r == 5:
            ax_t.set_xlabel("time since capture start [min]", color=INK_2,
                            fontsize=9)
            ax_p.set_xlabel("frequency [Hz]", color=INK_2, fontsize=9)

    fig.suptitle(title, color=INK, fontsize=13, x=0.007, ha="left")
    fig.tight_layout(rect=[0, 0, 1, 0.982])
    fig.savefig(out, dpi=140, facecolor=SURFACE)
    plt.close(fig)
    print("wrote", out)


def estimate_fs(paths):
    """Unique-sample rate from a quick pre-pass over a sample of files."""
    span = fresh = 0
    for path in paths[:: max(len(paths) // 40, 1)]:
        chunk = read_file(path)
        if chunk is None:
            continue
        t0, t1, _, st, _ = chunk
        span += t1 - t0
        fresh += int((st != "00").sum())
    return fresh / 4 / span if span else 60.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("directory")
    ap.add_argument("-o", default="plots-all", help="output directory")
    a = ap.parse_args()

    paths = list_files(a.directory)
    if not paths:
        sys.exit(f"no vibing-*.csv found in {a.directory}")

    fs = estimate_fs(paths)
    stats, psds, span, wall, rows, fresh = collect(paths, fs)
    os.makedirs(a.o, exist_ok=True)

    print(f"{len(paths)} files  {rows} rows ({fresh} fresh, "
          f"{100*(rows-fresh)/rows:.0f}% stale dropped)")
    print(f"recorded {span/60:.1f} min of {wall/60:.1f} min wall "
          f"(duty {100*span/wall:.0f}%)  -> {fresh/4/span:.0f} Hz/sensor")

    run = os.path.basename(a.directory.rstrip("/"))
    figure_sensors(stats, psds, [4, 5, 6], ["ax", "ay", "az"], "g",
                   f"Accelerometers — {run}, all {len(paths)} files",
                   len(paths), os.path.join(a.o, "accel.png"))
    figure_sensors(stats, psds, [1, 2, 3], ["gx", "gy", "gz"], "deg/s",
                   f"Gyroscopes — {run}, all {len(paths)} files",
                   len(paths), os.path.join(a.o, "gyro.png"))
    figure_overview(stats, psds,
                    f"4 IMUs, all channels — {run}, all {len(paths)} files",
                    len(paths), os.path.join(a.o, "overview.png"))


if __name__ == "__main__":
    main()
