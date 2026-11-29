"""Explain why candidate turns were or were not counted. Pure pandas/numpy, no streamlit.

explain_candidates() repeats ski_core.detect_turns step by step (same mask, same smoothed signal,
same merging, same tests) but keeps EVERY merged candidate and says which test(s) it failed.
The dashboard uses it for the "Not counted as turns" note. A test checks that the rows with
kept == True are identical to detect_turns' output, so the two cannot drift apart silently.

NOTE: this relies on two private helpers of ski_core (_runs, _trapz) so that the maths is the very same code.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import ski_core as sc

COLUMNS = ["t_start_s", "t_end_s", "sign", "direction", "duration_s", "detect_peak_dps", "shown_peak_dps",
           "rotation_deg", "kept", "reasons"]


def explain_candidates(tl: sc.Timeline, p: sc.DetectionParams) -> pd.DataFrame:
    t = tl.df["t_s"].to_numpy()
    valid = tl.df["valid"].to_numpy() & np.isfinite(tl.df["yaw_rate_dps"].to_numpy())
    sig = sc.detection_signal(tl, p.channel)
    sig = np.where(valid, sig, 0.0)
    pools = [(0, np.abs(sig))] if p.channel == "magnitude" else \
            [(+1, np.clip(sig, 0, None)), (-1, np.clip(-sig, 0, None))]
    shown_col = "omega_mag_dps" if p.channel == "magnitude" else f"{p.channel}_rate_dps"
    shown = np.abs(np.where(np.isfinite(tl.df[shown_col].to_numpy()), tl.df[shown_col].to_numpy(), 0.0))
    rows = []
    for sign, s in pools:
        runs = [r for r in sc._runs(s >= p.end_dps) if s[r[0]:r[1] + 1].max() >= p.start_dps]
        merged = []
        for r in runs:
            if merged and (t[r[0]] - t[merged[-1][1]]) <= p.merge_gap_s:
                merged[-1] = (merged[-1][0], r[1])
            else:
                merged.append(r)
        for i0, i1 in merged:
            seg_s = s[i0:i1 + 1]
            dur = float(t[i1] - t[i0])
            net = float(sc._trapz(sig[i0:i1 + 1], t[i0:i1 + 1]))
            peak = float(seg_s.max())
            reasons = []
            if dur < p.min_duration_s:
                reasons.append(f"too short ({dur:.2f} s < {p.min_duration_s:.2f} s)")
            if dur > p.max_duration_s:
                reasons.append(f"too long ({dur:.2f} s > {p.max_duration_s:.2f} s)")
            if peak < p.min_peak_dps:
                reasons.append(f"peak after detection smoothing too low ({peak:.0f} < {p.min_peak_dps:.0f} °/s)")
            if abs(net) < p.min_net_deg:
                reasons.append(f"too little rotation ({abs(net):.0f}° < {p.min_net_deg:.0f}°)")
            rows.append({"t_start_s": float(t[i0]), "t_end_s": float(t[i1]), "sign": sign,
                         "direction": sc.DIRECTION_LABELS[p.channel].get(sign, "n/a"),
                         "duration_s": dur, "detect_peak_dps": peak,
                         "shown_peak_dps": float(shown[i0:i1 + 1].max()),
                         "rotation_deg": net, "kept": not reasons, "reasons": reasons})
    out = pd.DataFrame(rows, columns=COLUMNS)
    return out.sort_values("t_start_s").reset_index(drop=True)


def slider_hint(reasons) -> str:
    """Which slider(s) would change the outcome for a rejected candidate."""
    names = []
    text = " ".join(reasons)
    if "too short" in text:
        names.append("Minimum duration")
    if "too long" in text:
        names.append("(the 6 s maximum duration is fixed)")
    if "too little rotation" in text:
        names.append("Minimum total rotation")
    if "too low" in text:
        names.append("Detection smoothing (higher) or Minimum peak rate (lower)")
    return ", ".join(names)
