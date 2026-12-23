"""Analyze page: header + chips, settings popover, number tiles, four tabs (Overview, Turns,
Data quality, Session notes) and the Recordings list in the sidebar.

All analysis calls (ski_core) are the same as in the old page; only the layout changed.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import ski_core as sc
import ski_plots as sp
from detect_explain import explain_candidates, slider_hint
from ui_common import (HERE, TOKENS, add_turn_bands, apply_template, cached_recording, data_root, direction_badge,
                       empty_state, fmt_angle, fmt_g, fmt_rate, fmt_time, is_demo, list_recordings, mount_path,
                       note_box, number_tiles, page_header, present, present_caption, quality_list, section_title,
                       show_df, show_fig, synthetic_badge, toast_ok)

ROOT = data_root()
MOUNT_PATH = mount_path()

# Single source of truth for the analysis settings (same values as the old sidebar widgets).
# "an_axis" has no fixed value: its default is the first option (saved calibration if one exists).
DEFAULTS = {
    "an_cutoff": 15.0, "an_bias": "auto", "an_mode": "Automatic (thresholds)", "an_channel": "yaw",
    "an_start": 40, "an_end": 20, "an_minpeak": 100, "an_mindur": 0.4, "an_merge": 0.25, "an_minnet": 45,
    "an_smooth": 6.0,   # = ProcessingConfig.detect_smooth_hz (tests/test_system.py G3b checks)
    "an_orient": True, "an_raw": False, "an_axis": "",
}
# Keys of the "Turn detection & filters" panel (Overview tab); the Settings popover owns all the others.
PANEL_KEYS = ["an_cutoff", "an_smooth", "an_start", "an_end", "an_minpeak", "an_mindur", "an_minnet", "an_merge"]
MODES = ["Automatic (thresholds)", "Manual (my annotations)"]
MORE = ["Roll rate", "Pitch rate", "Acceleration by axis", "Orientation estimate"]


# ------------------------------------------------------------------ helpers
def is_dark() -> bool:
    return False


def _init_settings(axis_options):
    """Make sure every settings key exists (widget keys are dropped by Streamlit when this page is not
    shown, so a shadow copy '_keep_<key>' restores the user's values)."""
    ss = st.session_state
    for k, v in DEFAULTS.items():
        if k in ss:
            ss["_keep_" + k] = ss[k]
        else:
            ss[k] = ss.get("_keep_" + k, v)
    if ss["an_axis"] not in axis_options:
        ss["an_axis"] = axis_options[0]


def _reset_settings(axis_options):
    """Settings popover Reset: resets only the popover's own keys (the panel has its own Reset button)."""
    for k, v in DEFAULTS.items():
        if k not in PANEL_KEYS:
            st.session_state[k] = v
    st.session_state["an_axis"] = axis_options[0]


def _reset_panel():
    for k in PANEL_KEYS:
        st.session_state[k] = DEFAULTS[k]


def _panel_changed() -> bool:
    return any(st.session_state.get(k) != DEFAULTS[k] for k in PANEL_KEYS)


def _settings_changed(axis_options) -> bool:
    ss = st.session_state
    for k, v in DEFAULTS.items():
        if k in PANEL_KEYS:
            continue
        want = axis_options[0] if k == "an_axis" else v
        if ss.get(k) != want:
            return True
    return False


def _apply_editor_state(base: pd.DataFrame, state) -> pd.DataFrame:
    """The table a st.data_editor would return, rebuilt from its saved edit state. Lets the manual events be
    known before the Session notes tab (where the editor lives) is drawn."""
    df = base.reset_index(drop=True).copy()
    if not isinstance(state, dict):
        return df
    try:
        for i, ch in (state.get("edited_rows") or {}).items():
            for c, v in ch.items():
                if int(i) < len(df) and c in df.columns:
                    df.loc[int(i), c] = v
        added = state.get("added_rows") or []
        deleted = [int(i) for i in (state.get("deleted_rows") or []) if int(i) < len(df)]
        if added:
            df = pd.concat([df, pd.DataFrame(added)], ignore_index=True)
        if deleted:
            df = df.drop(index=deleted)
    except Exception:
        return base.reset_index(drop=True).copy()
    return df


def _recording_info(path: Path) -> dict:
    """Length / quality of one recording for the sidebar list (cached in session state by path+mtime)."""
    cache = st.session_state.setdefault("an_rec_info", {})
    key = f"{path}|{path.stat().st_mtime}"
    if key not in cache:
        info = {"len": None, "q": "unreadable", "turns": None}
        try:
            r = cached_recording(str(path), path.stat().st_mtime)
            d, s, _ = sc.select_session(r, None)
            qr = sc.quality_report(d, s, r)
            info.update(len=qr.duration_s, q=qr.level)
        except Exception:
            pass
        cache[key] = info
    return cache[key]


def _sidebar_recordings(files, up, current_key):
    """Recordings list in the sidebar (search box + one row per file). Selection goes to
    session_state['selected_recording']."""
    st.sidebar.markdown("### Recordings")
    if up is not None:
        st.sidebar.caption(f"Dropped file: {up[0]} (analysed once, not saved).")
        if st.sidebar.button("Clear the dropped file", key="an_clear_up"):
            st.session_state.pop("uploaded_csv", None)
            st.rerun()
        return
    if not files:
        st.sidebar.caption("No recordings found.")
        return
    q = st.sidebar.text_input("Search recordings", key="an_search", placeholder="type part of a name")
    shown = [f for f in files if q.strip().lower() in f.name.lower()] if q.strip() else list(files)
    if not shown:
        st.sidebar.caption("No recording matches the search.")
        return
    cache = st.session_state.setdefault("an_rec_info", {})
    cur = st.session_state.get("selected_recording")

    def label(p: Path) -> str:
        if shown.index(p) < 40:
            info = _recording_info(p)
        else:
            info = cache.get(f"{p}|{p.stat().st_mtime}", {})
        bits = []
        if info.get("len") is not None:
            bits.append(f"{info['len']:.1f} s")
        if info.get("turns") is not None:
            bits.append(f"{info['turns']} turns")
        if info.get("q"):
            bits.append(info["q"])
        return " · ".join(bits)

    names = [p.name for p in shown]
    caps = [label(p) or " " for p in shown]

    def _on_pick():
        v = st.session_state.get("an_pick")
        if v in names:
            st.session_state["selected_recording"] = v

    if cur in names:
        st.session_state["an_pick"] = cur
        st.sidebar.radio("Recordings (newest first)", names, captions=caps, key="an_pick", on_change=_on_pick,
                         label_visibility="collapsed")
    else:
        st.session_state.pop("an_pick", None)
        st.sidebar.radio("Recordings (newest first)", names, captions=caps, index=None, key="an_pick",
                         on_change=_on_pick, label_visibility="collapsed")



# ------------------------------------------------------------------ turn selection (chart click, pills, table row)
# One shared selection: session_state["an_turn"] holds the turn label ("L1", "R2" ...) and is the key of the pills.
# Chart clicks and table-row clicks arrive as callbacks (they run before the page is redrawn), so they may
# set the pills' key. "an_gen" is part of the chart's key: it is bumped when the selection came from somewhere
# else, which also clears the chart's own (invisible) selection so the same marker can be clicked again.
def _bump_chart():
    st.session_state["an_gen"] = st.session_state.get("an_gen", 0) + 1


def _pick_from_chart():
    ss = st.session_state
    state = ss.get(f"an_yaw_{ss.get('an_gen', 0)}")
    try:
        pts = state["selection"]["points"]
    except (KeyError, TypeError):
        pts = []
    labels, bounds = ss.get("_an_labels", []), ss.get("_an_bounds", [])
    if not pts or not labels:
        return
    p = pts[0]
    idx = None
    if p.get("curve_number") == ss.get("_an_marker_curve") and p.get("point_index") is not None:
        idx = int(p["point_index"])
    else:
        x = p.get("x")
        if x is not None:
            for i, (t0, t1) in enumerate(bounds):
                if t0 - 0.15 <= float(x) <= t1 + 0.15:
                    idx = i
                    break
    if idx is not None and 0 <= idx < len(labels):
        ss["an_turn"] = labels[idx]


def _pick_from_table(key):
    ss = st.session_state
    try:
        rows = ss[key]["selection"]["rows"]
    except (KeyError, TypeError):
        rows = []
    labels = ss.get("_an_labels", [])
    if rows and 0 <= int(rows[0]) < len(labels):
        ss["an_turn"] = labels[int(rows[0])]
        _bump_chart()


def _step_turn(delta):
    ss = st.session_state
    labels = ss.get("_an_labels", [])
    if labels and ss.get("an_turn") in labels:
        ss["an_turn"] = labels[(labels.index(ss["an_turn"]) + delta) % len(labels)]
        _bump_chart()


def _turn_zoom_fig(tl, e, ctx, direction, key_suffix=""):
    """Close-up of ONE turn: filtered yaw rate (with the unfiltered one faint), the turn band and its peak."""
    T = TOKENS
    d = tl.df
    t0, t1 = float(e["t_start_s"]), float(e["t_end_s"])
    w = d[(d["t_s"] >= t0 - ctx) & (d["t_s"] <= t1 + ctx)]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=w["t_s"], y=w["yaw_rate_raw_dps"], mode="lines", name="unfiltered",
                             line=dict(color="#B7BEC9", width=1), hovertemplate="%{y:.0f}"))
    fig.add_trace(go.Scatter(x=w["t_s"], y=w["yaw_rate_dps"], mode="lines", name="filtered",
                             line=dict(color=T["signal"], width=2), hovertemplate="%{y:.0f}"))
    inside = w[(w["t_s"] >= t0) & (w["t_s"] <= t1)]
    if len(inside) and inside["yaw_rate_dps"].notna().any():
        i = inside["yaw_rate_dps"].abs().idxmax()
        col = T["left"] if direction == "left" else T["right"]
        fig.add_trace(go.Scatter(x=[inside.loc[i, "t_s"]], y=[inside.loc[i, "yaw_rate_dps"]], mode="markers+text",
                                 name="peak", marker=dict(size=11, color=col, line=dict(width=2, color="#FFFFFF")),
                                 text=[f"{abs(inside.loc[i, 'yaw_rate_dps']):.0f} °/s"], textposition="top center",
                                 hovertemplate="peak %{y:.0f}"))
    apply_template(fig, height=270, y_title="Yaw rate (°/s)")
    ys = w["yaw_rate_dps"].to_numpy(float)
    if len(ys) and np.isfinite(ys).any():
        lo, hi = float(np.nanmin(ys)), float(np.nanmax(ys))
        pad = 0.25 * max(hi - lo, 1.0)
        fig.update_yaxes(range=[min(lo, 0) - 0.05 * (hi - lo), max(hi, 0) + pad])
    fig.update_layout(showlegend=True, margin_t=40,
                      legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1, font=dict(size=12)))
    fill = T["left_band"] if direction == "left" else T["right_band"]
    fig.add_vrect(x0=t0, x1=t1, fillcolor=fill, opacity=1.0, line_width=0, layer="below")
    return fig


