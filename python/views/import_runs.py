"""Import page (placeholder; the RP2040 one-button import comes later in this redesign)."""
from __future__ import annotations

import streamlit as st

from ui_common import synthetic_badge

synthetic_badge()
st.title("Import")
st.info("Import from the RP2040 logger — coming in this redesign. Until then, copy runs with "
        "`python/pull_runs.py`.")

with st.expander("Other ways to add data", expanded=True):
    st.markdown("Uno bench recordings come from `serial_logger.py`. A dropped CSV is analysed once and is **not saved**.")
    up = st.file_uploader("Drop a CSV here", type=["csv", "txt"])
    if up is not None:
        text = up.getvalue().decode("utf-8", errors="replace")
        st.session_state["uploaded_csv"] = (up.name, text)
    cur = st.session_state.get("uploaded_csv")
    if cur is not None:
        st.success(f"Ready: {cur[0]} (analysed once, not saved).")
        if st.button("Analyze this file", type="primary"):
            st.switch_page("views/analyze.py")
