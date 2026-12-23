"""
ui_common.py - shared pieces for the SkiIMU dashboard (pages live in views/).

SESSION-STATE KEYS (set by dashboard.py's sidebar, read by every page)
  source              "mine" | "demo"        data source switch
  data_folder         str                    data folder under Advanced (used when source == "mine")
  present             bool                   Present mode (captions on, settings/downloads hidden by pages)
  uploaded_csv        (name, text) | absent  a dropped CSV analysed once, never saved
  selected_recording  str | absent           file name of the recording chosen on Analyze

  _synth_drawn        bool                   set by dashboard.py when the global SYNTHETIC banner was drawn this run

Chart helpers (TOKENS, apply_template, add_turn_bands) are re-exported from ski_plots.

v3 additions: page_header, section_title, chip_row, empty_state, steps_strip, direction_badge, sidebar_brand_css
(via inject_css), toast_ok, nav_link. Everything from v2 keeps its name and signature.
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
_LEVEL = {"OK": (T["ok"], T["ok_bg"], T["ok"]), "WARN": (T["warn"], T["warn_bg"], T["warn_text"]),
          "BAD": (T["bad"], T["bad_bg"], T["bad"]), "INFO": (T["left"], T["left_band"], T["left_text"])}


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


PLOT_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"],
               "responsive": True}


def show_fig(fig, **kw):
    """Full-width Plotly chart (no Streamlit theme override, so our template is what you see).
    Extra keyword arguments (key, on_select, selection_mode ...) go to st.plotly_chart."""
    st.plotly_chart(fig, width="stretch", theme=None, config=PLOT_CONFIG, **kw)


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
    if force or (is_demo() and not st.session_state.get("_synth_drawn")):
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


def _icon(name: str) -> str:
    return f'<span class="ski-icon" aria-hidden="true">{_esc(name)}</span>'


def chip_row(chips):
    """A row of status chips in ONE html block (wraps on narrow screens). chips = [(level, text), ...]
    with level 'OK' / 'WARN' / 'BAD' / 'INFO'."""
    out = []
    for level, text in chips:
        dot, bg, fg = _LEVEL.get(str(level).upper(), _LEVEL["WARN"])
        out.append(f'<span class="ski-chip" style="background:{bg};color:{fg};border-color:{dot}">'
                   f'<span class="ski-dot" style="background:{dot}"></span>{_esc(text)}</span>')
    st.markdown('<div class="ski-chips">' + "".join(out) + "</div>", unsafe_allow_html=True)


def page_header(title: str, subtitle: str | None = None, icon: str | None = None, chips=None):
    """The header every page starts with: rounded icon tile, title, one-line subtitle and status chips.
    `icon` is a Material Symbols name (e.g. 'monitoring'). The SYNTHETIC banner is drawn by dashboard.py
    above this (or by synthetic_badge())."""
    ic = f'<div class="ski-head-icon">{_icon(icon)}</div>' if icon else ""
    sub = f'<div class="ski-head-sub">{_esc(subtitle)}</div>' if subtitle else ""
    chip_html = ""
    if chips:
        parts = []
        for level, text in chips:
            dot, bg, fg = _LEVEL.get(str(level).upper(), _LEVEL["WARN"])
            parts.append(f'<span class="ski-chip" style="background:{bg};color:{fg};border-color:{dot}">'
                         f'<span class="ski-dot" style="background:{dot}"></span>{_esc(text)}</span>')
        chip_html = '<div class="ski-chips">' + "".join(parts) + "</div>"
    st.markdown(f'<div class="ski-head">{ic}<div class="ski-head-text"><h1 class="ski-h1">{_esc(title)}</h1>'
                f'{sub}</div></div>{chip_html}', unsafe_allow_html=True)


def section_title(text: str, sub: str | None = None):
    """Small section heading used inside pages (consistent size, optional one-line explanation)."""
    s = f'<div class="ski-sec-sub">{_esc(sub)}</div>' if sub else ""
    st.markdown(f'<div class="ski-sec"><div class="ski-sec-t">{_esc(text)}</div>{s}</div>', unsafe_allow_html=True)


def direction_badge(label: str, direction: str) -> str:
    """HTML for a small coloured turn badge ('L2' blue for left, 'R3' orange for right). Returns a string."""
    cls = "ski-dir-l" if direction == "left" else "ski-dir-r" if direction == "right" else "ski-dir-n"
    return f'<span class="ski-dir {cls}">{_esc(label)}</span>'


def empty_state(icon: str, title: str, text: str, page: str | None = None, button: str | None = None):
    """A friendly 'nothing here yet' card with a clear next step (a link-button to another page)."""
    st.markdown(f'<div class="ski-empty"><div class="ski-empty-icon">{_icon(icon)}</div>'
                f'<div class="ski-empty-t">{_esc(title)}</div><div class="ski-empty-x">{_esc(text)}</div></div>',
                unsafe_allow_html=True)
    if page and button:
        st.page_link(page, label=button, icon=":material/arrow_forward:", width="stretch")


def steps_strip(items, current: int):
    """Numbered steps strip. items = [(title, sub), ...]; `current` is 1-based; earlier steps show a tick."""
    cells = []
    for i, (title, sub) in enumerate(items, start=1):
        cls = "cur" if i == current else "done" if i < current else ""
        mark = "✓" if i < current else str(i)
        cells.append(f'<div class="ski-step {cls}"><span class="ski-step-n">{mark}</span><div><div class="ski-step-t">'
                     f'{_esc(title)}</div><div class="ski-step-s">{_esc(sub)}</div></div></div>')
    st.markdown('<div class="ski-steps">' + "".join(cells) + "</div>", unsafe_allow_html=True)


def toast_ok(text: str):
    """Short confirmation pop-up (st.toast) with a tick icon."""
    st.toast(text, icon=":material/check_circle:")


def note_box(kind: str, text: str):
    """Soft coloured callout (kind 'info' / 'warn' / 'ok' / 'bad'). Text is escaped; **bold** is not parsed."""
    lvl = {"info": "INFO", "warn": "WARN", "ok": "OK", "bad": "BAD"}.get(kind, "INFO")
    dot, bg, fg = _LEVEL[lvl]
    st.markdown(f'<div class="ski-note" style="background:{bg};border-color:{dot};color:{fg}">{_esc(text)}</div>',
                unsafe_allow_html=True)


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
    h1 = "34px" if big else "28px"
    css = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap');
html, body, .stApp, .stApp p, .stApp li, .stApp label, .stApp h1, .stApp h2, .stApp h3, .stApp h4,
.stApp button, .stApp input, .stApp textarea, .stApp [data-baseweb="tab"], .stApp [data-testid="stMarkdownContainer"],
.stApp [data-testid="stCaptionContainer"] { font-family: Inter, system-ui, -apple-system, "Segoe UI", sans-serif; }
[data-testid="stIconMaterial"], [class*="material-symbols"], [data-testid="stIcon"] span, .ski-icon {
  font-family: "Material Symbols Rounded", "Material Symbols Outlined" !important; }
.ski-icon { font-weight: 400; font-style: normal; line-height: 1; letter-spacing: normal; text-transform: none;
  white-space: nowrap; font-feature-settings: "liga"; -webkit-font-feature-settings: "liga"; font-size: 26px;
  display: inline-block; }
.stApp { background: @bg@; color: @text@; }
.stApp p, .stApp li, .stApp label { font-size: @base@; }
.block-container { padding-top: 2.2rem; max-width: 1360px; }
header[data-testid="stHeader"] { background: transparent; }
h1, h2, h3, h4 { color: @text@; letter-spacing: -0.01em; }
[data-testid="stMarkdownContainer"] h1 { font-size: 26px; } [data-testid="stMarkdownContainer"] h2 { font-size: 21px; }
[data-testid="stMarkdownContainer"] h3 { font-size: 17px; }
h4 { font-size: 1.1rem; font-weight: 650; margin-top: .4rem; }
a { color: @left@; }

/* ---------- sidebar */
[data-testid="stSidebar"] { background: @surface@; border-right: 1px solid @border@; }
[data-testid="stSidebar"] p, [data-testid="stSidebar"] label { font-size: 15px; }
[data-testid="stSidebarHeader"]::before { content: "SkiIMU"; font-weight: 800; font-size: 22px; letter-spacing: -0.02em;
  color: @left@; padding-left: 4px; flex: 1; }
[data-testid="stSidebarHeader"] { align-items: center; }
[data-testid="stSidebarNav"] ul { gap: 2px; }
[data-testid="stSidebarNavLink"] { border-radius: 8px; min-height: 40px; }
[data-testid="stSidebarNavLink"][aria-current="page"] { background: @left_band@; color: @left_text@; font-weight: 650; }
[data-testid="stSidebarNavSeparator"] { color: @muted@; font-size: 12px; font-weight: 700; letter-spacing: .06em;
  text-transform: uppercase; }
.ski-side-cap { color: @muted@; font-size: 12px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase;
  margin: 14px 0 4px 0; }

/* ---------- header, sections */
.ski-head { display: flex; align-items: center; gap: 14px; margin: 2px 0 6px 0; }
.ski-head-icon { flex: none; width: 48px; height: 48px; border-radius: 12px; background: @left_band@; color: @left@;
  display: flex; align-items: center; justify-content: center; border: 1px solid #C5D6F0; }
.ski-head-text { min-width: 0; }
.stApp h1.ski-h1 { font-size: @h1@ !important; font-weight: 750; line-height: 1.15; margin: 0; padding: 0; color: @text@;
  overflow-wrap: anywhere; letter-spacing: -0.02em; }
.ski-head-sub { color: @text2@; font-size: 15px; margin-top: 2px; }
.ski-chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0 12px 0; }
.ski-sec { margin: 18px 0 8px 0; }
.ski-sec-t { font-size: 18px; font-weight: 700; color: @text@; letter-spacing: -0.01em; }
.ski-sec-sub { color: @muted@; font-size: 14px; margin-top: 1px; }

/* ---------- cards / containers */
div[data-testid="stVerticalBlockBorderWrapper"] { border-radius: 12px; }
[data-testid="stVerticalBlockBorderWrapper"] > div[class*="st-emotion"] { border-radius: 12px; }
[data-testid="stPlotlyChart"], [data-testid="stDataFrame"], [data-testid="stExpander"] {
  background: @surface@; border: 1px solid @border@; border-radius: 12px; box-shadow: 0 1px 2px rgba(20,24,33,.04); }
[data-testid="stExpander"] details { border: none; }
[data-testid="stExpander"] summary { font-weight: 600; }
[data-testid="stPlotlyChart"] { padding: 4px; }
[data-testid="stDataFrame"] { overflow-x: auto; }
[data-testid="stMetric"] { background: @surface@; border: 1px solid @border@; border-radius: 12px; padding: 10px 14px; }
[data-testid="stAlert"] { border-radius: 12px; }
[data-testid="stForm"] { border-radius: 12px; border-color: @border@; background: @surface@; }
.ski-card-t { font-weight: 700; font-size: 16px; margin-bottom: 2px; }

/* ---------- tabs, buttons, pills */
[data-baseweb="tab-list"] { overflow-x: auto !important; max-width: 100%; scrollbar-width: thin; gap: 6px;
  border-bottom: 1px solid @border@; }
[data-baseweb="tab-list"] button { flex: none; }
[data-baseweb="tab"] { font-weight: 600; }
[data-baseweb="tab"][aria-selected="true"] { color: @left@; }
[data-baseweb="tab-highlight"] { background-color: @left@ !important; height: 3px !important; }
[data-testid="stTabs"], [data-testid="stTabs"] > div { max-width: 100%; min-width: 0; }
.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button,
[data-testid="stPageLink"] a { min-height: 44px; border-radius: 10px; font-weight: 600; }
.stButton > button[kind="primary"], [data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"] {
  box-shadow: 0 1px 2px rgba(31,95,191,.35); }
[data-testid="stPageLink"] a { border: 1px solid @border@; background: @surface@; justify-content: center;
  box-shadow: 0 1px 2px rgba(20,24,33,.04); }
[data-testid="stPageLink"] a:hover { border-color: @left@; background: @left_band@; }
[data-testid="stPills"] button, [data-testid="stSegmentedControl"] button { min-height: 40px; font-weight: 600; }
[data-testid="stPills"] { gap: 6px; }

/* ---------- tiles, chips, lists */
.ski-synth { display: block; background: @warn_bg@; color: @warn_text@; border: 1px solid @warn@;
  border-radius: 10px; padding: 7px 14px; font-weight: 700; letter-spacing: .02em; margin: 0 0 12px 0;
  font-size: 14px; }
.ski-chip { display: inline-flex; align-items: flex-start; gap: 8px; border: 1px solid; border-radius: 999px;
  padding: 4px 12px; font-weight: 600; font-size: 14px; line-height: 1.35; white-space: normal;
  overflow: visible; max-width: 100%; margin: 0 6px 6px 0; }
.ski-chips .ski-chip { margin: 0; }
.ski-dot { display: inline-block; flex: none; width: 10px; height: 10px; border-radius: 50%; margin-top: 5px; }
.ski-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 150px), 1fr)); gap: 12px;
  margin: 4px 0 12px 0; }
.ski-tile { background: @surface@; border: 1px solid @border@; border-radius: 12px; padding: 12px 14px;
  min-width: 0; margin-bottom: 8px; box-shadow: 0 1px 2px rgba(20,24,33,.04); }
.ski-grid .ski-tile { margin-bottom: 0; }
.ski-label { color: @muted@; font-size: 13px; font-weight: 600; overflow-wrap: anywhere; }
.ski-value { font-family: "IBM Plex Mono", monospace; font-size: @val@; font-weight: 600; color: @text@;
  line-height: 1.25; overflow-wrap: anywhere; }
.ski-sub { color: @text2@; font-size: 13px; font-family: "IBM Plex Mono", monospace; overflow-wrap: anywhere; }
.ski-cap { color: @muted@; font-size: 14px; margin-top: 6px; }
.ski-qlist { background: @surface@; border: 1px solid @border@; border-radius: 12px; padding: 6px 14px; }
.ski-qrow { display: flex; gap: 10px; align-items: flex-start; padding: 8px 0; border-bottom: 1px solid @grid@; }
.ski-qrow:last-child { border-bottom: none; }
.ski-qrow .ski-dot { margin-top: 6px; }
.ski-note { border: 1px solid; border-left-width: 5px; border-radius: 10px; padding: 9px 14px; margin: 6px 0 10px 0;
  font-size: 15px; }
.ski-dir { display: inline-block; border-radius: 8px; padding: 2px 10px; font-weight: 700; font-family: "IBM Plex Mono", monospace; }
.ski-dir-l { background: @left_band@; color: @left_text@; border: 1px solid @left@; }
.ski-dir-r { background: @right_band@; color: @right_text@; border: 1px solid @right@; }
.ski-dir-n { background: @grid@; color: @text2@; border: 1px solid @zero@; }
.ski-turn-head { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin: 6px 0 8px 0; font-size: 17px; }
.ski-turn-head .meta { color: @muted@; font-size: 14px; }

/* ---------- empty state, steps */
.ski-empty { text-align: center; background: @surface@; border: 1px dashed @zero@; border-radius: 14px;
  padding: 26px 18px 18px 18px; margin: 10px 0 8px 0; }
.ski-empty-icon { color: @left@; } .ski-empty-icon .ski-icon { font-size: 40px; }
.ski-empty-t { font-weight: 700; font-size: 18px; margin: 6px 0 4px 0; }
.ski-empty-x { color: @text2@; max-width: 560px; margin: 0 auto 4px auto; }
.ski-steps { display: flex; gap: 10px; flex-wrap: wrap; margin: 6px 0 14px 0; }
.ski-step { flex: 1 1 200px; display: flex; gap: 12px; align-items: center; background: @surface@;
  border: 1px solid @border@; border-radius: 12px; padding: 10px 14px; min-width: 0; }
.ski-step-n { flex: none; width: 30px; height: 30px; border-radius: 50%; background: @grid@; color: @text2@;
  display: flex; align-items: center; justify-content: center; font-weight: 700; }
.ski-step.cur { border: 2px solid @left@; background: @left_band@; padding: 9px 13px; }
.ski-step.cur .ski-step-n { background: @left@; color: #fff; }
.ski-step.done .ski-step-n { background: @ok@; color: #fff; }
.ski-step-t { font-weight: 700; color: @text@; }
.ski-step-s { color: @text2@; font-size: 13px; overflow-wrap: anywhere; }

/* ---------- home */
.ski-hero { background: linear-gradient(135deg, #1F5FBF 0%, #2F7BE0 100%); color: #fff; border-radius: 16px;
  padding: 22px 24px; margin: 4px 0 14px 0; }
.ski-hero h2 { color: #fff; margin: 0 0 4px 0; font-size: 26px; letter-spacing: -0.02em; }
.ski-hero p { color: #EAF1FC; margin: 0; font-size: 16px; }
.ski-status { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 230px), 1fr)); gap: 10px; }
.ski-status > div { background: @surface@; border: 1px solid @border@; border-radius: 12px; padding: 10px 14px; }
.ski-status .t { font-weight: 700; margin: 2px 0; }
.ski-status .x { color: @text2@; font-size: 14px; }

@media (min-width: 641px) { .st-key-an_rec_main { display: none; } }
@media (max-width: 640px) {
  [data-testid="stSegmentedControl"] button, [data-testid="stSegmentedControl"] label { min-height: 44px; }
  [data-testid="stSidebarNav"] a, [data-testid="stSidebarNavLink"] { min-height: 44px; display: flex; align-items: center; }
  [data-testid="stToggle"] label, [data-testid="stCheckbox"] label { min-height: 44px; align-items: center; }
  [data-testid="stExpander"] summary, [data-testid="stPopover"] button { min-height: 44px; }
  [data-testid="stButtonGroup"] button, [data-testid="stSidebarCollapseButton"] button,
  [data-testid="stExpandSidebarButton"], [data-testid="stExpandSidebarButton"] button, [data-testid="stSidebarCollapseButton"] { min-height: 44px; min-width: 44px; }
  [data-testid="stPills"] button { min-height: 44px; min-width: 44px; }
  [data-baseweb="tab"], [data-testid="stTab"] { min-height: 44px; }
  [data-baseweb="tab-list"] { gap: 12px !important; }
  [data-testid="stTab"] { padding-left: 0 !important; padding-right: 0 !important; }
  [data-testid="stTab"] p, [data-baseweb="tab-list"] button p { font-size: 14px !important; }
  .block-container { padding: 4rem .8rem 3rem .8rem; }
  .ski-grid { grid-template-columns: repeat(auto-fit, minmax(min(100%, 150px), 1fr)); gap: 8px; }
  .ski-value { font-size: @val_small@; }
  .stApp h1.ski-h1 { font-size: 20px !important; }
  .ski-head-icon { width: 40px; height: 40px; border-radius: 10px; }
  .ski-head-icon .ski-icon { font-size: 22px; }
  .ski-hero { padding: 16px; } .ski-hero h2 { font-size: 21px; }
}
</style>
"""
    subs = dict(T, base=base, val=val, val_small=val_small, h1=h1)
    for k, v in subs.items():
        css = css.replace(f"@{k}@", v)
    st.markdown(css, unsafe_allow_html=True)
