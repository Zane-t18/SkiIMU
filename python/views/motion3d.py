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
                       show_fig, status_chip, synthetic_badge)

ROOT = data_root()
MOUNT_PATH = mount_path()
MAX_FRAMES = 300          # animation frames (also limited to 25 per second of recording)
MAX_FPS = 25.0
SKI_L, SKI_W, SKI_T = 1.7, 0.17, 0.02          # metres (drawn at this size inside a sphere of radius 1: half-length 0.85)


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
_BOX_TRIS = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
             (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
_FACE_COL = ["#6B7686"] * 2 + ["#C2570C"] * 2 + ["#6B7686"] * 4 + ["#9AA3B0"] * 2 + ["#1F5FBF"] * 2


def _ski_body_vertices():
    """8 corners of the thin board plus 4 vertices (3 base + tip) for the red nose marker, ski frame (m)."""
    hx, hy, hz = SKI_L / 2, SKI_W / 2, SKI_T / 2
    box = np.array([[sx * hx, sy * hy, sz * hz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])
    tip = np.array([[hx, -hy, 0], [hx, hy, 0], [hx, 0, hz * 3], [hx + 0.18, 0, 0]])
    return box, tip


def _sphere_wire():
    xs, ys, zs = [], [], []

    def add(x, y, z):
        xs.extend(list(x) + [None]); ys.extend(list(y) + [None]); zs.extend(list(z) + [None])
    a = np.linspace(0, 2 * np.pi, 73)
    for lat in (0, 30, -30, 60):                      # horizontal circles (0 = the horizon)
        r, z0 = np.cos(np.radians(lat)), np.sin(np.radians(lat))
        add(r * np.cos(a), r * np.sin(a), np.full_like(a, z0))
    for lon in (0, 45, 90, 135):                      # vertical circles
        c, s = np.cos(np.radians(lon)), np.sin(np.radians(lon))
        add(np.cos(a) * c, np.cos(a) * s, np.sin(a))
    return go.Scatter3d(x=xs, y=ys, z=zs, mode="lines", line=dict(color="#D5D9E0", width=1.5),
                        hoverinfo="skip", showlegend=False, name="unit sphere")


def build_3d_figure(motion: pd.DataFrame, t0: float, t1: float):
    """Plotly figure: the ski as a flat board at the centre of a unit sphere, with the path of its nose direction
    on the sphere coloured by time, and Plotly frames (play/pause + time slider). Returns (fig, n_frames)."""
    w = motion[(motion["t_s"] >= t0) & (motion["t_s"] <= t1) & motion["valid"]].reset_index(drop=True)
    if len(w) < 3:
        return None, 0
    fs = 1.0 / float(np.median(np.diff(w["t_s"])))
    stride = int(max(np.ceil(fs / MAX_FPS), np.ceil(len(w) / MAX_FRAMES), 1))
    R = m3.rotation_matrices(w[["qw", "qx", "qy", "qz"]].to_numpy(float))
    nose = R[:, :, 0]                                  # world direction of the ski's nose = first column
    tt = w["t_s"].to_numpy(float)
    box, tip = _ski_body_vertices()
    idx = np.arange(0, len(w), stride)
    if idx[-1] != len(w) - 1:
        idx = np.append(idx, len(w) - 1)

    def pose(j):
        b = box @ R[j].T
        p = tip @ R[j].T
        return b, p

    b0, p0 = pose(idx[0])
    i, j, k = zip(*_BOX_TRIS)
    ski = go.Mesh3d(x=b0[:, 0], y=b0[:, 1], z=b0[:, 2], i=i, j=j, k=k, facecolor=_FACE_COL, flatshading=True,
                    name="ski", hoverinfo="skip", showlegend=False)
    nosetip = go.Mesh3d(x=p0[:, 0], y=p0[:, 1], z=p0[:, 2], i=[0, 1, 2, 0], j=[1, 2, 0, 2], k=[3, 3, 3, 1],
                        color="#B42318", flatshading=True, name="nose", hoverinfo="skip", showlegend=False)
    ray = go.Scatter3d(x=[0, nose[idx[0], 0]], y=[0, nose[idx[0], 1]], z=[0, nose[idx[0], 2]], mode="lines",
                       line=dict(color="#B42318", width=4), hoverinfo="skip", showlegend=False, name="nose direction")
    dot = go.Scatter3d(x=[nose[idx[0], 0]], y=[nose[idx[0], 1]], z=[nose[idx[0], 2]], mode="markers",
                       marker=dict(size=7, color="#B42318"), hoverinfo="skip", showlegend=False, name="now")
    ps = int(max(1, len(w) // 800))                     # path on the sphere: at most ~800 points
    path = go.Scatter3d(x=nose[::ps, 0], y=nose[::ps, 1], z=nose[::ps, 2], mode="lines",
                        line=dict(color=tt[::ps], colorscale="Viridis", width=5,
                                  colorbar=dict(title=dict(text="time (s)", side="right"), orientation="h",
                                                thickness=10, len=0.7, x=0.5, xanchor="center", y=-0.02,
                                                yanchor="top")),
                        hovertemplate="t=%{marker.color:.1f}s<extra></extra>", showlegend=False,
                        name="where the ski points")
    axes = go.Scatter3d(x=[0, 1.15, None, 0, 0, None, 0, 0], y=[0, 0, None, 0, 1.15, None, 0, 0],
                        z=[0, 0, None, 0, 0, None, 0, 1.15], mode="lines", hoverinfo="skip", showlegend=False,
                        line=dict(color="#525B69", width=2), name="world axes")
    labels = go.Scatter3d(x=[1.3, 0, 0], y=[0, 1.25, 0], z=[0, 0, 1.3], mode="text", hoverinfo="skip",
                          text=["start heading", "left", "up"], textfont=dict(size=12, color=TOKENS["text2"]),
                          showlegend=False, name="axis labels")
    fig = go.Figure([_sphere_wire(), axes, labels, path, ski, nosetip, ray, dot])
    dyn = [4, 5, 6, 7]
    frames, steps = [], []
    for fi, ji in enumerate(idx):
        b, p = pose(ji)
        frames.append(go.Frame(name=str(fi), traces=dyn, data=[
            go.Mesh3d(x=b[:, 0], y=b[:, 1], z=b[:, 2]), go.Mesh3d(x=p[:, 0], y=p[:, 1], z=p[:, 2]),
            go.Scatter3d(x=[0, nose[ji, 0]], y=[0, nose[ji, 1]], z=[0, nose[ji, 2]]),
            go.Scatter3d(x=[nose[ji, 0]], y=[nose[ji, 1]], z=[nose[ji, 2]])]))
        steps.append(dict(method="animate", label=f"{tt[ji]:.1f}",
                          args=[[str(fi)], dict(mode="immediate", frame=dict(duration=0, redraw=True),
                                                transition=dict(duration=0))]))
    dt_ms = float(stride / fs * 1000.0)                 # real-time playback
    fig.frames = frames
    ax = dict(range=[-1.25, 1.25], showticklabels=False, title="", showgrid=False, zeroline=False, showbackground=False)
    fig.update_layout(
        height=560, margin=dict(l=0, r=0, t=0, b=0), paper_bgcolor=TOKENS["surface"], showlegend=False,
        scene=dict(xaxis=ax, yaxis=ax, zaxis=ax, aspectmode="cube",
                   camera=dict(eye=dict(x=-0.95, y=-0.9, z=0.6), center=dict(x=0, y=0, z=-0.05))),
        updatemenus=[dict(type="buttons", direction="left", x=0.0, y=0.0, xanchor="left", yanchor="bottom",
                          pad=dict(t=0, r=6, b=6, l=6), buttons=[
                              dict(label="Play", method="animate",
                                   args=[None, dict(frame=dict(duration=dt_ms, redraw=True), fromcurrent=True,
                                                    transition=dict(duration=0))]),
                              dict(label="Pause", method="animate",
                                   args=[[None], dict(mode="immediate", frame=dict(duration=0, redraw=False),
                                                      transition=dict(duration=0))])])],
        sliders=[dict(active=0, steps=steps, x=0.0, y=-0.02, len=1.0, pad=dict(t=40, b=0, l=0, r=0),
                      currentvalue=dict(prefix="time since START (s): ", font=dict(size=13)),
                      font=dict(size=10), ticklen=3)])
    return fig, len(idx)


# ------------------------------------------------------------------ 2D charts
def _lines(motion, specs, y_title, events, height=300, window=None, legend_below=True):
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
    synthetic_badge()
    ss = st.session_state
    D = _analyze_defaults()
    st.subheader("3D motion (estimate)")
    st.markdown("This page rebuilds how the ski is **tilted and pointed in 3D** from the gyroscopes, using the "
                "accelerometer only to keep \"which way is up\" from drifting. A ski on edge turns about the "
                "**world vertical**, which the ski-frame yaw rate only partly sees, so compare the two below.")
    st.caption("Limits: orientation is good for seconds up to about a minute; heading is relative to the start "
               "and drifts slowly (no compass is used); the position sketch is rough and only meaningful "
               "inside one turn. Everything here is an estimate, not a measurement.")

    # ---- recording (same as Analyze)
    R, minfo = sc.load_mounting(MOUNT_PATH)
    files = list_recordings(ROOT)
    up = ss.get("uploaded_csv")
    path_for_meta, label, rec = None, None, None
    if up is None:
        if not files:
            st.info(f"No .csv recordings found in {ROOT}/raw. Record one, or switch the sidebar to the "
                    "SYNTHETIC demo data.")
            return
        names = [p.name for p in files]
        want = ss.get("selected_recording")
        cur = want if want in names else names[0]
        pick = st.selectbox("Recording", names, index=names.index(cur), key="m3d_rec")
        ss["selected_recording"] = pick
        path_for_meta = next(p for p in files if p.name == pick)
        label = pick
    else:
        label, path_for_meta = up[0], Path(up[0])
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

    if any("DEMO_DATA" in m for m in rec.messages) and not is_demo():
        synthetic_badge(force=True)
    if demo_mount:
        status_chip("OK", "Mounting: from DEMO_mount_cal.csv (SYNTHETIC)")
    elif use_R is None:
        status_chip("WARN", "Mounting: axes uncalibrated. All angles are only right if the board sits with its X "
                            "axis forward, Y to the skier's left and Z up (Calibrate page).")
    status_chip("WARN", "ESTIMATE: relative heading, drifts slowly; position only rough within one turn")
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
    win_choice = st.selectbox("Window", opts, key="m3d_win",
                              help="Whole recording, or one detected turn (same turn numbers as on Analyze).")
    sel = tid.get(win_choice)
    if sel is not None:
        ctx = 0.75
        w0, w1 = max(t_all[0], float(sel.t_start_s) - ctx), min(t_all[1], float(sel.t_end_s) + ctx)
    else:
        w0, w1 = t_all
    xrange = (w0, w1) if sel is not None else None

    table = m3.turn_table(motion, events)
    truth = _truth_for(path_for_meta if up is None else None, rec)
    if len(table):
        number_tiles([
            ("Turns found", str(len(table)), None, "How many turns the detector found with the Analyze settings."),
            ("Mean |heading change| (°)", fmt_angle(table["heading_change_deg"].abs().mean()),
             "world vertical", "How far the ski really turned about the vertical, on average."),
            ("Mean |ski-frame yaw integral| (°)", fmt_angle(table["yaw_integral_deg"].abs().mean()),
             "what Analyze counts", "What the ski-frame yaw rate alone adds up to; smaller when the ski is on edge."),
            ("Mean peak edge angle (°)", fmt_angle(table["peak_edge_deg"].abs().mean()), None,
             "How far the ski is rolled onto its edge at the deepest point of a turn."),
        ])

    # ---- 3D view
    st.markdown("#### The ski in 3D, and where it points")
    fig3d, nfr = build_3d_figure(motion, w0, w1)
    if fig3d is None:
        st.warning("Not enough valid data in this window for a 3D view.")
    else:
        show_fig(fig3d)
        st.caption(f"Flat board 1.7 m x 0.17 m, nose in red, inside a sphere of radius 1: the coloured line on the sphere "
                   f"is where the ski's nose pointed over time (dark = early). {nfr} frames, at most {MAX_FPS:.0f} per "
                   "second; Play runs in real time; drag to rotate. Orientation only: the board stays at the centre. "
                   "x = the nose direction at the START, z = up.")
        present_caption("Press Play to watch the ski tip onto its edge and swing round.")

    # ---- charts
    ev_show = events
    st.markdown("#### World heading (°)")
    show_fig(_lines(motion, [("heading_deg", "world heading (this page)", TOKENS["signal"], None),
                             (lambda m: tl.df["yaw_rel_deg"].reindex(m.index), "Analyze yaw_rel estimate", TOKENS["left"], "dot"),
                             (_cum_yaw, "integral of ski-frame yaw rate", TOKENS["right"], "dash")],
                    "heading (°), 0 = start", ev_show, window=xrange))
    present_caption("How far the nose has swung since the start. The dashed line adds up only the ski-frame yaw "
                    "rate and falls short of the black line whenever the ski is on edge.")
    st.markdown("#### Ski-frame yaw rate vs world heading rate (°/s)")
    show_fig(_lines(motion, [("yaw_rate_body_dps", "ski-frame yaw rate", TOKENS["right"], None),
                             ("heading_rate_dps", "world heading rate", TOKENS["signal"], None),
                             ("pitch_rate_body_dps", "ski-frame pitch rate", TOKENS["left"], "dot")],
                    "rate (°/s)", ev_show, window=xrange))
    st.caption("Key chart. On edge (roll phi) a change of heading about the world vertical appears in the ski frame as "
               "yaw rate x cos(phi) plus pitch rate x sin(phi). So the black line (true heading rate) is taller than the "
               "orange line (what turn detection uses), and the dotted pitch rate moves during the turn.")
    st.markdown("#### Edge angle (°)")
    show_fig(_lines(motion, [("edge_deg", "edge angle", TOKENS["signal"], None)], "edge angle (°)", ev_show,
                    window=xrange))
    st.caption("Rotation about the ski's long axis relative to the horizontal; positive = right edge down. "
               "Estimate: the tilt reference is the accelerometer, which is only trusted when the ski is not "
               "accelerating hard.")
    present_caption("How far the ski is rolled over; the sign flips from one turn to the next.")

    # ---- per-turn table
    st.markdown("#### Per-turn comparison")
    if table.empty:
        st.caption("No turns found with the Analyze settings.")
    else:
        t = pd.DataFrame({
            "Turn": [next((k for k, r in tid.items() if int(r.event_id) == int(i)), str(i)) for i in table["event_id"]],
            "Start (s)": table["t_start_s"], "End (s)": table["t_end_s"],
            "World heading change (°)": table["heading_change_deg"],
            "Ski-frame yaw integral (°)": table["yaw_integral_deg"],
            "Difference (°)": table["difference_deg"],
            "Peak heading rate (°/s)": table["peak_heading_rate_dps"],
            "Peak edge angle (°)": table["peak_edge_deg"],
            "Max |nose pitch| (°)": table["max_abs_nose_pitch_deg"]})
        if truth:
            ctr = (table["t_start_s"] + table["t_end_s"]) / 2
            tv = []
            for c in ctr:
                best = min(truth, key=lambda x: abs(x["center_s"] - c))
                tv.append(best["net_yaw_deg"] if abs(best["center_s"] - c) < 1.0 else np.nan)
            # right after the estimate it checks, so both are visible without scrolling sideways
            t.insert(int(t.columns.get_loc("World heading change (°)")) + 1,
                     "SYNTHETIC truth: heading change (°)", tv)
        show_df(t.round(1), hide_index=True)
        st.caption("Difference = world heading change minus the ski-frame yaw integral: the part of the real turn the "
                   "ski-frame yaw rate does not see (on edge phi about (1 - cos phi) of it, about 23 % at 40°, plus "
                   "noise and the estimate's own error). Both numbers cover the detected window only, which excludes the "
                   "slow start and end of a turn."
                   + (" SYNTHETIC truth = net heading change written by the demo generator for the whole turn." if truth else ""))

    # ---- rough path for one turn
    st.markdown("#### Rough path inside one turn")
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
            st.caption(f"ROUGH estimate - drifts within seconds (an acceleration error of 0.01 g grows to about "
                       f"{info['error_m']:.2f} m over this {info['duration_s']:.1f} s turn). Relative to the ski's straight-line "
                       "motion at the turn start; colour = time (dark = early); green diamond = start.")
            present_caption("A sketch of how the ski moved sideways and up during this turn; not a surveyed track.")


page_motion3d()
