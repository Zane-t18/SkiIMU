"""3D motion page: the ski's full 3D orientation rebuilt from the same processed data as Analyze.

An ESTIMATE. Orientation is good for seconds up to about a minute; heading is relative and drifts slowly;
position is rough and only meaningful inside one turn. All maths lives in motion3d.py (no ski_core change).
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import motion3d as m3
import ski_core as sc
import ski_plots as sp
from ui_common import (HERE, TOKENS, add_turn_bands, apply_template, cached_recording, data_root, fmt_angle,
                       is_demo, list_recordings, mount_path, number_tiles, present, present_caption, show_df,
                       show_fig)

ROOT = data_root()
MOUNT_PATH = mount_path()
MAX_FRAMES = 300          # animation frames (also limited to 25 per second of recording)
MAX_FPS = 25.0
SKI_L, SKI_W, SKI_T = 1.7, 0.17, 0.03          # metres (half-length 0.85 inside a reference circle of radius 1)
BLUE, ORANGE, GREY, GREY_LT = TOKENS["left"], "#E8741A", "#6B7686", "#9AA3B0"


def _analyze_defaults() -> dict:
    """DEFAULTS dict of views/analyze.py, read without importing that page (importing would draw it)."""
    tree = ast.parse((HERE / "views" / "analyze.py").read_text(encoding="utf-8"))
    for n in tree.body:
        if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "DEFAULTS" for t in n.targets):
            return ast.literal_eval(n.value)
    raise RuntimeError("DEFAULTS not found in views/analyze.py")


def _setting(k, defaults):
    """The Analyze setting if the user has it in session state (or its saved copy), else Analyze's default."""
    ss = st.session_state
    if k in ss:
        return ss[k]
    return ss.get("_keep_" + k, defaults[k])


# ------------------------------------------------------------------ 3D figure
def _ski_mesh(n: int = 26):
    """A ski-shaped body in the ski frame: rounded tail, tapered rounded nose with a little tip rocker, thin.
    Returns (vertices (4n x 3), (i, j, k) triangle index lists, face colours). Top deck blue, nose patch orange."""
    u = np.linspace(0, 1, n)
    x = (u - 0.5) * SKI_L
    hw = SKI_W / 2
    w = hw * np.sqrt(np.clip(1 - np.abs(2 * u - 1) ** 6, 0, 1)) * (1 - 0.45 * np.clip((u - 0.55) / 0.45, 0, 1) ** 2)
    zr = 0.10 * np.clip((u - 0.78) / 0.22, 0, 1) ** 2 + 0.02 * np.clip((0.12 - u) / 0.12, 0, 1) ** 2
    t = SKI_T / 2
    V = np.vstack([np.c_[x, w, zr + t], np.c_[x, -w, zr + t], np.c_[x, w, zr - t], np.c_[x, -w, zr - t]])
    tl, tr, bl, br = (lambda i: i), (lambda i: n + i), (lambda i: 2 * n + i), (lambda i: 3 * n + i)
    tri, col = [], []
    for i in range(n - 1):
        c = ORANGE if u[i] >= 0.88 else BLUE
        tri += [(tl(i), tr(i), tr(i + 1)), (tl(i), tr(i + 1), tl(i + 1))]; col += [c, c]
        tri += [(bl(i), br(i + 1), br(i)), (bl(i), bl(i + 1), br(i + 1))]; col += [GREY_LT, GREY_LT]
        tri += [(tl(i), bl(i), bl(i + 1)), (tl(i), bl(i + 1), tl(i + 1))]; col += [GREY, GREY]
        tri += [(tr(i), tr(i + 1), br(i + 1)), (tr(i), br(i + 1), br(i))]; col += [GREY, GREY]
    i_, j_, k_ = zip(*tri)
    return V, (list(i_), list(j_), list(k_)), col


