"""
ski_models.py - shapes of the rider's ski for the 3D motion page (pure numpy, no streamlit).

Source: docs/research/slalom_ski_models.md (Sections 4, 6).  What is published and what is not:
  * Radar Vapor Pro Build 2027: max width 174.1 mm at 66" [MFR-spec]; outline traced from Radar's own CAD
    render [MEAS].  D3 NEO III / ION 4: outlines traced from product photos [MEAS], about +-4 % (+-3.5 mm
    half-width); D3 publishes no widths.
  * Fin position/depth and front-boot heel position are manufacturer numbers [MFR-spec] (66" defaults).
  * Tip rise, tail kick, thickness, tunnel, bevels and rear-foot position are ESTIMATES [EST]; no maker
    publishes them.  Measuring the rider's own ski would replace them.
  * Only plain outline shapes are drawn.  No logos, graphics or trade dress.

Coordinate frame (same as _ski_mesh in views/motion3d.py): metres, x forward (nose at +x), y across,
z up.  The ski's GEOMETRIC CENTRE (halfway between tail end and nose end) is x = 0, and the mid-plane of the
flat part of the ski is z = 0.  The tail end is at x = -length/2, the nose end at x = +length/2.
Everything is scaled uniformly with `length_m / model.ref_length_m` (Radar scales one shape; assumed for D3).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np

INCH = 0.0254
STATIONS_PCT = (0, 10, 25, 40, 55, 70, 85, 95, 100)   # % of length from the tail


@dataclass(frozen=True)
class SkiModel:
    key: str
    name: str
    maker: str
    variant: str                      # model year / version text
    ref_length_m: float               # length the numbers below belong to (66" = 1.676 m)
    lengths_in: tuple                 # sizes listed by the maker (inches); () if not applicable
    half_widths_mm: tuple             # half-widths at STATIONS_PCT; 0 % = square tail before corner rounding
    max_width_mm: float               # published (Radar) or measured (D3) widest total width at ref length
    nose_mm: tuple                    # half-width 5 / 20 / 40 mm back from the tip end
    nose_note: str
    tail_corner: str                  # "round" | "chamfer"
    tail_corner_mm: float
    tip_rise_mm: float                # [EST] tip end above base line
    rocker_start: float               # fraction of length from tail where the tip rise begins (about 0.80)
    tail_kick_mm: float               # [EST]
    tail_kick_span: float
    thickness_mm: tuple               # (tail end, under bindings, tip end) [EST]
    front_heel_mm: Optional[float]    # back of front boot's heel, from tail [MFR-spec]
    rear_heel_mm: Optional[float]     # [EST]
    rear_toe_mm: Optional[float]      # [EST]
    fin_lead_mm: Optional[float]      # fin leading edge from tail [MFR-spec]
    fin_trail_mm: Optional[float]     # fin trailing edge from tail [MFR-spec]
    fin_depth_mm: Optional[float]     # [MFR-spec]
    character: str
    source_note: str
    color: str
    halfwidth_fn: Optional[Callable] = field(default=None, compare=False)  # Simple board only: s -> half-width mm

    @property
    def length_options_m(self):
        return tuple(round(x * INCH, 4) for x in self.lengths_in)

    @property
    def has_hardware(self) -> bool:
        return self.fin_lead_mm is not None


# ------------------------------------------------------------------ maths helpers
def _pchip(xs, ys, x):
    """Monotone cubic (Fritsch-Carlson, same as scipy PchipInterpolator) in numpy only."""
    xs = np.asarray(xs, float); ys = np.asarray(ys, float); x = np.asarray(x, float)
    h = np.diff(xs); d = np.diff(ys) / h; n = len(xs)
    m = np.zeros(n)
    for k in range(1, n - 1):
        if d[k - 1] * d[k] > 0:
            w1 = 2 * h[k] + h[k - 1]; w2 = h[k] + 2 * h[k - 1]
            m[k] = (w1 + w2) / (w1 / d[k - 1] + w2 / d[k])

    def end(h0, h1, d0, d1):
        e = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
        if np.sign(e) != np.sign(d0):
            return 0.0
        if np.sign(d0) != np.sign(d1) and abs(e) > 3 * abs(d0):
            return 3 * d0
        return e
    m[0] = end(h[0], h[1], d[0], d[1])
    m[-1] = end(h[-1], h[-2], d[-1], d[-2])
    i = np.clip(np.searchsorted(xs, x) - 1, 0, n - 2)
    t = (x - xs[i]) / h[i]
    h00 = 2 * t**3 - 3 * t**2 + 1; h10 = t**3 - 2 * t**2 + t
    h01 = -2 * t**3 + 3 * t**2; h11 = t**3 - t**2
    return h00 * ys[i] + h10 * h[i] * m[i] + h01 * ys[i + 1] + h11 * h[i] * m[i + 1]


def _halfwidth_mm(model: SkiModel, s):
    """Half-width in mm at the REFERENCE length for s = fraction of length from the tail (0 tail, 1 nose)."""
    s = np.clip(np.asarray(s, float), 0, 1)
    if model.halfwidth_fn is not None:
        return np.asarray(model.halfwidth_fn(s), float)
    L = model.ref_length_m * 1000.0
    pct = np.array(STATIONS_PCT[:-1], float); hw = np.array(model.half_widths_mm[:-1], float)
    body = _pchip(pct, hw, np.minimum(s * 100, 95.0))
    # nose: half-width grows like sqrt(distance from tip) (ellipse-like); PCHIP in sqrt(d)
    d = np.maximum((1 - s) * L, 0.0)
    d95 = 0.05 * L
    r = np.sqrt(np.minimum(d, d95))
    nose = _pchip([0, np.sqrt(5), np.sqrt(20), np.sqrt(40), np.sqrt(d95)],
                  [0, *model.nose_mm, hw[-1]], r)
    out = np.where(s > 0.95, nose, body)
    # tail corners (rounded or chamfered) over the last tail_corner_mm
    rc = model.tail_corner_mm
    if rc > 0:
        x = s * L
        near = x < rc
        if model.tail_corner == "chamfer":
            cut = rc - x
        else:
            cut = rc - np.sqrt(np.maximum(rc**2 - (rc - x) ** 2, 0.0))
        out = np.where(near, out - cut, out)
    return np.maximum(out, 0.0)


def _zc_mm(model: SkiModel, s):
    """Mid-plane height (rocker) in mm: tip rise over the front, small kick at the tail."""
    s = np.asarray(s, float)
    tip = model.tip_rise_mm * np.clip((s - model.rocker_start) / (1 - model.rocker_start), 0, 1) ** 2
    kick = model.tail_kick_mm * np.clip((model.tail_kick_span - s) / model.tail_kick_span, 0, 1) ** 2
    return tip + kick


def _thick_mm(model: SkiModel, s):
    t0, t1, t2 = model.thickness_mm
    return np.interp(s, [0, 0.3, 0.6, 1.0], [t0, t1, t1, t2])


def _stations(n):
    t = np.linspace(0, 1, n)
    return (1 - np.cos(np.pi * t)) / 2        # clustered at tail and nose


def _scale(model, length_m):
    return (model.ref_length_m if length_m is None else float(length_m)) / model.ref_length_m


# ------------------------------------------------------------------ outline
def outline_xy(model: SkiModel, n: int = 120, length_m: Optional[float] = None):
    """Closed top-view outline (x, y) in metres.  x is along the ski with the geometric centre at x = 0
    (tail at -L/2, nose at +L/2), y across.  n points per side; the first point is repeated at the end.
    Goes tail -> nose along +y, then nose -> tail along -y, then back to the start across the tail end."""
    f = _scale(model, length_m)
    L = model.ref_length_m * f
    s = _stations(n)
    hw = _halfwidth_mm(model, s) / 1000.0 * f
    x = (s - 0.5) * L
    X = np.r_[x, x[-2::-1]]
    Y = np.r_[hw, -hw[-2::-1]]
    return np.r_[X, X[0]], np.r_[Y, Y[0]]


# ------------------------------------------------------------------ mesh
def _ski_body(model, f, n):
    """Thin solid: n sections, each a 12-point ring (5 top, edge, 5 bottom, edge), bevelled, with a tail cap."""
    L = model.ref_length_m * f
    s = _stations(n)
    x = (s - 0.5) * L
    hw = _halfwidth_mm(model, s) / 1000.0 * f
    zc = _zc_mm(model, s) / 1000.0 * f
    t = _thick_mm(model, s) / 1000.0 * f
    b = np.minimum(0.006 * f, 0.4 * hw)                       # bevel inset
    k = np.linspace(-1, 1, 5)
    rings = []
    for i in range(n):
        ytop = k * (hw[i] - b[i]); ybot = k * max(hw[i] - 2 * b[i], 0.0)
        crown = 0.15 * t[i] * (1 - k**2)
        top = [(x[i], ytop[j], zc[i] + t[i] / 2 + crown[j]) for j in range(5)]
        er = (x[i], hw[i], zc[i] + 0.1 * t[i])
        bot = [(x[i], ybot[j], zc[i] - t[i] / 2) for j in range(4, -1, -1)]
        el = (x[i], -hw[i], zc[i] + 0.1 * t[i])
        rings.append(top + [er] + bot + [el])
    V = np.array(rings).reshape(-1, 3)
    m = 12
    tri = []
    for i in range(n - 1):
        for j in range(m):
            a, bq = i * m + j, i * m + (j + 1) % m
            c, d = (i + 1) * m + (j + 1) % m, (i + 1) * m + j
            tri += [(a, bq, c), (a, c, d)]
    c0 = len(V)                                               # tail cap: fan from the ring centre
    V = np.vstack([V, V[:m].mean(axis=0)])
    for j in range(m):
        tri.append((c0, (j + 1) % m, j))
    F = np.array(tri)
    return V, _orient(V, F)


def _orient(V, F):
    """Flip triangle winding if needed so the signed volume is positive (normals point outward)."""
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    vol = np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6
    return F[:, ::-1].copy() if vol < 0 else F


def _box(x0, x1, y0, y1, z0, z1):
    V = np.array([[x, y, z] for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)], float)
    F = np.array([(0, 2, 3), (0, 3, 1), (4, 5, 7), (4, 7, 6), (0, 1, 5), (0, 5, 4),
                  (2, 6, 7), (2, 7, 3), (0, 4, 6), (0, 6, 2), (1, 3, 7), (1, 7, 5)])
    return V, _orient(V, F)


def ski_parts(model: SkiModel, length_m: Optional[float] = None, n: int = 56) -> dict:
    """Separate meshes {name: (V, F)} so each can get its own colour: 'ski', and for the real skis 'fin',
    'front_binding', 'rear_binding' (simple boxes at the published front-heel / estimated rear-foot positions)."""
    f = _scale(model, length_m)
    L = model.ref_length_m * f
    parts = {"ski": _ski_body(model, f, n)}
    if not model.has_hardware:
        return parts

    def X(mm):                                                # distance from tail (mm at ref length) -> x
        return mm / 1000.0 * f - L / 2

    def zbase(mm, top=True):
        s = np.clip(mm / (model.ref_length_m * 1000.0), 0, 1)
        sgn = 1 if top else -1
        return float(_zc_mm(model, s) + sgn * _thick_mm(model, s) / 2) / 1000.0 * f

    def boot(heel_mm, toe_mm, height_m, half_w_m):
        xm = 0.5 * (heel_mm + toe_mm)
        hw = float(_halfwidth_mm(model, xm / (model.ref_length_m * 1000.0))) / 1000.0 * f
        w = min(half_w_m * f, 0.7 * hw)
        z0 = zbase(xm) - 0.001 * f
        return _box(X(heel_mm), X(toe_mm), -w, w, z0, z0 + height_m * f)

    parts["front_binding"] = boot(model.front_heel_mm, model.front_heel_mm + 290, 0.065, 0.050)
    parts["rear_binding"] = boot(model.rear_heel_mm, model.rear_toe_mm, 0.035, 0.050)
    # fin: thin swept blade under the tail (outline shape [EST]; position and depth [MFR-spec])
    xt, xl, dep = model.fin_trail_mm, model.fin_lead_mm, model.fin_depth_mm
    zb = zbase(0.5 * (xt + xl), top=False) + 0.001 * f
    poly = [(xt, 0.0), (xl, 0.0), (xl - 0.30 * (xl - xt), -dep), (xt + 0.30 * (xl - xt), -dep)]
    ht = 0.002 * f
    V = np.array([[X(px), sy * ht, zb + pz / 1000.0 * f] for sy in (-1, 1) for px, pz in poly])
    tri = [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6)]
    for i in range(4):
        j = (i + 1) % 4
        tri += [(i, j, 4 + j), (i, 4 + j, 4 + i)]
    parts["fin"] = (V, _orient(V, np.array(tri)))
    return parts


def ski_mesh(model: SkiModel, length_m: Optional[float] = None, n: int = 56):
    """Whole ski (body + fin + binding blocks for the real skis) as ONE mesh: (vertices Nx3, (i, j, k) index
    arrays).  Same frame as _ski_mesh in views/motion3d.py.  Pass the result to go.Mesh3d(x=V[:,0], ..., i=i, j=j,
    k=k, **ski_mesh_trace_kwargs(model)).  Use ski_parts() instead to colour parts separately."""
    Vs, Fs, off = [], [], 0
    for V, F in ski_parts(model, length_m, n).values():
        Vs.append(V); Fs.append(F + off); off += len(V)
    V = np.vstack(Vs); F = np.vstack(Fs)
    return V, (F[:, 0].copy(), F[:, 1].copy(), F[:, 2].copy())


def ski_mesh_trace_kwargs(model: SkiModel) -> dict:
    """Plotly Mesh3d styling: solid colour, smooth shading, soft lighting."""
    return dict(color=model.color, opacity=1.0, flatshading=False, hoverinfo="skip", showlegend=False,
                name=model.name,
                lighting=dict(ambient=0.55, diffuse=0.85, specular=0.25, roughness=0.55, fresnel=0.15),
                lightposition=dict(x=200, y=-300, z=500))


PART_COLORS = {"fin": "#8A93A0", "front_binding": "#2B3038", "rear_binding": "#3A404A"}


def ski_part_trace_kwargs(model: SkiModel, part: str) -> dict:
    kw = ski_mesh_trace_kwargs(model)
    if part != "ski":
        kw.update(color=PART_COLORS[part], name=part.replace("_", " "),
                  lighting=dict(ambient=0.6, diffuse=0.7, specular=0.1, roughness=0.8))
    return kw


# ------------------------------------------------------------------ the models
def _simple_hw(s):
    """Today's generic shape from _ski_mesh (170 mm wide, 1.7 m long): rounded both ends, narrower nose."""
    u = np.asarray(s, float)
    return 85.0 * np.sqrt(np.clip(1 - np.abs(2 * u - 1) ** 6, 0, 1)) * (1 - 0.45 * np.clip((u - 0.55) / 0.45, 0, 1) ** 2)


