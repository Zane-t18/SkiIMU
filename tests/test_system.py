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
  G  every dashboard page renders (Streamlit AppTest), demo turns match the stored summary, calibrate default
  H  Import page and pull_runs against a simulated RP2040 board (lists, skips, saves, rejects corrupt, never deletes)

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


# ============================================================ G: dashboard pages (Streamlit AppTest, no browser)
DASH = str(ROOT / "python" / "dashboard.py")
PAGES = ["views/import_runs.py", "views/analyze.py", "views/motion3d.py", "views/compare.py", "views/calibrate.py", "views/reference.py"]


def new_app(**state):
    """A fresh dashboard AppTest with session-state pre-set (source/present/data_folder ...), already run once."""
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(DASH, default_timeout=180)
    for k, v in state.items():
        at.session_state[k] = v
    at.run()
    return at


def goto(at, page):
    at.switch_page(page).run()
    return at


def no_exc(at, what):
    assert not at.exception, (what, [e.value for e in at.exception])


def md_text(at):
    return " ".join(m.value for m in at.markdown)


def tile_values(at):
    import re
    return re.findall(r'ski-value">([^<]*)', md_text(at))


def figure_trace_types(at):
    types = []
    for el in at.get("plotly_chart"):
        spec = json.loads(el.proto.spec)
        types += [t.get("type", "scatter") for t in spec.get("data", [])]
    return types


def more_signals_group(at):
    for g in at.get("button_group"):
        if "Orientation estimate" in [o.content for o in g.proto.options]:
            return g
    raise AssertionError("More signals control not found on Analyze")


@test
def G1_dashboard_pages():
    at = new_app(source="demo")
    no_exc(at, "load")
    # all five pages render with the demo source
    for pg in PAGES:
        goto(at, pg)
        no_exc(at, pg)
    # Analyze, recording run A: 6 turns
    goto(at, "views/analyze.py")
    rd = at.sidebar.radio[0]
    assert "DEMO_run_A.csv" in rd.options, rd.options
    rd.set_value("DEMO_run_A.csv").run()
    no_exc(at, "run A")
    assert tile_values(at)[0] == "6" and "Turns found" in md_text(at), tile_values(at)
    assert "Turns (6)" in [t.label for t in at.tabs], [t.label for t in at.tabs]
    # manual-events mode (no hand marks yet -> still renders; then two marked turns are used)
    at.session_state["an_mode"] = "Manual (my annotations)"
    at.run()
    no_exc(at, "manual mode")
    at.session_state["ann_DEMO_run_A.csv"] = {"edited_rows": {}, "deleted_rows": [],
                                             "added_rows": [{"start_s": 6.5, "end_s": 7.6}, {"start_s": 12.9, "end_s": 14.0}]}
    at.run()
    no_exc(at, "manual mode with marks")
    assert tile_values(at)[0] == "2", tile_values(at)
    # More signals: Orientation selected, then switched off -> falls back to the first option, no exception
    at.session_state["an_mode"] = "Automatic (thresholds)"
    at.session_state["an_more"] = "Orientation estimate"
    at.run()
    no_exc(at, "orientation selected")
    at.session_state["an_orient"] = False
    at.run()
    no_exc(at, "orientation toggled off while selected")
    assert at.session_state["an_more"] == "Roll rate", at.session_state["an_more"]
    # source / present persist across page switches, and un-clicking the source control does not raise
    at = new_app(source="demo", present=True)
    for pg in PAGES + ["views/analyze.py"]:
        goto(at, pg)
        no_exc(at, f"persist {pg}")
        assert at.session_state["source"] == "demo" and at.session_state["present"] is True, pg
    grp = [g for g in at.sidebar.get("button_group")]
    assert grp, "source control not found"
    grp[0].set_value(None).run()
    no_exc(at, "source control un-clicked")
    goto(at, "views/compare.py")
    no_exc(at, "after un-click")
    # manual turns: add 2, save, rerun -> still exactly 2 (saved rows must not be appended again)
    tmp = Path(tempfile.mkdtemp())
    (tmp / "raw").mkdir()
    shutil.copy(DEMO / "DEMO_run_A.csv", tmp / "raw" / "DEMO_run_A.csv")
    at = new_app(source="mine", data_folder=str(tmp), an_mode="Manual (my annotations)")
    goto(at, "views/analyze.py")
    no_exc(at, "manual save setup")
    at.session_state["ann_DEMO_run_A.csv"] = {"edited_rows": {}, "deleted_rows": [], "added_rows": [
        {"start_s": 6.5, "end_s": 7.6}, {"start_s": 12.9, "end_s": 14.0}]}
    at.run()
    assert tile_values(at)[0] == "2", tile_values(at)
    [b for b in at.button if b.label == "Save annotations"][0].click().run()
    no_exc(at, "save annotations")
    assert tile_values(at)[0] == "2", tile_values(at)
    at.run()
    assert tile_values(at)[0] == "2", tile_values(at)
    # a demo-marked file under My data still shows the SYNTHETIC badge
    assert "SYNTHETIC" in md_text(at)
    # a broken uploaded CSV is reported, not a crash
    at = new_app(source="demo", uploaded_csv=("bad.csv", "hello,world\nnot,data\n"))
    goto(at, "views/analyze.py")
    no_exc(at, "broken upload")
    assert any("Could not read this file" in e.value for e in at.error), [e.value for e in at.error]