def _turn_detail(tl, events, metrics, label, where):
    """The visual detail of the selected turn: badge, prev/next, tiles (with 'vs average'), close-up chart.
    `where` ('ov' or 'tn') keeps widget keys unique when it is drawn on two tabs."""
    ss = st.session_state
    labels = ss.get("_an_labels", [])
    i = labels.index(label)
    m = metrics.iloc[i]
    e = events[events["event_id"] == m["event_id"]].iloc[0]
    direction = str(m["direction"])
    st.markdown(f'<div class="ski-turn-head">{direction_badge(label, direction)}'
                f'<b>{direction.capitalize()} turn</b>'
                f'<span class="meta">{m["t_start_s"]:.2f} to {m["t_end_s"]:.2f} s since START</span></div>',
                unsafe_allow_html=True)
    with st.container(horizontal=True, key=f"an_nav_{where}"):
        st.button("Previous turn", icon=":material/chevron_left:", key=f"an_prev_{where}", on_click=_step_turn,
                  args=(-1,), width="content")
        st.button("Next turn", icon=":material/chevron_right:", key=f"an_next_{where}", on_click=_step_turn,
                  args=(1,), width="content")

    def vs(col, absval=True):
        arr = metrics[col].to_numpy(float)
        arr = np.abs(arr) if absval else arr
        v = abs(float(m[col])) if absval else float(m[col])
        if len(arr) > 1 and np.nanmean(arr) != 0:
            return f"{(v / np.nanmean(arr) - 1) * 100:+.0f}% vs average"
        return None
    number_tiles([
        ("Duration (s)", fmt_time(m["duration_s"]), vs("duration_s", False),
         "How long this turn lasted, from the moment the ski started rotating until it stopped."),
        ("Peak yaw rate (°/s)", fmt_rate(abs(m["peak_yaw_rate_dps"])), vs("peak_yaw_rate_dps"),
         "How fast the ski rotated at the sharpest moment of this turn."),
        ("Rotation (°)", fmt_angle(abs(m["net_yaw_deg"])), vs("net_yaw_deg"),
         "How many degrees the ski turned in total during this turn."),
        ("Peak acceleration (g)", fmt_g(m["peak_a_mag_g"]), vs("peak_a_mag_g", False),
         "The hardest push on the ski during this turn, in units of gravity."),
    ])
    ctx = 1.0
    if where == "tn" and not present():
        ctx = st.slider("Context before/after [s]", 0.0, 3.0, 1.0, 0.25, key="an_ctx")
    show_fig(_turn_zoom_fig(tl, e, ctx, direction), key=f"an_zoom_{where}")
    present_caption("A close-up of one turn with a little time before and after it; the dot is the sharpest moment.")
    return e, m


