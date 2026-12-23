"""
course.py - a model of the official slalom course, and a rough ESTIMATE of where the skier was on it.

Pure numpy / pandas / scipy (no streamlit).  Everything returned here is an ESTIMATE, not a measurement.

Course numbers (research notes: docs/research/slalom_pro_turns.md, section 1; IWWF Rules Diagram 1 and the AWSA
Appendix "Official Slalom Course"):
  entrance gate -> buoy 1 = 27 m (dimension A), buoy -> buoy = 41 m (B), buoy 6 -> exit gate = 27 m,
  entrance gate -> exit gate = 259 m (OA); skier (turn) buoys are 11.5 m from the centre line (F),
  gate buoys 1.25 m (E), boat guide buoys 1.15 m (G), pre-gates 55 m before the gates (H).
  Boat speeds (IWWF 14.01 / AWSA 10.06): 58 km/h (36.0 mph) men, 55 km/h (34.2 mph) women, lower steps
  52 (32.3), 49 (30.4), 46 (28.6) km/h.  Rope lengths (IWWF 10.04 f): 15 off 18.25 m ... 44 off 9.50 m.

Coordinates used here: x along the course (0 = entrance gate, buoy j at 27 + 41 (j-1)), y sideways with
+y = LEFT of the boat path (looking in the boat's direction), the same sign as the ski heading (+ = nose left).
Because buoy 1 is on the +y side in the research notes, buoy 1 is on the skier's left in this convention.

Method of the path estimate (course_path): the rope is taken as tight, the boat as on the centre line at constant
speed, and the skier as travelling where the ski points.  With the pylon at (x_p, 0) the skier is at
(-L cos b, L sin b) from it, and the rope angle b obeys  db/dt = v_boat sin(psi) / (L cos(b + psi)),  psi = ski heading
relative to the course.  The heading reference is only relative and drifts, so between two consecutive
centre-line crossings (b = 0 at both) a constant heading offset is found so that the path comes back to y = 0.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import signal

# ---- course dimensions [m] (IWWF Diagram 1 / AWSA Appendix; see module docstring)
GATE_TO_BUOY1_M = 27.0
BUOY_SPACING_M = 41.0
BUOY6_TO_EXIT_M = 27.0
GATE_TO_GATE_M = 259.0
SKIER_BUOY_OFFSET_M = 11.5        # F: skier buoys from the centre line
GATE_BUOY_OFFSET_M = 1.25         # E
GUIDE_BUOY_OFFSET_M = 1.15        # G: boat guides
PRE_GATE_DISTANCE_M = 55.0        # H
BUOY_X_M = [GATE_TO_BUOY1_M + BUOY_SPACING_M * i for i in range(6)]     # 27, 68, 109, 150, 191, 232

# ---- boat speeds [km/h] (IWWF 14.01, AWSA 10.06) and the same in mph
STANDARD_SPEEDS_KMH = {58: 36.0, 55: 34.2, 52: 32.3, 49: 30.4, 46: 28.6}
# ---- official rope lengths [m] (IWWF 10.04 f), keyed by the "off" name
ROPE_LENGTHS_M = {"15 off": 18.25, "22 off": 16.00, "28 off": 14.25, "32 off": 13.00, "35 off": 12.00,
                  "38 off": 11.25, "39.5 off": 10.75, "41 off": 10.25, "43 off": 9.75, "44 off": 9.50}


def buoy_interval_s(speed_kmh: float) -> float:
    """Time between two buoys for a boat at speed_kmh: 41 m / speed (58 km/h -> 2.545 s)."""
    return BUOY_SPACING_M / (float(speed_kmh) / 3.6)


def _turn_times(turns: pd.DataFrame) -> np.ndarray:
    """One time per turn: the heading-rate peak if present, else the middle of the detected window."""
    if "t_peak_s" in turns.columns:
        return turns["t_peak_s"].to_numpy(float)
    return 0.5 * (turns["t_start_s"].to_numpy(float) + turns["t_end_s"].to_numpy(float))


# ------------------------------------------------------------------ buoy labels
def assign_buoys(turns_df: pd.DataFrame, speed_kmh: float, first_buoy_row: int | None = None,
                 tol: float = 0.20) -> pd.DataFrame:
    """Add a `buoy` column ("Gate", "1".."6", "Exit" or "") to a table of turns (ESTIMATE).

    turns_df: one row per turn, sorted by time, with a `direction` column (left / right) and a time
    (`t_peak_s`, or `t_start_s` and `t_end_s`).  Method: the buoys are the longest run (up to 6) of turns that
    alternate left/right and whose spacing is within +-tol (20 %) of buoy_interval_s(speed_kmh); if several
    runs are equally long, the one whose spacings match the interval best wins.  A turn right before buoy 1
    (spacing 0.8-1.6 buoy intervals) is the "Gate" turn, one right after the last buoy is "Exit".
    first_buoy_row: the 0-based POSITION (row number) in turns_df of the turn that you say is buoy 1; the next
    turns are then buoys 2..6 whatever their spacing.  Returns a copy with the new column."""
    out = turns_df.copy()
    n = len(out)
    lab = [""] * n
    if n == 0:
        out["buoy"] = lab
        return out
    tt = _turn_times(out)
    dirs = out["direction"].astype(str).to_numpy() if "direction" in out.columns else np.array([""] * n)
    iv = buoy_interval_s(speed_kmh)
    if first_buoy_row is not None:
        i0 = int(first_buoy_row)
        run = list(range(i0, min(i0 + 6, n)))
    else:
        def ok(i):          # turn i -> i+1 looks like one buoy interval and the direction flips
            return abs((tt[i + 1] - tt[i]) / iv - 1.0) <= tol and dirs[i] != dirs[i + 1]
        best, best_key, i = [], (0, 0.0), 0
        while i < n:
            j = i
            while j + 1 < n and ok(j):
                j += 1
            seg = list(range(i, j + 1))              # a maximal chain of consistent turns
            for a in range(0, max(len(seg) - 5, 1)):     # every window of up to 6 inside it
                w = seg[a:a + 6]
                err = float(sum(abs((tt[k + 1] - tt[k]) / iv - 1.0) for k in w[:-1])) / max(len(w) - 1, 1)
                key = (len(w), -err)
                if len(w) >= 3 and key > best_key:
                    best, best_key = w, key
            i = j + 1
        run = best
    for pos, r in enumerate(run):
        lab[r] = str(pos + 1)
    if run:
        r0, r1 = run[0], run[-1]
        if r0 - 1 >= 0 and 0.8 <= (tt[r0] - tt[r0 - 1]) / iv <= 1.6 and not lab[r0 - 1]:
            lab[r0 - 1] = "Gate"
        if len(run) == 6 and r1 + 1 < n and 0.8 <= (tt[r1 + 1] - tt[r1]) / iv <= 1.6 and not lab[r1 + 1]:
            lab[r1 + 1] = "Exit"
    out["buoy"] = lab
    return out


# ------------------------------------------------------------------ centre-line crossings
def wake_centre_times(tl_or_motion, turns_df: pd.DataFrame) -> pd.DataFrame:
    """For each gap between two consecutive turns, the time the skier crossed the boat's centre line (ESTIMATE).

    tl_or_motion: the motion3d table (needs t_s, az_w_g, heading_deg) or a ski_core Timeline (a_vert_g is used;
    no heading then, so only the wake method works).
    Method "wakes": the skier hits two wakes close to the centre line (about 2.5 m either side), two vertical-
    acceleration bumps about 0.3 s apart; the crossing time is the midpoint of the two strongest bumps in the gap.
    Fallback "heading" (fewer than two clear bumps): the time of the largest |heading - mean heading of the gap|,
    because the ski angle is largest near the wakes; this is typically 0.1-0.2 s AFTER the crossing.
    Gaps run from the end of one turn (t_turn_end_s, else t_end_s) to the start of the next (t_turn_start_s, else
    t_start_s); after the last turn the gap runs to the end of the data (wake method only).  Returns a DataFrame: after_turn (row position of the turn before the gap), t_s, method,
    t_wake1_s, t_wake2_s (NaN for the fallback)."""
    cols = ["after_turn", "t_s", "method", "t_wake1_s", "t_wake2_s"]
    d = tl_or_motion.df if hasattr(tl_or_motion, "df") else tl_or_motion
    t = d["t_s"].to_numpy(float)
    if "az_w_g" in d.columns:
        az = d["az_w_g"].to_numpy(float)
    else:
        az = d["a_vert_g"].to_numpy(float) - 1.0
    hd = d["heading_deg"].to_numpy(float) if "heading_deg" in d.columns else None
    fs = 1.0 / float(np.median(np.diff(t)))
    az = np.where(np.isfinite(az), az, 0.0)
    if len(az) > 40:                                     # remove slow trends so only the bumps remain
        sos = signal.butter(2, 2.0, btype="high", fs=fs, output="sos")
        azh = signal.sosfiltfilt(sos, az)
    else:
        azh = az - np.mean(az)
    e_col = "t_turn_end_s" if "t_turn_end_s" in turns_df.columns else "t_end_s"
    s_col = "t_turn_start_s" if "t_turn_start_s" in turns_df.columns else "t_start_s"
    ends, starts = turns_df[e_col].to_numpy(float), turns_df[s_col].to_numpy(float)
    rows = []
    gaps = [(i, ends[i], starts[i + 1]) for i in range(len(turns_df) - 1)]
    if len(turns_df):
        gaps.append((len(turns_df) - 1, ends[-1], float(t[-1])))      # after the last turn: up to the end of the data
    for i, g0, g1 in gaps:
        if not (g1 > g0):
            continue
        m = np.flatnonzero((t >= g0) & (t <= g1))
        if len(m) < 5:
            continue
        pk, pr = signal.find_peaks(azh[m], prominence=0.25, distance=max(int(0.1 * fs), 1))
        done = False
        if len(pk) >= 2:
            top = np.argsort(pr["prominences"])[::-1][:2]
            tw = np.sort(t[m][pk[top]])
            if 0.08 <= tw[1] - tw[0] <= 0.7:
                rows.append((i, float(0.5 * (tw[0] + tw[1])), "wakes", float(tw[0]), float(tw[1])))
                done = True
        if not done and hd is not None and i < len(turns_df) - 1:
            h = hd[m]
            if np.isfinite(h).any():
                k = int(np.nanargmax(np.abs(h - np.nanmean(h))))
                rows.append((i, float(t[m][k]), "heading", np.nan, np.nan))
    return pd.DataFrame(rows, columns=cols)


# ------------------------------------------------------------------ path estimate
def _integrate_beta(t, psi, i0, i1, L, vb, beta0=0.0):
    """Integrate db/dt = vb sin(psi) / (L cos(b + psi)) from sample i0 to i1 (step +1 or -1).  Returns beta array
    for the samples i0..i1 (inclusive, in that order).  Midpoint rule; denominator guarded.
    LIMIT: the guard cos(beta + psi) >= 0.2 caps the rope-angle rate, so at very large rope angles (beta + psi
    beyond about 78 deg) the integration is deliberately slowed and the path is distorted there."""
    step = 1 if i1 >= i0 else -1
    idx = list(range(i0, i1 + step, step))
    b = np.empty(len(idx))
    b[0] = beta0
    for k in range(1, len(idx)):
        a, c = idx[k - 1], idx[k]
        dt = t[c] - t[a]
        pa, pc = psi[a], psi[c]
        f1 = vb * math.sin(pa) / (L * max(math.cos(b[k - 1] + pa), 0.2))
        bm = b[k - 1] + 0.5 * dt * f1
        pm = 0.5 * (pa + pc)
        f2 = vb * math.sin(pm) / (L * max(math.cos(bm + pm), 0.2))
        b[k] = b[k - 1] + dt * f2
    return b


def _segment_offset(t, h_rad, i0, i1, L, vb):
    """Constant heading offset (rad) so that beta returns to 0 at sample i1 (bisection).  Returns (offset, ok)."""
    def end(off):
        return _integrate_beta(t, h_rad + off, i0, i1, L, vb)[-1]
    lo, hi = math.radians(-70), math.radians(70)
    flo, fhi = end(lo), end(hi)
    if flo * fhi > 0:
        return (lo if abs(flo) < abs(fhi) else hi), False
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        fm = end(mid)
        if flo * fm <= 0:
            hi, fhi = mid, fm
        else:
            lo, flo = mid, fm
    return 0.5 * (lo + hi), True


def course_path(motion: pd.DataFrame, turns_df: pd.DataFrame, speed_kmh: float, rope_m: float, *,
                reach_m: float = 0.8, centre_times=None, margin_m: float = 1.0):
    """ESTIMATE the skier's path on the course (top view) from the heading and the rope model.

    Returns (path, buoys):
      path   t_s, x_m, y_m, beta_deg (rope angle, + = skier on the left), segment (index of the centre-line
             segment used, -1 = extrapolated before the first / after the last fix), reliable (False where the
             offset search failed).  x = along the course, 0 = entrance gate; y = sideways, + = left.
      buoys  one row per labelled turn (buoy 1..6, plus Gate / Exit): buoy, t_s (time the skier is level with the
             buoy, or the turn peak if x is not defined), width_at_buoy_m (|y| there), max_width_m (largest |y|
             between the centre-line crossings either side of the turn), outside ("yes" / "no" / "unclear": the
             width compared with the 11.5 m buoy offset, with +-margin_m of doubt), side ("left"/"right").
    Model (see module docstring): skier on a circle of radius L = rope_m + reach_m around the pylon, which moves down
    the centre line at the boat speed; the ski heading relative to the course sets how fast the rope angle changes;
    a constant heading offset per segment between two centre-line fixes removes the drift.
    LIMITS: it assumes a tight rope, a boat on the centre line at constant speed and travel direction = ski heading
    (side-slip and slack rope at the ball add error), and needs the right boat speed and rope length.  The x anchor is
    the first centre-line crossing before buoy 1 (the entrance gate); without buoy labels the first crossing is used.
    centre_times: array of centre-line crossing times (default: wake_centre_times()).  Not validated on the water."""
    t = motion["t_s"].to_numpy(float)
    hd = motion["heading_deg"].to_numpy(float)
    ok = np.isfinite(hd) & np.isfinite(t)
    t, hd = t[ok], hd[ok]
    cols = ["t_s", "x_m", "y_m", "beta_deg", "segment", "reliable"]
    bcols = ["buoy", "t_s", "width_at_buoy_m", "max_width_m", "outside", "side"]
    L = float(rope_m) + float(reach_m)
    vb = float(speed_kmh) / 3.6
    if "buoy" not in turns_df.columns:
        turns_df = assign_buoys(turns_df, speed_kmh)
    if centre_times is None:
        wc = wake_centre_times(motion, turns_df)
        fixes = wc["t_s"].to_numpy(float)
    else:
        fixes = np.sort(np.asarray(centre_times, dtype=float))
    if len(fixes) < 2 or len(t) < 20:
        return pd.DataFrame(columns=cols), pd.DataFrame(columns=bcols)
    h_rad = np.radians(hd)
    idx = np.searchsorted(t, fixes)
    idx = np.clip(idx, 0, len(t) - 1)
    beta = np.full(len(t), np.nan)
    seg_id = np.full(len(t), -1)
    reliable = np.zeros(len(t), bool)
    offs = []
    for k in range(len(idx) - 1):
        i0, i1 = int(idx[k]), int(idx[k + 1])
        if i1 - i0 < 10:
            offs.append((0.0, False))
            continue
        off, good = _segment_offset(t, h_rad, i0, i1, L, vb)
        offs.append((off, good))
        bb = _integrate_beta(t, h_rad + off, i0, i1, L, vb)
        beta[i0:i1 + 1] = bb
        seg_id[i0:i1 + 1] = k
        reliable[i0:i1 + 1] = good
    # extrapolate before the first and after the last fix with the neighbouring segment's offset
    if offs:
        i0 = int(idx[0])
        if i0 > 0:
            beta[:i0 + 1] = _integrate_beta(t, h_rad + offs[0][0], i0, 0, L, vb)[::-1]
            reliable[:i0] = offs[0][1]
        i1 = int(idx[-1])
        if i1 < len(t) - 1:
            beta[i1:] = _integrate_beta(t, h_rad + offs[-1][0], i1, len(t) - 1, L, vb)
            reliable[i1 + 1:] = offs[-1][1]
    # x anchor: the first centre crossing before buoy 1 is the entrance gate
    lab = turns_df["buoy"].astype(str).to_numpy()
    tt_turn = _turn_times(turns_df)
    anchor = float(fixes[0])
    if "1" in lab:
        t1 = float(tt_turn[list(lab).index("1")])
        before = fixes[fixes < t1]
        if len(before):
            anchor = float(before[-1])
    x = L + vb * (t - anchor) - L * np.cos(beta)
    y = L * np.sin(beta)
    path = pd.DataFrame({"t_s": t, "x_m": x, "y_m": y, "beta_deg": np.degrees(beta), "segment": seg_id,
                         "reliable": reliable})
    path.attrs["note"] = ("ESTIMATE: rope-model path (tight rope, boat on the centre line, travel = ski heading); "
                          "x = 0 at the first centre-line crossing before buoy 1.")
    rows = []
    for r, (lb, tp) in enumerate(zip(lab, tt_turn)):
        if lb in ("", "nan"):
            continue
        # half-cycle around this turn: the centre-line fixes either side
        lo = fixes[fixes < tp]
        hi = fixes[fixes > tp]
        m = np.ones(len(t), bool)
        if len(lo):
            m &= t >= lo[-1]
        if len(hi):
            m &= t <= hi[0]
        m &= np.isfinite(y)
        if not m.any():
            continue
        yy = y[m]
        width_max = float(np.max(np.abs(yy)))
        side = "left" if yy[int(np.argmax(np.abs(yy)))] > 0 else "right"
        tb, wb = float(tp), np.nan
        if lb.isdigit():
            xb = BUOY_X_M[int(lb) - 1]
            tm, xm = t[m], x[m]
            if xm.min() <= xb <= xm.max():
                k = int(np.argmin(np.abs(xm - xb)))
                tb = float(tm[k])
                wb = float(abs(yy[k]))
        if not np.isfinite(wb):
            wb = float(abs(np.interp(tp, t[np.isfinite(y)], y[np.isfinite(y)])))
        if lb.isdigit():
            outside = "yes" if wb >= SKIER_BUOY_OFFSET_M + margin_m else \
                      "no" if wb <= SKIER_BUOY_OFFSET_M - margin_m else "unclear"
        else:
            outside = ""
        rows.append({"buoy": lb, "t_s": tb, "width_at_buoy_m": wb, "max_width_m": width_max,
                     "outside": outside, "side": side})
    return path, pd.DataFrame(rows, columns=bcols)
