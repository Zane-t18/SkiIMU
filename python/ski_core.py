"""
ski_core.py - everything that turns a SkiIMU CSV recording into numbers.

This file has NO user interface. The dashboard (dashboard.py) and the command
line tool (analyze_cli.py) both call the functions here, so a number is always
computed one way only.

PIPELINE (each step is a function you can read and check):

  load_recording()          read the CSV, keep '# ' messages, count bad lines
  select_session()          pick one session out of the file and clean it
  quality_report()          sample-rate / dropped-sample / error-flag checks
  process_session()         resample to an even grid -> subtract gyro bias ->
                            rotate sensor axes into SKI axes -> zero-phase
                            low-pass filter -> angular acceleration ->
                            roll/pitch estimate
  detect_turns()            adjustable threshold ("hysteresis") turn finder
  compute_event_metrics()   peaks, times, durations, integrals, ...
  consistency_summary()     turn-to-turn variability
  estimate_mounting_*()     work out the sensor->ski axis rotation from a
                            "flat, then nose-up" calibration recording

COORDINATE CONVENTION ("ski frame"; right-handed)
  +X = forward, toward the ski tip          (longitudinal axis)
  +Y = to the skier's LEFT                  (lateral axis)
  +Z = up, out of the top of the ski        (vertical axis, base-normal)
  Rotation sign = right-hand rule about each axis:
    +roll  (about +X): right edge goes DOWN / left edge goes up
    +pitch (about +Y): nose goes DOWN
    +yaw   (about +Z): counter-clockwise seen from above = turning LEFT

All angles are degrees, angular rates deg/s, accelerations in g.
"""
from __future__ import annotations

import copy
import json
import math
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
from scipy import signal

try:
    from ski_crc import row_crc_status
except ImportError:                       # imported as a package
    from .ski_crc import row_crc_status

# numpy 2 renamed trapz -> trapezoid
_trapz = getattr(np, "trapezoid", None) or getattr(np, "trapz")

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
CSV_COLUMNS = [
    "session_id", "seq", "t_ms",
    "ax_g", "ay_g", "az_g",
    "gx_dps", "gy_dps", "gz_dps",
    "mx_uT", "my_uT", "mz_uT",
    "temp_c", "missed", "cal", "flags",
]
REQUIRED_COLUMNS = ["t_ms", "ax_g", "ay_g", "az_g", "gx_dps", "gy_dps", "gz_dps"]
FLAG_NAMES = {1: "imu_error", 2: "mag_invalid", 4: "acc_saturated",
              8: "gyro_saturated", 16: "late_sample"}
AXES = ("roll", "pitch", "yaw")           # rotation about ski X, Y, Z
ACC_AXES = ("long", "lat", "vert")        # acceleration along ski X, Y, Z
G_TO_MS2 = 9.80665

# Arduino IDE 2 can prefix every Serial Monitor line with "12:34:56.789 -> "
_TS_PREFIX = re.compile(r"^\s*\d{1,2}:\d{2}:\d{2}(?:[.,]\d+)?\s*->\s*")


class RecordingError(Exception):
    """Raised when a file cannot be used at all (message is user-readable)."""


# --------------------------------------------------------------------------
# 1. Loading and parsing
# --------------------------------------------------------------------------
@dataclass
class Recording:
    name: str
    df: pd.DataFrame                      # every parsed data row (all sessions)
    sessions: dict                        # session_id -> {"start":{}, "cal":{}, "stop":{}}
    messages: list                        # every '# ' line, in order (text after '# ')
    n_malformed: int = 0                  # data-looking lines that could not be parsed
    malformed_examples: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    has_crc: bool = False                 # rows carried a checksum (firmware v1.1+)
    n_crc_failed: int = 0                 # rows whose checksum did not match (discarded)

    @property
    def session_ids(self):
        if "session_id" in self.df and len(self.df):
            return sorted(int(s) for s in self.df["session_id"].dropna().unique())
        return []


def _convert(value: str):
    if "," in value:
        try:
            return [float(p) for p in value.split(",")]
        except ValueError:
            return value
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    try:
        return float(value)
    except ValueError:
        return value


def _parse_kv(text: str) -> dict:
    out = {}
    for tok in text.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = _convert(v)
    return out


def parse_recording_text(text: str, name: str = "<text>") -> Recording:
    """Parse the text of a recording. Never raises on bad lines - it counts them."""
    columns = None
    candidate = []                         # (line_no, raw_line)
    messages, sessions = [], {}
    current_sid = None
    warnings, bad_examples = [], []
    n_bad = 0
    n_crc_failed = 0

    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = _TS_PREFIX.sub("", raw).strip()
        if not line:
            continue
        if line.startswith("#"):
            msg = line[1:].strip()
            messages.append(msg)
            parts = msg.split(None, 1)
            tag = parts[0] if parts else ""
            rest = parts[1] if len(parts) > 1 else ""
            if tag == "SESSION_START":
                kv = _parse_kv(rest)
                if isinstance(kv.get("id"), int):
                    current_sid = kv["id"]
                    sessions[current_sid] = {"start": kv, "cal": {}, "stop": {}}
            elif tag == "CAL" and current_sid in sessions:
                sessions[current_sid]["cal"] = _parse_kv(rest)
            elif tag == "SESSION_STOP":
                kv = _parse_kv(rest)
                sid = kv.get("id", current_sid)
                if sid in sessions:
                    sessions[sid]["stop"] = kv
            continue
        if line.lower().startswith("session_id"):
            columns = [c.strip() for c in line.split(",")]
            continue
        if "," not in line:
            n_bad += 1
            if len(bad_examples) < 5:
                bad_examples.append((line_no, line[:80]))
            continue
        candidate.append((line_no, line))

    if columns is None:
        if candidate and len(candidate[0][1].split(",")) == len(CSV_COLUMNS):
            columns = list(CSV_COLUMNS)
            warnings.append("No header line found; assumed the standard 16 SkiIMU columns.")
        elif candidate:
            raise RecordingError(
                "This does not look like a SkiIMU file: no header line starting with "
                "'session_id' and the rows do not have 16 fields.")
    rows = []
    has_crc = bool(columns) and columns[-1].lower() == "crc"
    if has_crc:
        columns = columns[:-1]
    # (checked after the 'crc' column is removed: firmware 1.1+ files have the standard columns + crc)
    if columns is not None and set(columns) != set(CSV_COLUMNS):
        warnings.append("Header differs from the standard columns: " + ",".join(columns))
    if columns is not None:
        ncol = len(columns)
        for line_no, line in candidate:
            if has_crc:
                if not row_crc_status(line):
                    n_bad += 1
                    n_crc_failed += 1
                    if len(bad_examples) < 5:
                        bad_examples.append((line_no, line[:80]))
                    continue
                line = line[:line.rfind(",")]
            fields = line.split(",")
            if len(fields) != ncol:
                n_bad += 1
                if len(bad_examples) < 5:
                    bad_examples.append((line_no, line[:80]))
                continue
            try:
                rows.append([float(f) if f.strip() != "" else np.nan for f in fields])
            except ValueError:
                n_bad += 1
                if len(bad_examples) < 5:
                    bad_examples.append((line_no, line[:80]))
    df = pd.DataFrame(rows, columns=columns if columns else CSV_COLUMNS)

    if len(df):
        missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
        if missing:
            raise RecordingError("Missing required columns: " + ", ".join(missing))
    if columns is not None and not has_crc and candidate:
        warnings.append("This file has no row checksums (firmware older than 1.1): a digit damaged in "
                        "transit cannot be detected directly, only through timing/sequence checks.")
    if n_crc_failed:
        warnings.append(f"{n_crc_failed} row(s) failed the checksum (damaged in transit) and were discarded.")
    if n_bad:
        warnings.append(f"{n_bad} line(s) could not be parsed and were skipped "
                        f"(for example line {bad_examples[0][0]}: '{bad_examples[0][1]}').")
    return Recording(name=name, df=df, sessions=sessions, messages=messages,
                     n_malformed=n_bad, malformed_examples=bad_examples, warnings=warnings,
                     has_crc=has_crc, n_crc_failed=n_crc_failed)


