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
