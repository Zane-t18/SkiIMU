"""Checks for the turn-phase measurement (python/motion3d.py: edge_changes, turn_phases) and the slalom-course
model (python/course.py), against SYNTHETIC data with a KNOWN answer.

Plain functions that raise AssertionError with a clear message and print their key numbers.
Register in tests/test_system.py like:
    import checks_turn_course
    for fn in checks_turn_course.ALL_CHECKS: fn()
Or run directly:  python tests/checks_turn_course.py
All data are SYNTHETIC (an in-memory timeline, demo run B, demo_data/course_pass/).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))
import course as co  # noqa: E402
import motion3d as m3  # noqa: E402
import ski_core as sc  # noqa: E402
from make_demo_data import euler_to_R  # noqa: E402

DEMO = ROOT / "demo_data"


def _mounting():
    rec = sc.load_recording(DEMO / "DEMO_mount_cal.csv")
    df, _, _ = sc.select_session(rec)
    r = sc.estimate_mounting_two_pose(df, 100.0)
    assert r.ok, r.message
    return r.R


# ------------------------------------------------------------------ in-memory exact turn
def _exact_cycle(fs=100.0, v=3.0, knee=3.0, D=0.8, peak=200.0, r_pre=25.0, r_exit=5.0, ec1=2.0, ec2=5.6, edge=40.0):
    """SYNTHETIC timeline of a ski that changes edge at ec1 (-40 -> +40 deg), arcs gently (pre-turn, r_pre deg/s) until
    `knee`, then swings in a Hann-shaped true turn (peak deg/s over D s), exits slowly and changes edge again at ec2.
    Exact Euler kinematics (body rates), centripetal acceleration at v m/s, nose pitch varying 2-6 deg.
    Returns (Timeline, truth dict)."""
    from scipy.ndimage import gaussian_filter1d
    f1k = 1000.0
    t = np.arange(0, 8.0, 1 / f1k)
    m = np.zeros_like(t)
    m[(t >= ec1 + 0.1) & (t < knee)] = r_pre
    u = (t - knee) / D
    b = (u >= 0) & (u <= 1)
    lo, hi = b & (u <= 0.5), b & (u > 0.5)
    m[lo] = r_pre + (peak - r_pre) * np.sin(np.pi * u[lo]) ** 2
    m[hi] = r_exit + (peak - r_exit) * np.sin(np.pi * u[hi]) ** 2
    m[(u > 1) & (t < ec2)] = r_exit
    rate = gaussian_filter1d(m, 0.03 * f1k)                      # deg/s, + = nose turns left
    psi = np.cumsum(rate) / f1k
    def flip(tc, w=0.25):
        return 0.5 - 0.5 * np.cos(np.pi * np.clip((t - (tc - w / 2)) / w, 0, 1))
    phi = np.radians(edge * (-1 + 2 * flip(ec1) - 2 * flip(ec2)))
    th = np.radians(4.0 + 2.0 * np.sin(2 * np.pi * 0.5 * t) + 2.0 * np.sin(np.pi * np.clip(u, 0, 1)) ** 2 * b)
    dphi, dth, dps = (np.gradient(x, 1 / f1k) for x in (phi, th, np.radians(psi)))
    psr = np.radians(psi)
    p = dphi - dps * np.sin(th)
    q = dth * np.cos(phi) + dps * np.cos(th) * np.sin(phi)
    r = -dth * np.sin(phi) + dps * np.cos(th) * np.cos(phi)
    a_w = np.column_stack([-v * dps * np.sin(psr), v * dps * np.cos(psr), np.zeros_like(t)]) / 9.80665
    Rbw = euler_to_R(phi, th, psr)
    f = np.einsum("nji,nj->ni", Rbw, a_w + np.array([0, 0, 1.0]))
    k = int(f1k / fs)
    sl = slice(None, None, k)
    df = pd.DataFrame({"t_s": t[sl], "valid": True, "roll_rate_dps": np.degrees(p)[sl],
                       "pitch_rate_dps": np.degrees(q)[sl], "yaw_rate_dps": np.degrees(r)[sl],
                       "a_long_g": f[sl, 0], "a_lat_g": f[sl, 1], "a_vert_g": f[sl, 2]})
    tl = sc.Timeline(df=df, fs=fs, cfg=sc.ProcessingConfig(), info={}, warnings=[])
    # truth: true-turn end = first time after the peak where |rate| < 10 % of the peak
    ip = int(np.argmax(rate))
    te = float(t[ip + int(np.argmax(rate[ip:] < 0.10 * rate[ip]))])
    truth = dict(knee=knee, t_end=te, t_peak=float(t[ip]), peak=float(rate[ip]),
                 angle=float(np.interp(te, t, psi) - np.interp(knee, t, psi)), ec=(ec1, ec2),
                 pre=float(np.interp(knee, t, psi) - np.interp(ec1, t, psi)),
                 phi_true_deg=np.degrees(phi), t=t, rate=rate, psi=psi)
    return tl, truth


def check_turn_exact():
    tl, tr = _exact_cycle()
    mo = m3.motion_from_timeline(tl)
    # (a) heading rate = (q sin(phi) + r cos(phi)) / cos(theta), from all three gyro axes and the estimated angles
    phi = np.radians(mo["edge_deg"].to_numpy()); th = -np.radians(mo["nose_pitch_deg"].to_numpy())
    q, r = mo["pitch_rate_body_dps"].to_numpy(), mo["yaw_rate_body_dps"].to_numpy()
    euler = (q * np.sin(phi) + r * np.cos(phi)) / np.cos(th)
    hr = mo["heading_rate_dps"].to_numpy()
    sel = (mo["t_s"] > 1.5) & (mo["t_s"] < 6.5)
    err = float(np.nanmax(np.abs(hr - euler)[sel]))
    print(f"      turn_exact: heading rate vs Euler formula, max difference {err:.1f} deg/s (peak {tr['peak']:.0f})")
    assert err < 0.08 * tr["peak"], f"heading_rate_dps is not the Euler heading rate: max diff {err:.1f} deg/s"
    # (b) edge changes
    ecs = m3.edge_changes(mo)
    assert len(ecs) == 2 and np.all(np.abs(ecs - np.array(tr["ec"])) < 0.12), f"edge changes {ecs} vs {tr['ec']}"
    # (c) phases; the seed event is only a rough window around the bell
    ev = pd.DataFrame({"event_id": [1], "t_start_s": [3.1], "t_end_s": [3.7], "direction": ["left"], "sign": [1]})
    tp = m3.turn_phases(mo, ev)
    assert len(tp) == 1, "turn_phases returned no row"
    row = tp.iloc[0]
    knee_err = row.t_turn_start_s - tr["knee"]
    ang_err = row.turn_angle_deg - tr["angle"]
    under = 1.0 - abs(row.yaw_only_angle_deg) / abs(row.turn_angle_deg)
    print(f"      turn_exact: knee error {knee_err:+.3f} s (method {row.start_method}, quality {row.knee_quality:.2f}), "
          f"turn angle {row.turn_angle_deg:.1f} vs truth {tr['angle']:.1f} (error {ang_err:+.1f} deg), "
          f"yaw-only {row.yaw_only_angle_deg:.1f} under-reads by {under * 100:.0f} %, pre {row.pre_turn_angle_deg:.1f} "
          f"(truth {tr['pre']:.1f}), window {row.window_source}")
    assert row.window_source == "edge", row.window_source
    assert row.start_method == "knee", f"knee fit fell back ({row.knee_quality:.2f})"
    assert abs(knee_err) < 0.1, f"knee error {knee_err:.3f} s"
    assert abs(ang_err) < 3.0, f"turn angle error {ang_err:.2f} deg"
    assert under > 0.10, f"yaw-only should under-read by > 10 %, got {under * 100:.1f} %"
    assert abs(row.pre_turn_angle_deg + row.turn_angle_deg + row.exit_angle_deg - row.cycle_angle_deg) < 0.01
    assert abs(row.t_cycle_start_s - tr["ec"][0]) < 0.12 and abs(row.t_cycle_end_s - tr["ec"][1]) < 0.12
    assert row.t_cycle_start_s < row.t_turn_start_s < row.t_peak_s < row.t_turn_end_s <= row.t_cycle_end_s
    # (d) the rise_frac method gives a later start and a smaller angle, and still adds up
    tq = m3.turn_phases(mo, ev, start_method="rise_frac").iloc[0]
    assert tq.start_method == "rise_frac" and tq.t_turn_start_s > row.t_turn_start_s
    assert abs(tq.pre_turn_angle_deg + tq.turn_angle_deg + tq.exit_angle_deg - tq.cycle_angle_deg) < 0.01
    # (e) without edge changes it uses the rotation lobe
    tl2 = m3.turn_phases(mo, ev, use_edge=False).iloc[0]
    assert tl2.window_source in ("lobe", "lobe_open") and abs(tl2.t_turn_start_s - tr["knee"]) < 0.15, (tl2.window_source, tl2.t_turn_start_s)


def check_edge_changes_hysteresis():
    t = np.arange(0, 6, 0.01)
    e = np.where(t < 2.0, -40.0, 40.0) + 0 * t
    e = np.convolve(e, np.ones(15) / 15, mode="same")
    wob = e.copy()
    wob[(t > 3.0) & (t < 3.3)] = 8.0 * np.sin(2 * np.pi * 10 * t[(t > 3.0) & (t < 3.3)])     # wake wobble inside +-15
    mo = pd.DataFrame({"t_s": t, "edge_deg": wob})
    ec = m3.edge_changes(mo)
    assert len(ec) == 1 and abs(ec[0] - 2.0) < 0.05, ec
    print(f"      edge_changes: one change at {ec[0]:.2f} s (wobble inside the +-15 deg band ignored)")


# ------------------------------------------------------------------ demo run B: thresholds must not matter
def check_turn_threshold_independent():
    R = _mounting()
    cfg = sc.ProcessingConfig(mounting=R.tolist())
    res_a = sc.analyze(DEMO / "DEMO_run_B.csv", cfg, sc.DetectionParams())
    res_b = sc.analyze(DEMO / "DEMO_run_B.csv", cfg, sc.DetectionParams(start_dps=80, end_dps=50, min_peak_dps=150))
    mo = m3.motion_from_timeline(res_a.timeline)
    ta, tb = m3.turn_phases(mo, res_a.events), m3.turn_phases(mo, res_b.events)
    assert len(ta) >= 5 and len(tb) >= 5, (len(ta), len(tb))
    common = 0
    worst = 0.0
    for _, r in ta.iterrows():
        k = tb.index[np.abs(tb["t_peak_s"] - r.t_peak_s) < 0.05]
        if len(k):
            common += 1
            worst = max(worst, abs(tb.loc[k[0], "turn_angle_deg"] - r.turn_angle_deg),
                        abs(tb.loc[k[0], "t_turn_start_s"] - r.t_turn_start_s))
    print(f"      threshold_independent: {len(ta)} vs {len(tb)} turns, {common} in common, worst difference {worst:.2e}; "
          f"turn angles {np.round(ta['turn_angle_deg'].to_numpy(), 1).tolist()}")
    assert common >= 5, f"only {common} turns found by both settings"
    assert worst < 1e-9, f"turn_angle/start changed with the detection thresholds by {worst}"


# ------------------------------------------------------------------ course helpers on hand-made tables
def _hand_table(times, dirs):
    return pd.DataFrame({"t_peak_s": times, "direction": dirs, "t_turn_start_s": np.array(times) - 0.3,
                         "t_turn_end_s": np.array(times) + 0.3})


def check_assign_buoys():
    iv = co.buoy_interval_s(58.0)
    assert abs(iv - 2.5448) < 0.001, iv
    assert abs(co.buoy_interval_s(55.0) - 2.684) < 0.002
    # a stray turn, gate turn (long gap), buoys 1-6, exit turn (long gap)
    times = [2.0, 5.0] + [5.0 + 1.3 * iv + k * iv for k in range(6)]
    times.append(times[-1] + 1.3 * iv)
    dirs = ["left", "right"] + [("left" if k % 2 == 0 else "right") for k in range(6)] + ["right"]
    dirs[1] = "right"
    tab = co.assign_buoys(_hand_table(times, dirs), 58.0)
    lab = tab["buoy"].tolist()
    print(f"      assign_buoys: {lab}")
    assert lab == ["", "Gate", "1", "2", "3", "4", "5", "6", "Exit"], lab
    # override: the user says row 4 is buoy 1 (0-based row position); the following rows become 2..5
    lab2 = co.assign_buoys(_hand_table(times, dirs), 58.0, first_buoy_row=4)["buoy"].tolist()
    assert lab2[4:] == ["1", "2", "3", "4", "5"] and lab2[:3] == ["", "", ""], lab2


# ------------------------------------------------------------------ the SYNTHETIC course pass
def check_course_pass():
    d = DEMO / "course_pass"
    assert (d / "DEMO_course_pass.csv").exists(), "run python/make_course_demo.py first (SYNTHETIC demo)"
    truth = json.loads((d / "DEMO_course_pass_truth.json").read_text())
    assert truth["SYNTHETIC"] is True and "SYNTHETIC" in (d / "DEMO_course_pass.meta.json").read_text()
    assert "DEMO_DATA" in (d / "DEMO_course_pass.csv").read_text()[:200]
    g2g = truth["gate_to_gate_s"]
    print(f"      course_pass: truth gate-to-gate {g2g:.3f} s (IWWF window 16.00-16.16 s at 58 km/h)")
    assert 16.00 <= g2g <= 16.16, g2g
    R = _mounting()
    # the default detector (net yaw >= 45 deg) misses these turns: the ski-frame yaw under-reads on edge; use a lower floor
    res = sc.analyze(d / "DEMO_course_pass.csv", sc.ProcessingConfig(mounting=R.tolist()),
                     sc.DetectionParams(min_peak_dps=60, min_net_deg=20))
    mo = m3.motion_from_timeline(res.timeline)
    tp = m3.turn_phases(mo, res.events)
    tp = co.assign_buoys(tp, truth["boat_speed_kmh"])
    tt = {r["buoy"]: r for r in truth["turns"]}
    kerr, aerr, cerr = [], [], []
    for lab in ["Gate", "1", "2", "3", "4", "5", "6"]:
        rows = tp[tp["buoy"] == lab]
        assert len(rows) == 1, f"buoy {lab}: assigned to {len(rows)} turns; labels {tp['buoy'].tolist()}"
        r, g = rows.iloc[0], tt[lab]
        assert abs(r.t_peak_s - g["t_peak_s"]) < 0.2, f"buoy {lab} assigned to the wrong turn ({r.t_peak_s:.2f} vs {g['t_peak_s']:.2f})"
        assert r.direction == g["direction"], (lab, r.direction, g["direction"])
        kerr.append(r.t_turn_start_s - g["t_turn_start_knee_s"])
        aerr.append(r.turn_angle_deg - g["true_turn_heading_change_deg"])
        cerr.append(r.cycle_angle_deg - g["cycle_heading_change_deg"])
    print(f"      course_pass: buoys 1-6 + Gate assigned to the right turns; knee error s {np.round(kerr, 2).tolist()} "
          f"(max {np.max(np.abs(kerr)):.2f}); turn angle error deg {np.round(aerr, 1).tolist()} (max {np.max(np.abs(aerr)):.1f}); "
          f"cycle angle error max {np.max(np.abs(cerr)):.1f}")
    assert np.max(np.abs(kerr)) < 0.15, f"true-turn start error {np.max(np.abs(kerr)):.3f} s"
    assert np.max(np.abs(aerr)) < 5.0, f"turn angle error {np.max(np.abs(aerr)):.1f} deg"
    assert (tp["knee_quality"] > 0.8).all(), tp["knee_quality"].tolist()
    # centre-line fixes vs the truth path
    wc = co.wake_centre_times(mo, tp)
    tc = np.array(truth["centre_line_crossings_s"])
    cerr_t = [float(np.min(np.abs(tc - x))) for x in wc["t_s"]]
    print(f"      course_pass: {len(wc)} centre-line fixes ({wc['method'].value_counts().to_dict()}), "
          f"worst error vs truth {max(cerr_t):.2f} s")
    assert max(cerr_t) < 0.2, cerr_t
    path, buoys = co.course_path(mo, tp, truth["boat_speed_kmh"], truth["rope_m"], centre_times=wc["t_s"].to_numpy())
    P = np.array(truth["path"])
    sel = ((path["t_s"] >= wc["t_s"].iloc[0]) & (path["t_s"] <= wc["t_s"].iloc[-1])).to_numpy()
    yt = np.interp(path["t_s"][sel], P[:, 0], P[:, 2])
    xt = np.interp(path["t_s"][sel], P[:, 0], P[:, 1])
    ey = path["y_m"].to_numpy()[sel] - yt
    ex = path["x_m"].to_numpy()[sel] - xt
    rms, mx, rmsx = float(np.sqrt(np.mean(ey ** 2))), float(np.max(np.abs(ey))), float(np.sqrt(np.mean(ex ** 2)))
    werr = []
    for lab in ["1", "2", "3", "4", "5", "6"]:
        e = buoys[buoys["buoy"] == lab].iloc[0]
        werr.append(float(e.width_at_buoy_m - tt[lab]["width_at_buoy_m"]))
    print(f"      course_pass: SYNTHETIC check (not validated on water): path sideways RMS error {rms:.2f} m (max {mx:.2f}); along-course RMS {rmsx:.2f} m (not asserted); "
          f"width-at-buoy error m {np.round(werr, 2).tolist()} (max {np.max(np.abs(werr)):.2f}); "
          f"outside 11.5 m: {buoys['outside'].tolist()}")
    assert rms < 1.0 and mx < 1.8, f"sideways error RMS {rms:.2f}, max {mx:.2f} m"
    assert np.max(np.abs(werr)) < 1.2, f"width error {np.max(np.abs(werr)):.2f} m"
    assert path["reliable"][sel].all(), "a centre-line segment could not be solved"
    assert path.attrs.get("note", "").startswith("ESTIMATE")
    side_ok = [(b.side == tt[b.buoy]["side_of_course"]) for b in buoys[buoys["buoy"].isin(list("123456"))].itertuples()]
    assert all(side_ok), "buoy sides do not match the truth"


# ------------------------------------------------------------------ review fixes
def _flat_motion(t, hr, edge=None, valid=None):
    n = len(t)
    hd = np.concatenate([[0.0], np.cumsum(0.5 * (hr[1:] + hr[:-1]) * np.diff(t))])
    return pd.DataFrame({"t_s": t, "valid": np.ones(n, bool) if valid is None else valid, "heading_rate_dps": hr,
                         "heading_deg": hd, "edge_deg": np.zeros(n) if edge is None else edge,
                         "nose_pitch_deg": np.zeros(n), "yaw_rate_body_dps": hr})


def check_isolated_lobe_window_is_capped():
    t = np.arange(0, 10, 0.01)
    hr = 150.0 * np.exp(-0.5 * ((t - 5.0) / 0.5) ** 2)                 # one positive lobe, never changes sign
    mo = _flat_motion(t, hr)
    ev = pd.DataFrame({"event_id": [1], "t_start_s": [4.3], "t_end_s": [5.7], "sign": [1.0]})
    tp = m3.turn_phases(mo, ev, max_cycle_s=6.0)
    assert len(tp) == 1, tp
    r = tp.iloc[0]
    span = r.t_cycle_end_s - r.t_cycle_start_s
    assert span <= 6.0 + 1e-6, f"cycle window {r.t_cycle_start_s:.2f}-{r.t_cycle_end_s:.2f} s is the whole recording"
    assert r.window_source == "lobe_open" and np.isnan(r.pre_turn_angle_deg) and np.isnan(r.exit_angle_deg), r
    print(f"      lobe cap: window {r.t_cycle_start_s:.2f}-{r.t_cycle_end_s:.2f} s ({span:.1f} s), marked {r.window_source}")


def check_edge_changes_ignore_invalid_samples():
    t = np.arange(0, 6, 0.01)
    e = np.where(t < 2.0, -40.0, 40.0).astype(float)
    valid = np.ones(len(t), bool)
    e[(t > 4.0) & (t < 4.5)] = -40.0                    # a glitch back across zero, but flagged invalid
    valid[(t > 4.0) & (t < 4.5)] = False
    ec = m3.edge_changes(pd.DataFrame({"t_s": t, "edge_deg": e, "valid": valid}))
    assert len(ec) == 1 and abs(ec[0] - 2.0) < 0.05, ec


def check_unmeasurable_seed_is_counted_and_empty_events():
    t = np.arange(0, 10, 0.01)
    hr = 150.0 * np.exp(-0.5 * ((t - 5.0) / 0.5) ** 2)
    mo = _flat_motion(t, hr)
    ev = pd.DataFrame({"event_id": [1, 2], "t_start_s": [4.3, 20.0], "t_end_s": [5.7, 21.0], "sign": [1.0, 1.0]})
    tp = m3.turn_phases(mo, ev)
    assert len(tp) == 1 and tp.attrs.get("skipped_seeds") == 1, (len(tp), tp.attrs)
    empty = m3.turn_phases(mo, ev.iloc[0:0])
    assert len(empty) == 0 and "t_turn_start_s" in empty.columns and "window_source" in empty.columns


def check_unreliable_segment_flag():
    t = np.arange(0, 3.0, 0.02)
    h = np.full(len(t), 1.9)                          # ski points 109 deg off the course: no heading offset in +-70 deg closes beta
    off, good = co._segment_offset(t, h, 0, len(t) - 1, 19.0, 16.1)
    assert good is False, (off, good)
    h2 = np.full(len(t), 0.05)
    assert co._segment_offset(t, h2, 0, len(t) - 1, 19.0, 16.1)[1] is True


ALL_CHECKS = [check_turn_exact, check_edge_changes_hysteresis, check_turn_threshold_independent, check_assign_buoys,
              check_course_pass, check_isolated_lobe_window_is_capped, check_edge_changes_ignore_invalid_samples,
              check_unmeasurable_seed_is_counted_and_empty_events, check_unreliable_segment_flag]

if __name__ == "__main__":
    for fn in ALL_CHECKS:
        fn()
        print(f"PASS {fn.__name__}")
