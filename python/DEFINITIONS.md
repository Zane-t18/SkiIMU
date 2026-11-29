## What is measured, and what is calculated

| Quantity | Kind | Notes |
|---|---|---|
| Acceleration (ax, ay, az) | **Measured** (specific force) | What the accelerometer feels = acceleration **minus gravity**. At rest it reads **+1 g pointing up**. It cannot separate gravity from motion. |
| Angular velocity (gx, gy, gz) | **Measured** | Rotation *rate* about each sensor axis, deg/s. |
| Magnetic field | **Measured** | Logged for completeness. Boats, engines and steel bindings distort it; not used in the turn analysis. |
| Gyro bias | **Estimated** | The gyro's zero-rate offset, measured while the ski is still (CALIBRATE or the first seconds of the file). |
| Rates about *ski* axes | **Calculated** | Bias removed, then rotated by the mounting matrix: `v_ski = R · (v_sensor − bias)`. Only as good as the mounting calibration. |
| Angular acceleration | **Calculated** (noise-sensitive) | The time derivative of the filtered rate (Savitzky-Golay, cubic, 0.15 s window). Differentiating amplifies noise; treat as a rough indicator. |
| Roll / pitch angle | **Estimated** | Complementary filter: integrate the gyro, pull gently toward the accelerometer's "down" **only while \|\|a\|\| ≈ 1 g**. During hard turns the accelerometer mostly measures centripetal force, so it is ignored. |
| Yaw (relative) | **Estimated, drifts** | Integral of the yaw kinematics. No absolute reference (magnetometer is not trusted). Good for *changes over a second or two*, not as a heading. |
| "Turn", "start", "end" | **Software definition** | A period of fast rotation about one axis, found by thresholds. Not proof of any particular phase of a ski turn until validated against video. |

## Coordinate system (ski frame, right-handed)
+X forward (tip) · +Y skier's left · +Z up (out of the top of the ski).
Positive rotation follows the right-hand rule: **+roll** = right edge down, **+pitch** = nose down, **+yaw** = turning left (counter-clockwise from above).

## Metric definitions (for each detected event, window `[t0, t1]`)

* **Duration** `t1 − t0` — between the two crossings of the boundary threshold; depends on that threshold.
* **Peak rate (axis)** — the value of the filtered rate with the largest magnitude inside the window (sign kept). **Time of peak** — measured from `t0`.
* **Peak |ω|** — maximum of `√(ωx² + ωy² + ωz²)` using the three ski-axis rates. Mean |ω| is its average over the window.
* **Mean |rate|** — `mean(|ω_axis|)` over the window.
* **Net rotation (axis)** — `∫ ω dt` (trapezoid rule) over the window, in degrees. It excludes the "tails" below the boundary threshold, so it **underestimates** the whole turn. Drift from a residual gyro bias `b` adds an error of about `b × duration` (e.g. 0.3 deg/s × 1.5 s ≈ 0.5°).
* **Peak angular acceleration** — `max |dω/dt|` of the filtered rate. Depends strongly on the filter cutoff.
* **Peak acceleration** — largest `√(ax²+ay²+az²)` (gravity included) of the filtered signal; also reported unfiltered ("raw", which includes impacts).
* **Yaw-peak phase** — `t_peak / duration`, 0 = at the start, 1 = at the end.
* **Thirds** — mean |rate| in the first/middle/last third of the **detected window**. These are descriptive splits, *not* validated "initiation / middle / completion" phases.
* **Consistency** — across turns: mean, sample SD, and CV = SD / |mean|. Signed quantities (e.g. peak yaw, which is + for left turns and − for right) are compared by magnitude.
* **Profile similarity** — each turn's rate profile is resampled to 0–100 % of its duration; Pearson *r* against the mean of the other turns, plus RMS difference.

## How filtering changes things
The IMU applies a ~24 Hz hardware filter before sampling (this prevents aliasing). The dashboard then applies a zero-phase Butterworth low-pass (default 15 Hz, 4th order, forward + backward). Zero-phase means **no time shift**, so event timing is preserved, but the gain at the cutoff is about 0.5, and **sharp peaks shrink as the cutoff goes down**. Use the *filter sensitivity* panel to see how much your peaks depend on the cutoff, and report the cutoff with every number.

## Cautions that apply to everything
* **Calibration does not remove all error.** Gyro bias drifts with temperature (hence CALIBRATE before each session); the accelerometer has offset/scale errors of order 0.01–0.05 g; a mounting estimate has its own few-degree uncertainty.
* **Vibration and impacts** can exceed the sensor's range (flags 4 and 8 mark clipped rows) and the 100 Hz sampling cannot resolve them. Their effect is to add noise to rates and to produce brief large accelerations.
* **Comparing sessions** is only fair when speed, rope length, conditions, sensor mounting, filter and detection settings match. See page 2.
* A synthetic file (made by `make_demo_data.py`) is *invented*; it proves the software works, not that skis behave that way.