def load_recording(path) -> Recording:
    path = Path(path)
    if not path.exists():
        raise RecordingError(f"File not found: {path}")
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise RecordingError(f"Could not read {path}: {e}")
    if not text.strip():
        raise RecordingError(f"{path.name} is empty.")
    rec = parse_recording_text(text, name=str(path))
    if rec.df.empty:
        raise RecordingError(f"{path.name} contains no data rows (only messages or garbage).")
    return rec


def select_session(rec: Recording, session_id: Optional[int] = None):
    """Return (clean_df, session_id, notes). Cleans ordering/duplicates."""
    notes = []
    ids = rec.session_ids
    if not ids:
        raise RecordingError("No session_id values found in the data.")
    if session_id is None:
        if len(ids) > 1:
            counts = rec.df["session_id"].value_counts()
            session_id = int(counts.idxmax())
            notes.append(f"File holds {len(ids)} sessions {ids}; using session {session_id} "
                         f"(most rows). Choose another with the session selector.")
        else:
            session_id = ids[0]
    df = rec.df[rec.df["session_id"] == session_id].copy()
    if df.empty:
        raise RecordingError(f"Session {session_id} has no rows.")
    n0 = len(df)
    df = df.dropna(subset=["t_ms"])
    if len(df) < n0:
        notes.append(f"Dropped {n0 - len(df)} row(s) without a timestamp.")
    if "seq" in df and df["seq"].notna().all():
        n1 = len(df)
        df = df.drop_duplicates(subset="seq", keep="first")
        if len(df) < n1:
            notes.append(f"Dropped {n1 - len(df)} duplicate row(s).")
    if not df["t_ms"].is_monotonic_increasing:
        df = df.sort_values("t_ms", kind="stable")
        notes.append("Timestamps were not in order; rows were sorted by time.")
    df = df.reset_index(drop=True)
    return df, int(session_id), notes


# --------------------------------------------------------------------------
# 2. Data-quality report
# --------------------------------------------------------------------------
@dataclass
class QualityReport:
    session_id: int
    n_rows: int
    n_malformed_lines: int
    duration_s: float
    nominal_rate_hz: float
    measured_rate_hz: float
    dt_median_ms: float
    dt_p99_ms: float
    dt_max_ms: float
    n_gaps: int
    n_seq_gaps: int
    missed_reported: int
    n_imu_error_rows: int
    n_mag_invalid_rows: int
    n_acc_saturated: int
    n_gyro_saturated: int
    n_late_rows: int
    stop_summary: dict
    issues: list
    level: str                    # "OK" | "WARN" | "BAD"

    def as_dict(self):
        return asdict(self)


def quality_report(df: pd.DataFrame, sid: int, rec: Optional[Recording] = None) -> QualityReport:
    issues, level = [], "OK"

    def worse(new):
        nonlocal level
        order = {"OK": 0, "WARN": 1, "BAD": 2}
        if order[new] > order[level]:
            level = new

    n = len(df)
    t = df["t_ms"].to_numpy(dtype=float) / 1000.0
    dts = np.diff(t) if n > 1 else np.array([np.nan])
    dt_med = float(np.nanmedian(dts)) if n > 1 else float("nan")
    meas_rate = 1.0 / dt_med if dt_med and dt_med > 0 else float("nan")
    meta = (rec.sessions.get(sid, {}) if rec else {})
    start = meta.get("start", {}) or {}
    stop = meta.get("stop", {}) or {}
    nominal = float(start.get("rate_hz", meas_rate if math.isfinite(meas_rate) else 0.0))
    duration = float(t[-1] - t[0]) if n > 1 else 0.0

    n_gaps = int(np.sum(dts > 1.5 / nominal)) if nominal > 0 and n > 1 else 0
    n_seq_gaps = 0
    if "seq" in df and df["seq"].notna().all() and n > 1:
        n_seq_gaps = int(np.sum(np.diff(df["seq"].to_numpy()) != 1))
    flags = df["flags"].fillna(0).astype(int).to_numpy() if "flags" in df else np.zeros(n, int)
    cnt = lambda bit: int(np.sum((flags & bit) != 0))
    missed_reported = int(df["missed"].dropna().iloc[-1]) if "missed" in df and df["missed"].notna().any() else 0
    p99 = float(np.nanpercentile(dts, 99)) * 1000 if n > 2 else float("nan")
    dmax = float(np.nanmax(dts)) * 1000 if n > 1 else float("nan")

    q = QualityReport(
        session_id=sid, n_rows=n, n_malformed_lines=rec.n_malformed if rec else 0,
        duration_s=duration, nominal_rate_hz=nominal, measured_rate_hz=meas_rate,
        dt_median_ms=dt_med * 1000 if n > 1 else float("nan"), dt_p99_ms=p99, dt_max_ms=dmax,
        n_gaps=n_gaps, n_seq_gaps=n_seq_gaps, missed_reported=missed_reported,
        n_imu_error_rows=cnt(1), n_mag_invalid_rows=cnt(2), n_acc_saturated=cnt(4),
        n_gyro_saturated=cnt(8), n_late_rows=cnt(16), stop_summary=stop, issues=issues, level=level)

    if n < 50 or duration < 1.0:
        issues.append(f"Very short recording ({n} rows, {duration:.2f} s).")
        worse("BAD")
    if nominal > 0 and math.isfinite(meas_rate) and abs(meas_rate - nominal) / nominal > 0.05:
        issues.append(f"Measured rate {meas_rate:.1f} Hz differs from the nominal {nominal:.0f} Hz.")
        worse("WARN")
    if n_gaps:
        frac = n_gaps / max(n, 1)
        issues.append(f"{n_gaps} timing gap(s) (> 1.5x nominal interval); largest {dmax:.1f} ms. "
                      f"Those samples are bridged by interpolation in the analysis.")
        worse("BAD" if frac > 0.10 else "WARN")
    if n_seq_gaps:
        issues.append(f"Sequence numbers jump {n_seq_gaps} time(s): rows were lost between the "
                      f"Arduino and this file (serial overrun, copy/paste cut, or logger drop).")
        worse("WARN")
    if rec is not None and getattr(rec, "n_crc_failed", 0):
        issues.append(f"{rec.n_crc_failed} row(s) failed the checksum (damaged on the USB link) and were "
                      f"discarded - they are NOT in the numbers. Try another cable / a direct USB port.")
        worse("WARN")
    # Inconsistency between sequence number and timestamp = a digit was probably damaged in transit.
    if nominal > 0 and "seq" in df and "t_ms" in df and n > 2 and df["seq"].notna().all():
        dseq = np.diff(df["seq"].to_numpy())
        dtm = np.diff(df["t_ms"].to_numpy())
        miss = df["missed"].ffill().fillna(0).to_numpy() if "missed" in df else np.zeros(n)
        expected = (dseq + np.diff(miss)) * 1000.0 / nominal      # rows + slots the Arduino says it skipped
        bad = np.abs(dtm - expected) > 0.6 * 1000.0 / nominal
        n_incons = int(np.sum(bad))
        if n_incons and not (rec is not None and getattr(rec, "has_crc", False)):
            issues.append(f"{n_incons} place(s) where the time step does not match the sequence-number step "
                          f"(likely a damaged digit that still looked like a number). Treat values near those rows with suspicion.")
            worse("WARN")
    if q.n_imu_error_rows:
        frac = q.n_imu_error_rows / max(n, 1)
        issues.append(f"{q.n_imu_error_rows} row(s) ({100*frac:.1f}%) have no sensor data (IMU read failed).")
        worse("BAD" if frac > 0.05 else "WARN")
    if q.n_acc_saturated or q.n_gyro_saturated:
        issues.append(f"Sensor hit full scale: accelerometer in {q.n_acc_saturated} row(s), "
                      f"gyroscope in {q.n_gyro_saturated}. Peak values there are CLIPPED (too low).")
        worse("WARN")
    if q.n_mag_invalid_rows:
        issues.append(f"Magnetometer invalid in {q.n_mag_invalid_rows} row(s) (informational).")
    if stop:
        samples = stop.get("samples")
        if isinstance(samples, (int, float)) and int(samples) != n:
            issues.append(f"Arduino says it sent {int(samples)} samples but the file has {n} usable rows "
                          f"({int(samples) - n:+d} difference): data was lost or damaged in transfer.")
            worse("WARN")
    else:
        issues.append("No '# SESSION_STOP' summary found: the recording was cut short "
                      "(cable pulled, Arduino reset, or file truncated) or STOP was never received.")
        worse("WARN")
    if rec is not None and rec.n_malformed:
        issues.append(f"{rec.n_malformed} malformed line(s) in the file were skipped.")
        worse("WARN")
    q.level = level
    return q


