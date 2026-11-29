"""
foot_pressure_analysis.py - join foot-pressure data to the turns found by the dashboard,
then ask: does the front-foot share of the load go together with how efficient the turn was?

Efficiency proxy used here (see the notebook for why, and its limits):
    turn duration [s]  - time the ski spends in the detected turn; shorter = quicker redirect
    peak yaw rate      - secondary, how fast the ski rotates at the height of the turn

INPUTS (inside the data folder; default ../demo_data/foot_position)
    summary/turns_all.csv, summary/session_summary.csv
        written by the dashboard's "Save this analysis to the session summary" button
    pressure/<recording name>_pressure.csv
        columns t_ms, front_N, rear_N on the SAME clock as the IMU recording (t_ms from START)

OUTPUTS (inside <data folder>/results/)
    turns_with_pressure.csv        one row per turn: setting, front-foot share, duration, peak yaw rate
    foot_share_vs_turns.png        the two relationships, one panel each

USE
    python foot_pressure_analysis.py                          (the synthetic sample experiment)
    python foot_pressure_analysis.py --root ../data           (real data, once pressure files exist)

Statistics printed: per-setting mean and SD, Pearson r with a 95 % interval, Spearman rho.
Caution: turns from the same pass are not independent, so these intervals are optimistic.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = HERE.parent / "demo_data" / "foot_position"

# Colours: first three slots of the CVD-checked palette also used in ski_plots.py (light theme).
SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]
MARKERS = ["o", "s", "^"]            # shape too, so colour is never the only cue
SIZES = [46, 40, 64]                 # triangles look smaller at the same area, so they get a bit more
INK, MUTED, GRID, SURFACE = "#0b0b0b", "#52514e", "#e6e5e1", "#fcfcfb"


def front_share(pressure: pd.DataFrame, t0: float, t1: float) -> float:
    """Front-foot force divided by total foot force, summed over the turn window [t0, t1] (seconds)."""
    t = pressure["t_ms"].to_numpy() / 1000.0
    m = (t >= t0) & (t <= t1)
    front = pressure.loc[m, "front_N"].sum()
    total = front + pressure.loc[m, "rear_N"].sum()
    return float(front / total) if total > 0 else float("nan")


def pearson_ci(x, y, ci=95):
    """Pearson r with a Fisher-z confidence interval."""
    r, _ = stats.pearsonr(x, y)
    n = len(x)
    if n < 4:
        return r, float("nan"), float("nan")
    z, se = math.atanh(r), 1 / math.sqrt(n - 3)
    k = stats.norm.ppf(0.5 + ci / 200)
    return r, math.tanh(z - k * se), math.tanh(z + k * se)


def build_table(root: Path) -> pd.DataFrame:
    turns = pd.read_csv(root / "summary" / "turns_all.csv")
    sessions = pd.read_csv(root / "summary" / "session_summary.csv")
    labels = dict(zip(sessions["file"], sessions["technique_focus"].fillna("")))
    rows = []
    for fname, g in turns.groupby("file"):
        p_path = root / "pressure" / f"{Path(fname).stem}_pressure.csv"
        if not p_path.exists():
            print(f"  (no pressure file for {fname}; skipped)")
            continue
        pressure = pd.read_csv(p_path, comment="#")
        for _, tr in g.iterrows():
            rows.append({"file": fname, "setting": labels.get(fname, fname), "event_id": int(tr["event_id"]),
                         "direction": tr["direction"],
                         "front_share_pct": 100 * front_share(pressure, tr["t_start_s"], tr["t_end_s"]),
                         "duration_s": tr["duration_s"], "peak_yaw_rate_dps": abs(tr["peak_yaw_rate_dps"])})
    return pd.DataFrame(rows)


def plot(table: pd.DataFrame, out_png: Path, title_note: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    order = sorted(table["setting"].unique(), key=lambda s: table.loc[table["setting"] == s, "front_share_pct"].mean())
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), dpi=150, facecolor=SURFACE)
    panels = [("duration_s", "Turn duration [s]  (shorter = quicker turn)"),
              ("peak_yaw_rate_dps", "Peak yaw rate [deg/s]")]
    for ax, (col, ylab) in zip(axes, panels):
        ax.set_facecolor(SURFACE)
        for i, s in enumerate(order):
            d = table[table["setting"] == s]
            ax.scatter(d["front_share_pct"], d[col], s=SIZES[i], marker=MARKERS[i], color=SERIES[i],
                       edgecolor=SURFACE, linewidth=1.5, label=s, zorder=3)
            ax.annotate(s.split(" (")[0], (d["front_share_pct"].mean(), d[col].max()),
                        textcoords="offset points", xytext=(0, 9), ha="center", fontsize=9, color=INK)
        ax.set_xlabel("Front-foot share of foot load during the turn [%]", color=MUTED, fontsize=9.5)
        ax.set_ylabel(ylab, color=MUTED, fontsize=9.5)
        ax.grid(True, color=GRID, linewidth=0.8, zorder=0)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(GRID)
        ax.tick_params(colors=MUTED, labelsize=9)
        ax.margins(y=0.18)
    axes[0].legend(frameon=False, fontsize=9, loc="lower left", labelcolor=INK)
    fig.suptitle("Foot position vs turn metrics, one dot per turn  ·  " + title_note,
                 color=INK, fontsize=11, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(out_png, facecolor=SURFACE)
    plt.close(fig)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--root", default=str(DEFAULT_ROOT), help="data folder (with summary/ and pressure/)")
    a = ap.parse_args(argv)
    root = Path(a.root)
    if not (root / "summary" / "turns_all.csv").exists():
        sys.exit(f"No {root/'summary'/'turns_all.csv'}: analyse each recording in the dashboard and press "
                 "'Save this analysis to the session summary' first.")
    table = build_table(root)
    if table.empty:
        sys.exit("No turns with matching pressure files.")
    synthetic = "foot_position" in str(root) or table["file"].str.startswith("DEMO").all()
    out = root / "results"
    out.mkdir(exist_ok=True)
    table.round(4).to_csv(out / "turns_with_pressure.csv", index=False)

    print("Per setting (mean ± SD over turns):")
    g = table.groupby("setting").agg(n=("duration_s", "size"), front_share_pct=("front_share_pct", "mean"),
                                     duration_mean=("duration_s", "mean"), duration_sd=("duration_s", "std"),
                                     peak_yaw_mean=("peak_yaw_rate_dps", "mean"), peak_yaw_sd=("peak_yaw_rate_dps", "std"))
    print(g.sort_values("front_share_pct").round(3).to_string())
    print()
    for col in ("duration_s", "peak_yaw_rate_dps"):
        r, lo, hi = pearson_ci(table["front_share_pct"], table[col])
        rho, p_rho = stats.spearmanr(table["front_share_pct"], table[col])
        print(f"front-foot share vs {col}: n={len(table)} turns, Pearson r={r:+.2f} (95% CI {lo:+.2f} to {hi:+.2f}), "
              f"Spearman rho={rho:+.2f}")
    back = table["front_share_pct"] < 50
    if back.any() and (~back).any():
        r_b, lo_b, hi_b = pearson_ci(table.loc[~back, "front_share_pct"], table.loc[~back, "duration_s"])
        print(f"  only turns with >= 50 % front share: Pearson r={r_b:+.2f} (95% CI {lo_b:+.2f} to {hi_b:+.2f}), "
              f"n={int((~back).sum())}")
    print("Caution: turns from one pass are not independent; treat these intervals as optimistic.")
    plot(table, out / "foot_share_vs_turns.png",
         "SYNTHETIC DATA: outcome built into the model" if synthetic else root.name)
    print(f"\nWrote {out/'turns_with_pressure.csv'} and {out/'foot_share_vs_turns.png'}")


if __name__ == "__main__":
    main()
