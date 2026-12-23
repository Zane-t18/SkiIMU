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

## Turn phases and the slalom course (estimates) - python/motion3d.py `turn_phases`, python/course.py
Everything in this section is an ESTIMATE built on the 3D motion rebuild. It is checked only on SYNTHETIC data and exact synthetic cases (demo_data/course_pass/, demo run B, an in-memory exact turn). Nothing here is validated on the water. None of it changes any number in the sections above (the Analyze page and `ski_core.py` are unchanged).

Sign: heading angles are **positive when the nose turns left**. Heading is relative to the start of the recording and drifts slowly, so trust differences over a second or two.

**The three phases of one buoy turn.** (1) **Pre-turn**: after the wakes the ski rolls onto the new edge and arcs gently toward the buoy (typically 15-50 deg/s). (2) **True turn**: the skier sinks and the ski comes round, the rotation speeds up sharply (100-250 deg/s). (3) **Exit**: from the end of the true turn to the next edge change; the ski settles onto the new cut. The measured turn starts at the true turn.

* **Turn angle (deg)** - the headline number: how far the ski's heading changes about the world vertical during the TRUE TURN only (from the knee to the end of the fast rotation). Signed (+ = left); the absolute value is also given. It uses all three gyro axes, so it stays right when the ski is on edge.
* **Turn start (the "knee")** - the moment the heading rate stops creeping and starts rising steeply (the skier's sink; this is the project's own definition). Found by fitting two connected straight lines to the heading rate between the cycle start and its peak; the corner is the knee. **Start method** "knee" = the fit was used; "rise_frac" = the fit was poor (quality below 0.25) or fell outside the window, so the first time the rate reached 35 % of the peak is used. In the SYNTHETIC tests the knee is 0.02-0.08 s later than the designed start.
* **Knee quality (0-1)** - how much better the two-line fit is than one line. Near 1: clear corner. Near 0: no clear corner, treat the start time with care.
* **Turn end** - the first time after the peak that the heading rate falls below 10 % of the peak (or the cycle end, if sooner). **Turn duration** = end minus start.
* **Pre-turn angle / duration** - heading change / time from the cycle start to the turn start.
* **Exit angle** - heading change from the turn end to the cycle end.
* **Cycle angle** - pre-turn + turn + exit, always exactly the heading change over the whole cycle. Moving the knee or the end threshold moves rotation between the parts but never changes the cycle angle.
* **Yaw-only angle and shortfall** - the integral of the ski-frame yaw rate over the same true-turn window, for comparison. On edge it under-reads (about 22 % in the exact check at 45-55 deg of edge; research suggests 36-50 % at 50-60 deg) because part of the turning shows on the pitch gyro. The shortfall is how much smaller it is than the turn angle. It is not the turn angle. Because of this the yaw-based detector with default settings finds no turns in the SYNTHETIC course pass, so the 3D page finds turns from the heading rate.
* **Peak rotation** - peak heading rate (deg/s, signed). **Peak edge** - mean and peak edge angle during the true turn (signed at the largest value). Peak nose pitch is signed at the largest value (+ = nose up).
* **Window source** (how the cycle window was found). The cycle runs from the previous edge change to the next one. An edge change is a zero crossing of the edge angle confirmed by the edge exceeding 15 deg on each side (wake wobble near 0 does not count). "edge" = both found within 6 s. "lobe" = they were not (start/end of a recording, unreliable edge angle), so the stretch of same-sign heading rate around the peak is used; the pre-turn is then less well defined. "lobe_open" = that stretch did not close on one side within a limit; the pre-turn / exit / cycle angle of the open side are left empty. The detected windows from Analyze only pick which rotation is a turn; every boundary comes from the motion itself, so these numbers do not change when the detection sliders change.
* **Pre-turn deceleration (g)** - mean slowing down along the direction of travel in the 0.3 s before the turn start (the knee). It comes from the world acceleration, so it is rough; a positive value means the skier is slowing.

**Course model (python/course.py).** Official numbers (IWWF / AWSA): entrance gate to buoy 1 = 27 m, buoy to buoy = 41 m, buoy 6 to exit gate = 27 m, gate to gate = 259 m; skier buoys 11.5 m from the centre line. At 58 km/h one buoy interval is 2.545 s.
* **Buoy labels (Gate, 1-6, Exit)** - the longest run (up to 6) of turns that alternate left/right and are about one buoy interval apart (within 20 %) are buoys 1-6; a turn just before buoy 1 is the gate turn, one after buoy 6 the exit turn. It is a guess from timing; if wrong, pick buoy 1 by hand.
* **Centre-line fix** - the moment the skier crosses the boat's path. The wakes lie about 2.5 m either side, so the crossing is the midpoint of the two biggest vertical-acceleration bumps between two turns (method "wakes"). With fewer than two clear bumps, the time of the largest ski angle is used (method "heading"), typically 0.1-0.2 s late.
* **Course path (top view)** - an ESTIMATE of where the skier was, not GPS: x along the course (0 = the first centre-line fix before buoy 1), y sideways (+ = left of the boat). The skier is placed on a circle (rope length + 0.8 m hand reach) around the boat's pylon; the boat moves at the speed you give; the ski heading says how fast the rope swings out. Between two centre-line fixes a constant heading offset is chosen so the path returns to the centre line at the next fix.
* **Width at the buoy / max width / passed outside** - sideways distance when level with the buoy, the largest sideways distance in that half cycle, and whether the width is outside the 11.5 m buoy ("yes" / "no", or "unclear" within 1 m).
* **Limits.** Assumes a tight rope, a boat on the centre line at constant speed, and that the skier travels where the ski points. Slack rope, side-slip, wrong boat speed or rope length add error. On the SYNTHETIC pass (not generated from the rope model) the sideways error was about 0.4 m RMS and width at the buoy within 0.6 m, but the along-course position was off by about 1 m RMS; real water will do worse. Real validation needs slow-motion video (tap the ski on camera to sync) or GPS, and the board needs a mounting calibration for edge and pitch.

**Advice (EXPERIMENTAL) - python/turn_advice.py.** Fixed rules, not a trained model, and not validated. They compare a turn with your own other turns and with ski-specific notes taken from published ski descriptions. Each tip has a level: **good** = fine or just informational; **try** = worth experimenting with; **watch** = one of the biggest differences from your own pattern. Skis available: Simple board (generic shape), D3 NEO III, D3 ION 4, Radar Vapor Pro Build 2027; the 3D shapes come from published or estimated dimensions (about +-4 %), with no brand artwork.

## Cautions that apply to everything
* **Calibration does not remove all error.** Gyro bias drifts with temperature (hence CALIBRATE before each session); the accelerometer has offset/scale errors of order 0.01–0.05 g; a mounting estimate has its own few-degree uncertainty.
* **Vibration and impacts** can exceed the sensor's range (flags 4 and 8 mark clipped rows) and the 100 Hz sampling cannot resolve them. Their effect is to add noise to rates and to produce brief large accelerations.
* **Comparing sessions** is only fair when speed, rope length, conditions, sensor mounting, filter and detection settings match. See page 2.
* A synthetic file (made by `make_demo_data.py`) is *invented*; it proves the software works, not that skis behave that way.
