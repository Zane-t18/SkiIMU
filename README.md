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
| `python/dashboard.py` | The analysis dashboard (browser). Graphs, turn detection, comparison. |
| `python/analyze_cli.py` | Same analysis without a browser (text + optional HTML report). |
| `python/ski_crc.py` | Row checksum (CRC-8) used by firmware 1.1+. |
| `python/ski_core.py`, `ski_plots.py` | The analysis library and plots used by both. |
| `python/DEFINITIONS.md` | What every number means and how it is calculated. |
| `python/make_demo_data.py` | Makes the **synthetic** demo files (made-up data, for trying the software). |
| `python/make_foot_demo_data.py` | Makes the **synthetic** foot-position sample experiment (back-foot / split / front-foot). |
| `python/foot_pressure_analysis.py` | Joins foot-pressure files to the turns saved by the dashboard; correlation + plot. |
| `data/raw/` | Your recordings land here. |
| `data/config/mounting.json` | Your saved sensor-mounting calibration. |
| `data/annotations/` | Turn start/end times you mark by hand. |
| `data/summary/` | `session_summary.csv` and `turns_all.csv` (one row per session / per turn). |
| `demo_data/` | Synthetic example recordings + the "truth" they were made from. |
| `demo_data/foot_position/` | The synthetic foot-position sample experiment (see its README). |
| `tests/test_system.py` | Self-test of the whole software chain (no hardware needed). |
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
6. **Look at it:**
   ```
   streamlit run python/dashboard.py
   ```
   No data yet? Tick **"Look at the SYNTHETIC demo data"** in the sidebar.

## Check that the software works (no hardware needed)

```
python tests/test_system.py
```
Expected last line: `23 passed, 0 failed, 0 skipped` (the firmware tests are skipped if `g++` is not installed).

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
  sensor), and the Python analysis against *synthetic* data (`tests/test_system.py`, 23 checks).
* **Not verified yet:** axis signs and scale (bench test 8), clock accuracy, drift, behaviour in the waterproof case,
  anything on the water. The foot-pressure sensors are not built; `demo_data/foot_position` is invented data.