@test
def G2_views_render_demo():
    for pres in (False, True):
        at = new_app(source="demo", present=pres)
        for pg in PAGES:
            goto(at, pg)
            no_exc(at, f"{pg} present={pres}")
            assert "SYNTHETIC" in md_text(at), f"{pg}: SYNTHETIC badge missing (present={pres})"
            if pg == "views/analyze.py":
                labels = [b.label for b in at.button]
                pops = [p.proto.popover.label for p in at.get("popover")]
                n_dl = len(at.get("download_button"))
                if pres:
                    assert not any(l.startswith("Settings") for l in pops), pops
                    assert "Save to summary" not in labels and n_dl == 0, (labels, n_dl)
                else:
                    assert any(l.startswith("Settings") for l in pops) and "Save to summary" in labels
                # every More-signals option renders, and none draws a WebGL (scattergl) trace
                opts = [o.content for o in more_signals_group(at).proto.options]
                assert len(opts) == 4 and "Orientation estimate" in opts, opts
                for o in opts:
                    more_signals_group(at).set_value(o).run()
                    no_exc(at, f"More signals '{o}' present={pres}")
                    assert at.get("plotly_chart"), f"no chart for {o}"
                    assert "scattergl" not in figure_trace_types(at), f"scattergl trace for {o}"
            if pg == "views/compare.py":
                m = md_text(at)
                for lab in ("A mean", "B mean", "B − A", "95% CI"):
                    assert lab in m, f"Compare tile '{lab}' missing (present={pres})"
            if pg == "views/reference.py":
                everything = md_text(at) + " ".join(h.value for h in at.subheader) + " ".join(h.value for h in at.header) \
                    + " ".join(e.label for e in at.expander)
                assert "How to read the dashboard" in everything


@test
def G3_demo_turns_match_summary():
    # The stored demo_data/summary/turns_all.csv must be what the analysis gives today (default settings,
    # no mounting). Excluded columns: NONE - the stored file has no analysis date/time column ("date" is the
    # recording date from the .meta.json, which is fixed), so every column is compared.
    import analyze_cli
    tmp = Path(tempfile.mkdtemp())
    import contextlib
    import io
    for name in ("DEMO_run_A.csv", "DEMO_run_B.csv"):
        with contextlib.redirect_stdout(io.StringIO()):
            assert analyze_cli.main([str(DEMO / name), "--save", "--root", str(tmp)]) == 0
    assert sorted(p.name for p in tmp.iterdir()) == ["summary"]            # wrote only under tmp
    new = pd.read_csv(tmp / "summary" / "turns_all.csv")
    ref = pd.read_csv(DEMO / "summary" / "turns_all.csv")
    key = ["file", "event_id", "direction"]
    new = new.sort_values(key).reset_index(drop=True)
    ref = ref.sort_values(key).reset_index(drop=True)
    assert list(new.columns) == list(ref.columns), set(new.columns) ^ set(ref.columns)
    assert new[key].equals(ref[key]), (new[key], ref[key])
    assert len(new) == len(ref) and set(new["file"]) == {"DEMO_run_A.csv", "DEMO_run_B.csv"}
    for c in ref.columns:
        if c in key:
            continue
        if pd.api.types.is_numeric_dtype(ref[c]) and pd.api.types.is_numeric_dtype(new[c]):
            assert np.allclose(new[c].to_numpy(float), ref[c].to_numpy(float), rtol=0, atol=1e-9, equal_nan=True), c
        else:
            assert new[c].fillna("").astype(str).equals(ref[c].fillna("").astype(str)), c


