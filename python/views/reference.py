"""Reference page (ported from the old dashboard.py)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

import ski_core as sc
import ski_plots as sp
from ui_common import (HERE, apply_template, add_turn_bands, cached_recording, chip_row, data_root, direction_badge,
                       is_demo, list_recordings, mount_path, number_tiles, page_header, section_title, show_df,
                       show_fig, synthetic_badge)

ROOT = data_root()
MOUNT_PATH = mount_path()


def _example_figure():
    """An ILLUSTRATION (invented numbers, not data): three turns with labelled bands."""
    import plotly.graph_objects as go
    t = np.linspace(0, 12, 600)
    y = np.zeros_like(t)
    events = []
    for k, (c, a_, w) in enumerate([(2.5, 210, 0.35), (6.0, -190, 0.4), (9.5, 220, 0.35)], start=1):
        y += a_ * np.exp(-0.5 * ((t - c) / w) ** 2)
        events.append({"event_id": k, "direction": "left" if a_ > 0 else "right",
                       "t_start_s": c - 1.0 * w * 1.6, "t_end_s": c + 1.0 * w * 1.6})
    fig = go.Figure(go.Scatter(x=t, y=y, mode="lines", line=dict(color="#141821", width=1.5), name="yaw rate",
                               hovertemplate="%{y:.0f}"))
    apply_template(fig, height=230, y_title="Yaw rate (°/s)")
    return add_turn_bands(fig, pd.DataFrame(events))


def page_defs():
    synthetic_badge()
    page_header("Reference", "How to read this dashboard, and what every number means.", icon="menu_book")
    section_title("How to read the dashboard", "A quick guide with small examples")

    c1, c2 = st.columns([3, 2], gap="medium")
    with c1:
        show_fig(_example_figure(), key="ref_example")
        st.caption("Illustration with invented numbers, not data. Each shaded band is one turn: "
                   "blue = left (positive yaw rate), orange = right (negative). Labels L1, R2 ... count the turns in order.")
    with c2:
        st.markdown(f"**Turn labels** {direction_badge('L1', 'left')} {direction_badge('R2', 'right')}",
                    unsafe_allow_html=True)
        st.markdown("**Status chips**")
        chip_row([("OK", "Quality: OK"), ("WARN", "Quality: WARN · 3 notes"), ("BAD", "Quality: BAD")])
        st.caption("Green: trust it. Amber: read the notes first. Red: do not use the numbers.")
        st.markdown("**Number tiles**")
        number_tiles([("Peak yaw rate (°/s)", "204", "SD 23")])
        st.caption("Label with unit, the value, and the spread (SD) when there is more than one turn.")

    bullets = [
        "**Pages:** Home is the starting point. Import copies recordings from the logger, Analyze finds the turns in "
        "one recording, 3D motion shows the ski's orientation, Compare sets saved sessions side by side, Calibrate "
        "tells the software how the sensor sits on the ski, and Reference (this page) explains every number.",
        "**Selecting a turn:** click a turn's peak marker on the yaw chart, click its pill (L1, R2 ...) or a row of "
        "the turn table. They all open the same turn.",
        "**Present mode:** the sidebar switch makes text larger, adds a plain-English caption under numbers and "
        "charts, and hides settings, downloads and save buttons.",
        "**SYNTHETIC banner:** an amber banner at the top means the data is made up for demonstration, not measured on a ski.",
        "**Phone:** start the dashboard on the PC, then open the Network URL it prints in your phone's browser "
        "(same Wi-Fi). Pages are laid out for narrow screens.",
        "**Cautions:** a difference between sessions is not proof that one is better; see the Compare confounder list.",
    ]
    st.markdown("\n".join("- " + b for b in bullets))
    st.divider()
    section_title("Definitions & cautions", "The full list of metrics (from DEFINITIONS.md)")
    st.markdown(open(HERE / "DEFINITIONS.md", encoding="utf-8").read()
                if (HERE / "DEFINITIONS.md").exists() else "DEFINITIONS.md is missing from the python folder.")


page_defs()
