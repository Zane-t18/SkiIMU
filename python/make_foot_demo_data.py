"""
make_foot_demo_data.py - SYNTHETIC sample experiment: three foot-pressure settings.

*** EVERYTHING THIS SCRIPT WRITES IS FAKE. ***
There is no foot-pressure sensor on the ski yet, and no run has been skied with this
system. This script invents three slalom passes, one per foot setting, so the whole
experiment can be rehearsed end to end (record -> dashboard -> compare -> correlate)
before any real data exist.

THE RESULT IS BUILT INTO THE MODEL. The rule in turn_duration_s() below makes turns
skied with weight on the back foot slower and less repeatable ON PURPOSE. Analysing
these files therefore shows that the software can detect such an effect - it says
nothing about whether real skiing works this way. Never present these numbers as
measurements.

Settings (front-foot share = front-foot force / total foot force during a turn):
    back   back-foot bias    about 35 % front
    split  split pressure    about 50 % front
    front  front-foot bias   about 63 % front

Writes into ../demo_data/foot_position/ :
    raw/DEMO_foot_back.csv  raw/DEMO_foot_split.csv  raw/DEMO_foot_front.csv   (+ .meta.json)
    raw/DEMO_foot_mount_cal.csv        flat -> nose-up -> flat, for the mounting page
    pressure/DEMO_foot_<setting>_pressure.csv   invented front/rear foot force, same clock
    truth/DEMO_foot_<setting>_truth.json        the per-turn values the model used

Run:  python make_foot_demo_data.py
Then: streamlit run dashboard.py   and type  ../demo_data/foot_position  as the data folder.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy import signal

from make_demo_data import (FS_TRUTH, G, GYRO_BIAS_SENSOR, R_TRUE, band_noise, euler_to_R,
                            generate_mount_cal, logistic, sample_recording, write_meta)
from ski_crc import crc8

SETTINGS = {
    "back":  {"label": "Back-foot bias", "front_share": 0.35, "session_id": 11, "seed": 21},
    "split": {"label": "Split pressure", "front_share": 0.50, "session_id": 12, "seed": 22},
    "front": {"label": "Front-foot bias", "front_share": 0.63, "session_id": 13, "seed": 23},
}
SHARE_SD = 0.035            # turn-to-turn spread of the front-foot share within one pass
N_TURNS = 6                 # one slalom pass = six buoys
FIRST_TURN_S = 7.0          # first turn centre [s after START]
SPACING_S = 2.8             # time between turn centres (about 55 km/h through the course)
TOTAL_S = 26.0              # length of each recording
NET_YAW_DEG = (130.0, 6.0)  # rotation per turn, mean and SD: the course asks the same of every setting
BODY_FORCE_N = 700.0        # invented skier weight force on the bindings when standing


def turn_duration_s(share: float, rng) -> float:
    """INVENTED response rule (this is where the outcome is put in by hand).

    - weight back  (share < 0.50): the tail sinks and the ski slides, so the turn drags out,
                                   and it is less repeatable from turn to turn
    - weight forward (share > 0.60): the tip bites, a small penalty
    - in between: the quickest turns
    """
    back_penalty = 3.2 * max(0.0, 0.50 - share)
    front_penalty = 0.9 * max(0.0, share - 0.60)
    scatter_sd = 0.05 + 0.25 * max(0.0, 0.50 - share)
    return 1.20 + back_penalty + front_penalty + rng.normal(0.0, scatter_sd)


def plan_turns(setting: dict, rng) -> list:
    turns = []
    for i in range(N_TURNS):
        share = float(np.clip(rng.normal(setting["front_share"], SHARE_SD), 0.15, 0.85))
        dur = float(max(turn_duration_s(share, rng), 0.8))
        net = float(rng.normal(*NET_YAW_DEG)) * (1 if i % 2 == 0 else -1)
        centre = FIRST_TURN_S + i * SPACING_S + float(rng.uniform(-0.15, 0.15))
        turns.append({"turn": i + 1, "direction": "left" if net > 0 else "right",
                      "centre_s": round(centre, 4), "front_share": round(share, 4),
                      "duration_nominal_s": round(dur, 4), "net_yaw_deg": round(net, 3),
                      "peak_yaw_dps_true": round(2 * net / dur, 2)})
    return turns


def generate_truth(turns: list, rng):
    """Continuous 1 kHz motion of the ski (same physics as make_demo_data.generate_truth,
    but with the turn list given explicitly). Returns sensor-frame signals."""
    t = np.arange(0, TOTAL_S, 1 / FS_TRUTH)
    n = len(t)
    yaw_rate = np.zeros(n)
    nose_up_deg = np.zeros(n)
    for tr in turns:
        c, D, net = tr["centre_s"], tr["duration_nominal_s"], tr["net_yaw_deg"]
        m = np.abs(t - c) < D / 2
        bell = np.sin(np.pi * (t[m] - (c - D / 2)) / D) ** 2
        yaw_rate[m] += (2 * net / D) * bell                          # Hann bell: area = net rotation
        back = max(0.0, 0.50 - tr["front_share"])
        nose_up_deg[m] += 40.0 * back * bell                         # weight back -> nose rises
        wobble = band_noise(rng, n, FS_TRUTH, 3.0, 8.0, 4.0 + 60.0 * back)
        yaw_rate[m] += wobble[m] * bell                              # weight back -> tail skids
    yaw_rate += band_noise(rng, n, FS_TRUTH, 0.2, 1.0, 3.0) * (t > 4.0)
    psi = np.radians(np.cumsum(yaw_rate) / FS_TRUTH)
    # roll: the edge changes sides around the middle of every turn
    s = -1.0 + 0.0 * t
    for i, tr in enumerate(turns):
        s = s + (2.0 if i % 2 == 0 else -2.0) * logistic((t - tr["centre_s"]) / 0.12)
    roll_deg = 40.0 * s * logistic((t - 4.5) / 0.3)                 # ease onto the first edge
    roll_deg = signal.sosfiltfilt(signal.butter(2, 3.0, fs=FS_TRUTH, output="sos"), roll_deg)
    phi = np.radians(roll_deg)
    theta = np.radians(2.0 * np.sin(2 * np.pi * 0.7 * t) * (t > 4.0) - nose_up_deg)
    dphi, dtheta, dpsi = (np.gradient(x, 1 / FS_TRUTH) for x in (phi, theta, psi))
    p = dphi - dpsi * np.sin(theta)
    q = dtheta * np.cos(phi) + dpsi * np.cos(theta) * np.sin(phi)
    r = -dtheta * np.sin(phi) + dpsi * np.cos(theta) * np.cos(phi)
    gyr_ski = np.degrees(np.column_stack([p, q, r]))
    v_eff = 7.0
    a_w = np.zeros((n, 3))
    a_w[:, 0] = -v_eff * dpsi * np.sin(psi)
    a_w[:, 1] = v_eff * dpsi * np.cos(psi)
    # one wake crossing between consecutive turns
    for k in range(len(turns) - 1):
        tb = 0.5 * (turns[k]["centre_s"] + turns[k + 1]["centre_s"]) + rng.uniform(-0.1, 0.1)
        w = 0.06
        m = (t >= tb) & (t < tb + w)
        a_w[m, 2] += rng.uniform(1.5, 3.0) * G * np.sin(np.pi * (t[m] - tb) / w)
        gyr_ski[m, 1] += rng.normal(0, 30) * np.sin(np.pi * (t[m] - tb) / w)
    f_w = a_w + np.array([0, 0, G])
    Rbw = euler_to_R(phi, theta, psi)
    f_ski = np.einsum("nji,nj->ni", Rbw, f_w) / G
    f_ski += np.column_stack([band_noise(rng, n, FS_TRUTH, 20, 90, 0.35) * (t > 4.0) for _ in range(3)])
    gyr_ski += np.column_stack([band_noise(rng, n, FS_TRUTH, 20, 90, 2.5) * (t > 4.0) for _ in range(3)])
    acc_s = f_ski @ R_TRUE
    gyr_s = gyr_ski @ R_TRUE + GYRO_BIAS_SENSOR
    mag_ski = np.einsum("nji,j->ni", Rbw, np.array([18.0, -3.0, -42.0]))
    mag_s = mag_ski @ R_TRUE + rng.normal(0, 0.6, (n, 3))
    sos = signal.butter(2, 24.0, fs=FS_TRUTH, output="sos")          # the IMU's own ~24 Hz filter
    zi0 = signal.sosfilt_zi(sos)[:, :, None]
    acc_s = signal.sosfilt(sos, acc_s, axis=0, zi=zi0 * acc_s[0][None, None, :])[0]
    gyr_s = signal.sosfilt(sos, gyr_s, axis=0, zi=zi0 * gyr_s[0][None, None, :])[0]
    acc_s += rng.normal(0, 0.003, acc_s.shape)
    gyr_s += rng.normal(0, 0.08, gyr_s.shape)
    return {"t": t, "acc_s": acc_s, "gyr_s": gyr_s, "mag_s": mag_s, "temp": 24.0 + 1.0 * t / TOTAL_S}


def with_checksums(text: str) -> str:
    """Make a make_demo_data recording look like firmware 2.0 output: a ',crc' header column and a
    CRC-8 on every data row (so the dashboard checks rows exactly as it does for real RP2040 files)."""
    out = []
    for line in text.splitlines():
        if line.startswith("#"):
            out.append(line.replace("fw=1.0-demo", "fw=2.0-demo"))
        elif line.startswith("session_id"):
            out.append(line + ",crc")
        else:
            out.append(f"{line},{crc8(line.encode('ascii')):02X}")
    return "\n".join(out) + "\n"


def pressure_text(turns: list, setting: dict, session_id: int, rng) -> str:
    """Invented front/rear foot force at 100 Hz on the IMU's clock (t_ms from START)."""
    t = np.arange(0.0, TOTAL_S - 0.01, 0.01)
    share = np.full(len(t), setting["front_share"]) + band_noise(rng, len(t), 100.0, 0.05, 0.5, 0.015)
    load = np.ones(len(t))
    share[t < 3.0] = 0.5                                              # standing still before the pass
    for tr in turns:
        c, D = tr["centre_s"], tr["duration_nominal_s"]
        inside = np.abs(t - c) < D / 2
        share[inside] = tr["front_share"]
        load[inside] += 0.7 * np.sin(np.pi * (t[inside] - (c - D / 2)) / D) ** 2   # the turn loads the skier
    share = signal.sosfiltfilt(signal.butter(2, 3.0, fs=100.0, output="sos"), share)
    total = BODY_FORCE_N * load
    front = share * total + rng.normal(0, 8.0, len(t))
    rear = (1 - share) * total + rng.normal(0, 8.0, len(t))
    lines = ["# DEMO_DATA synthetic=1 NOT REAL MEASUREMENTS",
             f"# PRESSURE_DEMO session_id={session_id} setting={setting['label'].replace(' ', '_')} units=N",
             "t_ms,front_N,rear_N"]
    lines += [f"{tt * 1000:.1f},{f:.1f},{r:.1f}" for tt, f, r in zip(t, front, rear)]
    return "\n".join(lines) + "\n"


