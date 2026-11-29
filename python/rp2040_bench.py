"""
rp2040_bench.py - automatic bench tests for the SkiIMU RP2040 logger (firmware 2.0).

    python python/rp2040_bench.py            all automatic tests (about 3 minutes)
    python python/rp2040_bench.py --quick    skip the 70 s auto-stop test
    python python/rp2040_bench.py --port COM5

Keep the board STILL on the table the whole time. Close the Serial Monitor first.

What it does (numbers refer to docs/RP2040_SETUP.md / the chat test list):
  T1 boot + STATUS          imu=OK, storage mounted, |a| ~ 1 g
  T2 CALIBRATE x3           CAL_OK each time, bias spread
  T3 60 s still run         START, two MARKs, STOP; missed, error_rows, max_work_us
  T4 copy to PC             SEND + CRC-32 + row checksums + row count (same checks as pull_runs.py)
  T5 live vs saved          every row sent live over USB == the row saved in flash
  T6 MARK                   two "# MARK" lines in the saved file
  T7 auto-stop at 70 s      reason=buffer_full, 7000 rows, file saved
Not automatic (need your hands): power loss, unplugging the IMU, re-upload, battery, CAL_FAIL by waving.

Copies of the test runs are saved in data/raw/ as RP2040_sNNNN.csv; they stay on the board too.
A summary is printed at the end and written to data/raw/rp2040_bench_<time>.txt.
"""
from __future__ import annotations

import argparse
import math
import re
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pull_runs  # noqa: E402
from pull_runs import Board, check_contents, find_port  # noqa: E402
from ski_core import parse_recording_text  # noqa: E402

RAW = HERE.parent / "data" / "raw"
results: list[tuple[str, str, str]] = []      # (test, PASS/FAIL/INFO, detail)


def report(test, ok, detail):
    status = ok if isinstance(ok, str) else ("PASS" if ok else "FAIL")
    results.append((test, status, detail))
    print(f"[{status}] {test}: {detail}", flush=True)


def kv(line):
    return dict(re.findall(r"(\w+)=(\S+)", line))


def collect(b: Board, seconds: float, stop_on=None):
    """Read lines for up to `seconds`; returns (messages, data_lines). Stops early when a message
    starting with one of stop_on arrives."""
    msgs, data = [], []
    end = time.time() + seconds
    while time.time() < end:
        raw = b.ser.readline()
        if not raw:
            continue
        line = raw.decode("ascii", "replace").rstrip("\r\n")
        if line.startswith("#"):
            msgs.append(line)
            print("   " + line, flush=True)
            if stop_on and any(line.startswith(s) for s in stop_on):
                break
        elif line:
            data.append(line)
    return msgs, data


def send(b: Board, text):
    b.ser.write((text + "\n").encode("ascii"))
    b.ser.flush()


def t1_status(b):
    b.cmd("STATUS")
    msgs, _ = collect(b, 3.0, stop_on=["# LIVE", "# ERROR live"])
    text = "\n".join(msgs)
    imu_ok = "imu=OK" in text
    m = re.search(r"storage_total_kb=(\d+)", text)
    storage = int(m.group(1)) if m else 0
    prob = re.search(r"problem=(\S+)", text)
    live = re.search(r"LIVE acc_g=([-\d.]+),([-\d.]+),([-\d.]+)", text)
    amag = math.sqrt(sum(float(x) ** 2 for x in live.groups())) if live else float("nan")
    batt = re.search(r"battery_v=([\d.]+) battery_pct=([\d.]+)", text)
    report("T1 boot/STATUS", imu_ok and storage > 10000 and not prob and abs(amag - 1) < 0.1,
           f"imu={'OK' if imu_ok else 'NOT OK'}, storage_total_kb={storage}, |a|={amag:.3f} g"
           + (f", PROBLEM={prob.group(1)}" if prob else "")
           + (f", battery {batt.group(1)} V {batt.group(2)} %" if batt else ", battery not connected/answering"))
    return imu_ok and storage > 10000


def t2_calibrate(b, n=3):
    biases = []
    for i in range(n):
        b.cmd("CALIBRATE")
        msgs, _ = collect(b, 10.0, stop_on=["# CAL_OK", "# CAL_FAIL", "# ERROR"])
        last = msgs[-1] if msgs else ""
        if last.startswith("# CAL_OK"):
            biases.append([float(x) for x in kv(last)["gyro_bias_dps"].split(",")])
        else:
            report(f"T2 calibrate #{i + 1}", False, last or "no answer")
        time.sleep(0.5)
    if biases:
        spread = [max(c) - min(c) for c in zip(*biases)]
        mean = [sum(c) / len(c) for c in zip(*biases)]
        report("T2 CALIBRATE x3", len(biases) == n,
               f"{len(biases)}/{n} CAL_OK; mean bias {', '.join(f'{v:.3f}' for v in mean)} dps; "
               f"spread {', '.join(f'{v:.3f}' for v in spread)} dps (Uno was about -1.12, 0.95, 0.07)")
    return bool(biases)


