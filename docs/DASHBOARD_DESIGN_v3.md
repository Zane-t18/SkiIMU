# Dashboard design v3 (2026-12-23)

Builds on the agreed v2 spec (`DASHBOARD_REDESIGN.md`, archived designs in `archive/`). Every hard requirement of v2 is kept: analysis numbers unchanged, SYNTHETIC labelling, Import never deletes, Present mode, usable at 390 px, `start_dashboard.bat` and `streamlit run dashboard.py` from `python/`, 3D motion page in the navigation.

## Goals
1. **Obvious next step.** A beginner (and a reviewer opening Present mode) should always see what to click next.
2. **Interactive, not just charts.** A turn can be opened by clicking it on the chart, its label pill, or a table row.
3. **One look.** Every page starts with the same header and uses the same cards, chips, tiles and spacing.
4. **Honest.** Status text says what was tested and how; demo data carries one amber SYNTHETIC banner on every page.
5. **Phone at the lake.** Single column, 44 px touch targets, no sideways page scroll.

## Navigation
`st.navigation` with sections (the sidebar shows the section names):

| Section | Pages |
|---|---|
| (top) | **Home** (default page) |
| Data | Import |
| Analyse | Analyze, 3D motion, Compare |
| Setup | Calibrate, Reference |

Why Home is the default: it answers "what is this, what is new, what do I do?" in one screen, which is what a first-time user or a reviewer needs. Analyze is one click away from the sidebar, from the Home card ("Open in Analyze", which also opens the newest recording) and from the "What to do next" row. Home never changes data and uses the same default analysis settings as Analyze.

Sidebar (all pages): the "SkiIMU" wordmark is drawn by CSS at the top (no image file); then navigation; then **Data source** (My data / Demo · SYNTHETIC), **Present mode**, **Advanced** (data folder); on Analyze also the **Recordings** list with search.

## Components (`python/ui_common.py`)
All v2 functions keep their names and signatures. New:

| Function | Purpose |
|---|---|
| `page_header(title, subtitle, icon, chips)` | Icon tile, title, one-line subtitle, status chips. First thing on every page. |
| `section_title(text, sub)` | Section heading with optional one-line help. |
| `chip_row(chips)`, `status_chip` | Status chips (`OK`, `WARN`, `BAD`, new `INFO`). Text wraps, never truncated. |
| `direction_badge(label, direction)` | `L1` blue / `R2` orange badge (HTML string). |
| `empty_state(icon, title, text, page, button)` | Friendly "nothing here yet" card with a link-button to the next step. |
| `steps_strip(items, current)` | Numbered steps (used by Import and Calibrate). |
| `note_box(kind, text)` | Soft callout (info / warn / ok / bad). |
| `toast_ok(text)` | `st.toast` with a tick, for saves and imports. |
| `show_fig(fig, **kw)` | Now forwards `key`, `on_select` ... to `st.plotly_chart` and hides the Plotly logo and lasso/select tools. |

The SYNTHETIC banner is drawn once by `dashboard.py` at the top of every page when the demo source is on (this also covers the 3D page). `synthetic_badge()` stays in each page and is silent when the banner is already there; with `force=True` it still draws (a demo-marked file opened under My data).

## Tokens
Colours (in `ski_plots.TOKENS`, used by charts and CSS alike). Changes from v2 are marked.

| Token | Value | Use |
|---|---|---|
| bg | `#F4F6FA` (was `#F6F7F9`) | page |
| surface / border | `#FFFFFF` / `#E1E5EC` | cards, charts, tables; radius 12 px, 1 px shadow |
| text / text2 / muted | `#141821` / `#3A4250` / `#525B69` | all at least 4.5:1 on white |
| left / left_band / left_text | `#1F5FBF` / `#DCE7F7` / `#174A96` (text new) | left turns, primary buttons |
| right / right_band / right_text | `#C2570C` / `#FBE5D3` / `#9A4106` (text new) | right turns |
| left_sel / right_sel (new) | `#B9D0F2` / `#F6C9A3` | the selected turn's band |
| ok / warn / bad | `#1E7A46` / `#C08A00` (text `#6E4500` on `#FFF4DB`) / `#B42318`; backgrounds `ok_bg`, `bad_bg` added | status |

Why `left_text` / `right_text`: orange `#C2570C` on its pale band is only 3.9:1, so text that sits on a band or chip uses the darker `#9A4106` (about 6:1). Blue and orange remain the only direction colours, and the labels L/R repeat the information so colour is never the only cue.

