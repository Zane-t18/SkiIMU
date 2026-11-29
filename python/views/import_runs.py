"""Import page: copy saved runs from the RP2040 logger into My data (read-only on the logger).

The page only READS from the logger (STATUS, LIST, SEND). It never deletes anything on it: this
file must never import or call any delete function of pull_runs. The port is opened and closed inside one script
run (never kept open across reruns); everything read is kept in session_state until you import.

session_state keys used here: imp_scan (result of the last Connect), imp_saved (cards of the last
import), imp_gen (counter that resets the table), plus the shared keys of ui_common.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

import pandas as pd
import streamlit as st

import pull_runs as pr
from ui_common import (T, data_root, fmt_time, is_demo, number_tiles, present, present_caption,
                       quality_list, status_chip, synthetic_badge)

synthetic_badge()
st.title("Import")
st.warning("[SIMULATED] Import has only been tested against a simulated logger, not yet with the real RP2040.")
present_caption("Import copies the runs saved on the ski logger onto this computer and checks every copy. "
                "It never deletes anything from the logger.")


# ------------------------------------------------------------------ helpers
def _out_dir() -> Path:
    """Where copies go: the raw folder of the My data folder (the same place pull_runs.py writes)."""
    return data_root() / "raw"


def _explain(e: Exception) -> str:
    """Plain-English text for a failure while talking to the logger."""
    text = f"{type(e).__name__}: {e}"
    low = text.lower()
    if "not while recording" in low:
        return "Stop the recording on the logger first, then press Connect again."
    if isinstance(e, PermissionError) or "access is denied" in low or "permissionerror" in low \
            or e.__class__.__name__ == "SerialException":
        return "Port busy: close the Arduino IDE Serial Monitor (and serial_logger.py) and try again."
    if isinstance(e, TimeoutError):
        return "The logger did not answer. Check the data USB cable and that the logger is switched on."
    return f"Could not talk to the logger. {text}"


def _local_info(out: Path, name: str) -> dict:
    """rows / stop reason / length of a run already saved here (from its .meta.json and CSV tail)."""
    dest = out / pr.dest_name(name)
    info = {"rows": None, "stop_reason": None, "duration_s": None}
    try:
        meta = json.loads(dest.with_suffix(".meta.json").read_text(encoding="utf-8")).get("logger", {})
        info["rows"], info["stop_reason"] = meta.get("rows"), meta.get("stop_reason")
    except (OSError, ValueError):
        pass
    try:
        with open(dest, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 600))
            tail = f.read().decode("ascii", "replace")
        m = re.search(r"duration_ms=(\d+)", tail)
        if m:
            info["duration_s"] = int(m.group(1)) / 1000
        if info["rows"] is None and (m2 := re.search(r"samples=(\d+)", tail)):
            info["rows"] = int(m2.group(1))
    except OSError:
        pass
    return info


def _scan(port: str, out: Path) -> dict:
    """Open the port, STATUS, LIST, read every NEW run into memory, close the port. Read-only."""
    ser = pr.open_board(port)
    try:
        status = pr.board_status(ser)
        if str(status.get("state", "")).upper() == "RECORDING":
            raise RuntimeError("ERROR not while recording. Send STOP first.")
        runs = pr.list_runs(ser)
        plan = pr.plan_imports(runs, out)
        rows = []
        bar = st.progress(0.0, text="Reading runs from the logger ...")
        for i, p in enumerate(plan):
            bar.progress(i / max(len(plan), 1), text=f"Reading {p['name']} ({i + 1} of {len(plan)}) ...")
            r = {**p, "data": None, "info": None, "failed": None, "reason": "",
                 "rows": None, "duration_s": None, "stop_reason": None}
            if p["status"] == "Already imported":
                r.update(_local_info(out, p["name"]))
            else:
                try:
                    data = pr.fetch_run(ser, p["name"])
                except Exception as e:  # noqa: BLE001
                    r.update(status="Failed check", failed="transfer", reason=str(e))
                else:
                    ok, reason, info = pr.check_contents(data, p["name"])
                    r.update(data=data, info=info, rows=info["rows"], duration_s=info["duration_s"],
                             stop_reason=info["stop_reason"])
                    if not ok:
                        r.update(status="Failed check", failed="check", reason=reason)
            rows.append(r)
        bar.progress(1.0, text="Done reading.")
        return {"port": port, "status": status, "runs": rows, "out": str(out)}
    finally:
        try:
            ser.close()
        except Exception:  # noqa: BLE001
            pass


def _steps(step: int, scan: dict | None):
    fw = f"firmware {scan['status'].get('fw', '?')} · {scan['port']}" if scan else "not connected yet"
    items = [("1", "Logger connected", fw), ("2", "Choose runs", "tick the runs to copy"),
             ("3", "Check & save", "every copy is verified")]
    cells = []
    for i, (n, title, sub) in enumerate(items, start=1):
        cur, done = i == step, i < step
        border = T["left"] if cur else (T["ok"] if done else T["border"])
        bg = T["left_band"] if cur else T["surface"]
        mark = "✓" if done else n
        cells.append(
            f'<div style="flex:1 1 180px;border:2px solid {border};background:{bg};border-radius:10px;padding:8px 12px">'
            f'<div style="font-weight:700;color:{T["text"]}">{mark} &nbsp;{html.escape(title)}</div>'
            f'<div style="color:{T["text2"]};font-size:0.85rem">{html.escape(sub)}</div></div>')
    st.markdown('<div style="display:flex;gap:8px;flex-wrap:wrap;margin:8px 0 14px">' + "".join(cells) + "</div>",
                unsafe_allow_html=True)


# ------------------------------------------------------------------ state
ss = st.session_state
scan = ss.get("imp_scan")
saved = ss.get("imp_saved")
out = _out_dir()
step = 3 if saved else (2 if scan else 1)
_steps(step, scan)
present_caption("Step 1 connects to the logger, step 2 lets you pick runs, step 3 saves them and shows the checks.")

# ------------------------------------------------------------------ step 1: connect
if is_demo():
    st.info("Demo · SYNTHETIC is selected. Importing writes real files into **My data**, so it is switched "
            "off here: choose **My data** in the sidebar to import.")

# No port scan on page load: detection and its error messages only happen after Connect is pressed.
port_msg = ss.get("imp_port_msg")          # (kind, text) from the last failed detection
pick_port = None
if not scan and not port_msg and not is_demo():
    st.caption("Plug in the logger with a data USB cable, then press Connect and read runs.")
if port_msg:
    if port_msg[0] == "pick":
        st.warning(port_msg[1])
        labels = {f"{d} — {desc}": d for d, desc, _ in ss.get("imp_ports", [])}
        if labels:
            pick_port = labels[st.selectbox("Serial port", list(labels))]
    else:
        st.error(port_msg[1])

if st.button("Connect and read runs" if not scan else "Connect again", type="secondary" if scan else "primary",
             disabled=is_demo()):
    ss.pop("imp_saved", None)
    port = pick_port
    if port is None:
        try:
            port = pr.find_port()
            ss.pop("imp_port_msg", None)
        except pr.PortError as e:
            ports = pr.list_ports()
            if ports:
                ss["imp_ports"] = ports
                ss["imp_port_msg"] = ("pick", "Could not tell which port is the logger. Pick it from the list "
                                      "(on Windows it is usually a COM port), then press Connect again. "
                                      + str(e).split("\n")[0])
            else:
                ss["imp_port_msg"] = ("none", "No logger found: no serial ports at all. Plug the logger in with a "
                                      "data USB cable, close the Arduino IDE Serial Monitor, then press Connect again.")
            st.rerun()
    ss["imp_gen"] = ss.get("imp_gen", 0) + 1
    try:
        with st.spinner(f"Opening {port} ..."):
            ss["imp_scan"] = _scan(port, out)
        ss.pop("imp_port_msg", None)
    except Exception as e:  # noqa: BLE001
        ss.pop("imp_scan", None)
        st.error(_explain(e))
        with st.expander("Technical detail"):
            st.code(f"{type(e).__name__}: {e}")
    st.rerun() if ss.get("imp_scan") else None

# ------------------------------------------------------------------ step 2: choose runs
scan = ss.get("imp_scan")
saved = ss.get("imp_saved")
if scan:
    runs = scan["runs"]
    stt = scan["status"]
    n_new = sum(r["status"] == "New" for r in runs)
    n_old = sum(r["status"] == "Already imported" for r in runs)
    n_bad = sum(r["status"] == "Failed check" for r in runs)
    number_tiles([
        ("Runs on the logger", f"{len(runs)}", f"state {stt.get('state', '?')}", "How many runs are saved in the logger's memory."),
        ("New", f"{n_new}", None, "Runs not yet copied to this computer."),
        ("Already imported", f"{n_old}", None, "Runs with a copy of the same size in My data."),
        ("Failed check", f"{n_bad}", None, "Copies that did not pass the checks; they are not saved as data."),
    ])
    if not runs:
        st.info("The logger has no saved runs. Record one (button on the logger), stop it, then connect again.")
    else:
        st.subheader("Choose runs")
        present_caption("Tick the runs to copy. Runs you already have are unticked; broken copies cannot be ticked.")
        df = pd.DataFrame({
            "Import": [r["status"] == "New" for r in runs],
            "Run": [r["name"] for r in runs],
            "Length (s)": [None if r["duration_s"] is None else float(r["duration_s"]) for r in runs],
            "Rows": [r["rows"] for r in runs],
            "Stopped by": [r["stop_reason"] or "—" for r in runs],
            "Status": [r["status"] for r in runs],
        })
        edited = st.data_editor(
            df, key=f"imp_editor_{ss.get('imp_gen', 0)}", hide_index=True, width="stretch",
            disabled=["Run", "Length (s)", "Rows", "Stopped by", "Status"],
            column_config={"Import": st.column_config.CheckboxColumn("Import", help="Tick to copy this run"),
                           "Length (s)": st.column_config.NumberColumn(format="%.2f"),
                           "Rows": st.column_config.NumberColumn(format="localized")})
        ticked = [runs[i] for i in range(len(runs)) if bool(edited["Import"].iloc[i])]
        todo = [r for r in ticked if r["status"] == "New"]
        if any(r["status"] != "New" for r in ticked):
            st.caption("Runs that are already imported or failed are never (re)copied from here; they are ignored.")
        for r in runs:
            if r["status"] == "Failed check":
                st.markdown(f'<div style="border-left:4px solid {T["bad"]};background:#FDECEA;color:{T["bad"]};'
                            f'padding:6px 10px;border-radius:6px;margin:4px 0"><b>{html.escape(r["name"])}</b> failed: '
                            f'{html.escape(r["reason"])}. Not importable; it stays on the logger.</div>',
                            unsafe_allow_html=True)

        # ------------------------------------------------------------ step 3: check & save
        n = len(todo)
        if st.button(f"Import {n} run{'s' if n != 1 else ''}", type="primary", disabled=(n == 0 or is_demo())):
            cards = []
            bar = st.progress(0.0, text="Saving ...")
            for i, r in enumerate(todo):
                bar.progress(i / n, text=f"Checking and saving {r['name']} ...")
                dest = pr.save_run(r["name"], r["data"], r["info"], out)
                r["status"] = "Already imported"
                cards.append({"name": r["name"], "ok": True, "saved": dest.name, "info": r["info"]})
            for r in runs:
                if r["failed"] == "check" and r["name"] not in {c["name"] for c in cards}:
                    note = pr.write_failed_check(r["name"], r["reason"], out)
                    cards.append({"name": r["name"], "ok": False, "reason": r["reason"], "note": note.name,
                                  "info": r["info"]})
                elif r["failed"] == "transfer":
                    cards.append({"name": r["name"], "ok": False, "reason": r["reason"], "note": None, "info": None})
            bar.progress(1.0, text="Done.")
            ss["imp_saved"] = cards
            st.rerun()
else:
    present_caption("Nothing read yet: press Connect.")

# ------------------------------------------------------------------ results
if saved and not is_demo():       # the result card describes real files in My data; hide it in demo mode
    st.subheader("Result")
    present_caption("Each saved run passed three checks: the file arrived intact, every row's checksum is right, "
                    "and the row count matches the logger's own count.")
    for c in saved:
        with st.container(border=True):
            if c["ok"]:
                i = c["info"]
                status_chip("OK", f"{c['name']} saved")
                quality_list([
                    ("OK", "File CRC-32 ✓", "the copy is byte-for-byte what the logger sent"),
                    ("OK", "Row CRC-8 ✓", "every data row passed its checksum"),
                    ("OK", "Row count ✓", f"{i['rows']:,} rows, as the logger reported"),
                ])
                st.caption(f"Saved as `{c['saved']}` + `.meta.json` in `{out}` · length {fmt_time(i['duration_s'])} s · "
                           f"stopped by {i['stop_reason'] or '—'}.")
            else:
                status_chip("BAD", f"{c['name']} failed")
                i = c["info"]
                items = [("BAD", "Check failed", c["reason"])]
                if i:
                    items = [("OK" if i["crc8_ok"] else "BAD", "Row CRC-8", "all rows passed" if i["crc8_ok"] else "some rows failed their checksum"),
                             ("OK" if i["count_ok"] else "BAD", "Row count", "matches" if i["count_ok"] else "does not match the logger's count")]
                else:
                    items = [("BAD", "File CRC-32 / transfer", c["reason"])]
                quality_list(items)
                st.caption("Not saved as data. It is still on the logger." +
                           (f" A note was written: `{c['note']}`." if c.get("note") else ""))
    ok_names = [c["saved"] for c in saved if c["ok"]]
    if ok_names:
        newest = sorted(ok_names)[-1]
        def _go_newest(name=newest):
            # callbacks run before any widget is drawn, so the sidebar switch may be set here
            st.session_state["source"] = "mine"
            st.session_state["selected_recording"] = name
            st.session_state.pop("uploaded_csv", None)
            st.session_state["_imp_go"] = True

        st.button(f"Analyze the newest run ({newest})", type="primary", on_click=_go_newest)
        if ss.pop("_imp_go", False):
            st.switch_page("views/analyze.py")

# ------------------------------------------------------------------ other ways
with st.expander("Other ways to add data", expanded=False):
    st.markdown("Uno bench recordings come from `serial_logger.py`. A dropped CSV is analysed once and is "
                "**not saved**.")
    up = st.file_uploader("Drop a CSV here", type=["csv", "txt"])
    if up is not None:
        text = up.getvalue().decode("utf-8", errors="replace")
        st.session_state["uploaded_csv"] = (up.name, text)
    cur = st.session_state.get("uploaded_csv")
    if cur is not None:
        st.success(f"Ready: {cur[0]} (analysed once, not saved).")
        if st.button("Analyze this file", type="primary"):
            st.switch_page("views/analyze.py")
