"""
ui_common.py - shared pieces for the SkiIMU dashboard (pages live in views/).

SESSION-STATE KEYS (set by dashboard.py's sidebar, read by every page)
  source              "mine" | "demo"        data source switch
  data_folder         str                    data folder under Advanced (used when source == "mine")
  present             bool                   Present mode (captions on, settings/downloads hidden by pages)
  uploaded_csv        (name, text) | absent  a dropped CSV analysed once, never saved
  selected_recording  str | absent           file name of the recording chosen on Analyze

Chart helpers (TOKENS, apply_template, add_turn_bands) are re-exported from ski_plots.
"""
from __future__ import annotations

import math
from pathlib import Path

import streamlit as st

import ski_core as sc
from ski_plots import TOKENS, apply_template, add_turn_bands  # noqa: F401  (re-exports)

HERE = Path(__file__).resolve().parent
DATA_DEFAULT = HERE.parent / "data"
DEMO_ROOT = HERE.parent / "demo_data"

T = TOKENS
_LEVEL = {"OK": (T["ok"], "#E6F4EC", T["ok"]), "WARN": (T["warn"], T["warn_bg"], T["warn_text"]),
          "BAD": (T["bad"], "#FDECEA", T["bad"])}


# ------------------------------------------------------------------ state accessors
def is_demo() -> bool:
    """True when the sidebar source switch is on the SYNTHETIC demo data."""
    return st.session_state.get("source") == "demo"


def data_root() -> Path:
    """DEMO_ROOT in demo mode, else the data folder from the Advanced expander."""
    if is_demo():
        return DEMO_ROOT
    return Path(st.session_state.get("data_folder") or str(DATA_DEFAULT)).expanduser()


def mount_path() -> Path:
    """Where the mounting calibration lives: data_root()/config/mounting.json."""
    return data_root() / "config" / "mounting.json"


def present() -> bool:
    """True when Present mode is on."""
    return bool(st.session_state.get("present", False))


# ------------------------------------------------------------------ data helpers
def list_recordings(root: Path):
    """Recording CSVs under root/raw and root (truth files excluded), newest first."""
    files = []
    for pat in ("raw/*.csv", "*.csv"):
        files += list(Path(root).glob(pat))
    files = [f for f in files if "truth" not in f.name.lower()]
    return sorted(set(files), key=lambda p: (p.stat().st_mtime, p.name), reverse=True)


@st.cache_data(show_spinner=False)
def cached_recording(path: str, mtime: float):
    """Load a recording once per (path, modification time)."""
    return sc.load_recording(path)


def show_fig(fig):
    """Full-width Plotly chart (no Streamlit theme override, so our template is what you see)."""
    st.plotly_chart(fig, width="stretch", theme=None)


def show_df(df, **kw):
    """Full-width dataframe; scrolls sideways inside its box on narrow screens."""
    st.dataframe(df, width="stretch", **kw)


# ------------------------------------------------------------------ formatters
def _bad(x) -> bool:
    try:
        return x is None or math.isnan(float(x))
    except (TypeError, ValueError):
        return True


def _fmt(x, dp: int) -> str:
    return "—" if _bad(x) else f"{float(x):,.{dp}f}"


def fmt_rate(x) -> str:
    """Rates (deg/s): 0 dp, thousands separators, em dash for None/NaN."""
    return _fmt(x, 0)


def fmt_time(x) -> str:
    """Times and durations (s): 2 dp."""
    return _fmt(x, 2)


def fmt_g(x) -> str:
    """Acceleration (g): 2 dp."""
    return _fmt(x, 2)


def fmt_angle(x) -> str:
    """Angles (deg): 0 dp."""
    return _fmt(x, 0)


