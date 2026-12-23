"""Checks for python/turn_advice.py (plain functions that raise AssertionError).

Import from tests/test_system.py with python/ on sys.path:
    import checks_turn_advice
    for fn in checks_turn_advice.ALL_CHECKS: fn()
Or run directly:  python tests/checks_turn_advice.py
Hand-made turn tables only: no dependency on other modules.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python"))
import turn_advice as ta  # noqa: E402


def make_turns(n=6, **over):
    """A symmetric, consistent run: alternating left/right, buoys 1..6."""
    rows = []
    for i in range(n):
        t0 = 3.0 * i
        rows.append(dict(
            t_cycle_start_s=t0, t_turn_start_s=t0 + 0.9, t_peak_s=t0 + 1.3,
            t_turn_end_s=t0 + 1.7, t_cycle_end_s=t0 + 2.7,
            direction="left" if i % 2 == 0 else "right",
            turn_angle_deg=(1 if i % 2 == 0 else -1) * 90.0, turn_angle_abs_deg=90.0,
            pre_turn_angle_deg=20.0, exit_angle_deg=10.0, cycle_angle_deg=120.0,
            yaw_only_angle_deg=82.0, turn_duration_s=0.8, pre_turn_duration_s=0.9,
            peak_heading_rate_dps=150.0, mean_edge_deg=40.0, peak_edge_deg=52.0,
            peak_nose_pitch_deg=2.0, start_method="knee", knee_quality=0.9,
            window_source="edge", buoy=str(i + 1) if i < 6 else ""))
    df = pd.DataFrame(rows)
    for k, v in over.items():          # k = "col@row"
        col, idx = k.split("@")
        df.loc[int(idx), col] = v
    return df


def ctx(**kw):
    c = dict(ski="d3_ion4", speed_kmh=58.0, rope_m=10.75, mounting_calibrated=True,
             is_synthetic=False, on_water=True, onside=None)
    c.update(kw)
    return c


def _cats(rep, cat):
    return [i for i in rep.items if i.category == cat]


def check_symmetric_run_is_quiet():
    rep = ta.advise(make_turns(), ctx())
    assert not [i for i in rep.items if i.level == "watch"], [i.observation for i in rep.items if i.level == "watch"]
    assert any("Experimental" in c for c in rep.caveats)
    assert len(ta.top_items(rep, 3)) <= 3


def check_over_rotation_and_ski_specific_text():
    t = make_turns(n=10, **{"peak_heading_rate_dps@4": 400.0, "turn_duration_s@4": 0.4})
    neo = ta.advise(t, ctx(ski="d3_neo3"))
    ion = ta.advise(t, ctx(ski="d3_ion4"))
    n_rot = [i for i in _cats(neo, "Rotation") if i.rule == "over_rot"]
    i_rot = [i for i in _cats(ion, "Rotation") if i.rule == "over_rot"]
    assert n_rot and i_rot, "over-rotation item missing"
    assert n_rot[0].turn_index == 4
    assert "400" in n_rot[0].observation and "°/s" in n_rot[0].observation
    assert n_rot[0].suggestion != i_rot[0].suggestion
    assert n_rot[0].level == "watch" and i_rot[0].level == "try"


def check_nose_up_needs_calibration():
    t = make_turns(n=8, **{"peak_nose_pitch_deg@3": 22.0, "peak_edge_deg@3": 25.0})
    off = ta.advise(t, ctx(mounting_calibrated=False))
    assert not _cats(off, "Pitch/balance") and not _cats(off, "Edge/angle")
    assert any("alibrat" in c for c in off.caveats)
    on = ta.advise(t, ctx(mounting_calibrated=True))
    assert _cats(on, "Pitch/balance"), "pitch item missing when calibrated"
    assert _cats(on, "Edge/angle"), "low edge item missing when calibrated"


def check_synthetic_unknown_ski_bench():
    rep = ta.advise(make_turns(), ctx(is_synthetic=True, ski=None, on_water=False))
    assert any("SYNTHETIC" in c for c in rep.caveats)
    assert any("ski-specific" in c for c in rep.caveats)
    assert any("Bench" in c for c in rep.caveats)
    assert not [i for i in rep.items if i.category == "Course"]
    rep2 = ta.advise(make_turns(), ctx(ski="simple"))
    assert any("ski-specific" in c for c in rep2.caveats)


def check_nan_heavy_input_does_not_crash():
    t = make_turns(n=7)
    for c in t.columns:
        if c not in ("direction",):
            t.loc[::2, c] = np.nan
    t.loc[1, "direction"] = None
    rep = ta.advise(t, ctx())
    ta.report_to_frame(rep)
    ta.top_items(rep, 3)
    for bad in (pd.DataFrame(), pd.DataFrame({"direction": ["left", "right"]}), make_turns(n=2)):
        r = ta.advise(bad, ctx(ski="nonsense"))
        assert r.caveats
        ta.report_to_frame(r)


def check_asymmetry_and_fallback_and_frame():
    t = make_turns(n=10)
    t.loc[t.direction == "right", "turn_angle_abs_deg"] = 60.0   # right far weaker
    t.loc[2, "start_method"] = "rise_frac"
    rep = ta.advise(t, ctx(onside="right"))
    asym = [i for i in rep.items if i.rule == "asym"]
    assert asym and "onside" in asym[0].observation
    assert any(i.rule == "fallback" and i.turn_index == 2 for i in rep.items)
    fr = ta.report_to_frame(rep)
    assert {"category", "level", "observation", "why", "suggestion", "basis"} <= set(fr.columns)
    tops = ta.top_items(rep, 2)
    assert tops[0].level == "watch"


def check_signed_edge_trend_and_lobe_open():
    """Signed edge (+ right, - left) must not blow up the buoy trend (was 'shrinks about 4714 %');
    a real growth in edge SIZE is reported with a sensible percentage; 'lobe_open' windows count as low confidence."""
    t = make_turns()
    t["peak_edge_deg"] = [45.0, -46.0, 44.0, -47.0, 45.0, -46.0]          # steady size, alternating sign
    rep = ta.advise(t, ctx())
    tr = [i for i in rep.items if i.rule == "trend_edge"]
    assert not tr, f"steady edge size reported as a trend: {[i.observation for i in tr]}"
    t["peak_edge_deg"] = [40.0, -42.0, 44.0, -46.0, 48.0, -50.0]          # size grows 40 -> 50
    tr = [i for i in ta.advise(t, ctx()).items if i.rule == "trend_edge"]
    assert tr and "grows" in tr[0].observation, "growing edge size not reported"
    pct = float(tr[0].observation.split("about ")[1].split(" %")[0])
    assert 10 <= pct <= 40, f"edge trend {pct} % is not plausible for 40 -> 50 deg"
    # Signed edges in the per-turn rules: left turns are negative, but -55 deg is a big edge, not a low one
    t3 = make_turns(n=8)
    sign = np.where(t3["direction"] == "left", -1.0, 1.0)
    t3["peak_edge_deg"] = sign * np.array([52.0, 53.0, 55.0, 52.0, 53.0, 54.0, 52.0, 53.0])
    t3["mean_edge_deg"] = sign * 40.0
    bad = [i for i in ta.advise(t3, ctx()).items if i.rule in ("edge_low", "edge_slow")]
    assert not bad, f"signed edge angles flagged as low/slow edge: {[i.observation for i in bad]}"
    t3.loc[2, "peak_edge_deg"] = -30.0                                     # one genuinely low left-turn edge
    low = [i for i in ta.advise(t3, ctx()).items if i.rule == "edge_low"]
    assert low and low[0].turn_index == 2 and "30°" in low[0].observation, "a real low edge on a left turn was missed"
    t2 = make_turns()
    t2.loc[3, "window_source"] = "lobe_open"
    assert any(i.rule == "fallback" and i.turn_index == 3 for i in ta.advise(t2, ctx()).items), \
        "lobe_open window not treated as lower confidence"


ALL_CHECKS = [
    check_signed_edge_trend_and_lobe_open,
    check_symmetric_run_is_quiet,
    check_over_rotation_and_ski_specific_text,
    check_nose_up_needs_calibration,
    check_synthetic_unknown_ski_bench,
    check_nan_heavy_input_does_not_crash,
    check_asymmetry_and_fallback_and_frame,
]

if __name__ == "__main__":
    failed = 0
    for fn in ALL_CHECKS:
        try:
            fn()
            print("PASS", fn.__name__)
        except Exception as e:  # noqa: BLE001
            failed += 1
            print("FAIL", fn.__name__, repr(e))
    sys.exit(1 if failed else 0)
