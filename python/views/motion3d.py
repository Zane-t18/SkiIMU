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

import course as co
import motion3d as m3
import ski_core as sc
import ski_models as sm
import ski_plots as sp
import turn_advice as ta
from ui_common import (HERE, TOKENS, add_turn_bands, apply_template, cached_recording, chip_row, data_root, fmt_angle,
                       is_demo, list_recordings, mount_path, note_box, number_tiles, page_header, present,
                       present_caption, section_title, show_df, show_fig)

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


def _ski_traces(ski_name: str):
    """[(vertices, (i, j, k), Mesh3d keyword arguments)] for the chosen ski. 'Simple board' keeps the original look
    (blue deck, orange nose patch); the real skis use ski_models (one mesh per part: body, fin, bindings)."""
    model = sm.ski_by_name(ski_name)
    if model.key == "simple":
        V, ijk, fcol = _ski_mesh()
        return [(V, ijk, dict(facecolor=fcol, flatshading=True, lighting=dict(ambient=0.75, diffuse=0.45, specular=0.1),
                              name="ski", hoverinfo="skip", showlegend=False))]
    out = []
    for part, (V, F) in sm.ski_parts(model).items():
        out.append((V, (F[:, 0].tolist(), F[:, 1].tolist(), F[:, 2].tolist()), sm.ski_part_trace_kwargs(model, part)))
    return out


# camera presets: the nose points along +x at the start, z is up, the ski sits at the centre
CAMERAS = {"Behind": dict(x=-0.80, y=-0.34, z=0.66),     # behind and above (about 40 deg up): outline + travel direction
           "Above": dict(x=-0.08, y=-0.13, z=1.05),     # nearly straight down: the whole outline
           "Side": dict(x=0.0, y=-1.0, z=0.28)}        # from the skier's right: nose points to the right of the screen
VIEW_NAMES = list(CAMERAS)


def build_3d_figure(motion: pd.DataFrame, t0: float, t1: float, ski_name: str = "Simple board", view: str = "Behind"):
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
    parts = _ski_traces(ski_name)
    idx = np.arange(0, len(w), stride)
    if idx[-1] != len(w) - 1:
        idx = np.append(idx, len(w) - 1)

    b0 = [V @ R[idx[0]].T for V, _ijk, _kw in parts]
    skis = [go.Mesh3d(x=b[:, 0], y=b[:, 1], z=b[:, 2], i=ijk[0], j=ijk[1], k=ijk[2], **kw)
            for b, (_V, ijk, kw) in zip(b0, parts)]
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
    fig = go.Figure([_water_disc(), horizon, axes, labels, path, *skis, ray, dot])
    dyn = list(range(5, 5 + len(skis) + 2))
    frames, steps = [], []
    for fi, ji in enumerate(idx):
        data = []
        for V, _ijk, _kw in parts:
            b = V @ R[ji].T
            data.append(go.Mesh3d(x=b[:, 0], y=b[:, 1], z=b[:, 2]))
        data.append(go.Scatter3d(x=[0, nose[ji, 0]], y=[0, nose[ji, 1]], z=[0, nose[ji, 2]]))
        data.append(go.Scatter3d(x=[nose[ji, 0]], y=[nose[ji, 1]], z=[nose[ji, 2]]))
        frames.append(go.Frame(name=str(fi), traces=dyn, data=data))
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
                   camera=dict(eye=CAMERAS.get(view, CAMERAS["Behind"]), center=dict(x=0, y=0, z=-0.04))),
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


# ------------------------------------------------------------------ turn / buoy charts
PRE_C, TURN_C, EXIT_C = "#7FA8E0", ORANGE, "#7DB59C"        # phase colours: pre-turn / true turn / exit
PHASES = (("pre-turn", PRE_C), ("true turn", TURN_C), ("exit", EXIT_C))
ADVICE_SKI_KEY = {"simple": "simple", "neo3": "d3_neo3", "ion4": "d3_ion4", "vapor2027": "radar_vapor_pro"}


def _phase_windows(r):
    return ((r["t_cycle_start_s"], r["t_turn_start_s"]), (r["t_turn_start_s"], r["t_turn_end_s"]),
            (r["t_turn_end_s"], r["t_cycle_end_s"]))


def _buoy_rate_chart(motion, r):
    """Heading rate (black) and yaw rate (thin) over one buoy's cycle, the three phases shaded, the knee marked."""
    c0, c1 = float(r["t_cycle_start_s"]), float(r["t_cycle_end_s"])
    pad = 0.25
    m = motion[(motion["t_s"] >= c0 - pad) & (motion["t_s"] <= c1 + pad)]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=m["t_s"], y=m["heading_rate_dps"], name="world heading rate", mode="lines",
                             line=dict(color=TOKENS["signal"], width=2.2), hovertemplate="%{y:.0f}"))
    fig.add_trace(go.Scatter(x=m["t_s"], y=m["yaw_rate_body_dps"], name="ski-frame yaw rate", mode="lines",
                             line=dict(color=TOKENS["right"], width=1), hovertemplate="%{y:.0f}"))
    apply_template(fig, height=290, y_title="rate (°/s)")
    sp._legend_below(fig)
    for (a, b), (name, col) in zip(_phase_windows(r), PHASES):
        if np.isfinite(a) and np.isfinite(b) and b > a:
            fig.add_vrect(x0=a, x1=b, fillcolor=col, opacity=0.16, line_width=0, layer="below")
            fig.add_annotation(x=(a + b) / 2, y=1.0, yref="paper", yanchor="bottom", text=name, showarrow=False,
                               font=dict(size=11, color=TOKENS["text2"]))
    fig.add_vline(x=float(r["t_turn_start_s"]), line=dict(color=TURN_C, width=2, dash="dot"))
    # left of the knee (the pre-turn, where the curve is near zero), on the side away from the turn's swing:
    # a right turn swings down, a left turn up
    top = r["direction"] == "left"
    fig.add_annotation(x=float(r["t_turn_start_s"]), y=0.97 if top else 0.03, yref="paper",
                       yanchor="top" if top else "bottom", xanchor="right", text="knee: the turn starts ",
                       showarrow=False, font=dict(size=11, color=TURN_C),
                       bgcolor="rgba(255,255,255,0.75)")
    fig.update_xaxes(range=[c0 - pad, c1 + pad])
    fig.update_layout(margin=dict(b=96))
    return fig