# --------------------------------------------------------------------------
# 3. Processing configuration and the processed Timeline
# --------------------------------------------------------------------------
@dataclass
class ProcessingConfig:
    lowpass_hz: float = 15.0        # analysis low-pass cutoff (zero-phase)
    lowpass_order: int = 4          # Butterworth order (applied forward AND backward)
    detect_smooth_hz: float = 6.0   # extra smoothing used ONLY to find turn boundaries
    grid_hz: Optional[float] = None  # analysis sample rate (None = nominal rate)
    max_gap_s: float = 0.10         # don't bridge missing data longer than this
    bias_source: str = "auto"       # auto | header | leadin | none
    leadin_s: float = 2.0           # stationary lead-in length for bias estimate
    alpha_window_s: float = 0.15    # Savitzky-Golay window for angular acceleration
    orient_tau_s: float = 3.0       # complementary-filter time constant
    orient_gate_g: float = 0.15     # trust accelerometer tilt only if | |a|-1g | < this
    mounting: Optional[list] = None  # 3x3 sensor->ski rotation (None = identity)

    def R(self) -> np.ndarray:
        return np.eye(3) if self.mounting is None else np.array(self.mounting, dtype=float)


@dataclass
class Timeline:
    df: pd.DataFrame               # uniform-grid processed signals (see columns below)
    fs: float
    cfg: ProcessingConfig
    info: dict                     # bias used, source, interpolation stats ...
    warnings: list

    # Columns in df:
    #  t_s                       time since session start [s]
    #  valid                     False where data were missing for > max_gap_s
    #  roll_rate_dps pitch_rate_dps yaw_rate_dps          filtered, bias-corrected, ski frame
    #  roll_rate_raw_dps ...                               same but NOT low-passed
    #  roll_acc_dps2 pitch_acc_dps2 yaw_acc_dps2           angular acceleration estimate
    #  a_long_g a_lat_g a_vert_g                            filtered acceleration, ski frame
    #  a_long_raw_g ...                                     not low-passed
    #  omega_mag_dps  a_mag_g  a_mag_raw_g
    #  roll_deg pitch_deg yaw_rel_deg  tilt_acc_trusted     orientation ESTIMATE
    #  temp_c


def lowpass_zero_phase(x: np.ndarray, fs: float, fc: float, order: int = 4) -> np.ndarray:
    """Butterworth low-pass applied forward and backward (zero phase delay).

    Forward-backward filtering squares the magnitude response: the gain at the
    cutoff is ~0.5 (not 0.71) and the -3 dB point sits near 0.9*fc for order 4.
    """
    x = np.asarray(x, dtype=float)
    if fc <= 0 or fc >= 0.45 * fs:
        return x.copy()
    sos = signal.butter(order, fc, btype="low", fs=fs, output="sos")
    if len(x) < 3 * (2 * len(sos) + 1) + 5:
        return x.copy()
    return signal.sosfiltfilt(sos, x)


