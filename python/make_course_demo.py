"""
make_course_demo.py - create ONE SYNTHETIC (made-up) slalom-course pass, so the turn-phase measurement and the
course model can be tested against a KNOWN answer.

*** EVERYTHING THIS SCRIPT WRITES IS FAKE (SYNTHETIC). ***  It is a designed motion, not a measurement, and it says
nothing about real waterskiing.  Writes into ../demo_data/course_pass/ :
    DEMO_course_pass.csv         standard 100 Hz CSV (message line DEMO_DATA), same writer as make_demo_data.py
    DEMO_course_pass.meta.json   SYNTHETIC meta (boat 58 km/h, rope 18.25 m = 15 off)
    DEMO_course_pass_truth.json  the answers (per turn, centre-line crossings, wake times, full 20 Hz path)

The pass (58 km/h, 15 off): still lead-in (4 s, like the other demo files), ride behind the boat, pull out to the
left, turn -1 ("pre"), gate turn (0), entrance gate (x = 0, the first centre-line crossing before buoy 1), buoys 1..6,
exit gate (x = 259), a last edge change and a short ride out.  The gate turn is spaced 1.3 buoy intervals before buoy 1.
Note: the default turn detector (net yaw >= 45 deg) finds none of these turns, because the ski-frame yaw under-reads
on edge; use min_peak 60 deg/s and min net 20 deg (tests/checks_turn_course.py does).

How the truth is built (NOT from the rope model, so the rope-model check in tests is honest):
  * Per half-cycle a designed SKI HEADING rate profile (relative to the course; + = nose left):
        travel angle about +-38..43 deg at the wakes (lower than the 43-51 deg of pros: the 13 m width limits it)  ->
        edge change at the second wake (roll flips +-45..55 deg in 0.25 s)  ->  PRE-TURN (0.7..0.95 s, a gentle
        heading-rate plateau of 15..30 deg/s)  ->  TRUE TURN starting at a known time (the "knee": the heading rate
        rises as a Hann bell to about 140..215 deg/s over 0.56..0.64 s)  ->  exit onto the new cut.
  * The skier's TRAVEL direction = ski heading minus a side-slip (the ski leads the travel direction by up to ~10 deg
    inside the true turn).  Position: dx/dt = boat speed + a small designed surge (+-3 m, zero at each centre-line
    crossing), dy/dt = dx/dt * tan(travel direction).
  * Per half-cycle two shape knobs (exit angle, pre-turn rate) are solved so that the path crosses the centre line at the
    designed time and reaches about 13 m (12.5..13.5 m) from the centre line at the buoy (outside the 11.5 m buoy).
  * Two wake bumps in vertical acceleration at +-2.5 m from the centre line on each crossing.
  * Euler kinematics -> body rates -> the same sensor mounting rotation, gyro bias, noise, DLPF as make_demo_data.py.

Coordinates: x along the course (0 = entrance gate), y sideways, + = LEFT of the boat path; heading + = nose left.
Run:  python make_course_demo.py
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy import optimize, signal
from scipy.ndimage import gaussian_filter1d

from make_demo_data import (FS_TRUTH, G, GYRO_BIAS_SENSOR, R_TRUE, band_noise, euler_to_R, sample_recording,
                            write_meta)

SPEED_KMH, ROPE_M = 58.0, 18.25
V_B = SPEED_KMH / 3.6
INTERVAL = 41.0 / V_B                 # 2.545 s
T_GATE = 10.8                         # time of the entrance-gate crossing (= the first centre-line crossing before buoy 1)
A_SURGE = 2.0                         # m: the skier gets ahead of the boat by up to this much between two crossings
WAKE_Y = 2.5                          # m: the wakes are this far either side of the centre line
EC_AFTER_CROSSING = 0.16              # s: edge change at the second wake, about 2.5 m / 16 m/s after the crossing
DEBUG = False
PEAK_W = 1.0 / 50.0
DT = 1.0 / FS_TRUTH
ECO = 1.05                            # s from the edge change to the buoy apex
A_RANGE = (38.0, 43.0)                # deg: travel angle held at the wakes
D_RANGE = (0.56, 0.64)                # s: true-turn duration
KNEE_BEFORE_APEX = 0.38
J_ALL = list(range(-1, 7))            # cycle numbers: -1 pull-out turn, 0 gate turn, 1..6 buoys (then a short ride out)
J_EDGE = list(range(-1, 8))           # cycles whose edge changes are modelled (7 = the ride-out cut after buoy 6)


def side(j):                          # side the skier travels toward after the edge change (+1 = left)
    return 1.0 if j % 2 else -1.0


def label(j):
    return {-1: "pre", 0: "Gate", 7: "Exit"}.get(j, str(j))


def plan(seed=21):
    """Designed times and shape numbers per cycle (deterministic)."""
    rng = np.random.default_rng(seed)
    x_buoy = lambda j: 27.0 + 41.0 * (j - 1)
    T0 = {j: T_GATE + (x_buoy(j) - A_SURGE) / V_B for j in range(1, 7)}
    T0[7] = T0[6] + INTERVAL
    T0[0] = T0[1] - 1.3 * INTERVAL                 # gate turn: a longer first interval (so it is not mistaken for a buoy)
    T0[-1] = T0[0] - INTERVAL
    eco = {j: ECO for j in range(-1, 9)}
    eco[1] = T0[1] - (T_GATE + EC_AFTER_CROSSING)           # first half-cycle is longer: the gate crossing is fixed
    T0[8] = T0[7] + INTERVAL
    EC = {j: T0[j] - eco[j] for j in range(-1, 9)}
    cross = {j: EC[j + 1] - EC_AFTER_CROSSING for j in range(-2, 8) if (j + 1) in EC}   # crossing after cycle j
    cross[-2] = EC[-1] - EC_AFTER_CROSSING
    P = {}
    for j in J_EDGE:
        P[j] = dict(D=float(rng.uniform(*D_RANGE)), S=float(rng.uniform(6.0, 10.0)),
                    W=float(13.0 + rng.uniform(-0.3, 0.3)), E0=float(rng.uniform(45.0, 51.0)),
                    pre=float(rng.uniform(0.62, 0.80) + (0.18 if j == 1 else 0.0)), dE=float(rng.uniform(5.0, 9.0)), dtheta=float(rng.uniform(-2.0, 2.0)))
    a = {j: float(rng.uniform(*A_RANGE)) for j in range(-1, 10)}      # hold angle at each edge change
    ptarget = {j: float(rng.uniform(185.0, 225.0)) for j in J_ALL}
    return dict(T0=T0, EC=EC, cross=cross, P=P, a=a, ptarget=ptarget, knee={}, t_end=EC[7] + 1.0)


def make_surge(cross, t):
    """delta(t): zero at every crossing, smooth bump (up to A_SURGE) between two; returns (delta, d delta/dt)."""
    ks = sorted(cross)
    d = np.zeros_like(t)
    dd = np.zeros_like(t)
    for k0, k1 in zip(ks[:-1], ks[1:]):
        c0, c1 = cross[k0], cross[k1]
        m = (t >= c0) & (t < c1)
        u = (t[m] - c0) / (c1 - c0)
        d[m] = A_SURGE * np.sin(np.pi * u) ** 2
        dd[m] = A_SURGE * np.pi / (c1 - c0) * np.sin(2 * np.pi * u)
    return d, dd


def cycle_rate(t, j, pl, R_pre, a_f, knee, ec_next):
    """Magnitude (deg/s, in the turn direction) of the ski heading rate for cycle j on grid t (window [EC_j, ec_next])."""
    p = pl["P"][j]
    D = p["D"]
    a0, a1 = pl["a"][j], pl["a"][j + 1]
    ec = pl["EC"][j]
    T_pre, T_exit = knee - ec, ec_next - (knee + D)
    R_exit = (a1 - a_f) / T_exit
    A_bell = (a0 + a1) - R_pre * T_pre - R_exit * T_exit
    Pk = 2.0 * (A_bell / D - (R_pre + R_exit) / 4.0)
    m = np.zeros_like(t)
    m[(t >= ec) & (t < knee)] = R_pre
    u = (t - knee) / D
    b = (u >= 0) & (u <= 1)
    lo = b & (u <= 0.5)
    hi = b & (u > 0.5)
    m[lo] = R_pre + (Pk - R_pre) * np.sin(np.pi * u[lo]) ** 2
    m[hi] = R_exit + (Pk - R_exit) * np.sin(np.pi * u[hi]) ** 2
    m[(u > 1) & (t <= ec_next)] = R_exit
    return m, Pk, R_exit


def solve_truth(pl):
    """Heading, travel direction and position on a 1 kHz grid.  Returns dict of arrays."""
    t = np.arange(0.0, pl["t_end"], DT)
    n = len(t)
    delta, ddot = make_surge(pl["cross"], t)
    xdot = V_B + ddot
    dpsi = np.zeros(n)                       # deg/s
    sl = np.zeros(n)                         # side-slip (ski heading - travel direction), deg
    # pull-out: heading 0 -> side(-1) * a[-1] with a Hann bell ending just before the first edge change
    s_1 = side(-1)
    t_p1 = pl["EC"][-1] - 0.02
    t_p0 = t_p1 - 0.5
    m = (t >= t_p0) & (t <= t_p1)
    dpsi[m] = s_1 * pl["a"][-1] * 2.0 / 0.5 * np.sin(np.pi * (t[m] - t_p0) / 0.5) ** 2
    info = {}
    state_i = 0
    psi = np.cumsum(dpsi) * DT
    alpha = psi - sl
    y = np.cumsum(xdot * np.tan(np.radians(alpha))) * DT
    for j in J_ALL:
        p = pl["P"][j]
        ec = pl["EC"][j]
        ec_next = pl["EC"][j + 1]
        i0 = int(round(ec / DT))
        i1 = min(int(round(ec_next / DT)), n)
        tg = t[i0:i1]
        d = -side(j)
        psi0, y0 = psi[i0 - 1] if i0 > 0 else 0.0, y[i0 - 1] if i0 > 0 else 0.0
        c_end = pl["cross"].get(j, None)

        def sim(knobs):
            R_pre, a_f = knobs[0], knobs[1]
            knee = pl["EC"][j] + (knobs[2] if len(knobs) > 2 else p["pre"])
            mag, Pk, R_exit = cycle_rate(tg, j, pl, R_pre, a_f, knee, ec_next)
            dps = d * mag
            ps = psi0 + np.cumsum(dps) * DT
            u = (tg - knee) / p["D"]
            s_l = np.where((u >= 0) & (u <= 1), d * p["S"] * np.sin(np.pi * np.clip(u, 0, 1)) ** 2, 0.0)
            al = ps - s_l
            yy = y0 + np.cumsum(xdot[i0:i1] * np.tan(np.radians(al))) * DT
            return dps, s_l, yy, Pk, R_exit, knee

        def resid(k):
            _, _, yy, Pk, R_exit, _ = sim(k)
            sy = side(j) * yy
            r1 = sy.max() - p["W"]
            r2 = 0.0
            if c_end is not None and tg[0] < c_end < tg[-1]:
                r2 = float(np.interp(c_end, tg, yy))
            r3 = (tg[int(np.argmax(sy))] - pl["T0"][j]) * 4.0          # the widest point is level with the buoy
            pen = 0.0 if Pk > 0 else 100.0 * (-Pk)
            return [r1 + pen, 3.0 * r2, r3]

        best = None
        kb3 = ([5.0, 15.0, 0.4], [90.0, pl["a"][j + 1] - 0.5, 1.15])
        for R0 in (25.0, 15.0, 35.0):
            for af0 in (35.0, 28.0, 40.0):
                for pre0 in (0.78, 0.6):
                    sol = optimize.least_squares(resid, [R0, min(af0, kb3[1][1] - 1), pre0], bounds=kb3)
                    if best is None or sol.cost < best.cost:
                        best = sol
            if best.cost < 1e-6:
                break
        dps, s_l, yy, Pk, R_exit, knee = sim(best.x)
        p["pre"] = float(knee - ec)
        if DEBUG: print(j, [round(v,2) for v in resid(best.x)], 'Pk', round(Pk), 'ymax', round((side(j)*yy).max(),2))
        pl["knee"][j] = float(knee)
        dpsi[i0:i1] = dps
        sl[i0:i1] = s_l
        psi = np.cumsum(dpsi) * DT
        alpha = psi - sl
        y = np.cumsum(xdot * np.tan(np.radians(alpha))) * DT
        info[j] = dict(R_pre=float(best.x[0]), a_f=float(best.x[1]), peak_rate=float(Pk), R_exit=float(R_exit),
                       cost=float(best.cost))
    # smooth the piecewise rate a little (area preserving) so the gyros see a continuous signal
    dpsi_s = gaussian_filter1d(dpsi, 0.035 / DT, mode="nearest")
    psi = np.cumsum(dpsi_s) * DT
    alpha = psi - gaussian_filter1d(sl, 0.035 / DT, mode="nearest")
    y = np.cumsum(xdot * np.tan(np.radians(alpha))) * DT
    x = V_B * (t - T_GATE) + delta
    return dict(t=t, dpsi=dpsi_s, psi=psi, alpha=alpha, x=x, y=y, xdot=xdot, info=info)


def crossings_from_path(t, y):
    """Times y crosses 0 (linear interpolation)."""
    k = np.flatnonzero(y[:-1] * y[1:] < 0)
    return t[k] - y[k] * (t[k + 1] - t[k]) / (y[k + 1] - y[k])


def build_signals(pl, tr, seed=22):
    """Roll, pitch, body rates, accelerations, and sensors at 1 kHz."""
    rng = np.random.default_rng(seed)
    t, psi_deg = tr["t"], tr["psi"]
    n = len(t)
    # ---- roll: smooth side flips at each edge change, magnitude E(t) rising in the true turn
    S = np.zeros(n)
    prev = 0.0
    for j in J_EDGE:
        s = side(j)
        w = 0.5 - 0.5 * np.cos(np.pi * np.clip((t - (pl["EC"][j] - 0.125)) / 0.25, 0, 1))
        S += (s - prev) * w
        prev = s
    E = np.zeros(n)
    kn = [(pl["EC"][j], pl["P"][j]["E0"]) for j in J_EDGE]
    E = np.interp(t, [k[0] for k in kn], [k[1] for k in kn])
    for j in J_ALL:
        p = pl["P"][j]
        knee = pl["knee"][j]
        u = (t - knee) / p["D"]
        b = (u >= 0) & (u <= 1)
        E[b] += p["dE"] * np.sin(np.pi * u[b]) ** 2
    ramp = np.clip((t - 4.8) / 0.4, 0, 1)                 # still (flat) until the pull-out begins
    phi = np.radians(S * E * ramp)
    # ---- pitch: slow sway + a small nose change in each true turn (Euler theta, + = nose DOWN)
    th = 2.0 * np.sin(2 * np.pi * 0.7 * t) * (t > 4.0)
    for j in J_ALL:
        p = pl["P"][j]
        knee = pl["knee"][j]
        u = (t - knee) / p["D"]
        b = (u >= 0) & (u <= 1)
        th[b] += p["dtheta"] * np.sin(np.pi * u[b]) ** 2
    theta = np.radians(th)
    psi = np.radians(psi_deg)
    dphi, dtheta, dpsi = (np.gradient(v, DT) for v in (phi, theta, psi))
    p_ = dphi - dpsi * np.sin(theta)
    q_ = dtheta * np.cos(phi) + dpsi * np.cos(theta) * np.sin(phi)
    r_ = -dtheta * np.sin(phi) + dpsi * np.cos(theta) * np.cos(phi)
    gyr_ski = np.degrees(np.column_stack([p_, q_, r_]))
    # ---- world acceleration from the path + wake bumps in the vertical
    ax = np.gradient(tr["xdot"], DT)
    yd = tr["xdot"] * np.tan(np.radians(tr["alpha"]))
    ay = np.gradient(yd, DT)
    a_w = np.zeros((n, 3))
    a_w[:, 0], a_w[:, 1] = ax, ay
    y = tr["y"]
    wake = []
    for c in crossings_from_path(t, y):
        dirn = np.sign(np.interp(c, t, yd))
        for w_y in (-WAKE_Y * dirn, WAKE_Y * dirn):              # first wake before the centre line, second after
            k = np.flatnonzero((y[:-1] - w_y) * (y[1:] - w_y) < 0)
            k = k[np.argmin(np.abs(t[k] - c))] if len(k) else None
            if k is not None and t[k] > 4.5:
                wake.append(float(t[k]))
    wake = np.sort(np.array(wake))
    for tb in wake:
        amp = rng.uniform(1.8, 3.5) * G
        w = 0.06
        m = (t >= tb) & (t < tb + w)
        a_w[m, 2] += amp * np.sin(np.pi * (t[m] - tb) / w)
        gyr_ski[m, 1] += rng.normal(0, 30) * np.sin(np.pi * (t[m] - tb) / w)
    f_w = a_w + np.array([0, 0, G])
    Rbw = euler_to_R(phi, theta, psi)
    f_ski = np.einsum("nji,nj->ni", Rbw, f_w) / G
    f_ski += np.column_stack([band_noise(rng, n, FS_TRUTH, 20, 90, 0.35) * (t > 4.0) for _ in range(3)])
    gyr_ski += np.column_stack([band_noise(rng, n, FS_TRUTH, 20, 90, 2.5) * (t > 4.0) for _ in range(3)])
    acc_s = f_ski @ R_TRUE
    gyr_s = gyr_ski @ R_TRUE + GYRO_BIAS_SENSOR
    mag_world = np.array([18.0, -3.0, -42.0])
    mag_s = np.einsum("nji,j->ni", Rbw, mag_world) @ R_TRUE + rng.normal(0, 0.6, (n, 3))
    temp = 24.0 + 2.5 * (t / t[-1])
    sos = signal.butter(2, 24.0, fs=FS_TRUTH, output="sos")
    zi0 = signal.sosfilt_zi(sos)[:, :, None]
    acc_s = signal.sosfilt(sos, acc_s, axis=0, zi=zi0 * acc_s[0][None, None, :])[0]
    gyr_s = signal.sosfilt(sos, gyr_s, axis=0, zi=zi0 * gyr_s[0][None, None, :])[0]
    acc_s += rng.normal(0, 0.003, acc_s.shape)
    gyr_s += rng.normal(0, 0.08, gyr_s.shape)
    return dict(t=t, acc_s=acc_s, gyr_s=gyr_s, mag_s=mag_s, temp=temp, phi_deg=np.degrees(phi),
                wake_times=wake, a_h_g=np.hypot(ax, ay) / G)


def first_below(t, v, i0, thr):
    k = i0 + int(np.argmax(v[i0:] < thr))
    return float(t[k - 1] + (t[k] - t[k - 1]) * (v[k - 1] - thr) / (v[k - 1] - v[k]))


def truth_json(pl, tr, sg):
    t, psi, alpha, x, y = tr["t"], tr["psi"], tr["alpha"], tr["x"], tr["y"]
    rate = tr["dpsi"]
    cross = crossings_from_path(t, y)
    cross = [float(c) for c in cross if c > 5.0]
    turns = []
    for j in J_ALL:
        p = pl["P"][j]
        knee = pl["knee"][j]
        ec_next = pl["EC"][j + 1]
        i_k = int(round(knee / DT))
        i_win0, i_win1 = int(round(knee / DT)), int(round((knee + p["D"]) / DT))
        i_pk = i_win0 + int(np.argmax(np.abs(rate[i_win0:i_win1])))
        pk = float(rate[i_pk])
        te = first_below(t, np.abs(rate), i_pk, 0.10 * abs(pk))
        te = min(te, ec_next)
        H = lambda tt: float(np.interp(tt, t, psi))
        i_apex = int(np.argmin(np.abs(alpha[i_win0 - 200:i_win1 + 200]))) + i_win0 - 200
        near = np.flatnonzero((t > knee - 1.2) & (t < knee + 1.6))
        i_w = near[int(np.argmax(np.abs(y[near])))]
        buoy_x = 27.0 + 41.0 * (j - 1)
        # width where the skier is level with the buoy (x = buoy_x) closest to the apex
        k_b = near[int(np.argmin(np.abs(x[near] - buoy_x)))]
        turns.append(dict(
            cycle=j, buoy=label(j), direction="left" if rate[i_pk] > 0 else "right", side_of_course="left" if side(j) > 0 else "right",
            t_edge_change_s=float(pl["EC"][j]), t_cycle_end_edge_change_s=float(ec_next),
            t_turn_start_knee_s=float(knee), t_peak_s=float(t[i_pk]), t_turn_end_s=float(te),
            true_turn_heading_change_deg=H(te) - H(knee),
            pre_turn_heading_change_deg=H(knee) - H(pl["EC"][j]),
            cycle_heading_change_deg=H(ec_next) - H(pl["EC"][j]),
            peak_heading_rate_dps=pk, side_slip_peak_deg=float(p["S"]),
            t_apex_s=float(t[i_apex]), buoy_x_m=buoy_x if 1 <= j <= 6 else None, x_at_apex_m=float(x[i_apex]),
            width_at_buoy_m=float(abs(y[k_b])) if 1 <= j <= 6 else None, max_width_m=float(abs(y[i_w])),
            t_at_buoy_s=float(t[k_b]) if 1 <= j <= 6 else None,
            shape_solved=pl_info(tr, j)))
    ds = slice(None, None, int(FS_TRUTH / 20))
    i0 = int(np.searchsorted(t, T_GATE))
    xs = lambda tt: float(np.interp(tt, x, t))
    t_exit = xs(259.0)
    return dict(
        SYNTHETIC=True, note="SYNTHETIC designed motion, NOT a measurement. Truth for tests/checks_turn_course.py.",
        boat_speed_kmh=SPEED_KMH, rope_m=ROPE_M, coordinates="x along the course (0 = entrance gate), y + = left, heading + = nose left",
        t_gate_s=float(xs(0.0)), t_exit_gate_s=t_exit, gate_to_gate_s=t_exit - float(xs(0.0)),
        centre_line_crossings_s=cross, wake_bump_times_s=[float(w) for w in sg["wake_times"]],
        turns=turns, R_true_sensor_to_ski=R_TRUE.tolist(), gyro_bias_sensor_dps=GYRO_BIAS_SENSOR.tolist(),
        path_columns=["t_s", "x_m", "y_m", "ski_heading_deg", "travel_heading_deg"],
        path=[[round(float(a), 4) for a in row] for row in zip(t[ds], x[ds], y[ds], psi[ds], alpha[ds])])


def pl_info(tr, j):
    return {k: round(v, 3) for k, v in tr["info"][j].items()}


def main(outdir=None):
    out = Path(outdir) if outdir else Path(__file__).resolve().parent.parent / "demo_data" / "course_pass"
    out.mkdir(parents=True, exist_ok=True)
    pl = plan()
    tr = solve_truth(pl)
    sg = build_signals(pl, tr)
    text = sample_recording(sg, 4, rng=np.random.default_rng(13), n_dropped=(210, 640), n_error_rows=())
    text = text.replace("fw=1.0-demo", "fw=1.0-demo-course")
    (out / "DEMO_course_pass.csv").write_text(text)
    write_meta(out / "DEMO_course_pass.meta.json", date="2000-01-15", rope_length_m=ROPE_M, boat_speed_kph=SPEED_KMH,
               technique_focus="SYNTHETIC slalom course pass: gate turn, buoys 1-6, exit turn (designed, not measured)",
               notes="SYNTHETIC DEMO DATA - not real measurements. One designed pass at 58 km/h, 15 off (18.25 m). "
                     "Truth in DEMO_course_pass_truth.json. Use with DEMO_mount_cal.csv for the mounting.")
    (out / "DEMO_course_pass_truth.json").write_text(json.dumps(truth_json(pl, tr, sg), indent=1))
    print("Wrote SYNTHETIC course pass to", out)
    return pl, tr, sg


if __name__ == "__main__":
    main()
