"""
axis_check.py - bench test 8(a): did a hand rotation of 90 degrees read as 90 degrees?

Usage:   python python/axis_check.py data/raw/FILE.csv

What it does (plain steps):
  1. Loads the recording with the same loader the dashboard uses (bad rows already discarded).
  2. Subtracts the gyro bias from the '# CAL' line (or, if none, from the first still seconds).
  3. Adds up (integrates) each gyro axis over time to get the angle turned so far.
  4. Finds the moments where the board was held still (all three rates small for >= 0.5 s)
     and prints how much each axis turned BETWEEN one still moment and the next.

Hold the board still for ~1 s before, between and after every 90 degree turn so each turn is
one clear step. Each step should read about +/-90 deg on the axis you rotated about and
close to 0 on the other two.

This is a check tool, not an analysis: it uses the sensor axes (x, y, z as printed on the
breakout), not the ski axes, and it does no filtering beyond averaging inside still periods.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ski_core as sc  # noqa: E402

STILL_DPS = 4.0      # all three |rates| below this counts as still
STILL_MIN_S = 0.5


def main(path):
    rec = sc.load_recording(path)
    df, sid, _ = sc.select_session(rec)
    df = df.dropna(subset=["gx_dps", "gy_dps", "gz_dps"]).reset_index(drop=True)
    t = df["t_ms"].to_numpy() / 1000.0
    g = df[["gx_dps", "gy_dps", "gz_dps"]].to_numpy(float)
    cal = rec.sessions.get(sid, {}).get("cal", {}).get("gyro_bias_dps")
    if cal:
        bias, src = np.array(cal, float), "the # CAL line"
    else:
        n = int(np.searchsorted(t, t[0] + 1.0))
        bias, src = g[:max(n, 10)].mean(axis=0), "the first second (assumes it was still)"
    r = g - bias
    dt = np.diff(t, prepend=t[0])
    ang = np.cumsum(r * dt[:, None], axis=0)                    # degrees turned so far, per sensor axis
    still = np.all(np.abs(r) < STILL_DPS, axis=1)
    # group consecutive still samples into periods
    periods, start = [], None
    for i, s in enumerate(still):
        if s and start is None:
            start = i
        if (not s or i == len(still) - 1) and start is not None:
            end = i if not s else i + 1
            if t[end - 1] - t[start] >= STILL_MIN_S:
                periods.append((start, end))
            start = None
    print(f"{Path(path).name}: {len(df)} rows, gyro bias from {src}: {np.round(bias, 3)} dps")
    if len(periods) < 2:
        print("Found fewer than 2 still periods. Hold the board still ~1 s between turns.")
        return 1
    print(f"{len(periods)} still periods found. Turn between each pair (degrees, sensor axes X / Y / Z):")
    pos = [ang[a:b].mean(axis=0) for a, b in periods]
    for k in range(1, len(pos)):
        d = pos[k] - pos[k - 1]
        main_axis = "XYZ"[int(np.argmax(np.abs(d)))]
        print(f"  step {k:2d}  t={t[periods[k][0]]-t[0]:6.1f}s   X {d[0]:+7.1f}   Y {d[1]:+7.1f}   Z {d[2]:+7.1f}   (mainly {main_axis})")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
