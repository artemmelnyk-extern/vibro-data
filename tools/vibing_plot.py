#!/usr/bin/env python3
"""vibing_plot.py — overview figures for a 'vibing' 4-IMU CSV capture.

Usage:
  python3 tools/vibing_plot.py vibing-2/vibing -n 10 -o vibing-2/plots

Input files are vibing-<i>.csv, no header, 9 columns:
  sensor_id, status, temp_C, gx, gy, gz [deg/s], ax, ay, az [g]
The first and last line of each file is a bare scalar: the capture-relative
timestamp in seconds at which that file opened and closed. Per-sample times
are interpolated between them.

Two quirks of the logger drive the processing here:
  * status '00' means "no new data ready" — the row repeats the previous
    sample of that sensor verbatim (~44 % of rows). Dropped by default.
  * files cover ~1.4 s each with a ~1.2 s dead gap in between, so PSDs are
    computed per file and averaged; segments never span a gap.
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

SURFACE = "#fcfcfb"
INK = "#1a1a19"
INK_2 = "#63625c"
GRID = "#e5e4df"
# categorical slots 1-3, validated all-pairs light (CVD dE 9.2, normal 24.0)
AXIS_COLORS = ["#2a78d6", "#eb6834", "#1baf7a"]
SENSORS = ["1", "2", "3", "4"]


def read_file(path):
    """-> (t0, t1, ids, status, values[N,7]) for one vibing-<i>.csv."""
    lines = [l for l in open(path).read().split("\n") if l.strip()]
    if len(lines) < 3:
        return None
    t0, t1 = float(lines[0]), float(lines[-1])
    ids, st, vals = [], [], []
    for l in lines[1:-1]:
        p = [x.strip() for x in l.split(",")]
        if len(p) != 9:
            continue
        ids.append(p[0])
        st.append(p[1])
        vals.append([float(x) for x in p[2:]])
    return t0, t1, np.array(ids), np.array(st), np.array(vals, dtype=float)


def per_sensor(chunk, keep_stale=False):
    """-> {sensor_id: (t[N], v[N,7])} with time interpolated across the file."""
    t0, t1, ids, st, vals = chunk
    t = t0 + (t1 - t0) * np.arange(len(ids)) / max(len(ids) - 1, 1)
    out = {}
    for sid in SENSORS:
        m = ids == sid
        if not keep_stale:
            m &= st != "00"
        if m.sum() > 4:
            out[sid] = (t[m], vals[m])
    return out


def welch(x, fs, nperseg):
    """Welch PSD, numpy only (hann, 50 % overlap, constant detrend, density)."""
    nperseg = int(min(nperseg, len(x)))
    if nperseg < 8:
        return None, None
    step = nperseg // 2
    w = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(nperseg) / nperseg)
    scale = 1.0 / (fs * (w * w).sum())
    acc, n = None, 0
    for s in range(0, len(x) - nperseg + 1, step):
        seg = x[s : s + nperseg]
        seg = (seg - seg.mean()) * w
        p = np.abs(np.fft.rfft(seg)) ** 2 * scale
        p[1:-1] *= 2
        acc = p if acc is None else acc + p
        n += 1
    if not n:
        return None, None
    return np.fft.rfftfreq(nperseg, 1 / fs), acc / n


def resample(t, x, fs):
    """Uniform grid at fs over [t[0], t[-1]] — unique samples are irregular."""
    grid = np.arange(t[0], t[-1], 1.0 / fs)
    return grid, np.interp(grid, t, x)


def style_axes(ax):
    ax.set_facecolor(SURFACE)
    ax.grid(True, color=GRID, linewidth=0.6, zorder=0)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=INK_2, labelsize=8, length=3)


def figure(chunks, cols, labels, unit, title, fs, out):
    """One figure: 4 sensor rows x (time series | averaged PSD)."""
    fig, axes = plt.subplots(4, 2, figsize=(13, 11), facecolor=SURFACE,
                             gridspec_kw={"width_ratios": [2, 1]})
    tmin = min(c[0] for c in chunks)
    duty = 100 * sum(c[1] - c[0] for c in chunks) / (chunks[-1][1] - tmin)

    for r, sid in enumerate(SENSORS):
        ax_t, ax_p = axes[r]
        style_axes(ax_t)
        style_axes(ax_p)
        psd_acc = [[] for _ in cols]

        for ch in chunks:
            d = per_sensor(ch).get(sid)
            if d is None:
                continue
            t, v = d
            for k, c in enumerate(cols):
                ax_t.plot(t - tmin, v[:, c], color=AXIS_COLORS[k],
                          linewidth=0.8, zorder=3)
                g, y = resample(t, v[:, c], fs)
                f, p = welch(y, fs, 64)
                if p is not None:
                    psd_acc[k].append(p)

        ends = []
        for k, lab in enumerate(labels):
            if not psd_acc[k]:
                continue
            n = min(len(p) for p in psd_acc[k])
            p = np.mean([p[:n] for p in psd_acc[k]], axis=0)
            ax_p.semilogy(f[:n], p, color=AXIS_COLORS[k], linewidth=1.4,
                          zorder=3, label=lab)
            ends.append((p[-1], f[n - 1], lab))
        # direct labels at the right edge, ordered by final value so they
        # cannot collide the way peak-anchored labels do
        for rank, (y, x, lab) in enumerate(sorted(ends, reverse=True)):
            ax_p.annotate(lab, (x, y), textcoords="offset points",
                          xytext=(5, 0), fontsize=8, color=INK_2,
                          va="center", annotation_clip=False, zorder=4)

        ax_t.set_ylabel(f"sensor {sid}   [{unit}]", color=INK, fontsize=9)
        ax_p.set_ylabel(f"PSD [{unit}²/Hz]", color=INK_2, fontsize=8)
        if r == 0:
            ax_t.set_title(f"time series — one trace per file, {duty:.0f} % duty "
                           "(blank stretches are unrecorded)",
                           color=INK, fontsize=10, loc="left")
            ax_p.set_title(f"Welch PSD, averaged over {len(chunks)} files",
                           color=INK, fontsize=10, loc="left")
            ax_p.legend(frameon=False, fontsize=8, labelcolor=INK_2, ncol=3,
                        loc="upper right")
        if r == 3:
            ax_t.set_xlabel("time since capture start [s]", color=INK_2, fontsize=9)
            ax_p.set_xlabel("frequency [Hz]", color=INK_2, fontsize=9)

    fig.suptitle(title, color=INK, fontsize=13, x=0.007, ha="left")
    fig.tight_layout(rect=[0, 0, 1, 0.975])
    fig.savefig(out, dpi=140, facecolor=SURFACE)
    plt.close(fig)
    print("wrote", out)


CHANNELS = [  # (column index, label, unit)
    (4, "ax", "g"), (5, "ay", "g"), (6, "az", "g"),
    (1, "gx", "deg/s"), (2, "gy", "deg/s"), (3, "gz", "deg/s"),
]
SENSOR_COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]


def envelope(t, x, fs, win_s=0.2, overlap=4):
    """Sliding-window RMS of the AC component — lets 4 sensors share one axis.

    Raw traces from 4 rigidly coupled IMUs sit on top of each other and turn
    the panel to mud; the envelope keeps the amplitude story and stays legible.
    Windows hop by win/overlap: a file only spans ~1.4 s, so non-overlapping
    windows would leave a handful of points per file and read as a zigzag.
    """
    g, y = resample(t, x, fs)
    y = y - y.mean()
    w = max(int(win_s * fs), 4)
    hop = max(w // overlap, 1)
    starts = range(0, len(y) - w + 1, hop)
    if not len(starts):
        return np.array([]), np.array([])
    tc = np.array([g[s : s + w].mean() for s in starts])
    rms = np.array([np.sqrt((y[s : s + w] ** 2).mean()) for s in starts])
    return tc, rms


def figure_combined(chunks, fs, title, out, win_s=0.2):
    """One figure: every channel, every sensor. Colour = sensor."""
    fig, axes = plt.subplots(6, 2, figsize=(14, 16), facecolor=SURFACE,
                             gridspec_kw={"width_ratios": [2, 1]}, sharex="col")
    tmin = min(c[0] for c in chunks)
    duty = 100 * sum(c[1] - c[0] for c in chunks) / (chunks[-1][1] - tmin)
    prepared = [per_sensor(ch) for ch in chunks]

    for r, (col, label, unit) in enumerate(CHANNELS):
        ax_t, ax_p = axes[r]
        style_axes(ax_t)
        style_axes(ax_p)
        ends = []

        for si, sid in enumerate(SENSORS):
            color = SENSOR_COLORS[si]
            psds, te, ye = [], [], []
            for d in prepared:
                if sid not in d:
                    continue
                t, v = d[sid]
                et, ev = envelope(t, v[:, col], fs, win_s)
                if len(et):
                    # NaN between files so a dead gap never draws as a line
                    te.extend(list(et - tmin) + [np.nan])
                    ye.extend(list(ev) + [np.nan])
                g, y = resample(t, v[:, col], fs)
                f, p = welch(y, fs, 64)
                if p is not None:
                    psds.append(p)
            if te:
                ax_t.plot(te, ye, color=color, linewidth=1.2, zorder=3,
                          label=f"sensor {sid}")
            if psds:
                n = min(len(p) for p in psds)
                p = np.mean([p[:n] for p in psds], axis=0)
                ax_p.semilogy(f[:n], p, color=color, linewidth=1.4, zorder=3)
                ends.append((p[-1], f[n - 1], sid))

        for y, x, sid in sorted(ends, reverse=True):
            ax_p.annotate(sid, (x, y), textcoords="offset points", xytext=(5, 0),
                          fontsize=8, color=INK_2, va="center",
                          annotation_clip=False, zorder=4)

        ax_t.set_ylabel(f"{label}  RMS [{unit}]", color=INK, fontsize=9)
        ax_p.set_ylabel(f"PSD [{unit}²/Hz]", color=INK_2, fontsize=8)
        # log amplitude: the burst is ~100x the resting baseline and a linear
        # axis flattens everything that is not the burst
        ax_t.set_yscale("log")
        if r == 0:
            ax_t.set_title(f"{win_s:g} s RMS envelope, AC component — "
                           f"{duty:.0f} % duty",
                           color=INK, fontsize=10, loc="left")
            ax_p.set_title(f"Welch PSD, averaged over {len(chunks)} files",
                           color=INK, fontsize=10, loc="left")
            ax_t.legend(frameon=False, fontsize=8, labelcolor=INK_2, ncol=4,
                        loc="upper left")
        if r == 2:  # visual break between the accel block and the gyro block
            ax_t.spines["bottom"].set_color(INK_2)
            ax_p.spines["bottom"].set_color(INK_2)
        if r == 5:
            ax_t.set_xlabel("time since capture start [s]", color=INK_2, fontsize=9)
            ax_p.set_xlabel("frequency [Hz]", color=INK_2, fontsize=9)

    fig.suptitle(title, color=INK, fontsize=13, x=0.007, ha="left")
    fig.tight_layout(rect=[0, 0, 1, 0.982])
    fig.savefig(out, dpi=140, facecolor=SURFACE)
    plt.close(fig)
    print("wrote", out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("directory")
    ap.add_argument("-n", type=int, default=10, help="how many files to plot")
    ap.add_argument("--start", type=int, default=1, help="first file index")
    ap.add_argument("-o", default="plots", help="output directory")
    ap.add_argument("--combined", action="store_true",
                    help="one figure, all 6 channels x 4 sensors (colour = sensor)")
    a = ap.parse_args()

    paths = []
    for i in range(a.start, a.start + a.n):
        p = os.path.join(a.directory, f"vibing-{i}.csv")
        if os.path.exists(p) and os.path.getsize(p) > 0:
            paths.append(p)
    if not paths:
        sys.exit(f"no vibing-*.csv found in {a.directory}")

    chunks = [c for c in (read_file(p) for p in paths) if c]
    os.makedirs(a.o, exist_ok=True)

    # report what the selection contains before drawing it
    span = sum(c[1] - c[0] for c in chunks)
    wall = chunks[-1][1] - chunks[0][0]
    rows = sum(len(c[2]) for c in chunks)
    fresh = sum(int((c[3] != "00").sum()) for c in chunks)
    print(f"{len(chunks)} files  {rows} rows ({fresh} fresh, "
          f"{100*(rows-fresh)/rows:.0f}% stale dropped)")
    print(f"recorded {span:.1f} s of {wall:.1f} s wall  "
          f"(duty {100*span/wall:.0f}%)  -> {fresh/4/span:.0f} Hz/sensor")

    fs = fresh / 4 / span  # unique-sample rate, the honest grid for resampling
    run = os.path.basename(a.directory.rstrip("/"))
    span_txt = f"files {a.start}–{a.start+len(chunks)-1}"

    if a.combined:
        figure_combined(chunks, fs,
                        f"4 IMUs, all channels — {run}, {span_txt}",
                        os.path.join(a.o, "overview.png"))
        return

    figure(chunks, [4, 5, 6], ["ax", "ay", "az"], "g",
           f"Accelerometers — {os.path.basename(a.directory.rstrip('/'))}, "
           f"files {a.start}–{a.start+len(chunks)-1}",
           fs, os.path.join(a.o, "accel.png"))
    figure(chunks, [1, 2, 3], ["gx", "gy", "gz"], "deg/s",
           f"Gyroscopes — {os.path.basename(a.directory.rstrip('/'))}, "
           f"files {a.start}–{a.start+len(chunks)-1}",
           fs, os.path.join(a.o, "gyro.png"))


if __name__ == "__main__":
    main()