# ------------------------------------------------------------------ components
def _esc(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def synthetic_badge(force: bool = False):
    """Visible 'SYNTHETIC' badge in demo mode, or whenever force is True (e.g. a loaded demo file)."""
    if force or is_demo():
        st.markdown('<div class="ski-synth">SYNTHETIC — demo data, not measured</div>', unsafe_allow_html=True)


def status_chip(level: str, text: str):
    """Coloured chip, level 'OK'/'WARN'/'BAD'. Text wraps; it is never truncated."""
    dot, bg, fg = _LEVEL.get(str(level).upper(), _LEVEL["WARN"])
    st.markdown(f'<span class="ski-chip" style="background:{bg};color:{fg};border-color:{dot}">'
                f'<span class="ski-dot" style="background:{dot}"></span>{_esc(text)}</span>',
                unsafe_allow_html=True)


def _tile_html(label, value, sub=None, caption=None) -> str:
    s = f'<div class="ski-sub">{_esc(sub)}</div>' if sub else ""
    c = f'<div class="ski-cap">{_esc(caption)}</div>' if (caption and present()) else ""
    return (f'<div class="ski-tile"><div class="ski-label">{_esc(label)}</div>'
            f'<div class="ski-value">{_esc(value)}</div>{s}{c}</div>')


def number_tile(label: str, value: str, sub: str | None = None, caption: str | None = None):
    """A card: small label, big monospace value (IBM Plex Mono), optional sub-line, and a
    plain-English caption shown only in Present mode."""
    st.markdown(_tile_html(label, value, sub, caption), unsafe_allow_html=True)


def number_tiles(tiles):
    """Auto-fit grid of tiles (wraps/stacks on narrow screens). `tiles` = list of
    (label, value[, sub[, caption]]) tuples."""
    html = "".join(_tile_html(*t) for t in tiles)
    st.markdown(f'<div class="ski-grid">{html}</div>', unsafe_allow_html=True)


def quality_list(items):
    """One line per check with a coloured status dot. items = [(level, title, detail), ...]."""
    rows = []
    for level, title, detail in items:
        dot = _LEVEL.get(str(level).upper(), _LEVEL["WARN"])[0]
        rows.append(f'<div class="ski-qrow"><span class="ski-dot" style="background:{dot}"></span>'
                    f'<span><b>{_esc(title)}</b> — {_esc(detail)}</span></div>')
    st.markdown('<div class="ski-qlist">' + "".join(rows) + "</div>", unsafe_allow_html=True)


def present_caption(text: str):
    """Plain-English one-liner shown only in Present mode."""
    if present():
        st.caption(text)


# ------------------------------------------------------------------ CSS
def inject_css():
    """Page-wide styling; call once per run from dashboard.py. Also loads the fonts itself, so the
    look works even when .streamlit/config.toml is not picked up (e.g. run from the project root)."""
    big = present()
    base = "19px" if big else "16px"
    val = "34px" if big else "26px"
    val_small = "26px" if big else "20px"
    css = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap');
html, body, .stApp, .stApp p, .stApp li, .stApp label, .stApp h1, .stApp h2, .stApp h3, .stApp h4,
.stApp button, .stApp input, .stApp textarea, .stApp [data-baseweb="tab"], .stApp [data-testid="stMarkdownContainer"],
.stApp [data-testid="stCaptionContainer"] { font-family: Inter, system-ui, -apple-system, "Segoe UI", sans-serif; }
[data-testid="stIconMaterial"], [class*="material-symbols"], [data-testid="stIcon"] span {
  font-family: "Material Symbols Rounded", "Material Symbols Outlined" !important; }
[data-baseweb="tab-list"] { overflow-x: auto !important; max-width: 100%; scrollbar-width: thin; }
[data-baseweb="tab-list"] button { flex: none; }
[data-testid="stTabs"], [data-testid="stTabs"] > div { max-width: 100%; min-width: 0; }
.stApp { background: @bg@; color: @text@; }
.stApp p, .stApp li, .stApp label { font-size: @base@; }
[data-testid="stSidebar"] { background: @surface@; border-right: 1px solid @border@; }
[data-testid="stSidebar"] p, [data-testid="stSidebar"] label { font-size: 15px; }
.block-container { padding-top: 2.2rem; max-width: 1400px; }
h1, h2, h3, h4 { color: @text@; letter-spacing: -0.01em; }
.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button {
  min-height: 44px; border-radius: 8px; }
[data-testid="stPlotlyChart"], [data-testid="stDataFrame"], [data-testid="stExpander"] {
  background: @surface@; border: 1px solid @border@; border-radius: 10px; }
[data-testid="stPlotlyChart"] { padding: 4px; }
[data-testid="stDataFrame"] { overflow-x: auto; }
[data-testid="stMetric"] { background: @surface@; border: 1px solid @border@; border-radius: 10px; padding: 10px 14px; }
.ski-synth { display: inline-block; background: @warn_bg@; color: @warn_text@; border: 1px solid @warn@;
  border-radius: 8px; padding: 6px 12px; font-weight: 700; letter-spacing: .02em; margin-bottom: 8px; }
.ski-chip { display: inline-flex; align-items: flex-start; gap: 8px; border: 1px solid; border-radius: 999px;
  padding: 4px 12px; font-weight: 600; font-size: 14px; line-height: 1.35; white-space: normal;
  overflow: visible; max-width: 100%; margin: 0 6px 6px 0; }
.ski-dot { display: inline-block; flex: none; width: 10px; height: 10px; border-radius: 50%; margin-top: 5px; }
.ski-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 150px), 1fr)); gap: 12px;
  margin: 4px 0 12px 0; }
