"""Reference page (ported from the old dashboard.py)."""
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

def page_defs():
    synthetic_badge()
    st.title("Definitions & cautions")
    st.markdown("#### How to read the dashboard")
    bullets = [
        "**Pages:** Import runs copies recordings from the logger, Analyze finds the turns in one recording, "
        "Compare sets saved sessions side by side, Calibrate tells the software how the sensor sits on the ski, "
        "and Reference (this page) explains every number.",
        "**Turn bands:** on the charts each turn is a shaded band. Blue is a left turn, orange is a right turn, "
        "labelled L1, R2, L3 and so on in order.",
        "**Quality chip:** the green, amber or red chip says how far to trust a recording. Amber or red means "
        "read the reasons before believing the numbers.",
        "**Present mode:** the sidebar switch makes text larger, adds a plain-English caption under numbers and "
        "charts, and hides settings, downloads and save buttons.",
        "**SYNTHETIC badge:** an amber badge at the top means the data is made up for demonstration, not measured on a ski.",
        "**Phone:** start the dashboard on the PC, then open the Network URL it prints in your phone's browser "
        "(same Wi-Fi). Pages are laid out for narrow screens.",
        "**Cautions:** a difference between sessions is not proof that one is better; see the Compare confounder list.",
    ]
    st.markdown("\n".join("- " + b for b in bullets))
    st.divider()
    st.markdown(open(HERE / "DEFINITIONS.md", encoding="utf-8").read()
                if (HERE / "DEFINITIONS.md").exists() else "DEFINITIONS.md is missing from the python folder.")


page_defs()
