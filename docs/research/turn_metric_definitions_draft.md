## Turn phases and the slalom course (estimates) - python/motion3d.py `turn_phases`, python/course.py

DRAFT for python/DEFINITIONS.md (the lead merges it). Everything here is an ESTIMATE built on the 3D motion rebuild; none of it is validated on the water. Tested on SYNTHETIC data only (demo_data/course_pass/, demo run B, an in-memory exact turn).

Sign conventions: heading angles are **positive when the nose turns left**; the left turn has a positive heading rate. Heading is relative to the start of the recording and drifts slowly, so trust differences over a second or two.

### The three phases of one buoy turn
The skier splits a buoy turn into two parts, and the measured turn starts at the second:
1. **Pre-turn** - after the wakes the ski rolls onto the new edge and arcs gently toward the buoy. The ski turns slowly (typically 15-50 deg/s).
2. **True turn** - the skier sinks and lets the ski come round. The rotation speeds up sharply (100-250 deg/s).
3. **Exit** - from the end of the true turn to the next edge change: the ski settles onto the new cut.

### Numbers
* **Turn angle (deg)** - the headline number: how far the ski's heading changes about the world vertical during the TRUE TURN only (from the knee to the end of the fast rotation). Signed: + = left. Also given as an absolute value (`turn_angle_abs_deg`). Uses all three gyro axes, so it is right when the ski is on edge.
* **Turn start (the "knee")** - the moment the heading rate stops creeping and starts rising steeply. Found by fitting two connected straight lines to the heading rate between the start of the cycle and its peak; the corner is the knee (the second line must be steeper). It is usually 0.02-0.08 s later than the designed start in the SYNTHETIC tests. **start method**: "knee" = the fit was used; "rise_frac" = the fit was poor (quality below 0.25) or fell outside the window, so the first time the rate reached 35 % of the peak was used instead. You can force "rise_frac".
* **Knee quality (0-1)** - how much better the two-line fit is than one straight line (share of the squared error removed). Near 1: a clear corner. Near 0: no clear corner, treat the start time with care.
* **Turn end** - the first time after the peak that the heading rate falls below 10 % of the peak (or the cycle end, if that comes first).
* **Pre-turn angle / duration** - heading change / time from the start of the cycle to the turn start.
* **Exit angle** - heading change from the turn end to the end of the cycle.
* **Cycle angle** - pre-turn + turn + exit, always exactly the heading change over the whole cycle window. Moving the knee or end threshold moves rotation between the three parts but never changes the cycle angle.
* **Yaw-only angle** - the integral of the ski-frame yaw rate over the same true-turn window, for comparison. On edge it under-reads (about 23 % at 40 deg of edge, 36 % at 50 deg) because part of the turning appears on the pitch gyro. It is not the turn angle.
* **Peak heading rate** (deg/s, signed), **mean / peak edge angle** during the true turn, **peak nose pitch** (signed at the largest value, + = nose up).
* **Turn duration** - turn end minus turn start.

### Cycle window source
The cycle runs from the **previous edge change** to the **next edge change**. An edge change is a zero crossing of the edge angle that is confirmed by the edge exceeding 15 deg on one side and 15 deg on the other (so wake wobble near 0 does not count). **window source "edge"**: both edge changes were found within 6 s. **"lobe"**: they were not (start or end of a recording, or edge angle unreliable), so the stretch of same-sign heading rate around the peak is used instead; the pre-turn is then less well defined.
The detected turn windows from the Analyze page are only used to pick which rotation is a turn. Every boundary comes from the motion itself, so the numbers do **not** change when the detection thresholds change.

### Course model (python/course.py)
Official course numbers (IWWF / AWSA): entrance gate to buoy 1 = 27 m, buoy to buoy = 41 m, buoy 6 to exit gate = 27 m, gate to gate = 259 m; skier buoys 11.5 m from the centre line; gate buoys 1.25 m; boat guides 1.15 m. At 58 km/h one buoy interval is 2.545 s and the whole course takes about 16.08 s.
* **Buoy labels ("Gate", "1"-"6", "Exit")** - the longest run (up to 6) of turns that alternate left/right and are about one buoy interval apart (within 20 %) are buoys 1-6; a turn 0.8-1.6 intervals before buoy 1 is the gate turn, and one after buoy 6 is the exit turn. It is a guess from timing; if it is wrong, pick which turn is buoy 1 by hand.
* **Centre-line fix** - the moment the skier crosses the boat's path. The two wakes lie about 2.5 m either side of the centre line, so the crossing is the midpoint of the two biggest vertical-acceleration bumps between two turns (method "wakes"). If fewer than two clear bumps are found, the time of the largest ski angle between the turns is used (method "heading"), which is typically 0.1-0.2 s late.
* **Course path (top view)** - an ESTIMATE of where the skier was: x along the course (0 = the entrance gate = the first centre-line fix before buoy 1) and y sideways (+ = left of the boat's path). The skier is placed on a circle of radius rope length + 0.8 m (hand reach) around the boat's pylon; the boat moves down the centre line at the speed you give; the ski heading says how quickly the rope swings out. Heading drifts, so between two centre-line fixes a constant heading offset is chosen so that the path returns to the centre line at the next fix.
* **Width at the buoy / max width / passed outside** - the sideways distance when the skier is level with the buoy, the largest sideways distance in that half cycle, and whether the width is outside the 11.5 m buoy ("yes" / "no", or "unclear" within 1 m of it).

**Limits.** An estimate, not a measurement. It assumes a tight rope, a boat on the centre line at constant speed, and that the skier travels where the ski points. A slack rope at the ball and side-slip (ski pointing differently from the travel direction) add error; so do a wrong boat speed or rope length. On the SYNTHETIC pass (which does not use the rope model) the sideways error was 0.4 m RMS and the width at the buoy within 0.6 m, but the along-course position was off by about 1 m RMS, and real water, slack rope and a drifting heading will do worse. Real validation needs slow-motion video from the boat or a GPS track.
