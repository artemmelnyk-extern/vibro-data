#!/usr/bin/env python3
"""vibing_timing.py — file duration / inter-file pause analysis for a run.

Usage:
  python3 tools/vibing_timing.py vibing-5-circular/vibing -o vibing-5-circular/plots-all

Each vibing-<i>.csv opens with a bare capture-relative timestamp (seconds,
when the file was opened) and closes with one (when it was closed):
  recording duration of file i : t1[i] - t0[i]
  inter-file pause             : t0[i+1] - t1[i]   (logger dead time)
The figure shows both series over the run plus their histograms, so drifts
and outliers in the logger cadence are visible at a glance.
"""

import argparse
import os
import sys

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vibing_plot import SURFACE, INK, INK_2, AXIS_COLORS, style_axes
from vibing_plot_all import list_files


def read_bounds(path):
    """-> (t0, t1) from the bare first/last lines, or None."""
    lines = [l for l in open(path).read().split("\n") if l.strip()]
    if len(lines) < 2:
        return None
    try:
        return float(lines[0]), float(lines[-1])
    except ValueError:
        return None


def stats_line(name, x):
    return (f"{name}: mean {x.mean():.3f} s  median {np.median(x):.3f} s  "
            f"std {x.std():.3f} s  min {x.min():.3f} s  max {x.max():.3f} s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("directory")
    ap.add_argument("-o", default="plots-all", help="output directory")
    a = ap.parse_args()

    paths = list_files(a.directory)
    bounds = [(p, b) for p in paths if (b := read_bounds(p))]
    if len(bounds) < 2:
        sys.exit(f"need at least 2 readable files in {a.directory}")

    names = [os.path.basename(p) for p, _ in bounds]
    t0 = np.array([b[0] for _, b in bounds])
    t1 = np.array([b[1] for _, b in bounds])
    dur = t1 - t0
    gap = t0[1:] - t1[:-1]

    print(f"{len(bounds)} files, capture {t0[0]:.2f} -> {t1[-1]:.2f} s "
          f"({(t1[-1]-t0[0])/60:.1f} min)")
    print(stats_line("duration", dur))
    print(stats_line("gap     ", gap))
    print(f"duty {100*dur.sum()/(t1[-1]-t0[0]):.1f}%  "
          f"cycle {np.median(dur)+np.median(gap):.3f} s (median)")
    neg = np.flatnonzero(gap < 0)
    if len(neg):
        print(f"WARNING: {len(neg)} negative gaps (overlapping timestamps), "
              f"first at {names[neg[0]]} -> {names[neg[0]+1]}")
    for i in np.flatnonzero(np.abs(gap - np.median(gap)) > 5 * gap.std()):
        print(f"  outlier gap {gap[i]:.2f} s between {names[i]} and {names[i+1]}")

    # linear fit of gap vs file index — the directory-growth hypothesis
    idx = np.arange(len(gap))
    slope, icept = np.polyfit(idx, gap, 1)
    fit = icept + slope * idx
    r2 = 1 - ((gap - fit) ** 2).sum() / ((gap - gap.mean()) ** 2).sum()
    print(f"fit: gap = {icept*1e3:.0f} ms + {slope*1e3:.2f} ms/file  R²={r2:.4f}")

    # spot-check table: raw timestamps for hand verification against the CSVs
    print("verification (t0_next - t1_prev = gap):")
    for i in [0, 1, len(gap) // 2, len(gap) - 2, len(gap) - 1]:
        print(f"  {names[i]} closes {t1[i]:.2f}  ->  {names[i+1]} opens "
              f"{t0[i+1]:.2f}   gap {gap[i]:.2f} s")

    os.makedirs(a.o, exist_ok=True)
    out = os.path.join(a.o, "timing.png")

    fig, axes = plt.subplots(2, 2, figsize=(13, 7), facecolor=SURFACE,
                             gridspec_kw={"width_ratios": [2.2, 1]},
                             sharex="col")
    (ax_d, ax_dh), (ax_g, ax_gh) = axes
    for ax in axes.ravel():
        style_axes(ax)

    tmin = (t0 + t1) / 2 / 60.0  # file mid-time in minutes
    ax_d.plot(tmin, dur, color=AXIS_COLORS[0], linewidth=0.8, zorder=3)
    ax_d.axhline(np.median(dur), color=INK_2, linewidth=0.8, linestyle="--",
                 zorder=2)
    ax_d.set_ylabel("file duration [s]", color=INK, fontsize=9)
    ax_d.set_title("per-file recording duration (dashed = median)",
                   color=INK, fontsize=10, loc="left")

    ax_g.plot(tmin[:-1], gap, color=AXIS_COLORS[1], linewidth=0.8, zorder=3)
    ax_g.plot(tmin[:-1], fit, color=INK, linewidth=1.0, linestyle="--",
              zorder=4,
              label=f"fit: {icept*1e3:.0f} ms + {slope*1e3:.2f} ms/file"
                    f"   (R²={r2:.3f})")
    ax_g.set_ylabel("inter-file pause [s]", color=INK, fontsize=9)
    ax_g.set_title("pause before next file opens (logger dead time)",
                   color=INK, fontsize=10, loc="left")
    ax_g.set_xlabel("capture time [min]", color=INK_2, fontsize=9)
    ax_g.legend(frameon=False, fontsize=8, labelcolor=INK_2, loc="upper left")

    # annotate the first and last gap with their raw timestamps so the two
    # extreme points can be hand-checked straight against the CSV files
    for i, (dx, ha) in ((0, (8, "left")), (len(gap) - 1, (-8, "right"))):
        ax_g.annotate(
            f"{names[i]} closes {t1[i]:.2f}\n{names[i+1]} opens {t0[i+1]:.2f}\n"
            f"gap = {t0[i+1]:.2f} − {t1[i]:.2f} = {gap[i]:.2f} s",
            (tmin[i], gap[i]), textcoords="offset points", xytext=(dx, 18),
            fontsize=7.5, color=INK_2, ha=ha, zorder=5,
            arrowprops=dict(arrowstyle="-", color=INK_2, linewidth=0.7))
        ax_g.scatter([tmin[i]], [gap[i]], s=18, facecolor="none",
                     edgecolor=INK, linewidth=1.0, zorder=5)

    for ax, x, c, lab in ((ax_dh, dur, AXIS_COLORS[0], "duration"),
                          (ax_gh, gap, AXIS_COLORS[1], "pause")):
        ax.hist(x, bins=60, color=c, alpha=0.85, zorder=3)
        ax.set_ylabel("files", color=INK_2, fontsize=8)
        ax.set_title(f"{lab} histogram", color=INK, fontsize=10, loc="left")
    ax_gh.set_xlabel("seconds", color=INK_2, fontsize=9)

    txt = (f"n={len(bounds)}   duty {100*dur.sum()/(t1[-1]-t0[0]):.1f}%   "
           f"duration {np.median(dur):.2f} s   pause {np.median(gap):.2f} s   "
           f"cycle {np.median(dur)+np.median(gap):.2f} s (medians)")
    fig.suptitle(f"Logger timing — {os.path.basename(a.directory.rstrip('/'))}"
                 f"\n{txt}", color=INK, fontsize=12, x=0.007, ha="left")
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(out, dpi=140, facecolor=SURFACE)
    plt.close(fig)
    print("wrote", out)


if __name__ == "__main__":
    main()
