"""Calibrate page (ported from the old dashboard.py)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

import ski_core as sc
import ski_plots as sp
from ui_common import (HERE, cached_recording, data_root, empty_state, list_recordings, mount_path, note_box,
                       page_header, present, present_caption, quality_list, section_title, show_df, show_fig,
                       status_chip, steps_strip, synthetic_badge, toast_ok)

ROOT = data_root()
MOUNT_PATH = mount_path()
LEVEL_BADGE = {"OK": "✅ OK", "WARN": "⚠️ WARNING", "BAD": "⛔ BAD"}


def is_dark() -> bool:
    return False

def default_cal_index(names) -> int:
    """Index of the default calibration file in `names` (newest first): the first name containing
    'cal' (case-insensitive), else 0 (the newest)."""
    for i, n in enumerate(names):
        if "cal" in str(n).lower():
            return i
    return 0


@st.dialog("Save this as the current mounting?")
def _confirm_save(R, details, note):
    """Confirmation before the mounting file is overwritten."""
    st.write("This replaces the saved mounting calibration. Every analysis that uses the saved calibration "
             "will change its roll/pitch/yaw numbers.")
    st.write(f"File: `{MOUNT_PATH}`")
    c1, c2 = st.columns(2)
    if c1.button("Save", type="primary", width="stretch"):
        sc.save_mounting(MOUNT_PATH, R, details, note)
        st.session_state["_cal_saved"] = True
        st.rerun()
    if c2.button("Cancel", width="stretch"):
        st.rerun()


@st.dialog("Delete the saved mounting?")
def _confirm_delete():
    st.write("Analyses will go back to assuming the sensor axes are the ski axes. The recordings themselves "
             "are not touched.")
    c1, c2 = st.columns(2)
    if c1.button("Delete", type="primary", width="stretch"):
        MOUNT_PATH.unlink(missing_ok=True)
        st.session_state["_cal_deleted"] = True
        st.rerun()
    if c2.button("Cancel", width="stretch"):
        st.rerun()


def page_mounting():
    synthetic_badge()
    page_header("Mounting calibration", "Tell the software how the sensor sits on the ski, so rates are reported "
                "about the ski's own axes.", icon="straighten")
    if st.session_state.pop("_cal_saved", False):
        toast_ok("Mounting saved")
    if st.session_state.pop("_cal_deleted", False):
        toast_ok("Saved mounting deleted")
    steps_strip([("Flat", "hold the ski still on a level floor, ~5 s"),
                 ("Nose up", "lift only the tip 15-30 degrees, hold ~5 s"),
                 ("Flat again", "lower it and hold ~3 s, then stop")], 0)
    with st.expander("How to record a calibration file", expanded=False, icon=":material/help:"):
        st.markdown(
            "The IMU's X/Y/Z axes are fixed to the **chip**, not to your ski. This page works out how the chip is "
            "oriented on the ski so rates are reported about the ski's own axes (X forward, Y left, Z up).\n\n"
            "**Record a calibration file** with the logger (`calibrate`, `start`, …, `stop`):\n"
            "1. Put the ski base-down on a **level** floor. Hold it completely still for ~5 s (**flat pose**).\n"
            "2. Put a block or book under the **tip** so only the nose rises by 15–30° (don't roll it sideways). "
            "Lift it smoothly, hold still ~5 s (**nose-up pose**).\n"
            "3. Lower it flat again and hold ~3 s.  Then `stop`.\n\n"
            "The first pose defines 'up'; the direction the reading moves when the nose rises defines 'forward'.")
    files = list_recordings(ROOT)
    if not files:
        empty_state("straighten", "No recordings to calibrate from",
                    f"Nothing found in {ROOT}. Record a calibration file with the logger, then import it.",
                    page="views/import_runs.py", button="Import from the logger")
        return
    f = st.selectbox("Calibration recording", files, index=default_cal_index([p.name for p in files]),
                     format_func=lambda p: p.name)
    try:
        rec = cached_recording(str(f), f.stat().st_mtime)
        df, sid, _ = sc.select_session(rec)
    except sc.RecordingError as e:
        st.error(str(e))
        return
    fs = float(rec.sessions.get(sid, {}).get("start", {}).get("rate_hz", 100.0))
    segs = sc.find_stationary_segments(df, fs)
    section_title("Still moments found", "Each calibration pose needs a still period.")
    show_fig(sp.fig_still_segments(df, segs))
    present_caption("Shaded bands are the moments the ski was held still; each pose needs one.")
    checks = []
    if not segs:
        checks.append(("BAD", "Still periods", "none found. The ski must be perfectly still for at least 1.5 s per pose."))
    else:
        checks.append(("OK", "Still periods", f"{len(segs)} found"))
    res = sc.estimate_mounting_two_pose(df, fs)
    if res.ok:
        checks.append(("OK", "Mounting estimated", res.message))
        quality_list(checks)
        names = ["ski X (forward)", "ski Y (left)", "ski Z (up)"]
        Rdf = pd.DataFrame(res.R, index=names, columns=["sensor X", "sensor Y", "sensor Z"]).round(3)
        section_title("Result", "Each row says which sensor axis (and sign) each ski axis lines up with. A perfectly "
                      "aligned mount gives entries of 0 and ±1; other values mean the board is tilted on the ski.")
        show_df(Rdf)
        d = res.details
        st.caption(f"Tilt between poses: {d.get('tilt_deg', float('nan')):.1f}°. "
                   + (f"Gyro cross-check cosine: {d['gyro_axis_agreement_cos']:.3f}." if "gyro_axis_agreement_cos" in d else ""))
        if not present():
            note = st.text_input("Note for this calibration (e.g. 'board on tape at binding, v2')", "")
            if st.button("Save as the current mounting", type="primary", icon=":material/save:"):
                _confirm_save(res.R, d, note)
    else:
        checks.append(("BAD", "Mounting not estimated", res.message))
        quality_list(checks)
    R, info = sc.load_mounting(MOUNT_PATH)
    section_title("Currently saved mounting")
    if R is None:
        st.write("None saved yet — analyses assume sensor axes = ski axes.")
    else:
        st.write(f"Saved {info.get('created', '?')}  ·  id `{sc.mounting_id(R)}`  ·  {info.get('note', '')}")
        show_df(pd.DataFrame(R, index=["ski X", "ski Y", "ski Z"], columns=["sensor X", "sensor Y", "sensor Z"]).round(3))
        if not present() and st.button("Delete saved mounting (go back to no rotation)", icon=":material/delete:"):
            _confirm_delete()
    note_box("warn", "Limits: this assumes the floor was level and the nose lift was a pure pitch. A mis-aligned pose "
                     "of 2° gives roughly 2° of error in the vertical axis. Re-run it whenever the board is re-mounted, "
                     "and sanity-check it by hand-rotating the ski (bench test, Part F of the guide).")


page_mounting()
