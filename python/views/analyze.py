"""Analyze page (ported from the old dashboard.py; redesign comes later)."""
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

def page_analyze():
    synthetic_badge()
    st.title("Analyze a recording")
    files = list_recordings(ROOT)
    up = st.session_state.get("uploaded_csv")          # (name, text) dropped on the Import page
    choice = None
    if up is not None:
        st.info(f"Dropped file {up[0]} - analysed once, not saved.")
        if st.button("Clear the dropped file"):
            st.session_state.pop("uploaded_csv", None)
            st.rerun()
    elif files:
        choice = st.selectbox("Recording (newest first)", files, format_func=lambda p: p.name)
        st.session_state["selected_recording"] = choice.name
    else:
        st.info(f"No .csv recordings found in {ROOT}/raw. Record one with serial_logger.py, "
                "or switch the sidebar to the SYNTHETIC demo data.")

    rec, label, path_for_meta = None, None, None
    try:
        if up is not None:
            rec = sc.parse_recording_text(up[1], up[0])
            if rec.df.empty:
                raise sc.RecordingError("No data rows found in the uploaded file.")
            label, path_for_meta = up[0], Path(up[0])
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
                   "its X axis forward, Y to the skier's left and Z up. Use the Calibrate page to calibrate the mounting.")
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
               "but they strongly affect comparisons (Compare page).")
    if st.button("Save this analysis to the session summary", type="primary", disabled=metrics.empty):
        m2 = {**meta, **{k: v for k, v in vals.items() if v != ""}}
        if not m2.get("date"):
            m2["date"] = datetime.fromtimestamp(Path(path_for_meta).stat().st_mtime).strftime("%Y-%m-%d") \
                if Path(path_for_meta).exists() else ""
        sc.save_analysis_summary(ROOT, path_for_meta, sid, metrics, quality, m2, cfg, params, tl,
                                 sc.mounting_id(use_R))
        st.success(f"Saved to {ROOT / 'summary'} (session_summary.csv and turns_all.csv). "
                   "Settings used are stored with the numbers so the result can be reproduced.")


page_analyze()
