#!/usr/bin/env python3
"""
serial_logger.py - capture a SkiIMU recording from the Arduino straight into a CSV file.

WHY THIS EXISTS
  The Arduino IDE Serial Monitor can show the data but cannot save it to a file.
  This program listens to the serial port, writes every recording to its own CSV
  file (named by date/time and session number) and keeps your notes next to it.
  Only ONE program can use the serial port at a time: close the Arduino IDE's
  Serial Monitor/Plotter before running this.

USE
  python serial_logger.py                 (auto-finds the Arduino; asks if unsure)
  python serial_logger.py --list          (show serial ports)
  python serial_logger.py --port COM3     (Windows)   |   --port /dev/ttyACM0 (Linux)   |   --port /dev/cu.usbmodem1101 (Mac)

  Then type these commands at the  >  prompt and press Enter:
    calibrate   hold the ski still for 3 s (measures gyro bias)
    start       begin a recording (a new CSV file is created automatically)
    stop        end the recording; you will be asked for optional notes
    status      show the Arduino's status
    notes       (re)enter notes for the last recording
    help | quit

  Scripted/bench use:   python serial_logger.py --calibrate --duration 20
                        (calibrate, record 20 s, stop, save, exit)

WHAT IT SAVES  (default folder ../data/raw/)
  20261025_101500_s0007.csv         the data + '# ' header/status lines (pandas/Excel can open it)
  20261025_101500_s0007.meta.json   date, rope length, speed, notes ... + logger checks
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ski_crc import row_crc_status

try:
    import serial
    from serial.tools import list_ports
except ImportError:                                   # friendlier than a traceback
    sys.exit("pyserial is not installed.  Run:  pip install pyserial")

LOGGER_VERSION = "1.1"
EXPECTED_FIELDS = 16                                  # number of CSV columns the firmware sends
META_FIELDS = [("skier", "Skier"), ("rope_length_m", "Rope length [m]"),
               ("boat_speed_kph", "Boat speed [km/h]"), ("conditions", "Water/weather conditions"),
               ("technique_focus", "Technique focus / what you were trying"),
               ("equipment_setup", "Equipment setup (ski, fin, binding position, ...)"),
               ("sensor_mount_notes", "Sensor mounting notes"), ("notes", "Other notes")]


def candidate_ports():
    out = []
    for p in list_ports.comports():
        text = f"{p.description} {p.manufacturer} {p.hwid}".lower()
        score = 0
        if p.vid == 0x2341 or "arduino" in text:
            score = 3
        elif any(k in text for k in ("ch340", "usb serial", "usbmodem", "ttyacm", "wch", "ftdi")):
            score = 1
        out.append((score, p))
    out.sort(key=lambda x: -x[0])
    return out


def choose_port(requested):
    if requested:
        return requested
    ports = candidate_ports()
    if not ports:
        sys.exit("No serial ports found. Is the Arduino plugged in (data-capable USB cable)?")
    best = [p for s, p in ports if s >= 3]
    if len(best) == 1:
        print(f"Using {best[0].device}  ({best[0].description})")
        return best[0].device
    print("Serial ports:")
    for i, (_, p) in enumerate(ports):
        print(f"  [{i}] {p.device}   {p.description}")
    ans = input("Choose a number (or type the port name): ").strip()
    if ans.isdigit() and int(ans) < len(ports):
        return ports[int(ans)][1].device
    return ans


class Logger:
    def __init__(self, ser, outdir, port, baud, quiet=False):
        self.ser, self.outdir, self.port, self.baud, self.quiet = ser, Path(outdir), port, baud, quiet
        self.outdir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.quit = False
        self.ready = threading.Event()
        self.closed_evt = threading.Event()
        self.imu_ok = None
        self.file = None
        self.path = None
        self.sid = None
        self.rows = 0
        self.bad_lines = 0
        self.crc_failures = 0
        self.has_crc = False
        self.arduino_samples = None
        self.last_rx = time.time()
        self.last_progress = 0.0
        self.warned_silence = False
        self.last_closed = None            # dict describing the most recently closed session
        self.raw_garbage = 0
        self.lines_seen = 0

    # ------------------------------------------------------------ output helpers
    def say(self, text):
        if not self.quiet:
            print("\r" + text + " " * 8)

    # ------------------------------------------------------------ file handling
    def open_session(self, sid, first_line):
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.path = self.outdir / f"{stamp}_s{sid:04d}.csv"
        n = 1
        while self.path.exists():                                   # never overwrite
            self.path = self.outdir / f"{stamp}_s{sid:04d}_{n}.csv"
            n += 1
        self.file = open(self.path, "w", encoding="utf-8", newline="\n")
        self.file.write(first_line + "\n")
        self.sid, self.rows, self.bad_lines, self.arduino_samples = sid, 0, 0, None
        self.crc_failures = 0
        self.has_crc = False
        self.started = datetime.now()
        self.closed_evt.clear()
        self.warned_silence = False
        self.say(f"[logger] recording -> {self.path.name}")

    def close_session(self, complete, reason):
        if self.file is None:
            return
        try:
            self.file.flush()
            self.file.close()
        finally:
            self.file = None
        matches = (self.arduino_samples is None) or (self.arduino_samples == self.rows)
        info = {"file": self.path.name, "session_id": self.sid, "logged_at": self.started.isoformat(timespec="seconds"),
                "rows_received": self.rows, "arduino_reported_samples": self.arduino_samples,
                "row_count_matches_arduino": matches, "bad_lines_skipped": self.bad_lines,
                "crc_failures": self.crc_failures, "row_checksums": self.has_crc,
                "complete": bool(complete), "close_reason": reason, "port": self.port, "baud": self.baud,
                "logger_version": LOGGER_VERSION}
        self.write_meta(info)
        self.last_closed = info
        flag = "OK" if (complete and matches and not self.bad_lines) else "CHECK"
        self.say(f"[logger] saved {self.path.name}: {self.rows} rows ({flag}) - {reason}")
        if not matches:
            self.say(f"[logger] WARNING: Arduino sent {self.arduino_samples} samples but only {self.rows} rows "
                     f"were received intact. Some data was lost (see the analysis data-quality report).")
        if self.bad_lines:
            self.say(f"[logger] WARNING: {self.bad_lines} damaged line(s) were skipped and marked '# BAD_LINE' in the file.")
        self.closed_evt.set()

    def write_meta(self, info):
        meta_path = self.path.with_suffix(".meta.json")
        meta = {}
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text())
            except ValueError:
                pass
        else:                                                     # carry over last answers as defaults
            last = self.outdir.parent / "config" / "last_meta.json"
            if last.exists():
                try:
                    keep = json.loads(last.read_text())
                    meta.update({k: v for k, v in keep.items() if k != "notes"})
                except ValueError:
                    pass
            meta.setdefault("date", datetime.now().strftime("%Y-%m-%d"))
        meta["logger"] = info
        meta_path.write_text(json.dumps(meta, indent=2))

    # ------------------------------------------------------------ line handling
    def handle_line(self, line):
        line = line.strip()
        if not line:
            return
        self.lines_seen += 1
        if any(ord(c) > 126 or (ord(c) < 32 and c != "\t") for c in line):
            self.raw_garbage += 1
        if line.startswith("#"):
            self.on_message(line)
        elif line.startswith("session_id,"):
            self.has_crc = line.rstrip().lower().endswith(",crc")
            if self.file:
                self.file.write(line + "\n")
        else:
            self.on_data(line)

    def on_data(self, line):
        if self.file is None:
            if not self.warned_silence:
                self.say("[logger] data arriving but no session is open (ignored). Did the board start recording on its own?")
                self.warned_silence = True
            return
        parts = line.split(",")
        want = EXPECTED_FIELDS + (1 if self.has_crc else 0)
        if len(parts) != want or not parts[0].isdigit():
            self.bad_lines += 1
            self.file.write("# BAD_LINE " + line + "\n")
            return
        if self.has_crc and not row_crc_status(line):
            self.bad_lines += 1
            self.crc_failures += 1
            self.file.write("# BAD_LINE crc " + line + "\n")
            return
        self.file.write(line + "\n")
        self.rows += 1
        if self.rows % 100 == 0:
            self.file.flush()
        now = time.time()
        if now - self.last_progress > 1.0 and not self.quiet:
            self.last_progress = now
            sys.stdout.write(f"\r[logger] recording... {self.rows} rows   ")
            sys.stdout.flush()

    def on_message(self, line):
        msg = line[1:].strip()
        tag = msg.split(None, 1)[0] if msg else ""
        if tag == "BOOT":
            if self.file:
                self.close_session(False, "Arduino reset/rebooted during recording")
        elif tag == "READY":
            self.imu_ok = "imu=OK" in msg
            self.ready.set()
        elif tag == "SESSION_START":
            kv = dict(t.split("=", 1) for t in msg.split() if "=" in t)
            try:
                sid = int(kv.get("id", "0"))
            except ValueError:
                sid = 0
            if self.file:
                self.close_session(False, "new SESSION_START before previous one ended")
            self.open_session(sid, line)
            return
        elif tag == "SESSION_STOP" and self.file:
            kv = dict(t.split("=", 1) for t in msg.split() if "=" in t)
            try:
                self.arduino_samples = int(kv.get("samples", ""))
            except ValueError:
                self.arduino_samples = None
            self.file.write(line + "\n")
            self.close_session(True, "stopped normally (reason=%s)" % kv.get("reason", "?"))
            return
        if self.file:
            self.file.write(line + "\n")
        if not self.quiet:
            self.say(line)

    def on_disconnect(self, err):
        self.say(f"[logger] SERIAL CONNECTION LOST: {err}")
        if self.file:
            self.close_session(False, "serial connection lost - recording is INCOMPLETE")
        self.quit = True
        self.closed_evt.set()

    # ------------------------------------------------------------ reader thread
    def reader(self):
        buf = b""
        while not self.quit:
            try:
                chunk = self.ser.read(self.ser.in_waiting or 1)
            except (serial.SerialException, OSError) as e:
                self.on_disconnect(e)
                return
            if not chunk:
                if self.file and time.time() - self.last_rx > 3.0 and not self.warned_silence:
                    self.say("[logger] WARNING: no data for 3 s while recording (cable? board reset?)")
                    self.warned_silence = True
                continue
            self.last_rx = time.time()
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                self.handle_line(raw.decode("ascii", errors="replace"))

    def send(self, text):
        try:
            self.ser.write((text + "\n").encode("ascii"))
            self.ser.flush()
        except (serial.SerialException, OSError) as e:
            self.on_disconnect(e)

    def request_stop(self, tries=4, wait=1.5):
        """Ask the Arduino to stop and make SURE the file gets closed and a .meta.json is written.
        A command can be damaged on the USB link (seen on the bench: STOP arrived as garbage and the
        board kept recording), so STOP is re-sent. If it is never confirmed, the file is closed anyway
        and marked INCOMPLETE rather than being left half-written."""
        if self.file is None:
            return
        for attempt in range(tries):
            self.send("STOP")
            if self.closed_evt.wait(wait) or self.file is None:
                return
            self.say(f"[logger] STOP not confirmed yet - sending it again ({attempt + 1}/{tries})")
        if self.file is not None:
            self.close_session(False, "STOP was never confirmed by the Arduino (command probably damaged on the "
                                      "USB link); rows after the requested end may be present")

    # ------------------------------------------------------------ notes
    def prompt_notes(self):
        if self.last_closed is None:
            print("No finished recording to add notes to yet.")
            return
        meta_path = self.outdir / (Path(self.last_closed["file"]).stem + ".meta.json")
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        print(f"\nNotes for {self.last_closed['file']}  (press Enter to keep the value in [brackets])")
        for key, label in META_FIELDS:
            cur = meta.get(key, "")
            val = input(f"  {label} [{cur}]: ").strip()
            if val:
                meta[key] = val
        meta_path.write_text(json.dumps(meta, indent=2))
        last = self.outdir.parent / "config" / "last_meta.json"
        last.parent.mkdir(parents=True, exist_ok=True)
        last.write_text(json.dumps({k: v for k, v in meta.items() if k not in ("logger", "notes")}, indent=2))
        print("Saved notes.")


def interactive(lg: Logger):
    print("\nCommands: calibrate | start | stop | status | notes | help | quit\n")
    while not lg.quit:
        try:
            cmd = input("> ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            cmd = "quit"
        if cmd in ("", ):
            continue
        if cmd in ("quit", "exit", "q"):
            if lg.file:
                print("Recording in progress - stopping it first...")
                lg.request_stop()
            break
        if cmd == "stop":
            lg.request_stop()
            if lg.last_closed:
                try:
                    lg.prompt_notes()
                except (EOFError, KeyboardInterrupt):
                    pass
            else:
                print("(no 'recording ended' message yet - check the board)")
        elif cmd in ("start", "calibrate", "status", "init", "help"):
            if cmd == "help":
                print("calibrate = hold ski still 3 s | start = new recording | stop = end it | "
                      "status | notes | quit")
                lg.send("HELP")
            else:
                lg.send(cmd.upper())
        elif cmd == "notes":
            lg.prompt_notes()
        else:
            print("Unknown command. Type help.")
    return


def scripted(lg: Logger, calibrate: bool, duration: float):
    if calibrate:
        lg.send("CALIBRATE")
        time.sleep(4.5)
    lg.send("START")
    t0 = time.time()
    while time.time() - t0 < duration and not lg.quit:
        time.sleep(0.1)
    lg.request_stop()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Save SkiIMU recordings from the Arduino to CSV files.")
    ap.add_argument("--port", help="serial port (default: auto-detect)")
    ap.add_argument("--baud", type=int, default=250000, help="must match SERIAL_BAUD in the sketch (default 250000)")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "data" / "raw"),
                    help="folder for the CSV files (default ../data/raw)")
    ap.add_argument("--list", action="store_true", help="list serial ports and exit")
    ap.add_argument("--calibrate", action="store_true", help="scripted mode: CALIBRATE first")
    ap.add_argument("--duration", type=float, default=None, help="scripted mode: record this many seconds, then exit")
    ap.add_argument("--quiet", action="store_true", help="less console output")
    a = ap.parse_args(argv)

    if a.list:
        for s, p in candidate_ports():
            print(f"{p.device:<22} {p.description}")
        return 0

    port = choose_port(a.port)
    try:
        ser = serial.serial_for_url(port, baudrate=a.baud, timeout=0.2)
    except (serial.SerialException, OSError, ValueError) as e:
        hint = ""
        if "denied" in str(e).lower() or "permission" in str(e).lower():
            hint = "\n  Linux: add yourself to the 'dialout' group (sudo usermod -aG dialout $USER) and log in again." \
                   "\n  Also make sure the Arduino IDE Serial Monitor/Plotter is CLOSED."
        elif "busy" in str(e).lower() or "access" in str(e).lower():
            hint = "\n  Another program (the Arduino IDE Serial Monitor/Plotter?) is using the port. Close it."
        sys.exit(f"Could not open {port}: {e}{hint}")

    lg = Logger(ser, a.out, port, a.baud, quiet=a.quiet)
    th = threading.Thread(target=lg.reader, daemon=True)
    th.start()
    print(f"Opened {port} at {a.baud} baud. Opening the port resets the Arduino; waiting for it to start...")
    if not lg.ready.wait(12.0):
        msg = "The Arduino did not report '# READY' within 12 s."
        if lg.raw_garbage > 3:
            msg += " Received unreadable characters: the baud rate probably does not match (sketch uses 250000)."
        elif lg.lines_seen == 0:
            msg += " Nothing was received: is the SkiIMU_Logger sketch uploaded? Right port? Data cable?"
        print("WARNING:", msg)
    elif lg.imu_ok is False:
        print("WARNING: the Arduino started, but the IMU was NOT found. Check the wiring, then type  init.")
    try:
        if a.duration is not None:
            scripted(lg, a.calibrate, a.duration)
        else:
            interactive(lg)
    except KeyboardInterrupt:
        lg.request_stop()
    finally:
        if lg.file is not None:                  # never leave a half-written file without its .meta.json
            lg.close_session(False, "logger exited before the recording was closed")
        lg.quit = True
        time.sleep(0.3)
        try:
            ser.close()
        except Exception:
            pass
    print("Goodbye.")
    return 0 if (lg.last_closed is None or lg.last_closed.get("complete")) else 1


if __name__ == "__main__":
    sys.exit(main())
