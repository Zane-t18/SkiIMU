"""Checks for the 3D motion page (python/views/motion3d.py) and the helpers it uses.

Plain functions that raise AssertionError. Import from tests/test_system.py with python/ on sys.path:
    import checks_motion_page
    for fn in checks_motion_page.ALL_CHECKS: fn()
Or run directly:  python tests/checks_motion_page.py
All recordings are the SYNTHETIC demo files; the page checks use Streamlit's AppTest (no browser).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))
import motion3d as m3  # noqa: E402
import ski_core as sc  # noqa: E402
import ski_models as sm  # noqa: E402

DASH = str(ROOT / "python" / "dashboard.py")
PAGE = "views/motion3d.py"
RUN_A, RUN_B, COURSE = "DEMO_run_A.csv", "DEMO_run_B.csv", "DEMO_course_pass.csv"


def _page(recording, **state):
    """The 3D motion page on demo data with `recording` selected (session-state keys in `state` pre-set)."""
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(DASH, default_timeout=240)
    at.session_state["source"] = "demo"
    at.session_state["selected_recording"] = recording
    for k, v in state.items():
        at.session_state[k] = v
    at.run()
    at.switch_page(PAGE).run()
    return at


def _ok(at, what):
    assert not at.exception, (what, [e.value for e in at.exception])


def _md(at):
    return " ".join(m.value for m in at.markdown)


def _specs(at):
    return [json.loads(el.proto.spec) for el in at.get("plotly_chart")]


def _trace_types(at):
    return [t.get("type", "scatter") for s in _specs(at) for t in s.get("data", [])]


def _set_rec(at, name):
    """Pick a recording on the page's own selectbox (it keeps the page's own key)."""
    sb = [s for s in at.selectbox if s.label == "Recording"]
    assert sb and name in sb[0].options, (name, [s.options for s in at.selectbox][:1])
    sb[0].set_value(name).run()
    return at


def _pick(at, label, value):
    """Set the selectbox called `label` (the page resets pre-set pass settings on first load) and re-run."""
    sb = [s for s in at.selectbox if s.label == label]
    assert sb, (label, [s.label for s in at.selectbox])
    sb[0].set_value(value).run()
    return at


def _heading_events(rec_path, mount=True, params=None):
    rec = sc.load_recording(str(rec_path))
    df, sid, _ = sc.select_session(rec)
    R = None
    if mount:
        mr = sc.load_recording(str(ROOT / "demo_data" / "DEMO_mount_cal.csv"))
        mdf, _s, _n = sc.select_session(mr)
        R = sc.estimate_mounting_two_pose(mdf, 100.0).R.tolist()
    tl = sc.process_session(df, rec.sessions.get(sid, {}), sc.ProcessingConfig(mounting=R))
    motion = m3.motion_from_timeline(tl)
    p = params or sc.DetectionParams()
    return tl, motion, m3.heading_turn_events(motion, p, 6.0), sc.detect_turns(tl, p)


# ------------------------------------------------------------------ unit checks
def check_heading_seeds_match_yaw_on_runs_ab():
    for name in (RUN_A, RUN_B):
        _tl, _mo, ev_h, ev_y = _heading_events(ROOT / "demo_data" / name)
        assert len(ev_h) == 6 and len(ev_y) == 6, (name, len(ev_h), len(ev_y))
        assert (ev_h["direction"].tolist() == ev_y["direction"].tolist()), name


def check_heading_seeds_find_course_pass_turns():
    f = ROOT / "demo_data" / "course_pass" / "DEMO_course_pass.csv"
    _tl, _mo, ev_h, ev_y = _heading_events(f)
    assert len(ev_h) >= 7, f"heading seeds found {len(ev_h)} turns on the course pass (need Gate + 6 buoys)"
    assert len(ev_y) < len(ev_h), "the yaw detector was expected to miss on-edge turns here"
    assert list(ev_h.columns)[:3] == ["event_id", "t_start_s", "t_end_s"]


def check_pre_turn_decel_sign():
    """Hand-made case: heading 0 (travel along +x); the acceleration is -0.2 g (slowing) for the last 0.3 s before
    the knee at t = 2 s, and +0.1 g (speeding up) in a second case. Positive output = slowing down."""
    t = np.arange(0, 4, 0.01)

    def motion(ax):
        return pd.DataFrame({"t_s": t, "heading_deg": 0.0, "ax_w_g": ax, "ay_w_g": 0.0})

    ph = pd.DataFrame({"t_turn_start_s": [2.0, np.nan]})
    slow = m3.pre_turn_decel_g(motion(np.where((t > 1.65) & (t < 2.0), -0.2, 0.0)), ph)
    fast = m3.pre_turn_decel_g(motion(np.full(len(t), 0.1)), ph)
    assert abs(slow[0] - 0.2) < 0.02 and np.isnan(slow[1]), slow
    assert abs(fast[0] + 0.1) < 1e-9, fast
    # heading 90 deg left: travel is along +y, so a +y acceleration is speeding up
    mo = pd.DataFrame({"t_s": t, "heading_deg": 90.0, "ax_w_g": 0.0, "ay_w_g": -0.15})
    assert abs(m3.pre_turn_decel_g(mo, ph)[0] - 0.15) < 1e-6


def check_vapor_late_decel_rule():
    import turn_advice as ta
    rows = []
    for i in range(6):
        rows.append(dict(t_cycle_start_s=3.0 * i, t_turn_start_s=3.0 * i + 0.9, t_peak_s=3.0 * i + 1.3,
                         t_turn_end_s=3.0 * i + 1.7, t_cycle_end_s=3.0 * i + 2.7,
                         direction="left" if i % 2 == 0 else "right", turn_angle_abs_deg=90.0,
                         turn_duration_s=0.8, pre_turn_duration_s=0.9, peak_heading_rate_dps=150.0,
                         mean_edge_deg=40.0, peak_edge_deg=52.0, peak_nose_pitch_deg=2.0, start_method="knee",
                         window_source="edge", buoy=str(i + 1), pre_turn_decel_g=0.05))
    df = pd.DataFrame(rows)
    df.loc[3, "pre_turn_decel_g"] = 0.45
    ctx = dict(ski="radar_vapor_pro", speed_kmh=58, rope_m=18.25, mounting_calibrated=True, is_synthetic=True,
               on_water=True)
    rep = ta.advise(df, ctx)
    late = [it for it in rep.items if it.rule == "late_decel"]
    assert len(late) == 1 and late[0].turn_index == 3, [(i.rule, i.turn_index) for i in rep.items]
    assert not [it for it in ta.advise(df, dict(ctx, ski="d3_neo3")).items if it.rule == "late_decel"]


# ------------------------------------------------------------------ page checks
def check_page_renders_runs_and_course():
    for name in (RUN_A, RUN_B, COURSE):
        at = _page(name)
        _ok(at, name)
        assert "SYNTHETIC" in _md(at), f"{name}: SYNTHETIC label missing"
        assert at.get("plotly_chart"), f"{name}: no chart"
        assert "scattergl" not in _trace_types(at), f"{name}: scattergl trace"
        sel = [s for s in at.selectbox if s.label == "Window"]
        assert sel, name
    at = _page(RUN_A)
    win = [s for s in at.selectbox if s.label == "Window"][0]
    assert len(win.options) == 7, win.options                        # whole recording + 6 turns
    assert "Bench recording" in _md(at)
    assert "needs an on-water pass" in " ".join(i.value for i in at.info), "bench note for the course map missing"


def check_course_pass_buoys_and_map():
    at = _page(COURSE)
    _ok(at, "course pass")
    pills = [g for g in at.get("button_group") if "Gate" in [o.content for o in g.proto.options]]
    assert pills, "buoy selector not found"
    opts = [o.content for o in pills[0].proto.options]
    for b in ("All", "Gate", "1", "2", "3", "4", "5", "6"):
        assert b in opts, (b, opts)
    types = [t for s in _specs(at) for t in s.get("data", [])]
    assert any(t.get("name") == "skier buoys" for t in types), "course map figure missing"
    assert "Estimated path" in _md(at) and "not GPS" in _md(at)


def check_buoy_view_renders():
    at = _page(COURSE, m3d_buoy="3")
    _ok(at, "buoy 3")
    md = _md(at)
    assert "Buoy 3" in md and "heading rate and phases" in md, "buoy charts missing"
    assert "Turn angle (°)" in md and "Width at buoy" in md and "Peak rotation" in md, "buoy tiles missing"
    names = [t.get("name") for s in _specs(at) for t in s.get("data", [])]
    assert "world heading rate" in names and "ski-frame yaw rate" in names
    ann = " ".join(a.get("text", "") for s in _specs(at) for a in s.get("layout", {}).get("annotations", []))
    assert "knee" in ann and "pre-turn" in ann and "true turn" in ann and "exit" in ann, ann
    assert "scattergl" not in _trace_types(at)
    # the 3D animation covers only that buoy's cycle (about 2.5 s), not the whole recording
    spec = _specs(at)[0]
    assert 10 <= len(spec.get("frames", [])) <= 300


def check_each_ski_renders():
    for ski in sm.ski_choices():
        at = _pick(_page(COURSE, m3d_buoy="2"), "Ski", ski)
        _ok(at, ski)
        assert at.session_state["m3d_ski"] == ski
        spec = _specs(at)[0]
        n_mesh = sum(1 for t in spec["data"] if t.get("type") == "mesh3d")
        assert n_mesh >= (2 if ski == "Simple board" else 5), (ski, n_mesh)     # water + ski (+ fin, bindings)
        assert len(spec["frames"]) >= 10, ski


def check_advice_caveats():
    at = _pick(_page(COURSE), "Ski", "Radar Vapor Pro Build")
    _ok(at, "advice")
    assert "Radar Vapor Pro Build" in _md(at)
    md = _md(at)
    assert "Experimental" in md and "SYNTHETIC data: advice is a demonstration only" in md, "advice caveats missing"
    assert "Top 3 things to look at" in md
    at = _page(RUN_A)
    assert "Bench recording: buoy advice is not meaningful" in _md(at)


def check_pass_settings_demo_defaults_and_no_file_in_demo():
    at = _page(COURSE)
    ss = at.session_state
    assert ss["m3d_speed"] == 58 and ss["m3d_rope"] == "15 off" and ss["m3d_ski"] == "Simple board", \
        (ss["m3d_speed"], ss["m3d_rope"], ss["m3d_ski"])
    assert not (ROOT / "demo_data" / "annotations").exists(), "demo mode must not write pass files"
    assert not list((ROOT / "data" / "raw").glob("*.pass.json"))


def check_table_truth_columns():
    for name, col in ((COURSE, "SYNTHETIC truth (°)"), (RUN_A, "SYNTHETIC truth (°)")):
        at = _page(name)
        cols = [c for d in at.dataframe for c in d.value.columns]
        assert col in cols and "Turn angle (°)" in cols, (name, cols)
    at = _page(COURSE)
    d = [d.value for d in at.dataframe if "SYNTHETIC truth (°)" in d.value.columns][0]
    ok = d.dropna(subset=["SYNTHETIC truth (°)"])
    assert len(ok) >= 7 and (ok["Turn angle (°)"] - ok["SYNTHETIC truth (°)"]).abs().max() < 8, ok


def check_pass_expander_collapsed_label_and_scale_control():
    at = _page(COURSE)                                   # its meta file gives speed and rope: settings are known
    _ok(at, "course")
    ex = [e for e in at.expander if e.label.startswith("Pass:")]
    assert ex and "58 km/h" in ex[0].label and "buoy 1 = auto" in ex[0].label, [e.label for e in at.expander]
    assert ex[0].proto.expanded is False, "pass settings should be collapsed once they are known"
    ms = [s for s in _specs(at) if any(t.get("name") == "skier buoys" for t in s.get("data", []))][0]
    assert ms["layout"]["yaxis"]["scaleratio"] == 3, ms["layout"]["yaxis"]          # default: sideways stretched x3
    assert "stretched" in _md(at), "the stretch chip is missing"
    at = _page(COURSE, m3d_scale="True scale")
    ms = [s for s in _specs(at) if any(t.get("name") == "skier buoys" for t in s.get("data", []))][0]
    assert ms["layout"]["yaxis"]["scaleratio"] == 1
    at = _page(COURSE, m3d_view="Above")
    _ok(at, "view Above")
    cam = _specs(at)[0]["layout"]["scene"]["camera"]["eye"]
    assert cam["z"] > 1.0, cam


def check_page_without_turns_does_not_crash():
    at = _page(COURSE, an_minpeak=5000.0, an_minnet=5000.0)
    _ok(at, "no turns")
    import motion3d as m3_
    mo = m3_.motion_from_timeline(sc.process_session(*(lambda r: (sc.select_session(r)[0], {}, sc.ProcessingConfig()))(
        sc.load_recording(ROOT / "demo_data" / "DEMO_run_A.csv"))))
    emp = m3_.turn_phases(mo, pd.DataFrame(columns=["event_id", "t_start_s", "t_end_s", "sign"]))
    assert len(emp) == 0 and "t_turn_start_s" in emp.columns


ALL_CHECKS = [check_heading_seeds_match_yaw_on_runs_ab, check_heading_seeds_find_course_pass_turns,
              check_pre_turn_decel_sign, check_vapor_late_decel_rule, check_page_renders_runs_and_course,
              check_course_pass_buoys_and_map, check_buoy_view_renders, check_each_ski_renders,
              check_advice_caveats, check_pass_settings_demo_defaults_and_no_file_in_demo, check_table_truth_columns,
              check_pass_expander_collapsed_label_and_scale_control, check_page_without_turns_does_not_crash]

if __name__ == "__main__":
    bad = 0
    for fn in ALL_CHECKS:
        try:
            fn()
            print("PASS", fn.__name__)
        except Exception as e:                      # noqa: BLE001
            bad += 1
            print("FAIL", fn.__name__, "-", repr(e)[:400])
    sys.exit(1 if bad else 0)