def _wrap_pi(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def _runs(mask):
    """Contiguous True runs as (start_idx, end_idx_inclusive)."""
    m = np.asarray(mask).astype(np.int8)
    if not m.any():
        return []
    d = np.diff(np.concatenate(([0], m, [0])))
    return list(zip(np.where(d == 1)[0], np.where(d == -1)[0] - 1))


# ---------- gyro bias ----------
def estimate_gyro_bias(df: pd.DataFrame, meta_cal: dict, source: str, leadin_s: float, fs: float):
    """Return (bias[3] in SENSOR axes [dps], source_used, notes list)."""
    notes = []
    hdr = None
    b = (meta_cal or {}).get("gyro_bias_dps")
    if isinstance(b, list) and len(b) == 3:
        hdr = np.array(b, dtype=float)

    lead = None
    n = max(int(leadin_s * fs), 5)
    seg = df[["gx_dps", "gy_dps", "gz_dps", "ax_g", "ay_g", "az_g"]].dropna().iloc[:n]
    if len(seg) >= n * 0.8:
        gstd = seg[["gx_dps", "gy_dps", "gz_dps"]].std().to_numpy()
        amag = np.linalg.norm(seg[["ax_g", "ay_g", "az_g"]].mean().to_numpy())
        astd = seg[["ax_g", "ay_g", "az_g"]].std().to_numpy()
        if gstd.max() < 0.8 and abs(amag - 1) < 0.1 and astd.max() < 0.05:
            lead = seg[["gx_dps", "gy_dps", "gz_dps"]].mean().to_numpy()
        else:
            notes.append("First seconds of the recording are not stationary, so no lead-in bias estimate.")

    if hdr is not None and lead is not None and np.max(np.abs(hdr - lead)) > 0.5:
        notes.append("Header bias and lead-in bias differ by "
                     f"{np.max(np.abs(hdr - lead)):.2f} deg/s (temperature drift, or the ski moved during CALIBRATE).")

    if source == "none":
        return np.zeros(3), "none", notes
    if source == "header":
        if hdr is None:
            notes.append("No gyro bias in the file header; using zero.")
            return np.zeros(3), "none", notes
        return hdr, "header", notes
    if source == "leadin":
        if lead is None:
            notes.append("Lead-in not usable; using zero bias.")
            return np.zeros(3), "none", notes
        return lead, "leadin", notes
    # auto
    if hdr is not None:
        return hdr, "header", notes
    if lead is not None:
        return lead, "leadin", notes
    notes.append("No gyro bias available (no CALIBRATE and no still lead-in). Gyro offsets of a "
                 "few deg/s remain; integrated angles will drift faster.")
    return np.zeros(3), "none", notes


# ---------- orientation estimate ----------
def estimate_orientation(t, gyro_dps, acc_g, tau_s, gate_g, leadin_s=1.0):
    """Complementary-filter ESTIMATE of roll and pitch, plus relative yaw.

    gyro_dps: (N,3) ski-frame angular rate (bias-corrected).  acc_g: (N,3) ski-frame
    acceleration, already low-passed.  Uses Z-Y-X Euler kinematics:
        roll'  = p + (q sin(roll) + r cos(roll)) tan(pitch)
        pitch' = q cos(roll) - r sin(roll)
        yaw'   = (q sin(roll) + r cos(roll)) / cos(pitch)
    The accelerometer pulls roll/pitch toward the gravity direction ONLY while
    | |a| - 1 g | < gate_g (i.e. while the ski is not accelerating hard).
    Yaw is the integral of the yaw kinematics: RELATIVE, drifts, never absolute.
    Returns array (N,4): roll_deg, pitch_deg, yaw_rel_deg, acc_trusted(0/1).
    """
    n = len(t)
    out = np.full((n, 4), np.nan)
    fin = np.isfinite(gyro_dps).all(axis=1) & np.isfinite(acc_g).all(axis=1)
    if not fin.any():
        return out, "no valid samples"
    dt_nom = float(np.median(np.diff(t)))
    i0 = int(np.argmax(fin))
    k = max(int(leadin_s / dt_nom), 1)
    seg = acc_g[i0:i0 + k]
    seg = seg[np.isfinite(seg).all(axis=1)]
    a0 = seg.mean(axis=0)
    stationary_init = (np.linalg.norm(a0) > 0.9 and abs(np.linalg.norm(a0) - 1) < 0.1
                       and np.all(np.nanstd(acc_g[i0:i0 + k], axis=0) < 0.05))
    phi = math.atan2(a0[1], a0[2])
    theta = math.atan2(-a0[0], math.hypot(a0[1], a0[2]))
    psi = 0.0
    deg2rad = math.pi / 180.0
    last_t = t[i0]
    for i in range(i0, n):
        if not fin[i]:
            continue
        dt = t[i] - last_t
        last_t = t[i]
        if i > i0 and dt > 0:
            p, q, r = (gyro_dps[i] * deg2rad)
            sp, cp = math.sin(phi), math.cos(phi)
            ct = max(math.cos(theta), 0.087)           # keep away from +-90 deg pitch
            tt = math.tan(max(min(theta, 1.48), -1.48))
            phi += (p + (q * sp + r * cp) * tt) * dt
            theta += (q * cp - r * sp) * dt
            psi += ((q * sp + r * cp) / ct) * dt
        amag = float(np.linalg.norm(acc_g[i]))
        trusted = abs(amag - 1.0) < gate_g
        if trusted and i > i0:
            gain = min(dt / tau_s, 1.0)
            ax, ay, az = acc_g[i]
            phi_acc = math.atan2(ay, az)
            theta_acc = math.atan2(-ax, math.hypot(ay, az))
            phi += gain * _wrap_pi(phi_acc - phi)
            theta += gain * (theta_acc - theta)
        out[i] = (math.degrees(phi), math.degrees(theta), math.degrees(psi), 1.0 if trusted else 0.0)
    note = "initial tilt from a stationary lead-in" if stationary_init else \
           "initial tilt taken from a MOVING start (first roll/pitch values unreliable)"
    return out, note


def process_session(df: pd.DataFrame, meta: dict, cfg: Optional[ProcessingConfig] = None) -> Timeline:
    """Raw session rows -> processed, uniformly sampled, ski-frame Timeline."""
    cfg = cfg or ProcessingConfig()
    warnings = []
    chans = ["ax_g", "ay_g", "az_g", "gx_dps", "gy_dps", "gz_dps"]
    good = df[chans].notna().all(axis=1).to_numpy()
    if good.sum() < 50:
        raise RecordingError("Fewer than 50 rows have valid accelerometer+gyro data.")
    t_all = df["t_ms"].to_numpy(float) / 1000.0
    t_v = t_all[good]
    start = (meta or {}).get("start", {}) or {}
    nominal = float(start.get("rate_hz", 0)) or (1.0 / float(np.median(np.diff(t_v))))
    fs = float(cfg.grid_hz or nominal)

    t_grid = np.arange(t_v[0], t_v[-1], 1.0 / fs)
    # mask grid points whose neighbouring valid samples are further apart than max_gap_s
    idx = np.clip(np.searchsorted(t_v, t_grid), 1, len(t_v) - 1)
    gap = t_v[idx] - t_v[idx - 1]
    valid = gap <= cfg.max_gap_s
    n_bridged = int(np.sum((gap > 1.5 / nominal) & valid))

    def interp(col):
        return np.interp(t_grid, t_v, df[col].to_numpy(float)[good])

    acc_s = np.column_stack([interp("ax_g"), interp("ay_g"), interp("az_g")])
    gyr_s = np.column_stack([interp("gx_dps"), interp("gy_dps"), interp("gz_dps")])
    temp = np.full(len(t_grid), np.nan)
    if "temp_c" in df and df["temp_c"].notna().any():
        tv = df["temp_c"].to_numpy(float)
        ok = np.isfinite(tv)
        temp = np.interp(t_grid, t_all[ok], tv[ok])

    # gyro bias (in SENSOR axes) -> subtract -> rotate into SKI axes
    bias, bias_src, notes = estimate_gyro_bias(df, (meta or {}).get("cal", {}), cfg.bias_source,
                                               cfg.leadin_s, nominal)
    warnings += notes
    R = cfg.R()
    if abs(np.linalg.det(R) - 1.0) > 1e-3 or not np.allclose(R @ R.T, np.eye(3), atol=1e-3):
        warnings.append("Mounting matrix is not a proper rotation (orthonormal, det=+1); results are suspect.")
    gyr_ski = (gyr_s - bias) @ R.T
    acc_ski = acc_s @ R.T

    def lp(x, fc=None):
        return lowpass_zero_phase(x, fs, cfg.lowpass_hz if fc is None else fc, cfg.lowpass_order)

    rate_f = np.column_stack([lp(gyr_ski[:, i]) for i in range(3)])
    acc_f = np.column_stack([lp(acc_ski[:, i]) for i in range(3)])

    # angular acceleration = derivative of the filtered rate (Savitzky-Golay, noise-aware)
    win = int(round(cfg.alpha_window_s * fs))
    win = max(win | 1, 5)                                    # odd, >= 5
    alpha = np.full_like(rate_f, np.nan)
    if len(t_grid) > win:
        for i in range(3):
            alpha[:, i] = signal.savgol_filter(rate_f[:, i], win, 3, deriv=1, delta=1.0 / fs)

    # orientation estimate (uses a gentler 4 Hz accel low-pass for the tilt reference)
    acc_tilt = np.column_stack([lp(acc_ski[:, i], fc=min(4.0, 0.45 * fs)) for i in range(3)])
    orient, orient_note = estimate_orientation(t_grid - t_grid[0], rate_f, acc_tilt,
                                               cfg.orient_tau_s, cfg.orient_gate_g)
    warnings.append("Orientation: " + orient_note + ".")

    out = pd.DataFrame({"t_s": t_grid})       # seconds since session START
    out["valid"] = valid
    for i, ax in enumerate(AXES):
        out[f"{ax}_rate_dps"] = rate_f[:, i]
        out[f"{ax}_rate_raw_dps"] = gyr_ski[:, i]
        out[f"{ax}_acc_dps2"] = alpha[:, i]
    for i, ax in enumerate(ACC_AXES):
        out[f"a_{ax}_g"] = acc_f[:, i]
        out[f"a_{ax}_raw_g"] = acc_ski[:, i]
    out["omega_mag_dps"] = np.linalg.norm(rate_f, axis=1)
    out["a_mag_g"] = np.linalg.norm(acc_f, axis=1)
    out["a_mag_raw_g"] = np.linalg.norm(acc_ski, axis=1)
    out["roll_deg"], out["pitch_deg"], out["yaw_rel_deg"], out["tilt_acc_trusted"] = orient.T
    out["temp_c"] = temp
    # blank out stretches where data were missing for longer than max_gap_s
    data_cols = [c for c in out.columns if c not in ("t_s", "valid")]
    out.loc[~out["valid"], data_cols] = np.nan

    info = {
        "fs_hz": fs, "nominal_rate_hz": nominal,
        "gyro_bias_sensor_dps": bias.tolist(), "gyro_bias_source": bias_src,
        "lowpass_hz": cfg.lowpass_hz, "lowpass_order": cfg.lowpass_order,
        "n_grid": int(len(t_grid)), "n_bridged_points": n_bridged,
        "n_masked_points": int((~valid).sum()),
        "orientation_note": orient_note,
    }
    if (~valid).any():
        warnings.append(f"{int((~valid).sum())} grid points lie in data gaps longer than "
                        f"{cfg.max_gap_s*1000:.0f} ms and were left blank (not interpolated).")
    return Timeline(df=out, fs=fs, cfg=cfg, info=info, warnings=warnings)


# --------------------------------------------------------------------------
# 4. Turn (event) detection
# --------------------------------------------------------------------------
@dataclass
class DetectionParams:
    channel: str = "yaw"          # yaw | roll | pitch | magnitude
    start_dps: float = 40.0       # an event must reach at least this rate ...
    end_dps: float = 20.0         # ... and its boundaries are where the rate crosses THIS
    min_peak_dps: float = 100.0   # reject events whose peak rate is lower
    min_duration_s: float = 0.4
    max_duration_s: float = 6.0
    merge_gap_s: float = 0.25     # same-direction events closer than this are merged
    min_net_deg: float = 45.0     # reject events that rotate the ski less than this


def detection_signal(tl: Timeline, channel: str) -> np.ndarray:
    d = tl.df
    if channel == "magnitude":
        s = d["omega_mag_dps"].to_numpy()
    else:
        s = d[f"{channel}_rate_dps"].to_numpy()
    s = np.where(np.isfinite(s), s, 0.0)
    fc = tl.cfg.detect_smooth_hz
    return lowpass_zero_phase(s, tl.fs, fc, 2) if fc and fc < 0.45 * tl.fs else s


DIRECTION_LABELS = {
    "yaw": {1: "left", -1: "right"},                  # +yaw = nose turns left
    "roll": {1: "right_edge_down", -1: "left_edge_down"},
    "pitch": {1: "nose_down", -1: "nose_up"},
    "magnitude": {0: "n/a"},
}


def detect_turns(tl: Timeline, p: DetectionParams) -> pd.DataFrame:
    """Hysteresis threshold detector. Returns the event list (boundaries only).

    Method (transparent on purpose):
      1. Take the chosen rate channel, smoothed a bit more (detect_smooth_hz).
      2. Separately for positive and negative rotation, mark every stretch where
         the rate stays above end_dps.
      3. Keep a stretch only if it reaches start_dps somewhere inside it.
      4. Merge same-direction stretches closer than merge_gap_s.
      5. Reject by duration, peak rate, and total rotation.
    The result is "a period of fast rotation about this axis" - NOT proof of a
    particular phase of a waterski turn (validate against video).
    """
    t = tl.df["t_s"].to_numpy()
    valid = tl.df["valid"].to_numpy() & np.isfinite(tl.df["yaw_rate_dps"].to_numpy())
    sig = detection_signal(tl, p.channel)
    sig = np.where(valid, sig, 0.0)
    pools = [(0, np.abs(sig))] if p.channel == "magnitude" else \
            [(+1, np.clip(sig, 0, None)), (-1, np.clip(-sig, 0, None))]
    rows = []
    for sign, s in pools:
        runs = [r for r in _runs(s >= p.end_dps) if s[r[0]:r[1] + 1].max() >= p.start_dps]
        merged = []
        for r in runs:
            if merged and (t[r[0]] - t[merged[-1][1]]) <= p.merge_gap_s:
                merged[-1] = (merged[-1][0], r[1])
            else:
                merged.append(r)
        for i0, i1 in merged:
            seg_s = s[i0:i1 + 1]
            dur = t[i1] - t[i0]
            net = float(_trapz(sig[i0:i1 + 1], t[i0:i1 + 1]))   # total rotation inside the window [deg]
            if dur < p.min_duration_s or dur > p.max_duration_s:
                continue
            if seg_s.max() < p.min_peak_dps or abs(net) < p.min_net_deg:
                continue
            rows.append({"t_start_s": float(t[i0]), "t_end_s": float(t[i1]), "sign": sign,
                         "direction": DIRECTION_LABELS[p.channel].get(sign, "n/a")})
    ev = pd.DataFrame(rows, columns=["t_start_s", "t_end_s", "sign", "direction"])
    ev = ev.sort_values("t_start_s").reset_index(drop=True)
    ev.insert(0, "event_id", np.arange(1, len(ev) + 1))
    ev["source"] = "auto"
    return ev


# --------------------------------------------------------------------------
# 5. Event metrics
# --------------------------------------------------------------------------
def _signed_peak(x, t):
    """Signed value at the largest |x|, and its time."""
    i = int(np.nanargmax(np.abs(x)))
    return float(x[i]), float(t[i])


def compute_event_metrics(tl: Timeline, t0: float, t1: float) -> dict:
    d = tl.df
    m = (d["t_s"] >= t0) & (d["t_s"] <= t1) & d["valid"]
    w = d.loc[m]
    out = {"t_start_s": float(t0), "t_end_s": float(t1), "duration_s": float(t1 - t0)}
    if len(w) < 3:
        out["n_samples"] = int(len(w))
        return out
    t = w["t_s"].to_numpy()
    rel = t - t0
    dur = max(t1 - t0, 1e-9)
    out["n_samples"] = int(len(w))
    for ax in AXES:
        r = w[f"{ax}_rate_dps"].to_numpy()
        pk, tpk = _signed_peak(r, rel)
        out[f"peak_{ax}_rate_dps"] = pk
        out[f"t_peak_{ax}_s"] = tpk
        out[f"mean_abs_{ax}_rate_dps"] = float(np.mean(np.abs(r)))
        out[f"net_{ax}_deg"] = float(_trapz(r, t))
        a = w[f"{ax}_acc_dps2"].to_numpy()
        out[f"peak_{ax}_angacc_dps2"] = float(np.nanmax(np.abs(a))) if np.isfinite(a).any() else np.nan
    om = w["omega_mag_dps"].to_numpy()
    i = int(np.argmax(om))
    out["peak_omega_mag_dps"] = float(om[i])
    out["t_peak_omega_mag_s"] = float(rel[i])
    out["mean_omega_mag_dps"] = float(np.mean(om))
    for ax in ACC_AXES:
        pk, _ = _signed_peak(w[f"a_{ax}_g"].to_numpy(), rel)
        out[f"peak_a_{ax}_g"] = pk
    out["peak_a_mag_g"] = float(w["a_mag_g"].max())
    out["peak_a_mag_raw_g"] = float(w["a_mag_raw_g"].max())
    out["peak_yaw_phase"] = out["t_peak_yaw_s"] / dur          # 0 = start, 1 = end
    # descriptive thirds of the DETECTED window (not validated biomechanical phases)
    for name in ("yaw", "roll"):
        r = np.abs(w[f"{name}_rate_dps"].to_numpy())
        for k, part in enumerate(np.array_split(r, 3), start=1):
            out[f"mean_abs_{name}_rate_third{k}_dps"] = float(np.mean(part)) if len(part) else np.nan
    return out


def events_with_metrics(tl: Timeline, events: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for _, e in events.iterrows():
        r = compute_event_metrics(tl, float(e["t_start_s"]), float(e["t_end_s"]))
        r.update({"event_id": int(e["event_id"]), "direction": e.get("direction", "n/a"),
                  "sign": int(e.get("sign", 0)), "source": e.get("source", "auto"),
                  "label": e.get("label", "")})
        rows.append(r)
    df = pd.DataFrame(rows)
    if len(df):
        first = ["event_id", "source", "direction", "label", "t_start_s", "t_end_s", "duration_s"]
        rest = [c for c in df.columns if c not in first and c != "sign"]
        df = df[first + rest + ["sign"]]
    return df


def normalized_profiles(tl: Timeline, events: pd.DataFrame, channel: str = "yaw", n: int = 101):
    """Rate profile of each event on a 0-100 % time axis. Direction-normalised:
    each profile is multiplied by its event sign so that all peaks point up."""
    phase = np.linspace(0, 100, n)
    prof = []
    col = "omega_mag_dps" if channel == "magnitude" else f"{channel}_rate_dps"
    d = tl.df
    for _, e in events.iterrows():
        m = (d["t_s"] >= e["t_start_s"]) & (d["t_s"] <= e["t_end_s"]) & d["valid"]
        w = d.loc[m]
        if len(w) < 5:
            prof.append(np.full(n, np.nan)); continue
        x = (w["t_s"].to_numpy() - e["t_start_s"]) / max(e["t_end_s"] - e["t_start_s"], 1e-9) * 100
        y = w[col].to_numpy() * (e.get("sign", 1) or 1)
        prof.append(np.interp(phase, x, y))
    return phase, (np.vstack(prof) if prof else np.empty((0, n)))


def profile_similarity(profiles: np.ndarray) -> pd.DataFrame:
    """For each event: Pearson r and RMS difference vs the mean of the OTHER events."""
    rows = []
    for i in range(len(profiles)):
        others = np.delete(profiles, i, axis=0)
        if len(others) == 0 or np.isnan(profiles[i]).any():
            rows.append((np.nan, np.nan)); continue
        ref = np.nanmean(others, axis=0)
        r = np.corrcoef(profiles[i], ref)[0, 1] if np.std(ref) > 0 and np.std(profiles[i]) > 0 else np.nan
        rows.append((r, float(np.sqrt(np.nanmean((profiles[i] - ref) ** 2)))))
    return pd.DataFrame(rows, columns=["profile_corr_vs_others", "profile_rms_diff_dps"])


CONSISTENCY_METRICS = [
    "duration_s", "peak_yaw_rate_dps", "peak_roll_rate_dps", "peak_pitch_rate_dps",
    "peak_omega_mag_dps", "net_yaw_deg", "net_roll_deg", "peak_yaw_angacc_dps2",
    "peak_a_mag_g", "peak_yaw_phase",
]


def consistency_summary(metrics: pd.DataFrame, by_direction: bool = True) -> pd.DataFrame:
    """Mean, SD and coefficient of variation (CV = SD/|mean|) of key metrics."""
    if metrics.empty:
        return pd.DataFrame()
    groups = [("all", metrics)]
    if by_direction and "direction" in metrics:
        groups += [(str(k), g) for k, g in metrics.groupby("direction") if len(g) >= 1]
    rows = []
    for gname, g in groups:
        for m in CONSISTENCY_METRICS:
            if m not in g:
                continue
            v = g[m].dropna().to_numpy(float)
            if len(v) == 0:
                continue
            if m.startswith(("peak_", "net_")) and m.endswith(("_dps", "_deg")):
                v = np.abs(v)            # signed rates/angles: compare MAGNITUDES (left and right turns have opposite signs)
            sd = float(np.std(v, ddof=1)) if len(v) > 1 else np.nan
            mean = float(np.mean(v))
            rows.append({"group": gname, "metric": m, "n": len(v), "mean": mean, "sd": sd,
                         "cv_pct": 100 * sd / abs(mean) if (len(v) > 1 and abs(mean) > 1e-9) else np.nan,
                         "min": float(v.min()), "max": float(v.max())})
    return pd.DataFrame(rows)


def filter_sensitivity(df, meta, cfg: ProcessingConfig, events: pd.DataFrame,
                       params: DetectionParams, cutoffs=(5, 8, 10, 15, 20, 30)) -> pd.DataFrame:
    """How the choice of low-pass cutoff changes peak values and event timing."""
    rows = []
    for fc in cutoffs:
        c = copy.deepcopy(cfg)
        c.lowpass_hz = float(fc)
        try:
            tl = process_session(df, meta, c)
        except RecordingError:
            continue
        ev2 = detect_turns(tl, params)
        for _, e in events.iterrows():
            m = compute_event_metrics(tl, e["t_start_s"], e["t_end_s"])
            col = f"peak_{params.channel}_rate_dps" if params.channel != "magnitude" else "peak_omega_mag_dps"
            tcol = f"t_peak_{params.channel}_s" if params.channel != "magnitude" else "t_peak_omega_mag_s"
            # matching re-detected event = largest time overlap
            dur2 = np.nan
            if len(ev2):
                ov = np.minimum(ev2["t_end_s"], e["t_end_s"]) - np.maximum(ev2["t_start_s"], e["t_start_s"])
                if ov.max() > 0:
                    k = int(np.argmax(ov.to_numpy()))
                    dur2 = float(ev2.loc[k, "t_end_s"] - ev2.loc[k, "t_start_s"])
            rows.append({"event_id": int(e["event_id"]), "cutoff_hz": fc,
                         "peak_rate_dps": m.get(col, np.nan), "t_peak_s": m.get(tcol, np.nan),
                         "redetected_duration_s": dur2})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------
# 6. Mounting (sensor axes -> ski axes)
# --------------------------------------------------------------------------
@dataclass
class StationarySegment:
    t0: float
    t1: float
    n: int
    acc_mean: np.ndarray
    gyro_mean: np.ndarray


def find_stationary_segments(df: pd.DataFrame, fs: float, win_s=0.5, min_len_s=1.5,
                             gyro_std_max=1.0, acc_std_max=0.03, acc_mag_tol=0.08,
                             gyro_abs_max=15.0):
    d = df.dropna(subset=["ax_g", "ay_g", "az_g", "gx_dps", "gy_dps", "gz_dps"]).reset_index(drop=True)
    if len(d) < 20:
        return []
    n = max(int(win_s * fs), 5)
    roll = lambda c, f: getattr(d[c].rolling(n, center=True, min_periods=n), f)()
    gstd = np.column_stack([roll(c, "std") for c in ("gx_dps", "gy_dps", "gz_dps")])
    astd = np.column_stack([roll(c, "std") for c in ("ax_g", "ay_g", "az_g")])
    amean = np.column_stack([roll(c, "mean") for c in ("ax_g", "ay_g", "az_g")])
    gmean = np.column_stack([roll(c, "mean") for c in ("gx_dps", "gy_dps", "gz_dps")])
    still = (np.all(gstd < gyro_std_max, axis=1) & np.all(astd < acc_std_max, axis=1)
             & (np.abs(np.linalg.norm(amean, axis=1) - 1) < acc_mag_tol)
             & np.all(np.abs(gmean) < gyro_abs_max, axis=1))
    still = np.where(np.isnan(gstd).any(axis=1) | np.isnan(astd).any(axis=1), False, still)
    t = d["t_ms"].to_numpy() / 1000.0
    segs = []
    for i0, i1 in _runs(still):
        if t[i1] - t[i0] < min_len_s:
            continue
        sl = d.iloc[i0:i1 + 1]
        segs.append(StationarySegment(
            t0=float(t[i0]), t1=float(t[i1]), n=int(len(sl)),
            acc_mean=sl[["ax_g", "ay_g", "az_g"]].mean().to_numpy(),
            gyro_mean=sl[["gx_dps", "gy_dps", "gz_dps"]].mean().to_numpy()))
    return segs


def _unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 0 else v


def _angle_deg(a, b):
    return math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(_unit(a), _unit(b)))))))


