# Related research

This directory documents publications relevant to the four-IMU vibration
measurement dataset and its analysis.

The repository links to the authoritative publication pages instead of storing
copies of the PDF files. Public availability does not always grant permission
to redistribute a publication. Each entry below therefore records the licence
status separately.

## Four IMUs on a vibrating structure

Marco Civera, Luca Zanotti Fragonara, and Cecilia Surace, “Using Video
Processing for the Full-Field Identification of Backbone Curves in Case of
Large Vibrations,” *Sensors*, vol. 19, no. 10, article 2345, 2019.

- DOI: <https://doi.org/10.3390/s19102345>
- Open repository record and PDF:
  <https://dspace.lib.cranfield.ac.uk/items/b057f914-d80a-4efe-a7b0-c75d24367b7a>
- Licence: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- Relevance: the experimental setup uses four IMU sensors attached to a
  flexible aircraft-wing spar. A shaker excites the structure, while
  high-speed video and a laser vibrometer provide reference measurements.
  The paper also evaluates the mass-loading effect of the attached sensors.
- Redistribution: the PDF may be redistributed under CC BY 4.0 with
  appropriate attribution, a link to the licence, and an indication of any
  modifications.

## Historical and adjacent-sensor comparison

Teemu Mononen, Mohammad M. Aref, and Jouni Mattila, “Filtering Scheme for
Context-Aware Fog Computing in Cyber-Physical Systems,” in *2018 14th
IEEE/ASME International Conference on Mechatronic and Embedded Systems and
Applications (MESA)*, 2018.

- DOI: <https://doi.org/10.1109/MESA.2018.8449153>
- Tampere University record:
  <https://researchportal.tuni.fi/en/publications/filtering-scheme-for-context-aware-fog-computing-in-cyber-physica>
- Relevance: IMUs mounted on a flexible, externally excited beam provide
  vibration data. The proposed FFT-based method compares current signals with
  their history and with adjacent sensors to distinguish physical events from
  anomalous sensor readings.
- Redistribution: the official record identifies IEEE as the publisher but
  does not state a licence permitting republication of the PDF. This repository
  therefore provides links only.

## Distributed MEMS vibration-monitoring architecture

Didik R. Santoso, “A Simple Instrumentation System for Large Structure
Vibration Monitoring,” *TELKOMNIKA (Telecommunication Computing Electronics
and Control)*, vol. 8, no. 3, 2010.

- DOI: <https://doi.org/10.12928/telkomnika.v8i3.628>
- Article and PDF:
  <https://telkomnika.uad.ac.id/index.php/TELKOMNIKA/article/view/628>
- Licence:
  [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)
- Relevance: the system uses a PC master, an RS-485 field bus, and multiple
  microcontroller-based slave nodes containing three-axis MEMS vibration
  sensors. This is a useful architectural analogue for distributed,
  multi-point vibration acquisition.
- Redistribution: the unmodified article may be shared with attribution.
  Adapted material must be distributed under the same or a compatible
  ShareAlike licence.

## Validation of a low-cost MEMS accelerometer

Mohit Dhanda, Pankaj Pant, Sourabh Dogra, Arpan Gupta, and Varun Dutt,
“Sensitivity Analysis of Contact Type Vibration Measuring Sensors,” *Sound
and Vibration*, vol. 56, no. 3, pp. 235–243, 2022.

- DOI: <https://doi.org/10.32604/sv.2022.015615>
- Open article:
  <https://www.sciencedirect.com/org/science/article/pii/S1541016122000095>
- Licence: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- Relevance: an MPU6050 MEMS accelerometer is tested on a shaker and compared
  with a reference piezoelectric ICP accelerometer, a geophone, and a
  smartphone sensor over harmonic excitation from 2 Hz to 184 Hz. The
  comparison uses RMS and peak acceleration.
- Redistribution: the PDF may be redistributed under CC BY 4.0 with the
  required attribution and licence notice.

## How these references inform this repository

Together, these publications support the following validation workflow for
the four LSM6DSOX sensors:

1. Calibrate all four sensors at the same position using a controlled shaker.
2. Compare their RMS, peak, frequency spectrum, and noise floor with a
   reference accelerometer.
3. Synchronize samples before comparing sensors installed at different
   positions.
4. Use FFT or power spectral density, cross-correlation, coherence, and
   transfer functions to compare structural response between positions.
5. Compare each signal with its own history and with neighbouring sensors to
   identify unusual events.
6. Treat `STATUS_REG` as an indication of data freshness, not as a direct
   measurement-accuracy score.
7. Evaluate whether sensor mass and mounting stiffness alter the measured
   vibration response.

## Third-party rights

No third-party PDF is stored in this repository. If publications are added
later, they retain their original copyright and licence and are not covered by
the main repository licence.

Links and licence information were checked on 2026-07-30.
