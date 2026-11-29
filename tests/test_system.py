#!/usr/bin/env python3
"""
test_system.py - automated self-test of the whole SkiIMU software chain, WITHOUT hardware.

    python tests/test_system.py            (from the SkiIMU folder)

What it checks
  A  the CSV parser survives damaged files                          (no hardware needed)
  B  the analysis finds the turns that the synthetic generator put in, with the right peaks
  C  mounting calibration recovers a known sensor orientation
  D  summaries / comparisons / statistics behave
  E  the REAL firmware logic (SkiIMU_Logger.ino) compiled on this PC against a software model of the IMU,
     serial port and clock: commands, duplicate START, calibration, fault handling, CSV format
  F  serial_logger.py talking to that simulated board through a pseudo-terminal
  G  the dashboard pages load without errors

What it CANNOT check: real I2C wiring, the real ICM-20948, USB behaviour, or real Uno timing.
Those are covered by the bench tests in docs/GUIDE.md (Part F).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))
import ski_core as sc          # noqa: E402

DEMO = ROOT / "demo_data"
SIM = ROOT / "tests" / "fw_sim"
RESULTS = []


def test(fn):
    def run():
        t0 = time.time()
        try:
            fn()
            RESULTS.append((fn.__name__, True, "", time.time() - t0))
        except SkipTest as e:
            RESULTS.append((fn.__name__, None, str(e), time.time() - t0))
        except Exception:
            RESULTS.append((fn.__name__, False, traceback.format_exc(limit=4), time.time() - t0))
    run.__name__ = fn.__name__
    run._is_test = True
    return run


class SkipTest(Exception):
    pass


def ensure_demo():
    if not (DEMO / "DEMO_run_A.csv").exists() or not (DEMO / "DEMO_run_A_truth_1kHz.csv").exists():
        sys.path.insert(0, str(ROOT / "python"))
        import make_demo_data
        make_demo_data.main()


# ============================================================ A: parser robustness
def demo_text():
    return (DEMO / "DEMO_run_A.csv").read_text()


@test
def A1_parser_baseline():
    rec = sc.parse_recording_text(demo_text())
    assert rec.n_malformed == 0, rec.warnings
    assert len(rec.df) == 4196 and rec.session_ids == [1]
    assert list(rec.df.columns) == sc.CSV_COLUMNS
    # failed-read rows must be NaN, never 0
    bad = rec.df[(rec.df["flags"].astype(int) & 1) != 0]
    assert len(bad) == 2 and bad[["ax_g", "gx_dps", "mx_uT"]].isna().all().all()
    assert rec.sessions[1]["stop"]["samples"] == 4196
    assert abs(rec.sessions[1]["cal"]["gyro_bias_dps"][1] + 1.2) < 0.05


@test
def A2_parser_truncated_garbage_crlf_timestamps():
    t = demo_text()
    lines = t.splitlines()
    # truncated last data line (cable pulled mid-line)
    cut = "\n".join(lines[:-3]) + "\n" + lines[-3][:25]
    rec = sc.parse_recording_text(cut)
    assert rec.n_malformed == 1 and len(rec.df) > 4000
    # garbage lines mixed in
    mixed = lines[:100] + ["xyz,1,2", "\x00\x01\x02garbage", "1,2,3,four,5"] + lines[100:]
    rec = sc.parse_recording_text("\n".join(mixed))
    assert rec.n_malformed == 3 and len(rec.df) == 4196
    # CRLF
    rec = sc.parse_recording_text(t.replace("\n", "\r\n"))
    assert len(rec.df) == 4196
    # Arduino IDE 2 "12:34:56.789 -> " prefixes
    pref = "\n".join(f"12:34:{i % 60:02d}.{i % 1000:03d} -> {ln}" for i, ln in enumerate(lines))
    rec = sc.parse_recording_text(pref)
    assert len(rec.df) == 4196 and rec.n_malformed == 0 and 1 in rec.sessions


@test
def A3_parser_no_header_and_bad_files():
    lines = [ln for ln in demo_text().splitlines() if not ln.startswith("session_id")]
    rec = sc.parse_recording_text("\n".join(lines))
    assert len(rec.df) == 4196 and any("header" in w.lower() for w in rec.warnings)
    for bad in ["", "hello world\nthis is not data\n", "a,b,c\n1,2,3\n4,5,6\n"]:
        try:
            r = sc.parse_recording_text(bad)
            assert r.df.empty or True
            if not r.df.empty:
                raise AssertionError("garbage accepted as data")
        except sc.RecordingError:
            pass
    tmp = Path(tempfile.mkdtemp())
    (tmp / "empty.csv").write_text("")
    for name in ("empty.csv", "missing.csv"):
        try:
            sc.load_recording(tmp / name)
            raise AssertionError("should have failed")
        except sc.RecordingError:
            pass


@test
def A4_quality_report_detects_problems():
    rec = sc.parse_recording_text(demo_text())
    df, sid, _ = sc.select_session(rec)
    q = sc.quality_report(df, sid, rec)
    assert q.n_gaps == 3 and q.n_imu_error_rows == 2 and q.level == "WARN"
    assert abs(q.measured_rate_hz - 100) < 0.5
    # drop 40 rows and remove the stop line => seq gaps + missing stop + count mismatch
    lines = demo_text().splitlines()
    kept = [ln for i, ln in enumerate(lines) if not (500 <= i < 540) and "SESSION_STOP" not in ln]
    rec2 = sc.parse_recording_text("\n".join(kept))
    df2, sid2, _ = sc.select_session(rec2)
    q2 = sc.quality_report(df2, sid2, rec2)
    assert q2.n_seq_gaps >= 1 and any("SESSION_STOP" in i for i in q2.issues)
    # stop summary mismatch is caught
    kept = [ln for i, ln in enumerate(lines) if not (500 <= i < 540)]
    rec3 = sc.parse_recording_text("\n".join(kept))
    df3, sid3, _ = sc.select_session(rec3)
    q3 = sc.quality_report(df3, sid3, rec3)
    assert any("lost or damaged" in i for i in q3.issues)


# ============================================================ B/C: analysis vs known truth
def truth_info(name):
    return json.loads((DEMO / name).read_text())


def mounting_from_demo():
    rec = sc.load_recording(DEMO / "DEMO_mount_cal.csv")
    df, sid, _ = sc.select_session(rec)
    return sc.estimate_mounting_two_pose(df, 100.0)


@test
def C1_mounting_recovers_known_orientation():
    r = mounting_from_demo()
    assert r.ok, r.message
    R_true = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1.0]])
    assert np.abs(r.R - R_true).max() < 0.01, r.R
    assert abs(np.linalg.det(r.R) - 1) < 1e-6 and np.allclose(r.R @ r.R.T, np.eye(3), atol=1e-6)
    assert r.details["gyro_axis_agreement_cos"] > 0.99


@test
def C2_mounting_failure_modes():
    rec = sc.load_recording(DEMO / "DEMO_run_A.csv")      # moving ski: no two still poses
    df, _, _ = sc.select_session(rec)
    r = sc.estimate_mounting_two_pose(df, 100.0)
    assert not r.ok
    # only the flat pose (cut the file after 4 s)
    rec = sc.load_recording(DEMO / "DEMO_mount_cal.csv")
    df, _, _ = sc.select_session(rec)
    flat = df[df["t_ms"] < 4000]
    r = sc.estimate_mounting_two_pose(flat, 100.0)
    assert not r.ok and "need at least 2" in r.message
    # nose raised by only ~3 degrees
    dd = df.copy()
    mid = (dd["t_ms"] > 6000) & (dd["t_ms"] < 10000)
    dd.loc[mid, "ay_g"] = dd.loc[mid, "ay_g"] * 0.12
    dd.loc[mid, "az_g"] = np.sqrt(1 - dd.loc[mid, "ay_g"] ** 2)
    r = sc.estimate_mounting_two_pose(dd, 100.0)
    assert not r.ok and "differ by only" in r.message


def run_demo(name, R=None, **kw):
    cfg = sc.ProcessingConfig(mounting=None if R is None else R.tolist(), **kw)
    return sc.analyze(DEMO / name, cfg, sc.DetectionParams())


@test
def B1_turn_detection_and_peaks_match_truth():
    R = mounting_from_demo().R
    for name, tfile in (("DEMO_run_A.csv", "DEMO_run_A_truth.json"), ("DEMO_run_B.csv", "DEMO_run_B_truth.json")):
        res = run_demo(name, R)
        truth = truth_info(tfile)["turns"]
        m = res.metrics
        assert len(m) == len(truth) == 6, (name, len(m))
        for (_, row), tr in zip(m.iterrows(), truth):
            centre = (row.t_start_s + row.t_end_s) / 2
            assert abs(centre - tr["center_s"]) < 0.2, (centre, tr["center_s"])
            assert row.direction == tr["direction"]
            err = abs(abs(row.peak_yaw_rate_dps) - abs(tr["peak_yaw_dps"])) / abs(tr["peak_yaw_dps"])
            assert err < 0.10, (name, row.peak_yaw_rate_dps, tr["peak_yaw_dps"])
        # net rotation inside the window is smaller than the true turn (tails excluded) but of the right order
        for (_, row), tr in zip(m.iterrows(), truth):
            assert 0.55 < abs(row.net_yaw_deg) / abs(tr["net_yaw_deg"]) < 1.05
        assert 0.3 < sc.rotation_energy_fraction(res.timeline, res.events, "yaw") <= 1.0


@test
def B2_wrong_mounting_is_detectable():
    res_ok = run_demo("DEMO_run_A.csv", mounting_from_demo().R)
    res_bad = run_demo("DEMO_run_A.csv", None)           # sensor axes assumed = ski axes (wrong here)
    # with the wrong mapping, roll and pitch rates are swapped (this mount is rotated 90 deg about vertical)
    a = res_ok.metrics["peak_roll_rate_dps"].abs().mean()
    b = res_bad.metrics["peak_pitch_rate_dps"].abs().mean()
    assert abs(a - b) / a < 0.15, (a, b)


@test
def B3_gyro_bias_header_vs_leadin_and_none():
    rec = sc.load_recording(DEMO / "DEMO_run_A.csv")
    df, sid, _ = sc.select_session(rec)
    meta = rec.sessions[sid]
    bh, sh, _ = sc.estimate_gyro_bias(df, meta["cal"], "header", 2.0, 100.0)
    bl, sl, _ = sc.estimate_gyro_bias(df, meta["cal"], "leadin", 2.0, 100.0)
    assert sh == "header" and sl == "leadin" and np.abs(bh - bl).max() < 0.15
    assert np.abs(bh - np.array([0.8, -1.2, 0.5])).max() < 0.05
    b0, s0, notes = sc.estimate_gyro_bias(df, {}, "header", 2.0, 100.0)
    assert s0 == "none" and not b0.any() and notes
    # moving start => lead-in refused
    moving = df[df["t_ms"] > 10000].reset_index(drop=True)
    bm, sm, notes = sc.estimate_gyro_bias(moving, {}, "leadin", 2.0, 100.0)
    assert sm == "none"


@test
def B4_filtering_and_sensitivity():
    R = mounting_from_demo().R
    base = run_demo("DEMO_run_A.csv", R)
    rec = sc.load_recording(DEMO / "DEMO_run_A.csv")
    sens = sc.filter_sensitivity(base.df, base.meta_session, base.timeline.cfg, base.events, sc.DetectionParams(),
                                 cutoffs=(4, 8, 15, 30))
    assert len(sens) == 4 * 6
    g = sens[sens.event_id == 3].sort_values("cutoff_hz")["peak_rate_dps"].abs().to_numpy()
    assert np.all(np.diff(g) >= -0.5), g                # lower cutoff never raises the peak
    # zero-phase: time of peak barely moves with cutoff
    tp = sens[sens.event_id == 3]["t_peak_s"].to_numpy()
    assert tp.max() - tp.min() < 0.12, tp


@test
def B5_orientation_estimate_vs_truth():
    import make_demo_data as md
    R = mounting_from_demo().R
    res = run_demo("DEMO_run_A.csv", R)
    truth, _ = md.generate_truth(seed=1)
    tl = res.timeline.df
    tt = truth["t"]
    roll_true = np.interp(tl["t_s"], tt, truth["roll_deg_true"])
    m = tl["roll_deg"].notna() & (tl["t_s"] > 3)
    err = (tl.loc[m, "roll_deg"] - roll_true[m]).to_numpy()
    rms = float(np.sqrt(np.mean(err ** 2)))
    print(f"      orientation: roll estimate RMS error vs synthetic truth = {rms:.1f} deg "
          f"(range of true roll {roll_true.min():.0f}..{roll_true.max():.0f})")
    assert rms < 10.0
    assert np.isfinite(tl["yaw_rel_deg"]).any()


@test
def B6_manual_events():
    R = mounting_from_demo().R
    ann = pd.DataFrame({"start_s": [6.0, 12.5], "end_s": [8.0, 14.5], "label": ["t1", "t2"]})
    res = sc.analyze(DEMO / "DEMO_run_A.csv", sc.ProcessingConfig(mounting=R.tolist()), sc.DetectionParams(),
                     manual_events=sc.manual_events_to_table(ann))
    assert len(res.metrics) == 2 and (res.metrics["source"] == "manual").all()
    assert res.metrics.loc[0, "direction"] == "left" and res.metrics.loc[1, "direction"] == "right"
    assert abs(res.metrics.loc[0, "duration_s"] - 2.0) < 1e-6
    tmp = Path(tempfile.mkdtemp())
    sc.save_annotations(tmp, "x/run.csv", ann)
    back = sc.load_annotations(tmp, "x/run.csv")
    assert len(back) == 2 and back.loc[1, "label"] == "t2"


@test
def B7_detection_parameters_matter():
    R = mounting_from_demo().R
    rec = sc.load_recording(DEMO / "DEMO_run_A.csv")
    df, sid, _ = sc.select_session(rec)
    tl = sc.process_session(df, rec.sessions[sid], sc.ProcessingConfig(mounting=R.tolist()))
    n_default = len(sc.detect_turns(tl, sc.DetectionParams()))
    n_strict = len(sc.detect_turns(tl, sc.DetectionParams(min_peak_dps=180, start_dps=60)))
    n_loose = len(sc.detect_turns(tl, sc.DetectionParams(start_dps=15, end_dps=8, min_peak_dps=20, min_net_deg=5)))
    assert n_default == 6 and n_strict < 6 and n_loose >= 6
    n_roll = len(sc.detect_turns(tl, sc.DetectionParams(channel="roll", start_dps=60, min_peak_dps=100, min_net_deg=30)))
    assert n_roll >= 6            # edge changes also show up on the roll channel


# ============================================================ D: summaries and statistics
def make_summary_root():
    """Run the CLI on both demo files with --save into a fresh folder; returns the folder."""
    tmp = Path(tempfile.mkdtemp())
    R = mounting_from_demo().R
    mp = tmp / "config" / "mounting.json"
    sc.save_mounting(mp, R, {"x": 1}, "test")
    R2, info = sc.load_mounting(mp)
    assert np.allclose(R, R2)
    import analyze_cli
    for name in ("DEMO_run_A.csv", "DEMO_run_B.csv"):
        rc = analyze_cli.main([str(DEMO / name), "--mounting", str(mp), "--save", "--root", str(tmp),
                               "--html", str(tmp / (name + ".html"))])
        assert rc == 0
    return tmp


@test
def D1_summary_files_upsert_and_cli():
    tmp = make_summary_root()
    mp = tmp / "config" / "mounting.json"
    import analyze_cli
    rc = analyze_cli.main([str(DEMO / "DEMO_run_A.csv"), "--mounting", str(mp), "--save", "--root", str(tmp)])
    assert rc == 0
    ss = pd.read_csv(tmp / "summary" / "session_summary.csv")
    tt = pd.read_csv(tmp / "summary" / "turns_all.csv")
    assert len(ss) == 2, ss                                   # re-saving replaced, not duplicated
    assert len(tt) == 12 and set(tt["file"]) == {"DEMO_run_A.csv", "DEMO_run_B.csv"}
    assert {"lowpass_hz", "start_dps", "mounting", "rope_length_m"} <= set(ss.columns)
    assert (tmp / "DEMO_run_A.csv.html").stat().st_size > 10000
    # error path: nonexistent file returns code 2, no traceback
    assert analyze_cli.main([str(tmp / "nope.csv")]) == 2


@test
def D2_statistics():
    rng = np.random.default_rng(0)
    # interval coverage: with NO true difference, a 95% interval should contain 0 about 95% of the time
    # (checked at n=6 turns per group, the typical size here)
    hits = 0
    N = 400
    for _ in range(N):
        x = rng.normal(100, 10, 6)
        y = rng.normal(100, 10, 6)
        _, lo, hi = sc.welch_diff_ci(x, y)
        hits += lo <= 0 <= hi
    cov = hits / N
    print(f"      95% interval coverage at n=6 per group: {cov:.3f}")
    assert 0.92 <= cov <= 0.985, cov
    # a real 40-unit shift must be detected, with a sensible estimate
    a = rng.normal(100, 10, 8)
    shifted = rng.normal(140, 10, 8)
    d2, lo2, hi2 = sc.welch_diff_ci(a, shifted)
    assert lo2 > 0 and 25 < d2 < 55
    g = sc.hedges_g(a, shifted)
    assert 2 < g < 6
    assert np.isnan(sc.hedges_g([1.0], [2.0, 3.0]))
    assert all(np.isnan(v) for v in sc.welch_diff_ci([1.0], [2.0, 3.0]))
    assert sc.welch_diff_ci([5, 5, 5], [5, 5, 5]) == (0.0, 0.0, 0.0)          # zero spread must not crash
    cs = sc.consistency_summary(pd.DataFrame({"direction": ["left", "right"] * 3, "peak_yaw_rate_dps": [100, -110, 105, -95, 98, -102.0]}))
    allrow = cs[(cs.group == "all") & (cs.metric == "peak_yaw_rate_dps")].iloc[0]
    assert 100 < allrow["mean"] < 105 and allrow["cv_pct"] < 10          # compared by magnitude


# ============================================================ E: firmware logic in a software model
def build_harness():
    if shutil.which("g++") is None:
        raise SkipTest("g++ not available")
    exe = SIM / "fw_harness"
    srcs = [SIM / "fw_harness.cpp", ROOT / "arduino" / "SkiIMU_Logger" / "SkiIMU_Logger.ino"] + list((SIM / "mock").glob("*.h"))
    if not exe.exists() or exe.stat().st_mtime < max(s.stat().st_mtime for s in srcs):
        r = subprocess.run(["g++", "-std=c++17", "-O1", "-Wall", "-Wno-unused-function", "-I" + str(SIM / "mock"),
                            "-I" + str(SIM), "-o", str(exe), str(SIM / "fw_harness.cpp")], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    return exe


def run_sim(scenario, eeprom, env=None, truth="DEMO_run_A_truth_1kHz.csv"):
    exe = build_harness()
    e = dict(os.environ)
    e.update(env or {})
    r = subprocess.run([str(exe), str(SIM / scenario), str(DEMO / truth), str(eeprom)], capture_output=True, env=e, timeout=120)
    assert r.returncode == 0, r.stderr.decode()
    return r.stdout.decode("latin-1")


def msgs(text, tag):
    return [ln for ln in text.splitlines() if ln.startswith("# " + tag)]


@test
def E1_firmware_full_session():
    tmp = Path(tempfile.mkdtemp())
    out = run_sim("scenario_full.txt", tmp / "e.bin")
    assert len(msgs(out, "SESSION_START")) == 1 and len(msgs(out, "SESSION_STOP")) == 1
    assert msgs(out, "ERROR unknown command 'BOGUS'")                        # invalid command handled
    assert msgs(out, "WARN already recording")                               # duplicate START ignored
    assert msgs(out, "WARN not recording")                                   # duplicate STOP ignored
    assert msgs(out, "CAL_OK") and msgs(out, "READY imu=OK")
    # every non-'#' line is either the header or a 16-field CSV row
    data = [ln for ln in out.splitlines() if ln and not ln.startswith("#")]
    assert data[0].startswith("session_id,seq,t_ms")
    assert all(len(ln.split(",")) == 17 for ln in data)  # 16 fields + crc
    rec = sc.parse_recording_text(out)
    assert rec.n_malformed == 0
    df, sid, _ = sc.select_session(rec)
    stop = rec.sessions[sid]["stop"]
    assert len(df) == stop["samples"] > 3500, (len(df), stop)
    t = df["t_ms"].to_numpy()
    assert t[0] == 0.0 and np.all(np.diff(t) > 0)
    dt = np.diff(t)
    assert abs(np.median(dt) - 10.0) < 0.1
    assert (df["seq"].diff().dropna() == 1).all()
    # 'missed' accounting equals what the timestamps imply
    implied = int(np.sum(np.round(dt[dt > 15] / 10.0) - 1))
    assert stop["missed"] == implied == int(df["missed"].iloc[-1]), (stop["missed"], implied)
    # late rows are flagged
    assert ((df["flags"].astype(int) & 16) != 0).sum() >= implied
    assert abs(rec.sessions[sid]["cal"]["gyro_bias_dps"][1] + 1.2) < 0.06
    assert (df["cal"] == 1).all()
    print(f"      firmware sim: {len(df)} rows, median dt {np.median(dt):.3f} ms, max_work_us={stop['max_work_us']} "
          f"(simulated, NOT measured on a Uno), missed={stop['missed']}")
    # and the analysis tool finds the turns in the firmware's own output
    R = mounting_from_demo().R
    res = sc.analyze_from_df = None
    cfg = sc.ProcessingConfig(mounting=R.tolist())
    tl = sc.process_session(df, rec.sessions[sid], cfg)
    ev = sc.detect_turns(tl, sc.DetectionParams())
    met = sc.events_with_metrics(tl, ev)
    truth = truth_info("DEMO_run_A_truth.json")["turns"]
    start_offset = rec.sessions[sid]["start"]["boot_ms"] / 1000.0
    assert len(met) == 6, len(met)
    for (_, row), tr in zip(met.iterrows(), truth):
        centre = (row.t_start_s + row.t_end_s) / 2 + start_offset
        assert abs(centre - tr["center_s"]) < 0.25, (centre, tr["center_s"])
        assert abs(abs(row.peak_yaw_rate_dps) - abs(tr["peak_yaw_dps"])) / abs(tr["peak_yaw_dps"]) < 0.12
    return out


@test
def E2_firmware_fault_handling():
    tmp = Path(tempfile.mkdtemp())
    out = run_sim("scenario_faults.txt", tmp / "e.bin")
    assert msgs(out, "ERROR busy calibrating")
    assert msgs(out, "ERROR IMU stopped responding")
    stops = msgs(out, "SESSION_STOP")
    assert len(stops) == 2 and "reason=sensor_lost" in stops[0] and "reason=user_stop" in stops[1]
    assert msgs(out, "ERROR cannot START: IMU not initialised")              # refused after sensor loss
    assert msgs(out, "ERROR cannot CALIBRATE")
    assert msgs(out, "IMU_OK initialised")                                   # INIT recovered
    rec = sc.parse_recording_text(out)
    assert rec.n_malformed == 0
    df1, _, _ = sc.select_session(rec, 1)
    err = df1[(df1["flags"].astype(int) & 1) != 0]
    assert len(err) == 140, len(err)                                         # 30 failed + 10 all-zero + 100 before auto-stop
    assert err[["ax_g", "ay_g", "az_g", "gx_dps", "gy_dps", "gz_dps", "mx_uT", "my_uT", "mz_uT", "temp_c"]].isna().all().all()
    magbad = df1[(df1["flags"].astype(int) & 2) != 0]
    assert len(magbad) >= 25 and magbad[["mx_uT", "my_uT", "mz_uT"]].isna().all().all() and magbad["ax_g"].notna().all()
    assert rec.sessions[1]["stop"]["error_rows"] == 140
    stall = df1[(df1["flags"].astype(int) & 16) != 0]
    assert len(stall) >= 1 and df1["missed"].iloc[-1] >= 2                   # the 35 ms stall was noticed
    # quality report of a damaged session says so
    q = sc.quality_report(df1, 1, rec)
    assert q.level in ("WARN", "BAD") and q.n_imu_error_rows == 140


@test
def E3_firmware_calibration_rejects_motion_and_no_sensor():
    tmp = Path(tempfile.mkdtemp())
    out = run_sim("scenario_calfail.txt", tmp / "e.bin")
    assert msgs(out, "CAL_FAIL reason=ski_was_moving") and not msgs(out, "CAL_OK")
    assert msgs(out, "STATUS cal=NONE")
    rec = sc.parse_recording_text(out)
    df, _, _ = sc.select_session(rec)
    assert (df["cal"] == 0).all()
    out = run_sim("scenario_boot_nosensor.txt", tmp / "e2.bin", env={"SIM_BEGIN_FAIL": "1"})
    assert msgs(out, "READY imu=FAILED") and msgs(out, "ERROR cannot START") and msgs(out, "STATUS fw=1.1 mode=IDLE imu=NOT_READY")
    assert not [ln for ln in out.splitlines() if ln and not ln.startswith("#")]      # no data lines at all


@test
def E4_session_id_persists_across_power_cycles():
    tmp = Path(tempfile.mkdtemp())
    ids = []
    for _ in range(3):
        out = run_sim("scenario_full.txt", tmp / "e.bin")
        ids.append(int(msgs(out, "SESSION_START")[0].split("id=")[1].split()[0]))
    assert ids == [1, 2, 3], ids


@test
def E5_firmware_is_idle_until_commanded():
    tmp = Path(tempfile.mkdtemp())
    (tmp / "idle.txt").write_text("RUN 3\n")
    out = run_sim(str(tmp / "idle.txt"), tmp / "e.bin")
    assert not [ln for ln in out.splitlines() if ln and not ln.startswith("#")]


# ============================================================ F: serial logger against the simulated board
@test
def E6_row_checksum():
    """Firmware CRC-8 matches Python's; a single altered character is caught; old files still load."""
    import ski_crc
    assert ski_crc.crc8(b"123456789") == 0xF4                               # standard CRC-8/SMBUS check value
    tmp = Path(tempfile.mkdtemp())
    out = run_sim("scenario_full.txt", tmp / "e.bin")
    lines = out.splitlines()
    rows = [ln for ln in lines if ln and not ln.startswith("#") and not ln.startswith("session_id")]
    assert len(rows) > 3000 and all(ski_crc.row_crc_status(r) for r in rows)    # every simulated row verifies
    rec = sc.parse_recording_text(out)
    assert rec.has_crc and rec.n_crc_failed == 0 and rec.n_malformed == 0
    assert "crc" not in rec.df.columns and list(rec.df.columns) == sc.CSV_COLUMNS
    assert not any("Header differs" in w for w in rec.warnings), rec.warnings   # crc column is expected (fixed 2026-11-04)
    # damage 30 rows: change one digit that still leaves a valid-looking number
    rng = np.random.default_rng(3)
    bad_idx = set(rng.choice(len(rows), 30, replace=False).tolist())
    damaged, k = [], 0
    for ln in lines:
        if ln in rows[:0]:
            pass
        damaged.append(ln)
    ridx = {}
    for i, ln in enumerate(lines):
        if ln and not ln.startswith("#") and not ln.startswith("session_id"):
            ridx[len(ridx)] = i
    for j in bad_idx:
        i = ridx[j]
        ln = lines[i]
        pos = next(p for p, c in enumerate(ln) if c.isdigit() and p > 5)
        lines[i] = ln[:pos] + str((int(ln[pos]) + 1) % 10) + ln[pos + 1:]
    rec2 = sc.parse_recording_text("\n".join(lines))
    assert rec2.n_crc_failed == 30 and len(rec2.df) == len(rec.df) - 30, (rec2.n_crc_failed, len(rec2.df))
    df2, sid2, _ = sc.select_session(rec2)
    q2 = sc.quality_report(df2, sid2, rec2)
    assert any("checksum" in i for i in q2.issues)
    # an old 16-column file (no checksum) still loads, with a note
    old = "\n".join(ln.rsplit(",", 1)[0] if (ln and not ln.startswith("#")) else ln for ln in out.splitlines())
    rec3 = sc.parse_recording_text(old)
    assert not rec3.has_crc and rec3.n_malformed == 0 and len(rec3.df) == len(rec.df)
    assert any("no row checksums" in w for w in rec3.warnings)