def main(outdir=None):
    out = Path(outdir) if outdir else Path(__file__).resolve().parent.parent / "demo_data" / "foot_position"
    for sub in ("raw", "pressure", "truth"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    for key, st in SETTINGS.items():
        rng = np.random.default_rng(st["seed"])
        turns = plan_turns(st, rng)
        truth = generate_truth(turns, rng)
        name = f"DEMO_foot_{key}"
        (out / "raw" / f"{name}.csv").write_text(with_checksums(
            sample_recording(truth, st["session_id"], rng=np.random.default_rng(st["seed"] + 100),
                             n_dropped=(), n_error_rows=())))
        write_meta(out / "raw" / f"{name}.meta.json", date="2000-01-15", skier="DEMO",
                   rope_length_m=18.25, boat_speed_kph=52, conditions="SYNTHETIC (calm, invented)",
                   technique_focus=f"{st['label']} (~{round(st['front_share'] * 100)} % front)",
                   equipment_setup="SYNTHETIC - same ski and binding for all three",
                   sensor_mount_notes="SYNTHETIC - mount as in DEMO_foot_mount_cal")
        (out / "pressure" / f"{name}_pressure.csv").write_text(
            pressure_text(turns, st, st["session_id"], np.random.default_rng(st["seed"] + 200)))
        (out / "truth" / f"{name}_truth.json").write_text(json.dumps(
            {"SYNTHETIC": "invented values used to generate the recording", "setting": st["label"],
             "front_share_mean": st["front_share"], "turns": turns}, indent=2))

    mc = generate_mount_cal(np.random.default_rng(5))
    (out / "raw" / "DEMO_foot_mount_cal.csv").write_text(with_checksums(
        sample_recording(mc, 10, rng=np.random.default_rng(12), n_dropped=(), n_error_rows=())))
    write_meta(out / "raw" / "DEMO_foot_mount_cal.meta.json", date="2000-01-15",
               notes="SYNTHETIC mounting calibration (flat, nose up 25 deg, flat)")
    print("Wrote SYNTHETIC foot-position sample files to", out)


if __name__ == "__main__":
    main()
