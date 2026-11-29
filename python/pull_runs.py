"""
pull_runs.py - copy saved runs from the SkiIMU RP2040 logger to data/raw/ and check them.

    python python/pull_runs.py                 copy new runs, check them, keep them on the board
    python python/pull_runs.py --delete        same, then delete each run from the board AFTER its copy passed
    python python/pull_runs.py --list          only show what is on the board
    python python/pull_runs.py --port COM5     choose the port yourself (--ports lists them)

Checks done on every copy (a copy that fails is NOT saved and NOT deleted from the board):
  1. byte count and CRC-32 of the whole file match what the board sent
  2. every data row passes its CRC-8 checksum (same check as the dashboard)
  3. number of rows == "samples=" in the # SESSION_STOP line

Files are saved as data/raw/RP2040_s1001.csv (+ a small .meta.json saying where it came from).
Close the Arduino Serial Monitor and serial_logger.py first: only one program can use the port.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import zlib
from datetime import datetime
from pathlib import Path

try:
    import serial
    from serial.tools import list_ports as _lp
except ImportError:  # pragma: no cover
    sys.exit("pyserial is missing:  pip install pyserial")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ski_core import parse_recording_text  # noqa: E402

SPARKFUN_VID = 0x1B4F
RPI_VID = 0x2E8A


# ---------------------------------------------------------------------------------------------
# Reusable functions (used by main() below and by the dashboard's Import page).
# "ser" is any serial-like object with write(bytes), readline(), read(n) and a timeout attribute.
# ---------------------------------------------------------------------------------------------
class PortError(RuntimeError):
    """No usable port (none found, or several found). str(e) is the message the CLI prints."""


def list_ports():
    """All serial ports as a list of (device, description, vid)."""
    return [(p.device, p.description, p.vid) for p in _lp.comports()]


def find_port(port: str | None = None) -> str:
    """The port to use: `port` if given, else the single SparkFun/Raspberry Pi board. Raises PortError."""
    if port:
        return port
    ports = list(_lp.comports())
    good = [p for p in ports if p.vid in (SPARKFUN_VID, RPI_VID)]
    if len(good) == 1:
        return good[0].device
    if not good:
        listing = "\n".join(f"  {p.device}  {p.description}" for p in ports) or "  (none)"
        raise PortError("Could not find the RP2040 logger. Is it plugged in (data USB cable) and is the "
                        "Serial Monitor closed?\nPorts seen:\n" + listing + "\nUse --port to choose one.")
    raise PortError("More than one RP2040 board found; choose with --port: " + ", ".join(p.device for p in good))


def _drain(ser, seconds: float):
    end = time.time() + seconds
    while time.time() < end:
        if not ser.readline():
            break


def open_board(port: str):
    """Open the port (115200 baud, DTR on so the board knows a computer listens, 1 s drain)."""
    ser = serial.serial_for_url(port, baudrate=115200, timeout=0.5)
    try:
        ser.dtr = True            # tells the board a computer is listening
    except Exception:
        pass
    try:
        time.sleep(0.5)
        _drain(ser, 1.0)
    except BaseException:
        try:
            ser.close()
        except Exception:
            pass
        raise
    return ser


def _cmd(ser, text: str):
    if hasattr(ser, "reset_input_buffer"):
        ser.reset_input_buffer()
    ser.write((text + "\n").encode("ascii"))
    if hasattr(ser, "flush"):
        ser.flush()


def _readline(ser, timeout: float = 5.0) -> str:
    end = time.time() + timeout
    buf = b""
    while time.time() < end:
        buf += ser.readline()
        if buf.endswith(b"\n"):
            return buf.decode("ascii", "replace").strip()
    raise TimeoutError("no answer from the board")


def _wait_for(ser, prefix: str, timeout: float = 5.0) -> str:
    end = time.time() + timeout
    while time.time() < end:
        line = _readline(ser, max(0.1, end - time.time()))
        if line.startswith("# ERROR"):
            raise RuntimeError(line[2:])
        if line.startswith(prefix):
            return line
    raise TimeoutError(f"board did not answer with '{prefix}'")


def _conv(v: str):
    for f in (int, float):
        try:
            return f(v)
        except ValueError:
            pass
    return v


def board_status(ser) -> dict:
    """Send STATUS and collect the key=value pairs of every '# STATUS' line (fw, state, board, ...).
    Numbers are converted. Key "lines" holds the raw reply lines. Raises RuntimeError on '# ERROR'."""
    _cmd(ser, "STATUS")
    out, lines = {}, []
    deadline = time.time() + 4
    while time.time() < deadline:
        raw = ser.readline()
        if not raw:                       # the board sends no end marker: silence = done
            if lines:
                break
            continue
        line = raw.decode("ascii", "replace").strip()
        if line.startswith("# ERROR"):
            raise RuntimeError(line[2:])
        if line.startswith("# STATUS") or line.startswith("# LIVE"):
            lines.append(line)
            for tok in line.split()[2:]:
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    out.setdefault(k, _conv(v))
    if not lines:
        raise TimeoutError("no answer from the board")
    out["lines"] = lines
    return out


def _list_runs_raw(ser):
    _cmd(ser, "LIST")
    files, end = [], None
    deadline = time.time() + 10
    while time.time() < deadline:
        line = _readline(ser)
        if line.startswith("# ERROR"):
            raise RuntimeError(line[2:])
        m = re.match(r"# FILE name=(\S+) bytes=(\d+)", line)
        if m:
            files.append((m.group(1), int(m.group(2))))
        elif line.startswith("# LIST_END"):
            end = line
            break
    if end is None:
        raise TimeoutError("LIST did not finish")
    return sorted(files), end


def list_runs(ser):
    """The runs on the board as a sorted list of (name, bytes)."""
    return _list_runs_raw(ser)[0]


def fetch_run(ser, name: str) -> bytes:
    """Read one run (SEND, read-only). Byte count and CRC-32 are verified; raises RuntimeError/TimeoutError."""
    _cmd(ser, f"SEND {name}")
    begin = _wait_for(ser, "# FILE_BEGIN")
    size = int(re.search(r"bytes=(\d+)", begin).group(1))
    data = b""
    deadline = time.time() + 30 + size / 50_000
    while len(data) < size and time.time() < deadline:
        data += ser.read(size - len(data))
    if len(data) != size:
        raise RuntimeError(f"{name}: got {len(data)} of {size} bytes")
    end = _wait_for(ser, "# FILE_END")
    m = re.search(r"bytes=(\d+) crc32=([0-9A-Fa-f]{8})", end)
    if not m or int(m.group(1)) != size:
        raise RuntimeError(f"{name}: board reported a different size: {end}")
    want = int(m.group(2), 16)
    got = zlib.crc32(data) & 0xFFFFFFFF
    if got != want:
        raise RuntimeError(f"{name}: CRC-32 mismatch (copy damaged in transfer: {got:08X} vs {want:08X})")
    return data


def delete_run(ser, name: str):
    """Delete one run from the board. Used ONLY by main() with --delete (never by the dashboard)."""
    _cmd(ser, f"DELETE {name}")
    _wait_for(ser, "# DELETED")


def check_contents(data: bytes, name: str = "<run>"):
    """Returns (ok, reason, info). ok needs every row CRC-8 good, a SESSION_STOP line, and
    row count == samples=. reason = the problems (if not ok) or a one-line summary (if ok).
    info = {rows, stop_reason, duration_s, stop (raw SESSION_STOP dict), summary, problems,
            crc8_ok, stop_present, count_ok}."""
    text = data.decode("ascii", "replace")
    rec = parse_recording_text(text, name)
    stops = [s.get("stop") for s in rec.sessions.values()]
    stop = stops[0] if stops else {}
    problems = []
    if rec.n_crc_failed:
        problems.append(f"{rec.n_crc_failed} rows failed their checksum")
    if not stop:
        problems.append("no # SESSION_STOP line")
    elif stop.get("samples") != len(rec.df):
        problems.append(f"{len(rec.df)} rows but SESSION_STOP says samples={stop.get('samples')}")
    summary = (f"{len(rec.df)} rows, missed={stop.get('missed', '?')}, error_rows={stop.get('error_rows', '?')}, "
               f"{stop.get('duration_ms', 0) / 1000:.1f} s, stop reason={stop.get('reason', '?')}")
    dur = stop.get("duration_ms")
    info = {"rows": len(rec.df), "stop_reason": stop.get("reason"),
            "duration_s": (dur / 1000 if isinstance(dur, (int, float)) else None),
            "stop": stop, "summary": summary, "problems": problems,
            "crc8_ok": not rec.n_crc_failed, "stop_present": bool(stop),
            "count_ok": bool(stop) and stop.get("samples") == len(rec.df)}
    return (not problems), ("; ".join(problems) if problems else summary), info


def dest_name(name: str) -> str:
    """File name used in the data folder for a run called `name` on the board."""
    return f"RP2040_{name}"


def already_imported(name: str, nbytes: int, out_dir) -> bool:
    """True if RP2040_<name> exists in out_dir with the same byte size."""
    dest = Path(out_dir) / dest_name(name)
    return dest.exists() and dest.stat().st_size == nbytes


def plan_imports(runs, out_dir):
    """runs = [(name, bytes)]. Returns [{name, bytes, dest, status}] with status "New" or "Already imported"."""
    return [{"name": n, "bytes": size, "dest": dest_name(n),
             "status": "Already imported" if already_imported(n, size, out_dir) else "New"}
            for n, size in runs]


def save_run(name: str, data: bytes, info: dict, out_dir) -> Path:
    """Save a run that passed check_contents (+ .meta.json). Written to .part then renamed; if a different
    file of that name exists the copy gets a timestamp suffix. Returns the CSV path."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    dest = out / dest_name(name)
    stop = info.get("stop", {})
    if dest.exists() and dest.read_bytes() != data:
        dest = out / f"RP2040_{name[:-4]}_{datetime.now():%Y%m%d_%H%M%S}.csv"
    tmp = dest.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(dest)
    meta = {"logger": {"source": "rp2040_flash", "board_file": name, "pulled_at": datetime.now().isoformat(timespec="seconds"),
                       "rows": stop.get("samples"), "complete": True, "stop_reason": stop.get("reason"),
                       "checks": "crc32 file, crc8 rows, row count"}}
    dest.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return dest


