# Data-quality report: vibing-0.csv

Status represents data freshness at the instant `STATUS_REG` was read. A `00` record is stale/not-new, but is not automatically a sensor failure.

## Overall indicators

- Valid records: 772
- Rejected input rows: 2
- Accelerometer fresh: 51.9%
- Gyroscope fresh: 53.1%
- Temperature fresh: 28.0%
- Fully fresh (`07`): 26.6%
- No new data (`00`): 46.0%
- Negative temperatures: 6

## Per-sensor freshness

| Sensor | Records | Acc. fresh | Gyro fresh | Temp. fresh | `07` | `00` | Longest `00` run |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 197 | 53.3% | 54.3% | 27.4% | 26.9% | 45.2% | 3 |
| 2 | 206 | 50.0% | 51.5% | 26.7% | 25.2% | 48.1% | 3 |
| 3 | 165 | 54.5% | 55.8% | 29.7% | 27.3% | 42.4% | 2 |
| 4 | 204 | 50.5% | 51.5% | 28.4% | 27.0% | 47.5% | 3 |

## Status counts

- `00` — No new data: 355
- `02` — Gyroscope: 5
- `03` — Gyroscope + accelerometer: 196
- `04` — Temperature: 7
- `06` — Temperature + gyroscope: 4
- `07` — All three: 205

## Rejected rows

- Line 2: expected 9 columns, found 1
- Line 775: expected 9 columns, found 1

## Interpretation

The acquisition loop may be reading faster than the configured sensor output-data rates. The freshness percentages should therefore be compared with the configured accelerometer, gyroscope, temperature, and logger rates before assigning a pass/fail grade.
