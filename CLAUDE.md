# CLAUDE.md — SkiIMU project brief

Read this first. It replaces re-reading the long guides every session. Open the detailed docs only when a task needs them.

## What this project is
Slalom water-ski instrument. Goal: test whether the **front/back foot pressure split** is correlated with **how efficiently the ski turns**.
A 9-DoF IMU (SparkFun ICM-20948, I2C 0x69) on the ski logs at 100 Hz; Python software finds each turn and computes per-turn metrics.
Foot-pressure sensors are **planned, not built**. No on-water data exist yet.

- **Bench logger:** Arduino Uno + IMU, firmware v1.1, streams CSV over USB (250000 baud, usually COM3) to `python/serial_logger.py`.
- **On-water logger:** SparkFun Thing Plus RP2040, firmware v2.0. Button GPIO 18, green LED GPIO 20, red LED GPIO 21. Runs are held in RAM and saved to flash at stop (70 s limit), then copied with `python/pull_runs.py`.
- Both firmwares write **the same CSV format**: `session_id, seq, t_ms, ax_g, ay_g, az_g, gx_dps, gy_dps, gz_dps, mx_uT, my_uT, mz_uT, temp_c, missed, cal, flags, crc`. `# ` lines are messages. Missing values are empty, never 0.

## Who you are working with
Zane is a beginner at coding. Explain changes at the level of ideas (what and why), not line by line. Keep instructions to numbered steps they can follow on Windows.

## Folder map
| Path | Contents |
|---|---|
| `arduino/SkiIMU_Logger/` | Uno bench firmware (`.ino`). **Sketch folder name must match the `.ino` name** (Arduino IDE rule). |
| `arduino/SkiIMU_RP2040/` | On-water firmware + `rowfmt.h` (row formatting shared with the PC test). |
| `python/` | Analysis library (`ski_core.py`), plots (`ski_plots.py`), dashboard (`dashboard.py`, Streamlit), CLI, logger, RP2040 tools, demo-data generators. |
| `python/views/` (incl. `home.py`, `motion3d.py` pages), `python/motion3d.py` (3D motion estimate, turn phases), `python/course.py` (course geometry, buoy labels, course path), `python/ski_models.py` (ski shapes), `python/turn_advice.py` (experimental rule-based advice), `python/make_course_demo.py`, `python/ui_common.py`, `python/.streamlit/config.toml` | One file per dashboard page; shared UI pieces; theme. `config.toml` is read only when Streamlit is started from `python/` (`start_dashboard.bat` does this). |
| `python/DEFINITIONS.md` | Definition of every metric. **Must stay in `python/`**: the dashboard loads it from there. |
| `tests/` | `test_system.py` (72 checks), `fake_rp2040.py` (simulated logger), `fw_sim/` (Uno firmware run on a PC against a mock IMU), `rowfmt_test.cpp`. |
| `data/raw/` | Real bench recordings (`*.csv` + `*.meta.json`). Never edit or delete; they are the evidence for the notebook. |
| `data/config`, `data/annotations`, `data/summary` | Mounting calibration, hand-marked turns, saved summaries. |
| `demo_data/` | **SYNTHETIC** recordings with stored "truth" files (incl. `foot_position/` and `course_pass/`). |
| `docs/research/` | Research notes (pro slalom turns, ski models, turn-metric definitions draft). |
| `archive/` | Read-only earlier dashboard designs (v1, v2); not imported. See its README. |
| `docs/` | `GUIDE.md` (full guide, Parts A–G), `RP2040_SETUP.md`, `SD_Logger_Plan.md` (superseded plan), `DASHBOARD_REDESIGN.md` (current build spec). |
| `runner/` | `ski_runner.py`: lets a Claude session start a fixed list of bench jobs on the PC (see `runner/README.txt`). |

## Commands (run from the project root)
- Self-test (must stay all passed): `python tests/test_system.py` (72 checks; on Windows without g++ the 7 firmware/logger checks skip; GitHub Actions runs all).
- Dashboard: double-click `start_dashboard.bat` (starts from `python/`, so the theme loads), or `cd python` then `streamlit run dashboard.py`. `streamlit run python/dashboard.py` from the root also works but without the theme file.
- Install packages: `pip install -r requirements.txt`.
- Firmware is compiled and uploaded with the **Arduino IDE** (not VS Code). Libraries: SparkFun ICM-20948 1.3.2; RP2040 uses the arduino-pico core 6.3.2 (not Mbed).

