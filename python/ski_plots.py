"""
ski_plots.py - all the charts (Plotly, interactive: zoom, pan, hover for exact values).

Colour use follows one rule everywhere: the SAME axis always has the SAME colour,
and colour is never the only cue (every trace is named in the legend and shows its
value on hover).  Palette = the first three slots of a CVD-checked categorical set.
    yaw   (rotation about the ski's vertical axis)      -> blue
    roll  (rotation about the ski's long axis)          -> orange
    pitch (rotation about the ski's lateral axis)       -> aqua
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

LIGHT = dict(bg="#fcfcfb", text="#0b0b0b", muted="#52514e", grid="#e6e5e1", shade="#8a8984",
             yaw="#2a78d6", roll="#eb6834", pitch="#1baf7a", other="#6250d6", warn="#d03b3b")
DARK = dict(bg="#1a1a19", text="#f0efec", muted="#c3c2b7", grid="#34332f", shade="#9c9b94",
            yaw="#3987e5", roll="#d95926", pitch="#199e70", other="#9085e9", warn="#e66767")
LABEL = {"yaw": "yaw rate (about ski Z, vertical)", "roll": "roll rate (about ski X, long axis)",
         "pitch": "pitch rate (about ski Y, lateral)"}


def pal(dark=False):
    return DARK if dark else LIGHT


def _style(fig, dark, height, title=None):
    p = pal(dark)
    fig.update_layout(
        height=height, paper_bgcolor=p["bg"], plot_bgcolor=p["bg"], font=dict(color=p["text"], size=13),
        title=dict(text=title, font=dict(size=15)) if title else None,
        margin=dict(l=60, r=20, t=50 if title else 20, b=45), hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0, font=dict(size=12)),
    )
    fig.update_xaxes(gridcolor=p["grid"], zeroline=False, linecolor=p["grid"])
    fig.update_yaxes(gridcolor=p["grid"], zeroline=True, zerolinecolor=p["grid"], linecolor=p["grid"])
    return fig


def _shade_events(fig, events, dark, rows):
    p = pal(dark)
    for _, e in events.iterrows():
        for r in rows:
            fig.add_vrect(x0=e["t_start_s"], x1=e["t_end_s"], fillcolor=p["shade"], opacity=0.16,
                          line_width=0, row=r, col=1)
        tag = {"left": "L", "right": "R"}.get(str(e.get("direction", "")), "")
        fig.add_annotation(x=(e["t_start_s"] + e["t_end_s"]) / 2, y=1.0, yref="paper", yanchor="bottom",
                           text=f"{tag}{int(e['event_id'])}", showarrow=False,
                           font=dict(size=11, color=p["muted"]))


def fig_overview(tl, events, dark=False, show_orientation=True, show_raw=False):
    d, p = tl.df, pal(dark)
    rows = 4 if show_orientation else 3
    titles = ["Angular rate, ski frame [deg/s]", "Acceleration, ski frame [g]",
              "Magnitudes: |angular rate| [deg/s] and |acceleration| [g]"]
    if show_orientation:
        titles.append("Orientation ESTIMATE [deg] (see caveats)")
    fig = make_subplots(rows=rows, cols=1, shared_xaxes=True, vertical_spacing=0.05, subplot_titles=titles,
                        specs=[[{}], [{}], [{"secondary_y": True}]] + ([[{}]] if show_orientation else []))
    for ax in ("yaw", "roll", "pitch"):
        if show_raw:
            fig.add_trace(go.Scattergl(x=d["t_s"], y=d[f"{ax}_rate_raw_dps"], name=f"{ax} (unfiltered)",
                                       line=dict(color=p[ax], width=1), opacity=0.35, legendgroup=ax,
                                       showlegend=False), row=1, col=1)
        fig.add_trace(go.Scattergl(x=d["t_s"], y=d[f"{ax}_rate_dps"], name=LABEL[ax],
                                   line=dict(color=p[ax], width=2), legendgroup=ax), row=1, col=1)
    names = {"long": "forward (ski X)", "lat": "left (ski Y)", "vert": "up (ski Z)"}
    cols = {"long": p["roll"], "lat": p["pitch"], "vert": p["yaw"]}
    for ax in ("long", "lat", "vert"):
        fig.add_trace(go.Scattergl(x=d["t_s"], y=d[f"a_{ax}_g"], name=f"accel {names[ax]}",
                                   line=dict(color=cols[ax], width=2)), row=2, col=1)
    fig.add_trace(go.Scattergl(x=d["t_s"], y=d["omega_mag_dps"], name="|angular rate| [deg/s]",
                               line=dict(color=p["yaw"], width=2)), row=3, col=1, secondary_y=False)
    fig.add_trace(go.Scattergl(x=d["t_s"], y=d["a_mag_g"], name="|acceleration| [g]",
                               line=dict(color=p["other"], width=2, dash="dot")), row=3, col=1, secondary_y=True)
    if show_orientation:
        fig.add_trace(go.Scattergl(x=d["t_s"], y=d["roll_deg"], name="roll estimate",
                                   line=dict(color=p["roll"], width=2)), row=4, col=1)
        fig.add_trace(go.Scattergl(x=d["t_s"], y=d["pitch_deg"], name="pitch estimate",
                                   line=dict(color=p["pitch"], width=2)), row=4, col=1)
        fig.add_trace(go.Scattergl(x=d["t_s"], y=d["yaw_rel_deg"], name="yaw, RELATIVE (drifts)",
                                   line=dict(color=p["yaw"], width=2, dash="dash")), row=4, col=1)
    if len(events):
        _shade_events(fig, events, dark, list(range(1, rows + 1)))
    fig.update_xaxes(title_text="time since START [s]", row=rows, col=1)
    _style(fig, dark, 220 * rows + 140)
    # This legend wraps onto two rows: lift it above the turn labels and the first panel title.
    fig.update_layout(margin_t=95, legend_y=1.0 + 40 / (220 * rows))
    fig.update_annotations(font_size=12)
    return fig


def fig_event_zoom(tl, e, context_s=1.0, dark=False):
    d, p = tl.df, pal(dark)
    t0, t1 = e["t_start_s"] - context_s, e["t_end_s"] + context_s
    w = d[(d["t_s"] >= t0) & (d["t_s"] <= t1)]
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.07,
                        subplot_titles=["Angular rate [deg/s]  (solid = filtered, faint = unfiltered)",
                                        "Angular acceleration estimate [deg/s^2] (noise-sensitive)",
                                        "Acceleration, ski frame [g]"])
    for ax in ("yaw", "roll", "pitch"):
        fig.add_trace(go.Scatter(x=w["t_s"], y=w[f"{ax}_rate_raw_dps"], line=dict(color=p[ax], width=1),
                                 opacity=0.35, showlegend=False, legendgroup=ax, hoverinfo="skip"), row=1, col=1)
        fig.add_trace(go.Scatter(x=w["t_s"], y=w[f"{ax}_rate_dps"], name=ax,
                                 line=dict(color=p[ax], width=2), legendgroup=ax), row=1, col=1)
        fig.add_trace(go.Scatter(x=w["t_s"], y=w[f"{ax}_acc_dps2"], name=f"{ax} ang. acc.",
                                 line=dict(color=p[ax], width=2), legendgroup=ax, showlegend=False), row=2, col=1)
    cols = {"long": p["roll"], "lat": p["pitch"], "vert": p["yaw"]}
    for ax in ("long", "lat", "vert"):
        fig.add_trace(go.Scatter(x=w["t_s"], y=w[f"a_{ax}_raw_g"], line=dict(color=cols[ax], width=1),
                                 opacity=0.35, showlegend=False, hoverinfo="skip"), row=3, col=1)
        fig.add_trace(go.Scatter(x=w["t_s"], y=w[f"a_{ax}_g"], name=f"a {ax}", line=dict(color=cols[ax], width=2)),
                      row=3, col=1)
    for r in (1, 2, 3):
        fig.add_vrect(x0=e["t_start_s"], x1=e["t_end_s"], fillcolor=p["shade"], opacity=0.16, line_width=0,
                      row=r, col=1)
    # mark the peak of each rate inside the event
    inside = w[(w["t_s"] >= e["t_start_s"]) & (w["t_s"] <= e["t_end_s"])]
    for ax in ("yaw", "roll", "pitch"):
        if len(inside) and inside[f"{ax}_rate_dps"].notna().any():
            i = inside[f"{ax}_rate_dps"].abs().idxmax()
            fig.add_trace(go.Scatter(x=[inside.loc[i, "t_s"]], y=[inside.loc[i, f"{ax}_rate_dps"]], mode="markers",
                                     marker=dict(size=10, color=p[ax], line=dict(width=2, color=p["bg"])),
                                     name=f"peak {ax}: {inside.loc[i, f'{ax}_rate_dps']:.0f} deg/s",
                                     legendgroup=ax), row=1, col=1)
    fig.update_xaxes(title_text="time since START [s]", row=3, col=1)
    _style(fig, dark, 720)
    fig.update_annotations(font_size=12)
    return fig


def fig_profiles(phase, profiles, ids, dark=False, channel="yaw"):
    p = pal(dark)
    fig = go.Figure()
    col = p.get(channel, p["yaw"])
    if len(profiles) == 0:
        return _style(fig, dark, 360)
    mean = np.nanmean(profiles, axis=0)
    sd = np.nanstd(profiles, axis=0, ddof=1) if len(profiles) > 1 else np.zeros_like(mean)
    fig.add_trace(go.Scatter(x=np.r_[phase, phase[::-1]], y=np.r_[mean + sd, (mean - sd)[::-1]], fill="toself",
                             fillcolor=col, opacity=0.18, line=dict(width=0), name="mean +/- 1 SD",
                             hoverinfo="skip"))
    for row, i in zip(profiles, ids):
        fig.add_trace(go.Scatter(x=phase, y=row, name=f"turn {i}", line=dict(color=p["muted"], width=1),
                                 opacity=0.6))
    fig.add_trace(go.Scatter(x=phase, y=mean, name="mean", line=dict(color=col, width=3)))
    fig.update_xaxes(title_text="% of detected event duration (0 = start, 100 = end)")
    fig.update_yaxes(title_text="rate [deg/s], direction-normalised (peak points up)")
    return _style(fig, dark, 380)


def fig_raw_inspector(df, dark=False):
    """RAW sensor-frame data exactly as logged (no bias, no rotation, no filter) + flags."""
    p = pal(dark)
    t = df["t_ms"] / 1000.0
    fig = make_subplots(rows=4, cols=1, shared_xaxes=True, vertical_spacing=0.05,
                        subplot_titles=["Gyroscope, RAW sensor axes [deg/s]", "Accelerometer, RAW sensor axes [g]",
                                        "Magnetometer, RAW sensor axes [uT] (informational)",
                                        "Row-to-row time step [ms] and flagged rows"])
    cols = [p["yaw"], p["roll"], p["pitch"]]
    for c, nm, colr in zip(("gx_dps", "gy_dps", "gz_dps"), ("gx", "gy", "gz"), cols):
        fig.add_trace(go.Scattergl(x=t, y=df[c], name=nm, line=dict(color=colr, width=1.5), legendgroup="g"), row=1, col=1)
    for c, nm, colr in zip(("ax_g", "ay_g", "az_g"), ("ax", "ay", "az"), cols):
        fig.add_trace(go.Scattergl(x=t, y=df[c], name=nm, line=dict(color=colr, width=1.5), legendgroup="a"), row=2, col=1)
    for c, nm, colr in zip(("mx_uT", "my_uT", "mz_uT"), ("mx", "my", "mz"), cols):
        if c in df:
            fig.add_trace(go.Scattergl(x=t, y=df[c], name=nm, line=dict(color=colr, width=1.5), legendgroup="m"), row=3, col=1)
    dt = t.diff() * 1000
    fig.add_trace(go.Scattergl(x=t, y=dt, name="dt [ms]", mode="lines+markers", marker=dict(size=3),
                               line=dict(color=p["muted"], width=1)), row=4, col=1)
    if "flags" in df:
        fl = df[df["flags"].fillna(0).astype(int) != 0]
        if len(fl):
            fig.add_trace(go.Scatter(x=fl["t_ms"] / 1000.0, y=[float(np.nanmax(dt) if dt.notna().any() else 10)] * len(fl),
                                     mode="markers", name="flagged row", marker=dict(size=9, symbol="x", color=p["warn"]),
                                     text=[f"flags={int(f)}" for f in fl["flags"]]), row=4, col=1)
    fig.update_xaxes(title_text="time since START [s]", row=4, col=1)
    return _style(fig, dark, 900)


def fig_filter_sensitivity(sens, dark=False, channel="yaw"):
    p = pal(dark)
    fig = go.Figure()
    for eid, g in sens.groupby("event_id"):
        fig.add_trace(go.Scatter(x=g["cutoff_hz"], y=g["peak_rate_dps"].abs(), name=f"turn {eid}",
                                 mode="lines+markers", line=dict(width=2)))
    fig.update_xaxes(title_text="low-pass cutoff [Hz]")
    fig.update_yaxes(title_text="|peak rate| inside the event [deg/s]")
    return _style(fig, dark, 340)


def fig_mount_poses(df, segments, dark=False):
    p = pal(dark)
    t = df["t_ms"] / 1000.0
    fig = go.Figure()
    for c, colr in zip(("ax_g", "ay_g", "az_g"), (p["yaw"], p["roll"], p["pitch"])):
        fig.add_trace(go.Scattergl(x=t, y=df[c], name=c, line=dict(color=colr, width=2)))
    for k, s in enumerate(segments, start=1):
        fig.add_vrect(x0=s.t0, x1=s.t1, fillcolor=p["shade"], opacity=0.18, line_width=0,
                      annotation_text=f"still {k}", annotation_position="top left")
    fig.update_xaxes(title_text="time [s]")
    fig.update_yaxes(title_text="raw accelerometer [g]")
    return _style(fig, dark, 360)


def fig_timing(df, nominal_hz, dark=False):
    p = pal(dark)
    t = df["t_ms"] / 1000.0
    dt = t.diff() * 1000
    fig = go.Figure()
    fig.add_trace(go.Scattergl(x=t, y=dt, mode="markers", marker=dict(size=4, color=p["yaw"]), name="dt between rows [ms]"))
    if nominal_hz:
        fig.add_hline(y=1000 / nominal_hz, line=dict(color=p["muted"], width=1, dash="dash"),
                      annotation_text="nominal", annotation_position="top left")
        fig.add_hline(y=1500 / nominal_hz, line=dict(color=p["warn"], width=1, dash="dot"),
                      annotation_text="1.5 x nominal = counted as a gap", annotation_position="top left")
    fig.update_xaxes(title_text="time since START [s]")
    fig.update_yaxes(title_text="dt [ms]")
    return _style(fig, dark, 300)


def fig_trend(turns, metric, order, dark=False, ylabel=None):
    """One box+points per session file, in the given order."""
    p = pal(dark)
    fig = go.Figure()
    for i, f in enumerate(order):
        g = turns[turns["file"] == f]
        if g.empty or metric not in g:
            continue
        v = g[metric].abs() if metric.startswith("peak_") and "rate" in metric else g[metric]
        fig.add_trace(go.Box(y=v, name=f, boxpoints="all", jitter=0.4, pointpos=0, marker=dict(color=p["yaw"], size=6),
                             line=dict(color=p["muted"]), fillcolor="rgba(0,0,0,0)", boxmean=True,
                             hovertext=[f"turn {int(x)}" for x in g["event_id"]]))
    fig.update_yaxes(title_text=ylabel or metric)
    fig.update_layout(showlegend=False)
    return _style(fig, dark, 400)
