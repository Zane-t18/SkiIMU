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

## 3D motion (estimate) - python/motion3d.py, dashboard page "3D motion"
Why: on edge (roll phi about 40 deg) a change of heading about the WORLD vertical appears in the ski frame partly as yaw rate (x cos phi) and partly as pitch rate (x sin phi). The ski-frame yaw rate alone therefore under-reads the turn. These quantities rebuild the full 3D orientation so the two can be compared. None of them changes any number above.
* **Method:** quaternion attitude filter (Mahony style). Start tilt from the still lead-in; follow the ski-frame gyro rates; the accelerometer (low-passed at 4 Hz) corrects "up" with time constant `orient_tau_s` only while | |a| - 1 g | < `orient_gate_g`. The magnetometer is not used (needs hard/soft-iron calibration first).
* **World frame:** Z up, X = the direction the nose pointed at the start, Y = left.
* **Heading (deg):** world direction of the ski's long axis on the horizontal plane, unwrapped, 0 at the start, positive = nose turns left. RELATIVE and drifts slowly (gyro noise/bias); trust differences over seconds, not absolute values. Undefined if the nose points straight up/down.
* **Heading rate (deg/s):** derivative of heading, smoothed (10 Hz zero-phase).
* **Edge angle (deg):** rotation about the ski's long axis relative to the horizontal; positive = right edge down (same sign as `roll_deg`). Accelerometer-referenced, so it is least reliable during hard turns.
* **Nose pitch (deg):** positive = nose UP (opposite sign to the ski-frame `pitch_deg`, where positive = nose down).
* **World heading change per turn:** heading at the window end minus start. **Difference** = this minus the integral of the ski-frame yaw rate (`net_yaw_deg`). On the SYNTHETIC demo runs, heading change over the detected window is 0.9-1.0 of the generator's true net heading; the yaw integral alone is 0.8-0.9.
* **Short path (m):** double integration of the world acceleration (gravity removed) inside ONE window, relative to the ski's own straight-line motion at the window start. ROUGH: an acceleration error b grows as 0.5 b t^2 (0.01 g: about 0.1 m after 1.5 s, 5 m after 10 s); 1 deg of orientation error leaves 0.017 g. Meaningful within one turn only; never use it as a track. Mode "detrend" cancels a constant bias but also removes any real net velocity change.
* **Validation status:** exact synthetic kinematics and the SYNTHETIC demo runs only (simulated). Not validated on the water; no mounting calibration exists yet for the real RP2040 board, so angles from real recordings are only right if the board is mounted X forward, Y left, Z up.

## Cautions that apply to everything
* **Calibration does not remove all error.** Gyro bias drifts with temperature (hence CALIBRATE before each session); the accelerometer has offset/scale errors of order 0.01–0.05 g; a mounting estimate has its own few-degree uncertainty.
* **Vibration and impacts** can exceed the sensor's range (flags 4 and 8 mark clipped rows) and the 100 Hz sampling cannot resolve them. Their effect is to add noise to rates and to produce brief large accelerations.
* **Comparing sessions** is only fair when speed, rope length, conditions, sensor mounting, filter and detection settings match. See page 2.
* A synthetic file (made by `make_demo_data.py`) is *invented*; it proves the software works, not that skis behave that way.
