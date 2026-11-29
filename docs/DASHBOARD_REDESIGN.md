# Dashboard redesign spec (agreed 2026-11-29)

The design was worked out with Zane in claude.ai on a design canvas ("SkiIMU dashboard redesign": Analyze, Import, Phone screens).
This file is the build spec. Where it is silent, keep today's behaviour.

## Goals
- **Readable charts:** one signal per chart, consistent colours, no overlapping labels.
- **No long scroll:** each page is split into tabs; warnings collapse into one status chip.
- **One-button import** from the RP2040 logger (replaces running `pull_runs.py` by hand).
- **Three audiences:** Zane analysing at home (laptop); reviewers/MIT (**Present mode**); Zane **at the lake on his phone**, opening the dashboard that runs on the laptop over the same Wi-Fi or a phone hotspot.
- **Look:** clean lab instrument. Calm, light, data-first.

## Do not change
- Analysis results. `ski_core.py` maths, defaults and the CSV format stay the same. The demo runs must give the same turns and metrics as `demo_data/summary/turns_all.csv`.
- Firmware, `DEFINITIONS.md` location (`python/`), file layout under `data/`.
- `pull_runs.py` command-line behaviour (refactor its logic into reusable functions; the CLI keeps every flag).
- `streamlit run python/dashboard.py` and `start_dashboard.bat` keep working.
- SYNTHETIC labelling: demo data is clearly labelled on every page it appears.

## Structure
- `python/dashboard.py`: entry point only. `st.set_page_config`, theme helpers, sidebar, `st.navigation` with five pages.
- `python/views/` (one file per page): `import_runs.py`, `analyze.py`, `compare.py`, `calibrate.py`, `reference.py`.
- `python/ui_common.py`: shared pieces (status chip, number tile, quality list, SYNTHETIC badge, Present-mode helpers, Plotly template, number formatting).
- `python/.streamlit/config.toml`: theme (colours, font), `client.toolbarMode = "minimal"` (hides "Deploy").
- Page order in the nav: **Import · Analyze · Compare · Calibrate · Reference**. Analyze is the default page.

