"""
make_demo_data.py - create SYNTHETIC (made-up) recordings so you can test the whole
analysis workflow before you have any real data.

*** EVERYTHING THIS SCRIPT WRITES IS FAKE. ***  It is a simple kinematic model of a
ski doing six alternating turns, with invented noise, vibration, wake bumps, a gyro
bias, a sensor that is mounted at an odd angle, a few dropped samples and a couple of
failed reads. It is useful for checking that the software finds turns and computes
numbers correctly, because here the right answer is KNOWN (see the *_truth.json files).
It says nothing about real waterskiing.

Writes into ../demo_data/ :
    DEMO_run_A.csv  (+ .meta.json, _truth.json)     six turns, rope 18.25 m
    DEMO_run_B.csv  (+ .meta.json, _truth.json)     six turns, slightly different
    DEMO_mount_cal.csv                               flat -> nose-up -> flat poses
    (and DEMO_run_A_truth_1kHz.csv for the firmware-in-the-loop test)

Run:  python make_demo_data.py
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import signal

G = 9.80665
# Sensor mounted "wrong" on purpose: rows = ski X (fwd), Y (left), Z (up) expressed in SENSOR axes.
#   ski forward = sensor -Y ,  ski left = sensor +X ,  ski up = sensor +Z
R_TRUE = np.array([[0.0, -1.0, 0.0],
                   [1.0, 0.0, 0.0],
                   [0.0, 0.0, 1.0]])
GYRO_BIAS_SENSOR = np.array([0.80, -1.20, 0.50])       # deg/s (invented)
ACC_FS_G, GYR_FS_DPS = 16.0, 2000.0
FS_TRUTH = 1000.0                                      # internal "continuous" rate


def euler_to_R(phi, theta, psi):
    """Body->world rotation for Z-Y-X Euler angles (vectorised over time)."""
    cph, sph = np.cos(phi), np.sin(phi)
    cth, sth = np.cos(theta), np.sin(theta)
    cps, sps = np.cos(psi), np.sin(psi)
    R = np.empty((len(phi), 3, 3))
    R[:, 0, 0] = cps * cth; R[:, 0, 1] = cps * sth * sph - sps * cph; R[:, 0, 2] = cps * sth * cph + sps * sph
    R[:, 1, 0] = sps * cth; R[:, 1, 1] = sps * sth * sph + cps * cph; R[:, 1, 2] = sps * sth * cph - cps * sph
    R[:, 2, 0] = -sth;      R[:, 2, 1] = cth * sph;                   R[:, 2, 2] = cth * cph
    return R


def logistic(x):
    return 1.0 / (1.0 + np.exp(-x))


def band_noise(rng, n, fs, lo, hi, sigma):
    x = rng.standard_normal(n)
    sos = signal.butter(2, [lo, hi], btype="band", fs=fs, output="sos")
    y = signal.sosfilt(sos, x)
    return sigma * y / np.std(y)


def generate_truth(seed=1, total_s=42.0, n_turns=6, peak_dps=(170, 240), dur_s=(1.2, 1.7),
                   net_deg=(110, 150), edge_deg=40.0, first_turn_s=7.0, spacing_s=6.2,
                   lean_every_turn=True):
    """Continuous-time truth at 1 kHz in the SKI frame, then converted to the SENSOR frame."""
    rng = np.random.default_rng(seed)
    t = np.arange(0, total_s, 1 / FS_TRUTH)
    n = len(t)
    # ---- yaw rate: Hann-shaped bells, alternating left(+)/right(-) ----
    yaw_rate = np.zeros(n)
    turns = []
    for i in range(n_turns):
        c = first_turn_s + i * spacing_s + rng.uniform(-0.3, 0.3)
        D = rng.uniform(*dur_s)
        net = rng.uniform(*net_deg) * (1 if i % 2 == 0 else -1)
        peak = 2 * net / D                                # Hann bell: area = peak*D/2
        m = np.abs(t - c) < D / 2
        yaw_rate[m] += peak * np.sin(np.pi * (t[m] - (c - D / 2)) / D) ** 2
        turns.append({"center_s": c, "duration_nominal_s": D, "net_yaw_deg": net, "peak_yaw_dps": peak,
                      "direction": "left" if net > 0 else "right"})
    # slow sway between turns (deg/s), so the signal is not perfectly quiet
    yaw_rate += band_noise(rng, n, FS_TRUTH, 0.2, 1.0, 4.0) * (t > 4.0)
    psi = np.radians(np.cumsum(yaw_rate) / FS_TRUTH)          # yaw_rate is in deg/s -> radians
    # ---- roll: edge change around each turn apex ----
    s = -1.0 + 0.0 * t
    for i, tr in enumerate(turns):
        flip = 2.0 if (i % 2 == 0) else -2.0
        s = s + flip * logistic((t - tr["center_s"]) / 0.12)
    roll_deg = edge_deg * s * (t > 5.5) * 1.0
    # smooth the start so there is no step at 5.5 s
    roll_deg = signal.sosfiltfilt(signal.butter(2, 3.0, fs=FS_TRUTH, output="sos"), roll_deg)
    phi = np.radians(roll_deg)
    theta = np.radians(2.5 * np.sin(2 * np.pi * 0.7 * t) * (t > 4.0))
    # ---- body rates from Euler-angle rates (exact kinematics) ----
    dphi, dtheta, dpsi = (np.gradient(x, 1 / FS_TRUTH) for x in (phi, theta, psi))
    p = dphi - dpsi * np.sin(theta)
    q = dtheta * np.cos(phi) + dpsi * np.cos(theta) * np.sin(phi)
    r = -dtheta * np.sin(phi) + dpsi * np.cos(theta) * np.cos(phi)
    gyr_ski = np.degrees(np.column_stack([p, q, r]))
    # ---- world acceleration: centripetal + wake bumps ----
    v_eff = 7.0
    a_w = np.zeros((n, 3))
    a_w[:, 0] = -v_eff * dpsi * np.sin(psi)
    a_w[:, 1] = v_eff * dpsi * np.cos(psi)
    bumps = []
    for tb in np.sort(rng.uniform(5.0, total_s - 2.0, 14)):
        amp = rng.uniform(1.5, 3.5) * G
        w = 0.06
        m = (t >= tb) & (t < tb + w)
        a_w[m, 2] += amp * np.sin(np.pi * (t[m] - tb) / w)
        gyr_ski[m, 1] += rng.normal(0, 30) * np.sin(np.pi * (t[m] - tb) / w)   # small pitch jolt (deg/s)
        bumps.append(float(tb))
    f_w = a_w + np.array([0, 0, G])
    Rbw = euler_to_R(phi, theta, psi)
    f_ski = np.einsum("nji,nj->ni", Rbw, f_w) / G          # R^T f  (body frame) in g
    # ---- vibration (before the sensor's own low-pass filter) ----
    f_ski += np.column_stack([band_noise(rng, n, FS_TRUTH, 20, 90, 0.35) * (t > 4.0) for _ in range(3)])
    gyr_ski += np.column_stack([band_noise(rng, n, FS_TRUTH, 20, 90, 2.5) * (t > 4.0) for _ in range(3)])
    # ---- ski frame -> sensor frame, add sensor imperfections ----
    acc_s = f_ski @ R_TRUE                                  # v_sensor = R^T v_ski
    gyr_s = gyr_ski @ R_TRUE + GYRO_BIAS_SENSOR
    mag_world = np.array([18.0, -3.0, -42.0])               # invented field, uT
    mag_ski = np.einsum("nji,j->ni", Rbw, mag_world)
    mag_s = mag_ski @ R_TRUE + rng.normal(0, 0.6, (n, 3))
    temp = 24.0 + 2.5 * (t / total_s)
    # ---- the IMU's on-chip DLPF (~24 Hz, 2nd order, causal => adds ~7 ms delay) ----
    sos = signal.butter(2, 24.0, fs=FS_TRUTH, output="sos")
    zi0 = signal.sosfilt_zi(sos)[:, :, None]                 # start the filter in steady state
    acc_s = signal.sosfilt(sos, acc_s, axis=0, zi=zi0 * acc_s[0][None, None, :])[0]
    gyr_s = signal.sosfilt(sos, gyr_s, axis=0, zi=zi0 * gyr_s[0][None, None, :])[0]
    acc_s += rng.normal(0, 0.003, acc_s.shape)
    gyr_s += rng.normal(0, 0.08, gyr_s.shape)
    # ground truth for the tests: ski-frame, bias-free, noise-free yaw/roll rate
    truth = {"t": t, "acc_s": acc_s, "gyr_s": gyr_s, "mag_s": mag_s, "temp": temp,
             "yaw_rate_true_dps": np.degrees(dpsi), "roll_rate_true_dps": np.degrees(dphi),
             "roll_deg_true": roll_deg, "pitch_deg_true": np.degrees(theta)}
    info = {"turns": turns, "bump_times_s": bumps, "R_true_sensor_to_ski": R_TRUE.tolist(),
            "gyro_bias_sensor_dps": GYRO_BIAS_SENSOR.tolist(), "seed": seed}
    return truth, info


def quantize(x, lsb):
    return np.round(x / lsb) * lsb


def sample_recording(truth, session_id, rate_hz=100, rng=None, with_header_cal=True,
                     n_dropped=(20, 41, 73), n_error_rows=(55, 56), extra_notes=""):
    """Emulate the Arduino: sample at ~rate_hz with jitter, quantize, drop a few slots,
    fail a couple of reads. Returns the CSV text (same format as the real firmware)."""
    rng = rng or np.random.default_rng(0)
    t = truth["t"]
    interval = 1.0 / rate_hz
    ticks = np.arange(0.0, t[-1] - 0.01, interval)
    lines = []
    lines.append("# DEMO_DATA synthetic=1 NOT REAL MEASUREMENTS")
    lines.append(f"# SESSION_START id={session_id} fw=1.0-demo rate_hz={rate_hz} acc_fs_g=16 gyr_fs_dps=2000 "
                 f"acc_dlpf_hz=23.9 gyr_dlpf_hz=23.9 baud=250000 boot_ms=123456")
    if with_header_cal:
        # the Arduino would have measured the bias while the ski was still (t < 3 s)
        m = t < 3.0
        b = truth["gyr_s"][m].mean(axis=0)
        sd = truth["gyr_s"][m].std(axis=0)
        a = truth["acc_s"][m].mean(axis=0)
        lines.append("# CAL gyro_bias_dps={:.4f},{:.4f},{:.4f} gyro_std_dps={:.4f},{:.4f},{:.4f} "
                     "acc_rest_g={:.4f},{:.4f},{:.4f} cal_temp_c=24.0 cal_age_s=12".format(*b, *sd, *a))
    else:
        lines.append("# CAL none (run CALIBRATE before START for a gyro bias estimate)")
    lines.append("session_id,seq,t_ms,ax_g,ay_g,az_g,gx_dps,gy_dps,gz_dps,mx_uT,my_uT,mz_uT,temp_c,missed,cal,flags")
    seq = 0
    missed = 0
    last_t = None
    for k, tk in enumerate(ticks):
        if k in n_dropped:                        # a skipped slot (the Arduino was busy)
            missed += 1
            continue
        tr = tk + rng.uniform(0, 0.0004)           # timestamp = actual read time (jitter)
        late = last_t is not None and (tr - last_t) > 1.5 * interval
        last_t = tr
        flags = 16 if (late or (k - 1) in n_dropped) else 0
        i = min(int(round(tr * FS_TRUTH)), len(t) - 1)
        tms = f"{tr * 1000:.3f}"
        if k in n_error_rows:
            lines.append(f"{session_id},{seq},{tms},,,,,,,,,,,{missed},{1 if with_header_cal else 0},{1 | flags}")
        else:
            a = quantize(truth["acc_s"][i], 1 / 2048)
            g = quantize(truth["gyr_s"][i], 1 / 16.4)
            mg = quantize(truth["mag_s"][i], 0.15)
            lines.append(f"{session_id},{seq},{tms},{a[0]:.4f},{a[1]:.4f},{a[2]:.4f},"
                         f"{g[0]:.3f},{g[1]:.3f},{g[2]:.3f},{mg[0]:.2f},{mg[1]:.2f},{mg[2]:.2f},"
                         f"{truth['temp'][i]:.1f},{missed},{1 if with_header_cal else 0},{flags}")
        seq += 1
    dur_ms = int(ticks[-1] * 1000)
    lines.append(f"# SESSION_STOP id={session_id} samples={seq} missed={missed} error_rows={len(n_error_rows)} "
                 f"duration_ms={dur_ms} max_work_us=5200 interval_us={int(interval*1e6)} reason=user_stop")
    lines.append("# RECORDING ENDED. Data already sent to the computer is unaffected.")
    return "\n".join(lines) + "\n"


def generate_mount_cal(rng, tilt_deg=25.0):
    """Flat 4 s -> raise nose over 2 s -> hold 4 s -> lower 2 s -> flat 3 s. Pure pitch about ski Y."""
    fs = FS_TRUTH
    total = 15.0
    t = np.arange(0, total, 1 / fs)
    # nose-UP angle (positive = nose up)
    up = np.zeros_like(t)
    s1 = (t >= 4) & (t < 6); up[s1] = tilt_deg * 0.5 * (1 - np.cos(np.pi * (t[s1] - 4) / 2))
    up[(t >= 6) & (t < 10)] = tilt_deg
    s2 = (t >= 10) & (t < 12); up[s2] = tilt_deg * 0.5 * (1 + np.cos(np.pi * (t[s2] - 10) / 2))
    theta = -np.radians(up)                                  # +pitch = nose DOWN, so nose-up is negative
    dtheta = np.gradient(theta, 1 / fs)
    gyr_ski = np.degrees(np.column_stack([0 * t, dtheta, 0 * t]))
    phi = np.zeros_like(t); psi = np.zeros_like(t)
    Rbw = euler_to_R(phi, theta, psi)
    f_ski = np.einsum("nji,j->ni", Rbw, np.array([0, 0, 1.0]))
    acc_s = f_ski @ R_TRUE + rng.normal(0, 0.004, (len(t), 3))
    gyr_s = gyr_ski @ R_TRUE + GYRO_BIAS_SENSOR + rng.normal(0, 0.08, (len(t), 3))
    mag_s = rng.normal(0, 0.6, (len(t), 3)) + np.array([5.0, 20.0, -40.0])
    return {"t": t, "acc_s": acc_s, "gyr_s": gyr_s, "mag_s": mag_s, "temp": np.full_like(t, 24.0)}


def write_meta(path, **kw):
    meta = {"date": "2000-01-01", "skier": "DEMO", "conditions": "SYNTHETIC", "notes":
            "SYNTHETIC DEMO DATA - not real measurements.", **kw}
    Path(path).write_text(json.dumps(meta, indent=2))


def main(outdir=None):
    out = Path(outdir) if outdir else Path(__file__).resolve().parent.parent / "demo_data"
    out.mkdir(parents=True, exist_ok=True)

    truthA, infoA = generate_truth(seed=1)
    (out / "DEMO_run_A.csv").write_text(sample_recording(truthA, 1, rng=np.random.default_rng(10)))
    (out / "DEMO_run_A_truth.json").write_text(json.dumps(infoA, indent=2))
    write_meta(out / "DEMO_run_A.meta.json", date="2000-01-01", rope_length_m=18.25, boat_speed_kph=52,
               technique_focus="demo A")
    pd.DataFrame({"t_s": truthA["t"], "ax_g": truthA["acc_s"][:, 0], "ay_g": truthA["acc_s"][:, 1],
                  "az_g": truthA["acc_s"][:, 2], "gx_dps": truthA["gyr_s"][:, 0], "gy_dps": truthA["gyr_s"][:, 1],
                  "gz_dps": truthA["gyr_s"][:, 2], "mx_uT": truthA["mag_s"][:, 0], "my_uT": truthA["mag_s"][:, 1],
                  "mz_uT": truthA["mag_s"][:, 2], "temp_c": truthA["temp"]}).iloc[::1].to_csv(
        out / "DEMO_run_A_truth_1kHz.csv", index=False, float_format="%.6f")

    truthB, infoB = generate_truth(seed=2, peak_dps=(190, 260), dur_s=(1.1, 1.5), net_deg=(115, 150), edge_deg=44)
    (out / "DEMO_run_B.csv").write_text(sample_recording(truthB, 2, rng=np.random.default_rng(11),
                                                          n_dropped=(33, 90), n_error_rows=()))
    (out / "DEMO_run_B_truth.json").write_text(json.dumps(infoB, indent=2))
    write_meta(out / "DEMO_run_B.meta.json", date="2000-01-08", rope_length_m=15.0, boat_speed_kph=55,
               technique_focus="demo B (shorter rope)")

    mc = generate_mount_cal(np.random.default_rng(5))
    (out / "DEMO_mount_cal.csv").write_text(sample_recording(
        {**mc, "temp": mc["temp"]}, 3, rng=np.random.default_rng(12), n_dropped=(), n_error_rows=()))
    write_meta(out / "DEMO_mount_cal.meta.json", date="2000-01-01", notes="SYNTHETIC mounting calibration (flat, nose up 25 deg, flat)")
    print("Wrote synthetic demo files to", out)


if __name__ == "__main__":
    main()
