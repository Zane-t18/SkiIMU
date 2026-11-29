"""
analyze_cli.py - analyse a recording WITHOUT the dashboard (text output + optional HTML report).

Examples
    python analyze_cli.py ../data/raw/20261025_101500_s0007.csv
    python analyze_cli.py ../demo_data/DEMO_run_A.csv --html report.html
    python analyze_cli.py file.csv --mounting ../data/config/mounting.json --save --root ../data
    python analyze_cli.py file.csv --start-dps 50 --end-dps 25 --cutoff 12

This uses exactly the same functions as the dashboard (ski_core.py), so numbers match.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import ski_core as sc


def build_parser():
    ap = argparse.ArgumentParser(description="Analyse a SkiIMU CSV recording.")
    ap.add_argument("csv", help="path to a recording (.csv)")
    ap.add_argument("--session", type=int, default=None, help="session id (if the file holds several)")
    ap.add_argument("--mounting", default=None, help="mounting.json from the dashboard's mounting-calibration page")
    ap.add_argument("--cutoff", type=float, default=15.0, help="analysis low-pass cutoff [Hz] (default 15)")
    ap.add_argument("--bias", choices=["auto", "header", "leadin", "none"], default="auto")
    ap.add_argument("--channel", choices=["yaw", "roll", "pitch", "magnitude"], default="yaw")
    ap.add_argument("--start-dps", type=float, default=40.0)
    ap.add_argument("--end-dps", type=float, default=20.0)
    ap.add_argument("--min-peak-dps", type=float, default=100.0)
    ap.add_argument("--min-duration", type=float, default=0.4)
    ap.add_argument("--min-net-deg", type=float, default=45.0)
    ap.add_argument("--merge-gap", type=float, default=0.25)
    ap.add_argument("--html", default=None, help="write an interactive HTML report to this path")
    ap.add_argument("--save", action="store_true", help="save to <root>/summary/*.csv")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent / "data"),
                    help="data folder holding summary/ (default ../data)")
    ap.add_argument("--csv-out", default=None, help="write the per-turn metrics to this CSV file")
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    R, mount_info = (None, {})
    if a.mounting:
        R, mount_info = sc.load_mounting(a.mounting)
        if R is None:
            print(f"WARNING: could not read mounting file {a.mounting}; using identity (sensor axes = ski axes).")
    cfg = sc.ProcessingConfig(lowpass_hz=a.cutoff, bias_source=a.bias,
                              mounting=None if R is None else R.tolist())
    params = sc.DetectionParams(channel=a.channel, start_dps=a.start_dps, end_dps=a.end_dps,
                                min_peak_dps=a.min_peak_dps, min_duration_s=a.min_duration,
                                min_net_deg=a.min_net_deg, merge_gap_s=a.merge_gap)
    try:
        res = sc.analyze(a.csv, cfg, params, a.session)
    except sc.RecordingError as e:
        print("ERROR:", e)
        return 2

    q = res.quality
    print(f"\nFile: {a.csv}   session {res.sid}   data quality: {q.level}")
    if any("DEMO_DATA" in m for m in res.rec.messages):
        print("*** THIS FILE IS SYNTHETIC DEMO DATA, NOT REAL MEASUREMENTS ***")
    print(f"  {q.n_rows} rows, {q.duration_s:.1f} s, measured {q.measured_rate_hz:.1f} Hz "
          f"(nominal {q.nominal_rate_hz:.0f} Hz), dt median {q.dt_median_ms:.2f} ms, max {q.dt_max_ms:.1f} ms")
    for n in res.notes + res.rec.warnings:
        print("  note:", n)
    for i in q.issues:
        print("  ISSUE:", i)
    for w in res.timeline.warnings:
        print("  info:", w)
    print(f"  gyro bias used (sensor axes) [deg/s]: {np.round(res.timeline.info['gyro_bias_sensor_dps'], 3)} "
          f"(source: {res.timeline.info['gyro_bias_source']})")
    print(f"  mounting: {sc.mounting_id(R)}")
    if R is None:
        print("  NOTE: no mounting file given -> sensor axes are being treated as ski axes. "
              "Roll/pitch/yaw labels are only correct if the board is mounted with its X forward, Y left, Z up.")

    m = res.metrics
    print(f"\nDetected {len(m)} turn event(s) on the '{a.channel}' channel "
          f"(start {a.start_dps} / end {a.end_dps} / min peak {a.min_peak_dps} deg/s):")
    if len(m):
        show = ["event_id", "direction", "t_start_s", "duration_s", "peak_yaw_rate_dps", "peak_roll_rate_dps",
                "peak_omega_mag_dps", "net_yaw_deg", "peak_yaw_angacc_dps2", "peak_a_mag_g"]
        with pd.option_context("display.width", 220, "display.max_columns", 30):
            print(m[[c for c in show if c in m]].round(2).to_string(index=False))
        cons = sc.consistency_summary(m)
        if len(cons):
            print("\nTurn-to-turn consistency (SD = sample standard deviation, CV = SD/|mean|):")
            with pd.option_context("display.width", 220, "display.max_columns", 30):
                print(cons[cons["group"] == "all"].round(2).to_string(index=False))
        frac = sc.rotation_energy_fraction(res.timeline, res.events, "yaw")
        print(f"\nShare of rotation energy about the ski's vertical axis inside the detected turns: {frac:.2f}")
        if frac < 0.25:
            print("  WARNING: very low. The vertical axis may not be what you think it is (check the mounting calibration).")
    else:
        print("  none - lower --start-dps/--min-peak-dps or check the mounting/axis channel.")

    if a.csv_out and len(m):
        m.to_csv(a.csv_out, index=False)
        print("Wrote", a.csv_out)
    if a.save:
        meta = sc.load_session_meta(a.csv)
        sc.save_analysis_summary(a.root, a.csv, res.sid, m, q, meta, cfg, params, res.timeline, sc.mounting_id(R))
        print("Saved summary rows to", Path(a.root) / "summary")
    if a.html:
        import ski_plots as sp
        parts = [sp.fig_overview(res.timeline, res.events).to_html(full_html=False, include_plotlyjs="cdn")]
        Path(a.html).write_text("<html><head><meta charset='utf-8'><title>SkiIMU report</title></head><body>"
                                f"<h2>{Path(a.csv).name} (session {res.sid})</h2>" + "".join(parts) + "</body></html>",
                                encoding="utf-8")
        print("Wrote", a.html)
    return 0


if __name__ == "__main__":
    sys.exit(main())