def _buoy_edge_chart(motion, r):
    c0, c1 = float(r["t_cycle_start_s"]), float(r["t_cycle_end_s"])
    m = motion[(motion["t_s"] >= c0 - 0.25) & (motion["t_s"] <= c1 + 0.25)]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=m["t_s"], y=m["edge_deg"], name="edge angle (+ = right edge down)", mode="lines",
                             line=dict(color=TOKENS["left"], width=2), hovertemplate="%{y:.0f}"))
    fig.add_trace(go.Scatter(x=m["t_s"], y=m["nose_pitch_deg"], name="nose pitch (+ = nose up)", mode="lines",
                             line=dict(color=TOKENS["muted"], width=1.5, dash="dot"), hovertemplate="%{y:.0f}"))
    apply_template(fig, height=290, y_title="angle (°)")
    sp._legend_below(fig)
    fig.add_vline(x=float(r["t_turn_start_s"]), line=dict(color=TURN_C, width=2, dash="dot"))
    fig.update_xaxes(range=[c0 - 0.25, c1 + 0.25])
    fig.update_layout(margin=dict(b=96))
    return fig


def _compare_chart(motion, phases, labels, sel):
    """Every turn's heading rate aligned at its knee (t = 0). Rotation in the turn's own direction is drawn upward,
    so left and right turns can be compared shape for shape."""
    fig = go.Figure()
    order = [i for i in range(len(phases)) if labels[i] != sel] + [i for i in range(len(phases)) if labels[i] == sel]
    for i in order:
        r = phases.iloc[i]
        c0, c1, kn = float(r["t_cycle_start_s"]), float(r["t_cycle_end_s"]), float(r["t_turn_start_s"])
        m = motion[(motion["t_s"] >= c0) & (motion["t_s"] <= c1)]
        left = r["direction"] == "left"
        sg = 1.0 if left else -1.0
        on = labels[i] == sel
        fig.add_trace(go.Scatter(
            x=m["t_s"] - kn, y=m["heading_rate_dps"] * sg, mode="lines", name=f"{labels[i]} ({r['direction']})",
            line=dict(color=TOKENS["left"] if left else TOKENS["right"], width=4 if on else 1.4),
            opacity=1.0 if (on or sel == "All") else 0.45, hovertemplate=f"{labels[i]}: " + "%{y:.0f} °/s"))
    apply_template(fig, height=340, y_title="rotation rate in the turn direction (°/s)",
                   x_title="time from the turn start / knee (s)")
    fig.update_layout(hovermode="closest", showlegend=True)
    sp._legend_below(fig)
    fig.add_vline(x=0, line=dict(color=TOKENS["zero"], width=1.5, dash="dot"))
    fig.update_layout(margin=dict(b=120))
    return fig


def _unreliable_spans(path) -> list:
    """[(x_from_m, x_to_m)] along the course for each run of samples whose centre-line offset could not be solved
    (path['reliable'] False).  Empty when every segment is reliable."""
    if "reliable" not in path.columns or len(path) == 0:
        return []
    bad = ~path["reliable"].to_numpy(bool) & np.isfinite(path["x_m"].to_numpy(float))
    spans, i, n = [], 0, len(path)
    x = path["x_m"].to_numpy(float)
    while i < n:
        if bad[i]:
            j = i
            while j + 1 < n and bad[j + 1]:
                j += 1
            spans.append((float(np.nanmin(x[i:j + 1])), float(np.nanmax(x[i:j + 1]))))
            i = j + 1
        else:
            i += 1
    return spans


