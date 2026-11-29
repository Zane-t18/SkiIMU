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
    from serial.tools import list_ports
except ImportError:  # pragma: no cover
    sys.exit("pyserial is missing:  pip install pyserial")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ski_core import parse_recording_text  # noqa: E402

SPARKFUN_VID = 0x1B4F
RPI_VID = 0x2E8A


def find_port(requested: str | None) -> str:
    if requested:
        return requested
    ports = list(list_ports.comports())
    good = [p for p in ports if p.vid in (SPARKFUN_VID, RPI_VID)]
    if len(good) == 1:
        return good[0].device
    if not good:
        listing = "\n".join(f"  {p.device}  {p.description}" for p in ports) or "  (none)"
        sys.exit("Could not find the RP2040 logger. Is it plugged in (data USB cable) and is the "
                 "Serial Monitor closed?\nPorts seen:\n" + listing + "\nUse --port to choose one.")
    sys.exit("More than one RP2040 board found; choose with --port: " + ", ".join(p.device for p in good))


class Board:
    def __init__(self, port: str):
        self.ser = serial.serial_for_url(port, baudrate=115200, timeout=0.5)
        try:
            self.ser.dtr = True            # tells the board a computer is listening
        except Exception:
            pass
        time.sleep(0.5)
        self.drain(1.0)

    def drain(self, seconds: float):
        end = time.time() + seconds
        while time.time() < end:
            if not self.ser.readline():
                break

    def cmd(self, text: str):
        self.ser.reset_input_buffer()
        self.ser.write((text + "\n").encode("ascii"))
        self.ser.flush()

    def readline(self, timeout: float = 5.0) -> str:
        end = time.time() + timeout
        buf = b""
        while time.time() < end:
            buf += self.ser.readline()
            if buf.endswith(b"\n"):
                return buf.decode("ascii", "replace").strip()
        raise TimeoutError("no answer from the board")

    def wait_for(self, prefix: str, timeout: float = 5.0) -> str:
        end = time.time() + timeout
        while time.time() < end:
            line = self.readline(max(0.1, end - time.time()))
            if line.startswith("# ERROR"):
                raise RuntimeError(line[2:])
            if line.startswith(prefix):
                return line
        raise TimeoutError(f"board did not answer with '{prefix}'")

    def list_runs(self):
        self.cmd("LIST")
        files, end = [], None
        deadline = time.time() + 10
        while time.time() < deadline:
            line = self.readline()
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

    def fetch(self, name: str) -> bytes:
        self.cmd(f"SEND {name}")
        begin = self.wait_for("# FILE_BEGIN")
        size = int(re.search(r"bytes=(\d+)", begin).group(1))
        data = b""
        deadline = time.time() + 30 + size / 50_000
        while len(data) < size and time.time() < deadline:
            data += self.ser.read(size - len(data))
        if len(data) != size:
            raise RuntimeError(f"{name}: got {len(data)} of {size} bytes")
        end = self.wait_for("# FILE_END")
        m = re.search(r"bytes=(\d+) crc32=([0-9A-Fa-f]{8})", end)
        if not m or int(m.group(1)) != size:
            raise RuntimeError(f"{name}: board reported a different size: {end}")
        want = int(m.group(2), 16)
        got = zlib.crc32(data) & 0xFFFFFFFF
        if got != want:
            raise RuntimeError(f"{name}: CRC-32 mismatch (copy damaged in transfer: {got:08X} vs {want:08X})")
        return data

    def delete(self, name: str):
        self.cmd(f"DELETE {name}")
        self.wait_for("# DELETED")


def check_contents(name: str, data: bytes):
    """Returns (ok, summary text, stop-dict)."""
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
    return (not problems), ("; ".join(problems) if problems else summary), stop


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--ports", action="store_true", help="list serial ports and exit")
    ap.add_argument("--list", action="store_true", help="only list the runs on the board")
    ap.add_argument("--delete", action="store_true", help="delete each run from the board after its copy passed every check")
    ap.add_argument("--out", default=str(HERE.parent / "data" / "raw"), help="folder for the copies (default data/raw)")
    a = ap.parse_args(argv)

    if a.ports:
        for p in list_ports.comports():
            print(f"{p.device}  {p.description}  vid={p.vid}")
        return 0

    port = find_port(a.port)
    print(f"Connecting to {port} ...")
    b = Board(port)
    files, end = b.list_runs()
    print(f"{len(files)} run(s) on the board. {end[2:]}")
    for name, size in files:
        print(f"  {name}  {size / 1024:.0f} KB")
    if a.list or not files:
        return 0

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    n_ok = n_fail = 0
    for name, size in files:
        dest = out / f"RP2040_{name}"
        if dest.exists() and dest.stat().st_size == size and not a.delete:
            print(f"{name}: already copied ({dest.name}), skipped")
            continue
        try:
            data = b.fetch(name)
        except Exception as e:  # noqa: BLE001
            print(f"{name}: COPY FAILED - {e}. Left on the board.")
            n_fail += 1
            continue
        ok, info, stop = check_contents(name, data)
        if not ok:
            bad = out / f"RP2040_{name}.FAILED_CHECK.txt"
            bad.write_text(f"Copy of {name} failed the checks: {info}\n", encoding="utf-8")
            print(f"{name}: CHECK FAILED - {info}. Not saved as data, left on the board.")
            n_fail += 1
            continue
        if dest.exists() and dest.read_bytes() != data:
            dest = out / f"RP2040_{name[:-4]}_{datetime.now():%Y%m%d_%H%M%S}.csv"
        tmp = dest.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(dest)
        meta = {"logger": {"source": "rp2040_flash", "board_file": name, "pulled_at": datetime.now().isoformat(timespec="seconds"),
                           "rows": stop.get("samples"), "complete": True, "stop_reason": stop.get("reason"),
                           "checks": "crc32 file, crc8 rows, row count"}}
        dest.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        print(f"{name}: OK -> {dest.name}  ({info})")
        n_ok += 1
        if a.delete:
            try:
                b.delete(name)
                print(f"{name}: deleted from the board")
            except Exception as e:  # noqa: BLE001
                print(f"{name}: could not delete ({e}); the copy is fine")
    print(f"Done: {n_ok} copied, {n_fail} failed.")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