def record(b, seconds, marks=()):
    """START, optional MARKs at given seconds, STOP after `seconds` (None = wait for auto-stop).
    Returns (stop_kv, saved_name, live_rows, messages)."""
    b.cmd("START")
    t0 = time.time()
    msgs, data = [], []
    pending = sorted(marks)
    limit = (seconds if seconds is not None else 85) + 0.0
    while time.time() - t0 < limit:
        if pending and time.time() - t0 >= pending[0]:
            send(b, "MARK"); pending.pop(0)
        m, d = collect(b, 0.5, stop_on=["# SAVED", "# ERROR"])
        msgs += m; data += d
        if any(x.startswith("# SAVED") or x.startswith("# ERROR") for x in m):
            break
    if seconds is not None and not any(x.startswith("# SAVED") for x in msgs):
        send(b, "STOP")
        m, d = collect(b, 30.0, stop_on=["# SAVED", "# ERROR"])
        msgs += m; data += d
    stop = next((kv(x) for x in msgs if x.startswith("# SESSION_STOP")), {})
    saved = next((kv(x).get("file") for x in msgs if x.startswith("# SAVED")), None)
    live_rows = [x for x in data if x[0].isdigit()]
    return stop, saved, live_rows, msgs


def pull_and_check(b, name, label):
    data = b.fetch(name)
    ok, info, stop = check_contents(name, data)
    dest = RAW / f"RP2040_{name}"
    RAW.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    report(f"{label} copy to PC", ok, f"{name} -> data/raw/{dest.name}: {info}")
    return data.decode("ascii", "replace")


def timing(text):
    rec = parse_recording_text(text, "x")
    dt = rec.df["t_ms"].diff().dropna()
    return f"dt median {dt.median():.3f} ms, min {dt.min():.3f}, max {dt.max():.3f}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--quick", action="store_true", help="skip the 70 s auto-stop test")
    a = ap.parse_args(argv)

    port = find_port(a.port)
    print(f"Connecting to {port} ... keep the board still on the table.", flush=True)
    b = Board(port)

    try:
        if not t1_status(b):
            report("STOPPED", "FAIL", "fix T1 first (IMU cable, or Tools > Flash Size 'FS: 15MB' + re-upload)")
            return finish(1)
        t2_calibrate(b)

        print("\nT3: 60 s still recording (two MARKs at 20 s and 40 s) ...", flush=True)
        stop, name, live, _ = record(b, 60, marks=(20, 40))
        if not name:
            report("T3 60 s run", False, f"not saved; SESSION_STOP={stop}")
            return finish(1)
        missed, err, work = int(stop.get("missed", -1)), int(stop.get("error_rows", -1)), int(stop.get("max_work_us", -1))
        report("T3 60 s run", missed == 0 and err == 0 and 0 <= work < 10000,
               f"samples={stop.get('samples')} missed={missed} error_rows={err} max_work_us={work} "
               f"(Uno v1.1: ~8,000 of 10,000)")
        text = pull_and_check(b, name, "T4")
        report("T3 timing", "INFO", timing(text))
        saved_rows = [x for x in text.splitlines() if x[:1].isdigit()]
        same = live == saved_rows
        diff = next((i for i, (x, y) in enumerate(zip(live, saved_rows)) if x != y), None)
        report("T5 live vs saved", same,
               f"live {len(live)} rows, saved {len(saved_rows)} rows, "
               + ("identical" if same else f"first difference at row {diff}"))
        n_marks = sum(1 for x in text.splitlines() if x.startswith("# MARK"))
        report("T6 MARK", n_marks == 2, f"{n_marks} MARK lines in the saved file (expected 2)")

        if not a.quick:
            print("\nT7: auto-stop - recording until the board stops by itself (~70 s) ...", flush=True)
            stop, name, live, _ = record(b, None)
            ok = stop.get("reason") == "buffer_full" and name is not None
            report("T7 auto-stop", ok, f"reason={stop.get('reason')} samples={stop.get('samples')} "
                                       f"missed={stop.get('missed')} saved={name}")
            if name:
                pull_and_check(b, name, "T7")
        b.cmd("LIST")
        collect(b, 3.0, stop_on=["# LIST_END"])
    except Exception as e:  # noqa: BLE001
        report("ABORTED", "FAIL", f"{type(e).__name__}: {e}")
        return finish(1)
    return finish(0 if all(s != "FAIL" for _, s, _ in results) else 1)


def finish(code):
    lines = [f"SkiIMU RP2040 bench test {datetime.now():%Y-%m-%d %H:%M:%S}"] + \
            [f"[{s}] {t}: {d}" for t, s, d in results]
    print("\n===== SUMMARY =====\n" + "\n".join(lines[1:]), flush=True)
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / f"rp2040_bench_{datetime.now():%Y%m%d_%H%M%S}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
