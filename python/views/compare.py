"""Compare page (ported from the old dashboard.py)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

import ski_core as sc
import ski_plots as sp
from ui_common import (HERE, apply_template, data_root, fmt_angle, fmt_g, fmt_rate, fmt_time, mount_path,
                       number_tiles, page_header, present, present_caption, quality_list, section_title, show_df,
                       show_fig, synthetic_badge, empty_state, chip_row, note_box)

ROOT = data_root()
MOUNT_PATH = mount_path()
LEVEL_BADGE = {"OK": "✅ OK", "WARN": "⚠️ WARNING", "BAD": "⛔ BAD"}


def is_dark() -> bool:
    return False

COL_NAMES = {"date": "Date", "file": "File", "n_turns": "Turns", "n_left": "Left turns", "n_right": "Right turns",
             "rope_length_m": "Rope [m]", "boat_speed_kph": "Boat speed [km/h]", "data_quality": "Data quality",
             "mounting": "Mounting", "lowpass_hz": "Low-pass [Hz]", "detect_channel": "Detect channel",
             "gyro_bias_source": "Gyro bias source", "peak_yaw_rate_dps_mean": "Peak yaw rate mean [deg/s]",
             "peak_yaw_rate_dps_sd": "Peak yaw rate SD [deg/s]", "turn_duration_s_mean": "Turn duration mean [s]",
             "conditions": "Conditions", "technique_focus": "Technique focus", "equipment_setup": "Equipment"}


def _formatter(metric: str):
    """Pick the shared formatter that matches the metric's unit."""
    if metric.endswith("_g"):
        return fmt_g
    if metric.endswith(("_dps", "_dps2")):
        return fmt_rate
    if metric.endswith("_deg"):
        return fmt_angle
    return fmt_time


def default_signed(x: float, f) -> str:
    return ("+" if x >= 0 else "−") + f(abs(x))


STAT_METRICS = {
    "peak_yaw_rate_dps": "Peak yaw rate [deg/s]", "peak_roll_rate_dps": "Peak roll rate [deg/s]",
    "peak_pitch_rate_dps": "Peak pitch rate [deg/s]", "peak_omega_mag_dps": "Peak |angular rate| [deg/s]",
    "duration_s": "Event duration [s]", "net_yaw_deg": "Net yaw rotation in event [deg]",
    "net_roll_deg": "Net roll rotation in event [deg]", "peak_yaw_angacc_dps2": "Peak yaw angular accel. [deg/s²]",
    "peak_a_mag_g": "Peak |acceleration| [g]", "peak_yaw_phase": "When yaw peak occurs (0 start … 1 end)",
}


def page_compare():
    synthetic_badge()
    page_header("Compare sessions", "Put saved sessions side by side, and see what else differed between them.",
                icon="compare_arrows")
    sp_path = ROOT / "summary" / "session_summary.csv"
    tp_path = ROOT / "summary" / "turns_all.csv"
    if not sp_path.exists() or not tp_path.exists():
        empty_state("compare_arrows", "Nothing to compare yet",
                    "Analyze a recording and press Save to summary. Do that for two or more recordings, then come back.",
                    page="views/analyze.py", button="Go to Analyze")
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

    pres = present()
    section_title("Saved sessions", f"{len(sessions)} saved sessions" if not pres else None)
    show_cols = [c for c in ["date", "file", "n_turns", "n_left", "n_right", "rope_length_m", "boat_speed_kph",
                             "data_quality", "mounting", "lowpass_hz", "detect_channel", "gyro_bias_source",
                             "peak_yaw_rate_dps_mean", "peak_yaw_rate_dps_sd", "turn_duration_s_mean", "conditions",
                             "technique_focus", "equipment_setup"] if c in sessions]
    if not pres:
        show_df(sessions[show_cols].round(2).rename(columns=COL_NAMES), hide_index=True)

    files = sessions["file"].tolist()
    chosen = files if pres else st.multiselect("Sessions to include (in date order)", files, default=files)
    if not chosen:
        return
    order = [f for f in files if f in chosen]
    sub = turns[turns["file"].isin(chosen)].copy()
    dirs = "all" if pres else st.radio("Turns to include", ["all", "left", "right"], horizontal=True)
    if dirs != "all":
        sub = sub[sub["direction"] == dirs]
    metric = list(STAT_METRICS)[0] if pres else st.selectbox("Metric", list(STAT_METRICS), format_func=lambda k: STAT_METRICS[k])
    fmt = _formatter(metric)
    unit = STAT_METRICS[metric].split("[")[-1].rstrip("]") if "[" in STAT_METRICS[metric] else ""
    ul = f" [{unit}]" if unit else ""
    absval = lambda s: s.abs() if metric.startswith(("peak_", "net_")) and metric.endswith(("_dps", "_deg")) else s
    sub[metric] = absval(sub[metric])

    fig = sp.fig_trend(sub.assign(**{metric: sub[metric]}), metric, order, is_dark(), STAT_METRICS[metric])
    try:
        apply_template(fig, height=340, y_title=STAT_METRICS[metric], x_title=None)
        fig.update_layout(showlegend=False, margin_t=20)
    except Exception:
        pass
    show_fig(fig)
    present_caption("Each box is one session: the middle line is the typical turn, the dots are single turns.")
    g = sub.groupby("file")[metric].agg(["count", "mean", "std", "min", "max"]).reindex(order).round(3)
    g.insert(0, "date", [sessions.loc[sessions["file"] == f, "date"].iloc[0] for f in g.index])
    g.columns = ["Date", "Turns", f"Mean{ul}", f"SD{ul}", f"Min{ul}", f"Max{ul}"]
    g.index.name = "File"
    if not pres:
        show_df(g)
    st.caption("Boxes show the median and quartiles of turns in each session; dots are individual turns; the dashed line is the mean.")

    section_title("Compare two sessions", "A is the reference; B is compared against it.")
    if pres:
        fa, fb = order[0], order[min(1, len(order) - 1)]
    else:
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
        number_tiles([
            (f"A mean{ul}", fmt(a.mean()), f"SD {fmt(a.std(ddof=1))} · n={len(a)}", "Average of the reference session."),
            (f"B mean{ul}", fmt(b.mean()), f"SD {fmt(b.std(ddof=1))} · n={len(b)}", "Average of the second session."),
            (f"B − A{ul}", default_signed(diff, fmt),
             f"95% CI [{default_signed(lo, fmt)}, {default_signed(hi, fmt)}]",
             "How much B differs from A, with the range the true difference probably lies in."),
            ("Effect size (Hedges g)", f"{g_eff:+.2f}", None, "Difference in units of turn-to-turn spread."),
        ])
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
                diffs.append(("WARN", f"Confounder: {nice}", f"{ra.get(col, '')} vs {rb.get(col, '')}"))
        section_title("Confounders", "What differs between A and B besides what you are testing")
        if diffs:
            quality_list(diffs)
            st.caption("These differ between the two sessions, so this is not a like-for-like comparison.")
        else:
            quality_list([("OK", "No recorded differences",
                           "rope length, speed, mounting, filter and detection settings match. Unrecorded differences "
                           "(wind, fatigue, wake, the exact course) can still matter.")])
        if lo <= 0 <= hi:
            note_box("warn", "The 95% interval (Welch t) for the difference includes zero: with this many turns and this "
                             "much turn-to-turn variation, the difference is not distinguishable from noise.")
        else:
            note_box("ok", "The 95% interval (Welch t) for the difference excludes zero. That shows the two samples differ — "
                           "NOT why (see the confounders above).")
    with st.expander("Why a difference does not automatically mean 'better'", icon=":material/help:"):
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