.ski-tile { background: @surface@; border: 1px solid @border@; border-radius: 10px; padding: 12px 14px;
  min-width: 0; margin-bottom: 8px; }
.ski-grid .ski-tile { margin-bottom: 0; }
.ski-label { color: @muted@; font-size: 13px; font-weight: 600; overflow-wrap: anywhere; }
.ski-value { font-family: "IBM Plex Mono", monospace; font-size: @val@; font-weight: 600; color: @text@;
  line-height: 1.25; overflow-wrap: anywhere; }
.ski-sub { color: @text2@; font-size: 13px; font-family: "IBM Plex Mono", monospace; overflow-wrap: anywhere; }
.ski-cap { color: @muted@; font-size: 14px; margin-top: 6px; }
.ski-qlist { background: @surface@; border: 1px solid @border@; border-radius: 10px; padding: 6px 14px; }
.ski-qrow { display: flex; gap: 10px; align-items: flex-start; padding: 8px 0; border-bottom: 1px solid @grid@; }
.ski-qrow:last-child { border-bottom: none; }
.ski-qrow .ski-dot { margin-top: 6px; }
@media (max-width: 640px) {
  [data-testid="stSegmentedControl"] button, [data-testid="stSegmentedControl"] label { min-height: 44px; }
  [data-testid="stSidebarNav"] a, [data-testid="stSidebarNavLink"] { min-height: 44px; display: flex; align-items: center; }
  [data-testid="stToggle"] label, [data-testid="stCheckbox"] label { min-height: 44px; align-items: center; }
  [data-testid="stExpander"] summary, [data-testid="stPopover"] button { min-height: 44px; }
  [data-testid="stButtonGroup"] button, [data-testid="stSidebarCollapseButton"] button,
  [data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapseButton"] { min-height: 44px; min-width: 44px; }
  [data-baseweb="tab"], [data-testid="stTab"] { min-height: 44px; }
  [data-baseweb="tab-list"] { gap: 12px !important; }
  [data-testid="stTab"] { padding-left: 0 !important; padding-right: 0 !important; }
  [data-testid="stTab"] p, [data-baseweb="tab-list"] button p { font-size: 14px !important; }
  .block-container { padding: 4rem .8rem 3rem .8rem; }
  .ski-grid { grid-template-columns: repeat(auto-fit, minmax(min(100%, 112px), 1fr)); gap: 8px; }
  .ski-value { font-size: @val_small@; }
}
</style>
"""
    subs = dict(T, base=base, val=val, val_small=val_small)
    for k, v in subs.items():
        css = css.replace(f"@{k}@", v)
    st.markdown(css, unsafe_allow_html=True)
