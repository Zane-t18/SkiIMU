"""
ski_runner.py - lets Claude start SkiIMU bench tests on this PC.

Start it by double-clicking start_runner.bat and leave the window open.
It watches runner/inbox/ for small request files. Each request names ONE job from the fixed
list below; nothing else can be run. Output goes to runner/jobs/<id>.log and a result
summary to runner/jobs/<id>.json. runner/status.json is updated every 2 s so Claude can see
the runner is alive and what it is doing.

Close the window (or Ctrl+C) to stop it.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
INBOX, JOBS = HERE / "inbox", HERE / "jobs"
STATUS = HERE / "status.json"
RAW = ROOT / "data" / "raw"
PY = sys.executable
VERSION = "1.1"


def job_command(req):
    """Turn a request into a fixed command line. Unknown jobs are refused."""
    kind = req.get("job")
    logger = [PY, "-u", str(ROOT / "python" / "serial_logger.py")]
    if kind == "ports":
        return logger + ["--list"]
    if kind == "selftest":
        return [PY, "-u", str(ROOT / "tests" / "test_system.py")]
    if kind == "record":
        dur = float(req.get("duration", 60))
        if not 1 <= dur <= 3600:
            raise ValueError("duration must be 1-3600 s")
        cmd = logger + ["--duration", f"{dur:g}"]
        if req.get("calibrate", True):
            cmd.append("--calibrate")
        return cmd
    if kind == "axis":
        name = Path(str(req.get("file", ""))).name          # file name only, must be in data/raw
        f = RAW / name
        if not (name.endswith(".csv") and f.is_file()):
            raise ValueError(f"no recording named {name!r} in data/raw")
        return [PY, "-u", str(ROOT / "python" / "axis_check.py"), str(f)]
    if kind == "rp2040_bench":                               # automatic RP2040 bench tests
        cmd = [PY, "-u", str(ROOT / "python" / "rp2040_bench.py")]
        if req.get("quick"):
            cmd.append("--quick")
        return cmd
    if kind == "pull":                                       # copy runs off the RP2040 (never deletes)
        return [PY, "-u", str(ROOT / "python" / "pull_runs.py")]
    raise ValueError(f"unknown job {kind!r}")


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    for _ in range(5):                    # OneDrive can briefly lock files
        try:
            tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
            os.replace(tmp, path)
            return
        except OSError:
            time.sleep(0.2)


def now():
    return datetime.now().isoformat(timespec="seconds")


def main():
    INBOX.mkdir(exist_ok=True)
    JOBS.mkdir(exist_ok=True)
    print(f"SkiIMU runner {VERSION} - watching {INBOX}")
    print("Leave this window open. Close it to stop.  (Close the Arduino Serial Monitor first.)\n")
    current, proc, logf, started, beat = None, None, None, 0.0, 0.0
    while True:
        t = time.time()
        # finished job?
        if proc is not None and proc.poll() is not None:
            logf.close()
            new = sorted(p.name for p in RAW.glob("*.csv") if p.stat().st_mtime >= started - 2)
            res = dict(current, finished=now(), exit_code=proc.returncode, new_recordings=new,
                       cancelled=current.get("cancelled", False))
            write_json(JOBS / f"{current['id']}.json", res)
            print(f"[{now()}] done   {current['id']}  exit={proc.returncode}  new files: {new or 'none'}")
            current, proc = None, None
        # new requests
        for rf in sorted(INBOX.glob("*.json")):
            try:
                req = json.loads(rf.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue                                   # still being written
            if proc is not None and req.get("job") != "cancel":
                continue                                   # busy: leave it queued
            try:
                rf.unlink()
            except OSError:
                continue
            rid = str(req.get("id") or rf.stem)
            if req.get("job") == "cancel":
                if proc is not None:
                    current["cancelled"] = True
                    proc.terminate()
                    print(f"[{now()}] cancel {current['id']}")
                continue
            try:
                cmd = job_command(req)
            except (ValueError, TypeError) as e:
                write_json(JOBS / f"{rid}.json", dict(req, id=rid, refused=str(e), finished=now()))
                print(f"[{now()}] refused {rid}: {e}")
                continue
            current = dict(req, id=rid, started=now(), command=" ".join(cmd[1:]))
            logf = open(JOBS / f"{rid}.log", "w", encoding="utf-8", errors="replace")
            started = time.time()
            proc = subprocess.Popen(cmd, cwd=ROOT, stdout=logf, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL)
            print(f"[{now()}] start  {rid}: {current['command']}")
            break
        if t - beat > 2:
            write_json(STATUS, {"runner_version": VERSION, "alive_at": now(), "unix": t,
                                "busy": current is not None, "current": current})
            beat = t
        time.sleep(0.3)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Runner stopped.")