@dataclass
class MountCalResult:
    ok: bool
    message: str
    R: Optional[np.ndarray] = None
    details: dict = field(default_factory=dict)


def estimate_mounting_two_pose(df: pd.DataFrame, fs: float) -> MountCalResult:
    """Sensor->ski rotation from a recording that holds the ski
       (1) FLAT on a level surface, then (2) NOSE RAISED by a block (pure pitch).

    Physics: an accelerometer at rest reports the *up* direction (+1 g).
      pose 1 -> up_sensor = ski +Z in sensor coordinates.
      raising the nose adds a +X_ski component to the reading, so
      the part of (pose-2 reading) perpendicular to up_sensor points along ski +X.
      Y = Z x X completes a right-handed set.   R rows = [X; Y; Z]  =>  v_ski = R @ v_sensor.
    Cross-check: the gyros should have rotated about -Y_ski between the poses
      (nose UP is negative rotation about +Y).
    """
    segs = find_stationary_segments(df, fs)
    if len(segs) < 2:
        return MountCalResult(False, f"Found {len(segs)} still segment(s); need at least 2 "
                                     "(flat >=2 s, then nose-up >=2 s). Hold the ski perfectly still in each pose.")
    # group segments by direction of the accelerometer vector (6 degree tolerance)
    groups = []
    for s in segs:
        for g in groups:
            if _angle_deg(g[0].acc_mean, s.acc_mean) < 6.0:
                g.append(s); break
        else:
            groups.append([s])
    flat = groups[0]                                         # first pose in time = flat
    angles = [_angle_deg(flat[0].acc_mean, g[0].acc_mean) for g in groups]
    j = int(np.argmax(angles))
    tilt = angles[j]
    if j == 0 or tilt < 8.0:
        return MountCalResult(False, f"Poses differ by only {tilt:.1f} deg; raise the nose by 15-30 deg "
                                     "(block under the tip) and hold still.", details={"tilt_deg": tilt})
    nose = groups[j]
    up_s = _unit(np.mean([s.acc_mean for s in flat], axis=0))
    g2 = _unit(np.mean([s.acc_mean for s in nose], axis=0))
    perp = g2 - up_s * float(np.dot(g2, up_s))
    if np.linalg.norm(perp) < 1e-3:
        return MountCalResult(False, "Could not separate the poses (accelerometer vectors parallel).")
    x_s = _unit(perp)
    z_s = up_s
    y_s = np.cross(z_s, x_s)
    R = np.vstack([x_s, y_s, z_s])
    details = {"tilt_deg": tilt, "n_flat_segments": len(flat), "n_nose_segments": len(nose),
               "up_in_sensor": z_s.tolist(), "forward_in_sensor": x_s.tolist(),
               "left_in_sensor": y_s.tolist()}
    msgs = []
    if tilt < 12:
        msgs.append(f"Tilt of {tilt:.1f} deg is small; the forward axis is less certain. 15-30 deg is better.")
    if tilt > 50:
        msgs.append(f"Tilt of {tilt:.1f} deg is large; check the ski was only pitched, not rolled.")
    # gyro cross-check on the transition between the last flat segment and first nose-up segment
    try:
        after = [s for s in nose if s.t0 > flat[0].t1]
        before = [s for s in flat if s.t1 < (after[0].t0 if after else 1e9)]
        if before and after:
            s_a, s_b = before[-1], after[0]
            d = df.dropna(subset=["gx_dps", "gy_dps", "gz_dps"])
            tt = d["t_ms"].to_numpy() / 1000.0
            m = (tt >= s_a.t1) & (tt <= s_b.t0)
            if m.sum() > 3:
                g = d.loc[m, ["gx_dps", "gy_dps", "gz_dps"]].to_numpy() - s_a.gyro_mean
                theta = _trapz(g, tt[m], axis=0)               # rotation vector [deg], sensor axes
                if np.linalg.norm(theta) > 5:
                    cosang = float(np.dot(_unit(theta), -y_s))
                    details["rotation_between_poses_deg"] = float(np.linalg.norm(theta))
                    details["gyro_axis_agreement_cos"] = cosang
                    if cosang < 0.8:
                        msgs.append(f"Gyro rotation axis between poses agrees only weakly with the "
                                    f"accelerometer-derived pitch axis (cos={cosang:.2f}). The motion "
                                    "may have included roll/yaw, or an axis sign differs.")
                    else:
                        msgs.append(f"Gyro cross-check passed (cos={cosang:.2f}): rotation between poses "
                                    "was about the ski's lateral axis.")
    except Exception as e:                                     # cross-check is optional
        details["cross_check_error"] = str(e)
    details["flat_acc_mean"] = np.mean([s.acc_mean for s in flat], axis=0).tolist()
    return MountCalResult(True, " ".join(msgs) or "Mounting estimated.", R, details)


