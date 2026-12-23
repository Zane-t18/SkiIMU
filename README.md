# SkiIMU — slalom waterski turn analysis (Arduino Uno + ICM-20948)

Everything runs on your own computer. No cloud, no account.

**Read `docs/GUIDE.md` first** — it explains every step and every reason (Parts A–G).
This page is only the map and the 10-minute quick start.

## What each folder is

| Path | What it is |
|---|---|
| `docs/GUIDE.md` | The full system guide (Parts A–G): wiring, upload, recording, analysis, bench tests, science. |
| `docs/RP2040_SETUP.md` | Setup and use of the on-water logger (Thing Plus RP2040, firmware 2.0). |
| `docs/SD_Logger_Plan.md` | Early plan for an SD-card on-water logger (superseded: the RP2040 logger stores runs in onboard flash). |
| `arduino/SkiIMU_Logger/SkiIMU_Logger.ino` | The sketch you upload to the Uno. |
| `arduino/SkiIMU_RP2040/` | On-water logger firmware 2.0 (`SkiIMU_RP2040.ino` + `rowfmt.h`) for the Thing Plus RP2040. |
| `python/serial_logger.py` | Saves what the Arduino sends into dated CSV files (+ a notes file). |
| `python/pull_runs.py` | Copies runs off the RP2040 logger and checks them (CRC-32 per file, CRC-8 per row). |
| `python/rp2040_bench.py` | Automatic bench tests T1–T7 for the RP2040 logger. |
| `python/axis_check.py` | Bench test 8: does a 90° hand rotation read as 90°? |
| `python/dashboard.py` | The analysis dashboard (browser): entry point with the sidebar and the page list. |
| `python/views/` | One file per dashboard page: Home, Import, Analyze, 3D motion, Compare, Calibrate, Reference. |
| `python/motion3d.py` | 3D motion ESTIMATE (attitude filter, world heading, edge angle, rough short path); used by the 3D motion page. |
| `python/course.py` | Official slalom course geometry, buoy labels, centre-line (wake) fixes and the estimated course path (ESTIMATE, not GPS). |
| `python/ski_models.py` | 3D ski shapes for the 3D page (Simple board, D3 NEO III, D3 ION 4, Radar Vapor Pro) from published or estimated dimensions. |
| `python/turn_advice.py` | Rule-based, ski-aware turn advice (EXPERIMENTAL, not validated). |
| `python/make_course_demo.py` | Makes the **synthetic** course pass `demo_data/course_pass/`. |
| `python/ui_common.py` | Shared dashboard pieces (status chips, number tiles, SYNTHETIC badge, Present mode, chart style). |
| `python/.streamlit/config.toml` | Dashboard theme and settings (used when started from `python/`, as `start_dashboard.bat` does). |
| `python/analyze_cli.py` | Same analysis without a browser (text + optional HTML report). |
| `python/ski_crc.py` | Row checksum (CRC-8) used by firmware 1.1+. |
| `python/ski_core.py`, `ski_plots.py` | The analysis library and plots used by both. |
| `python/DEFINITIONS.md` | What every number means and how it is calculated. |
| `python/make_demo_data.py` | Makes the **synthetic** demo files (made-up data, for trying the software). |
| `python/make_foot_demo_data.py` | Makes the **synthetic** foot-position sample experiment (back-foot / split / front-foot). |
| `python/foot_pressure_analysis.py` | Joins foot-pressure files to the turns saved by the dashboard; correlation + plot. |
| `data/raw/` | Your recordings land here. |
| `data/config/mounting.json` | Your saved sensor-mounting calibration. |
| `data/annotations/` | Turn start/end times you mark by hand, and the 3D page's pass settings (`<recording>.pass.json`). |
| `data/summary/` | `session_summary.csv` and `turns_all.csv` (one row per session / per turn). |
| `docs/DASHBOARD_REDESIGN.md` | The agreed spec for the dashboard redesign. |
| `docs/images/dashboard/` | Screenshots of every dashboard page (demo data, SYNTHETIC) at 1440 px and 390 px. |
| `demo_data/` | Synthetic example recordings + the "truth" they were made from. |
| `demo_data/course_pass/` | A **SYNTHETIC** slalom pass (58 km/h, 15 off) with its truth file, for the 3D motion page. |
| `docs/research/` | Research notes: pro slalom turns, three slalom skis, and the draft turn-metric definitions. |
| `docs/DASHBOARD_DESIGN_v3.md` | Design notes for dashboard v3 (Home page, sectioned navigation). |
| `archive/` | Read-only copies of the earlier dashboard designs (v1, v2) with how to run them. Not used by the project. |
| `demo_data/foot_position/` | The synthetic foot-position sample experiment (see its README). |
| `tests/test_system.py` | Self-test of the whole software chain (no hardware needed). |
| `tests/fake_rp2040.py` | A simulated RP2040 logger used to test the Import page without hardware. |
| `tests/fw_sim/` | Runs the real sketch logic on a PC against a software model of the IMU. |
| `runner/` | Lets Claude start a fixed list of bench jobs on this PC (see `runner/README.txt`). |
| `CLAUDE.md` | Short project brief that Claude Code reads at the start of every session. |
| `.vscode/` | VS Code settings and the list of recommended extensions. |

