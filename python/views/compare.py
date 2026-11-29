"""Compare page (ported from the old dashboard.py)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

import ski_core as sc
import ski_plots as sp
from ui_common import (HERE, cached_recording, data_root, is_demo, list_recordings, mount_path, show_df,
                       show_fig, synthetic_badge)

ROOT = data_root()
MOUNT_PATH = mount_path()
LEVEL_BADGE = {"OK": "✅ OK", "WARN": "⚠️ WARNING", "BAD": "⛔ BAD"}


def is_dark() -> bool:
    return False

STAT_METRICS = {
    "peak_yaw_rate_dps": "Peak yaw rate [deg/s]", "peak_roll_rate_dps": "Peak roll rate [deg/s]",
    "peak_pitch_rate_dps": "Peak pitch rate [deg/s]", "peak_omega_mag_dps": "Peak |angular rate| [deg/s]",
    "duration_s": "Event duration [s]", "net_yaw_deg": "Net yaw rotation in event [deg]",
    "net_roll_deg": "Net roll rotation in event [deg]", "peak_yaw_angacc_dps2": "Peak yaw angular accel. [deg/s²]",
    "peak_a_mag_g": "Peak |acceleration| [g]", "peak_yaw_phase": "When yaw peak occurs (0 start … 1 end)",
}


def page_compare():
    synthetic_badge()
    st.title("Compare sessions")
    sp_path = ROOT / "summary" / "session_summary.csv"
    tp_path = ROOT / "summary" / "turns_all.csv"
    if not sp_path.exists() or not tp_path.exists():
        st.info("Nothing to compare yet. On the Analyze page, analyse a recording and press **Save this analysis to the session "
                "summary**. Do that for several recordings.")
        return
    try:
        sessions = pd.read_csv(sp_path)
        turns = pd.read_csv(tp_path)
    except Exception as e:
        st.error(f"The summary files could not be read ({e}). They are plain CSV files in {ROOT/'summary'}; "
                 "open them in a spreadsheet to inspect or delete a damaged row.")
        return
    sessions["date"] = sessions["date"].fillna("").astype(str)
    sessions = sessions.sort_values(["date", "file"]).reset_index(drop=True)
    turns["date"] = turns["date"].fillna("").astype(str)

    st.markdown("#### Saved sessions")
    show_cols = [c for c in ["date", "file", "n_turns", "n_left", "n_right", "rope_length_m", "boat_speed_kph",
                             "data_quality", "mounting", "lowpass_hz", "detect_channel", "gyro_bias_source",
                             "peak_yaw_rate_dps_mean", "peak_yaw_rate_dps_sd", "turn_duration_s_mean", "conditions",
                             "technique_focus", "equipment_setup"] if c in sessions]
    show_df(sessions[show_cols].round(2), hide_index=True)

    files = sessions["file"].tolist()
    chosen = st.multiselect("Sessions to include (in date order)", files, default=files)
    if not chosen:
        return
    order = [f for f in files if f in chosen]
    sub = turns[turns["file"].isin(chosen)].copy()
    dirs = st.radio("Turns to include", ["all", "left", "right"], horizontal=True)
    if dirs != "all":
        sub = sub[sub["direction"] == dirs]
    metric = st.selectbox("Metric", list(STAT_METRICS), format_func=lambda k: STAT_METRICS[k])
    absval = lambda s: s.abs() if metric.startswith(("peak_", "net_")) and metric.endswith(("_dps", "_deg")) else s
    sub[metric] = absval(sub[metric])

    show_fig(sp.fig_trend(sub.assign(**{metric: sub[metric]}), metric, order, is_dark(), STAT_METRICS[metric]))
    g = sub.groupby("file")[metric].agg(["count", "mean", "std", "min", "max"]).reindex(order).round(3)
    g.insert(0, "date", [sessions.loc[sessions["file"] == f, "date"].iloc[0] for f in g.index])
    show_df(g)
    st.caption("Boxes show the median and quartiles of turns in each session; dots are individual turns; the dashed line is the mean.")

    st.markdown("#### Compare two sessions")
    c1, c2 = st.columns(2)
    fa = c1.selectbox("Session A (reference)", order, index=0)
    fb = c2.selectbox("Session B", order, index=min(1, len(order) - 1))
    a = sub[sub["file"] == fa][metric].dropna().to_numpy()
    b = sub[sub["file"] == fb][metric].dropna().to_numpy()
    if fa == fb:
        st.info("Choose two different sessions.")
    elif len(a) < 2 or len(b) < 2:
        st.warning("Need at least 2 turns in each session for a meaningful comparison.")
    else:
        diff, lo, hi = sc.welch_diff_ci(a, b)
        g_eff = sc.hedges_g(a, b)
        cA, cB, cD, cG = st.columns(4)
        cA.metric(f"A mean (n={len(a)})", f"{a.mean():.2f}", f"SD {a.std(ddof=1):.2f}", delta_color="off")
        cB.metric(f"B mean (n={len(b)})", f"{b.mean():.2f}", f"SD {b.std(ddof=1):.2f}", delta_color="off")
        cD.metric("B − A", f"{diff:+.2f}", f"95% CI [{lo:+.2f}, {hi:+.2f}]", delta_color="off")
        cG.metric("Effect size (Hedges g)", f"{g_eff:+.2f}")
        if lo <= 0 <= hi:
            st.warning("The 95% interval (Welch t) for the difference **includes zero**: with this many turns and this "
                       "much turn-to-turn variation, the difference is not distinguishable from noise.")
        else:
            st.success("The 95% interval (Welch t) for the difference excludes zero. That shows the two samples differ — "
                       "NOT why (see the confounders below).")
        ra = sessions[sessions["file"] == fa].iloc[0]
        rb = sessions[sessions["file"] == fb].iloc[0]
        diffs = []
        for col, nice in [("rope_length_m", "rope length"), ("boat_speed_kph", "boat speed"), ("mounting", "sensor mounting calibration"),
                          ("lowpass_hz", "low-pass cutoff"), ("detect_channel", "detection channel"),
                          ("start_dps", "start threshold"), ("end_dps", "boundary threshold"),
                          ("min_peak_dps", "minimum peak"), ("gyro_bias_source", "gyro bias source"),
                          ("conditions", "water/weather conditions"), ("equipment_setup", "equipment setup"),
                          ("technique_focus", "technique focus")]:
            if col in sessions and str(ra.get(col, "")) != str(rb.get(col, "")):
                diffs.append(f"{nice}: **{ra.get(col, '')}** vs **{rb.get(col, '')}**")
        if diffs:
            st.warning("These differ between the two sessions, so this is not a like-for-like comparison:\n\n- " + "\n- ".join(diffs))
        else:
            st.info("No difference was recorded in rope length, speed, mounting, filter, or detection settings. "
                    "(Unrecorded differences — wind, fatigue, wake, the exact course — can still matter.)")
    with st.expander("Why a difference does not automatically mean 'better'"):
        st.markdown(
            "- **Speed and rope length** change the rotation rates a skier *needs* to get around a buoy.\n"
            "- **Water and wake conditions** change impacts and loads.\n"
            "- **Sensor re-mounting** (even 3° of tilt) changes which axis a rotation lands on; recalibrate and keep the mounting ID the same.\n"
            "- **Detection/filter settings** change durations and peak values; keep them identical when comparing.\n"
            "- **Few turns per session** → large uncertainty; look at the interval, not just the means.\n"
            "- Testing many metrics makes a 'significant' one likely by chance. Decide the metric *before* you look.\n"
            "- A turn with a bigger peak rate is not necessarily a better turn: you need an independent measure of "
            "'effective' (e.g. buoy distance, exit speed, coach rating) to link measurements to quality.")


page_compare()