Type scale: page title 28 px (20 px on phone; 34 px in Present), section title 18 px, body 16 px (19 px in Present), tile label 13 px, tile value 26 px monospace (34 px in Present). Fonts: Inter and IBM Plex Mono, loaded by the theme and again by CSS so the look works when started from the project root.

## Pages
- **Home** (new): hero header, *Latest recording* card (quality chip, three tiles, small yaw chart with turn bands, "Open in Analyze", "See it in 3D"), *What to do next* (Import, Analyze, Compare), *Project status* (what is bench-tested, what is not: no on-water data, foot-pressure sensors not built). Empty state when there are no recordings: "Import from the logger" and "Try the SYNTHETIC demo data".
- **Analyze**: header with file name, session line and quality / mounting chips; Settings popover and **Save to summary**, which now opens a confirmation dialog (what is written and where; warns if settings are not at defaults) and ends with a toast. Four tiles. Tabs: Overview, Turns (N), Data quality, Session notes (unchanged content).
  - The **Turn detection & filters** panel stays at the top of Overview (same sliders, same keys). It is collapsed while the settings are at their defaults and open once something is changed.
  - **Yaw rate chart is clickable**: each turn has a marker at its sharpest moment, and any point of the line inside a turn also selects it. The selected turn's band gets a stronger fill. "Not counted as turns" stays right under the chart.
  - **Selected turn** (pills L1 R2 ...): badge with direction and time, previous/next buttons, four tiles with "% vs average", and a close-up chart (filtered and raw yaw, band, labelled peak).
  - **Turns tab**: the table is row-selectable (selection opens the turn below and highlights it on the Overview chart), then the same turn detail with the context slider, an expander with all signals, consistency, and the profile overlay where the selected turn is drawn thick; filter sensitivity as before.
  - Phone: a compact "Recording" selector appears in the page (the sidebar list is hidden behind the menu button).
- **Import**: header, honest status note (copy and save bench-tested with the real RP2040 on 2026-11-29, runs s1010 and s1011; the "already imported" reconnect check is still to be confirmed), steps strip (shared component), same flow and checks. Toast after an import. It still only reads from the logger.
- **Compare**: same content and statistics; empty state with a link to Analyze; legend removed from the box plot; notes as callouts.
- **Calibrate**: three-step strip (Flat, Nose up, Flat again), instructions in an expander, still-segment chart, result and saved mounting. Saving and deleting the mounting each ask for confirmation in a dialog and show a toast.
- **Reference**: "How to read the dashboard" now has small visual examples (an illustrated chart labelled as invented numbers, turn badges, status chips, a number tile), then the full DEFINITIONS.md.

## Interactions
| Action | How |
|---|---|
| Open a turn | click its marker or the line inside it on the yaw chart; click its pill; click a row in the Turns table; previous/next buttons |
| Linked views | one shared selection (`an_turn`): chart highlight, pills, detail, table row, profile overlay |
| Confirm before writing | `st.dialog` for Save to summary and for saving or deleting the mounting |
| Feedback | `st.toast` after saving, importing, deleting |
| Help | tooltips on the sliders (unchanged), one-line section subtitles, empty states with a next step |

Implementation note: chart and table clicks arrive as `on_select` callbacks that set the pills' key before the page is redrawn. The chart's key contains a counter that is bumped when the selection came from somewhere else, which clears its own selection so the same marker can be clicked again. Only traces with markers are selectable in Plotly, so the line carries invisible markers.

## Present mode and phone rules
- **Present**: unchanged rules (settings, downloads and save hidden; a plain-English caption under each chart and tile; larger type; SYNTHETIC banner kept; the state persists across pages). The turn selection stays available.
- **Phone (390 px)**: no sideways page scroll (checked on every page), tiles 2 per row, header and buttons stack, tabs scroll inside their bar, buttons / pills / tabs at least 44 px (the Plotly help icons on sliders and Streamlit's own chip "x" buttons are smaller; they are third-party controls).

## What changed vs v2
New Home page and section navigation; global SYNTHETIC banner; shared page header; clickable turns with linked selection; turn detail redesigned; Save to summary and calibration saves confirmed by dialogs; toasts; empty states; steps strip shared; chart styling (white hover boxes, darker label colours, no stray legends); Import status text changed from "[SIMULATED]" to the real bench result; Reference gained visual examples. Not changed: every analysis call, default and number; the Settings keys (`DEFAULTS`); the CSV format; firmware.