@test
def G3b_dashboard_defaults_match_core():
    import ast
    import dataclasses
    src = (ROOT / "python" / "views" / "analyze.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    dflt = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                and any(getattr(t, "id", "") == "DEFAULTS" for t in n.targets))
    cfg = {f.name: f.default for f in dataclasses.fields(sc.ProcessingConfig)}
    prm = {f.name: f.default for f in dataclasses.fields(sc.DetectionParams)}
    want = {"an_cutoff": cfg["lowpass_hz"], "an_bias": cfg["bias_source"], "an_channel": prm["channel"],
            "an_start": prm["start_dps"], "an_end": prm["end_dps"], "an_minpeak": prm["min_peak_dps"],
            "an_mindur": prm["min_duration_s"], "an_merge": prm["merge_gap_s"], "an_minnet": prm["min_net_deg"],
            "an_smooth": cfg["detect_smooth_hz"]}
    for k, v in want.items():
        assert dflt[k] == v, (k, dflt[k], v)
    ui_only = {"an_mode", "an_orient", "an_raw", "an_axis"}
    assert set(dflt) == set(want) | ui_only, set(dflt) ^ (set(want) | ui_only)


@test
def G5_detection_explain():
    import dataclasses
    sys.path.insert(0, str(ROOT / "python"))
    from detect_explain import explain_candidates

    def timeline(name, **cfgkw):
        rec = sc.load_recording(DEMO / name)
        df, sid, _ = sc.select_session(rec, None)
        return sc.process_session(df, rec.sessions.get(sid, {}), sc.ProcessingConfig(**cfgkw))

    # (a) kept candidates == detect_turns, exactly, for default and non-default settings
    sets = [({}, {}), ({}, dict(min_duration_s=0.2, min_net_deg=20.0)),
            (dict(detect_smooth_hz=12.0), dict(min_peak_dps=150.0)),
            (dict(detect_smooth_hz=3.0, lowpass_hz=8.0), dict(start_dps=60.0, end_dps=30.0, merge_gap_s=0.6))]
    for name in ("DEMO_run_A.csv", "DEMO_run_B.csv"):
        for cfgkw, prmkw in sets:
            tl = timeline(name, **cfgkw)
            p = sc.DetectionParams(**prmkw)
            ev = sc.detect_turns(tl, p)
            cand = explain_candidates(tl, p)
            kept = cand[cand["kept"]].sort_values("t_start_s").reset_index(drop=True)
            assert len(kept) == len(ev), (name, cfgkw, prmkw, len(kept), len(ev))
            assert (kept["t_start_s"].to_numpy() == ev["t_start_s"].to_numpy()).all()
            assert (kept["t_end_s"].to_numpy() == ev["t_end_s"].to_numpy()).all()
            assert (kept["sign"].to_numpy() == ev["sign"].to_numpy()).all()
            assert (kept["direction"].to_numpy() == ev["direction"].to_numpy()).all()
            assert all(len(r) == 0 for r in kept["reasons"]) and all(len(r) > 0 for r in cand[~cand["kept"]]["reasons"])

    # (b) a narrow ~200 deg/s yaw spike among normal turns is not kept, and the reasons say why
    tl = timeline("DEMO_run_A.csv")
    t = tl.df["t_s"].to_numpy()
    tl2 = sc.Timeline(df=tl.df.copy(), fs=tl.fs, cfg=tl.cfg, info=tl.info, warnings=[])
    quiet = (np.abs(tl.df["yaw_rate_dps"].to_numpy()) < 15)
    gap = None
    for i in range(len(t) - 150):               # find 1.5 s of near-stillness to put the spike in
        if quiet[i:i + 150].all():
            gap = i + 60
            break
    if gap is None:                             # none in the data: build the spike on a flat stretch instead
        tl2.df.loc[:, "yaw_rate_dps"] = 0.0
        gap = 100
    x = tl2.df["yaw_rate_dps"].to_numpy().copy()
    spike_t = t[gap]
    x[gap - 15:gap + 16] = 200.0 * np.exp(-0.5 * ((t[gap - 15:gap + 16] - spike_t) / 0.05) ** 2)
    tl2.df["yaw_rate_dps"] = x
    p = sc.DetectionParams(min_peak_dps=60.0, start_dps=30.0)
    cand = explain_candidates(tl2, p)
    hit = cand[(cand["t_start_s"] <= spike_t) & (cand["t_end_s"] >= spike_t)]
    assert len(hit) == 1, cand
    h = hit.iloc[0]
    assert not h["kept"] and any(("too short" in r) or ("too little rotation" in r) for r in h["reasons"]), h["reasons"]
    ev0 = sc.detect_turns(tl2, p)
    assert not ((ev0["t_start_s"] <= spike_t) & (ev0["t_end_s"] >= spike_t)).any()
    p2 = sc.DetectionParams(min_peak_dps=60.0, start_dps=30.0, min_duration_s=0.05, min_net_deg=1.0)
    ev1 = sc.detect_turns(tl2, p2)
    assert ((ev1["t_start_s"] <= spike_t) & (ev1["t_end_s"] >= spike_t)).any()

    # (c) the dashboard: panel exists, sliders are not in the popover, slider changes the count, Present hides it
    at = new_app(source="demo")
    goto(at, "views/analyze.py")
    no_exc(at, "analyze panel")
    exp = [e for e in at.expander if e.label.startswith("Turn detection & filters")]
    assert exp, [e.label for e in at.expander]
    keys = {"an_cutoff", "an_smooth", "an_start", "an_end", "an_minpeak", "an_mindur", "an_minnet", "an_merge"}
    in_panel = {sl.key for sl in exp[0].slider}
    assert in_panel == keys, in_panel ^ keys
    pop = [p_ for p_ in at.get("popover") if p_.proto.popover.label.startswith("Settings")][0]
    assert not any(sl.key in keys for sl in at.sidebar.slider) and         not any(getattr(c, "key", None) in keys for c in pop.children.values()), "sliders still in the popover"
    n0 = int(tile_values(at)[0])
    at.session_state["an_minnet"] = 180
    at.run()
    no_exc(at, "large an_minnet")
    assert int(tile_values(at)[0]) < n0, (n0, tile_values(at))
    at = new_app(source="demo", present=True)
    goto(at, "views/analyze.py")
    no_exc(at, "analyze present")
    assert not [e for e in at.expander if e.label.startswith("Turn detection & filters")]


@test
def G4_calibrate_default_file():
    sys.path.insert(0, str(ROOT / "python" / "views"))
    from calibrate import default_cal_index
    assert default_cal_index(["newer.csv", "My_CAL.csv", "a.csv"]) == 1
    assert default_cal_index(["newer.csv", "a.csv"]) == 0
    assert default_cal_index([]) == 0
    # page: newest recording is not a calibration; the older "*cal*" file must be the default
    tmp = Path(tempfile.mkdtemp())
    (tmp / "raw").mkdir()
    shutil.copy(DEMO / "DEMO_mount_cal.csv", tmp / "raw" / "my_calibration.csv")
    time.sleep(1.1)
    shutil.copy(DEMO / "DEMO_run_A.csv", tmp / "raw" / "newer_run.csv")
    at = new_app(source="mine", data_folder=str(tmp))
    goto(at, "views/calibrate.py")
    no_exc(at, "calibrate (mine)")
    sel = [s for s in at.selectbox if s.label == "Calibration recording"]
    assert sel and sel[0].value.name == "my_calibration.csv", [s.value for s in at.selectbox]
    # demo source defaults to the demo calibration file
    at = goto(new_app(source="demo"), "views/calibrate.py")
    sel = [s for s in at.selectbox if s.label == "Calibration recording"]
    assert sel and sel[0].value.name == "DEMO_mount_cal.csv", [s.value for s in at.selectbox]


@test
def G7_dashboard_v3_home_selection_import_banner():
    # Home is the default page, shows the latest recording and the SYNTHETIC banner in demo mode
    at = new_app(source="demo")
    no_exc(at, "home")
    assert "Latest recording" in md_text(at) and "SYNTHETIC" in md_text(at)
    # a turn picked by label (pill / chart click / table row all set this key) opens that turn's detail
    goto(at, "views/analyze.py")
    at.session_state["an_turn"] = "R2"
    at.run()
    no_exc(at, "turn selected")
    assert "Right turn" in md_text(at) and ">R2<" in md_text(at), "selected turn detail missing"
    assert at.session_state["an_turn"] == "R2"
    # the Import page states the honest bench status (not the old [SIMULATED] banner)
    goto(at, "views/import_runs.py")
    assert "bench-tested with the real RP2040 on 2026-11-29" in md_text(at)
    assert "[SIMULATED]" not in md_text(at)


# ============================================================ G6: 3D motion mapper (python/motion3d.py)
def _synthetic_edge_turn(fs=100.0, v=3.0):
    """A Timeline-like table for a ski that rolls to 40 deg, then swings 180 deg about the WORLD vertical on edge.
    Rates/accelerations are the exact ideal ski-frame values (Euler kinematics, centripetal accel at v m/s)."""
    from make_demo_data import euler_to_R
    t = np.arange(0, 5.5, 1 / fs)

    def ramp(t0, t1, a):                       # smooth 0 -> a between t0 and t1
        x = np.clip((t - t0) / (t1 - t0), 0, 1)
        return a * 0.5 * (1 - np.cos(np.pi * x))
    phi = np.radians(ramp(1.0, 2.0, 40.0))
    psi = np.radians(ramp(2.5, 4.0, 180.0))
    dphi, dpsi = np.gradient(phi, 1 / fs), np.gradient(psi, 1 / fs)
    p, q, r = dphi, dpsi * np.sin(phi), dpsi * np.cos(phi)             # theta = 0
    Rbw = euler_to_R(phi, np.zeros_like(phi), psi)
    a_w = np.column_stack([-v * dpsi * np.sin(psi), v * dpsi * np.cos(psi), np.zeros_like(t)]) / 9.80665
    f = np.einsum("nji,nj->ni", Rbw, a_w + np.array([0, 0, 1.0]))
    df = pd.DataFrame({"t_s": t, "valid": True, "roll_rate_dps": np.degrees(p), "pitch_rate_dps": np.degrees(q),
                       "yaw_rate_dps": np.degrees(r), "a_long_g": f[:, 0], "a_lat_g": f[:, 1], "a_vert_g": f[:, 2]})
    tl = sc.Timeline(df=df, fs=fs, cfg=sc.ProcessingConfig(), info={}, warnings=[])
    return tl, np.degrees(psi), np.degrees(phi)


@test
def G6_motion3d():
    import motion3d as m3
    # (a) exact kinematics: heading 180 deg, edge 40 deg, and the ski-frame yaw integral only 180*cos(40) = 138 deg
    tl, psi_true, phi_true = _synthetic_edge_turn()
    mo = m3.motion_from_timeline(tl)
    h, e = mo["heading_deg"].to_numpy(), mo["edge_deg"].to_numpy()
    assert abs(h[-1] - 180.0) < 3.0, h[-1]
    assert abs(np.nanmax(e) - 40.0) < 2.0 and abs(e[-1] - 40.0) < 2.0, (np.nanmax(e), e[-1])
    assert abs(h[50]) < 1.0 and abs(e[50]) < 1.0                       # still lead-in: level, heading 0
    yaw_int = float(np.trapezoid(mo["yaw_rate_body_dps"], mo["t_s"]) if hasattr(np, "trapezoid")
                    else np.trapz(mo["yaw_rate_body_dps"], mo["t_s"]))
    assert abs(yaw_int - 180 * np.cos(np.radians(40))) < 5.0, yaw_int
    assert h[-1] - yaw_int > 30.0, "heading must exceed the ski-frame yaw integral on edge"
    ev = pd.DataFrame({"event_id": [1], "t_start_s": [2.4], "t_end_s": [4.1], "direction": ["left"], "sign": [1]})
    tt = m3.turn_table(mo, ev)
    assert len(tt) == 1 and abs(tt["heading_change_deg"][0] - 180) < 4 and tt["difference_deg"][0] > 30
    # the accelerometer is not allowed to fix the tilt during the hard swing (centripetal ~1 g > gate)
    assert 0 < mo["acc_trusted"].mean() < 1
    # (b) demo runs A and B: world heading change per turn vs the generator's net_yaw_deg (SYNTHETIC truth).
    # net_yaw_deg is the true heading change (psi) of the whole turn. Over the DETECTED window (which leaves out the slow
    # start and end of the turn) the heading change is 0.9-1.0 of it; over the nominal turn +-0.5 s it must agree within 10 deg.
    R = mounting_from_demo().R
    worst_win, worst_ext = 0.0, 0.0
    for name, tfile in (("DEMO_run_A.csv", "DEMO_run_A_truth.json"), ("DEMO_run_B.csv", "DEMO_run_B_truth.json")):
        res = run_demo(name, R)
        mo = m3.motion_from_timeline(res.timeline)
        tt = m3.turn_table(mo, res.events)
        truth = truth_info(tfile)["turns"]
        assert len(tt) == len(truth) == 6
        for (_, row), tr in zip(tt.iterrows(), truth):
            assert np.sign(row.heading_change_deg) == np.sign(tr["net_yaw_deg"])
            ratio = row.heading_change_deg / tr["net_yaw_deg"]
            assert 0.8 < ratio < 1.05, (name, ratio)
            # ... and the heading change beats the ski-frame yaw integral (edge ~40-44 deg => cos ~ 0.75)
            assert abs(row.heading_change_deg) > abs(row.yaw_integral_deg) + 3, (name, row.heading_change_deg, row.yaw_integral_deg)
            assert 30 < abs(row.peak_edge_deg) < 55, row.peak_edge_deg
            c, D = tr["center_s"], tr["duration_nominal_s"]
            hh = np.interp([c - D / 2 - 0.5, c + D / 2 + 0.5], mo["t_s"], mo["heading_deg"])
            worst_ext = max(worst_ext, abs((hh[1] - hh[0]) - tr["net_yaw_deg"]))
            worst_win = max(worst_win, abs(row.heading_change_deg - tr["net_yaw_deg"]))
    assert worst_ext < 10.0, worst_ext
    assert worst_win < 20.0, worst_win
    print(f"      G6b: worst |heading change - truth net_yaw| detected window {worst_win:.1f} deg, "
          f"nominal turn +-0.5 s {worst_ext:.1f} deg")
    # (c) short_path: constant world acceleration 0.2 g in x for 1.5 s -> x = 0.5 a t^2 within 2 %
    n = 151
    t = np.arange(n) / 100.0
    fake = pd.DataFrame({"t_s": t, "valid": True, "ax_w_g": 0.2, "ay_w_g": 0.0, "az_w_g": 0.0})
    path, info = m3.short_path(fake, 0.0, 1.5)
    want = 0.5 * 0.2 * 9.80665 * 1.5 ** 2
    assert abs(path["x_m"].iloc[-1] - want) / want < 0.02, (path["x_m"].iloc[-1], want)
    assert abs(path["y_m"].iloc[-1]) < 1e-9 and "ROUGH" in info["note"] and info["error_m"] > 0
    # a push-and-brake pulse (velocity returns to 0) with a 0.01 g bias: 'detrend' removes most of the drift
    pulse = 0.3 * np.sin(2 * np.pi * t / 1.5)
    pm = pd.DataFrame({"t_s": t, "valid": True, "ax_w_g": pulse + 0.01, "ay_w_g": 0.0, "az_w_g": 0.0})
    clean = m3.short_path(pd.DataFrame({"t_s": t, "valid": True, "ax_w_g": pulse, "ay_w_g": 0.0, "az_w_g": 0.0}), 0, 1.5)[0]
    e_free = abs(m3.short_path(pm, 0, 1.5, "free")[0]["x_m"].iloc[-1] - clean["x_m"].iloc[-1])
    e_det = abs(m3.short_path(pm, 0, 1.5, "detrend")[0]["x_m"].iloc[-1] - clean["x_m"].iloc[-1])
    assert abs(e_free - 0.5 * 0.01 * 9.80665 * 1.5 ** 2) < 0.02 and e_det < 0.3 * e_free, (e_free, e_det)
    # (d) the page renders with the demo data (Present off and on), is labelled SYNTHETIC, and is in the navigation
    for pres in (False, True):
        at = new_app(source="demo", present=pres, selected_recording="DEMO_run_A.csv")
        goto(at, "views/motion3d.py")
        no_exc(at, f"3D motion page present={pres}")
        assert "SYNTHETIC" in md_text(at), "3D motion page: SYNTHETIC badge missing"
        assert "scattergl" not in figure_trace_types(at)
        assert at.get("plotly_chart"), "3D motion page drew no chart"
        sel = [s for s in at.selectbox if s.label == "Window"]
        assert sel and len(sel[0].options) == 7, [s.options for s in at.selectbox]
        assert "SYNTHETIC truth (°)" in " ".join(str(c) for d in at.dataframe for c in d.value.columns), "truth column missing"
        assert "Mounting: from DEMO_mount_cal.csv (SYNTHETIC)" in md_text(at)
        edges = [d.value["Peak edge angle (°)"].abs() for d in at.dataframe if "Peak edge angle (°)" in d.value.columns]
        assert edges and edges[0].min() > 30, edges
        sel[0].set_value("L1").run()
        no_exc(at, f"3D motion page, one turn, present={pres}")
        spec = json.loads(at.get("plotly_chart")[0].proto.spec)
        assert len(spec.get("frames", [])) >= 10 and len(spec["frames"]) <= 300, len(spec.get("frames", []))


# ============================================================ H: import from the RP2040 (fake board)
sys.path.insert(0, str(ROOT / "tests"))


class patched_board:
    """Context manager: pull_runs opens a fake board instead of a real serial port (port finding patched too)."""
    def __init__(self, make_board):
        self.make_board = make_board
        self.boards = []

    def __enter__(self):
        import pull_runs as pr
        self.pr, self.old = pr, (pr.open_board, pr.find_port, pr.list_ports)

        def opener(port):
            b = self.make_board()
            self.boards.append(b)
            return b
        pr.open_board, pr.find_port, pr.list_ports = opener, (lambda port=None: port or "COM9"), (lambda: [])
        return self

    def __exit__(self, *a):
        self.pr.open_board, self.pr.find_port, self.pr.list_ports = self.old


def run_pull_cli(out, argv=(), make_board=None):
    """Run pull_runs.main against a fake board; returns (exit code, board, stdout)."""
    import contextlib
    import io
    import pull_runs as pr
    import fake_rp2040
    buf = io.StringIO()
    with patched_board(make_board or fake_rp2040.FakeBoard) as pb, contextlib.redirect_stdout(buf):
        code = pr.main(["--port", "COM9", "--out", str(out), *argv])
    return code, pb.boards[-1], buf.getvalue()


def run_import_page(root, make_board=None, do_import=True):
    """Drive the Import page: Connect, then Import. Returns (at, boards)."""
    import fake_rp2040
    with patched_board(make_board or fake_rp2040.FakeBoard) as pb:
        at = new_app(source="mine", data_folder=str(root))
        goto(at, "views/import_runs.py")
        no_exc(at, "import page")
        conn = [b for b in at.button if b.label.startswith("Connect")]
        assert conn and not conn[0].disabled, [b.label for b in at.button]
        conn[0].click().run()
        no_exc(at, "connect")
        if do_import:
            imp = [b for b in at.button if b.label.startswith("Import ") and "run" in b.label]
            assert imp, [b.label for b in at.button]
            imp[0].click().run()
            no_exc(at, "import")
    return at, pb.boards


@test
def H1_import_lists_and_skips():
    import pull_runs as pr
    import fake_rp2040
    out = Path(tempfile.mkdtemp())
    b = fake_rp2040.FakeBoard()
    runs = pr.list_runs(b)
    assert [n for n, _ in runs] == ["s1001.csv", "s1002.csv", "s1003.csv"], runs
    assert [p["status"] for p in pr.plan_imports(runs, out)] == ["New"] * 3
    data = pr.fetch_run(b, "s1001.csv")
    ok, reason, info = pr.check_contents(data, "s1001.csv")
    assert ok, reason
    pr.save_run("s1001.csv", data, info, out)
    st = {p["name"]: p["status"] for p in pr.plan_imports(runs, out)}
    assert st == {"s1001.csv": "Already imported", "s1002.csv": "New", "s1003.csv": "New"}, st
    # same name but a different size is NOT "already imported"
    (out / "RP2040_s1002.csv").write_bytes(b"x")
    assert {p["name"]: p["status"] for p in pr.plan_imports(runs, out)}["s1002.csv"] == "New"
    assert b.sent.count("LIST") == 1 and not any(c.startswith("DELETE") for c in b.sent)
    # the page: first Connect shows 3 runs, all New (nothing in the empty folder)
    root = Path(tempfile.mkdtemp())
    at, _ = run_import_page(root, do_import=False)
    st = {r["name"]: r["status"] for r in at.session_state["imp_scan"]["runs"]}
    assert st == {"s1001.csv": "New", "s1002.csv": "New", "s1003.csv": "Failed check"}, st
    # after importing, a second Connect reports the saved runs as already imported
    run_import_page(root)
    at, _ = run_import_page(root, do_import=False)
    st = {r["name"]: r["status"] for r in at.session_state["imp_scan"]["runs"]}
    assert st == {"s1001.csv": "Already imported", "s1002.csv": "Already imported", "s1003.csv": "Failed check"}, st


@test
def H2_import_saves_like_cli():
    a, b = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
    code, _, _ = run_pull_cli(a)
    assert code == 1                                         # one run failed its check -> exit code 1
    run_import_page(b)                                       # page saves into b/raw
    fa = sorted(p.name for p in a.iterdir())
    fb = sorted(p.name for p in (b / "raw").iterdir())
    assert fa == fb and "RP2040_s1001.csv" in fa and "RP2040_s1001.meta.json" in fa, (fa, fb)
    for n in fa:
        if n.endswith(".csv") or n.endswith(".txt"):
            assert (a / n).read_bytes() == (b / "raw" / n).read_bytes(), n
        elif n.endswith(".meta.json"):
            ma, mb = (json.loads((d / n).read_text()) for d in (a, b / "raw"))
            ma["logger"].pop("pulled_at"), mb["logger"].pop("pulled_at")
            assert ma == mb, n
    # fixed expectations (not just CLI == page): bytes equal the board's files; meta has exactly these keys
    import fake_rp2040
    board = fake_rp2040.default_files()
    expect = {"s1001.csv": (200, "user_stop"), "s1002.csv": (300, "button")}
    for d in (a, b / "raw"):
        for name, (rows, reason) in expect.items():
            dest = "RP2040_" + name
            assert (d / dest).read_bytes() == board[name], (d, name)
            meta = json.loads((d / dest.replace(".csv", ".meta.json")).read_text())
            assert isinstance(meta["logger"].pop("pulled_at"), str)
            assert meta == {"logger": {"source": "rp2040_flash", "board_file": name, "rows": rows, "complete": True,
                                       "stop_reason": reason, "checks": "crc32 file, crc8 rows, row count"}}, meta


@test
def H5_import_no_port_scan_on_load():
    import pull_runs as pr
    old = pr.find_port, pr.list_ports
    def nope(port=None):
        raise pr.PortError("Could not find the RP2040 logger.")
    pr.find_port, pr.list_ports = nope, (lambda: [])
    try:
        at = new_app(source="mine", data_folder=tempfile.mkdtemp())
        goto(at, "views/import_runs.py")
        no_exc(at, "import page, no board")
        assert not at.error, [e.value for e in at.error]
        assert "Plug in the logger" in " ".join(c.value for c in at.caption)
        [b for b in at.button if b.label.startswith("Connect")][0].click().run()
        no_exc(at, "connect, no board")
        assert any("No logger found" in e.value for e in at.error), [e.value for e in at.error]
    finally:
        pr.find_port, pr.list_ports = old


@test
def H3_import_rejects_corrupted_run():
    import fake_rp2040
    a, root = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
    run_pull_cli(a)
    at, _ = run_import_page(root)
    for d in (a, root / "raw"):
        names = sorted(p.name for p in d.iterdir())
        assert "RP2040_s1003.csv" not in names, names
        assert "RP2040_s1003.csv.FAILED_CHECK.txt" in names, names
        assert "RP2040_s1003.meta.json" not in names
        assert not any(n.endswith(".part") for n in names)
    assert "s1003.csv" in md_text(at) and "failed" in md_text(at).lower()
    # a damaged transfer (board reports a different file CRC-32): nothing at all is written for that run
    a2, root2 = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
    mk = lambda: fake_rp2040.FakeBoard(bad_transfer={"s1001.csv"})      # noqa: E731
    run_pull_cli(a2, make_board=mk)
    at2, _ = run_import_page(root2, make_board=mk)
    for d in (a2, root2 / "raw"):
        names = sorted(p.name for p in d.iterdir())
        assert not any(n.startswith("RP2040_s1001") for n in names), names
        assert "RP2040_s1002.csv" in names
    assert "s1001.csv" in md_text(at2) and "failed" in md_text(at2).lower()


@test
def H4_import_never_deletes():
    root = Path(tempfile.mkdtemp())
    _, boards = run_import_page(root)
    assert boards and all(not c.startswith("DELETE") for b in boards for c in b.sent), [b.sent for b in boards]
    assert any(c == "LIST" for b in boards for c in b.sent) and any(c.startswith("SEND") for b in boards for c in b.sent)
    assert len(boards[0].files) == 3                                 # everything is still on the board
    src = (ROOT / "python" / "views" / "import_runs.py").read_text(encoding="utf-8")
    assert "delete_run" not in src and "DELETE" not in src
    # the fake does detect a delete: the CLI with --delete sends it
    out = Path(tempfile.mkdtemp())
    _, board, _ = run_pull_cli(out, ["--delete"])
    assert any(c.startswith("DELETE s1001.csv") for c in board.sent), board.sent
    assert "s1003.csv" in board.files and "s1001.csv" not in board.files      # the corrupted run is never deleted


# ---- M1 / M2 / S1 / A1: turn metric + course, 3D motion page, ski models, advice (check modules in tests/checks_*.py)
def _register_check_module(group, module_name, checks):
    """Register each check function of a checks_*.py module as its own self-test entry (names like M1_1_turn_exact)."""
    import importlib
    sys.path.insert(0, str(ROOT / "tests"))
    mod = importlib.import_module(module_name)
    for n, fn in enumerate(getattr(mod, checks), 1):
        def make(f):
            def body():
                f()
            return body
        body = make(fn)
        body.__name__ = f"{group}_{n}_{fn.__name__.replace('check_', '', 1)}"
        globals()[body.__name__] = test(body)


_register_check_module("M1", "checks_turn_course", "ALL_CHECKS")        # true-turn metric, course model, buoys
_register_check_module("M2", "checks_motion_page", "ALL_CHECKS")        # 3D motion page (AppTest) + motion maths
_register_check_module("S1", "checks_ski_models", "ALL")                # ski outlines and 3D meshes
_register_check_module("A1", "checks_turn_advice", "ALL_CHECKS")        # rule-based turn advice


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