## Quick start

1. **Wire** the IMU (`docs/GUIDE.md` Part B): VIN→5V, GND→GND, DA→A4, CL→A5.
2. **Arduino IDE:** install the library *SparkFun 9DoF IMU Breakout - ICM 20948 - Arduino Library*,
   open `SkiIMU_Logger.ino`, choose *Tools → Board → Arduino Uno*, **Upload**.
3. **Check it:** Serial Monitor, **250000 baud**, line ending **Newline**. Type `HELP`. Then close the Serial Monitor.
4. **Python (once):**
   ```
   pip install -r requirements.txt
   ```
5. **Record:**
   ```
   python python/serial_logger.py
   > calibrate      (ski still for 3 s)
   > start
   > stop           (it asks for rope length, speed, notes)
   > quit
   ```
6. **Look at it:** double-click `start_dashboard.bat` (or `streamlit run python/dashboard.py`). A browser tab opens.

## The dashboard

Seven pages in four sections: **Home** / **Data**: Import / **Analyse**: Analyze, 3D motion, Compare / **Setup**: Calibrate, Reference. **Home is the start page.**

* **Home:** where to start: a card for the newest recording (key numbers, small yaw chart), quick actions, a what-to-do-next list and an honest project-status panel.
* **Import:** copies the runs from the RP2040 logger onto the PC and checks them (it never deletes anything on the logger). Copy and save were **bench-tested** with the real RP2040 on 2026-11-29 (runs s1010, s1011); the "already imported" check after reconnecting is still to be confirmed.
* **Analyze:** one recording. Number tiles, then tabs *Overview*, *Turns*, *Data quality*, *Session notes*. Turns are clickable. The **Quality** chip jumps to the Data quality tab; the **Turn detection & filters** panel holds the filter and detection sliders (with a list of near-miss stretches "not counted as turns"); **Settings** holds events auto/manual, bias, channel and display options; **Save to summary** stores the result. Analysis numbers are unchanged by the redesign.
* **3D motion:** the ski's tilt and heading rebuilt in 3D (an ESTIMATE, **simulated / SYNTHETIC only**). It finds turns from the true (world) heading rate and splits each into pre-turn, true turn and exit; the headline number is the **Turn angle** of the true turn. Pass settings (ski, boat speed, rope, buoy 1) are saved next to your annotations, never in `data/raw`. Buoy pills pick a buoy; tabs: *Turn by turn*, *Course map* (estimated path, not GPS), *Compare buoys*, *Advice* (experimental, rule-based, ski-aware), *Charts*, *Table*. A ski picker draws the board or one of three skis.
* **Compare:** two sessions side by side, with the list of differences between them.
* **Calibrate:** the sensor-mounting calibration.
* **Reference:** what every number means (from `python/DEFINITIONS.md`).

The sidebar has a **data-source switch**: **My data** or **Demo · SYNTHETIC** (made-up files for trying the tool; labelled SYNTHETIC wherever they appear). The **Present** toggle hides the settings and download buttons and adds a plain-English caption to every chart, for showing the work to others.

**On your phone** (at the lake): start the dashboard on the laptop, put the phone on the same Wi-Fi (or the phone's hotspot), and open the "Network URL" shown in the black window. Steps are in `docs/GUIDE.md` E8.

![Analyze page (demo data, SYNTHETIC)](docs/images/dashboard/analyze_1440.png)

Status: the dashboard is tested with demo data, automated checks and screenshots (simulated). Import copy/save is bench-tested; the 3D motion page, course map and advice are checked only on SYNTHETIC data. Nothing has been used on the water.

## Check that the software works (no hardware needed)

```
python tests/test_system.py
```
Expected last line: `72 passed, 0 failed, 0 skipped` (on Windows without `g++` the 7 firmware/logger checks are skipped).

## What has and has not been verified

* **On real hardware (bench, Oct 25 – Nov 4, 2026; details in the engineering notebook, "Testing and validation"):**
  * Uno + ICM-20948, firmware 1.1: boots, CALIBRATE repeatable (3 runs), two 60 s still recordings with every row
    received (5,992 of 5,992), 0 checksum failures, 0 missed samples; command handling (double START/STOP, junk input).
  * Thing Plus RP2040, firmware 2.0: automatic bench tests T1–T7 all pass (60 s run with 0 missed samples, worst-case
    work 1.6 ms of the 10 ms slot; copy to PC with CRC-32 and row checks; live stream identical to the saved file;
    auto-stop at 70 s).
* **Compiled:** Uno sketch 28,676 B flash (87.5 %), 1,238 B RAM (60.4 %); RP2040 sketch 106,060 B flash, 206,324 B RAM
  (78 %) with arduino-pico 6.3.2 and SparkFun ICM-20948 library 1.3.2.
* **In simulation only:** the Uno sketch's fault handling (its real code run on a PC against a software model of the
  sensor), and the Python analysis against *synthetic* data (`tests/test_system.py`, 72 checks).
* **Not verified yet:** axis signs and scale (bench test 8), clock accuracy, drift, behaviour in the waterproof case,
  anything on the water. The foot-pressure sensors are not built; `demo_data/foot_position` is invented data.
