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
    st.markdown(open(HERE / "DEFINITIONS.md", encoding="utf-8").read()
                if (HERE / "DEFINITIONS.md").exists() else "DEFINITIONS.md is missing from the python folder.")


page_defs()