def write_failed_check(name: str, reason: str, out_dir) -> Path:
    """Note next to the data that a copy failed its checks (never a CSV)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    bad = out / f"RP2040_{name}.FAILED_CHECK.txt"
    bad.write_text(f"Copy of {name} failed the checks: {reason}\n", encoding="utf-8")
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--ports", action="store_true", help="list serial ports and exit")
    ap.add_argument("--list", action="store_true", help="only list the runs on the board")
    ap.add_argument("--delete", action="store_true", help="delete each run from the board after its copy passed every check")
    ap.add_argument("--out", default=str(HERE.parent / "data" / "raw"), help="folder for the copies (default data/raw)")
    a = ap.parse_args(argv)

    if a.ports:
        for dev, desc, vid in list_ports():
            print(f"{dev}  {desc}  vid={vid}")
        return 0

    try:
        port = find_port(a.port)
    except PortError as e:
        sys.exit(str(e))
    print(f"Connecting to {port} ...")
    ser = open_board(port)
    files, end = _list_runs_raw(ser)
    print(f"{len(files)} run(s) on the board. {end[2:]}")
    for name, size in files:
        print(f"  {name}  {size / 1024:.0f} KB")
    if a.list or not files:
        return 0

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    n_ok = n_fail = 0
    for name, size in files:
        if already_imported(name, size, out) and not a.delete:
            print(f"{name}: already copied ({dest_name(name)}), skipped")
            continue
        try:
            data = fetch_run(ser, name)
        except Exception as e:  # noqa: BLE001
            print(f"{name}: COPY FAILED - {e}. Left on the board.")
            n_fail += 1
            continue
        ok, reason, info = check_contents(data, name)
        if not ok:
            write_failed_check(name, reason, out)
            print(f"{name}: CHECK FAILED - {reason}. Not saved as data, left on the board.")
            n_fail += 1
            continue
        dest = save_run(name, data, info, out)
        print(f"{name}: OK -> {dest.name}  ({reason})")
        n_ok += 1
        if a.delete:
            try:
                delete_run(ser, name)
                print(f"{name}: deleted from the board")
            except Exception as e:  # noqa: BLE001
                print(f"{name}: could not delete ({e}); the copy is fine")
    print(f"Done: {n_ok} copied, {n_fail} failed.")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