## Dashboard structure
- Entry point `python/dashboard.py` (sidebar + `st.navigation`); one file per page in `python/views/` (Home = default page; Data: Import; Analyse: Analyze, 3D motion, Compare; Setup: Calibrate, Reference); 3D maths in `motion3d.py` and `course.py` (pure, no streamlit); shared pieces in `ui_common.py`; chart builders in `ski_plots.py`.
- Import logic is reused from `pull_runs.py` functions. **The Import page must never delete runs from the logger** (only `pull_runs.py --delete` does).
- Import copy and save were bench-tested with the real RP2040 on 2026-11-29 (s1010, s1011); the "already imported" check after reconnecting is still to be confirmed.
- 3D motion page (SYNTHETIC/simulated only): turns from the world heading rate, phases pre-turn / true turn / exit, headline Turn angle, buoy pills, tabs Turn by turn / Course map / Compare buoys / Advice / Charts / Table, ski picker. Pass settings are saved to `<data>/annotations/<recording>.pass.json`, never in `data/raw`. Analyze and `ski_core.py` are unchanged.
- Specs: `docs/DASHBOARD_DESIGN_v3.md` (current), `docs/DASHBOARD_REDESIGN.md` (v2); screenshots `docs/images/dashboard/`. Metric definitions: `python/DEFINITIONS.md`.

## Rules for changes
1. **Nothing is called working until it has run.** Label claims compiled / simulated / bench / on-water. Synthetic data must always say SYNTHETIC and never be presented as measured.
2. Run the self-test before and after any change to `python/`, `tests/` or the firmware. A fix should come with a check that fails on the old code.
3. Changing the CSV format means changing both firmwares, `ski_core.py` parsing, `DEFINITIONS.md` and the tests together.
4. Memory budget: Uno sketch uses 87.5 % flash / 60.4 % RAM; RP2040 uses 78 % RAM. Check sizes after firmware changes.
5. Keep docs in step: if behaviour changes, update `README.md` / `docs/GUIDE.md` / `python/DEFINITIONS.md` where they describe it.

## Subagents (`.claude/agents/`)
The main session plans, splits work, integrates and does the final review. Delegate:
- `ui-builder` (Sonnet): implement one page or module at a time; run several in parallel only on different files.
- `test-runner` (Haiku): run the self-test after every change; returns a short summary.
- `screenshot-checker` (Haiku): headless screenshots at 1440/390 px, checked against the spec.
- `code-reviewer` (Sonnet): read-only review of the diff before each commit.
Current state (branch `turn-metric`): dashboard v3 plus the 3D turn-metric work (true-turn angle, course map, ski shapes, advice) is built and checked only on SYNTHETIC data and exact synthetic cases; nothing is validated on the water. Next: slow-motion video or GPS validation, a mounting calibration for the RP2040 board, confirm the Import reconnect check.

## Git and GitHub
- Repository: https://github.com/Zane-t18/SkiIMU (private for now; see notebook N8 for the going-public checklist and licence decision). Default branch `main`.
- **Commit after every major change** (new feature, bug fix, firmware version, new recordings, doc rewrite), with a message that says what and why, e.g. `Fix false header warning for CRC files`. Small related edits go in one commit.
- Run the self-test first; push after committing (`git push`, or **Push origin** in GitHub Desktop).
- Firmware releases: tag them `fw-1.1-uno`, `fw-2.0-rp2040`, … with compiled sizes in the tag message.
- `.gitignore` excludes `__pycache__`, runner jobs/inbox/status, the compiled `fw_harness`, editor files.
- Before committing new recordings, check `.meta.json` notes for personal information (names, places).

## Engineering notebook (Obsidian)
Location: `C:\Users\zwtar\OneDrive\Documents\Obsidian Vault\Ski Project 1\` (home page `00 Project Home.md`, notes in `Notebook/N1…N8`).
- After a **major** change, add one entry to `Notebook/N4 Timeline and Change Log.md` and one to `Notebook/N6 AI Use Log.md` (template at its bottom), and mention the commit.
- `Notebook/N8 GitHub Repository.md` describes the repository; it does not list every file. Don't document individual minor commits in the notebook; Git history covers those.
- Known open issues live in N4 → "Known issues and loose ends".
