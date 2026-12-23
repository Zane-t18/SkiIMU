"""Checks for python/ski_models.py (plain functions that raise AssertionError).
Import from test_system.py with python/ on sys.path, or run:  python tests/checks_ski_models.py"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python"))
import ski_models as sm   # noqa: E402

REAL = ("neo3", "ion4", "vapor2027")


def check_choices():
    names = sm.ski_choices()
    assert names[0] == "Simple board" and len(names) == 4 and len(set(names)) == 4, names
    assert set(sm.SKIS) == {"simple", *REAL}
    assert sm.ski_by_name("nope").key == "simple"


def check_outline_closed_symmetric_size():
    for k, m in sm.SKIS.items():
        x, y = sm.outline_xy(m)
        assert np.isfinite(x).all() and np.isfinite(y).all(), k
        assert (x[0], y[0]) == (x[-1], y[-1]), f"{k}: not closed"
        L = x.max() - x.min()
        assert abs(L - m.ref_length_m) < 1e-9, (k, L)
        assert abs(x.min() + x.max()) < 1e-9, f"{k}: not centred"
        # symmetric: every (x, y) has a mirror (x, -y)
        P = {(round(a, 9), round(b, 9)) for a, b in zip(x, y)}
        assert all((a, round(-b + 0.0, 9)) in P for a, b in P), f"{k}: not symmetric"
        W = (y.max() - y.min()) * 1000
        assert abs(W - m.max_width_mm) / m.max_width_mm < 0.02, (k, W, m.max_width_mm)
        # no self-intersection (cheap): upper side x strictly increasing, positive area
        n = (len(x) - 1 + 1) // 2
        assert np.all(np.diff(x[:n]) > 0), f"{k}: upper edge not monotone"
        area = 0.5 * np.sum(x[:-1] * y[1:] - x[1:] * y[:-1])
        assert area != 0 and 0.5 < abs(area) / (m.ref_length_m * m.max_width_mm / 1000) < 0.95, (k, area)


def check_vapor_published_width():
    m = sm.SKIS["vapor2027"]
    x, y = sm.outline_xy(m)
    W = (y.max() - y.min()) * 1000
    assert abs(W - 174.1) / 174.1 < 0.01, W
    # other size scales uniformly (Radar: width/length = 0.1038 for every size)
    x2, y2 = sm.outline_xy(m, length_m=69.5 * sm.INCH)
    assert abs((y2.max() - y2.min()) * 1000 - 183.3) / 183.3 < 0.01


def check_meshes():
    for k, m in sm.SKIS.items():
        V, (i, j, kk) = sm.ski_mesh(m)
        assert V.shape[1] == 3 and len(V) < 3000, (k, len(V))
        assert np.isfinite(V).all(), k
        for a in (i, j, kk):
            assert a.min() >= 0 and a.max() < len(V), k
        assert len(i) == len(j) == len(kk) > 100
        # no degenerate-index triangles
        assert np.all((i != j) & (j != kk) & (i != kk)), k
        body, _ = sm.ski_parts(m)["ski"]
        x = body[:, 0]
        nose = body[x > x.max() - 0.1 * m.ref_length_m]
        tail = body[x < x.min() + 0.1 * m.ref_length_m]
        assert nose[:, 2].max() > tail[:, 2].max() + 0.5 * m.tip_rise_mm / 1000, f"{k}: no tip rise"
        assert abs(nose[:, 2].max() - tail[:, 2].mean()) > 0.03
        assert abs((x.max() - x.min()) - m.ref_length_m) < 1e-6, k
        # body mesh is outward-oriented (positive volume)
        V0, F0 = sm.ski_parts(m)["ski"]
        a, b, c = V0[F0[:, 0]], V0[F0[:, 1]], V0[F0[:, 2]]
        assert np.einsum("ij,ij->i", a, np.cross(b, c)).sum() > 0, k


def check_hardware_positions():
    for k in REAL:
        m = sm.SKIS[k]
        p = sm.ski_parts(m)
        assert set(p) == {"ski", "fin", "front_binding", "rear_binding"}, k
        L = m.ref_length_m
        fin = p["fin"][0]
        assert abs((fin[:, 0].max() + L / 2) - m.fin_lead_mm / 1000) < 1e-6
        assert abs((fin[:, 0].min() + L / 2) - m.fin_trail_mm / 1000) < 1e-6
        body = p["ski"][0]
        assert fin[:, 2].min() < body[:, 2].min() - 0.05, "fin should hang below the ski"
        fb = p["front_binding"][0]
        assert abs((fb[:, 0].min() + L / 2) - m.front_heel_mm / 1000) < 1e-6
    assert set(sm.ski_parts(sm.SKIS["simple"])) == {"ski"}


def check_vertex_count_scaled_length():
    m = sm.SKIS["neo3"]
    V, _ = sm.ski_mesh(m, length_m=1.727)
    assert abs((V[:, 0].max() - V[:, 0].min()) - 1.727) < 1e-6


def check_simple_matches_current_board():
    """Today's _ski_mesh: length 1.7 m, width 0.17 m, thickness 0.03 m, tip rise 0.10 m."""
    m = sm.SKIS["simple"]
    V, _ = sm.ski_mesh(m)
    L = V[:, 0].max() - V[:, 0].min(); W = V[:, 1].max() - V[:, 1].min()
    assert abs(L - 1.7) / 1.7 < 0.05, L
    assert abs(W - 0.17) / 0.17 < 0.05, W
    assert abs((V[:, 2].max() - V[:, 2].min()) - 0.13) < 0.04          # tip rise 0.10 + 0.03 thick
    x, y = sm.outline_xy(m)
    u = (x[:120] / 1.7) + 0.5
    ref = 0.085 * np.sqrt(np.clip(1 - np.abs(2 * u - 1) ** 6, 0, 1)) * (1 - 0.45 * np.clip((u - 0.55) / 0.45, 0, 1) ** 2)
    assert np.allclose(y[:120], ref, atol=1e-9)


def check_trace_kwargs_and_text():
    for m in sm.SKIS.values():
        kw = sm.ski_mesh_trace_kwargs(m)
        assert kw["color"].startswith("#") and kw["flatshading"] is False and 0 < kw["opacity"] <= 1
        assert m.character and m.source_note and m.variant
    assert len({m.color for m in sm.SKIS.values()}) == 4
    assert "estimat" in sm.SKIS["neo3"].source_note.lower()


ALL = [v for k, v in sorted(globals().items()) if k.startswith("check_") and callable(v)]

if __name__ == "__main__":
    for fn in ALL:
        fn(); print("ok  ", fn.__name__)
    print(f"{len(ALL)} checks passed")