def start_pty_board(eeprom):
    import pty
    exe = build_harness()
    master, slave = pty.openpty()
    import tty
    tty.setraw(slave)
    port = os.ttyname(slave)
    proc = subprocess.Popen([str(exe), "--realtime", str(DEMO / "DEMO_run_A_truth_1kHz.csv"), str(eeprom)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
    alive = {"v": True}

    def m2p():
        while alive["v"]:
            try:
                d = os.read(master, 1024)
                if not d:
                    break
                proc.stdin.write(d)
            except OSError:
                break

    def p2m():
        while alive["v"]:
            try:
                d = proc.stdout.read1(4096) if hasattr(proc.stdout, "read1") else os.read(proc.stdout.fileno(), 4096)
                if not d:
                    break
                os.write(master, d)
            except OSError:
                break

    ths = [threading.Thread(target=m2p, daemon=True), threading.Thread(target=p2m, daemon=True)]
    for t in ths:
        t.start()

    def kill():
        alive["v"] = False
        proc.kill()
        try:
            os.close(master)
        except OSError:
            pass
    return port, kill, slave


@test
def F1_logger_end_to_end_and_disconnect():
    if shutil.which("g++") is None:
        raise SkipTest("g++ not available")
    import serial_logger
    tmp = Path(tempfile.mkdtemp())
    # ---- normal calibrate + 4 s recording
    port, kill, slave = start_pty_board(tmp / "e.bin")
    try:
        rc = serial_logger.main(["--port", port, "--baud", "115200", "--out", str(tmp / "raw"),
                                 "--calibrate", "--duration", "4", "--quiet"])
    finally:
        kill()
    files = sorted((tmp / "raw").glob("*.csv"))
    assert rc == 0 and len(files) == 1, (rc, files)
    meta = json.loads(files[0].with_suffix(".meta.json").read_text())
    lg = meta["logger"]
    assert lg["complete"] and lg["row_count_matches_arduino"] and lg["bad_lines_skipped"] == 0
    assert 380 <= lg["rows_received"] <= 420, lg
    rec = sc.load_recording(files[0])
    df, sid, _ = sc.select_session(rec)
    q = sc.quality_report(df, sid, rec)
    assert len(df) == lg["rows_received"] and q.level in ("OK", "WARN")
    assert "gyro_bias_dps" in rec.sessions[sid]["cal"]
    print(f"      logger: {len(df)} rows over {q.duration_s:.2f} s -> {files[0].name}, quality {q.level}")
    # ---- cable pulled mid-recording
    port, kill, slave = start_pty_board(tmp / "e2.bin")
    threading.Timer(3.2, kill).start()
    rc = serial_logger.main(["--port", port, "--baud", "115200", "--out", str(tmp / "raw2"), "--duration", "30", "--quiet"])
    files = sorted((tmp / "raw2").glob("*.csv"))
    assert files, "partial file must be kept"
    lg = json.loads(files[0].with_suffix(".meta.json").read_text())["logger"]
    assert lg["complete"] is False and "lost" in lg["close_reason"] and lg["rows_received"] > 50, lg
    assert rc == 1
    q = sc.quality_report(*sc.select_session(sc.load_recording(files[0]))[:2], sc.load_recording(files[0]))
    assert any("SESSION_STOP" in i for i in q.issues)                         # analysis flags the truncated file


# ============================================================ G: dashboard
@test
def G1_dashboard_pages():
    from streamlit.testing.v1 import AppTest
    tmp = make_summary_root()
    for sub in ("raw",):
        (tmp / sub).mkdir(exist_ok=True)
    for f in DEMO.glob("DEMO_*.csv"):
        if "truth" not in f.name:
            shutil.copy(f, tmp / "raw" / f.name)
            m = f.with_suffix(".meta.json")
            if m.exists():
                shutil.copy(m, tmp / "raw" / m.name)
    pyfile = str(ROOT / "python" / "dashboard.py")

    def fresh(root):
        at = AppTest.from_file(pyfile, default_timeout=180)
        at.run()
        at.sidebar.text_input[0].set_value(str(root)).run()
        return at

    def assert_clean(at, what):
        assert not at.exception, (what, [e.value for e in at.exception])

    # page 1 for every demo recording, with the saved mounting
    at = fresh(tmp)
    assert_clean(at, "load")
    names = [o for o in at.selectbox[0].options]
    assert any("DEMO_run_A" in n for n in names)
    at.selectbox[0].select([o for o in at.selectbox[0].options if "DEMO_run_A" in o][0]).run()
    assert_clean(at, "run A")
    assert any("Turns: 6 found" in s.value for s in at.subheader), [s.value for s in at.subheader]
    q = [m.value for m in at.metric if m.label == "Data quality"]
    assert q and ("WARN" in q[0] or "OK" in q[0])
    # manual-events mode
    radios = [r for r in at.sidebar.radio if r.label == "Events"]
    radios[0].set_value("Manual (my annotations)").run()
    assert_clean(at, "manual mode")
    # page 2 (compare)
    at = fresh(tmp)
    at.sidebar.radio[0].set_value("2 · Compare sessions").run()
    assert_clean(at, "compare")
    assert at.multiselect, "compare page did not render the session chooser"
    # page 3 (mounting)
    at = fresh(tmp)
    at.sidebar.radio[0].set_value("3 · Mounting calibration").run()
    assert_clean(at, "mounting")
    # page 4
    at = fresh(tmp)
    at.sidebar.radio[0].set_value("4 · Definitions & cautions").run()
    assert_clean(at, "definitions")
    # a damaged file in the data folder is reported, not a crash
    (tmp / "raw" / "zzz_broken.csv").write_text("this,is,not\na recording\n")
    at = fresh(tmp)
    at.selectbox[0].select([o for o in at.selectbox[0].options if "zzz_broken" in o][0]).run()
    assert_clean(at, "broken file")
    assert at.error, "a broken file should produce a visible error message"


def main():
    ensure_demo()
    tests = [v for v in globals().values() if callable(v) and getattr(v, "_is_test", False)]
    only = sys.argv[1:]
    for t in tests:
        if only and not any(t.__name__.startswith(o) for o in only):
            continue
        t()
        name, ok, msg, dt = RESULTS[-1]
        status = {True: "PASS", False: "FAIL", None: "SKIP"}[ok]
        print(f"{status}  {name}  ({dt:.1f}s)" + (f"\n{msg}" if msg and ok is not True else ""))
    n_fail = sum(1 for r in RESULTS if r[1] is False)
    print(f"\n{sum(1 for r in RESULTS if r[1])} passed, {n_fail} failed, {sum(1 for r in RESULTS if r[1] is None)} skipped")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