def _water_disc(z=-0.08, r=1.0, n=72):
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    x = np.r_[0, r * np.cos(a)]; y = np.r_[0, r * np.sin(a)]
    i = [0] * n; j = list(range(1, n + 1)); k = list(range(2, n + 1)) + [1]
    return go.Mesh3d(x=x, y=y, z=np.full(n + 1, z), i=i, j=j, k=k, color="#7FA8E0", opacity=0.16, hoverinfo="skip",
                     showlegend=False, name="water plane", flatshading=True, lighting=dict(ambient=1, diffuse=0))


def build_3d_figure(motion: pd.DataFrame, t0: float, t1: float):
    """Plotly figure: the ski at the centre of a translucent water plane, with the path of its nose direction on
    a unit sphere (a smooth line coloured by time), and Plotly frames (play/pause + time slider).
    Returns (fig, n_frames)."""
    w = motion[(motion["t_s"] >= t0) & (motion["t_s"] <= t1) & motion["valid"]].reset_index(drop=True)
    if len(w) < 3:
        return None, 0
    fs = 1.0 / float(np.median(np.diff(w["t_s"])))
    stride = int(max(np.ceil(fs / MAX_FPS), np.ceil(len(w) / MAX_FRAMES), 1))
    R = m3.rotation_matrices(w[["qw", "qx", "qy", "qz"]].to_numpy(float))
    nose = R[:, :, 0]                                  # world direction of the ski's nose = first column
    tt = w["t_s"].to_numpy(float)
    V, (fi_, fj_, fk_), fcol = _ski_mesh()
    idx = np.arange(0, len(w), stride)
    if idx[-1] != len(w) - 1:
        idx = np.append(idx, len(w) - 1)

    def pose(j):
        return V @ R[j].T

    b0 = pose(idx[0])
    ski = go.Mesh3d(x=b0[:, 0], y=b0[:, 1], z=b0[:, 2], i=fi_, j=fj_, k=fk_, facecolor=fcol, flatshading=True,
                    lighting=dict(ambient=0.75, diffuse=0.45, specular=0.1), name="ski", hoverinfo="skip",
                    showlegend=False)
    ray = go.Scatter3d(x=[0, nose[idx[0], 0]], y=[0, nose[idx[0], 1]], z=[0, nose[idx[0], 2]], mode="lines",
                       line=dict(color=ORANGE, width=4), hoverinfo="skip", showlegend=False, name="nose direction")
    dot = go.Scatter3d(x=[nose[idx[0], 0]], y=[nose[idx[0], 1]], z=[nose[idx[0], 2]], mode="markers",
                       marker=dict(size=7, color=ORANGE, line=dict(color="#FFFFFF", width=1)), hoverinfo="skip",
                       showlegend=False, name="now")
    ps = int(max(1, len(w) // 800))                     # path on the sphere: at most ~800 points
    path = go.Scatter3d(x=nose[::ps, 0], y=nose[::ps, 1], z=nose[::ps, 2], mode="lines",
                        line=dict(color=tt[::ps], colorscale="Viridis", width=6),
                        hovertemplate="t=%{marker.color:.1f}s<extra></extra>", showlegend=False,
                        name="where the ski points")
    a = np.linspace(0, 2 * np.pi, 97)
    horizon = go.Scatter3d(x=np.cos(a), y=np.sin(a), z=np.zeros_like(a), mode="lines", hoverinfo="skip",
                           line=dict(color="#B7C0CC", width=2), showlegend=False, name="horizon")
    axes = go.Scatter3d(x=[0, 1.12, None, 0, 0, None, 0, 0], y=[0, 0, None, 0, 1.12, None, 0, 0],
                        z=[0, 0, None, 0, 0, None, 0, 1.12], mode="lines", hoverinfo="skip", showlegend=False,
                        line=dict(color="#8A94A3", width=2), name="world axes")
    labels = go.Scatter3d(x=[1.28, 0, 0], y=[0, 1.25, 0], z=[0, 0, 1.25], mode="text", hoverinfo="skip",
                          text=["start heading", "left", "up"], textfont=dict(size=12, color=TOKENS["text2"]),
                          showlegend=False, name="axis labels")
    fig = go.Figure([_water_disc(), horizon, axes, labels, path, ski, ray, dot])
    dyn = [5, 6, 7]
    frames, steps = [], []
    for fi, ji in enumerate(idx):
        b = pose(ji)
        frames.append(go.Frame(name=str(fi), traces=dyn, data=[
            go.Mesh3d(x=b[:, 0], y=b[:, 1], z=b[:, 2]),
            go.Scatter3d(x=[0, nose[ji, 0]], y=[0, nose[ji, 1]], z=[0, nose[ji, 2]]),
            go.Scatter3d(x=[nose[ji, 0]], y=[nose[ji, 1]], z=[nose[ji, 2]])]))
        steps.append(dict(method="animate", label=f"{tt[ji] - tt[0]:.2f}",
                          args=[[str(fi)], dict(mode="immediate", frame=dict(duration=0, redraw=True),
                                                transition=dict(duration=0))]))
    dt_ms = float(stride / fs * 1000.0)                 # real-time playback
    fig.frames = frames
    ax = dict(range=[-1.05, 1.05], showticklabels=False, title="", showgrid=False, zeroline=False,
              showbackground=False, showspikes=False, visible=False)
    btn = dict(bgcolor=BLUE, bordercolor=BLUE, font=dict(color="#FFFFFF", size=17))
    fig.update_layout(
        height=520, margin=dict(l=0, r=0, t=0, b=112), paper_bgcolor=TOKENS["surface"], showlegend=False,
        scene=dict(xaxis=ax, yaxis=ax, zaxis=dict(ax, range=[-0.6, 0.6]), aspectmode="manual",
                   aspectratio=dict(x=1, y=1, z=0.57), bgcolor=TOKENS["surface"],
                   camera=dict(eye=dict(x=-0.62, y=-0.62, z=0.3), center=dict(x=0, y=0, z=-0.02))),
        updatemenus=[dict(type="buttons", direction="left", x=0.0, y=-0.01, xanchor="left", yanchor="top",
                          pad=dict(t=6, r=8, b=6, l=2), showactive=False, **btn, buttons=[
                              dict(label="  ▶  Play  ", method="animate",
                                   args=[None, dict(frame=dict(duration=dt_ms, redraw=True), fromcurrent=True,
                                                    transition=dict(duration=0))]),
                              dict(label="  ❚❚  Pause  ", method="animate",
                                   args=[[None], dict(mode="immediate", frame=dict(duration=0, redraw=False),
                                                      transition=dict(duration=0))])])],
        sliders=[dict(active=0, steps=steps, x=0.0, y=-0.115, len=1.0, xanchor="left", yanchor="top",
                      pad=dict(t=0, b=0, l=4, r=28), ticklen=0, tickwidth=0, tickcolor="rgba(0,0,0,0)",
                      minorticklen=0, bgcolor="#D5DAE2", activebgcolor=BLUE, bordercolor="#D5DAE2",
                      currentvalue=dict(prefix="t = ", suffix=" s", xanchor="right", offset=0,
                                        font=dict(size=15, color=TOKENS["text"], family="IBM Plex Mono, monospace")),
                      font=dict(size=1, color="rgba(0,0,0,0)"))])
    return fig, len(idx)


# ------------------------------------------------------------------ 2D charts
def _lines(motion, specs, y_title, events, height=300, window=None):
    fig = go.Figure()
    for col, name, color, dash in specs:
        y = col(motion) if callable(col) else motion[col]
        fig.add_trace(go.Scatter(x=motion["t_s"], y=y, name=name, mode="lines",
                                 line=dict(color=color, width=1.5, dash=dash), hovertemplate="%{y:.3g}"))
    apply_template(fig, height=height, y_title=y_title)
    if len(specs) > 1:
        sp._legend_below(fig)
    add_turn_bands(fig, events)
    if window is not None:
        fig.update_xaxes(range=list(window))
    return fig


def _cum_yaw(motion):
    """Running integral of the ski-frame yaw rate (deg), 0 at the start."""
    t = motion["t_s"].to_numpy(float)
    r = np.nan_to_num(motion["yaw_rate_body_dps"].to_numpy(float))
    out = np.concatenate([[0.0], np.cumsum(0.5 * (r[1:] + r[:-1]) * np.diff(t))])
    return pd.Series(np.where(motion["valid"], out, np.nan), index=motion.index)


def _path_figs(path):
    T = TOKENS
    c = dict(color=path["t_s"], colorscale="Viridis", size=5, showscale=False)
    top = go.Figure(go.Scatter(x=path["x_m"], y=path["y_m"], mode="lines+markers", marker=c,
                               line=dict(color="#9AA3B0", width=1), hovertemplate="x %{x:.2f} m, y %{y:.2f} m<extra></extra>"))
    side = go.Figure(go.Scatter(x=path["x_m"], y=path["z_m"], mode="lines+markers", marker=c,
                                line=dict(color="#9AA3B0", width=1), hovertemplate="x %{x:.2f} m, z %{y:.2f} m<extra></extra>"))
    for f, xt, yt in ((top, "x along the start heading (m)", "y, to the left (m)"),
                      (side, "x along the start heading (m)", "z, up (m)")):
        f.add_trace(go.Scatter(x=[0], y=[0], mode="markers", marker=dict(size=10, color=T["ok"], symbol="diamond"),
                               name="start", hoverinfo="skip"))
        apply_template(f, height=300, y_title=yt, x_title=xt)
        f.update_layout(showlegend=False, hovermode="closest", margin=dict(l=64, r=16, t=10, b=60))
    top.update_yaxes(scaleanchor="x", scaleratio=1)
    return top, side


# ------------------------------------------------------------------ small HTML pieces
def _chip(level: str, text: str) -> str:
    dot, bg, fg = {"OK": (TOKENS["ok"], "#E6F4EC", TOKENS["ok"]),
                   "WARN": (TOKENS["warn"], TOKENS["warn_bg"], TOKENS["warn_text"]),
                   "INFO": (TOKENS["left"], TOKENS["left_band"], "#123F82")}[level]
    t = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return (f'<span class="ski-chip" style="background:{bg};color:{fg};border-color:{dot}">'
            f'<span class="ski-dot" style="background:{dot}"></span>{t}</span>')


def _card(title: str, rows, note: str | None = None) -> str:
    """The 'turn card': a title and label/value rows (monospace numbers)."""
    r = "".join(f'<div style="display:flex;justify-content:space-between;gap:12px;padding:9px 0;'
                f'border-bottom:1px solid {TOKENS["grid"]}"><span style="color:{TOKENS["muted"]};font-size:14px">{k}</span>'
                f'<span style="font-family:\'IBM Plex Mono\',monospace;font-weight:600;font-size:16px;'
                f'text-align:right">{v}</span></div>' for k, v in rows)
    n = f'<div style="color:{TOKENS["muted"]};font-size:13px;margin-top:10px">{note}</div>' if note else ""
    return (f'<div style="background:{TOKENS["surface"]};border:1px solid {TOKENS["border"]};border-radius:10px;'
            f'padding:14px 16px"><div style="font-weight:700;font-size:17px;margin-bottom:2px">{title}</div>{r}{n}</div>')


def _f(x, dp=0, sign=False):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return "—"
    if np.isnan(x):
        return "—"
    return f"{x:+,.{dp}f}" if sign else f"{x:,.{dp}f}"


# ------------------------------------------------------------------ page
@st.cache_data(show_spinner=False)
def _demo_mounting(path: str, mtime: float):
    """Mounting rotation worked out on the fly from the SYNTHETIC demo calibration recording (nothing is saved)."""
    rec = sc.load_recording(path)
    df, _sid, _ = sc.select_session(rec)
    r = sc.estimate_mounting_two_pose(df, 100.0)
    return r.R.tolist() if r.ok else None


def _truth_for(path_for_meta: Path, rec) -> list | None:
    """Truth turns of a SYNTHETIC demo recording (the *_truth.json written next to it), else None."""
    if path_for_meta is None or not any("DEMO_DATA" in m for m in rec.messages):
        return None
    f = Path(path_for_meta).with_name(Path(path_for_meta).stem + "_truth.json")
    try:
        return json.loads(f.read_text())["turns"] if f.exists() else None
    except (OSError, ValueError, KeyError):
        return None


def page_motion3d():
    ss = st.session_state
    D = _analyze_defaults()
    st.subheader("3D motion")
    st.caption("How the ski tilts and points in 3D — an estimate from the gyro and accelerometer")

    # ---- recording (same as Analyze)
    R, minfo = sc.load_mounting(MOUNT_PATH)
    files = list_recordings(ROOT)
    up = ss.get("uploaded_csv")
    path_for_meta, label, rec = None, None, None
    c_rec, c_win = st.columns([3, 2])
    if up is None:
        if not files:
            st.info(f"No .csv recordings found in {ROOT}/raw. Record one, or switch the sidebar to the "
                    "SYNTHETIC demo data.")
            return
        names = [p.name for p in files]
        want = ss.get("selected_recording")
        cur = want if want in names else names[0]
        with c_rec:
            pick = st.selectbox("Recording", names, index=names.index(cur), key="m3d_rec")
        ss["selected_recording"] = pick
        path_for_meta = next(p for p in files if p.name == pick)
        label = pick
    else:
        label, path_for_meta = up[0], Path(up[0])
        with c_rec:
            st.markdown(f"**Recording:** {label}")
    try:
        if up is not None:
            rec = sc.parse_recording_text(up[1], up[0])
            if rec.df.empty:
                raise sc.RecordingError("No data rows found in the uploaded file.")
        else:
            rec = cached_recording(str(path_for_meta), path_for_meta.stat().st_mtime)
    except sc.RecordingError as e:
        st.error(f"Could not read this file: {e}")
        return
    sid_sel = None
    if len(rec.session_ids) > 1:
        sid_sel = st.selectbox("This file contains several sessions - choose one", rec.session_ids, key="m3d_sid")

    # ---- same processing and detection settings as Analyze
    axis = _setting("an_axis", D)
    use_R = R if (R is not None and (not axis or str(axis).startswith("Saved"))) else None
    demo_mount = False
    if R is None and is_demo():
        dm = ROOT / "DEMO_mount_cal.csv"
        if dm.exists():
            Rd = _demo_mounting(str(dm), dm.stat().st_mtime)
            if Rd is not None:
                use_R, demo_mount = np.array(Rd), True
    cfg = sc.ProcessingConfig(lowpass_hz=_setting("an_cutoff", D), detect_smooth_hz=float(_setting("an_smooth", D)),
                              bias_source=_setting("an_bias", D), mounting=None if use_R is None else use_R.tolist())
    params = sc.DetectionParams(channel=_setting("an_channel", D), start_dps=float(_setting("an_start", D)),
                                end_dps=float(_setting("an_end", D)), min_peak_dps=float(_setting("an_minpeak", D)),
                                min_duration_s=float(_setting("an_mindur", D)), merge_gap_s=float(_setting("an_merge", D)),
                                min_net_deg=float(_setting("an_minnet", D)))
    manual = not str(_setting("an_mode", D)).startswith("Automatic")
    try:
        df, sid, _notes = sc.select_session(rec, sid_sel)
        tl = sc.process_session(df, rec.sessions.get(sid, {}), cfg)
    except sc.RecordingError as e:
        st.error(f"Cannot analyze this recording: {e}")
        return
    if manual:
        ann = sc.load_annotations(ROOT, path_for_meta) if up is None else pd.DataFrame(columns=["start_s", "end_s", "label"])
        ann = ann.dropna(subset=["start_s", "end_s"]) if len(ann) else ann
        events = sc.sign_manual_events(tl, sc.manual_events_to_table(ann), params.channel)
    else:
        events = sc.detect_turns(tl, params)
    motion = m3.motion_from_timeline(tl)

    # ---- chips (one row)
    chips = []
    if is_demo() or any("DEMO_DATA" in m for m in rec.messages):
        chips.append(_chip("WARN", "SYNTHETIC — demo data, not measured"))
    if demo_mount:
        chips.append(_chip("OK", "Mounting: from DEMO_mount_cal.csv (SYNTHETIC)"))
    elif use_R is None:
        chips.append(_chip("WARN", "Mounting: axes uncalibrated (Calibrate page)"))
    else:
        chips.append(_chip("OK", "Mounting: calibrated"))
    chips.append(_chip("INFO", "Estimate"))
    st.markdown("".join(chips), unsafe_allow_html=True)
    if use_R is None and not demo_mount:
        st.caption("Angles are only right if the board sits with its X axis forward, Y to the skier's left and Z up.")
    if manual:
        st.caption("Manual-events mode: using the SAVED hand-marked turns (unsaved edits on Analyze are not seen here).")

    # ---- window selector
    tid = {}
    for r in events.itertuples():
        tag = "L" if r.direction == "left" else "R" if r.direction == "right" else ""
        tid[f"{tag}{int(r.event_id)}"] = r
    t_all = (float(motion["t_s"].iloc[0]), float(motion["t_s"].iloc[-1]))
    opts = ["Whole recording"] + list(tid)
    if ss.get("m3d_win") not in opts:
        ss["m3d_win"] = opts[0]
    with c_win:
        win_choice = st.selectbox("Window", opts, key="m3d_win",
                                  help="Whole recording, or one detected turn (same turn numbers as on Analyze).")
    sel = tid.get(win_choice)
    if sel is not None:
        ctx = 0.75
        w0, w1 = max(t_all[0], float(sel.t_start_s) - ctx), min(t_all[1], float(sel.t_end_s) + ctx)
    else:
        w0, w1 = t_all
    xrange = (w0, w1) if sel is not None else None

    if not present():
        with st.expander("How to read this page"):
            st.markdown(
                "- The ski's tilt and heading are rebuilt from the **gyroscopes**; the accelerometer only keeps "
                "\"which way is up\" from drifting.\n"
                "- A ski on edge turns about the **world vertical**, which the ski-frame yaw rate only partly sees, "
                "so the page compares the two (*heading change* vs *yaw-only*).\n"
                "- **Limits:** orientation is good for seconds up to about a minute; heading is relative to the start "
                "and drifts slowly (no compass is used); the position sketch is rough and only meaningful inside one "
                "turn. Everything here is an estimate, not a measurement.\n"
                "- 3D view: the ski sits at the centre of a water plane; the coloured line is where its nose pointed "
                "(dark = early). x = nose direction at the START, z = up. Orientation only, the board does not move.")

    table = m3.turn_table(motion, events)
    truth = _truth_for(path_for_meta if up is None else None, rec)
    if len(table):
        number_tiles([
            ("Turns", str(len(table)), None, "How many turns the detector found with the Analyze settings."),
            ("Mean heading change (°)", fmt_angle(table["heading_change_deg"].abs().mean()), None,
             "How far the ski really turned about the vertical, on average."),
            ("Yaw-only would say (°)", fmt_angle(table["yaw_integral_deg"].abs().mean()), None,
             "What the ski-frame yaw rate alone adds up to; smaller when the ski is on edge."),
            ("Mean peak edge (°)", fmt_angle(table["peak_edge_deg"].abs().mean()), None,
             "How far the ski is rolled onto its edge at the deepest point of a turn."),
        ])

    # ---- main area: 3D view | turn card
    left, right = st.columns([3, 1.4], gap="medium")
    with left:
        fig3d, nfr = build_3d_figure(motion, w0, w1)
        if fig3d is None:
            st.warning("Not enough valid data in this window for a 3D view.")
        else:
            show_fig(fig3d)
            st.caption("Drag to rotate. Line = where the nose pointed (dark = early).")
            present_caption("Press Play to watch the ski tip onto its edge and swing round.")
    with right:
        if len(table) == 0:
            st.caption("No turns found with the Analyze settings.")
        elif sel is not None and (table["event_id"] == int(sel.event_id)).any():
            row = table[table["event_id"] == int(sel.event_id)].iloc[0]
            hc, yi = float(row["heading_change_deg"]), float(row["yaw_integral_deg"])
            pct = abs(row["difference_deg"]) / abs(hc) * 100 if abs(hc) > 1e-9 else float("nan")
            st.markdown(_card(f"Turn {win_choice}", [
                ("Heading change (°)", _f(hc, 0, True)), ("Yaw-only would say (°)", _f(yi, 0, True)),
                ("Difference (°)", _f(row["difference_deg"], 0, True)), ("Difference (%)", _f(pct, 0)),
                ("Peak edge angle (°)", _f(row["peak_edge_deg"], 0, True)),
                ("Peak heading rate (°/s)", _f(row["peak_heading_rate_dps"], 0, True)),
                ("Duration (s)", _f(row["t_end_s"] - row["t_start_s"], 2))],
                "Detected window only; context either side is shown in the 3D view."), unsafe_allow_html=True)
        else:
            hcm, yim = table["heading_change_deg"].abs().mean(), table["yaw_integral_deg"].abs().mean()
            st.markdown(_card("Whole recording", [
                ("Recording length (s)", _f(t_all[1] - t_all[0], 1)), ("Turns found", str(len(table))),
                ("Mean heading change (°)", _f(hcm)), ("Mean yaw-only (°)", _f(yim)),
                ("Mean difference (%)", _f((hcm - yim) / hcm * 100 if hcm > 1e-9 else float("nan"))),
                ("Mean peak edge (°)", _f(table["peak_edge_deg"].abs().mean())),
                ("Mean turn duration (s)", _f((table["t_end_s"] - table["t_start_s"]).mean(), 2))],
                "Pick a turn under Window to see one turn here."), unsafe_allow_html=True)

    # ---- charts in tabs
    tabs = st.tabs(["Yaw vs heading rate", "Heading", "Edge angle"])
    with tabs[0]:
        show_fig(_lines(motion, [("yaw_rate_body_dps", "ski-frame yaw rate", TOKENS["right"], None),
                                 ("heading_rate_dps", "world heading rate", TOKENS["signal"], None),
                                 ("pitch_rate_body_dps", "ski-frame pitch rate", TOKENS["left"], "dot")],
                        "rate (°/s)", events, window=xrange))
        st.caption("On edge, the true heading rate (black) is taller than the yaw rate turn detection uses (orange).")
        present_caption("The black line is how fast the ski really swings round; the orange line is what the "
                        "ski-frame yaw sensor sees. They differ most when the ski is tipped on edge.")
    with tabs[1]:
        show_fig(_lines(motion, [("heading_deg", "world heading (this page)", TOKENS["signal"], None),
                                 (lambda m: tl.df["yaw_rel_deg"].reindex(m.index), "Analyze yaw_rel estimate", TOKENS["left"], "dot"),
                                 (_cum_yaw, "integral of ski-frame yaw rate", TOKENS["right"], "dash")],
                        "heading (°), 0 = start", events, window=xrange))
        st.caption("The dashed line falls short of the black line whenever the ski is on edge.")
        present_caption("How far the nose has swung since the start.")
    with tabs[2]:
        show_fig(_lines(motion, [("edge_deg", "edge angle", TOKENS["signal"], None)], "edge angle (°)", events,
                        window=xrange))
        st.caption("Rolled over relative to the horizontal; positive = right edge down.")
        present_caption("How far the ski is rolled over; the sign flips from one turn to the next.")

    # ---- per-turn table
    st.markdown("##### Per-turn comparison")
    if table.empty:
        st.caption("No turns found with the Analyze settings.")
    else:
        hc = table["heading_change_deg"]
        t = pd.DataFrame({
            "Turn": [next((k for k, r in tid.items() if int(r.event_id) == int(i)), str(i)) for i in table["event_id"]],
            "Heading change (°)": hc,
            "Yaw-only (°)": table["yaw_integral_deg"],
            "Difference (%)": (table["difference_deg"].abs() / hc.abs().where(hc.abs() > 1e-9) * 100).clip(0, 100),
            "Start (s)": table["t_start_s"], "End (s)": table["t_end_s"],
            "Difference (°)": table["difference_deg"],
            "Peak heading rate (°/s)": table["peak_heading_rate_dps"],
            "Peak edge angle (°)": table["peak_edge_deg"],
            "Max |nose pitch| (°)": table["max_abs_nose_pitch_deg"]})
        default_cols = ["Turn", "Heading change (°)", "Yaw-only (°)", "Difference (%)"]
        if truth:
            ctr = (table["t_start_s"] + table["t_end_s"]) / 2
            tv = []
            for c in ctr:
                best = min(truth, key=lambda x: abs(x["center_s"] - c))
                tv.append(best["net_yaw_deg"] if abs(best["center_s"] - c) < 1.0 else np.nan)
            t.insert(2, "SYNTHETIC truth (°)", tv)
            default_cols.insert(2, "SYNTHETIC truth (°)")
        show_all = False
        if not present():
            show_all = st.toggle("Show all columns", key="m3d_allcols")
        cfgc = {c: st.column_config.NumberColumn(c, format="%.0f") for c in t.columns if c != "Turn"}
        cfgc["Difference (%)"] = st.column_config.ProgressColumn(
            "Difference (%)", min_value=0, max_value=100, format="%.0f%%",
            help="Share of the real heading change that the ski-frame yaw rate misses.")
        for c in ("Start (s)", "End (s)"):
            cfgc[c] = st.column_config.NumberColumn(c, format="%.2f")
        show_df(t.round(1), hide_index=True, column_config=cfgc,
                column_order=list(t.columns) if show_all else default_cols)
        st.caption("Difference = the share of the real turn that the ski-frame yaw rate does not see (about 23 % at 40° on edge)."
                   + (" SYNTHETIC truth = net heading change written by the demo generator." if truth else ""))

    # ---- rough path for one turn
    if not present():
        with st.expander("Rough path sketch (experimental)"):
            if sel is None:
                st.caption("Choose a single turn in 'Window' above to see a rough top view and side view.")
            else:
                path, info = m3.short_path(motion, float(sel.t_start_s), float(sel.t_end_s))
                if path.empty:
                    st.caption("Not enough valid data for a path in this turn.")
                else:
                    top, side = _path_figs(path)
                    c1, c2 = st.columns(2)
                    with c1:
                        st.markdown("Top view (x-y)")
                        show_fig(top)
                    with c2:
                        st.markdown("Side view (x-z)")
                        show_fig(side)
                    st.caption(f"ROUGH: drifts within seconds (0.01 g of error grows to about {info['error_m']:.2f} m "
                               f"over this {info['duration_s']:.1f} s turn). Colour = time; green diamond = start.")


page_motion3d()
