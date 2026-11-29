"""
dashboard.py - the SkiIMU analysis dashboard (runs locally in your web browser; no internet, no account).

START IT:   streamlit run dashboard.py        (from inside the python/ folder)

PAGES
  1  Analyze a recording   quality check -> graphs -> detected turns -> metrics -> save summary
  2  Compare sessions      trends and statistics across the recordings you saved
  3  Mounting calibration  work out how the sensor is oriented on the ski
  4  Definitions           what every number means, and how it can mislead you

All numbers come from ski_core.py (the same code the command-line tool uses).
Your data stays in plain files in the data folder: raw CSV + .meta.json notes,
annotations/, and summary/*.csv.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

import ski_core as sc
import ski_plots as sp

HERE = Path(__file__).resolve().parent
DATA_DEFAULT = HERE.parent / "data"
DEMO_ROOT = HERE.parent / "demo_data"

st.set_page_config(page_title="SkiIMU analysis", layout="wide")


# ---------------------------------------------------------------- small UI helpers
def is_dark() -> bool:
    try:
        return st.context.theme.type == "dark"
    except Exception:
        return False


def show_fig(fig):
    try:
        st.plotly_chart(fig, width="stretch", theme=None)
    except TypeError:                                    # older Streamlit
        st.plotly_chart(fig, use_container_width=True, theme=None)


def show_df(df, **kw):
    try:
        st.dataframe(df, width="stretch", **kw)
    except TypeError:
        st.dataframe(df, use_container_width=True, **kw)


def list_recordings(root: Path):
    files = []
    for pat in ("raw/*.csv", "*.csv"):
        files += list(root.glob(pat))
    files = [f for f in files if "truth" not in f.name.lower()]
    return sorted(set(files), key=lambda p: (p.stat().st_mtime, p.name), reverse=True)


@st.cache_data(show_spinner=False)
def cached_recording(path: str, mtime: float):
    return sc.load_recording(path)


LEVEL_BADGE = {"OK": "✅ OK", "WARN": "⚠️ WARNING", "BAD": "⛔ BAD"}

# ---------------------------------------------------------------- sidebar
st.sidebar.title("SkiIMU")
page = st.sidebar.radio("Page", ["1 · Analyze a recording", "2 · Compare sessions",
                                 "3 · Mounting calibration", "4 · Definitions & cautions"])
st.sidebar.markdown("---")
use_demo = st.sidebar.checkbox("Look at the SYNTHETIC demo data instead", value=False,
                               help="Made-up recordings for trying the software before you have real data.")
root_text = st.sidebar.text_input("Data folder", str(DEMO_ROOT if use_demo else DATA_DEFAULT))
ROOT = Path(root_text).expanduser()
MOUNT_PATH = ROOT / "config" / "mounting.json"
if not ROOT.exists():
    st.sidebar.error(f"Folder not found: {ROOT}")


# ================================================================= PAGE 1
def page_analyze():
    st.title("Analyze a recording")
    files = list_recordings(ROOT)
    src_col, up_col = st.columns([3, 2])
    with src_col:
        choice = st.selectbox("Recording (newest first)", files, format_func=lambda p: p.name) if files else None
        if not files:
            st.info(f"No .csv recordings found in {ROOT}/raw. Record one with serial_logger.py, "
                    "or tick the demo-data box in the sidebar.")
    with up_col:
        up = st.file_uploader("…or drop a CSV here", type=["csv", "txt"])

    rec, label, path_for_meta = None, None, None
    try:
        if up is not None:
            rec = sc.parse_recording_text(up.getvalue().decode("utf-8", errors="replace"), up.name)
            if rec.df.empty:
                raise sc.RecordingError("No data rows found in the uploaded file.")
            label, path_for_meta = up.name, Path(up.name)
        elif choice is not None:
            rec = cached_recording(str(choice), choice.stat().st_mtime)
            label, path_for_meta = choice.name, choice
    except sc.RecordingError as e:
        st.error(f"Could not read this file: {e}")
        return
    if rec is None:
        return

    if any("DEMO_DATA" in m for m in rec.messages):
        st.warning("**SYNTHETIC DEMO DATA.** These numbers come from a made-up model, not from a real ski.")
    for w in rec.warnings:
        st.warning(w)

    ids = rec.session_ids
    sid_sel = None
    if len(ids) > 1:
        sid_sel = st.selectbox("This file contains several sessions - choose one", ids)

    # ---- sidebar settings for this page
    st.sidebar.markdown("### Analysis settings")
    R, minfo = sc.load_mounting(MOUNT_PATH)
    axis_opts = ["Sensor axes = ski axes (no rotation)"]
    if R is not None:
        axis_opts.insert(0, f"Saved mounting calibration ({minfo.get('created', '?')})")
    axis_mode = st.sidebar.radio("Axis mapping", axis_opts)
    use_R = R if (R is not None and axis_mode.startswith("Saved")) else None
    cutoff = st.sidebar.slider("Low-pass cutoff [Hz]", 3.0, 30.0, 15.0, 0.5,
                               help="Zero-phase Butterworth. Lower = smoother but peaks shrink. See 'filter sensitivity' below.")
    bias_src = st.sidebar.selectbox("Gyro bias source", ["auto", "header", "leadin", "none"],
                                    help="header = from the CALIBRATE done on the Arduino; leadin = average of the first "
                                         "2 s if the ski was still; auto = header, else lead-in, else none.")
    st.sidebar.markdown("### Turn detection")
    mode = st.sidebar.radio("Events", ["Automatic (thresholds)", "Manual (my annotations)"])
    channel = st.sidebar.selectbox("Channel", ["yaw", "roll", "pitch", "magnitude"],
                                   help="yaw = rotation about the ski's vertical axis (needs a correct mounting calibration).")
    start_dps = st.sidebar.slider("Start threshold [deg/s]", 10, 300, 40, 5,
                                  help="A turn must reach at least this rate.")
    end_dps = st.sidebar.slider("Boundary threshold [deg/s]", 5, 150, 20, 5,
                                help="Turn boundaries are where the rate crosses this level (hysteresis).")
    min_peak = st.sidebar.slider("Minimum peak rate [deg/s]", 20, 500, 100, 10)
    min_dur = st.sidebar.slider("Minimum duration [s]", 0.1, 3.0, 0.4, 0.05)
    merge_gap = st.sidebar.slider("Merge same-direction events closer than [s]", 0.0, 1.0, 0.25, 0.05)
    min_net = st.sidebar.slider("Minimum total rotation [deg]", 0, 180, 45, 5)
    show_orient = st.sidebar.checkbox("Show orientation estimate", value=True)
    show_raw = st.sidebar.checkbox("Overlay unfiltered rate", value=False)

    cfg = sc.ProcessingConfig(lowpass_hz=cutoff, bias_source=bias_src,
                              mounting=None if use_R is None else use_R.tolist())
    params = sc.DetectionParams(channel=channel, start_dps=float(start_dps), end_dps=float(end_dps),
                                min_peak_dps=float(min_peak), min_duration_s=float(min_dur),
                                merge_gap_s=float(merge_gap), min_net_deg=float(min_net))

    try:
        df, sid, notes = sc.select_session(rec, sid_sel)
        meta_session = rec.sessions.get(sid, {})
        quality = sc.quality_report(df, sid, rec)
        tl = sc.process_session(df, meta_session, cfg)
    except sc.RecordingError as e:
        st.error(f"Cannot analyze this recording: {e}")
        return

    # ---- header + quality
    st.subheader(f"{label} · session {sid}")
    for n in notes:
        st.info(n)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Data quality", LEVEL_BADGE[quality.level])
    c2.metric("Duration", f"{quality.duration_s:.1f} s")
    c3.metric("Rows", f"{quality.n_rows}")
    c4.metric("Measured rate", f"{quality.measured_rate_hz:.1f} Hz", f"nominal {quality.nominal_rate_hz:.0f} Hz",
              delta_color="off")
    c5.metric("Worst time step", f"{quality.dt_max_ms:.1f} ms")
    for issue in quality.issues:
        (st.error if quality.level == "BAD" else st.warning)(issue)
    for w in tl.warnings:
        st.caption("ℹ️ " + w)
    if use_R is None:
        st.warning("**Axes are not calibrated.** Roll/pitch/yaw below are only correct if the board is mounted with "
                   "its X axis forward, Y to the skier's left and Z up. Use page 3 to calibrate the mounting.")
    else:
        chk = sc.check_mounting(df, use_R, tl.fs)
        if chk.get("has_stationary"):
            (st.success if chk["ok"] else st.error)(
                f"Mounting check: while still, the ski's vertical axis reads {chk['acc_ski_g'][2]:.3f} g "
                f"({chk['vertical_tilt_deg']:.1f}° from vertical)."
                + ("" if chk["ok"] else " That is more than 10° off: either the ski was not flat at the start of "
                   "this recording or the mounting has changed since it was calibrated."))
    st.caption(f"Gyro bias removed (sensor axes) [deg/s]: {np.round(tl.info['gyro_bias_sensor_dps'], 3).tolist()} · "
               f"source: {tl.info['gyro_bias_source']} · low-pass {cutoff:.1f} Hz zero-phase")

    with st.expander("Timing & raw data inspector (check here if anything looks odd)"):
        show_fig(sp.fig_timing(df, quality.nominal_rate_hz, is_dark()))
        show_fig(sp.fig_raw_inspector(df, is_dark()))
        flagged = df[df["flags"].fillna(0).astype(int) != 0] if "flags" in df else pd.DataFrame()
        if len(flagged):
            st.write("Rows with a flag set (flags: 1 IMU read failed, 2 mag invalid, 4 accel clipped, "
                     "8 gyro clipped, 16 late sample):")
            show_df(flagged.head(200))

    # ---- events
    if mode.startswith("Automatic"):
        events = sc.detect_turns(tl, params)
    else:
        st.markdown("**Manual events.** Add one row per turn: start and end time in seconds (read them off the graph "
                    "or from video). Rows are saved per recording.")
        ann = sc.load_annotations(ROOT, path_for_meta)
        auto_cache = sc.detect_turns(tl, params)
        if st.button("Fill the table with the automatically detected events (then edit)"):
            ann = pd.DataFrame({"start_s": auto_cache["t_start_s"].round(3), "end_s": auto_cache["t_end_s"].round(3),
                                "label": ""})
            st.session_state["ann_override"] = ann
        if "ann_override" in st.session_state:
            ann = st.session_state["ann_override"]
        edited = st.data_editor(ann, num_rows="dynamic", key=f"ann_{label}")
        if st.button("Save annotations"):
            sc.save_annotations(ROOT, path_for_meta, edited)
            st.session_state.pop("ann_override", None)
            st.success("Saved.")
        ed = edited.copy()
        ed["start_s"] = pd.to_numeric(ed["start_s"], errors="coerce")
        ed["end_s"] = pd.to_numeric(ed["end_s"], errors="coerce")
        ed = ed.dropna(subset=["start_s", "end_s"])
        events = sc.sign_manual_events(tl, sc.manual_events_to_table(ed), channel)
    metrics = sc.events_with_metrics(tl, events)

    # ---- overview graph
    st.subheader("Overview")
    show_fig(sp.fig_overview(tl, events, is_dark(), show_orient, show_raw))
    st.caption("Grey bands = detected events (L = left/positive yaw, R = right/negative). Band edges are where the rate "
               "crosses the boundary threshold — a software definition, not a biomechanical one. "
               "The orientation panel is an ESTIMATE: roll/pitch lean on the accelerometer only when the ski is not "
               "accelerating hard, and yaw is a drifting integral. Use zoom/pan; hover shows exact values.")

    # ---- metrics
    st.subheader(f"Turns: {len(metrics)} found")
    if metrics.empty:
        st.info("No events. Lower the start/minimum-peak thresholds, check the channel and mounting, or switch to manual events.")
    else:
        frac = sc.rotation_energy_fraction(tl, events, "yaw")
        if np.isfinite(frac):
            st.caption(f"Share of rotation energy about the ski's vertical axis inside the events: {frac:.2f}. "
                       "If this is very low (< 0.25) the 'vertical' axis may not be vertical — recheck the mounting.")
        simple = ["event_id", "source", "direction", "t_start_s", "duration_s", "peak_yaw_rate_dps",
                  "peak_roll_rate_dps", "peak_pitch_rate_dps", "peak_omega_mag_dps", "t_peak_yaw_s",
                  "net_yaw_deg", "peak_yaw_angacc_dps2", "peak_a_mag_g"]
        allcols = st.checkbox("Show all metric columns", value=False)
        show_df((metrics if allcols else metrics[[c for c in simple if c in metrics]]).round(3), hide_index=True)
        st.download_button("Download these metrics (CSV)", metrics.to_csv(index=False).encode(),
                           file_name=f"{Path(label).stem}_turn_metrics.csv", mime="text/csv")

        st.markdown("#### Turn-to-turn consistency")
        cons = sc.consistency_summary(metrics)
        if len(cons):
            show_df(cons.round(2), hide_index=True)
            st.caption("SD = sample standard deviation; CV = SD ÷ |mean|. Signed metrics are compared by magnitude. "
                       "With 5–10 turns, an SD or CV is itself uncertain — treat small differences as noise.")

        st.markdown("#### Rate profiles on a common time axis")
        pch = st.selectbox("Profile of", ["yaw", "roll", "pitch", "magnitude"], index=["yaw", "roll", "pitch", "magnitude"].index(channel))
        phase, profs = sc.normalized_profiles(tl, events, pch)
        show_fig(sp.fig_profiles(phase, profs, events["event_id"].tolist(), is_dark(), pch))
        sim = sc.profile_similarity(profs)
        if len(sim):
            sim.insert(0, "event_id", events["event_id"].to_numpy())
            with st.expander("How similar is each turn's profile to the others?"):
                show_df(sim.round(3), hide_index=True)
                st.caption("Pearson r of one turn's profile against the mean of all the OTHER turns "
                           "(1 = same shape) and the RMS difference in deg/s.")

        st.markdown("#### Inspect one turn")
        eid = st.selectbox("Turn", events["event_id"].tolist())
        e = events[events["event_id"] == eid].iloc[0]
        ctx = st.slider("Context before/after [s]", 0.0, 3.0, 1.0, 0.25)
        show_fig(sp.fig_event_zoom(tl, e, ctx, is_dark()))
        row = metrics[metrics["event_id"] == eid].T
        row.columns = ["value"]
        row["value"] = row["value"].map(lambda v: f"{v:.4g}" if isinstance(v, (int, float, np.floating, np.integer)) and not isinstance(v, bool) else str(v))
        with st.expander("All metrics for this turn"):
            show_df(row)

        with st.expander("How much does the low-pass cutoff change the peaks and timing?"):
            if st.button("Compute filter sensitivity"):
                sens = sc.filter_sensitivity(df, meta_session, cfg, events, params)
                st.session_state["sens"] = sens
            sens = st.session_state.get("sens")
            if sens is not None and len(sens):
                show_fig(sp.fig_filter_sensitivity(sens, is_dark()))
                piv = sens.pivot(index="event_id", columns="cutoff_hz", values="peak_rate_dps").abs().round(1)
                st.write("|Peak rate| [deg/s] by cutoff (columns, Hz) — sharper peaks lose more:")
                show_df(piv)
                piv2 = sens.pivot(index="event_id", columns="cutoff_hz", values="t_peak_s").round(3)
                st.write("Time of the peak within the event [s] — zero-phase filtering keeps timing nearly fixed:")
                show_df(piv2)

    # ---- notes + save
    st.subheader("Session notes and saving")
    meta = {} if up is not None else sc.load_session_meta(path_for_meta)
    with st.form("meta_form"):
        cols = st.columns(3)
        vals = {}
        labels = {"date": "Date (YYYY-MM-DD)", "skier": "Skier", "rope_length_m": "Rope length [m]",
                  "boat_speed_kph": "Boat speed [km/h]", "conditions": "Water/weather conditions",
                  "technique_focus": "Technique focus", "equipment_setup": "Equipment setup",
                  "sensor_mount_notes": "Sensor mounting notes", "notes": "Other notes"}
        for i, k in enumerate(sc.META_FIELDS):
            vals[k] = cols[i % 3].text_input(labels[k], str(meta.get(k, "")))
        submitted = st.form_submit_button("Save notes")
    if submitted and up is None:
        meta.update(vals)
        sc.save_session_meta(path_for_meta, meta)
        st.success("Notes saved next to the recording.")
    st.caption("These fields are typed in by you. The IMU cannot measure speed, rope length or conditions — "
               "but they strongly affect comparisons (page 2).")
    if st.button("Save this analysis to the session summary", type="primary", disabled=metrics.empty):
        m2 = {**meta, **{k: v for k, v in vals.items() if v != ""}}
        if not m2.get("date"):
            m2["date"] = datetime.fromtimestamp(Path(path_for_meta).stat().st_mtime).strftime("%Y-%m-%d") \
                if Path(path_for_meta).exists() else ""
        sc.save_analysis_summary(ROOT, path_for_meta, sid, metrics, quality, m2, cfg, params, tl,
                                 sc.mounting_id(use_R))
        st.success(f"Saved to {ROOT / 'summary'} (session_summary.csv and turns_all.csv). "
                   "Settings used are stored with the numbers so the result can be reproduced.")


# ================================================================= PAGE 2
STAT_METRICS = {
    "peak_yaw_rate_dps": "Peak yaw rate [deg/s]", "peak_roll_rate_dps": "Peak roll rate [deg/s]",
    "peak_pitch_rate_dps": "Peak pitch rate [deg/s]", "peak_omega_mag_dps": "Peak |angular rate| [deg/s]",
    "duration_s": "Event duration [s]", "net_yaw_deg": "Net yaw rotation in event [deg]",
    "net_roll_deg": "Net roll rotation in event [deg]", "peak_yaw_angacc_dps2": "Peak yaw angular accel. [deg/s²]",
    "peak_a_mag_g": "Peak |acceleration| [g]", "peak_yaw_phase": "When yaw peak occurs (0 start … 1 end)",
}


def page_compare():
    st.title("Compare sessions")
    sp_path = ROOT / "summary" / "session_summary.csv"
    tp_path = ROOT / "summary" / "turns_all.csv"
    if not sp_path.exists() or not tp_path.exists():
        st.info("Nothing to compare yet. On page 1, analyse a recording and press **Save this analysis to the session "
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


# ================================================================= PAGE 3
def page_mounting():
    st.title("Mounting calibration")
    st.markdown(
        "The IMU's X/Y/Z axes are fixed to the **chip**, not to your ski. This page works out how the chip is oriented "
        "on the ski so rates are reported about the ski's own axes (X forward, Y left, Z up).\n\n"
        "**Record a calibration file** with the logger (`calibrate`, `start`, …, `stop`):\n"
        "1. Put the ski base-down on a **level** floor. Hold it completely still for ~5 s (**flat pose**).\n"
        "2. Put a block or book under the **tip** so only the nose rises by 15–30° (don't roll it sideways). "
        "Lift it smoothly, hold still ~5 s (**nose-up pose**).\n"
        "3. Lower it flat again and hold ~3 s.  Then `stop`.\n\n"
        "The first pose defines 'up'; the direction the reading moves when the nose rises defines 'forward'.")
    files = list_recordings(ROOT)
    if not files:
        st.info(f"No recordings in {ROOT}.")
        return
    f = st.selectbox("Calibration recording", files, format_func=lambda p: p.name)
    try:
        rec = cached_recording(str(f), f.stat().st_mtime)
        df, sid, _ = sc.select_session(rec)
    except sc.RecordingError as e:
        st.error(str(e))
        return
    fs = float(rec.sessions.get(sid, {}).get("start", {}).get("rate_hz", 100.0))
    segs = sc.find_stationary_segments(df, fs)
    show_fig(sp.fig_mount_poses(df, segs, is_dark()))
    if not segs:
        st.error("No still periods found. The ski must be perfectly still for at least 1.5 s per pose.")
    res = sc.estimate_mounting_two_pose(df, fs)
    if res.ok:
        st.success("Mounting estimated. " + res.message)
        names = ["ski X (forward)", "ski Y (left)", "ski Z (up)"]
        Rdf = pd.DataFrame(res.R, index=names, columns=["sensor X", "sensor Y", "sensor Z"]).round(3)
        st.write("Each row says which sensor axis (and sign) each ski axis lines up with — a perfectly aligned "
                 "mount gives entries of 0 and ±1; other values mean the board is tilted on the ski.")
        show_df(Rdf)
        d = res.details
        st.caption(f"Tilt between poses: {d.get('tilt_deg', float('nan')):.1f}°. "
                   + (f"Gyro cross-check cosine: {d['gyro_axis_agreement_cos']:.3f}." if "gyro_axis_agreement_cos" in d else ""))
        note = st.text_input("Note for this calibration (e.g. 'board on tape at binding, v2')", "")
        if st.button("Save as the current mounting", type="primary"):
            sc.save_mounting(MOUNT_PATH, res.R, d, note)
            st.success(f"Saved {MOUNT_PATH}")
    else:
        st.error(res.message)
    R, info = sc.load_mounting(MOUNT_PATH)
    st.markdown("#### Currently saved mounting")
    if R is None:
        st.write("None saved yet — analyses assume sensor axes = ski axes.")
    else:
        st.write(f"Saved {info.get('created', '?')}  ·  id `{sc.mounting_id(R)}`  ·  {info.get('note', '')}")
        show_df(pd.DataFrame(R, index=["ski X", "ski Y", "ski Z"], columns=["sensor X", "sensor Y", "sensor Z"]).round(3))
        if st.button("Delete saved mounting (go back to no rotation)"):
            MOUNT_PATH.unlink(missing_ok=True)
            st.rerun()
    st.markdown("**Limits.** This assumes the floor was level and the nose lift was a pure pitch. A mis-aligned pose "
                "of 2° gives roughly 2° of error in the vertical axis. Re-run it whenever the board is re-mounted, "
                "and sanity-check it by hand-rotating the ski (bench test, Part F of the guide).")


# ================================================================= PAGE 4
def page_defs():
    st.title("Definitions & cautions")
    st.markdown(open(HERE / "DEFINITIONS.md", encoding="utf-8").read()
                if (HERE / "DEFINITIONS.md").exists() else "DEFINITIONS.md is missing from the python folder.")


{"1": page_analyze, "2": page_compare, "3": page_mounting, "4": page_defs}[page[0]]()