def check_mounting(df: pd.DataFrame, R: np.ndarray, fs: float) -> dict:
    """Informational check: is the ski-frame 'vertical' axis ~ +1 g in a still lead-in?"""
    segs = find_stationary_segments(df, fs, min_len_s=1.0)
    if not segs:
        return {"has_stationary": False}
    s = segs[0]
    a = R @ s.acc_mean
    return {"has_stationary": True, "t0": s.t0, "t1": s.t1, "acc_ski_g": a.tolist(),
            "vertical_tilt_deg": _angle_deg(a, np.array([0, 0, 1.0])),
            "ok": bool(_angle_deg(a, np.array([0, 0, 1.0])) < 10.0)}


def rotation_energy_fraction(tl: Timeline, events: pd.DataFrame, axis="yaw") -> float:
    """Share of squared angular rate that lies on `axis` inside detected events."""
    if events.empty:
        return float("nan")
    d = tl.df
    num = den = 0.0
    for _, e in events.iterrows():
        w = d[(d["t_s"] >= e["t_start_s"]) & (d["t_s"] <= e["t_end_s"]) & d["valid"]]
        num += float(np.nansum(w[f"{axis}_rate_dps"] ** 2))
        den += float(np.nansum(w["roll_rate_dps"] ** 2 + w["pitch_rate_dps"] ** 2 + w["yaw_rate_dps"] ** 2))
    return num / den if den > 0 else float("nan")


