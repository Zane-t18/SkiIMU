# Archive of previous dashboard designs

Read-only copies of earlier dashboard designs, kept so they can be compared or restored.
Nothing in this folder is imported or run by the project; the live dashboard is in `python/`.

| Folder | Design | Taken from |
|---|---|---|
| `dashboard_v1_original_2026-11/` | Original single-file dashboard (sidebar radio, 4 pages) | branch `main`, commit `2ae0d63` |
| `dashboard_v2_redesign_2026-12-22/` | Redesign with 6 pages (Import, Analyze, 3D motion, Compare, Calibrate, Reference), its spec `DASHBOARD_REDESIGN.md` and 20 screenshots | tag `backup-2026-12-22-before-turn-metric`, commit `d05c6be` |

## How to run an old design (nothing is lost; Git keeps every version)
1. In GitHub Desktop, **Current branch → Tags/Branches**, or in a terminal:
   - v1: `git checkout main`
   - v2: `git checkout backup-2026-12-22-before-turn-metric`
2. Double-click `start_dashboard.bat`.
3. Switch back to your working branch afterwards (for example `git checkout turn-metric`).

A full zip of the project and the notebook from 2026-12-22 is also in
`C:\Users\zwtar\OneDrive\Documents\SkiIMU_backups\2026-12-22\`.
