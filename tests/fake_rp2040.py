"""fake_rp2040.py - a software stand-in for the RP2040 logger's USB serial port (test helper, no hardware).

FakeBoard speaks the same text protocol as the firmware: STATUS, LIST, SEND <file>, DELETE <file>.
It has the same methods pull_runs.py uses on a pyserial port (write, readline, read, reset_input_buffer,
flush, close, timeout). EVERY command line it receives is appended to `.sent`, so a test can prove
that, for example, no DELETE was ever sent.

Default contents: s1001.csv and s1002.csv are good runs, s1003.csv has one data value changed so its
row CRC-8 no longer matches (the board still sends it; the file CRC-32 matches the damaged bytes).
bad_transfer={"s1001.csv"} makes the board report a wrong file CRC-32 for that file (damaged transfer).
"""
from __future__ import annotations

import zlib

from ski_crc import crc8          # python/ is on sys.path (set by test_system.py)


def make_run(sid, n=200, reason="user_stop"):
    lines = [f"# SESSION_START id={sid} fw=2.0 board=rp2040_thingplus rate_hz=100 baud=usb",
             "# START_BY serial",
             "session_id,seq,t_ms,ax_g,ay_g,az_g,gx_dps,gy_dps,gz_dps,mx_uT,my_uT,mz_uT,temp_c,missed,cal,flags,crc"]
    for i in range(n):
        body = (f"{sid},{i},{i * 10.0:.3f},0.0100,0.3000,-0.9200,{(i % 7) - 3.0:.3f},1.000,0.100,"
                f"-39.15,53.40,-25.20,27.6,0,1,0")
        lines.append(f"{body},{crc8(body.encode()):02X}")
    lines.append(f"# SESSION_STOP id={sid} samples={n} missed=0 error_rows=0 duration_ms={(n - 1) * 10} "
                 f"max_work_us=1600 interval_us=10000 reason={reason}")
    return ("\n".join(lines) + "\n").encode("ascii")


def corrupt(data):
    """Change one digit inside a data row but keep its old CRC-8, so that row fails its checksum."""
    t = data.decode().split("\n")
    i = next(k for k, ln in enumerate(t) if ln.startswith("1003,50,"))
    t[i] = t[i].replace(",0.3000,", ",0.3900,", 1)
    return "\n".join(t).encode()


def default_files():
    return {"s1001.csv": make_run(1001), "s1002.csv": make_run(1002, 300, "button"),
            "s1003.csv": corrupt(make_run(1003))}


class FakeBoard:
    def __init__(self, files=None, state="READY", bad_transfer=None):
        self.files = dict(files if files is not None else default_files())
        self.state = state
        self.bad_transfer = set(bad_transfer or ())
        self.timeout = 0.5
        self.sent = []                 # every command line received, in order
        self.closed = False
        self.buf = bytearray(b"# BOOT hello\n")

    def reset_input_buffer(self):
        self.buf.clear()

    def flush(self):
        pass

    def close(self):
        self.closed = True

    def _m(self, s):
        self.buf += ("# " + s + "\n").encode()

    def write(self, b):
        cmd = bytes(b).decode().strip()
        self.sent.append(cmd)
        verb, _, arg = cmd.partition(" ")
        if verb == "STATUS":
            self._m(f"STATUS fw=2.0 board=rp2040_thingplus state={self.state} imu=OK i2c_addr=0x69 rate_hz=100 uptime_s=321")
            self._m("STATUS last_session_id=1003 next_session_id=1004")
            self._m("STATUS cal=NONE (run CALIBRATE)")
            self._m("STATUS battery_v=4.012 battery_pct=88.0")
            self._m("STATUS storage_used_kb=120 storage_total_kb=15000")
        elif verb in ("LIST", "SEND", "DELETE") and self.state == "RECORDING":
            self._m("ERROR not while recording. Send STOP first.")
        elif verb == "LIST":
            for n, d in self.files.items():
                self._m(f"FILE name={n} bytes={len(d)}")
            self._m(f"LIST_END count={len(self.files)} free_kb=14000")
        elif verb == "SEND":
            if arg not in self.files:
                self._m(f"ERROR no such file '{arg}'. Send LIST.")
                return
            d = self.files[arg]
            self._m(f"FILE_BEGIN name={arg} bytes={len(d)}")
            crc = zlib.crc32(d) & 0xFFFFFFFF
            self.buf += d
            if arg in self.bad_transfer:
                crc ^= 1                # the board "reports" another CRC -> damaged transfer
            self._m(f"FILE_END name={arg} bytes={len(d)} crc32={crc:08X}")
        elif verb == "DELETE":
            if arg in self.files:
                del self.files[arg]
                self._m(f"DELETED name={arg}")
            else:
                self._m(f"ERROR no such file '{arg}'")

    def readline(self):
        i = self.buf.find(b"\n")
        if i < 0:
            out = bytes(self.buf)
            self.buf.clear()
            return out
        out = bytes(self.buf[:i + 1])
        del self.buf[:i + 1]
        return out

    def read(self, n):
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out