def load_mounting(path):
    p = Path(path)
    if not p.exists():
        return None, {}
    try:
        j = json.loads(p.read_text())
        return np.array(j["R"], dtype=float), j
    except (OSError, ValueError, KeyError):
        return None, {}


def save_mounting(path, R, details=None, note=""):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    from datetime import datetime
    j = {"R": np.asarray(R).tolist(), "created": datetime.now().isoformat(timespec="seconds"),
         "note": note, "details": details or {},
         "convention": "v_ski = R @ v_sensor; ski X forward, Y left, Z up"}
    p.write_text(json.dumps(j, indent=2, default=float))


def mounting_id(R) -> str:
    return "identity" if R is None or np.allclose(R, np.eye(3)) else \
        "R" + "".join(f"{int(round(x))}" if abs(x - round(x)) < 1e-6 else "x" for x in np.ravel(R))


# --------------------------------------------------------------------------
# 7. Sidecar metadata, summaries, annotations, cross-session statistics
# --------------------------------------------------------------------------
META_FIELDS = ["date", "skier", "rope_length_m", "boat_speed_kph", "conditions", "technique_focus",
               "equipment_setup", "sensor_mount_notes", "notes"]


def meta_path_for(csv_path) -> Path:
    p = Path(csv_path)
    return p.with_suffix(".meta.json")


def load_session_meta(csv_path) -> dict:
    p = meta_path_for(csv_path)
    if p.exists():
        try:
            return json.loads(p.read_text())
        except (OSError, ValueError):
            return {"_error": "metadata file unreadable"}
    return {}


def save_session_meta(csv_path, meta: dict):
    meta_path_for(csv_path).write_text(json.dumps(meta, indent=2, default=str))


def annotations_path(root, csv_path) -> Path:
    return Path(root) / "annotations" / (Path(csv_path).stem + ".events.csv")


def load_annotations(root, csv_path) -> pd.DataFrame:
    p = annotations_path(root, csv_path)
    if p.exists():
        try:
            df = pd.read_csv(p)
            for c in ("start_s", "end_s"):
                df[c] = pd.to_numeric(df[c], errors="coerce")
            return df.dropna(subset=["start_s", "end_s"]).reset_index(drop=True)
        except Exception:
            pass
    return pd.DataFrame({"start_s": pd.Series(dtype=float), "end_s": pd.Series(dtype=float),
                         "label": pd.Series(dtype=str)})


