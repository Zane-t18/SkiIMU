"""Calibrate page (ported from the old dashboard.py)."""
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

def page_mounting():
    synthetic_badge()
    st.title("Mounting calibration")
    st.markdown(
        "The IMU's X/Y/Z axes are fixed to the **chip**, not to your ski. This page works out how the chip is oriented "
        "on the ski so rates are reported about the ski's own axes (X forward, Y left, Z up).\n\n"
        "**Record a calibration file** with the logger (`calibrate`, `start`, …, `stop`):\n"
        "1. Put the ski base-down on a **level** floor. Hold it completely still for ~5 s (**flat pose**).\n"
        "2. Put a block or book under the **tip** so only the nose rises by 15–30° (don't roll it sideways). "
        "Lift it smoothly, hold still ~5 s (**nose-up pose**).\n"
        "3. Lower it flat again and hold ~3 s.  Then `stop`.\n\n"
        "The first pose defines 'up'; the direction the reading moves when the nose rises defines 'forward'.")
    files = list_recordings(ROOT)
    if not files:
        st.info(f"No recordings in {ROOT}.")
        return
    f = st.selectbox("Calibration recording", files, format_func=lambda p: p.name)
    try:
        rec = cached_recording(str(f), f.stat().st_mtime)
        df, sid, _ = sc.select_session(rec)
    except sc.RecordingError as e:
        st.error(str(e))
        return
    fs = float(rec.sessions.get(sid, {}).get("start", {}).get("rate_hz", 100.0))
    segs = sc.find_stationary_segments(df, fs)
    show_fig(sp.fig_mount_poses(df, segs, is_dark()))
    if not segs:
        st.error("No still periods found. The ski must be perfectly still for at least 1.5 s per pose.")
    res = sc.estimate_mounting_two_pose(df, fs)
    if res.ok:
        st.success("Mounting estimated. " + res.message)
        names = ["ski X (forward)", "ski Y (left)", "ski Z (up)"]
        Rdf = pd.DataFrame(res.R, index=names, columns=["sensor X", "sensor Y", "sensor Z"]).round(3)
        st.write("Each row says which sensor axis (and sign) each ski axis lines up with — a perfectly aligned "
                 "mount gives entries of 0 and ±1; other values mean the board is tilted on the ski.")
        show_df(Rdf)
        d = res.details
        st.caption(f"Tilt between poses: {d.get('tilt_deg', float('nan')):.1f}°. "
                   + (f"Gyro cross-check cosine: {d['gyro_axis_agreement_cos']:.3f}." if "gyro_axis_agreement_cos" in d else ""))
        note = st.text_input("Note for this calibration (e.g. 'board on tape at binding, v2')", "")
        if st.button("Save as the current mounting", type="primary"):
            sc.save_mounting(MOUNT_PATH, res.R, d, note)
            st.success(f"Saved {MOUNT_PATH}")
    else:
        st.error(res.message)
    R, info = sc.load_mounting(MOUNT_PATH)
    st.markdown("#### Currently saved mounting")
    if R is None:
        st.write("None saved yet — analyses assume sensor axes = ski axes.")
    else:
        st.write(f"Saved {info.get('created', '?')}  ·  id `{sc.mounting_id(R)}`  ·  {info.get('note', '')}")
        show_df(pd.DataFrame(R, index=["ski X", "ski Y", "ski Z"], columns=["sensor X", "sensor Y", "sensor Z"]).round(3))
        if st.button("Delete saved mounting (go back to no rotation)"):
            MOUNT_PATH.unlink(missing_ok=True)
            st.rerun()
    st.markdown("**Limits.** This assumes the floor was level and the nose lift was a pure pitch. A mis-aligned pose "
                "of 2° gives roughly 2° of error in the vertical axis. Re-run it whenever the board is re-mounted, "
                "and sanity-check it by hand-rotating the ski (bench test, Part F of the guide).")


page_mounting()
