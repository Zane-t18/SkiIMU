"""
dashboard.py - entry point of the SkiIMU analysis dashboard (runs locally in your web browser).

START IT:   streamlit run python/dashboard.py   (or double-click start_dashboard.bat)

This file only sets up the page, the shared sidebar and the navigation. Each page lives in
views/ (home, import_runs, analyze, motion3d, compare, calibrate, reference); shared pieces are in
ui_common.py; all numbers come from ski_core.py. Your data stays in plain files in the data folder.
"""
from __future__ import annotations

import streamlit as st

from ui_common import DATA_DEFAULT, inject_css, data_root, is_demo

st.set_page_config(page_title="SkiIMU", page_icon=":material/downhill_skiing:", layout="wide",
                   initial_sidebar_state="auto")

# ---- shared sidebar (widgets with keys keep their value across pages)
st.session_state.setdefault("source", "mine")
st.session_state.setdefault("present", False)
st.session_state.setdefault("data_folder", str(DATA_DEFAULT))
# Streamlit drops the value of a keyed widget that is not drawn on a page; re-store our keys.
for _k in ("source", "present", "data_folder"):
    st.session_state[_k] = st.session_state[_k]

# The wordmark "SkiIMU" is drawn by CSS at the top of the sidebar (see ui_common.inject_css); the navigation
# comes next, then the controls below.
st.sidebar.markdown('<div class="ski-side-cap">Data source</div>', unsafe_allow_html=True)
st.sidebar.segmented_control(
    "Data source", ["mine", "demo"], key="source", selection_mode="single",
    format_func=lambda v: "My data" if v == "mine" else "Demo · SYNTHETIC", width="stretch",
    label_visibility="collapsed",
)
# A segmented control can be un-clicked (value None); is_demo() treats anything but "demo" as My data.
# We must not assign to the widget's key after drawing it.
st.sidebar.toggle("Present mode", key="present",
                  help="Reviewer view: larger type, a plain-English caption under each chart and tile, "
                       "settings and downloads hidden.")
with st.sidebar.expander("Advanced"):
    st.text_input("Data folder", key="data_folder")

inject_css()
if not data_root().exists():
    st.sidebar.error(f"Folder not found: {data_root()}")

# One SYNTHETIC banner at the top of EVERY page when the demo source is on (pages call synthetic_badge() too,
# which stays silent when this banner is already drawn).
st.session_state["_synth_drawn"] = False
if is_demo():
    st.markdown('<div class="ski-synth">SYNTHETIC — demo data, not measured</div>', unsafe_allow_html=True)
    st.session_state["_synth_drawn"] = True

pages = {
    "": [st.Page("views/home.py", title="Home", icon=":material/home:", url_path="home", default=True)],
    "Data": [st.Page("views/import_runs.py", title="Import", icon=":material/download:", url_path="import")],
    "Analyse": [
        st.Page("views/analyze.py", title="Analyze", icon=":material/monitoring:", url_path="analyze"),
        st.Page("views/motion3d.py", title="3D motion", icon=":material/3d_rotation:", url_path="motion3d"),
        st.Page("views/compare.py", title="Compare", icon=":material/compare_arrows:", url_path="compare"),
    ],
    "Setup": [
        st.Page("views/calibrate.py", title="Calibrate", icon=":material/straighten:", url_path="calibrate"),
        st.Page("views/reference.py", title="Reference", icon=":material/menu_book:", url_path="reference"),
    ],
}
st.navigation(pages).run()
