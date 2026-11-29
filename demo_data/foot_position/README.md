# Sample experiment: foot position (SYNTHETIC DATA)

**Everything in this folder is invented.** No foot-pressure sensor exists yet and no run has been skied with
this system. The files rehearse the planned experiment end to end. The model that made them was told to make
back-foot-bias turns slower and less consistent, so the result was decided in advance. It shows the software
can detect an effect like that. It says nothing about real skiing.

| Folder / file | What it is | Made by |
|---|---|---|
| `raw/DEMO_foot_back.csv`, `_split.csv`, `_front.csv` | One synthetic slalom pass (6 turns) per foot setting, in the firmware 2.0 CSV format (CRC-8 on every row) | `python/make_foot_demo_data.py` |
| `raw/*.meta.json` | Session notes (rope 18.25 m, 52 km/h, technique focus = foot setting) | same |
| `raw/DEMO_foot_mount_cal.csv` | Flat → nose up 25° → flat, for the dashboard's mounting page | same |
| `pressure/*_pressure.csv` | Invented front/rear foot force (N), 100 Hz, same clock as the IMU file | same |
| `truth/*_truth.json` | The per-turn values the model used (front-foot share, turn length, rotation) | same |
| `config/mounting.json` | Mounting calibration saved from the dashboard (page 3) | dashboard |
| `summary/session_summary.csv`, `turns_all.csv` | Saved from the dashboard (page 1, "Save this analysis…") | dashboard |
| `results/turns_with_pressure.csv`, `foot_share_vs_turns.png` | Per-turn front-foot share joined to the turn metrics, and the plot | `python/foot_pressure_analysis.py` |

## Re-create it

```
cd python
python make_foot_demo_data.py            # writes raw/, pressure/, truth/
streamlit run dashboard.py               # Data folder: ../demo_data/foot_position
                                         # page 3: pick DEMO_foot_mount_cal.csv -> Save as the current mounting
                                         # page 1: for each DEMO_foot_* file -> Save this analysis to the session summary
                                         # page 2: compare (metric: Event duration)
python foot_pressure_analysis.py         # writes results/
```

The random seeds are fixed, so the numbers come out the same every time.