## Visual system
| Token | Value | Use |
|---|---|---|
| Background | `#F6F7F9` | page |
| Surface | `#FFFFFF`, border `#E2E5EA`, radius 10 px | cards, tables |
| Text | `#141821`; secondary `#3A4250`; muted `#525B69` | (all pass 4.5:1 on white) |
| Primary / left turn | `#1F5FBF`; band fill `#DCE7F7` | buttons, links, left turns |
| Right turn | `#C2570C`; band fill `#FBE5D3` | right turns |
| OK / WARN / BAD | `#1E7A46` / `#C08A00` (text `#6E4500` on `#FFF4DB`) / `#B42318` | status |
| Grid / zero line | `#EEF0F3` / `#C9CED6` | charts |
- **Fonts:** Inter for text; IBM Plex Mono (or the theme's monospace) for numbers in tiles and tables. If the installed Streamlit cannot load Google fonts through the theme, fall back to its default sans and say so.
- **Numbers:** units in headers, not cells ("Peak yaw rate (°/s)"). Rates 0 dp; times and durations 2 dp; g 2 dp; angles 0 dp; thousands separators. Never truncate a status ("WARN…" is a bug).
- **Charts (Plotly):** one signal per chart; signal line `#141821` 1.5 px; turn bands shaded blue (left) / orange (right) with labels L1, R2 … in a row **above** the plot area; light grid; y-axis title with unit; shared x axis "time since START (s)"; hover shows exact values; no legend when there is one line.

## Sidebar (all pages)
- Data source switch: **My data / Demo · SYNTHETIC** (replaces the checkbox). The data-folder path moves under an "Advanced" expander.
- **Present** toggle (see below).
- On Analyze only: the **Recordings** list (newest first; each row shows name, length, turn count once analysed, quality), with a search box.

## Analyze page
1. **Header:** file name + session; chips: SYNTHETIC (demo only), **Quality: OK/WARN/BAD · N notes** (click → Data quality tab), Mounting status. Buttons: **Settings** and **Save to summary** (primary).
2. **Settings** (popover or expander, closed by default; label shows "defaults" or "changed"): *Filter* (low-pass cutoff), *Turn detection* (start threshold, minimum peak, minimum rotation, events auto/manual), *Advanced* (boundary, minimum duration, merge gap, gyro bias source, channel, axis mapping, show raw overlay, orientation). **Reset to defaults** button.
3. **Number tiles:** Turns found (L · R), Mean turn duration (SD), Mean peak yaw rate (SD), Recording (length, measured rate, rows).
4. **Tabs:**
   - **Overview:** yaw-rate chart with turn bands (full width); total-acceleration chart; "More signals" buttons that each open one chart: roll rate, pitch rate, acceleration by axis, orientation estimate (with its caveat text).
   - **Turns (N):** friendly table (Turn, Direction, Start, Duration, Peak yaw rate, Rotation); "Show all metrics" toggle; Download CSV; turn detail (profile overlay, single-turn zoom, consistency, filter sensitivity) under the table.
   - **Data quality:** one line per check with a status dot: sample rate, timing gaps, missing reads, checksums, header, mounting, stop summary. Holds every message the page shows today in yellow boxes, plus the timing/raw inspector.
   - **Session notes:** the notes form and annotation editor (manual turns).

## Import page
- Steps strip: **1 Logger connected** (firmware version, port) → **2 Choose runs** → **3 Check & save**.
- Table of runs on the board: checkbox, run name, length (s), rows, stopped by, status (**New** / **Already imported**; already-imported = a file of the same name and size exists in `data/raw`, unticked by default).
- **Import N runs** button → progress → result card: per run, file CRC-32 ✓, row CRC-8 ✓, row count ✓; saved as `RP2040_sNNNN.csv` + `.meta.json` exactly as `pull_runs.py` writes them. Link: **Analyze the newest run**.
- **Never deletes** from the logger (no delete option in the UI).
- Clear errors: no board found; port busy ("close the Arduino IDE Serial Monitor"); a run that fails a check is not saved as good (follow `pull_runs.py`'s rule) and is shown in red with the reason.
- "Other ways to add data" expander: Uno bench recordings come from `serial_logger.py`; a dropped CSV can be analysed once (moved here from Analyze) and is not saved.

## Compare, Calibrate, Reference
- **Compare:** same content and statistics; apply the visual system (number tiles for A mean, B mean, B − A with 95 % CI, Hedges g; confounder list stays prominent; explanation in an expander).
- **Calibrate:** same logic. Bug: it opens on the newest file, not a calibration recording; default to the newest file whose name contains `cal` (else newest) and show the still-segment chart with the visual system.
- **Reference:** `DEFINITIONS.md` rendered, plus a short "How to read the dashboard" section.

## Present mode
For reviewers. When on: settings and download buttons hidden; every chart and tile gets a one-line plain-English caption ("Each shaded band is one turn around a buoy; the higher the peak, the faster the ski rotated"); larger type; SYNTHETIC badge still shown. State persists across pages (session state).

## Phone (≈390 px wide)
- Must be usable at 390 px: sidebar collapsed by default on narrow screens, tiles stack (3 small tiles may sit in one row), charts full width, tables scroll sideways inside their box, buttons ≥ 44 px tall.
- Reached from the phone via the laptop's "Network URL" that Streamlit prints. Document the steps (same Wi-Fi or phone hotspot; allow Python through the Windows firewall once).

## Known issues to check while building
- The **orientation estimate** panel looked empty in the Overview (screenshot 2026-11-29, demo run A). Find out why before replacing the chart.
- Overview legend/turn labels overlapping titles (N4 known issue) — must be gone.
- "WARN…" truncated in the Data quality tile.

## Done means
1. `python tests/test_system.py`: all existing checks pass (G1 updated to load every new page) plus new checks: import logic against a fake serial board (lists, skips already-imported, saves, rejects a corrupted run, never sends DELETE); each view renders with demo data via `streamlit.testing.v1.AppTest`; demo-run turns equal `demo_data/summary/turns_all.csv`.
2. Screenshots of every page at 1440 px and 390 px (demo data, Present off and on for Analyze) in `docs/images/dashboard/`, checked against this spec.
3. README (dashboard section and folder table), `docs/GUIDE.md` (dashboard part), and `CLAUDE.md` updated; phone access steps documented.
4. Labels: UI and import **[SIMULATED]** until Zane runs the import with the real RP2040 (bench test to add to N5).
5. Committed in logical steps and pushed; notebook entries in N4 and N6.
