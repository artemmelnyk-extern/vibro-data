# vibing-6-circular

Second circular-motion capture, same 4-IMU fixture as
[`vibing-5-circular`](../vibing-5-circular), longer run.

| | |
|---|---|
| files | 1033 (`vibing/vibing-1.csv` … `vibing-1033.csv`) |
| capture span | 0.38 s → 2689.03 s (44.8 min) |
| file duration | 1.25 s median (σ 0.024 s) |
| inter-file pause | 0.04 s → 2.70 s (see below) |
| duty cycle | 48.1 % |

File format is identical to `vibing-5-circular` — see
[its README](../vibing-5-circular/README.md#file-format).

## Logger timing

This run reproduces, over 1033 files, the dead-time growth first seen in
`vibing-5-circular`. A least-squares fit of the inter-file pause against file
index gives

```
gap = -4 ms + 2.63 ms/file      R² = 0.9995
```

so the pause is essentially fully determined by how many files already exist in
the directory — consistent with directory-entry scanning on file creation, not
with any sensor or data-volume effect. Recording duration stays flat at 1.25 s
throughout, so the duty cycle degrades steadily across the run: by the final
files the logger is idle ~68 % of each cycle.

Hand-checkable endpoints (first and last lines of the CSVs):

```
vibing-1.csv    closes 2.11     ->  vibing-2.csv    opens 2.15     gap 0.04 s
vibing-517.csv  closes 995.64   ->  vibing-518.csv  opens 997.00   gap 1.36 s
vibing-1032.csv closes 2685.09  ->  vibing-1033.csv opens 2687.79  gap 2.70 s
```

Both endpoints are annotated directly on `plots/timing.png` together with the
fit and its R², so the figure can be verified against the raw files.

Implication for the logger: dead time will keep climbing with run length
(~2.6 ms per additional file). Mitigations are structural — one continuous
file, larger chunks, pre-created files, or rotating across subdirectories.

## Plots

```sh
python3 tools/vibing_timing.py   vibing-6-circular/vibing -o vibing-6-circular/plots
python3 tools/vibing_plot_all.py vibing-6-circular/vibing -o vibing-6-circular/plots
```
