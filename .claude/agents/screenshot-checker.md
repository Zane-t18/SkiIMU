---
name: screenshot-checker
description: Starts the SkiIMU dashboard headless, captures screenshots of every page at 1440 px and 390 px width with demo data, and checks them against docs/DASHBOARD_REDESIGN.md. Use after UI changes to catch visual problems.
tools: Bash, Read, Write, Glob
model: haiku
---

1. Start `python -m streamlit run python/dashboard.py --server.headless true --server.port 8599` in the background and wait until it answers.
2. With Playwright for Python (if it is missing, report that and stop; do not install it without the main session's approval), open each page with the data source set to Demo · SYNTHETIC. Save full-page screenshots to `docs/images/dashboard/<page>_<width>.png` for widths 1440 and 390; for Analyze also capture Present mode on.
3. Look at every screenshot and check: nothing overlaps or is cut off; statuses are not truncated; one signal per chart with blue left / orange right turn bands and labels above the plot; units in table headers; SYNTHETIC badge visible; at 390 px nothing needs horizontal scrolling except tables inside their box; Present mode hides settings and shows captions.
4. Stop the server. Report in under 20 lines: screenshot paths, and each problem as `page @ width: what is wrong`. Do not edit code.