def _course_map(path, bdf, phases, labels, sel, zoom, stretch=1.0, tall=False):
    """Top view of the course with the ESTIMATED skier path coloured by phase. 1 m = 1 m on both axes unless
    `stretch` > 1 (the sideways axis is drawn that many times larger, so the paths between buoys are easier to see).
    `tall`: the course runs down the screen (entrance at the top) instead of across it."""
    fig = go.Figure()
    px, pt = path["x_m"].to_numpy(float), path["t_s"].to_numpy(float)
    py = path["y_m"].to_numpy(float)
    X0, X1 = -60.0, co.GATE_TO_GATE_M + 60.0
    fig.add_trace(go.Scatter(x=[X0, X1], y=[0, 0], mode="lines", line=dict(color=TOKENS["zero"], width=1.5, dash="dash"),
                             hoverinfo="skip", name="centre line"))
    ys = co.SKIER_BUOY_OFFSET_M
    gx = [0, 0, co.GATE_TO_GATE_M, co.GATE_TO_GATE_M]
    fig.add_trace(go.Scatter(x=gx, y=[co.GATE_BUOY_OFFSET_M, -co.GATE_BUOY_OFFSET_M] * 2, mode="markers",
                             marker=dict(size=7, color=TOKENS["ok"], symbol="diamond"), name="entry / exit gates",
                             hovertemplate="gate buoy<extra></extra>"))
    fig.add_trace(go.Scatter(x=gx, y=[co.GUIDE_BUOY_OFFSET_M, -co.GUIDE_BUOY_OFFSET_M] * 2, mode="markers",
                             marker=dict(size=4, color=TOKENS["muted"]), name="boat guides",
                             hovertemplate="boat guide<extra></extra>", visible="legendonly"))
    pg = co.PRE_GATE_DISTANCE_M
    fig.add_trace(go.Scatter(x=[-pg, -pg, co.GATE_TO_GATE_M + pg, co.GATE_TO_GATE_M + pg],
                             y=[co.GATE_BUOY_OFFSET_M, -co.GATE_BUOY_OFFSET_M] * 2, mode="markers",
                             marker=dict(size=7, color="rgba(0,0,0,0)", line=dict(color=TOKENS["muted"], width=1)),
                             name="pre-gates", hovertemplate="pre-gate<extra></extra>", visible="legendonly"))
    bx = co.BUOY_X_M
    sel_n = int(sel) if str(sel).isdigit() else None
    for j in range(6):
        on = sel_n == j + 1
        yb = ys if j % 2 == 0 else -ys
        fig.add_trace(go.Scatter(x=[bx[j]], y=[yb], mode="markers+text", text=[str(j + 1)], textposition="middle center",
                                 textfont=dict(size=11 if on else 10, color="#FFFFFF"),
                                 marker=dict(size=22 if on else 17, color="#C0392B" if on else "#E07B6F",
                                             line=dict(color="#FFFFFF", width=1.5)),
                                 name="skier buoys", legendgroup="buoys", showlegend=(j == 0),
                                 hovertemplate=f"buoy {j + 1}: {bx[j]:.0f} m along, {ys} m from the centre line<extra></extra>"))
    fig.add_trace(go.Scatter(x=px, y=py, mode="lines", line=dict(color="#CBD2DC", width=1.2), hoverinfo="skip",
                             name="estimated path (between turns)"))
    rel = path["reliable"].to_numpy(bool) if "reliable" in path.columns else np.ones(len(path), bool)
    if (~rel).any():                       # segments the rope model could not pin to the centre line: dashed, amber
        fig.add_trace(go.Scatter(x=np.where(rel, np.nan, px), y=np.where(rel, np.nan, py), mode="lines",
                                 line=dict(color="#C98A1B", width=2.5, dash="dot"), hoverinfo="skip",
                                 name="less reliable segment"))
    shown = set()
    for i in range(len(phases)):
        r = phases.iloc[i]
        faded = sel != "All" and labels[i] != sel
        for (a, b), (name, col) in zip(_phase_windows(r), PHASES):
            m = (pt >= a) & (pt <= b)
            if m.sum() < 2:
                continue
            first = name not in shown and not faded
            if first:
                shown.add(name)
            shaky = bool((~rel[m]).mean() > 0.5)
            fig.add_trace(go.Scatter(x=px[m], y=py[m], mode="lines",
                                     line=dict(color=col, width=2.2 if faded else 4, dash="dot" if shaky else "solid"),
                                     opacity=0.3 if faded else 1.0, name=name, legendgroup=name, showlegend=first,
                                     hovertemplate=f"{labels[i]} {name}<br>along %{{x:.1f}} m, sideways %{{y:.1f}} m<extra></extra>"))
        kn = float(r["t_turn_start_s"])
        if pt[0] <= kn <= pt[-1]:
            knee_leg = not faded and "knee" not in shown
            if knee_leg:
                shown.add("knee")
            fig.add_trace(go.Scatter(x=[float(np.interp(kn, pt, px))], y=[float(np.interp(kn, pt, py))], mode="markers",
                                     marker=dict(size=7 if faded else 11, color="#FFFFFF", symbol="diamond",
                                                 line=dict(color=TURN_C, width=2)), opacity=0.4 if faded else 1.0,
                                     name="knee (turn starts)", legendgroup="knee", showlegend=knee_leg,
                                     hovertemplate=f"{labels[i]}: the turn starts here<extra></extra>"))
    for b in bdf.itertuples():
        if not str(b.buoy).isdigit() or not np.isfinite(b.width_at_buoy_m):
            continue
        on = sel in ("All", str(b.buoy))
        yy = float(np.interp(b.t_s, pt, py))
        fig.add_trace(go.Scatter(x=[float(np.interp(b.t_s, pt, px))], y=[yy], mode="text", text=[f"{b.width_at_buoy_m:.1f} m"],
                                 textposition="top center" if yy > 0 else "bottom center",
                                 textfont=dict(size=11, color=TOKENS["text2"] if on else "#B7BFCB"), hoverinfo="skip",
                                 showlegend=False))
    ok = np.isfinite(px)
    if zoom and sel != "All" and sel in labels:
        k = labels.index(sel)
        xc = (bx[sel_n - 1] if sel_n else 0.0 if sel == "Gate" else co.GATE_TO_GATE_M if sel == "Exit"
              else float(np.interp(float(phases.iloc[k]["t_peak_s"]), pt, px)))
        xr = [xc - 45, xc + 45]
    else:
        xr = [max(X0, float(px[ok].min()) - 8) if ok.any() else X0, min(X1, float(px[ok].max()) + 8) if ok.any() else X1]
    zoomed = bool(zoom and sel != "All")
    yr = [-17, 17]
    along_t, side_t = "along the course (m), 0 = entrance gate", "sideways, + = left (m)"
    if not tall:
        h = 440 if zoomed else (330 + 62 * stretch if stretch > 1 else 270)
        apply_template(fig, height=int(h), y_title=side_t, x_title=along_t)
        fig.update_layout(hovermode="closest", showlegend=True)
        sp._legend_below(fig)
        fig.update_xaxes(range=xr, constrain="domain")
        fig.update_yaxes(range=yr, scaleanchor="x", scaleratio=stretch, constrain="domain")
    else:
        # rotate the picture a quarter turn: along-course runs down the screen, the skier's left is screen right
        for tr in fig.data:
            tr.x, tr.y = tr.y, tr.x
            if tr.hovertemplate:
                tr.hovertemplate = (tr.hovertemplate.replace("%{x", "@@").replace("%{y", "%{x").replace("@@", "%{y"))
            if tr.textposition == "top center":
                tr.textposition = "middle right"
            elif tr.textposition == "bottom center":
                tr.textposition = "middle left"
        apply_template(fig, height=int(560 if zoomed else 880), y_title=along_t, x_title=side_t)
        fig.update_layout(hovermode="closest", showlegend=True)
        sp._legend_below(fig)
        fig.update_xaxes(range=[-23, 23], constrain="domain")      # room for the width labels beside the buoys
        fig.update_yaxes(range=[xr[1], xr[0]], scaleanchor="x", scaleratio=1.0 / stretch, constrain="domain")
    fig.update_layout(margin=dict(b=96))
    return fig


# ------------------------------------------------------------------ pass settings (saved per recording)
def _pass_defaults(meta: dict) -> dict:
    spd = 58
    try:
        v = float(meta.get("boat_speed_kph"))
        spd = min(co.STANDARD_SPEEDS_KMH, key=lambda k: abs(k - v))
    except (TypeError, ValueError):
        pass
    rope = "15 off"
    try:
        v = float(meta.get("rope_length_m"))
        rope = min(co.ROPE_LENGTHS_M, key=lambda k: abs(co.ROPE_LENGTHS_M[k] - v))
    except (TypeError, ValueError):
        pass
    return {"ski": sm.ski_choices()[0], "speed_kmh": spd, "rope": rope, "buoy1_turn": "Auto"}


def _pass_changed():
    """on_change of the four pass settings: keep them in the session, and (own data only) in annotations/."""
    ss = st.session_state
    stem = ss.get("_m3d_pass_stem")
    if not stem:
        return
    ss["_m3d_pass_open"] = True                          # the user is editing: keep the expander open
    d = {"ski": ss.get("m3d_ski"), "speed_kmh": ss.get("m3d_speed"), "rope": ss.get("m3d_rope"),
         "buoy1_turn": ss.get("m3d_b1")}
    ss.setdefault("_m3d_pass_store", {})[stem] = d
    f = ss.get("_m3d_pass_file")
    if f:
        try:
            Path(f).parent.mkdir(parents=True, exist_ok=True)
            Path(f).write_text(json.dumps(d, indent=1), encoding="utf-8")
        except OSError:
            pass