def _rate_fig(tl, col, raw_col, title, events, show_raw):
    """Rate chart with optional unfiltered overlay (two traces -> legend)."""
    fig = sp.fig_signal(tl, col, title, None)
    if show_raw:
        raw = go.Scatter(x=tl.df["t_s"], y=tl.df[raw_col], name="unfiltered", mode="lines",
                         line=dict(color="#9AA3B0", width=1), hovertemplate="%{y:.3g}")
        fig.data = (raw, fig.data[0])
        fig.data[1].name = "filtered"
        apply_template(fig, height=280, y_title=title)
    return add_turn_bands(fig, events)


# ------------------------------------------------------------------ page
def page_analyze():
    synthetic_badge()          # first thing, so early error returns in demo mode still show it
    R, minfo = sc.load_mounting(MOUNT_PATH)
    axis_options = ["Sensor axes = ski axes (no rotation)"]
    if R is not None:
        axis_options.insert(0, f"Saved mounting calibration ({minfo.get('created', '?')})")
    _init_settings(axis_options)
    ss = st.session_state

    files = list_recordings(ROOT)
    up = ss.get("uploaded_csv")                 # (name, text) dropped on the Import page
    choice = None
    if up is None and files:
        names = {p.name: p for p in files}
        want = ss.get("selected_recording")
        choice = names.get(want, files[0])
        ss["selected_recording"] = choice.name

    # ---- load the recording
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
        _sidebar_recordings(files, up, None)
        page_header("Analyze", "Find and measure every turn in one recording.", icon="monitoring")
        st.error(f"Could not read this file: {e}")
        return
    if rec is None:
        _sidebar_recordings(files, up, None)
        page_header("Analyze", "Find and measure every turn in one recording.", icon="monitoring")
        empty_state("download", "No recordings yet",
                    f"There are no .csv recordings in {ROOT / 'raw'}. Import a run from the logger, "
                    "or switch the sidebar to the SYNTHETIC demo data to look around.",
                    page="views/import_runs.py", button="Import from the logger")
        return

    ids = rec.session_ids
    sid_sel = None
    if len(ids) > 1:
        sid_sel = st.selectbox("This file contains several sessions - choose one", ids)

    # ---- settings (read from session state every run, even while the popover is closed)
    s = {k: ss[k] for k in DEFAULTS}
    use_R = R if (R is not None and s["an_axis"].startswith("Saved")) else None
    cutoff, channel = s["an_cutoff"], s["an_channel"]
    cfg = sc.ProcessingConfig(lowpass_hz=cutoff, detect_smooth_hz=float(s["an_smooth"]), bias_source=s["an_bias"],
                              mounting=None if use_R is None else use_R.tolist())
    params = sc.DetectionParams(channel=channel, start_dps=float(s["an_start"]), end_dps=float(s["an_end"]),
                                min_peak_dps=float(s["an_minpeak"]), min_duration_s=float(s["an_mindur"]),
                                merge_gap_s=float(s["an_merge"]), min_net_deg=float(s["an_minnet"]))
    manual = not s["an_mode"].startswith("Automatic")

    try:
        df, sid, notes = sc.select_session(rec, sid_sel)
        meta_session = rec.sessions.get(sid, {})
        quality = sc.quality_report(df, sid, rec)
        tl = sc.process_session(df, meta_session, cfg)
    except sc.RecordingError as e:
        _sidebar_recordings(files, up, None)
        page_header(label, "Find and measure every turn in one recording.", icon="monitoring")
        st.error(f"Cannot analyze this recording: {e}")
        return

    # ---- events (manual events are rebuilt from the annotation table + the editor's saved edits)
    ann_key = f"ann_{label}"
    if manual:
        ann = sc.load_annotations(ROOT, path_for_meta)
        if "ann_override" in ss:
            ann = ss["ann_override"]
        ed = _apply_editor_state(ann, ss.get(ann_key))
        ed["start_s"] = pd.to_numeric(ed["start_s"], errors="coerce")
        ed["end_s"] = pd.to_numeric(ed["end_s"], errors="coerce")
        ed = ed.dropna(subset=["start_s", "end_s"])
        events = sc.sign_manual_events(tl, sc.manual_events_to_table(ed), channel)
    else:
        ann = None
        events = sc.detect_turns(tl, params)
    metrics = sc.events_with_metrics(tl, events)
    n_turns = len(metrics)

    # a stale filter-sensitivity result must not outlive the recording, settings or events it was made for
    sig = (label, sid, tuple((k, str(v)) for k, v in sorted(s.items())), manual,
           tuple(np.round(events["t_start_s"].to_numpy(float), 3)) if len(events) else ())
    if ss.get("sens_sig") != sig:
        ss.pop("sens", None)
        ss["sens_sig"] = sig

    # remember the turn count for the sidebar list
    ck = f"{choice}|{choice.stat().st_mtime}" if choice is not None else None
    if ck is not None:
        info = ss.setdefault("an_rec_info", {}).setdefault(ck, {"len": quality.duration_s, "q": quality.level})
        info["turns"] = n_turns
    _sidebar_recordings(files, up, ck)

    # ---- quality rows (also used by the header chip)
    chk = sc.check_mounting(df, use_R, tl.fs) if use_R is not None else None
    rows, extra = [], 0
    rate_off = abs(quality.measured_rate_hz - quality.nominal_rate_hz) > 0.05 * quality.nominal_rate_hz
    rows.append(("WARN" if rate_off else "OK", "Sample rate",
                 f"{quality.measured_rate_hz:.1f} Hz measured, {quality.nominal_rate_hz:.0f} Hz expected"))
    gaps = quality.n_gaps + quality.n_seq_gaps
    rows.append(("WARN" if gaps else "OK", "Timing gaps",
                 (f"{quality.n_gaps} gap(s) in the time steps, {quality.n_seq_gaps} jump(s) in the sequence "
                  f"numbers; worst step {quality.dt_max_ms:.1f} ms") if gaps
                 else f"none; worst step {quality.dt_max_ms:.1f} ms"))
    bad_reads = quality.n_imu_error_rows
    rows.append(("WARN" if bad_reads else "OK", "Missing reads",
                 f"{bad_reads} row(s) with no sensor data (IMU read failed); {quality.missed_reported} reported "
                 "missed by the logger" if bad_reads or quality.missed_reported else "none"))
    if rec.has_crc:
        rows.append(("BAD" if rec.n_crc_failed else "OK", "Checksums",
                     f"{rec.n_crc_failed} row(s) failed and were discarded" if rec.n_crc_failed
                     else "every row passed its checksum"))
    else:
        rows.append(("WARN", "Checksums", "this file has no row checksums (firmware older than 1.1)"))
    rows.append(("WARN" if rec.warnings or rec.n_malformed else "OK", "Header",
                 " ".join(rec.warnings) + (f" {rec.n_malformed} line(s) could not be read." if rec.n_malformed else "")
                 if (rec.warnings or rec.n_malformed) else "file header read normally"))
    if use_R is None:
        rows.append(("WARN", "Mounting",
                     "axes are not calibrated. Roll/pitch/yaw are only correct if the board is mounted with its X "
                     "axis forward, Y to the skier's left and Z up. Use the Calibrate page to calibrate the mounting."))
        mount_chip = ("WARN", "Mounting: axes uncalibrated")
    elif chk and chk.get("has_stationary"):
        txt = (f"while still, the ski's vertical axis reads {chk['acc_ski_g'][2]:.3f} g "
               f"({chk['vertical_tilt_deg']:.1f}° from vertical)."
               + ("" if chk["ok"] else " That is more than 10° off: either the ski was not flat at the start of "
                  "this recording or the mounting has changed since it was calibrated."))
        rows.append(("OK" if chk["ok"] else "BAD", "Mounting", txt))
        mount_chip = ("OK", "Mounting: calibrated, check OK") if chk["ok"] else ("BAD", "Mounting: check failed")
    else:
        rows.append(("OK", "Mounting", "saved calibration applied (no still period in this recording to check it)"))
        mount_chip = ("OK", "Mounting: calibrated")
    stop = quality.stop_summary or {}
    if stop:
        rows.append(("OK", "Stop summary", f"stopped by {stop.get('reason', '?')}; {stop.get('samples', '?')} samples, "
                     f"{stop.get('missed', '?')} missed, {stop.get('error_rows', '?')} error rows"))
    else:
        rows.append(("WARN", "Stop summary", "no stop line in the file (recording may have ended abruptly)"))
    if any("DEMO_DATA" in m for m in rec.messages):
        rows.append(("WARN", "Data origin", "SYNTHETIC DEMO DATA. These numbers come from a made-up model, "
                     "not from a real ski."))
    lvl = "BAD" if quality.level == "BAD" else "WARN"
    for issue in quality.issues:
        rows.append((lvl, "Note", issue)); extra += 1
    for n in notes:
        rows.append(("OK", "Session", n)); extra += 1
    for w in tl.warnings:
        rows.append(("OK", "Processing", w)); extra += 1
    extra += len(rec.warnings) + (1 if use_R is None else 0)
    rows.append(("OK", "Gyro bias", f"removed (sensor axes) [deg/s]: "
                 f"{np.round(tl.info['gyro_bias_sensor_dps'], 3).tolist()} · source: {tl.info['gyro_bias_source']}"
                 f" · low-pass {cutoff:.1f} Hz zero-phase"))
    if metrics.empty:
        rows.append(("WARN", "Turn detection", "no turns found. Lower the start/minimum-peak thresholds, check the "
                     "channel and mounting, or switch to manual events."))
        extra += 1

    # ---- turn labels + shared selection (see the selection callbacks above)
    tid = {int(r.event_id): f"{'L' if r.direction == 'left' else 'R' if r.direction == 'right' else ''}"
                            f"{int(r.event_id)}" for r in metrics.itertuples()}
    labels = [tid[int(i)] for i in metrics["event_id"]] if n_turns else []
    ss["_an_labels"] = labels
    ss["_an_bounds"] = [(float(a), float(b)) for a, b in zip(metrics["t_start_s"], metrics["t_end_s"])] if n_turns else []
    if ss.get("_an_turn_rec") != (label, sid):         # another recording: start at its first turn
        ss["_an_turn_rec"] = (label, sid)
        ss["an_turn"] = labels[0] if labels else None
    if labels and ss.get("an_turn") not in labels:
        ss["an_turn"] = ss.get("_an_last") if ss.get("_an_last") in labels else labels[0]
    if ss.pop("_an_saved", None):
        toast_ok("Saved to the session summary")

    # ---- header
    demo_file = any("DEMO_DATA" in m for m in rec.messages)
    if demo_file and not is_demo():     # demo-marked file under My data: badge (demo mode already showed it on top)
        synthetic_badge(force=True)
    page_header(label, f"Session {sid} · {quality.duration_s:.0f} s · {quality.measured_rate_hz:.0f} Hz · "
                f"{n_turns} turn{'' if n_turns == 1 else 's'} found", icon="monitoring",
                chips=[(quality.level, f"Quality: {quality.level} · {extra} note{'' if extra == 1 else 's'}"),
                       mount_chip])
    if not present():
        st.caption("Details of every check are in the Data quality tab.")

    save_clicked = False
    if not present():
        b1, b2, _ = st.columns([1, 1, 2])
        changed = _settings_changed(axis_options)
        with b1.popover("Settings · changed" if changed else "Settings · defaults", icon=":material/tune:",
                        width="stretch"):
            st.radio("Events", MODES, key="an_mode")
            st.caption("Filter and turn-detection sliders are at the top of the Overview tab.")
            st.markdown("**Advanced**")
            st.selectbox("Gyro bias source", ["auto", "header", "leadin", "none"], key="an_bias",
                         help="header = from the CALIBRATE done on the Arduino; leadin = average of the first "
                              "2 s if the ski was still; auto = header, else lead-in, else none.")
            st.selectbox("Channel", ["yaw", "roll", "pitch", "magnitude"], key="an_channel",
                         help="yaw = rotation about the ski's vertical axis (needs a correct mounting calibration).")
            st.radio("Axis mapping", axis_options, key="an_axis")
            st.checkbox("Overlay unfiltered rate", key="an_raw")
            st.checkbox("Show orientation estimate", key="an_orient")
            st.button("Reset to defaults", on_click=_reset_settings, args=(axis_options,))
        save_clicked = b2.button("Save to summary", type="primary", disabled=metrics.empty,
                                 icon=":material/save:", width="stretch")

    # ---- phone only: the sidebar list is hidden behind a button, so offer a compact picker in the page
    if up is None and files:
        with st.container(key="an_rec_main"):
            names_all = [p.name for p in files]
            ss["an_pick_main"] = choice.name if choice is not None else names_all[0]

            def _on_pick_main():
                st.session_state["selected_recording"] = st.session_state["an_pick_main"]
            st.selectbox("Recording", names_all, key="an_pick_main", on_change=_on_pick_main)

    # ---- number tiles
    def _sd(x):
        return f" · SD {float(np.std(x, ddof=1)):.2f}" if len(x) > 1 else ""
    nl = int((metrics["direction"] == "left").sum()) if n_turns else 0
    nr = int((metrics["direction"] == "right").sum()) if n_turns else 0
    dur = metrics["duration_s"].to_numpy(float) if n_turns else np.array([])
    pk = np.abs(metrics["peak_yaw_rate_dps"].to_numpy(float)) if n_turns else np.array([])
    number_tiles([
        ("Turns found", str(n_turns), f"{nl} L · {nr} R",
         "How many turns around the buoys the software counted in this run."),
        ("Mean turn duration (s)", fmt_time(dur.mean()) if n_turns else "—",
         ("SD " + f"{np.std(dur, ddof=1):.2f}") if len(dur) > 1 else None,
         "How long an average turn lasts, from the moment the ski starts rotating until it stops."),
        ("Mean peak yaw rate (°/s)", fmt_rate(pk.mean()) if n_turns else "—",
         ("SD " + fmt_rate(np.std(pk, ddof=1))) if len(pk) > 1 else None,
         "How fast the ski rotates at the sharpest moment of an average turn."),
        ("Recording length (s)", fmt_time(quality.duration_s),
         f"{quality.measured_rate_hz:.0f} Hz measured · {quality.n_rows:,} rows",
         "How long the recording is and how often the sensor was read."),
    ])

    tab_ov, tab_turns, tab_q, tab_notes = st.tabs(["Overview", f"Turns ({n_turns})",
                                                   "Data quality", "Session notes"])
    show_raw = bool(s["an_raw"])

    # ================= Overview
    with tab_ov:
        rejected = pd.DataFrame()
        if not present():
            with st.expander("Turn detection & filters · " + ("changed" if _panel_changed() else "defaults"),
                             expanded=_panel_changed(), icon=":material/tune:"):
                cf, cd = st.columns(2)
                with cf:
                    st.markdown("**Filters**")
                    st.slider("Low-pass cutoff [Hz]", 3.0, 30.0, step=0.5, key="an_cutoff",
                              help="Smooths the charts and metrics. Lower = smoother but peaks shrink. See 'filter "
                                   "sensitivity' on the Turns tab.")
                    st.slider("Detection smoothing [Hz]", 2.0, 30.0, step=0.5, key="an_smooth",
                              help="Turns are found on an extra-smoothed copy of the rate. A narrow spike gets lower "
                                   "and wider after smoothing; higher = less smoothing.")
                with cd:
                    st.markdown("**Turn detection**")
                    st.slider("Start threshold [deg/s]", 10, 300, step=5, key="an_start",
                              help="A turn must reach at least this rate.")
                    st.slider("Boundary threshold [deg/s]", 5, 150, step=5, key="an_end",
                              help="Turn edges are where the rate crosses this level.")
                    st.slider("Minimum peak rate [deg/s]", 20, 500, step=10, key="an_minpeak",
                              help="Rejects turns whose (smoothed) peak is lower.")
                    st.slider("Minimum duration [s]", 0.1, 3.0, step=0.05, key="an_mindur",
                              help="Rejects turns shorter than this.")
                    st.slider("Minimum total rotation [deg]", 0, 180, step=5, key="an_minnet",
                              help="Rejects turns that rotate the ski less than this.")
                    st.slider("Merge same-direction events closer than [s]", 0.0, 1.0, step=0.05, key="an_merge",
                              help="Two same-direction bursts closer than this count as one turn.")
                st.button("Reset detection & filters", on_click=_reset_panel)
            if not manual:
                cand = explain_candidates(tl, params)
                rejected = cand[(~cand["kept"]) & (cand["shown_peak_dps"] >= params.min_peak_dps)]
        section_title("Yaw rate (°/s)", None if present() else "Click a turn's marker (or its label below) to open it. "
                      "Drag to zoom, double-click to reset.")
        yfig = sp.add_rejected_bands(_rate_fig(tl, "yaw_rate_dps", "yaw_rate_raw_dps", "Yaw rate (°/s)", events, show_raw),
                                     rejected)
        sel_label = ss.get("an_turn")
        if n_turns and sel_label in labels:
            k = labels.index(sel_label)
            dirn = str(metrics["direction"].iloc[k])
            yfig.add_vrect(x0=float(metrics["t_start_s"].iloc[k]), x1=float(metrics["t_end_s"].iloc[k]),
                           fillcolor=TOKENS["right_sel"] if dirn == "right" else TOKENS["left_sel"],
                           opacity=1.0, line_width=0, layer="below")
        marker_curve = None
        if n_turns:       # one clickable marker per turn, at its sharpest moment
            xs, ys = [], []
            for r_ in metrics.itertuples():
                w_ = tl.df[(tl.df["t_s"] >= r_.t_start_s) & (tl.df["t_s"] <= r_.t_end_s)]
                if len(w_) and w_["yaw_rate_dps"].notna().any():
                    j = w_["yaw_rate_dps"].abs().idxmax()
                    xs.append(float(w_.loc[j, "t_s"])); ys.append(float(w_.loc[j, "yaw_rate_dps"]))
                else:
                    xs.append(float((r_.t_start_s + r_.t_end_s) / 2)); ys.append(0.0)
            cols_ = [TOKENS["left"] if d_ == "left" else TOKENS["right"] for d_ in metrics["direction"]]
            for tr in yfig.data:      # invisible markers on the line itself: only traces with markers can be clicked
                if tr.name != "unfiltered":
                    tr.update(mode="lines+markers", marker=dict(size=7, opacity=0),
                              selected=dict(marker=dict(opacity=0)), unselected=dict(marker=dict(opacity=0)),
                              hovertemplate="%{x:.2f} s · %{y:.0f} °/s<extra></extra>")
            marker_curve = len(yfig.data)
            yfig.add_trace(go.Scatter(x=xs, y=ys, mode="markers", name="turn", showlegend=False, text=labels,
                                      marker=dict(size=11, color=cols_, line=dict(width=2, color="#FFFFFF")),
                                      selected=dict(marker=dict(size=11, opacity=1)),
                                      unselected=dict(marker=dict(opacity=1)),
                                      hovertemplate="%{text}: %{y:.0f} °/s<extra></extra>"))
            yfig.update_layout(hovermode="closest", hoverdistance=30, clickmode="event+select")
        ss["_an_marker_curve"] = marker_curve
        show_fig(yfig, key=f"an_yaw_{ss.get('an_gen', 0)}", on_select=_pick_from_chart, selection_mode="points")
        if len(rejected):
            with st.container(border=True):
                st.markdown(f"**Not counted as turns ({len(rejected)})**")
                for r in rejected.itertuples():
                    st.markdown(f"- {r.t_start_s:.2f}–{r.t_end_s:.2f} s · peak {r.shown_peak_dps:.0f} °/s · "
                                + "; ".join(r.reasons) + "  \n  "
                                + f"_Try: {slider_hint(r.reasons)}._")
        if (not present() and not manual and channel == "yaw" and len(events) > 1
                and (np.diff(events["sign"].to_numpy()) == 0).any()):
            st.caption("Two turns in the same direction in a row — a turn between them may have been missed.")
        present_caption("Each shaded band is one turn around a buoy; the higher the peak, the faster the ski rotated.")
        st.caption("Shaded bands = detected turns (blue L = left / positive yaw, orange R = right / negative). Band edges are "
                   "where the rate crosses the boundary threshold: a software definition, not a biomechanical one. "
                   "Use zoom/pan; hover shows exact values.")
        if n_turns:
            section_title("Selected turn")
            st.pills("Turn", labels, key="an_turn", on_change=_bump_chart, label_visibility="collapsed")
            ss["_an_last"] = ss.get("an_turn") or ss.get("_an_last")
            _turn_detail(tl, events, metrics, ss.get("an_turn") or ss.get("_an_last") or labels[0], "ov")
        section_title("Total acceleration (g)")
        show_fig(sp.fig_signal(tl, "a_mag_g", "Total acceleration (g)", events))
        present_caption("How hard the ski is being pushed overall; spikes are rough water or hard edge changes.")
        section_title("More signals", None if present() else "One chart at a time.")
        opts = MORE if s["an_orient"] else MORE[:3]
        if ss.get("an_more") not in opts:      # e.g. Orientation was selected and then switched off
            ss["an_more"] = opts[0]
        more = st.segmented_control("More signals", opts, key="an_more", label_visibility="collapsed")
        if more == "Roll rate":
            section_title("Roll rate (°/s)")
            show_fig(_rate_fig(tl, "roll_rate_dps", "roll_rate_raw_dps", "Roll rate (°/s)", events, show_raw))
            present_caption("How fast the ski rolls onto its edge and back.")
        elif more == "Pitch rate":
            section_title("Pitch rate (°/s)")
            show_fig(_rate_fig(tl, "pitch_rate_dps", "pitch_rate_raw_dps", "Pitch rate (°/s)", events, show_raw))
            present_caption("How fast the tip of the ski moves up and down.")
        elif more == "Acceleration by axis":
            section_title("Acceleration by axis (g)")
            show_fig(sp.fig_accel_axes(tl, events))
            present_caption("Push along the ski (forward), sideways (left) and up, in units of gravity.")
        elif more == "Orientation estimate":
            calibrated = use_R is not None
            st.markdown("##### Roll and pitch estimate (°)" + ("" if calibrated else " — uncalibrated"))
            show_fig(sp.fig_orientation(tl, events, calibrated))
            present_caption("Where the ski is tilted, estimated from the sensors; treat it as a guide, not a measurement.")
            st.markdown("##### Yaw, relative (°) — drifts")
            show_fig(sp.fig_signal(tl, "yaw_rel_deg", "Yaw, relative (°) — drifts", events))
            present_caption("Heading change since the start; it slowly drifts, so only differences within a few "
                            "seconds mean anything.")
            st.caption("The orientation panel is an ESTIMATE: roll/pitch lean on the accelerometer only when the ski "
                       "is not accelerating hard, and yaw is a drifting integral.")
            if not MOUNT_PATH.exists() or not calibrated:
                st.caption("axes uncalibrated — no mounting file" if not MOUNT_PATH.exists()
                           else "axes uncalibrated — mounting calibration not applied")

    # ================= Turns
    with tab_turns:
        if metrics.empty:
            st.caption("No turns found. Lower the start/minimum-peak thresholds, check the channel and mounting, "
                       "or switch to manual events.")
        else:
            friendly = pd.DataFrame({
                "Turn": labels,
                "Direction": metrics["direction"].astype(str).str.capitalize().to_numpy(),
                "Start (s)": metrics["t_start_s"].to_numpy(float),
                "Duration (s)": metrics["duration_s"].to_numpy(float),
                "Peak yaw rate (°/s)": np.abs(metrics["peak_yaw_rate_dps"].to_numpy(float)),
                "Rotation (°)": np.abs(metrics["net_yaw_deg"].to_numpy(float)),
            })
            section_title("All turns", None if present() else "Click a row to open that turn below and highlight it "
                          "on the Overview chart.")
            allcols = st.toggle("Show all metrics", value=False, key="an_allmetrics")
            tkey = "an_tbl_all" if allcols else "an_tbl"
            if allcols:
                st.dataframe(metrics.round(3), hide_index=True, width="stretch", key=tkey, selection_mode="single-row",
                             on_select=lambda k=tkey: _pick_from_table(k))
            else:
                st.dataframe(friendly, hide_index=True, width="stretch", key=tkey, selection_mode="single-row",
                             on_select=lambda k=tkey: _pick_from_table(k), column_config={
                    "Start (s)": st.column_config.NumberColumn(format="%.2f"),
                    "Duration (s)": st.column_config.NumberColumn(format="%.2f"),
                    "Peak yaw rate (°/s)": st.column_config.NumberColumn(format="%.0f"),
                    "Rotation (°)": st.column_config.NumberColumn(format="%.0f")})
            present_caption("One row per turn: when it started, how long it took, how fast the ski rotated and "
                            "through how many degrees.")
            if not present():
                st.download_button("Download these metrics (CSV)", metrics.to_csv(index=False).encode(),
                                   file_name=f"{Path(label).stem}_turn_metrics.csv", mime="text/csv",
                                   icon=":material/download:")
            frac = sc.rotation_energy_fraction(tl, events, "yaw")
            if np.isfinite(frac):
                st.caption(f"Share of rotation energy about the ski's vertical axis inside the events: {frac:.2f}. "
                           "If this is very low (< 0.25) the 'vertical' axis may not be vertical: recheck the mounting.")

            cur_label = ss.get("an_turn") or ss.get("_an_last") or labels[0]
            section_title("Inspect one turn", f"Selected: {cur_label}. Change it with the table, the pills on the "
                          "Overview tab, or the arrows.")
            with st.container(border=True):
                e_sel, m_sel = _turn_detail(tl, events, metrics, cur_label, "tn")
            with st.expander("All signals for this turn (rates, angular acceleration, acceleration)"):
                show_fig(sp.fig_event_zoom(tl, e_sel, float(ss.get("an_ctx", 1.0)), is_dark()), key="an_zoom_all")
            row = metrics[metrics["event_id"] == m_sel["event_id"]].T
            row.columns = ["value"]
            row["value"] = row["value"].map(lambda v: f"{v:.4g}" if isinstance(v, (int, float, np.floating, np.integer))
                                            and not isinstance(v, bool) else str(v))
            with st.expander("All metrics for this turn"):
                show_df(row)

            section_title("Turn-to-turn consistency")
            cons = sc.consistency_summary(metrics)
            if len(cons):
                show_df(cons.round(2), hide_index=True)
                st.caption("SD = sample standard deviation; CV = SD ÷ |mean|. Signed metrics are compared by "
                           "magnitude. With 5–10 turns, an SD or CV is itself uncertain: treat small differences as noise.")

            section_title("Rate profiles on a common time axis", "The selected turn is drawn thick.")
            chans = ["yaw", "roll", "pitch", "magnitude"]
            pch = st.selectbox("Profile of", chans, index=chans.index(channel))
            phase, profs = sc.normalized_profiles(tl, events, pch)
            pfig = sp.fig_profiles(phase, profs, events["event_id"].tolist(), is_dark(), pch)
            want = f"turn {int(m_sel['event_id'])}"
            for tr in pfig.data:
                if tr.name == want:
                    tr.line = dict(color=TOKENS["left"] if str(m_sel["direction"]) == "left" else TOKENS["right"], width=3.5)
                    tr.opacity = 1.0
            show_fig(pfig, key="an_profiles")
            present_caption("All turns laid on top of each other: similar shapes mean similar, repeatable turns.")
            sim = sc.profile_similarity(profs)
            if len(sim):
                sim.insert(0, "event_id", events["event_id"].to_numpy())
                with st.expander("How similar is each turn's profile to the others?"):
                    show_df(sim.round(3), hide_index=True)
                    st.caption("Pearson r of one turn's profile against the mean of all the OTHER turns "
                               "(1 = same shape) and the RMS difference in deg/s.")

            with st.expander("How much does the low-pass cutoff change the peaks and timing?"):
                if st.button("Compute filter sensitivity"):
                    st.session_state["sens"] = sc.filter_sensitivity(df, meta_session, cfg, events, params)
                sens = st.session_state.get("sens")
                if sens is not None and len(sens):
                    show_fig(sp.fig_filter_sensitivity(sens, is_dark()))
                    piv = sens.pivot(index="event_id", columns="cutoff_hz", values="peak_rate_dps").abs().round(1)
                    st.write("|Peak rate| [deg/s] by cutoff (columns, Hz) — sharper peaks lose more:")
                    show_df(piv)
                    piv2 = sens.pivot(index="event_id", columns="cutoff_hz", values="t_peak_s").round(3)
                    st.write("Time of the peak within the event [s] — zero-phase filtering keeps timing nearly fixed:")
                    show_df(piv2)

    # ================= Data quality
    with tab_q:
        quality_list(rows)
        present_caption("Each line is one automatic check on the recording; green is fine, amber deserves a look.")
        section_title("Timing and raw data inspector", "Row-to-row timing and the raw sensor values exactly as logged.")
        show_fig(sp.fig_timing(df, quality.nominal_rate_hz, is_dark()))
        show_fig(sp.fig_raw_inspector(df, is_dark()))
        flagged = df[df["flags"].fillna(0).astype(int) != 0] if "flags" in df else pd.DataFrame()
        if len(flagged):
            st.write("Rows with a flag set (flags: 1 IMU read failed, 2 mag invalid, 4 accel clipped, "
                     "8 gyro clipped, 16 late sample):")
            show_df(flagged.head(200))

    # ================= Session notes
    vals, meta = {}, ({} if up is not None else sc.load_session_meta(path_for_meta))
    with tab_notes:
        if manual:
            st.markdown("**Manual events.** Add one row per turn: start and end time in seconds (read them off the "
                        "graph or from video). Rows are saved per recording.")
            if not present():
                if st.button("Fill the table with the automatically detected events (then edit)"):
                    auto_cache = sc.detect_turns(tl, params)
                    ss["ann_override"] = pd.DataFrame({"start_s": auto_cache["t_start_s"].round(3),
                                                       "end_s": auto_cache["t_end_s"].round(3), "label": ""})
                    ss.pop(ann_key, None)
                    st.rerun()
                edited = st.data_editor(ann, num_rows="dynamic", key=ann_key)

                def _save_ann(df_to_save, key=ann_key):
                    # callback: runs before the editor is drawn, so its saved edit state can be cleared
                    sc.save_annotations(ROOT, path_for_meta, df_to_save)
                    st.session_state.pop("ann_override", None)
                    st.session_state.pop(key, None)
                    st.session_state["_ann_saved"] = True

                st.button("Save annotations", on_click=_save_ann, args=(edited,))
                if ss.pop("_ann_saved", False):
                    st.success("Saved.")
            else:
                show_df(ann)
        if present():
            shown = {k: v for k, v in meta.items() if k in sc.META_FIELDS and str(v) != ""}
            st.caption("Notes for this session: " + ("; ".join(f"{k}: {v}" for k, v in shown.items()) or "none"))
        else:
            section_title("Session notes", "Typed in by you; saved next to the recording.")
            with st.form("meta_form"):
                cols = st.columns(3)
                labels = {"date": "Date (YYYY-MM-DD)", "skier": "Skier", "rope_length_m": "Rope length [m]",
                          "boat_speed_kph": "Boat speed [km/h]", "conditions": "Water/weather conditions",
                          "technique_focus": "Technique focus", "equipment_setup": "Equipment setup",
                          "sensor_mount_notes": "Sensor mounting notes", "notes": "Other notes"}
                for i, k in enumerate(sc.META_FIELDS):
                    vals[k] = cols[i % 3].text_input(labels[k], str(meta.get(k, "")))
                submitted = st.form_submit_button("Save notes", icon=":material/save:")
            if submitted and up is None:
                meta.update(vals)
                sc.save_session_meta(path_for_meta, meta)
                toast_ok("Notes saved next to the recording")
            st.caption("These fields are typed in by you. The IMU cannot measure speed, rope length or conditions, "
                       "but they strongly affect comparisons (Compare page).")

    # ---- Save to summary: ask first (a dialog), because it appends rows to the shared summary files
    @st.dialog("Save this analysis to the summary?")
    def _confirm_summary():
        st.write(f"**{label}** · session {sid} · **{n_turns} turns** · quality {quality.level}.")
        st.write("This adds one row to `session_summary.csv` and one row per turn to `turns_all.csv` in "
                 f"`{ROOT / 'summary'}`, with the settings used so the result can be reproduced. "
                 "Notes you saved in the Session notes tab are included.")
        if _panel_changed() or _settings_changed(axis_options):
            st.warning("Some settings are not at their defaults. Comparisons are only fair between sessions "
                       "analysed with the same settings.")
        c1, c2 = st.columns(2)
        if c1.button("Save", type="primary", width="stretch"):
            m2 = dict(meta)
            if not m2.get("date"):
                m2["date"] = datetime.fromtimestamp(Path(path_for_meta).stat().st_mtime).strftime("%Y-%m-%d") \
                    if Path(path_for_meta).exists() else ""
            sc.save_analysis_summary(ROOT, path_for_meta, sid, metrics, quality, m2, cfg, params, tl,
                                     sc.mounting_id(use_R))
            ss["_an_saved"] = True
            st.rerun()
        if c2.button("Cancel", width="stretch"):
            st.rerun()

    if save_clicked:
        _confirm_summary()


page_analyze()
