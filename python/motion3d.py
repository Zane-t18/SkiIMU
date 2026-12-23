"""
motion3d.py - map the ski's full 3D motion from a processed Timeline (ESTIMATE, not a measurement).

Why this exists
  The turn detector looks at the SKI-frame yaw rate only (rotation about the ski's own "up" axis).
  When the ski is on edge (rolled by phi, about 40 deg), a change of heading about the WORLD vertical
  shows up partly as ski-frame yaw rate (proportional to cos(phi)) and partly as ski-frame pitch rate
  (proportional to sin(phi)).  So the ski-frame yaw rate under-reads the real heading change.  This
  module rebuilds the ski's 3D orientation so both can be compared.  It does not change any
  ski_core number.

What it does, in plain English
  1. motion_from_timeline()  Starts from the ski's tilt while it stood still at the start, then follows the
     gyroscopes (rotation rates) from sample to sample.  The accelerometer is used only to nudge the
     "which way is up" estimate back, and ONLY while the ski is not accelerating hard (|a| close to 1 g).
     Result per sample: orientation (quaternion), world heading, heading rate, edge angle, nose pitch,
     and acceleration in world axes with gravity removed.
  2. turn_table()  For each detected turn: world heading change vs the integral of the ski-frame yaw rate.
  3. short_path()  A ROUGH position sketch inside one short window (double integration of acceleration).

World frame: Z = up; X = the direction the ski's nose pointed at the START of the recording (so heading is
RELATIVE, 0 at the start, +heading = nose turns LEFT / counter-clockwise seen from above).  Y = left of that.
The magnetometer is NOT used, so there is no compass heading.

Limits (all of these are honest, not hidden)
  * Orientation is good for seconds up to about a minute; heading drifts slowly (gyro noise/bias).
  * Heading is only defined while the ski's nose is not pointing straight up or down.
  * Without a mounting calibration the sensor axes are assumed to be the ski axes; if the board is mounted
    differently, every angle here is wrong.
  * Position (short_path) is rough and drifts within seconds: see short_path().
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ski_core import lowpass_zero_phase

G_MS2 = 9.80665
MAG_TODO = ("TODO (magnetometer): an absolute heading needs hard-iron / soft-iron calibration of the "
            "magnetometer first (mx_uT, my_uT, mz_uT are in the CSV). Until then heading is relative.")


# ------------------------------------------------------------------ small quaternion helpers
def _qmul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw)


def _qnorm(q):
    n = math.sqrt(q[0] ** 2 + q[1] ** 2 + q[2] ** 2 + q[3] ** 2)
    return (q[0] / n, q[1] / n, q[2] / n, q[3] / n)


def quat_from_euler(roll_rad: float, pitch_rad: float, yaw_rad: float):
    """Z-Y-X Euler angles (same convention as ski_core: roll about X, pitch about Y, yaw about Z) -> quaternion
    (w, x, y, z) that rotates ski-frame vectors into world-frame vectors."""
    cr, sr = math.cos(roll_rad / 2), math.sin(roll_rad / 2)
    cp, sp = math.cos(pitch_rad / 2), math.sin(pitch_rad / 2)
    cy, sy = math.cos(yaw_rad / 2), math.sin(yaw_rad / 2)
    return (cr * cp * cy + sr * sp * sy, sr * cp * cy - cr * sp * sy,
            cr * sp * cy + sr * cp * sy, cr * cp * sy - sr * sp * cy)


def rotation_matrices(q: np.ndarray) -> np.ndarray:
    """(N,4) quaternions (w,x,y,z) -> (N,3,3) ski-to-world rotation matrices (NaN rows stay NaN)."""
    w, x, y, z = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    R = np.empty((len(q), 3, 3))
    R[:, 0, 0] = 1 - 2 * (y * y + z * z); R[:, 0, 1] = 2 * (x * y - w * z); R[:, 0, 2] = 2 * (x * z + w * y)
    R[:, 1, 0] = 2 * (x * y + w * z); R[:, 1, 1] = 1 - 2 * (x * x + z * z); R[:, 1, 2] = 2 * (y * z - w * x)
    R[:, 2, 0] = 2 * (x * z - w * y); R[:, 2, 1] = 2 * (y * z + w * x); R[:, 2, 2] = 1 - 2 * (x * x + y * y)
    return R


def _fill(x: np.ndarray) -> np.ndarray:
    """Replace NaN by linear interpolation (only used so the low-pass filters can run)."""
    x = np.asarray(x, dtype=float).copy()
    for j in range(x.shape[1] if x.ndim == 2 else 1):
        col = x[:, j] if x.ndim == 2 else x
        ok = np.isfinite(col)
        if ok.any() and not ok.all():
            col[~ok] = np.interp(np.flatnonzero(~ok), np.flatnonzero(ok), col[ok])
    return x


# ------------------------------------------------------------------ the attitude filter
def attitude_filter(t, gyro_dps, acc_g, tau_s=3.0, gate_g=0.15, leadin_s=1.0, use_mag=False):
    """Mahony-style quaternion filter.  gyro_dps (N,3) and acc_g (N,3) are in the SKI frame (X forward,
    Y left, Z up); rows with NaN are skipped (orientation held, output NaN).

    Each step: rotate the orientation by the gyro rate, and (only if | |a| - 1 g | < gate_g) add a small
    correction proportional to the cross product of the measured and the predicted "up" direction.  The
    gain is 1/tau_s, so a tilt error shrinks with time constant tau_s (default 3 s, same as ski_core).
    Start: roll/pitch from the mean acceleration of the first leadin_s seconds (assumed still), heading 0.

    Returns (q (N,4) as w,x,y,z, trusted (N,) 0/1, note).  Magnetometer correction is intentionally not
    implemented (use_mag must be False): see MAG_TODO.
    """
    if use_mag:
        raise NotImplementedError(MAG_TODO)
    t = np.asarray(t, float)
    n = len(t)
    q_out = np.full((n, 4), np.nan)
    trusted = np.zeros(n)
    fin = np.isfinite(gyro_dps).all(axis=1) & np.isfinite(acc_g).all(axis=1)
    if not fin.any():
        return q_out, trusted, "no valid samples"
    i0 = int(np.argmax(fin))
    dt_nom = float(np.median(np.diff(t)))
    k = max(int(leadin_s / dt_nom), 1)
    seg = acc_g[i0:i0 + k]
    seg = seg[np.isfinite(seg).all(axis=1)]
    a0 = seg.mean(axis=0)
    amag0 = float(np.linalg.norm(a0))
    still = abs(amag0 - 1) < 0.1 and bool(np.all(np.nanstd(acc_g[i0:i0 + k], axis=0) < 0.05))
    phi0 = math.atan2(a0[1], a0[2])
    theta0 = math.atan2(-a0[0], math.hypot(a0[1], a0[2]))
    q = quat_from_euler(phi0, theta0, 0.0)
    kp = 1.0 / max(tau_s, 1e-6)
    d2r = math.pi / 180.0
    last_t = t[i0]
    for i in range(i0, n):
        if not fin[i]:
            continue
        dt = t[i] - last_t
        last_t = t[i]
        wx, wy, wz = gyro_dps[i] * d2r
        ax, ay, az = acc_g[i]
        amag = math.sqrt(ax * ax + ay * ay + az * az)
        ok = abs(amag - 1.0) < gate_g
        if i > i0 and dt > 0:
            if ok and amag > 1e-6:
                w_, x_, y_, z_ = q
                vx = 2 * (x_ * z_ - w_ * y_)               # predicted "up" in ski axes
                vy = 2 * (y_ * z_ + w_ * x_)
                vz = w_ * w_ - x_ * x_ - y_ * y_ + z_ * z_
                mx, my, mz = ax / amag, ay / amag, az / amag
                wx += kp * (my * vz - mz * vy)             # measured x predicted
                wy += kp * (mz * vx - mx * vz)
                wz += kp * (mx * vy - my * vx)
            ang = math.sqrt(wx * wx + wy * wy + wz * wz) * dt
            if ang > 1e-12:
                s = math.sin(ang / 2) / (ang / dt) * 1.0
                dq = (math.cos(ang / 2), wx * s, wy * s, wz * s)
            else:
                dq = (1.0, 0.5 * wx * dt, 0.5 * wy * dt, 0.5 * wz * dt)
            q = _qnorm(_qmul(q, dq))
        q_out[i] = q
        trusted[i] = 1.0 if ok else 0.0
    note = ("initial tilt from a stationary lead-in" if still else
            "initial tilt taken from a MOVING start (first angles unreliable)")
    return q_out, trusted, note


# ------------------------------------------------------------------ Timeline -> motion
def motion_from_timeline(tl, tau_s=None, gate_g=None, acc_lowpass_hz=4.0, rate_smooth_hz=10.0,
                         leadin_s=1.0, use_mag=False) -> pd.DataFrame:
    """Rebuild the ski's 3D motion from a ski_core Timeline (ESTIMATE).

    Uses the Timeline's ski-frame, bias-corrected, filtered rates (roll/pitch/yaw_rate_dps) and
    accelerations (a_long_g, a_lat_g, a_vert_g).  The accelerometer reference for "up" is smoothed a further
    acc_lowpass_hz (4 Hz, as process_session does for its tilt).  tau_s / gate_g default to the Timeline's
    own orient_tau_s / orient_gate_g, so the gate matches the dashboard's orientation estimate.

    Columns of the returned table (one row per Timeline sample, NaN where the data were missing):
      t_s                       time since session START [s]
      qw qx qy qz               orientation: rotates ski-frame vectors into the world frame
      heading_deg               world heading of the ski's long (nose) axis projected on the horizontal plane,
                                unwrapped (no 360 jumps), 0 at the start; POSITIVE = nose turns LEFT
      heading_rate_dps          time derivative of heading_deg, lightly smoothed (rate_smooth_hz)
      edge_deg                  rotation about the ski's long axis relative to the horizontal;
                                POSITIVE = RIGHT edge down (same sign as ski_core roll_deg)
      nose_pitch_deg            POSITIVE = nose UP (note: opposite sign to ski_core pitch_deg, where + = nose down)
      ax_w_g ay_w_g az_w_g      acceleration in WORLD axes with gravity removed [g] (x = start heading, z = up)
      roll_rate_body_dps, pitch_rate_body_dps, yaw_rate_body_dps   the ski-frame rates, for comparison
      acc_trusted               1 where the accelerometer was allowed to correct the tilt
      valid                     False where the Timeline had no data
    """
    d = tl.df
    fs = float(tl.fs)
    cfg = getattr(tl, "cfg", None)
    tau_s = float(tau_s if tau_s is not None else getattr(cfg, "orient_tau_s", 3.0))
    gate_g = float(gate_g if gate_g is not None else getattr(cfg, "orient_gate_g", 0.15))
    t = d["t_s"].to_numpy(float)
    gyr = d[["roll_rate_dps", "pitch_rate_dps", "yaw_rate_dps"]].to_numpy(float)
    acc = d[["a_long_g", "a_lat_g", "a_vert_g"]].to_numpy(float)
    fin = np.isfinite(gyr).all(axis=1) & np.isfinite(acc).all(axis=1)
    fc = min(acc_lowpass_hz, 0.45 * fs)
    if fin.any():
        af = _fill(acc)
        acc_ref = np.column_stack([lowpass_zero_phase(af[:, j], fs, fc, 4) for j in range(3)])
    else:
        acc_ref = acc
    acc_ref = np.where(fin[:, None], acc_ref, np.nan)

    q, trusted, note = attitude_filter(t, gyr, acc_ref, tau_s, gate_g, leadin_s, use_mag)
    R = rotation_matrices(q)
    n = len(t)
    out = pd.DataFrame({"t_s": t})
    for j, c in enumerate(("qw", "qx", "qy", "qz")):
        out[c] = q[:, j]
    ok = np.isfinite(q).all(axis=1)
    head = np.full(n, np.nan)
    if ok.any():
        raw = np.arctan2(R[ok, 1, 0], R[ok, 0, 0])
        h = np.degrees(np.unwrap(raw))
        head[ok] = h - h[0]
    out["heading_deg"] = head
    hr = np.full(n, np.nan)
    if ok.sum() > 10:
        hf = _fill(np.where(ok, head, np.nan))
        r = np.gradient(hf, t)
        r = lowpass_zero_phase(r, fs, min(rate_smooth_hz, 0.45 * fs), 2)
        hr = np.where(ok, r, np.nan)
    out["heading_rate_dps"] = hr
    out["edge_deg"] = np.degrees(np.arctan2(R[:, 2, 1], R[:, 2, 2]))
    out["nose_pitch_deg"] = np.degrees(np.arcsin(np.clip(R[:, 2, 0], -1, 1)))
    f = np.where(fin[:, None], acc, np.nan)
    aw = np.einsum("nij,nj->ni", R, f)
    out["ax_w_g"], out["ay_w_g"], out["az_w_g"] = aw[:, 0], aw[:, 1], aw[:, 2] - 1.0
    out["roll_rate_body_dps"] = gyr[:, 0]
    out["pitch_rate_body_dps"] = gyr[:, 1]
    out["yaw_rate_body_dps"] = gyr[:, 2]
    out["acc_trusted"] = trusted
    out["valid"] = ok
    out.attrs["notes"] = [note, "heading is relative to the start and drifts slowly; no magnetometer used",
                          MAG_TODO]
    return out


# ------------------------------------------------------------------ per-turn comparison
def turn_table(motion: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """One row per detected turn: how far the ski REALLY turned about the world vertical (heading change)
    versus what the ski-frame yaw rate alone says.

    Columns: event_id, direction, t_start_s, t_end_s,
      heading_change_deg   world heading at the end minus at the start of the window
      yaw_integral_deg     integral of the ski-frame yaw rate over the same window (what ski_core calls net_yaw_deg)
      difference_deg       heading_change_deg - yaw_integral_deg  (the part the ski-frame yaw rate misses;
                           for a ski on edge phi this is about (1 - cos phi) of the turn, plus the pitch-rate share)
      peak_heading_rate_dps  signed heading rate at its largest magnitude
      peak_edge_deg        signed edge angle at its largest magnitude
      max_abs_nose_pitch_deg
    """
    cols = ["event_id", "direction", "t_start_s", "t_end_s", "heading_change_deg", "yaw_integral_deg",
            "difference_deg", "peak_heading_rate_dps", "peak_edge_deg", "max_abs_nose_pitch_deg"]
    rows = []
    t = motion["t_s"].to_numpy(float)
    ok = motion["valid"].to_numpy(bool)
    for _, e in events.iterrows():
        t0, t1 = float(e["t_start_s"]), float(e["t_end_s"])
        m = (t >= t0) & (t <= t1) & ok
        if m.sum() < 3:
            continue
        tt = t[ok]
        h0 = float(np.interp(t0, tt, motion["heading_deg"].to_numpy(float)[ok]))
        h1 = float(np.interp(t1, tt, motion["heading_deg"].to_numpy(float)[ok]))
        yr = motion["yaw_rate_body_dps"].to_numpy(float)[m]
        yint = float(np.trapezoid(yr, t[m]) if hasattr(np, "trapezoid") else np.trapz(yr, t[m]))
        hr = motion["heading_rate_dps"].to_numpy(float)[m]
        ed = motion["edge_deg"].to_numpy(float)[m]
        npc = motion["nose_pitch_deg"].to_numpy(float)[m]
        rows.append({"event_id": int(e["event_id"]), "direction": e.get("direction", ""),
                     "t_start_s": t0, "t_end_s": t1, "heading_change_deg": h1 - h0,
                     "yaw_integral_deg": yint, "difference_deg": (h1 - h0) - yint,
                     "peak_heading_rate_dps": float(hr[np.nanargmax(np.abs(hr))]),
                     "peak_edge_deg": float(ed[np.nanargmax(np.abs(ed))]),
                     "max_abs_nose_pitch_deg": float(np.nanmax(np.abs(npc)))})
    return pd.DataFrame(rows, columns=cols)


# ------------------------------------------------------------------ rough position
def short_path(motion: pd.DataFrame, t0: float, t1: float, mode: str = "free", bias_g: float = 0.01):
    """ROUGH path of the ski inside one short window [t0, t1] by integrating the world acceleration twice.

    Returns (path, info).  path columns: t_s, x_m, y_m, z_m (world axes: x = start heading, z = up),
    starting at 0,0,0 and measured in a frame that moves with the ski's velocity at t0 (so straight-line
    boat motion is NOT drawn; only the departure from it).
    mode:
      "free"    start velocity 0 (relative), nothing else assumed.  Best for a whole turn, because a turn
                really does change the velocity vector.
      "detrend" additionally subtract a straight line from the velocity so that it ends where it started.
                This cancels a constant accelerometer bias, but it also cancels any REAL net velocity change,
                so it is only right for windows where the true velocity returns to its start value.
    info: duration_s, error_m (growth ~ 0.5 * bias * g * T^2 for an acceleration bias of bias_g, default
    0.01 g) and a plain-English note.
    Why it is rough: an orientation error of 1 degree leaves 0.017 g of gravity in the "linear" acceleration,
    the 15 Hz filter smooths real bumps, and double integration makes any error grow with time squared:
    0.01 g gives about 0.1 m after 1.5 s but about 5 m after 10 s.  Use it inside ONE turn only.
    """
    t = motion["t_s"].to_numpy(float)
    a = motion[["ax_w_g", "ay_w_g", "az_w_g"]].to_numpy(float)
    m = (t >= t0) & (t <= t1) & np.isfinite(a).all(axis=1)
    cols = ["t_s", "x_m", "y_m", "z_m"]
    if m.sum() < 5:
        return pd.DataFrame(columns=cols), {"duration_s": 0.0, "error_m": float("nan"), "note": "window too short"}
    tt, aa = t[m], a[m] * G_MS2
    dt = np.diff(tt)
    v = np.vstack([np.zeros(3), np.cumsum(0.5 * (aa[1:] + aa[:-1]) * dt[:, None], axis=0)])
    if mode == "detrend":
        v = v - np.outer((tt - tt[0]) / (tt[-1] - tt[0]), v[-1])
    elif mode != "free":
        raise ValueError("mode must be 'free' or 'detrend'")
    p = np.vstack([np.zeros(3), np.cumsum(0.5 * (v[1:] + v[:-1]) * dt[:, None], axis=0)])
    T = float(tt[-1] - tt[0])
    err = 0.5 * bias_g * G_MS2 * T * T
    note = (f"ROUGH estimate (mode '{mode}'): an acceleration error of {bias_g:g} g grows to about {err:.2f} m "
            f"after {T:.1f} s (0.5*b*t^2), and it keeps growing with t^2. Drawn relative to the ski's own "
            "straight-line motion at the start of the window.")
    path = pd.DataFrame({"t_s": tt, "x_m": p[:, 0], "y_m": p[:, 1], "z_m": p[:, 2]})
    return path, {"duration_s": T, "error_m": err, "note": note}


# ================================================================== turn phases (pre-turn / true turn / exit)
# Added for the turn measurement.  Everything below is an ESTIMATE built on the heading rate above.
# Heading rate check: motion_from_timeline() differentiates the heading of the quaternion
# (atan2(R10, R00) = the Z-Y-X Euler yaw psi), so heading_rate_dps equals (q sin(phi) + r cos(phi)) / cos(theta)
# computed from ALL THREE gyro axes (p is not needed), up to the 10 Hz smoothing; tests/checks_turn_course.py
# compares the two numerically.
def _trapz(y, x):
    return float(np.trapezoid(y, x) if hasattr(np, "trapezoid") else np.trapz(y, x))


def _cross_time(t, y, i0, i1, level=0.0):
    """Linear-interpolated time where y crosses `level` between samples i0 and i1 (first crossing after i0)."""
    for k in range(i0, i1):
        a, b = y[k] - level, y[k + 1] - level
        if a == 0:
            return float(t[k])
        if a * b < 0:
            return float(t[k] + (t[k + 1] - t[k]) * a / (a - b))
    return float(t[i1])


def edge_changes(motion: pd.DataFrame, hyst_deg: float = 15.0) -> np.ndarray:
    """Times [s] at which the edge angle goes from one side to the other (ESTIMATE).

    The edge must exceed +hyst_deg on one side AND -hyst_deg on the other, so small wobbles around 0 and wake
    bumps do not count.  The time is the zero crossing of edge_deg between the two confirmed sides (if the
    edge wobbles across 0 several times in between, the crossing with the steepest slope is used).
    A first or last side that is never followed by the opposite side gives no event.  Returns a numpy array."""
    t = motion["t_s"].to_numpy(float)
    e = motion["edge_deg"].to_numpy(float)
    ok = np.isfinite(e) & np.isfinite(t)
    if "valid" in motion.columns:
        ok &= motion["valid"].to_numpy(bool)                  # same mask as turn_phases
    t, e = t[ok], e[ok]
    side = np.where(e > hyst_deg, 1, np.where(e < -hyst_deg, -1, 0))
    conf = np.flatnonzero(side != 0)
    out = []
    for a, b in zip(conf[:-1], conf[1:]):
        if side[a] == side[b]:
            continue
        seg_t, seg_e = t[a:b + 1], e[a:b + 1]
        sc_ = np.flatnonzero(seg_e[:-1] * seg_e[1:] <= 0)
        if len(sc_) == 0:
            continue
        slope = np.abs(seg_e[sc_ + 1] - seg_e[sc_])
        k = int(sc_[int(np.argmax(slope))])
        d = seg_e[k + 1] - seg_e[k]
        out.append(float(seg_t[k] + (seg_t[k + 1] - seg_t[k]) * (0.0 - seg_e[k]) / d) if d != 0 else float(seg_t[k]))
    return np.array(out, dtype=float)


def _hinge_knee(t, y, lo, hi):
    """Continuous two-line ("hinge") least-squares fit of y(t) on samples lo..hi (inclusive).
    y(t) = a + b (t - t0) + c max(0, t - tk) with c > 0 (second line steeper) and the second slope > 0.
    Returns (tk, quality) where quality = 1 - SSE(hinge)/SSE(one line), or (nan, 0) if no admissible knee."""
    tt, yy = t[lo:hi + 1], y[lo:hi + 1]
    n = len(tt)
    if n < 8:
        return float("nan"), 0.0
    x = tt - tt[0]
    A1 = np.column_stack([np.ones(n), x])
    c1, *_ = np.linalg.lstsq(A1, yy, rcond=None)
    sse1 = float(np.sum((yy - A1 @ c1) ** 2))
    best = (float("inf"), float("nan"))
    for k in range(3, n - 2):
        tk = x[k]
        A = np.column_stack([np.ones(n), x, np.maximum(0.0, x - tk)])
        co, *_ = np.linalg.lstsq(A, yy, rcond=None)
        if co[2] <= 0 or co[1] + co[2] <= 0:
            continue
        sse = float(np.sum((yy - A @ co) ** 2))
        if sse < best[0]:
            best = (sse, float(tt[0] + tk))
    if not np.isfinite(best[1]):
        return float("nan"), 0.0
    q = 1.0 - best[0] / sse1 if sse1 > 1e-12 else 0.0
    return best[1], float(max(0.0, min(1.0, q)))


def turn_phases(motion: pd.DataFrame, events: pd.DataFrame, *, start_method: str = "knee",
                rise_frac: float = 0.35, end_frac: float = 0.10, ec_hyst_deg: float = 15.0,
                use_edge: bool = True, max_cycle_s: float = 6.0, min_knee_quality: float = 0.25) -> pd.DataFrame:
    """Split each turn into PRE-TURN, TRUE TURN and EXIT (ESTIMATE; heading angles are relative and drift slowly).

    The measured turn starts at the TRUE TURN (the skier sinks and the ski comes round), not at the edge change.
    `events` (a detector table or manual events) are only SEEDS: for each one the largest |heading rate| inside
    the event marks which rotation lobe is a turn.  Every window boundary then comes from the motion itself, so
    the numbers do not change when the detection thresholds change.

    Per seed:
      cycle window   previous edge change before the peak -> next edge change after it (edge_changes(), needs
                     both within max_cycle_s; window_source "edge"); otherwise the rotation lobe around the peak
                     (heading-rate zero crossings, small hysteresis; window_source "lobe").
      true-turn start  start_method "knee": hinge fit of the heading rate on [cycle start, peak] (see
                     _hinge_knee); falls back to the first time the rate reaches rise_frac x peak when the fit is
                     poor (knee_quality < min_knee_quality) or the knee lies outside the window.  start_method
                     "rise_frac": always the fallback.  The column start_method says which one was used.
      true-turn end  first time after the peak where |rate| < end_frac x peak, or the cycle end if earlier.
    Angles are world-heading changes (positive = nose turns left).  pre + turn + exit = cycle exactly.

    Columns: event_id, t_cycle_start_s, t_turn_start_s, t_peak_s, t_turn_end_s, t_cycle_end_s, direction,
      turn_angle_deg (signed, the headline number), turn_angle_abs_deg, pre_turn_angle_deg, exit_angle_deg,
      cycle_angle_deg, yaw_only_angle_deg (integral of the ski-frame yaw rate over the same window, for comparison),
      turn_duration_s, pre_turn_duration_s, peak_heading_rate_dps, mean_edge_deg, peak_edge_deg (signed, at the
      largest |edge|), peak_nose_pitch_deg (signed, at the largest |pitch|), start_method, knee_quality,
      window_source ("edge", "lobe", or "lobe_open" = the lobe was not closed within max_cycle_s / 2 of the peak on
      one side; pre-turn / exit / cycle angle of the open side are NaN).
    df.attrs["skipped_seeds"] = how many seeds could not be measured (no peak or no window)."""
    cols = ["event_id", "t_cycle_start_s", "t_turn_start_s", "t_peak_s", "t_turn_end_s", "t_cycle_end_s",
            "direction", "turn_angle_deg", "turn_angle_abs_deg", "pre_turn_angle_deg", "exit_angle_deg",
            "cycle_angle_deg", "yaw_only_angle_deg", "turn_duration_s", "pre_turn_duration_s",
            "peak_heading_rate_dps", "mean_edge_deg", "peak_edge_deg", "peak_nose_pitch_deg", "start_method",
            "knee_quality", "window_source"]
    if start_method not in ("knee", "rise_frac"):
        raise ValueError("start_method must be 'knee' or 'rise_frac'")
    ok = motion["valid"].to_numpy(bool) & np.isfinite(motion["heading_rate_dps"].to_numpy(float))
    if ok.sum() < 20 or len(events) == 0:
        empty = pd.DataFrame(columns=cols)
        empty.attrs["skipped_seeds"] = 0
        return empty
    skipped = 0
    t = motion["t_s"].to_numpy(float)[ok]
    hr = motion["heading_rate_dps"].to_numpy(float)[ok]
    hd = motion["heading_deg"].to_numpy(float)[ok]
    edge = motion["edge_deg"].to_numpy(float)[ok]
    npit = motion["nose_pitch_deg"].to_numpy(float)[ok]
    yr = np.nan_to_num(motion["yaw_rate_body_dps"].to_numpy(float)[ok])
    ycum = np.concatenate([[0.0], np.cumsum(0.5 * (yr[1:] + yr[:-1]) * np.diff(t))])
    ecs = edge_changes(motion, ec_hyst_deg) if use_edge else np.array([])
    H = lambda x: float(np.interp(x, t, hd))
    rows = []
    for _, ev in events.iterrows():
        t0, t1 = float(ev["t_start_s"]), float(ev["t_end_s"])
        m = np.flatnonzero((t >= t0) & (t <= t1))
        if len(m) < 3:
            skipped += 1
            continue
        sg = ev.get("sign", np.nan)
        sg = float(sg) if sg is not None and np.isfinite(sg) and sg != 0 else 0.0
        seg = hr[m] * sg if sg else np.abs(hr[m])
        ip = int(m[int(np.argmax(seg))])
        peak = float(hr[ip])
        if abs(peak) < 1e-6:
            skipped += 1
            continue
        s = 1.0 if peak > 0 else -1.0
        y = s * hr
        tp = float(t[ip])
        # ---- cycle window
        hyst = max(3.0, 0.03 * abs(peak))
        c0 = c1 = None
        open0 = open1 = False
        if len(ecs):
            prev, nxt = ecs[ecs < tp], ecs[ecs > tp]
            if len(prev) and len(nxt) and (nxt[0] - prev[-1]) <= max_cycle_s and tp - prev[-1] <= max_cycle_s:
                c0, c1, src = float(prev[-1]), float(nxt[0]), "edge"
        if c0 is None:
            neg = np.flatnonzero(y[:ip] < -hyst)
            if len(neg):
                j = int(neg[-1])
                i2 = j + int(np.argmax(y[j:ip + 1] >= 0))
                c0 = _cross_time(t, y, j, i2)
            else:
                c0, open0 = float(t[0]), True
            pos = np.flatnonzero(y[ip:] < -hyst)
            if len(pos):
                j = ip + int(pos[0])                       # first confirmed sample on the other side
                k = ip + int(np.flatnonzero(y[ip:j + 1] >= 0)[-1])      # last sample still >= 0 before it
                c1 = _cross_time(t, y, k, min(k + 1, len(t) - 1))
            else:
                c1, open1 = float(t[-1]), True
            # an isolated lobe must not swallow the whole recording: at most max_cycle_s/2 either side of the peak
            half = 0.5 * max_cycle_s
            if c0 < tp - half:
                c0, open0 = tp - half, True
            if c1 > tp + half:
                c1, open1 = tp + half, True
            src = "lobe_open" if (open0 or open1) else "lobe"
        if not (c0 < tp < c1):
            skipped += 1
            continue
        # ---- true-turn start
        i_c0 = int(np.searchsorted(t, c0))
        knee, q, used = float("nan"), 0.0, "rise_frac"
        if start_method == "knee":
            knee, q = _hinge_knee(t, y, i_c0, ip)
            if np.isfinite(knee) and q >= min_knee_quality and c0 <= knee < tp:
                used = "knee"
            else:
                knee = float("nan")
        if used != "knee":
            thr = rise_frac * abs(peak)
            idx = np.flatnonzero(y[i_c0:ip + 1] >= thr)
            if len(idx):
                k = i_c0 + int(idx[0])
                knee = _cross_time(t, y - thr, k - 1, k) if k > i_c0 else float(t[k])
            else:
                knee = float(t[ip])
        # ---- true-turn end
        thr = end_frac * abs(peak)
        after = np.flatnonzero(y[ip:] < thr)
        te = float(_cross_time(t, y - thr, ip + int(after[0]) - 1, ip + int(after[0]))) if len(after) and after[0] > 0 else c1
        te = min(te, c1)
        # ---- angles and summaries
        pre, turn, ext = H(knee) - H(c0), H(te) - H(knee), H(c1) - H(te)
        if src == "lobe_open":                       # a side that never closed has no meaningful pre / exit value
            pre = float("nan") if open0 else pre
            ext = float("nan") if open1 else ext
        yawonly = float(np.interp(te, t, ycum) - np.interp(knee, t, ycum))
        w = np.flatnonzero((t >= knee) & (t <= te))
        if len(w) < 2:
            w = np.array([ip])
        ed, pc = edge[w], npit[w]
        rows.append({
            "event_id": int(ev["event_id"]) if "event_id" in ev and np.isfinite(ev["event_id"]) else len(rows) + 1,
            "t_cycle_start_s": c0, "t_turn_start_s": knee, "t_peak_s": tp, "t_turn_end_s": te, "t_cycle_end_s": c1,
            "direction": "left" if s > 0 else "right", "turn_angle_deg": turn, "turn_angle_abs_deg": abs(turn),
            "pre_turn_angle_deg": pre, "exit_angle_deg": ext, "cycle_angle_deg": pre + turn + ext,
            "yaw_only_angle_deg": yawonly, "turn_duration_s": te - knee, "pre_turn_duration_s": knee - c0,
            "peak_heading_rate_dps": peak, "mean_edge_deg": float(np.nanmean(ed)),
            "peak_edge_deg": float(ed[int(np.nanargmax(np.abs(ed)))]),
            "peak_nose_pitch_deg": float(pc[int(np.nanargmax(np.abs(pc)))]),
            "start_method": used, "knee_quality": float(q), "window_source": src})
    out = pd.DataFrame(rows, columns=cols)
    out.attrs["skipped_seeds"] = skipped
    return out


# ================================================================== turn seeds from the heading rate, pre-turn braking
def heading_turn_events(motion: pd.DataFrame, params, smooth_hz: float | None = None) -> pd.DataFrame:
    """Find turns with the SAME rules as ski_core.detect_turns, but on the true WORLD heading rate (ESTIMATE).

    Why: the ski-frame yaw rate under-reads a turn made on a 45-55 deg edge (about 36 % short at 50 deg), so the
    yaw-based detector can miss on-edge turns entirely.  The heading rate (heading_rate_dps) sees the whole turn.
    Method: ski_core.detect_turns is run unchanged on a small copy of the timeline whose "yaw" channel carries the
    heading rate (+ = nose turns left, the same sign), so the hysteresis start/end, minimum peak, minimum
    duration, merge gap and minimum net rotation all behave exactly as on Analyze.  `params` is a
    ski_core.DetectionParams (its channel is forced to "yaw"); smooth_hz is the extra detection smoothing
    (default: params-independent 6 Hz, as Analyze).  Returns the usual event table (event_id, t_start_s, t_end_s,
    sign, direction, source) - the net rotation inside each window is the heading change, not the yaw integral."""
    import dataclasses

    import ski_core as sc
    t = motion["t_s"].to_numpy(float)
    cols = ["event_id", "t_start_s", "t_end_s", "sign", "direction", "source"]
    if len(t) < 20:
        return pd.DataFrame(columns=cols)
    fs = 1.0 / float(np.median(np.diff(t)))
    hr = motion["heading_rate_dps"].to_numpy(float)
    valid = motion["valid"].to_numpy(bool) & np.isfinite(hr)
    df = pd.DataFrame({"t_s": t, "valid": valid, "yaw_rate_dps": np.where(valid, hr, 0.0)})
    cfg = sc.ProcessingConfig(detect_smooth_hz=float(6.0 if smooth_hz is None else smooth_hz))
    tl = sc.Timeline(df=df, fs=fs, cfg=cfg, info={}, warnings=[])
    return sc.detect_turns(tl, dataclasses.replace(params, channel="yaw"))


def pre_turn_decel_g(motion: pd.DataFrame, phases: pd.DataFrame, window_s: float = 0.3) -> np.ndarray:
    """Mean deceleration ALONG THE DIRECTION OF TRAVEL in the last window_s before each turn start (the knee),
    in g.  POSITIVE = slowing down.  One value per row of `phases` (a turn_phases table; NaN where not computable).

    Method: the world-frame acceleration (gravity removed, ax_w_g / ay_w_g) is projected on the ski's heading
    (cos h, sin h) - the ski is taken to travel where it points - and the mean over [knee - window_s, knee] is
    negated.  ESTIMATE: needs a good mounting calibration; a wobbling accelerometer or side-slip adds error."""
    t = motion["t_s"].to_numpy(float)
    h = np.radians(motion["heading_deg"].to_numpy(float))
    along = motion["ax_w_g"].to_numpy(float) * np.cos(h) + motion["ay_w_g"].to_numpy(float) * np.sin(h)
    out = np.full(len(phases), np.nan)
    for k, knee in enumerate(phases["t_turn_start_s"].to_numpy(float)):
        if not np.isfinite(knee):
            continue
        m = (t >= knee - window_s) & (t <= knee) & np.isfinite(along)
        if m.sum() >= 3:
            out[k] = -float(np.mean(along[m]))
    return out
