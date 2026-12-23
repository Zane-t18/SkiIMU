"""Home page: where to start. Latest recording card (key numbers + a small yaw chart), quick actions,
a 'what to do next' list and an honest project-status panel.

The numbers use the DEFAULT analysis settings (same ski_core calls as the Analyze page with its defaults).
Nothing here changes data; the buttons only move to another page.
"""
from __future__ import annotations

import numpy as np
import streamlit as st

import ski_core as sc
import ski_plots as sp
from ui_common import (cached_recording, chip_row, data_root, empty_state, fmt_rate, fmt_time, is_demo,
                       list_recordings, number_tiles, page_header, present, present_caption, section_title,
                       show_fig, synthetic_badge)

synthetic_badge()
ROOT = data_root()


@st.cache_resource(show_spinner=False)
def _quick_analysis(path: str, mtime: float):
    """Default-settings analysis of one recording: (label, quality, timeline, events, metrics) or an error text."""
    try:
        rec = cached_recording(path, mtime)
        df, sid, _ = sc.select_session(rec, None)
        q = sc.quality_report(df, sid, rec)
        tl = sc.process_session(df, rec.sessions.get(sid, {}), sc.ProcessingConfig())
        ev = sc.detect_turns(tl, sc.DetectionParams())
        return {"sid": sid, "quality": q, "tl": tl, "events": ev, "metrics": sc.events_with_metrics(tl, ev)}
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


def _open_analyze(name: str):
    st.session_state["selected_recording"] = name
    st.session_state.pop("uploaded_csv", None)
    st.session_state["_go_analyze"] = True


def _use_demo():
    st.session_state["source"] = "demo"


page_header("SkiIMU", "Slalom water-ski turn analysis from a 9-axis motion sensor on the ski.", icon="home")
present_caption("This dashboard finds each turn around a buoy in a ski's motion recording and measures it. "
                "The long-term question: does the front/back foot pressure change how efficiently the ski turns?")

files = list_recordings(ROOT)
if st.session_state.pop("_go_analyze", False):
    st.switch_page("views/analyze.py")

if not files:
    empty_state("download", "No recordings yet",
                "Copy a run from the logger, or look around with the SYNTHETIC demo data first.",
                page="views/import_runs.py", button="Import from the logger")
    if not is_demo():
        st.button("Try the SYNTHETIC demo data", on_click=_use_demo, width="stretch", icon=":material/science:")
else:
    latest = files[0]
    qa = _quick_analysis(str(latest), latest.stat().st_mtime)
    section_title("Latest recording", "The newest file in " + ("the SYNTHETIC demo folder" if is_demo() else "My data"))
    with st.container(border=True):
        if "error" in qa:
            st.error(f"Could not read {latest.name}: {qa['error']}")
        else:
            q, m = qa["quality"], qa["metrics"]
            n = len(m)
            st.markdown(f"**{latest.name}** · session {qa['sid']}")
            chip_row([(q.level, f"Quality: {q.level}"), ("INFO", f"{q.duration_s:.0f} s at {q.measured_rate_hz:.0f} Hz")])
            nl = int((m["direction"] == "left").sum()) if n else 0
            pk = np.abs(m["peak_yaw_rate_dps"].to_numpy(float)) if n else np.array([])
            number_tiles([
                ("Turns found", str(n), f"{nl} L · {n - nl} R", "How many turns around the buoys were counted."),
                ("Mean peak yaw rate (°/s)", fmt_rate(pk.mean()) if n else "—", None,
                 "How fast the ski rotates at the sharpest moment of an average turn."),
                ("Mean turn duration (s)", fmt_time(m["duration_s"].mean()) if n else "—", None,
                 "How long an average turn lasts."),
            ])
            fig = sp.fig_signal(qa["tl"], "yaw_rate_dps", "Yaw rate (°/s)", qa["events"], height=210)
            show_fig(fig, key="home_yaw")
            present_caption("Each shaded band is one turn around a buoy; blue is left, orange is right.")
        c1, c2 = st.columns(2)
        c1.button("Open in Analyze", type="primary", width="stretch", icon=":material/monitoring:",
                  on_click=_open_analyze, args=(latest.name,))
        c2.page_link("views/motion3d.py", label="See it in 3D", icon=":material/3d_rotation:", width="stretch")

section_title("What to do next")
c1, c2, c3 = st.columns(3)
with c1.container(border=True):
    st.markdown("**1 · Import**")
    st.caption("Copy the runs saved on the ski logger to this computer; every copy is checked.")
    st.page_link("views/import_runs.py", label="Import runs", icon=":material/download:", width="stretch")
with c2.container(border=True):
    st.markdown("**2 · Analyze**")
    st.caption("Find the turns in a run, inspect each one, save the numbers to the summary.")
    st.page_link("views/analyze.py", label="Analyze a run", icon=":material/monitoring:", width="stretch")
with c3.container(border=True):
    st.markdown("**3 · Compare**")
    st.caption("Put saved sessions side by side, with the things that could confuse the result.")
    st.page_link("views/compare.py", label="Compare sessions", icon=":material/compare_arrows:", width="stretch")

section_title("Project status", "What has been tested, and how")
st.markdown(
    '<div class="ski-status">'
    '<div><span class="ski-chip" style="background:#E6F4EC;color:#1E7A46;border-color:#1E7A46">'
    '<span class="ski-dot" style="background:#1E7A46"></span>Bench-tested</span>'
    '<div class="t">Motion logging and turn analysis</div>'
    '<div class="x">IMU at 100 Hz (bench recordings); the analysis is checked on SYNTHETIC data with known answers.</div></div>'
    '<div><span class="ski-chip" style="background:#E6F4EC;color:#1E7A46;border-color:#1E7A46">'
    '<span class="ski-dot" style="background:#1E7A46"></span>Bench-tested</span>'
    '<div class="t">On-water logger (RP2040)</div>'
    '<div class="x">Copying and saving runs worked with the real board on 2026-11-29. The &quot;already imported&quot; '
    'check after reconnecting is still to be confirmed.</div></div>'
    '<div><span class="ski-chip" style="background:#FFF4DB;color:#6E4500;border-color:#C08A00">'
    '<span class="ski-dot" style="background:#C08A00"></span>Not yet</span>'
    '<div class="t">On-water data</div>'
    '<div class="x">No recordings from the water exist yet. Demo numbers are SYNTHETIC.</div></div>'
    '<div><span class="ski-chip" style="background:#FFF4DB;color:#6E4500;border-color:#C08A00">'
    '<span class="ski-dot" style="background:#C08A00"></span>Planned</span>'
    '<div class="t">Foot-pressure sensors</div>'
    '<div class="x">Not built. They are needed to test the front/back pressure question.</div></div>'
    '</div>', unsafe_allow_html=True)
