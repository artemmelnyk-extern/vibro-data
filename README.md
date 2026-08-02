# vibro-data

Raw data from a custom vibration-logging system: four 6-DoF IMUs sampled
simultaneously on a rigid fixture, written to CSV as a stream of short files.

## Hardware

| | |
|---|---|
| sensor | STMicroelectronics **LSM6DSOX**, 6-DoF accelerometer + gyroscope |
| breakout | **Adafruit LSM6DSOX 6-DoF Accelerometer and Gyroscope** (PID 4438), STEMMA QT / Qwiic, I²C 3.3 V, address 0x6A |
| count | 4 boards rigidly co-mounted, logged in round-robin |
| accelerometer | ODR 833 Hz, full scale ±8 g |
| gyroscope | ODR 833 Hz, full scale ±2000 dps |

The logger polls the four sensors in turn and writes one row per read. The
sustained per-sensor rate reaching the CSV is far below the 833 Hz ODR —
typically 60–80 Hz of *fresh* samples — because the bus round-robin, not the
sensor, sets the pace.

## CSV format

Every `vibing-<i>.csv` opens and closes with a bare scalar on its own line: the
capture-relative timestamp in seconds at which the file was opened and closed.
Between them, one row per read, nine comma-separated columns:

```
sensor_id, status, temp_C, gx, gy, gz [deg/s], ax, ay, az [g]
```

- `sensor_id` — 1…4
- `status` — `07` all three sub-readings fresh; **`00` means no new data was
  ready and the row repeats that sensor's previous sample verbatim**. Roughly
  43–47 % of rows are `00` and must be dropped before any analysis.
- per-sample times are interpolated between the file's open and close stamps

A few files carry a leading blank line before the opening timestamp, and
occasional zero-length files exist (e.g. `vibing-4/vibing/vibing-229.csv`);
the tools skip both.

## Runs

Each run lives in its own directory with the CSVs under `<run>/vibing/`.
Numbering is historical and has a gap at 3 — no capture was ever called
`vibing-3`.

| run | files | wall duration | recorded | duty | notes |
|---|---:|---:|---:|---:|---|
| [`vibing`](vibing) | 936 | 28.2 min | 20.5 min | 73 % | earliest run; includes quality reports |
| [`vibing-1`](vibing-1) | 2173 | 119.2 min | 48.6 min | 41 % | long stationary run |
| [`vibing-2`](vibing-2) | 901 | 38.3 min | 20.6 min | 54 % | cleanest dead-time trend (R² = 0.999) |
| [`vibing-4`](vibing-4) | 4024 | 235.6 min | 92.2 min | 39 % | endurance: one full battery charge |
| [`vibing-5-circular`](vibing-5-circular) | 698 | 25.6 min | 15.0 min | 59 % | rotation at ~−288 deg/s about −Y |
| [`vibing-6-circular`](vibing-6-circular) | 1033 | 44.8 min | 21.5 min | 48 % | same rotation, longer |

"Recorded" is the sum of per-file durations; the remainder is logger dead time
between files. The circular runs have per-run READMEs with their findings.

## Known logger behaviour

Two effects are visible in every run and are properties of the logger, not of
the sensors:

1. **Inter-file dead time grows with file count.** The pause between one file
   closing and the next opening rises linearly at ~2.5–2.8 ms per file — from
   ~50 ms at the start of a run to several seconds after a few thousand files.
   File *duration* meanwhile stays constant to within ~20 ms. This is
   file-creation overhead scaling with directory size. In `vibing-2` the fit is
   `gap = −7 ms + 2.64 ms/file`, R² = 0.9992.
2. **Supply degradation at end of charge.** In the endurance run `vibing-4` the
   pattern breaks into steps rather than a ramp: file duration jumps from
   1.33 s to ~1.7 s at ~172 min, and the pause jumps from ~3.4 s to ~10.5 s at
   ~195 min. Useful logging is therefore ~2 h 52 min of the 3 h 56 min the
   battery lasts.

## Tools

[`tools/`](tools) holds the analysis scripts (Python 3, numpy + matplotlib
only). Each takes the directory *containing* the CSVs:

```sh
python3 tools/vibing_plot.py      vibing-5-circular/vibing -n 10 -o out   # raw traces, few files
python3 tools/vibing_plot_all.py  vibing-5-circular/vibing -o out         # whole run, per-file stats
python3 tools/vibing_timing.py    vibing-5-circular/vibing -o out         # duration + dead-time analysis
```

`vibing_timing.py` prints a spot-check table of raw open/close timestamps and
annotates the first and last gap on the figure, so every plotted value can be
verified by hand against the CSV files.