def _pass_load(stem, meta, persist_file):
    d = _pass_defaults(meta)
    saved = st.session_state.get("_m3d_pass_store", {}).get(stem)
    if saved is None and persist_file and Path(persist_file).exists():
        try:
            saved = json.loads(Path(persist_file).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = None
    if isinstance(saved, dict):
        d.update({k: v for k, v in saved.items() if k in d and v is not None})
    if d["ski"] not in sm.ski_choices():
        d["ski"] = sm.ski_choices()[0]
    if d["speed_kmh"] not in co.STANDARD_SPEEDS_KMH:
        d["speed_kmh"] = 58
    if d["rope"] not in co.ROPE_LENGTHS_M:
        d["rope"] = "15 off"
    return d


def _pass_known(stem, meta, persist_file) -> bool:
    """True when the pass settings come from somewhere (recording meta, this session's edits, a saved pass file)."""
    if st.session_state.get("_m3d_pass_store", {}).get(stem) is not None:
        return True
    if persist_file and Path(persist_file).exists():
        return True
    return any(meta.get(k) not in (None, "") for k in ("boat_speed_kph", "rope_length_m"))


def _meta_for(path) -> dict:
    try:
        f = Path(path).with_name(Path(path).stem + ".meta.json")
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except (OSError, ValueError):
        return {}


def _on_water(path, meta) -> bool | None:
    """True for the SYNTHETIC course pass or when the meta file says so; False for bench / other demo files; else None."""
    if path is not None and (Path(path).stem == "DEMO_course_pass"
                             or "slalom course pass" in str(meta.get("technique_focus", "")).lower()):
        return True
    if is_demo():
        return False
    if isinstance(meta.get("on_water"), bool):
        return meta["on_water"]
    lg = meta.get("logger")
    if isinstance(lg, dict) and "port" in lg:           # written by the Uno bench logger
        return False
    txt = " ".join(str(meta.get(k, "")) for k in ("conditions", "notes", "technique_focus", "location")).lower()
    if any(w in txt for w in ("on-water", "on water", "onwater", "slalom course")):
        return True
    return None


def _recordings():
    files = list(list_recordings(ROOT))
    if is_demo():                                         # the SYNTHETIC course pass lives in a sub-folder
        files += [p for p in sorted((ROOT / "course_pass").glob("*.csv"))
                  if "truth" not in p.name.lower() and p not in files]
    return files


# ------------------------------------------------------------------ advice display
def _esc(x) -> str:
    return str(x).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _advice_card(it, label=None) -> str:
    dot, bg, fg = {"good": (TOKENS["ok"], TOKENS["ok_bg"], TOKENS["ok"]),
                   "try": (TOKENS["left"], TOKENS["left_band"], TOKENS["left_text"]),
                   "watch": (TOKENS["warn"], TOKENS["warn_bg"], TOKENS["warn_text"])}[it.level]
    where = f' <span style="color:{TOKENS["muted"]};font-size:13px">· {_esc(label)}</span>' if label else ""
    return (f'<div style="background:{TOKENS["surface"]};border:1px solid {TOKENS["border"]};border-left:5px solid {dot};'
            f'border-radius:10px;padding:12px 14px;margin-bottom:10px">'
            f'<span class="ski-chip" style="background:{bg};color:{fg};border-color:{dot};margin:0 6px 6px 0">'
            f'<span class="ski-dot" style="background:{dot}"></span>{it.level}</span>'
            f'<span style="color:{TOKENS["muted"]};font-size:13px">{_esc(it.category)}</span>{where}'
            f'<div style="font-weight:600;margin:4px 0">{_esc(it.observation)}</div>'
            f'<div style="color:{TOKENS["text2"]};font-size:14px;margin-bottom:4px">{_esc(it.why)}</div>'
            f'<div style="font-size:14px;margin-bottom:6px"><b>Try:</b> {_esc(it.suggestion)}</div>'
            f'<div style="color:{TOKENS["muted"]};font-size:12px">Basis: {_esc(it.basis)}</div></div>')


def _truth_value(truth, row):
    """SYNTHETIC truth for one turn (absolute degrees) or NaN. Course pass: the true-turn heading change;
    demo run A/B: the designed whole-turn yaw change."""
    if not truth:
        return np.nan
    tp = float(row["t_peak_s"])
    if "true_turn_heading_change_deg" in truth[0]:
        best = min(truth, key=lambda x: abs(x["t_peak_s"] - tp))
        return abs(best["true_turn_heading_change_deg"]) if abs(best["t_peak_s"] - tp) < 0.5 else np.nan
    best = min(truth, key=lambda x: abs(x["center_s"] - tp))
    return abs(best["net_yaw_deg"]) if abs(best["center_s"] - tp) < 1.0 else np.nan


def _buoy_tiles(r, calibrated, truth):
    wb = r.get("width_at_buoy_m", np.nan)
    tiles = [("Turn angle (°)", fmt_angle(r["turn_angle_abs_deg"]), r["direction"] + " turn",
              "How far the ski turns from the knee to the end of the fast rotation."),
             ("Pre-turn", f"{r['pre_turn_duration_s']:.2f} s", f"{_f(abs(r['pre_turn_angle_deg']))}° of heading",
              "The gentle arc in toward the buoy before you sink."),
             ("Peak rotation (°/s)", fmt_angle(abs(r["peak_heading_rate_dps"])), None, "How fast the ski swings round."),
             ("Peak edge (°)", fmt_angle(abs(r["peak_edge_deg"])), None if calibrated else "not calibrated",
              "How far the ski is rolled over.")]
    tv = _truth_value(truth, r)
    if np.isfinite(tv):
        tiles.insert(1, ("SYNTHETIC truth (°)", fmt_angle(tv), None, "The designed value."))
    if pd.notna(wb):
        tiles.append(("Width at buoy (m)", f"{float(wb):.1f}", "estimate", "Sideways distance from the centre line at the buoy."))
    number_tiles(tiles)


def _advice(phases, ski_name, speed, rope_m, calibrated, synth, on_water):
    key = ADVICE_SKI_KEY.get(sm.ski_by_name(ski_name).key, "simple")
    ctx = dict(ski=key, speed_kmh=float(speed), rope_m=float(rope_m), mounting_calibrated=bool(calibrated),
               is_synthetic=bool(synth), on_water=on_water, onside=None)
    return ta.advise(phases, ctx)


def _advice_tab(phases, labels, ski_name, speed, rope_m, calibrated, synth, on_water):
    report = _advice(phases, ski_name, speed, rope_m, calibrated, synth, on_water)
    for c in report.caveats:
        st.markdown(f'<div class="ski-note" style="background:{TOKENS["warn_bg"]};border-color:{TOKENS["warn"]};'
                    f'color:{TOKENS["warn_text"]};margin-bottom:6px">{_esc(c)}</div>', unsafe_allow_html=True)
    if on_water is None:
        st.caption("Not known whether this was on the water; buoy advice needs an on-water pass.")
    if not report.items:
        return

    def where(it):
        return labels[it.turn_index] if it.turn_index is not None and it.turn_index < len(labels) else None

    section_title("Top 3 things to look at", f"Ski: {report.ski_name}")
    st.markdown("".join(_advice_card(it, where(it)) for it in ta.top_items(report, 3)), unsafe_allow_html=True)
    section_title("All items, by buoy")
    groups: dict = {}
    for it in report.items:
        groups.setdefault(where(it) or "Whole pass", []).append(it)
    for k in ["Whole pass"] + list(labels):
        its = groups.get(k)
        if not its:
            continue
        worst = max(its, key=lambda x: ta.LEVEL_RANK.get(x.level, 0)).level
        name = k if (k == "Whole pass" or not k.isdigit()) else f"Buoy {k}"
        with st.expander(f"{name} · {len(its)} item{'s' if len(its) != 1 else ''} · worst: {worst}"):
            st.markdown("".join(_advice_card(it) for it in its), unsafe_allow_html=True)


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


SEED_OPTS = ["True heading rate (recommended)", "Yaw rate (Analyze settings)"]


def page_motion3d():
    ss = st.session_state
    D = _analyze_defaults()
    page_header("3D motion", "How the ski tilts, points and turns at each buoy: an estimate from the gyro and "
                "accelerometer.", icon="3d_rotation")
    chip_slot = st.container()

    # ---- recording (same as Analyze) + how to find the turns
    R, minfo = sc.load_mounting(MOUNT_PATH)
    files = _recordings()
    up = ss.get("uploaded_csv")
    path_for_meta, label, rec = None, None, None
    c_rec, c_win, c_seed = st.columns([3, 2, 3])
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
        if pick in [p.name for p in list_recordings(ROOT)]:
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
    with c_seed:
        seed_pick = st.selectbox("Find turns from", SEED_OPTS, key="m3d_seed", disabled=manual,
                                 help="The true heading rate sees the whole turn even when the ski is on a steep edge; "
                                      "the yaw rate (what Analyze uses) under-reads on edge and can miss turns.")
    try:
        df, sid, _notes = sc.select_session(rec, sid_sel)
        tl = sc.process_session(df, rec.sessions.get(sid, {}), cfg)
    except sc.RecordingError as e:
        st.error(f"Cannot analyze this recording: {e}")
        return
    motion = m3.motion_from_timeline(tl)
    if manual:
        ann = sc.load_annotations(ROOT, path_for_meta) if up is None else pd.DataFrame(columns=["start_s", "end_s", "label"])
        ann = ann.dropna(subset=["start_s", "end_s"]) if len(ann) else ann
        events = sc.sign_manual_events(tl, sc.manual_events_to_table(ann), params.channel)
    elif seed_pick == SEED_OPTS[0]:
        events = m3.heading_turn_events(motion, params, float(_setting("an_smooth", D)))
    else:
        events = sc.detect_turns(tl, params)

    # ---- window selector (the whole recording, or one detected turn)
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
                                  help="Whole recording, or one detected turn (same turn numbers as on Analyze). "
                                       "Used by the 3D view when no buoy is picked below.")
    sel = tid.get(win_choice)
    if sel is not None:
        w0, w1 = max(t_all[0], float(sel.t_start_s) - 0.75), min(t_all[1], float(sel.t_end_s) + 0.75)
    else:
        w0, w1 = t_all
    xrange = (w0, w1) if sel is not None else None

    # ---- turn phases, buoy labels, pass settings
    phases = m3.turn_phases(motion, events)
    skipped_seeds = int(phases.attrs.get("skipped_seeds", 0))
    if len(phases):
        phases = phases.sort_values("t_peak_s").reset_index(drop=True)
        phases = phases[~(phases["t_peak_s"].diff().abs() < 0.3)].reset_index(drop=True)   # two seeds on one rotation
    meta = _meta_for(path_for_meta) if up is None else {}
    on_water = _on_water(path_for_meta if up is None else None, meta)
    stem = Path(label).stem
    skey = f"{'demo' if is_demo() else 'own'}:{stem}"        # a demo file and an own file of the same name stay apart
    persist = "" if (up is not None or is_demo()) else str(ROOT / "annotations" / f"{stem}.pass.json")
    keys = ("m3d_ski", "m3d_speed", "m3d_rope", "m3d_b1")
    if ss.get("_m3d_pass_stem") != skey or any(k not in ss for k in keys):
        d0 = _pass_load(skey, meta, persist)
        ss["_m3d_pass_open"] = not _pass_known(skey, meta, persist)
        ss["_m3d_pass_stem"], ss["_m3d_pass_file"] = skey, persist
        ss["m3d_ski"], ss["m3d_speed"], ss["m3d_rope"], ss["m3d_b1"] = d0["ski"], d0["speed_kmh"], d0["rope"], d0["buoy1_turn"]
    b1_opts = ["Auto"] + list(range(1, len(phases) + 1))
    if ss.get("m3d_b1") not in b1_opts:
        ss["m3d_b1"] = "Auto"
    pass_label = (f"Pass: {ss['m3d_ski']} · {ss['m3d_speed']} km/h · {ss['m3d_rope']} · "
                  f"buoy 1 = {'auto' if ss['m3d_b1'] == 'Auto' else 'turn ' + str(ss['m3d_b1'])}")
    with st.expander(pass_label, expanded=bool(ss.get("_m3d_pass_open", True))):
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            ski_name = st.selectbox("Ski", sm.ski_choices(), key="m3d_ski", on_change=_pass_changed,
                                    help="Only changes the 3D shape and the ski-specific advice.")
        with c2:
            speed = st.selectbox("Boat speed", list(co.STANDARD_SPEEDS_KMH), key="m3d_speed", on_change=_pass_changed,
                                 format_func=lambda k: f"{k} km/h · {co.STANDARD_SPEEDS_KMH[k]:g} mph")
        with c3:
            rope_k = st.selectbox("Rope", list(co.ROPE_LENGTHS_M), key="m3d_rope", on_change=_pass_changed,
                                  format_func=lambda k: f"{k} · {co.ROPE_LENGTHS_M[k]:g} m")
        with c4:
            b1 = st.selectbox("Buoy 1 is turn #", b1_opts, key="m3d_b1", on_change=_pass_changed,
                              format_func=lambda v: v if v == "Auto" else f"turn {v}",
                              help="Auto finds the buoys from the turn timing. Pick a number if it guessed wrong.")
        st.caption("Saved for this recording in annotations/ (your own data)." if persist else
                   "Kept for this session only (demo data or an uploaded file).")
    rope_m = co.ROPE_LENGTHS_M[rope_k]
    if len(phases) and (on_water is not False or b1 != "Auto"):
        phases = co.assign_buoys(phases, float(speed), None if b1 == "Auto" else int(b1) - 1)
    else:
        phases["buoy"] = [""] * len(phases)
    has_buoys = any(str(b) for b in phases["buoy"])
    bl = [i for i, b in enumerate(phases["buoy"]) if str(b)]
    labels = []
    for i, b in enumerate(phases["buoy"]):
        if str(b):
            labels.append(str(b))
        elif has_buoys and i < bl[0]:
            labels.append("Before gate" if not labels.count("Before gate") else f"Before gate {i + 1}")
        elif has_buoys and i > bl[-1]:
            labels.append("After exit" if not labels.count("After exit") else f"After exit {i + 1}")
        else:
            labels.append(f"Turn {i + 1}")
    path = pd.DataFrame()
    bdf = pd.DataFrame()
    if has_buoys:
        try:
            path, bdf = co.course_path(motion, phases, float(speed), rope_m)
        except Exception as e:                      # an estimate must never break the page
            st.caption(f"Course path could not be estimated ({type(e).__name__}).")
    if len(phases):
        phases["pre_turn_decel_g"] = m3.pre_turn_decel_g(motion, phases)
        phases["width_at_buoy_m"] = np.nan
        phases["passed_outside"] = ""
        for b in bdf.itertuples():
            k = [i for i, x in enumerate(phases["buoy"]) if str(x) == str(b.buoy)]
            if k:
                phases.loc[k[0], "width_at_buoy_m"] = b.width_at_buoy_m
                phases.loc[k[0], "passed_outside"] = b.outside

    # ---- chips
    chips = []
    if is_demo() or any("DEMO_DATA" in m for m in rec.messages):
        chips.append(("WARN", "SYNTHETIC — demo data, not measured"))
    if demo_mount:
        chips.append(("OK", "Mounting: from DEMO_mount_cal.csv (SYNTHETIC)"))
    elif use_R is None:
        chips.append(("WARN", "Mounting: axes uncalibrated (Calibrate page)"))
    else:
        chips.append(("OK", "Mounting: calibrated"))
    chips.append(("INFO", "Estimate"))
    if on_water is True:
        chips.append(("INFO", "On-water pass"))
    elif on_water is False:
        chips.append(("INFO", "Bench recording: no buoys"))
    with chip_slot:
        chip_row(chips)
    if use_R is None and not demo_mount:
        st.caption("Angles are only right if the board sits with its X axis forward, Y to the skier's left and Z up.")
    if skipped_seeds > 0:
        st.caption(f"{skipped_seeds} turn{'s' if skipped_seeds != 1 else ''} could not be measured "
                   "(no clear rotation peak or window), so they are missing below.")
    if len(phases) and (phases["window_source"] == "lobe_open").any():
        st.caption("Some turns have no edge change on one side; their pre-turn / exit angle is left blank.")
    if manual:
        st.caption("Manual-events mode: using the SAVED hand-marked turns (unsaved edits on Analyze are not seen here).")

    # ---- buoy selector
    sel_opts = ["All"] + labels
    if ss.get("m3d_buoy") not in sel_opts:
        ss["m3d_buoy"] = "All"
    pick_b = "All"
    if labels:
        pick_b = st.pills("Buoy" if has_buoys else "Turn", sel_opts, selection_mode="single", key="m3d_buoy",
                          label_visibility="collapsed")
    buoy = pick_b or "All"
    bi = labels.index(buoy) if buoy in labels else None
    brow = phases.iloc[bi] if bi is not None else None

    if not present():
        with st.expander("How to read this page"):
            st.markdown(
                "- Each buoy turn has **two parts**: the **pre-turn** (the ski rolls onto the new edge and arcs gently "
                "in toward the buoy) and the **true turn** (you sink down and the ski comes round). The turn is "
                "measured from the **knee**, where the rotation starts to speed up, not from the edge change.\n"
                "- The ski's tilt and heading are rebuilt from the **gyroscopes**; the accelerometer only keeps "
                "\"which way is up\" from drifting.\n"
                "- A ski on edge turns about the **world vertical**, which the ski-frame yaw rate only partly sees, "
                "so the page compares the two (*turn angle* vs *yaw-only*).\n"
                "- **Limits:** orientation is good for seconds up to about a minute; heading is relative to the start "
                "and drifts slowly (no compass is used); the course map and the position sketch are rough. "
                "Everything here is an estimate, not a measurement.\n"
                "- 3D view: the ski sits at the centre of a water plane; the coloured line is where its nose pointed "
                "(dark = early). x = nose direction at the START, z = up. Orientation only, the board does not move.")

    table = m3.turn_table(motion, events)
    truth = _truth_for(path_for_meta if up is None else None, rec)
    synth = bool(is_demo() or any("DEMO_DATA" in m for m in rec.messages))

    tabs = st.tabs(["Turn by turn", "Course map", "Compare buoys", "Advice", "Charts", "Table"])

    # ================================================================= Turn by turn
    with tabs[0]:
        if len(phases) and brow is None:
            number_tiles([
                ("Turns", str(len(phases)), None, "How many turns were found."),
                ("Mean turn angle (°)", fmt_angle(phases["turn_angle_abs_deg"].mean()), None,
                 "How far the ski turns about the vertical from the knee to the end of the fast rotation."),
                ("Yaw-only would say (°)", fmt_angle(phases["yaw_only_angle_deg"].abs().mean()), None,
                 "What the ski-frame yaw rate alone adds up to; smaller when the ski is on edge."),
                ("Mean peak edge (°)", fmt_angle(phases["peak_edge_deg"].abs().mean()), None,
                 "How far the ski is rolled onto its edge at the deepest point of a turn."),
            ])
        left, right = st.columns([3, 1.4], gap="medium")
        with left:
            if brow is not None:
                t0b, t1b = float(brow["t_cycle_start_s"]) - 0.1, float(brow["t_cycle_end_s"]) + 0.1
            else:
                t0b, t1b = w0, w1
            view = st.radio("View", VIEW_NAMES, horizontal=True, key="m3d_view", label_visibility="collapsed",
                            help="Camera for the 3D view: from behind and above, straight above, or from the side. "
                                 "You can also drag to rotate.")
            fig3d, nfr = build_3d_figure(motion, t0b, t1b, ski_name, view or "Behind")
            if fig3d is None:
                st.warning("Not enough valid data in this window for a 3D view.")
            else:
                show_fig(fig3d)
                st.caption((f"{buoy if not buoy.isdigit() else 'Buoy ' + buoy}: from the edge change before it to the next "
                            "edge change. " if brow is not None else "")
                           + f"Ski: {ski_name}. Drag to rotate. Line = where the nose pointed (dark = early).")
                present_caption("Press Play to watch the ski tip onto its edge and swing round.")
        with right:
            if len(phases) == 0:
                st.caption("No turns found with these settings.")
            elif brow is not None:
                _buoy_tiles(brow, use_R is not None, truth)
            elif sel is not None and (phases["event_id"] == int(sel.event_id)).any():
                row = phases[phases["event_id"] == int(sel.event_id)].iloc[0]
                ta_, yo = float(row["turn_angle_abs_deg"]), float(row["yaw_only_angle_deg"])
                short = (1 - abs(yo) / ta_) * 100 if ta_ > 1e-9 else float("nan")
                rows_ = [("Turn angle (°)", _f(ta_)), ("Pre-turn (°)", _f(abs(row["pre_turn_angle_deg"]))),
                         ("Pre-turn (s)", _f(row["pre_turn_duration_s"], 2)), ("Exit (°)", _f(abs(row["exit_angle_deg"]))),
                         ("Yaw-only (°)", _f(abs(yo))), ("Yaw-only shortfall (%)", _f(short)),
                         ("Peak edge angle (°)", _f(abs(row["peak_edge_deg"]))),
                         ("Peak rate (°/s)", _f(abs(row["peak_heading_rate_dps"])))]
                tv = _truth_value(truth, row)
                if np.isfinite(tv):
                    rows_.insert(1, ("SYNTHETIC truth (°)", _f(tv)))
                st.markdown(_card(f"Turn {win_choice}", rows_, "Turn angle = from the knee to the end of the fast "
                                  "rotation. Pick a buoy above to see its cycle."), unsafe_allow_html=True)
            else:
                ta_m = phases["turn_angle_abs_deg"].mean()
                yo_m = phases["yaw_only_angle_deg"].abs().mean()
                st.markdown(_card("Whole recording", [
                    ("Recording length (s)", _f(t_all[1] - t_all[0], 1)), ("Turns found", str(len(phases))),
                    ("Mean turn angle (°)", _f(ta_m)), ("Mean yaw-only (°)", _f(yo_m)),
                    ("Mean yaw-only shortfall (%)", _f((ta_m - yo_m) / ta_m * 100 if ta_m > 1e-9 else float("nan"))),
                    ("Mean peak edge (°)", _f(phases["peak_edge_deg"].abs().mean())),
                    ("Mean turn duration (s)", _f(phases["turn_duration_s"].mean(), 2))],
                    "Pick a buoy / turn above, or one turn under Window."), unsafe_allow_html=True)
        if brow is not None:
            section_title(f"{'Buoy ' + buoy if buoy.isdigit() else buoy}: heading rate and phases",
                          "Black = how fast the ski really swings round. Thin orange = what the ski-frame yaw rate sees.")
            show_fig(_buoy_rate_chart(motion, brow))
            section_title("Edge angle and nose pitch")
            show_fig(_buoy_edge_chart(motion, brow))
            if use_R is None:
                st.caption("The mounting is not calibrated, so edge and nose pitch are not meaningful here "
                           "(Calibrate page).")
            else:
                st.caption("Edge: + = right edge down. Nose pitch: + = nose up.")
            report = _advice(phases, ski_name, speed, rope_m, use_R is not None, synth, on_water)
            items = [it for it in report.items if it.turn_index == bi]
            if items:
                section_title(f"Advice for {buoy}", "Experimental; see the Advice tab for the caveats.")
                st.markdown("".join(_advice_card(it) for it in items), unsafe_allow_html=True)
        elif len(phases) == 0:
            st.info("No turns found. Try the other 'Find turns from' option or lower the thresholds on Analyze.")

    # ================================================================= Course map
    with tabs[1]:
        if len(path) and has_buoys:
            st.markdown(f'<span style="color:{TOKENS["warn_text"]};font-weight:600">Estimated path — rope model '
                        'corrected at each wake crossing; not GPS.</span>' + (' <b>SYNTHETIC data.</b>' if synth else ""),
                        unsafe_allow_html=True)
            zoom = False
            c_z, c_s, c_o = st.columns([2, 3, 3])
            with c_z:
                if brow is not None:
                    zoom = st.toggle("Zoom to the selected buoy", value=True, key="m3d_zoom")
            zoomed = bool(zoom and brow is not None)
            with c_s:
                scale_pick = st.radio("Sideways scale", ["×3 (easier to read)", "True scale"], horizontal=True,
                                      key="m3d_scale", disabled=zoomed,
                                      help="×3 draws the sideways axis three times larger so the path between buoys is "
                                           "easy to see; angles look steeper than they are. A zoomed buoy is always true scale.")
            ua = str(getattr(st.context, "headers", {}).get("User-Agent", "")).lower()
            with c_o:
                orient = st.radio("Course runs", ["Across the screen", "Down the screen"], horizontal=True,
                                  key="m3d_orient", index=1 if ("mobile" in ua or "android" in ua) else 0,
                                  help="Down the screen suits a phone: the long course fits the tall screen.")
            stretch = 3.0 if (str(scale_pick).startswith("×3") and not zoomed) else 1.0
            if stretch > 1:
                chip_row([("WARN", f"Sideways stretched ×{stretch:g}: angles look steeper than they are")])
            show_fig(_course_map(path, bdf, phases, labels, buoy, zoom, stretch, str(orient).startswith("Down")))
            for a_, b_ in _unreliable_spans(path):
                st.caption(f"The path from {a_:.0f} to {b_:.0f} m along the course could not be fixed to the centre "
                           "line, so it is less reliable (dotted amber line).")
            st.caption(("Sideways axis stretched ×3 (choose True scale to compare angles). " if stretch > 1
                        else "To scale (1 m is the same on both axes). ")
                       + f"Course: gate to buoy 1 = 27 m, buoy to buoy = 41 m, "
                       f"buoys {co.SKIER_BUOY_OFFSET_M} m from the centre line. Boat {speed} km/h, rope {rope_k} "
                       f"({rope_m:g} m). Blue = pre-turn, orange = true turn, green = exit; diamonds = the knee. "
                       "Numbers = estimated width at each buoy. Buoy 1 is on the skier's left.")
        elif on_water is False and not has_buoys:
            st.info("The course map needs an on-water pass; bench recordings have no buoys.")
        elif len(phases) == 0:
            st.info("No turns were found, so no course map.")
        else:
            st.info("No buoys were recognised. The map needs turns about one buoy interval apart; pick which "
                    "turn is buoy 1 under Pass settings, or check the boat speed.")

    # ================================================================= Compare buoys
    with tabs[2]:
        if len(phases) < 2:
            st.info("Need at least two turns to compare.")
        else:
            section_title("Every turn's heading rate, lined up at the knee",
                          "Time 0 is when each turn starts. Rotation in the turn's own direction is drawn upward. "
                          "Blue = left turns, orange = right turns" + (f"; {buoy} is drawn thick." if brow is not None else "."))
            show_fig(_compare_chart(motion, phases, labels, buoy))
            present_caption("Curves that sit on top of each other mean repeatable turns.")

    # ================================================================= Advice
    with tabs[3]:
        _advice_tab(phases, labels, ski_name, speed, rope_m, use_R is not None, synth, on_water)

    # ================================================================= Charts
    with tabs[4]:
        sub = st.tabs(["Yaw vs heading rate", "Heading", "Edge angle"])
        with sub[0]:
            show_fig(_lines(motion, [("yaw_rate_body_dps", "ski-frame yaw rate", TOKENS["right"], None),
                                     ("heading_rate_dps", "world heading rate", TOKENS["signal"], None),
                                     ("pitch_rate_body_dps", "ski-frame pitch rate", TOKENS["left"], "dot")],
                            "rate (°/s)", events, window=xrange))
            st.caption("On edge, the true heading rate (black) is taller than the yaw rate turn detection uses (orange).")
            present_caption("The black line is how fast the ski really swings round; the orange line is what the "
                            "ski-frame yaw sensor sees. They differ most when the ski is tipped on edge.")
        with sub[1]:
            show_fig(_lines(motion, [("heading_deg", "world heading (this page)", TOKENS["signal"], None),
                                     (lambda m: tl.df["yaw_rel_deg"].reindex(m.index), "Analyze yaw_rel estimate", TOKENS["left"], "dot"),
                                     (_cum_yaw, "integral of ski-frame yaw rate", TOKENS["right"], "dash")],
                            "heading (°), 0 = start", events, window=xrange))
            st.caption("The dashed line falls short of the black line whenever the ski is on edge.")
            present_caption("How far the nose has swung since the start.")
        with sub[2]:
            show_fig(_lines(motion, [("edge_deg", "edge angle", TOKENS["signal"], None)], "edge angle (°)", events,
                            window=xrange))
            st.caption("Rolled over relative to the horizontal; positive = right edge down.")
            present_caption("How far the ski is rolled over; the sign flips from one turn to the next.")
        if not present():
            with st.expander("Rough path sketch (experimental)"):
                if sel is None:
                    st.caption("Choose a single turn in 'Window' above to see a rough top view and side view.")
                else:
                    pth, info = m3.short_path(motion, float(sel.t_start_s), float(sel.t_end_s))
                    if pth.empty:
                        st.caption("Not enough valid data for a path in this turn.")
                    else:
                        top, side = _path_figs(pth)
                        p1, p2 = st.columns(2)
                        with p1:
                            st.markdown("Top view (x-y)")
                            show_fig(top)
                        with p2:
                            st.markdown("Side view (x-z)")
                            show_fig(side)
                        st.caption(f"ROUGH: drifts within seconds (0.01 g of error grows to about {info['error_m']:.2f} m "
                                   f"over this {info['duration_s']:.1f} s turn). Colour = time; green diamond = start.")

    # ================================================================= Table
    with tabs[5]:
        st.markdown("##### Per-turn comparison")
        if phases.empty:
            st.caption("No turns found with these settings.")
        else:
            ph = phases
            ta_ = ph["turn_angle_abs_deg"]
            tt_ = pd.DataFrame({
                "Turn": labels,
                "Direction": ph["direction"],
                "Turn angle (°)": ta_,
                "Pre-turn (°)": ph["pre_turn_angle_deg"].abs(), "Pre-turn (s)": ph["pre_turn_duration_s"],
                "Exit (°)": ph["exit_angle_deg"].abs(), "Cycle (°)": ph["cycle_angle_deg"].abs(),
                "Yaw-only (°)": ph["yaw_only_angle_deg"].abs(),
                "Yaw-only shortfall (%)": ((1 - ph["yaw_only_angle_deg"].abs() / ta_.where(ta_ > 1e-9)) * 100).clip(0, 100),
                "Peak heading rate (°/s)": ph["peak_heading_rate_dps"].abs(),
                "Peak edge angle (°)": ph["peak_edge_deg"], "Max |nose pitch| (°)": ph["peak_nose_pitch_deg"].abs(),
                "Pre-turn braking (g)": ph["pre_turn_decel_g"],
                "Turn start (s)": ph["t_turn_start_s"], "Turn end (s)": ph["t_turn_end_s"],
                "Knee quality": ph["knee_quality"], "Start method": ph["start_method"], "Window source": ph["window_source"]})
            old = table.set_index("event_id")
            tt_["Heading change, whole lobe (°)"] = ph["event_id"].map(old["heading_change_deg"]).abs().to_numpy()
            tt_["Window id"] = [next((k for k, r in tid.items() if int(r.event_id) == int(i)), str(i)) for i in ph["event_id"]]
            default_cols = ["Turn", "Direction", "Turn angle (°)", "Pre-turn (s)", "Yaw-only shortfall (%)",
                            "Peak heading rate (°/s)", "Peak edge angle (°)"]
            course_truth = bool(truth) and "true_turn_heading_change_deg" in truth[0]
            if truth:
                tv = [_truth_value(truth, ph.iloc[k]) for k in range(len(ph))]
                pos = list(tt_.columns).index("Turn angle (°)" if course_truth else "Cycle (°)") + 1
                tt_.insert(pos, "SYNTHETIC truth (°)", tv)
                default_cols.insert(3, "SYNTHETIC truth (°)")
                if not course_truth:
                    default_cols.insert(3, "Cycle (°)")
            show_all = False
            if not present():
                show_all = st.toggle("Show all columns", key="m3d_allcols")
            cfgc = {c: st.column_config.NumberColumn(c, format="%.0f") for c in tt_.columns if tt_[c].dtype.kind == "f"}
            cfgc["Yaw-only shortfall (%)"] = st.column_config.ProgressColumn(
                "Yaw-only shortfall (%)", min_value=0, max_value=100, format="%.0f%%",
                help="Share of the true-turn angle that the ski-frame yaw rate misses.")
            for c in ("Pre-turn (s)", "Turn start (s)", "Turn end (s)", "Knee quality", "Pre-turn braking (g)"):
                cfgc[c] = st.column_config.NumberColumn(c, format="%.2f")
            show_df(tt_.round(2), hide_index=True, column_config=cfgc,
                    column_order=list(tt_.columns) if show_all else default_cols)
            st.caption("Turn angle = heading change from the knee (the skier's sink) to the end of the fast rotation. "
                       "Yaw-only shortfall = the share of that turn the ski-frame yaw rate does not see (about 23 % at 40° on edge)."
                       + ((" SYNTHETIC truth = the designed true-turn heading change." if course_truth else
                           " SYNTHETIC truth = the designed whole-turn yaw change from the demo generator; compare with Cycle (°).")
                          if truth else ""))


page_motion3d()
