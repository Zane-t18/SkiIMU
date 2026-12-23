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
    fig.update_xaxes(gridcolor=p["grid"], zeroline=False, linecolor=p["grid"], automargin=True)
    fig.update_yaxes(gridcolor=p["grid"], zeroline=True, zerolinecolor=p["grid"], linecolor=p["grid"], automargin=True)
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
            fig.add_trace(go.Scatter(x=d["t_s"], y=d[f"{ax}_rate_raw_dps"], name=f"{ax} (unfiltered)",
                                       line=dict(color=p[ax], width=1), opacity=0.35, legendgroup=ax,
                                       showlegend=False), row=1, col=1)
        fig.add_trace(go.Scatter(x=d["t_s"], y=d[f"{ax}_rate_dps"], name=LABEL[ax],
                                   line=dict(color=p[ax], width=2), legendgroup=ax), row=1, col=1)
    names = {"long": "forward (ski X)", "lat": "left (ski Y)", "vert": "up (ski Z)"}
    cols = {"long": p["roll"], "lat": p["pitch"], "vert": p["yaw"]}
    for ax in ("long", "lat", "vert"):
        fig.add_trace(go.Scatter(x=d["t_s"], y=d[f"a_{ax}_g"], name=f"accel {names[ax]}",
                                   line=dict(color=cols[ax], width=2)), row=2, col=1)
    fig.add_trace(go.Scatter(x=d["t_s"], y=d["omega_mag_dps"], name="|angular rate| [deg/s]",
                               line=dict(color=p["yaw"], width=2)), row=3, col=1, secondary_y=False)
    fig.add_trace(go.Scatter(x=d["t_s"], y=d["a_mag_g"], name="|acceleration| [g]",
                               line=dict(color=p["other"], width=2, dash="dot")), row=3, col=1, secondary_y=True)
    if show_orientation:
        fig.add_trace(go.Scatter(x=d["t_s"], y=d["roll_deg"], name="roll estimate",
                                   line=dict(color=p["roll"], width=2)), row=4, col=1)
        fig.add_trace(go.Scatter(x=d["t_s"], y=d["pitch_deg"], name="pitch estimate",
                                   line=dict(color=p["pitch"], width=2)), row=4, col=1)
        fig.add_trace(go.Scatter(x=d["t_s"], y=d["yaw_rel_deg"], name="yaw, RELATIVE (drifts)",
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
    _style(fig, dark, 760)
    fig.update_layout(legend=dict(orientation="h", yanchor="top", y=-0.08, xanchor="left", x=0, font=dict(size=11)),
                      margin_t=40, margin_b=110)
    fig.update_annotations(font_size=11)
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
    fig.update_xaxes(title_text="% of turn duration")
    fig.update_yaxes(title_text="rate [deg/s], direction-normalised (peak points up)")
    _style(fig, dark, 420)
    fig.update_layout(legend=dict(orientation="h", yanchor="top", y=-0.28, xanchor="left", x=0, font=dict(size=11)),
                      margin_b=120)
    fig.update_yaxes(title_text="rate [deg/s], peak up", title_standoff=6)
    return fig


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
        fig.add_trace(go.Scatter(x=t, y=df[c], name=nm, line=dict(color=colr, width=1.5), legendgroup="g"), row=1, col=1)
    for c, nm, colr in zip(("ax_g", "ay_g", "az_g"), ("ax", "ay", "az"), cols):
        fig.add_trace(go.Scatter(x=t, y=df[c], name=nm, line=dict(color=colr, width=1.5), legendgroup="a"), row=2, col=1)
    for c, nm, colr in zip(("mx_uT", "my_uT", "mz_uT"), ("mx", "my", "mz"), cols):
        if c in df:
            fig.add_trace(go.Scatter(x=t, y=df[c], name=nm, line=dict(color=colr, width=1.5), legendgroup="m"), row=3, col=1)
    dt = t.diff() * 1000
    fig.add_trace(go.Scatter(x=t, y=dt, name="dt [ms]", mode="lines+markers", marker=dict(size=3),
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
    fig.update_yaxes(title_text="|peak rate| [deg/s]", title_standoff=6)
    _style(fig, dark, 380)
    fig.update_layout(legend=dict(orientation="h", yanchor="top", y=-0.28, xanchor="left", x=0, font=dict(size=11)),
                      margin_b=110)
    return fig


def fig_mount_poses(df, segments, dark=False):
    p = pal(dark)
    t = df["t_ms"] / 1000.0
    fig = go.Figure()
    for c, colr in zip(("ax_g", "ay_g", "az_g"), (p["yaw"], p["roll"], p["pitch"])):
        fig.add_trace(go.Scatter(x=t, y=df[c], name=c, line=dict(color=colr, width=2)))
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
    fig.add_trace(go.Scatter(x=t, y=dt, mode="markers", marker=dict(size=4, color=p["yaw"]), name="dt between rows [ms]"))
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


# =====================================================================================
# Redesign (2026-11) chart helpers. Pure Plotly, no streamlit.  Chart titles belong in
# the page (st.markdown), NOT in the figure, so nothing can overlap the turn-label row.
# =====================================================================================
TOKENS = dict(bg="#F4F6FA", surface="#FFFFFF", border="#E1E5EC", text="#141821", text2="#3A4250",
              muted="#525B69", left="#1F5FBF", left_band="#DCE7F7", left_text="#174A96",
              right="#C2570C", right_band="#FBE5D3", right_text="#9A4106",
              ok="#1E7A46", ok_bg="#E6F4EC", warn="#C08A00", warn_text="#6E4500", warn_bg="#FFF4DB",
              bad="#B42318", bad_bg="#FDECEA", grid="#EEF0F3", zero="#C9CED6", signal="#141821",
              left_sel="#B9D0F2", right_sel="#F6C9A3")
FONT_FAMILY = "Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
_TOP_MARGIN = 34          # px reserved above the plot for turn labels (L1, R2 ...)


def apply_template(fig, height=280, y_title=None, x_title="time since START (s)"):
    """Style `fig` with the SkiIMU look: white surface, light grid, zero line, Inter font,
    'x unified' hover with exact values, a top margin strip for turn labels, and the
    legend hidden when the figure has a single trace. Returns `fig`."""
    T = TOKENS
    n_traces = len(fig.data)
    fig.update_layout(
        height=height, paper_bgcolor=T["surface"], plot_bgcolor=T["surface"],
        font=dict(family=FONT_FAMILY, color=T["text"], size=13), title=None,
        margin=dict(l=58, r=14, t=_TOP_MARGIN + (28 if n_traces > 1 else 0), b=58),
        hovermode="x unified", showlegend=n_traces > 1,
        hoverlabel=dict(bgcolor="#FFFFFF", bordercolor=T["zero"], font=dict(family=FONT_FAMILY, size=13, color=T["text"])),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0, font=dict(size=12)),
    )
    # With a legend, it sits at y just above the plot (inside the extra 28 px), below the label row.
    if n_traces > 1:
        fig.update_layout(legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0,
                                      font=dict(size=12), yref="paper"))
    fig.update_xaxes(title_text=x_title, gridcolor=T["grid"], zeroline=False, linecolor=T["zero"],
                     showline=True, ticks="outside", tickcolor=T["zero"], automargin=True, title_standoff=8)
    fig.update_yaxes(title_text=y_title, automargin=True, title_standoff=8, gridcolor=T["grid"], zeroline=True, zerolinecolor=T["zero"],
                     zerolinewidth=1, linecolor=T["zero"], showline=False)
    return fig


def add_turn_bands(fig, events):
    """Shade each turn (blue = left, orange = right) and put its label (L1, R2, ...) in a row
    ABOVE the plot area (paper y > 1, inside the top margin). Returns `fig`."""
    T = TOKENS
    if events is None or len(events) == 0:
        return fig
    h = max(float(fig.layout.height or 280), 1.0)
    y_label = 1.0 + 4.0 / h            # a few px above the axis line
    # With a multi-trace legend the legend occupies the strip right above the plot; labels go higher.
    below = bool(getattr(fig.layout.meta, "get", lambda k, d=None: d)("legend_below", False)) \
        if isinstance(fig.layout.meta, dict) else False
    if len(fig.data) > 1 and not below:
        y_label = 1.0 + 30.0 / h
    for _, e in events.iterrows():
        left = str(e.get("direction", "")) == "left"
        right = str(e.get("direction", "")) == "right"
        fill = T["left_band"] if left else T["right_band"] if right else T["grid"]
        fig.add_vrect(x0=e["t_start_s"], x1=e["t_end_s"], fillcolor=fill, opacity=1.0,
                      line_width=0, layer="below")
        tag = "L" if left else "R" if right else ""
        fig.add_annotation(x=(e["t_start_s"] + e["t_end_s"]) / 2, y=y_label, xref="x", yref="paper",
                           yanchor="bottom", text=f"{tag}{int(e['event_id'])}", showarrow=False,
                           font=dict(size=12, color=T["left_text"] if left else T["right_text"] if right else T["muted"],
                                     family=FONT_FAMILY))
    return fig


def _sc(x, y, name, color, width=1.5, dash=None):
    return go.Scatter(x=x, y=y, name=name, mode="lines", line=dict(color=color, width=width, dash=dash),
                      hovertemplate="%{y:.3g}")


def fig_signal(tl, column, y_title, events, color=None, height=280):
    """One signal from `tl.df[column]` against t_s: line 1.5 px (default #141821), turn bands
    and labels from `events`, no legend. go.Scatter (not Scattergl)."""
    d = tl.df
    fig = go.Figure(_sc(d["t_s"], d[column], y_title, color or TOKENS["signal"]))
    apply_template(fig, height=height, y_title=y_title)
    return add_turn_bands(fig, events)


def _legend_below(fig):
    """Move the legend under the x-axis title and drop the extra top legend strip, so the
    turn-label row above the plot holds only labels."""
    h = float(fig.layout.height or 300)
    fig.update_layout(margin_t=_TOP_MARGIN, margin_b=95,
                      legend=dict(orientation="h", yanchor="top", y=-(70.0 / h), xanchor="left", x=0,
                                  font=dict(size=12), yref="paper"))
    # add_turn_bands raises labels for multi-trace figures; restore the low label row.
    fig.layout.meta = dict(legend_below=True)


def fig_accel_axes(tl, events, height=300):
    """Acceleration in the ski frame: a_long_g (forward), a_lat_g (left), a_vert_g (up), with a
    horizontal legend between the plot and the turn-label row."""
    d = tl.df
    fig = go.Figure()
    for col, name, colr in (("a_long_g", "forward (ski X)", TOKENS["signal"]),
                            ("a_lat_g", "left (ski Y)", TOKENS["left"]),
                            ("a_vert_g", "up (ski Z)", TOKENS["right"])):
        fig.add_trace(_sc(d["t_s"], d[col], name, colr))
    apply_template(fig, height=height, y_title="acceleration, ski frame (g)")
    _legend_below(fig)
    return add_turn_bands(fig, events)


def fig_orientation(tl, events, calibrated: bool, height=300):
    """Roll and pitch ESTIMATES (deg) on one go.Scatter chart. Relative yaw is NOT drawn here (use
    fig_signal(tl, 'yaw_rel_deg', ...)). Pages should add the caveat text; when `calibrated` is False
    that is 'axes uncalibrated - no mounting file'. `calibrated` only adds a note to the y title."""
    d = tl.df
    fig = go.Figure()
    fig.add_trace(_sc(d["t_s"], d["roll_deg"], "roll estimate", TOKENS["signal"]))
    fig.add_trace(_sc(d["t_s"], d["pitch_deg"], "pitch estimate", TOKENS["muted"], dash="dash"))
    apply_template(fig, height=height,
                   y_title="Angle (°)")
    _legend_below(fig)
    return add_turn_bands(fig, events)


def fig_still_segments(df, segments, height=320):
    """Raw accelerometer (ax_g, ay_g, az_g) with the still segments shaded and numbered; the
    restyled version of fig_mount_poses (same inputs: recording df and segments from
    ski_core.find_stationary_segments)."""
    T = TOKENS
    t = df["t_ms"] / 1000.0
    fig = go.Figure()
    for c, colr, dash in (("ax_g", T["signal"], None), ("ay_g", T["left"], None), ("az_g", T["right"], None)):
        fig.add_trace(_sc(t, df[c], c, colr, dash=dash))
    apply_template(fig, height=height, y_title="raw accelerometer (g)", x_title="time (s)")
    _legend_below(fig)
    for k, s in enumerate(segments, start=1):
        fig.add_vrect(x0=s.t0, x1=s.t1, fillcolor=T["grid"], opacity=1.0, line_width=0, layer="below")
        fig.add_annotation(x=(s.t0 + s.t1) / 2, y=1.0 + 4.0 / height, xref="x", yref="paper",
                           yanchor="bottom", text=f"still {k}", showarrow=False,
                           font=dict(size=11, color=T["muted"], family=FONT_FAMILY))
    return fig


def add_rejected_bands(fig, rejected):
    """Faint grey bands (and an '×' in the label row) for candidate turns that were NOT counted.
    `rejected` needs t_start_s and t_end_s columns. Returns `fig`."""
    T = TOKENS
    if rejected is None or len(rejected) == 0:
        return fig
    h = max(float(fig.layout.height or 280), 1.0)
    y_label = 1.0 + (30.0 if len(fig.data) > 1 else 4.0) / h
    for _, e in rejected.iterrows():
        fig.add_vrect(x0=e["t_start_s"], x1=e["t_end_s"], fillcolor=T["grid"], opacity=0.8,
                      line_width=1, line_color=T["zero"], line_dash="dot", layer="below")
        fig.add_annotation(x=(e["t_start_s"] + e["t_end_s"]) / 2, y=y_label, xref="x", yref="paper",
                           yanchor="bottom", text="×", showarrow=False,
                           font=dict(size=13, color=T["muted"], family=FONT_FAMILY))
    return fig