def save_annotations(root, csv_path, df: pd.DataFrame):
    p = annotations_path(root, csv_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(p, index=False)


def manual_events_to_table(ann: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for k, r in enumerate(ann.itertuples(index=False), start=1):
        if r.end_s > r.start_s:
            rows.append({"event_id": k, "t_start_s": float(r.start_s), "t_end_s": float(r.end_s),
                         "sign": 0, "direction": "manual", "source": "manual",
                         "label": getattr(r, "label", "") or ""})
    return pd.DataFrame(rows, columns=["event_id", "t_start_s", "t_end_s", "sign", "direction", "source", "label"])


def sign_manual_events(tl: Timeline, events: pd.DataFrame, channel: str = "yaw") -> pd.DataFrame:
    """Give manual events a sign (direction of net rotation) so profiles can be compared."""
    if events.empty:
        return events
    ev = events.copy()
    for i, e in ev.iterrows():
        w = tl.df[(tl.df["t_s"] >= e["t_start_s"]) & (tl.df["t_s"] <= e["t_end_s"])]
        net = float(np.nansum(w[f"{channel}_rate_dps"])) if channel != "magnitude" else 1.0
        s = 1 if net >= 0 else -1
        ev.loc[i, "sign"] = s
        ev.loc[i, "direction"] = DIRECTION_LABELS.get(channel, {}).get(s, "manual") if channel != "magnitude" else "manual"
    return ev


def _upsert(path: Path, new_rows: pd.DataFrame, key_col: str, key_val) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        try:
            old = pd.read_csv(path)
            old = old[old[key_col] != key_val]
            new_rows = pd.concat([old, new_rows], ignore_index=True, sort=False)
        except Exception:
            pass
    new_rows.to_csv(path, index=False)


def save_analysis_summary(root, csv_path, sid, metrics: pd.DataFrame, quality: QualityReport,
                          meta: dict, cfg: ProcessingConfig, params: DetectionParams,
                          tl: Timeline, mount_id: str) -> None:
    """Append/replace this recording's rows in data/summary/*.csv (reproducible: stores all settings)."""
    root = Path(root)
    fname = Path(csv_path).name
    common = {"file": fname, "session_id": sid, "date": meta.get("date", ""),
              "rope_length_m": meta.get("rope_length_m", ""), "boat_speed_kph": meta.get("boat_speed_kph", ""),
              "skier": meta.get("skier", "")}
    turns = metrics.copy()
    for k, v in reversed(list(common.items())):
        turns.insert(0, k, v)
    _upsert(root / "summary" / "turns_all.csv", turns, "file", fname)

    row = dict(common)
    row.update({
        "conditions": meta.get("conditions", ""), "technique_focus": meta.get("technique_focus", ""),
        "equipment_setup": meta.get("equipment_setup", ""), "notes": meta.get("notes", ""),
        "n_turns": int(len(metrics)),
        "n_left": int((metrics.get("direction") == "left").sum()) if len(metrics) else 0,
        "n_right": int((metrics.get("direction") == "right").sum()) if len(metrics) else 0,
        "duration_s": quality.duration_s, "data_quality": quality.level,
        "detect_channel": params.channel, "start_dps": params.start_dps, "end_dps": params.end_dps,
        "min_peak_dps": params.min_peak_dps, "lowpass_hz": cfg.lowpass_hz,
        "gyro_bias_source": tl.info.get("gyro_bias_source"), "mounting": mount_id,
    })
    for m in ("peak_yaw_rate_dps", "peak_roll_rate_dps", "peak_omega_mag_dps", "duration_s",
              "net_yaw_deg", "peak_a_mag_g", "peak_yaw_angacc_dps2"):
        if m in metrics and len(metrics):
            v = metrics[m].dropna().to_numpy(float)
            if m == "peak_yaw_rate_dps":
                v = np.abs(v)
            row[f"{m}_mean"] = float(np.mean(v)) if len(v) else np.nan
            row[f"{m}_sd"] = float(np.std(v, ddof=1)) if len(v) > 1 else np.nan
    row["turn_duration_s_mean"] = row.pop("duration_s_mean", np.nan)
    row["turn_duration_s_sd"] = row.pop("duration_s_sd", np.nan)
    _upsert(root / "summary" / "session_summary.csv", pd.DataFrame([row]), "file", fname)


def welch_diff_ci(a, b, ci=95):
    """Difference of means (b - a) with a Welch t confidence interval.

    Why not a percentile bootstrap?  With only ~4-8 turns per session the percentile bootstrap
    is too narrow (checked by simulation: a nominal 95% interval covered only ~85-90%).  The
    Welch t interval accounts for the small sample sizes and for unequal spread, and covered
    ~94-97% in the same simulation.  It still assumes the turn-to-turn values are roughly
    bell-shaped and independent - successive turns on one pass are NOT fully independent
    (fatigue, speed changes), so treat the interval as optimistic.
    Returns (difference, low, high) or (nan, nan, nan) when a group has fewer than 2 values.
    """
    from scipy import stats
    a = np.asarray(a, float); b = np.asarray(b, float)
    a = a[np.isfinite(a)]; b = b[np.isfinite(b)]
    if len(a) < 2 or len(b) < 2:
        return np.nan, np.nan, np.nan
    va, vb = a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
    d = float(b.mean() - a.mean())
    if va + vb == 0:
        return d, d, d
    se = math.sqrt(va + vb)
    dof = (va + vb) ** 2 / ((va ** 2 / (len(a) - 1) if va > 0 else 0.0) + (vb ** 2 / (len(b) - 1) if vb > 0 else 0.0))
    t = float(stats.t.ppf(0.5 + ci / 200.0, dof))
    return d, d - t * se, d + t * se


def hedges_g(a, b):
    a = np.asarray(a, float); b = np.asarray(b, float)
    a = a[np.isfinite(a)]; b = b[np.isfinite(b)]
    if len(a) < 2 or len(b) < 2:
        return np.nan
    sp = math.sqrt(((len(a) - 1) * a.var(ddof=1) + (len(b) - 1) * b.var(ddof=1)) / (len(a) + len(b) - 2))
    if sp == 0:
        return np.nan
    j = 1 - 3 / (4 * (len(a) + len(b)) - 9)
    return float(j * (b.mean() - a.mean()) / sp)


# --------------------------------------------------------------------------
# 8. Convenience: one call that does the whole analysis for a file
# --------------------------------------------------------------------------
@dataclass
class AnalysisResult:
    rec: Recording
    df: pd.DataFrame
    sid: int
    notes: list
    quality: QualityReport
    timeline: Timeline
    events: pd.DataFrame
    metrics: pd.DataFrame
    meta_session: dict


def analyze(path, cfg: Optional[ProcessingConfig] = None, params: Optional[DetectionParams] = None,
            session_id: Optional[int] = None, manual_events: Optional[pd.DataFrame] = None,
            rec: Optional[Recording] = None) -> AnalysisResult:
    cfg = cfg or ProcessingConfig()
    params = params or DetectionParams()
    rec = rec or load_recording(path)
    df, sid, notes = select_session(rec, session_id)
    q = quality_report(df, sid, rec)
    meta_s = rec.sessions.get(sid, {})
    tl = process_session(df, meta_s, cfg)
    if manual_events is not None and len(manual_events):
        ev = sign_manual_events(tl, manual_events, params.channel)
    else:
        ev = detect_turns(tl, params)
    met = events_with_metrics(tl, ev)
    return AnalysisResult(rec, df, sid, notes, q, tl, ev, met, meta_s)