_NOTE_D3 = ("Outline traced from D3 product photos, +-4 % (about +-3.5 mm half-width); D3 publishes no widths. "
            "Fin and front-boot heel positions are D3 published numbers (66\" defaults). Tip rise, tail kick, "
            "thickness and rear-foot position are ESTIMATES. NEO III and ION 4 outlines differ by less than the "
            "photo resolution, so the visible differences are small and partly illustrative. No brand artwork.")

SKIS = {
    "simple": SkiModel(
        key="simple", name="Simple board", maker="generic", variant="generic shape (no real ski)",
        ref_length_m=1.7, lengths_in=(),
        half_widths_mm=tuple(float(_simple_hw(p / 100)) for p in STATIONS_PCT),
        max_width_mm=170.0, nose_mm=(0, 0, 0), nose_note="rounded", tail_corner="round", tail_corner_mm=0.0,
        tip_rise_mm=100.0, rocker_start=0.78, tail_kick_mm=20.0, tail_kick_span=0.12,
        thickness_mm=(30.0, 30.0, 30.0),
        front_heel_mm=None, rear_heel_mm=None, rear_toe_mm=None, fin_lead_mm=None, fin_trail_mm=None,
        fin_depth_mm=None,
        character="A plain board shape used for the cleanest look. It is not a real ski; its width, tip rise and "
                  "thickness are drawn larger than life so the motion is easy to see.",
        source_note="Generic shape, 1.7 m x 170 mm, matching the original dashboard board. Not a measured ski.",
        color="#5B8FD6", halfwidth_fn=_simple_hw),
    "neo3": SkiModel(
        key="neo3", name="D3 NEO III", maker="D3", variant="NEO III (current as of Dec 2026)",
        ref_length_m=66 * INCH, lengths_in=(64, 65, 66, 67, 68),
        half_widths_mm=(30.0, 42.4, 59.4, 76.1, 84.2, 86.4, 79.9, 58.1, 0.0),
        max_width_mm=173.5, nose_mm=(23.0, 35.0, 45.0), nose_note="elliptical nose",
        tail_corner="round", tail_corner_mm=14.0,
        tip_rise_mm=50.0, rocker_start=0.80, tail_kick_mm=5.0, tail_kick_span=0.10,
        thickness_mm=(10.0, 22.0, 8.0),
        front_heel_mm=746.0, rear_heel_mm=430.0, rear_toe_mm=720.0,
        fin_lead_mm=176.0, fin_trail_mm=18.7, fin_depth_mm=62.5,
        character="Quickest-turning D3 (maker claim): wider forebody, narrow tail and higher rocker, made for "
                  "skiers who move forward over the ski and attack the buoy. Expect fast rotation into angle; "
                  "a skier sitting back may sink the narrow tail. All of this is hypothesis, not measured here.",
        source_note=_NOTE_D3, color="#46B3A4"),
    "ion4": SkiModel(
        key="ion4", name="D3 ION 4", maker="D3", variant="ION 4 (2026; same shape as ION III)",
        ref_length_m=66 * INCH, lengths_in=(62.5, 64, 65, 66, 67, 68),
        half_widths_mm=(30.0, 42.5, 59.3, 75.7, 84.9, 85.9, 78.8, 58.4, 0.0),
        max_width_mm=173.0, nose_mm=(23.5, 35.5, 45.0), nose_note="elliptical nose",
        tail_corner="round", tail_corner_mm=14.0,
        tip_rise_mm=45.0, rocker_start=0.80, tail_kick_mm=5.0, tail_kick_span=0.10,
        thickness_mm=(10.0, 22.0, 8.0),
        front_heel_mm=749.0, rear_heel_mm=430.0, rear_toe_mm=720.0,
        fin_lead_mm=176.1, fin_trail_mm=19.1, fin_depth_mm=62.6,
        character="Traditional shape (maker claim): widest tail and shallowest tunnel of the D3 line, best ridden "
                  "balanced over the centre of the ski for round, carved, symmetrical turns. Described as "
                  "forgiving; any difference from the NEO III on the water is a hypothesis to test.",
        source_note=_NOTE_D3, color="#D8B35A"),
    "vapor2027": SkiModel(
        key="vapor2027", name="Radar Vapor Pro Build", maker="Radar", variant="Pro Build 2027 (new shape by Matt Rini)",
        ref_length_m=66 * INCH, lengths_in=(65, 66, 67, 68, 69.5),
        half_widths_mm=(30.0, 43.0, 60.7, 77.9, 86.2, 87.0, 80.9, 59.4, 0.0),
        max_width_mm=174.1, nose_mm=(24.0, 42.0, 48.0), nose_note="blunt, full round nose",
        tail_corner="chamfer", tail_corner_mm=13.0,
        tip_rise_mm=45.0, rocker_start=0.80, tail_kick_mm=2.0, tail_kick_span=0.10,
        thickness_mm=(10.0, 22.0, 8.0),
        front_heel_mm=749.0, rear_heel_mm=430.0, rear_toe_mm=720.0,
        fin_lead_mm=176.4, fin_trail_mm=18.5, fin_depth_mm=62.7,
        character="Narrower forebody and slightly wider tail than before, steeper sidewalls, and a 7-inch flat "
                  "spot behind the rear ankle (maker claims). Said to roll onto edge early, carry speed with "
                  "little input and keep the tip engaged through the finish; offside stalls on older Vapors "
                  "were reported by riders. Hypotheses only.",
        source_note="Max width 174.1 mm at 66\" is a Radar published number; outline traced from Radar's own CAD "
                    "render (about 0.7 % off the published width ratio), no brand artwork. Fin and front-boot heel "
                    "are Radar published numbers. Tip rise, tail kick, thickness and rear-foot position are "
                    "ESTIMATES. The 2026 Vapor has a slightly different, more pointed shape.",
        color="#D0736A"),
}


def ski_choices() -> list:
    """Display names in menu order: Simple board first, then the three skis."""
    return [SKIS[k].name for k in ("simple", "neo3", "ion4", "vapor2027")]


def ski_by_name(name: str) -> SkiModel:
    """Look a model up by display name (falls back to the Simple board)."""
    for m in SKIS.values():
        if m.name == name:
            return m
    return SKIS["simple"]


DEFAULT_SKI = "simple"
