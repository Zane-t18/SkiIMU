# SkiIMU Guide — slalom waterski turn analysis with an Arduino Uno + ICM-20948

This guide walks through the whole chain: **wire it → upload the sketch → record over USB → load the CSV → look at graphs and turns → save a summary → compare sessions → interpret it scientifically.** Every step has its reason next to it.

Labels used throughout:

| Label | Meaning |
|---|---|
| **[MEASURED]** | A number the sensor itself reports. |
| **[CALCULATED]** | Computed from measured numbers by a stated formula. |
| **[ESTIMATE]** | A calculated value that has a known error source (drift, assumptions). |
| **[HYPOTHESIS]** | A biomechanics idea that the data *might* support. Not tested. Needs video or other validation. |
| **[COMPILED]** | Proven by building the sketch for an Uno with the real toolchain. |
| **[SIMULATED]** | Proven only in software on a PC (no real hardware involved). |
| **[NOT TESTED ON HARDWARE]** | Nobody has run this on a real Uno + real IMU yet. The Part F bench tests are how you check. |

---

## 0. Read this first — what is and is not proven

| Claim | Status |
|---|---|
| The sketch builds for an Arduino Uno with the SparkFun library | **[COMPILED]** avr-gcc, Arduino AVR core 1.8.8, SparkFun ICM-20948 library 1.3.2. Flash **28,676 B (87.5 %)**, static RAM **1,238 B (60.4 %)**. |
| Commands, duplicate-START handling, calibration pass/fail, sensor-lost handling, CSV format, session numbering | **[SIMULATED]** The *real* `.ino` code was compiled on a PC against software stand-ins for the Arduino, Wire, EEPROM and IMU. |
| Python parser, analysis, turn detection, mounting calibration, summaries, dashboard | **[SIMULATED]** Tested on *synthetic* data made by `make_demo_data.py`, and on the sketch's own simulated output. 32 automated checks (the dashboard pages are also checked with Streamlit's AppTest and by screenshots). |
| Real I2C speed, real sensor values, magnetometer behaviour, USB throughput, serial port auto-detect on your OS, real timing margin | **[NOT TESTED ON HARDWARE]** |
| Anything about real skis, real turns, real water | **Nothing measured yet.** Every biomechanics statement in Part G is a hypothesis until you validate it. |

### The big practical limitation: the Uno cannot store a run

* One row is about **90 bytes** of text. A 20 s run at 100 Hz is 2,000 rows ≈ **180 KB**.
* The Uno has **2 KB of RAM** and **1 KB of EEPROM**. Even in compact binary (~12 bytes per sample) a 20 s run is ~24 KB. It cannot be held on the board.
* So this version **streams every sample over the USB cable to a computer, live**. That is exactly what you asked for ("plug in USB, START/STOP by serial command, save to CSV"), and it is ideal for **bench tests, dock/shore tests, validating the analysis, and tethered experiments**.
* It is **not** a design for a skier carrying the board on the water. For that you need a logger with its own storage (an SD card, or a board with more RAM and flash). The Python tools only need the same CSV columns, so they will work unchanged with such a logger's files. Part G lists it as the first improvement.

---

# PART A — System design

## A1. The question the system must answer

> How does the ski rotate and accelerate during a slalom turn, how consistent is that from turn to turn, and does it change between sessions when I change something (technique, equipment, rope length, speed)?

That needs: **rotation rates** (gyroscope), **accelerations** (accelerometer), a stable **time base**, and a way to **separate real changes from noise and from changes in conditions**.

## A2. Data flow

```
 ┌─────────────────────┐   I2C 400 kHz   ┌────────────────────┐   USB serial    ┌──────────────────────────┐
 │ ICM-20948 on the ski│ ───────────────▶│ Arduino Uno        │ ───────────────▶│ Computer                 │
 │ accel+gyro+mag+temp │                 │ samples at 100 Hz  │  250000 baud    │ serial_logger.py         │
 └─────────────────────┘                 │ prints 1 CSV row   │  CSV + "# msgs" │  → data/raw/DATE_sN.csv  │
                                         │ per sample         │ ◀─── commands ──│  (+ .meta.json notes)    │
                                         └────────────────────┘ START/STOP/...  └────────────┬─────────────┘
                                                                                             ▼
                                                  dashboard.py / analyze_cli.py (ski_core.py)
                                                  quality check → resample → bias → mounting → filter
                                                  → turn detection → metrics → summary CSVs → compare
```

## A3. Design decisions and their reasons

| Decision | Reason | Cost / trade-off |
|---|---|---|
| Stream raw samples; do **not** filter or remap on the Arduino | Raw data can be re-analysed with different filters later. Anything done on the Uno is permanent and invisible. | Needs a computer. |
| Every status line begins with `# `; data lines never do | Data and messages share one wire. The prefix lets any program (and you) tell them apart, and the CSV stays clean even if you type a command mid-recording. | Pandas/Excel need `comment='#'` / the analysis tool handles it for you. |
| Fixed-interval sampling with `micros()`, no `delay()` | `delay()` blocks everything, including reading your commands. A scheduler checks "is it time yet?" every pass of `loop()`. | Slightly more code. |
| Timestamp taken **just before** the I2C read | The time that matters is when the sensor was read, not when the row finished printing. | Row print time is not in the timestamp (correct). |
| Missed slots counted, rows after a stall flagged `late` | If the Uno falls behind you must *know* instead of silently assuming even spacing. | If it falls behind, it skips ahead (does not burst to catch up), so timing stays honest. |
| Failed or implausible reads → **empty fields**, never zeros | A zero looks like a real measurement (and "no rotation" is a real value). Empty is unmistakably missing. | The analysis must handle NaN (it does). |
| Raw values kept; filtered/calculated values only in analysis | You can always see what the sensor said. | Larger analysis step. |
| EEPROM stores the session counter | Session numbers keep increasing across resets and USB re-plugs, so files never collide. | EEPROM wears after ~100,000 writes; one write per START is far below that. |
| 250000 baud | Exact on a 16 MHz Uno (0 % divisor error); 115200 would be ~78 % full at 100 Hz (see A4). | Needs the Serial Monitor set to 250000 too. |
| Sensor ranges ±16 g and ±2000 dps | Water impact and a hard edge change can be violent; clipping ruins peak measurements. Clipping is *flagged* if it still happens. | Coarser resolution: 16 bits over ±2000 dps is 0.061 dps per step. Whether that is fine depends on your actual noise floor, which you measure in Part F test 5. |
| On-chip low-pass ≈ 24 Hz (bandwidth setting `…d23bw9…`) | Sampling at 100 Hz means anything above 50 Hz can fold back ("alias") into the band you analyse and look like real motion. The chip's own filter attenuates it *before* sampling. | Peaks shorter than ~40 ms are rounded off. The filter is not a brick wall, so some very high-frequency vibration may still alias [NOT MEASURED]. |
| Analysis done in Python, locally, in a dashboard | Easy plotting; no cloud; you can read and change it. | You install Python once. |

## A4. Sample rate, serial bandwidth and data volume

Measured on the sketch's own simulated output: **≈ 90 bytes per row** (83–96).
Serial speed: 10 bits on the wire per byte (start + 8 data + stop).

| Sample rate | Bytes/s | Share of 115200 baud | Share of 250000 baud | 20 s run | 1 h |
|---|---|---|---|---|---|
| 50 Hz | 4.5 kB/s | 39 % | 18 % | 90 KB | 16 MB |
| **100 Hz (default)** | **9.0 kB/s** | 78 % (too tight) | **36 %** | **180 KB** | 32 MB |
| 200 Hz | 18 kB/s | 156 % (impossible) | 72 % | 360 KB | 65 MB |
| 250 Hz | 22.5 kB/s | 195 % (impossible) | 90 % (no margin) | 450 KB | 81 MB |

**Why 100 Hz is the default.** A slalom turn lasts about a second; the rotation you care about has most of its energy well below 20 Hz [HYPOTHESIS — check on your own data with the filter-sensitivity panel]. 100 Hz gives 10 ms resolution, leaves ~64 % of the serial link free, and leaves most of each 10 ms slot free for the I2C read (simulated at ~1.2 ms for the read; **measure the real `max_work_us`**, Part F test 6). Going to 200 Hz needs a faster DLPF setting (the comment in the sketch says which) and leaves little margin on a Uno — try it only after test 6 shows plenty of headroom.

**Rate vs. what you can see.** Higher rate = better timing of sharp events and less chance a peak falls between samples; it does *not* make the gyro less noisy (that is set by the chip's filter bandwidth).

## A5. Measured vs. calculated vs. hypothesised

| Item | Kind |
|---|---|
| Acceleration (g) per sensor axis | **[MEASURED]** — *specific force*: acceleration **minus gravity**. Lying still it reads +1 g pointing **up**. |
| Angular velocity (deg/s) per sensor axis | **[MEASURED]** — rotation *rate*. |
| Magnetic field, temperature | **[MEASURED]** (the magnetometer is logged but not used in the turn analysis: boat engines, steel and bindings distort it). |
| Gyro bias | **[ESTIMATE]** from the 3 s CALIBRATE (or the stationary start of the file). |
| Rates about the *ski's* axes | **[CALCULATED]** `v_ski = R · (v_sensor − bias)`; only as good as the mounting calibration. |
| Filtered rates | **[CALCULATED]** zero-phase Butterworth low-pass (default 15 Hz). |
| Angular acceleration | **[CALCULATED]**, noise-sensitive (a derivative). |
| Roll / pitch angle | **[ESTIMATE]** complementary filter (gyro + gravity direction while |a| ≈ 1 g). |
| Relative yaw | **[ESTIMATE]** that **drifts**; use only over ~1–2 s windows. |
| Turn boundaries, "start/peak/end" | **Software definitions** from thresholds you can change. |
| "Initiation", "apex", "completion" of a turn | **[HYPOTHESIS]** — never assumed by the software. |

## A6. The three motion quantities, plainly

* **Angular velocity** (gyro) — *how fast it is spinning right now*, deg/s. Like a speedometer for rotation. Integrating it over a turn gives *how far* it rotated.
* **Acceleration** (accelerometer) — *how hard the sensor is being pushed*, in g. Includes gravity, so tilting the ski changes the reading even with no motion, and in a hard turn the push from the turn itself is mixed with gravity.
* **Orientation** (angle) — *which way the ski is pointing*. Neither sensor measures this directly. It is **estimated** by combining the gyro (accurate short-term, drifts long-term) with gravity from the accelerometer (correct long-term, wrong during hard accelerations).

---

# PART B — Hardware and wiring

## B1. Parts

* Arduino **Uno Rev3** + USB cable (A–B) to the computer.
* **SparkFun 9DoF IMU Breakout – ICM-20948 (Qwiic), SEN-15335** + 4 jumper wires (male–female or soldered header, depending on your board).
* Nothing else: no SD card, display or GPS is used.

> **Check your board first.** Everything in this Part (5 V on VIN, address, built-in level shifting) is for the SparkFun **SEN-15335** (breakout with a 4-pin I2C header and a Qwiic connector, TXS0108 level shifter on board). A different "ICM-20948 module" from another seller can be 3.3 V-only. If yours is not this board, read its documentation **before** connecting 5 V.

## B2. Wiring (I2C)

| Breakout pin | Connect to Uno | Why |
|---|---|---|
| **VIN** | **5V** | Power. The board has its own regulator (see B3). |
| **GND** | **GND** | Common ground — the signals mean nothing without it. |
| **DA** (SDA) | **A4** (SDA) | I2C data. On the Uno R3, A4 *is* the hardware I2C data pin (also broken out as SDA near AREF). |
| **CL** (SCL) | **A5** (SCL) | I2C clock. |
| AD0 | *leave unconnected* | The pin selects the I2C address; open = default (B4). |
| other pins (INT, CS, ADR, SDX…) | leave unconnected | Not used in this design. |

Qwiic cable colours (if you use a Qwiic-to-header cable): black GND, red 3.3 V, blue SDA, yellow SCL. **Do not** use the red Qwiic wire to a 5 V pin on a *different* board — wire it as in the table.

## B3. Voltage and logic levels — what was checked and how

* SparkFun's hookup guide for this board states: *"Input power on this board should be between 1.8–5.5 V"*, that it has *"a built-in regulator to make it easy to interface with 3.3 V or 5 V microcontrollers"*, and *"we've added high speed level shifting to each and every IO pin"*, with the I/O level following the **VIN** you supply.
* The chip itself needs 1.8 V I/O; the board's regulator and TXS0108 level shifter do that conversion. Therefore **powering VIN from the Uno's 5 V makes the board's I2C lines 5 V-compatible with the Uno** — no external level shifter is needed.
* The hookup guide says the I2C pull-up resistors are **not** fitted on the board because the TXS0108 has them built in. The Uno's ATmega also enables weak internal pull-ups when `Wire.begin()` runs. At VIN = 5 V both pull to the same 5 V level, so there is no level conflict.
* **Do not** power VIN from 3.3 V while the Uno's internal pull-ups pull SDA/SCL to 5 V — that would put 5 V pull-ups on a 3.3 V-referenced bus. Use 5 V on VIN as above.
* This conclusion comes from SparkFun's documentation and the board's schematic **[verified by reading, not by measurement]**. Before first power-up, glance at the board: it should say ICM-20948 and have the TXS0108 level-shifter chip.

## B4. I2C address and the ADR jumper

* Default (jumper open): address **0x69**. The sketch ships with `AD0_VAL 1` for this.
* If you ever solder the **ADR jumper closed**, the address becomes **0x68** → set `#define AD0_VAL 0` in the sketch. (Closing it also disables SPI, which we do not use.)
* A wrong setting gives `# ERROR IMU not found…` at boot — this is a harmless, informative failure (Part F test 2).

## B5. Practical mounting notes (for later, on the ski)

* The IMU measures *its own* motion. If the board flexes or rattles on its mount, you record the rattle. Mount it **rigidly** (e.g. screwed or tightly strapped to a stiff plate), as close as practical to a fixed point on the ski.
* Whatever orientation you choose, you will tell the software with the **mounting calibration** (Part E). You do not have to align the board perfectly — you have to **record how it is oriented**.
* Re-mounting the board, even slightly, changes the calibration. Redo it and note it.
* Water and shock protection are outside this guide, but a bare breakout and a Uno do not survive spray or impact. Plan that before the board goes anywhere near the water.

---

# PART C — The Arduino sketch

File: `arduino/SkiIMU_Logger/SkiIMU_Logger.ino` (≈ 730 lines, heavily commented).

## C1. Install the tools (once) and why

1. **Arduino IDE** (version 2.x) from arduino.cc. *Why:* it contains the compiler (avr-gcc) and the Uno support package ("Arduino AVR Boards").
2. In the IDE: **Sketch → Include Library → Manage Libraries…**, search **`SparkFun 9DoF IMU Breakout - ICM 20948 - Arduino Library`**, click **Install**. The sketch was written and compiled against **version 1.3.2**. *Why this library:* it is SparkFun's own driver for exactly this chip, and handles the chip's bank switching and the magnetometer that is hidden behind the chip's internal I2C master. Use the exact name — similarly named libraries exist.
3. Plug in the Uno. **Tools → Board → Arduino AVR Boards → Arduino Uno**. **Tools → Port →** the port that appears when you plug the Uno in (Windows `COMx`, Mac `/dev/cu.usbmodem…`, Linux `/dev/ttyACM0`).

## C2. Compile and upload

1. Open `SkiIMU_Logger.ino`.
2. Click **Verify** (✓). *Why first:* it checks the code and the library without touching the board. Expected end of output: `Sketch uses 28676 bytes (88%) of program storage space… Global variables use 1238 bytes (60%)…` (the IDE's % differs slightly from the 87.5 % in this guide because it subtracts the ~0.5 KB bootloader from the 32 KB). If you get an error about `ICM_20948.h` not found, the library is not installed (step C1.2).
3. Click **Upload** (→). Wait for "Done uploading" (the TX/RX LEDs flicker during the upload).
4. If upload fails with a port error: wrong port selected, no cable data lines (charge-only cable), or the Serial Monitor/another program is holding the port.

> **A note on the timeout call.** The sketch calls `Wire.setWireTimeout(3000, true)` so a stuck I2C bus cannot hang the Uno forever. That function exists in the Arduino AVR core ≥ 1.8.3. If your core is older the compile fails at that line; update the core under *Tools → Board → Boards Manager → Arduino AVR Boards*. **[COMPILED]** with core 1.8.8.

## C3. First run — see it talk

1. **Tools → Serial Monitor.** Bottom-right: set **250000 baud** and **Newline** as line ending. *Why:* the sketch sends at 250000; a mismatch shows garbage. *Why Newline:* commands end at the newline.
2. Opening the Serial Monitor **resets the Uno** (that is how the USB chip is wired), so you will see the boot messages:
   ```
   # BOOT SkiIMU_Logger fw=1.1 baud=250000
   # READY imu=OK rate_hz=100. Send HELP for commands. Not recording.
   ```
   `imu=OK` means the chip answered, was configured and gave a plausible test reading. `imu=FAILED` → wiring (Part B) or address (B4); fix it and send `INIT`, no re-upload needed.
3. Type `HELP` + Enter. Then `STATUS`.
4. **Close the Serial Monitor before running the Python logger.** Only one program can hold the serial port.

## C4. Command reference

| Command | What it does | Details and reasons |
|---|---|---|
| `HELP` | Lists the commands. | |
| `STATUS` | Mode, IMU health, address, session numbers, calibration, and a live reading. | While recording it reports `samples`, `missed`, `error_rows` and `max_work_us` instead. **Printing during a recording costs time** — a late-sample flag may appear (that is the accounting working). |
| `CALIBRATE` | 3 s stationary gyro-bias measurement. | Needs the ski **still**. Accepted only if gyro noise < 0.6 dps, |bias| < 15 dps and the mean acceleration is 1 g ± 0.10 g. Otherwise `# CAL_FAIL reason=…` and nothing is stored (so a bad number can never sneak in). The result is **reported, not subtracted**: it goes in the next session header so the raw data stay raw. |
| `START` | Begins a new session (new session id, header, then CSV rows). | Refused if already recording, calibrating, or the IMU is not ready. Warns if there has been no calibration since power-up. **Never auto-starts** unless you set `AUTO_START_RECORDING 1`. |
| `STOP` | Ends the session; prints `# SESSION_STOP … samples … missed … error_rows … duration_ms … max_work_us … reason`. | `reason` is `user_stop` or `sensor_lost`. The `samples` count lets the analysis detect rows lost on the way to the computer. |
| `INIT` | Re-initialises the IMU. | Use after fixing a wiring problem. Only when idle. |

* Commands are not case sensitive; extra spaces are ignored; a command longer than 24 characters is rejected (`# ERROR command too long`); anything unknown gives `# ERROR unknown command 'XYZ'. Send HELP for the list.` — it never crashes or starts a recording by mistake.
* Commands are read one character at a time from the serial buffer on each pass of `loop()`, so **reading input never blocks sampling**.

## C5. What each sample cycle does (and why)

```
loop():
  read any serial characters → run a command if a full line arrived
  if recording:
      if micros() has reached the next slot time:
           t = micros()                 ← timestamp BEFORE the read
           read accel, gyro, mag, temp  ← one I2C burst (library getAGMT)
           validate  (see below)
           print one CSV row
           next slot += interval        ← if far behind: skip ahead, count 'missed'
  update the LED
```

Validation per sample (all produce flags, never invented numbers):

| Check | Result |
|---|---|
| Library reports a read error | Row with **empty** sensor fields, flag 1. |
| All six accel/gyro raw words identical (e.g. all zero = a dead bus returning zeros) | Treated as an error, flag 1. |
| Accel or gyro at ±full-scale (±32767/−32768) | Value kept, flag 4 (accel) / 8 (gyro). The true value is **at least** that large. |
| Magnetometer data-overflow bit set, or mag reads exactly zero | Mag fields **empty**, flag 2 (accel/gyro still valid). |
| This slot came > 1.5 × the nominal interval after the previous | flag 16; `missed` increases by the number of whole slots skipped. |
| 100 read failures in a row (1 s) | Recording is stopped automatically with `# ERROR IMU stopped responding` and `reason=sensor_lost`; the file so far is kept. Rationale: a cable that has fallen out should not produce minutes of nothing. |

## C6. The CSV, column by column

`session_id, seq, t_ms, ax_g, ay_g, az_g, gx_dps, gy_dps, gz_dps, mx_uT, my_uT, mz_uT, temp_c, missed, cal, flags`

* `t_ms` — milliseconds since START, 3 decimals, from `micros()`. It is exact relative to the Uno's clock; see Part F test 9 for the clock's accuracy.
* `seq` — 0, 1, 2… If rows go missing on the way to the computer, `seq` jumps — the analysis reports it.
* `cal` — 1 once a valid CALIBRATE has happened since power-up.
* `flags` — sum of: 1 IMU error, 2 mag invalid, 4 accel saturated, 8 gyro saturated, 16 late.
* Session header lines (all start with `# `): `SESSION_START` (id, firmware, rate, ranges, filter, baud), `CAL gyro_bias_dps=… gyro_std_dps=… acc_rest_g=… cal_temp_c=… cal_age_s=…` (or `CAL none`), then the CSV header row.

## C7. Settings you may change (top of the sketch) and what changes

| Setting | Default | Notes |
|---|---|---|
| `SAMPLE_RATE_HZ` | 100 | See A4. If you change it, change the DLPF to match (comment in sketch). |
| `SERIAL_BAUD` | 250000 | Must match the Serial Monitor and the logger's `--baud`. |
| `AD0_VAL` | 1 | 1 = address 0x69, 0 = 0x68 (B4). |
| `AUTO_START_RECORDING` | 0 | Leave 0. |
| `ACC_FULL_SCALE`, `GYR_FULL_SCALE` | ±16 g, ±2000 dps | Smaller ranges give finer resolution but risk clipping. If you change them, also change the `…_TEXT` copies (they go in the file header and the analysis reads them). |
| DLPF settings | ≈ 24 Hz | Anti-aliasing for 100 Hz sampling. |
| `CAL_*` limits | 3 s, 0.6 dps, 15 dps, 0.10 g | Loosen only if CALIBRATE fails on a ski you are sure was still. |
| `SENSOR_LOST_LIMIT` | 100 | Consecutive failures before auto-stop. |

## C8. The library functions used (real API of SparkFun ICM-20948 v1.3.2)

`begin(Wire, AD0_VAL)` (also does the library's default start-up, including the magnetometer), `status`, `statusString()`, `setSampleMode()`, `setFullScale()`, `setDLPFcfg()`, `enableDLPF()`, `getAGMT()`, then `accX/Y/Z()`, `gyrX/Y/Z()`, `magX/Y/Z()`, `temp()` and the `agmt` structure (raw words and magnetometer status bits). No function is invented; they were checked against the library source by compiling.

* The chip's accel/gyro output rate is its power-on default (≈1.1 kHz); the sketch polls the *latest* value every 10 ms, and the 24 Hz on-chip filter shapes what that value contains. **[from datasheet default; not measured]**
* The magnetometer is run by the library in continuous mode at up to 100 Hz through the chip's internal I2C master, so consecutive rows may repeat a mag value [NOT TESTED ON HARDWARE].

## C9. Memory — verified numbers and the honest caveat

* Flash **28,676 B of 32,768** (87.5 %; ~88 % of the ~32,256 B left after the bootloader). **[COMPILED]**
* Static RAM **1,238 B of 2,048** (60.4 %). **[COMPILED]** All message strings use `F()` so they live in flash, not RAM.
* That leaves ~843 B for the **stack** (function calls and local variables). Stack use is **not measured** here. If you modify the sketch and it behaves strangely (random resets, garbage), reduce string usage or buffer sizes first.
* The ≈ 87 % flash use means there is **no room to add an SD-card library to this sketch**. That is another reason an on-water version needs a different board.

## C10. The LED (pin 13)

| Pattern | Meaning |
|---|---|
| Off | Idle, IMU OK |
| Solid on | Recording |
| Fast blink | Calibrating |
| Slow blink | IMU not ready (wiring / INIT needed) |

## C11. Messages you may see

| Message | Meaning / action |
|---|---|
| `# ERROR IMU not found. Check wiring…` | Wiring or address. Fix, then `INIT`. |
| `# ERROR IMU configuration failed` | The chip answered but a setting was rejected; power-cycle and `INIT`. |
| `# ERROR IMU initialised but test read failed or returned garbage.` | Bus noise or loose wire; reseat and `INIT`. |
| `# WARN already recording session N` | Duplicate START ignored; the recording continues unchanged. |
| `# WARN not recording.` | STOP when idle; nothing happens. |
| `# ERROR busy calibrating…` / `cannot CALIBRATE while recording` | Wait or `STOP` first. |
| `# CAL_FAIL reason=ski_was_moving_gyro_noisy` (or a bias/gravity reason) | Hold the ski still and repeat. |
| `# WARN no gyro calibration this power-up` | START went ahead; the analysis will fall back to the stationary lead-in of the file if there is one. |
| `# ERROR IMU stopped responding - recording stopped automatically.` | Cable/connection lost; check wiring, `INIT`, record again. |

---

# PART D — Data logging (Arduino → computer → CSV file)

## D1. Why a PC-side logger

The Arduino IDE's Serial Monitor can *display* the stream but cannot *save* it as a file, and at 9 kB/s it scrolls too fast to read. `python/serial_logger.py` listens to the port, writes each recording to its own file, checks it, and stores your notes beside it.

## D2. One-time Python setup

1. Install **Python 3.10 or newer** from python.org (Windows: tick *"Add Python to PATH"*).
2. In a terminal inside the `SkiIMU` folder: `pip install -r requirements.txt`
   (installs streamlit, plotly, pandas, numpy, scipy, pyserial). On Windows the command may be `py -m pip install -r requirements.txt`.
3. Optional self-test (no hardware): `python tests/test_system.py` → last line `23 passed, 0 failed, 0 skipped`.

## D3. Recording a session — step by step

1. Board on the bench, ski/board **still**, USB connected. **Close the Arduino Serial Monitor/Plotter.**
2. `python python/serial_logger.py`
   * It auto-detects the Arduino (`--list` shows ports; `--port COM3` or `/dev/ttyACM0` or `/dev/cu.usbmodem…` overrides).
   * Opening the port **resets the Uno**, so the logger waits (up to 12 s) for `# READY imu=OK`. If the IMU is not OK it says so instead of recording nothing.
3. At the `>` prompt:
   | You type | Happens | Why |
   |---|---|---|
   | `calibrate` | Hold still 3 s → `CAL_OK` + bias | Measures the gyro zero offset for *this* temperature, now. Do it before every session, with the ski in the position it will start from. |
   | `start` | New file `data/raw/YYYYMMDD_HHMMSS_sNNNN.csv` is created | The name carries date, time and session number, so no file is ever overwritten. |
   | *(hold ~2 s still, then do the motion)* | | A still lead-in gives the analysis a second bias estimate and the initial tilt. |
   | `stop` | File closed and checked; you are asked for notes | Rope length, speed, conditions, technique focus, equipment, mount notes, free notes. Your answers are saved next to the data and offered as defaults next time. |
   | `status`, `notes`, `help`, `quit` | | `notes` re-enters notes for the last file. |
4. Scripted version for bench use: `python python/serial_logger.py --calibrate --duration 20`.

## D4. What the logger checks (and what it does with problems)

| Situation | Logger action |
|---|---|
| A line is damaged (cable noise, partial line) | Skipped, written as `# BAD_LINE …` so the file shows where; counted in the notes file. |
| Row count ≠ the Arduino's `samples=` in `SESSION_STOP` | Warning on screen and `row_count_matches_arduino: false` in the notes file. |
| No data for a few seconds while recording | Warning (silence). |
| USB unplugged / board reset mid-recording | The partial file is **kept**, closed with `complete: false` and the reason; the analysis later flags the missing `SESSION_STOP`. |
| Arduino never says READY | Clear message; nothing recorded. |

The notes file `…meta.json` contains your answers plus a `logger` block (rows received, whether complete, port, baud). **[SIMULATED]** — tested against the simulated board through a pseudo-terminal, not against a real USB port.

## D5. Alternative without Python

Arduino IDE Serial Monitor → `CALIBRATE`, `START`, … `STOP` → click in the output, **Ctrl+A, Ctrl+C**, paste into a text editor, save as `something.csv`, put it in `data/raw/`. The analysis tool strips the IDE-2 timestamp prefix (`12:34:56.789 -> `) if you turned timestamps on. This route has no checks, no notes file, and the Serial Monitor's scroll buffer can truncate long recordings — use the logger.

## D6. Opening a CSV in Excel or pandas

* **Excel:** lines beginning with `#` are messages; they will show as text rows. Filter column A or delete them. Raw data stays in the original file.
* **pandas:** `pd.read_csv("file.csv", comment="#")`. (The header row is the first non-`#` line.)
* Empty cells are failed reads. They are **not zero**.

---

# PART E — Analysis tool and dashboard

## E1. Start it

1. Double-click `start_dashboard.bat` (or run `streamlit run python/dashboard.py` from the project folder).
2. A browser tab opens on your own computer (nothing is sent anywhere). Leave the black window open; closing it stops the dashboard.

The dashboard has **seven pages** in four sections: **Home**; **Data**: Import; **Analyse**: Analyze, 3D motion, Compare; **Setup**: Calibrate, Reference. **Home is the start page** at the plain address (`http://localhost:8501`). Earlier designs are kept in `archive/` (see its README). The sidebar has the page list, the **data-source switch**, the **Present** toggle and an "Advanced" box with the data-folder path (default `data/`).

* **My data** reads your recordings in `data/`.
* **Demo · SYNTHETIC** shows made-up files so you can try everything before you have real data. Every page that shows them carries a SYNTHETIC badge.

*Honest status:* the new dashboard look and pages are tested with demo data, the automated checks and screenshots (**[SIMULATED]**). The analysis numbers are unchanged from before. Import copy and save were bench-tested with the real RP2040 on 2026-11-29; the 3D motion page is checked only on SYNTHETIC data (see E7 and E4b).

![Analyze page, demo data (SYNTHETIC)](images/dashboard/analyze_1440.png)

## E2. What happens to a recording (and why each step is there)

| # | Step | Reason |
|---|---|---|
| 1 | **Parse** tolerantly: skip `#` lines, IDE timestamps, damaged/short lines; keep header info (rate, ranges, bias). | A real file will have a cable glitch eventually; the tool must say *what* is wrong, not crash. |
| 2 | **Quality report** (OK / WARN / BAD): measured rate vs nominal, timing gaps, `seq` jumps, failed rows, flags, clipping, SESSION_STOP count mismatch, truncated recording. | You should know whether to trust the file before looking at a graph. |
| 3 | **Resample** to an even time grid; interpolate gaps up to 0.1 s, leave **NaN** beyond that. | Filters assume even spacing. Longer gaps are *not* invented. |
| 4 | **Gyro bias** removal: from the Arduino's `# CAL` header; else the stationary start of the file; else none (and it says so). Bias is subtracted *here*, raw columns stay untouched. | The gyro's zero point is never exactly 0 and moves with temperature; a 1 dps error is 60° per minute of integrated drift. |
| 5 | **Rotate to ski axes**: `v_ski = R · v_sensor` with R from the mounting calibration (E5). | The chip's axes are arbitrary relative to the ski. |
| 6 | **Low-pass filter**, zero-phase Butterworth (default 15 Hz, order 4). | Removes high-frequency chatter. *Zero-phase* (forward + backward) means peaks are not time-shifted. The cost: peak heights shrink as the cutoff drops. |
| 7 | **Derived signals**: |ω|, |a|, angular acceleration (Savitzky–Golay derivative, 0.15 s window), roll/pitch (complementary filter, accel gated to |a|≈1 g), relative yaw. | See A5 for which are estimates. |
| 8 | **Turn detection** (E3) or **your manual markers**. | |
| 9 | **Metrics** per turn, **consistency** across turns, **rate profiles** on a common 0–100 % time axis, **filter sensitivity**. | |
| 10 | **Save** the analysis to the summary CSVs (E4). | Comparison across sessions. |

## E3. Turn detection — transparent, adjustable, and not a claim about phases

A turn is **an interval where the smoothed rotation rate about the chosen axis (default: ski yaw) is large**:

* the rate is first smoothed a little more (**Detection smoothing**, default 6 Hz, used only to find turns; a narrow spike gets lower and wider);
* it must reach at least **Start threshold** (default 40 deg/s) *and* a **Minimum peak** (100 deg/s);
* its edges are where the rate falls back to the **Boundary threshold** (default 20 deg/s) — two thresholds ("hysteresis") so noise near the line doesn't chop one turn into several;
* shorter than **Minimum duration** (0.4 s) or rotating less than **Minimum total rotation** (45°) → rejected;
* same-direction events closer than **Merge gap** (0.25 s) are merged;
* left and right turns are searched separately (a slalom turn changes the sign).

All of these are in the **Turn detection & filters** panel at the top of the Analyze *Overview* tab, right above the yaw chart (see E4). The detection channel can be yaw, roll, pitch or total |ω|.

**What this does not tell you:** where "initiation", "apex" or "exit" are. The window is defined by thresholds; the metrics `peak time` and the three "thirds" are *descriptive* only. If you want phases, you must define them (e.g. from video) and test whether any signal feature reproduces them — see G6.

**Manual alternative:** open **Settings** and set *Events* to *Manual*, then use the **Session notes** tab to edit the turns. Add one row per turn (start/end time in seconds, read from the graph or from video), or press "Fill the table with the automatically detected events" and edit them. They are saved per recording in `data/annotations/` and are used for all metrics exactly like automatic events. Use this to check the automatic detector, or whenever the detector is wrong.

**Known behaviour** (measured on the synthetic data, which has a made-up turn shape): detected peak yaw rates were within about ±4 % of the true peaks (ratios 0.96–1.03 over 12 turns), but the *net rotation inside the window* came out 6–21 % **below** the true turn rotation (ratios 0.79–0.94), because the slow tails below the boundary threshold are excluded. Real turns will have different tails, so treat these figures as an illustration of the effect, not as your error. Compare net rotation only between runs analysed with the same thresholds, or use manual windows.

## E4. The dashboard, page by page

**Home** (start page). A card for the newest recording (key numbers with default settings, a small yaw chart), quick buttons to other pages, a what-to-do-next list and an honest status panel. It changes no data.

**Import** (see E7). Reads the runs saved on the RP2040 logger and copies them to `data/raw/` after checking them. Copy and save were bench-tested with the real RP2040 on 2026-11-29 (runs s1010 and s1011); the "already imported" check after reconnecting is still to be confirmed. A box called "Other ways to add data" explains Uno recordings (`serial_logger.py`) and lets you look at a dropped CSV once (it is not saved).

**Analyze** (turns in the table and charts are clickable)
1. **Sidebar, Recordings list:** newest first, with a search box. Each row shows name, length, turn count (once analysed) and quality.
2. **Header:** file name and session, then chips: **SYNTHETIC** (demo only), **Quality: OK / WARN / BAD · N notes** (click it to jump to the *Data quality* tab) and the mounting status. Two buttons: **Settings** and **Save to summary**.
3. **Turn detection & filters panel** (top of the *Overview* tab, open by default, hidden in Present mode; its title says "defaults" or "changed"). Left, *Filters*: **Low-pass cutoff** (smooths charts and metrics) and **Detection smoothing** (turns are found on an extra-smoothed copy of the rate; higher = less smoothing, so narrow spikes keep more of their height). Right, *Turn detection*: start threshold, boundary threshold, minimum peak rate, minimum duration, minimum total rotation, merge gap. **Reset detection & filters** puts just these back. Because the sliders sit right above the yaw chart you can move one and watch the shaded turns change.
   **Not counted as turns:** under the yaw chart (automatic mode) the dashboard lists stretches of fast rotation that were close to being turns but failed a test, for example `5.13–5.47 s · peak 216 °/s · too short (0.34 s < 0.40 s); too little rotation (42° < 45°)`, and says which slider would change it. They are also drawn as faint grey bands marked ×. If two turns in a row go the same direction, a line warns that a turn between them may have been missed.
   **Tip:** the defaults were chosen for on-water turns. Quick hand-made bench turns are narrower, so when testing on the bench lower *Minimum duration* and *Minimum total rotation* (or raise *Detection smoothing*) until the turns you really made are counted. Write the settings down: they are saved with the summary.
   **Settings popover** (closed by default; "defaults" or "changed"): events auto/manual, gyro bias source, channel, axis mapping, raw overlay, orientation. Its **Reset to defaults** resets only those; the panel has its own reset.
4. **Number tiles:** turns found (left · right), mean turn duration, mean peak yaw rate (with SD), recording length and measured rate.
5. **Four tabs:**
   * **Overview:** yaw-rate chart with turns shaded (blue = left, orange = right, labelled L1, R2 ... above the chart), total-acceleration chart, and "More signals" buttons that each open one extra chart (roll rate, pitch rate, acceleration by axis, orientation estimate).
   * **Turns (N):** table with one row per turn; "Show all metrics" toggle; download as CSV. Under it: rate profiles on a 0-100 % axis, one-turn zoom, turn-to-turn consistency, filter sensitivity.
   * **Data quality:** one line per check with a coloured dot (sample rate, timing gaps, missing reads, checksums, header, mounting, stop summary), plus the timing and raw-data inspector.
   * **Session notes:** the notes form (date, rope length, speed, conditions, technique, equipment, mount notes) and the manual-turn editor.
6. Press **Save to summary** to write the analysis to:
   * `data/summary/session_summary.csv` - one row per session (settings used, counts, means and SDs).
   * `data/summary/turns_all.csv` - one row per turn for every saved session.
   Re-saving the same recording **replaces** its rows (never duplicates).

![Analyze page on a phone-width screen (demo data, SYNTHETIC)](images/dashboard/analyze_390.png)

**Compare** - choose sessions, direction (all/left/right) and a metric. Tiles show the A mean, B mean and B - A with a **95 % confidence interval (Welch t)** and Hedges' g. The list of recorded differences (rope, speed, mounting, filter, thresholds, conditions) stays prominent, with a warning when the comparison is not like-for-like. The explanation of the statistics is in an expander.

**3D motion** - the ski's full 3D orientation rebuilt from the same processed data and the same detection settings as Analyze (an ESTIMATE, **[SIMULATED]**: tested on synthetic data only). Pick a recording and a window (whole run or one turn). You get a flat-board animation (Play/Pause and a time slider) with the path of the nose direction drawn on a sphere, a world-heading chart, the key chart that compares the ski-frame yaw rate with the true heading rate (the ski on edge turns about the world vertical, which the ski-frame yaw rate only partly sees), the edge angle, a per-turn table (world heading change vs ski-frame yaw integral; on demo data also the SYNTHETIC truth), and for one turn a rough top/side path. Limits: orientation is good for seconds to about a minute; heading is relative and slowly drifts; position is rough and drifts within seconds. Definitions: `python/DEFINITIONS.md`. This page is for understanding, and does not change turn detection.

**Calibrate** - the mounting calibration (E5). It opens on the newest file whose name contains `cal`, otherwise the newest file.

**Reference** - `python/DEFINITIONS.md` shown as a page, plus a short "How to read the dashboard".

**Present mode** (switch in the sidebar) is for showing the work to other people. It hides the Settings and download buttons, adds a one-line plain-English caption under every chart and tile, and uses larger type. The SYNTHETIC badge stays. It stays on while you move between pages.

**Fonts:** the theme loads its fonts (Inter, IBM Plex Mono) from Google Fonts. Offline, the browser uses its default font instead. This is harmless.

**Without a browser:** `python python/analyze_cli.py data/raw/FILE.csv --mounting data/config/mounting.json --save --root data --html report.html` prints the same tables, saves the summary, and writes a self-contained HTML report. It uses the same functions, so the numbers match the dashboard.

## E4b. 3D motion: buoys, course map, skis and advice

*Status: SYNTHETIC / simulated only. Everything on this page is an ESTIMATE, checked on made-up data and exact synthetic cases. Nothing is validated on the water.*

**What the turn angle means.** A buoy turn has a gentle part and a sharp part. In the **pre-turn** the ski rolls onto its new edge after the wakes and arcs slowly toward the buoy. The **true turn** starts when the skier sinks (the "knee", where the rotation speed stops creeping and starts rising steeply) and ends when the fast rotation is over. The **Turn angle** is how far the ski's heading changes during the true turn only. The **exit** is what follows until the next edge change. Pre-turn + turn + exit always add up to the whole cycle. The angle is measured about the world vertical, because on a 45-55 degree edge the ski's own yaw gyro under-reads the turn (about 22 % in the exact check; research says up to 36-50 % at 50-60 degrees). Definitions: `python/DEFINITIONS.md`.

**Try it with the made-up course pass**
1. Double-click `start_dashboard.bat`.
2. In the sidebar, set the data source to **Demo · SYNTHETIC**.
3. Open **3D motion** (under *Analyse*).
4. Pick the recording **DEMO_course_pass** (a SYNTHETIC pass at 58 km/h, 15 off).
5. Open the **pass settings** and set the ski, boat speed, rope length and which turn is buoy 1. They are saved next to your annotations as `<recording>.pass.json` (never in `data/raw`).
6. Click a **buoy pill** (Gate, 1 to 6, Exit) to look at one turn.
7. Go through the tabs: **Turn by turn** (the three phases and the turn angle), **Course map** (estimated top view, a rope-model estimate corrected at each wake crossing, not GPS), **Compare buoys**, **Advice** (experimental, rule-based, ski-aware; levels good / try / watch), **Charts**, **Table**.
8. Use the **ski picker** to draw the Simple board, D3 NEO III, D3 ION 4 or Radar Vapor Pro Build 2027 (shapes from published or estimated dimensions; no brand artwork).

For your own recordings the board needs a mounting calibration (Calibrate page) for the edge and pitch numbers to be right. Real validation needs slow-motion video (tap the ski on camera to sync the clocks) or GPS.

## E5. Ski coordinate system and the mounting calibration

**Ski frame (right-handed):** **+X** toward the tip, **+Y** toward the skier's left, **+Z** up out of the top of the ski.
Rotation signs follow the right-hand rule: **+roll** = right edge down, **+pitch** = nose down, **+yaw** = turning left (counter-clockwise seen from above). Under this convention a slalom turn to the left has positive yaw rate.

The chip's own X/Y/Z axes are printed on the breakout. **You do not need them to line up with the ski — you need the software to know how they are oriented.** Two-pose procedure (page 3):

1. Ski base-down on a **level** surface, perfectly still ~5 s (**flat pose**). *Gravity tells the software which sensor direction is ski-up.*
2. A block under the **tip only**, nose raised **15–30°**, still ~5 s (**nose-up pose**). *The direction the gravity reading moves identifies ski-forward.* Do not roll it sideways.
3. Lower it flat, hold ~3 s. Record all of this with the logger (`calibrate`, `start`, …, `stop`), open page 3, select the file.
4. The page finds the still periods, shows them, builds the 3×3 rotation matrix **R**, checks it is a proper rotation, and **cross-checks with the gyro** (raising the nose should look like rotation about the ski's −Y axis; the `gyro_axis_agreement_cos` value should be ≈ 1). It refuses with a plain-language reason if the two poses differ by less than 8°, if there is no still segment, or if the numbers are inconsistent.
5. **Save as the current mounting.** Analyses can then use "Saved mounting calibration". The mounting has an ID (shown in the summary) so you can tell which sessions used which.

**Detecting a mismatch:** a perfectly aligned board gives R entries of 0 and ±1; other values mean the board is tilted on the ski. On every analysis the tool also checks that gravity points along ski +Z in the still lead-in (`check_mounting`, tolerance 10°), and shows the share of rotation energy that is on the yaw axis inside the detected turns. If you detect on yaw with the wrong mapping, turns appear on the wrong channel, with the wrong sign, or not at all.

**Limits:** a 2° error in the flat pose gives roughly 2° of error in the vertical axis. The method assumes the floor was level and the nose-up was a pure pitch. Redo it whenever the board is moved. **[SIMULATED]** — it recovered a known rotation exactly from synthetic data; the real-world accuracy is yours to measure (test 8).

## E6. Session tracking and comparing sessions properly

* **Every recording is its own file** with date/time/session number; nothing is overwritten.
* Fill the notes every time: **rope length, boat speed, water/weather, technique focus, equipment setup, sensor mount notes**. They are the only way to know *why* two sessions differ later.
* Review raw data any time: the inspector expander, or open the CSV (D6).
* Everything stays on your computer in `data/`. Back it up like any project file.

## E7. Import runs from the RP2040 logger

*Status: copy and save were bench-tested with the real RP2040 on 2026-11-29 (runs s1010, s1011). Still to be confirmed on the bench: the "Already imported" marking after unplugging and reconnecting the logger. The page never deletes runs.*

1. Plug the logger into the PC with a **data** USB cable (some cables only charge).
2. Close the Arduino IDE **Serial Monitor** (and `serial_logger.py`). Only one program can use the port.
3. Make sure the recording on the logger is **stopped**.
4. Start the dashboard (`start_dashboard.bat`) and set the data source to **My data**.
5. Open the **Import** page. It shows a hint and does not look for the logger by itself; press **Connect and read runs** to start the search. The page shows the firmware version and port, then a table of the runs on the board (length, rows, stopped by, and **New** or **Already imported**). Already-imported runs are unticked.
6. Tick the runs you want and press **Import N runs**.
7. The result card shows, per run, whether the file CRC-32, the row CRC-8 checks and the row count passed. A run that fails is shown in red and is **not** saved as good. Files are saved as `data/raw/RP2040_sNNNN.csv` plus a `.meta.json`.
8. Press **Analyze the newest run**.

![Import page (demo state)](images/dashboard/import_1440.png)

**The page never deletes runs from the logger.** To free space on the logger, use the command line as before (it deletes a run only after its copy passed all checks):

```
python python/pull_runs.py               copy new runs, keep them on the board
python python/pull_runs.py --list        only show what is on the board
python python/pull_runs.py --delete      copy, check, then delete from the board
python python/pull_runs.py --port COM5   choose the port yourself (--ports lists them)
```

If the page says no board was found, check the cable. If it says the port is busy, close the Serial Monitor.

## E8. Use the dashboard from your phone at the lake

The dashboard runs on the laptop; the phone only shows it in its browser.

1. Take the laptop to the lake.
2. Connect the laptop and the phone to the **same Wi-Fi**, or turn on the phone's **hotspot** and connect the laptop to it.
3. Double-click `start_dashboard.bat`.
4. In the black window, find the line **Network URL: http://192.168.x.x:8501** (the numbers differ).
5. Type that address into the phone's browser.
6. The first time, Windows Firewall asks whether Python may communicate on the network. Tick **Private networks** and press **Allow**. If the hotspot network is set to *Public*, change it to *Private* in Windows Wi-Fi settings, or also allow *Public*.
7. Keep the laptop awake and plugged in.

The pages are laid out for a phone (about 390 px wide): the sidebar starts collapsed, tiles stack, charts fill the width and tables scroll sideways. This is tested with screenshots at that width (simulated), not yet at the lake.

---

# PART F — Bench tests and validation

**Rule:** do these in order, **before** the board goes near a ski, and write down the results. Decide your pass criteria *before* each test; the numbers below are suggested starting points, not standards. Nothing in this guide has been run on real hardware, so a failed test here is useful information, not a disaster.

| # | Test | Do | Expect (suggested) | If it fails |
|---|---|---|---|---|
| 1 | Software self-test | `python tests/test_system.py` | `23 passed, 0 failed` | Python install/package problem. |
| 2 | Upload + boot | Verify, Upload, open Serial Monitor (250000, Newline). | `# READY imu=OK`; flash/RAM numbers close to 28,676 B / 1,238 B. | Garbage → baud. `imu=FAILED` → wiring/address. Then do the negative test: unplug **SDA**, send `INIT` → `ERROR IMU not found`; replug, `INIT` → `IMU_OK`. This proves the failure message works. |
| 3 | Static readings | Board flat and still; `STATUS` several times. | One accel axis ≈ ±1.0 g, the other two ≈ 0; |a| = 1.00 ± 0.03 g; gyro each within a few dps of 0; `temp_c` plausible (warmer than the room). | Large offsets: note them (they are what CALIBRATE/mounting handle). |a| far from 1 → range/scaling wrong. |
| 4 | CALIBRATE | Still: `CALIBRATE` ×5. Then wave the board during one. | `CAL_OK` each time, bias similar (note the spread = your repeatability); the moving one gives `CAL_FAIL reason=ski_was_moving…`. | Always failing while still → loose wire/noise; check limits (C7). |
| 5 | 60 s still recording | Logger, calibrate, start, wait 60 s, stop. | ~6,000 rows; median dt = 10.000 ms; `missed=0`; `error_rows=0`; quality **OK**. Record the std of each channel = your **noise floor**. | `missed>0` → test 6. Quick stats: `python -c "import pandas as pd; d=pd.read_csv('FILE.csv',comment='#'); print(d[['ax_g','ay_g','az_g','gx_dps','gy_dps','gz_dps']].std()); print(d.t_ms.diff().describe())"` |
| 6 | Timing margin | Read `max_work_us` in `SESSION_STOP` (and `STATUS` mid-run). Then type `STATUS` mid-recording. | `max_work_us` well below 10,000 (suggest < 6,000 — the simulation assumed ~1,200 µs for the read, but the real number is unknown until now). A `STATUS` mid-run may cause one `late` row. | If near 10,000: lower `SAMPLE_RATE_HZ` or `SERIAL_BAUD` is wrong. |
| 7 | Command handling | `START` twice; `STOP` twice; `foo`; `start` (lowercase); 40 random characters; `CALIBRATE` while recording; `START` during calibration. | Each answered with a `# WARN`/`# ERROR`; recording never corrupted; no duplicate session. | |
| 8 | Axes, signs, scale | (a) Bare board: rotate **by hand 90°** slowly about each printed axis against a square corner (a book edge), 5 repetitions each, recording. (b) Mount on a plate/ski, do the mounting calibration, then rotate the whole thing 90° **left** (counter-clockwise from above), tilt right edge down ~30°, tilt nose down ~20°. | (a) ∫gyro ≈ ±90° within a few % and consistent across repetitions → gyro scaling and axis labels OK. (b) Dashboard shows **+yaw** for left, **+roll** for right-edge-down, **+pitch** for nose down; angles close to what you did (use manual events for slow motions). | A sign opposite to the convention = wrong R (redo the calibration). A scale error of, say, 5 % → investigate before trusting any peak. |
| 9 | Clock accuracy | Record 5 minutes timed with a stopwatch/phone clock. Compare `duration_ms` in `SESSION_STOP` with the stopwatch. | Agree within ~0.5 %. (A genuine Uno Rev3 normally uses a ceramic resonator rather than a crystal for the main clock, which is typically good to a fraction of a percent; clones vary. Measure yours.) | A time-scale error scales every rate and angle by the same factor; you can correct for it once measured. |
| 10 | Fault injection | (a) During a recording unplug **SDA** or SCL. (b) Unplug USB mid-recording. | (a) After ~1 s: `ERROR IMU stopped responding`, `SESSION_STOP … reason=sensor_lost`, file kept, quality report shows failed rows. `INIT` after reconnecting. (b) Logger reports a lost connection and keeps the partial file; analysis flags the missing STOP. | |
| 11 | Vibration / chatter | Record 10 s still, then 10 s with the board **rigidly** on a vibrating object (power tool housing, phone vibrating on the plate). Compare the raw gyro/accel noise, then try cutoffs 8/15/25 Hz. | Noise rises; the *filter sensitivity* panel shows how much peaks depend on the cutoff. No `flags` 4/8 unless it really hits the range. | This is how you decide **your** cutoff, with your mount, instead of trusting 15 Hz. |
| 12 | Drift and warm-up | Power on, `CALIBRATE`, record 2 min still; then run 10 min (it warms up), `CALIBRATE`, record 2 min still. | Compare the two bias values and the integrated yaw drift over the 2 min windows (gz − bias). | Your measured drift in deg/min is the limit for any yaw-angle statement (A5, G4). |
| 13 | End-to-end | Record a real handled "slalom-like" motion (swing the ski/board side to side ×6). Dashboard: mounting → detect → adjust thresholds → manual events → save → record a second one → compare page. | Summaries appear in `data/summary/`; compare page works; settings differences are listed. | |
| 14 | Before it goes on a ski | Repeat tests 3 and 5 with the board in its final housing and mount; tug the cable; check for rattles; redo the mounting calibration; write down how it was mounted. | Same noise floor as on the bench (± a bit). | Higher noise = the mount is vibrating — fix the mount first. |

### Safety note for any water test

Do **not** have a person on the water tethered to a laptop by a USB cable. A cable between a skier and a boat or shore is a serious entanglement hazard. Use this version for bench, dock, and shore tests; use a battery-powered, self-storing logger (Part G, improvements) for anything the skier carries.

---

# PART G — Scientific interpretation

## G1. What the data can and cannot say

The IMU records **what the ski did** (rotation rate about three axes, specific force), at one point on the ski, 100 times a second. It does **not** record: where the skier's body is, how hard the skier is pulling, boat speed, rope tension, or where the buoys are. Anything about those is inference, and must be labelled as such.

## G2. A turn in terms of the three quantities

| What it is | In a turn | Pitfall |
|---|---|---|
| **Angular velocity** (gyro) | How fast the ski is rolling onto an edge, yawing around, or pitching. Peaks in |ω| and when they occur. | Needs bias removal and the correct axis mapping. |
| **Acceleration** (accel) | Total push on the sensor: gravity **plus** the turn's centripetal load, impacts and chatter. | In a hard turn it does **not** point "down" any more — so tilt from the accelerometer alone is wrong during turns (that is why the orientation filter ignores it when |a| ≠ 1 g). |
| **Orientation** (angle) | Edge angle (roll), nose angle (pitch), heading change (yaw). | Estimated, not measured; drifts (G4). |

## G3. What filtering does to peaks and timing

* A low-pass filter **reduces the height of short peaks**; the lower the cutoff, the more. A 100 deg/s spike lasting 30 ms will be much smaller after a 10 Hz filter.
* A **zero-phase** filter (used here) does not shift peaks in time. An ordinary one-way filter *would* delay them by an amount that depends on frequency — never compare timing from differently filtered data.
* The filter changes **durations** (boundary crossings move) and **angular acceleration** (a derivative: noise explodes at high cutoff, genuine structure vanishes at low cutoff).
* So every number must be reported **with its cutoff**. The dashboard saves the cutoff with each session, and the *filter sensitivity* panel shows how much a peak depends on it — if a conclusion changes between 8 and 25 Hz, it is not robust.
* The chip's own 24 Hz filter acts first and cannot be undone; anything above it is gone from the data.

## G4. Drift: why angles are not integrated for long

A gyro's zero point is never exactly zero. Integrating rate to angle adds `bias × time`: a leftover 0.5 deg/s is 30° per minute; the zero point also moves with temperature. Therefore:

* Bias is measured before each session (CALIBRATE), recorded in the header, and subtracted in analysis.
* **Net rotation per turn** (a ~1 s integral) is usable: the drift error is ≈ residual bias × duration (for example 0.5 deg/s × 1 s ≈ 0.5°; see the formula in `python/DEFINITIONS.md`).
* **Roll/pitch** estimates use gravity to pull the drift back (only when |a| ≈ 1 g), so they stay bounded.
* **Yaw has no such reference** (the magnetometer is untrusted on a boat). The tool shows it only as *relative* yaw — good for the change across one turn, not for "heading" after a minute.
* Test 12 gives you the real drift number for your board.

## G5. Uncertainty — where error can come from

| Source | Effect | How to limit it |
|---|---|---|
| Gyro bias / temperature | Angle drift; offsets in "zero" rates | CALIBRATE every session; measure drift (test 12). |
| Sensor scale error | Every rate/angle off by a fixed % | Test 8 (known rotations). |
| Mounting orientation | Rotation lands on the wrong axis | Mounting calibration; re-do on re-mount; note ID. |
| Mount flex / rattle | Spurious vibration and peaks | Rigid mount; test 14. |
| Clock error | Scales time-based quantities | Test 9. |
| Range clipping | Peaks truncated | `flags` 4/8; the quality report counts them. |
| Aliasing | Fake low-frequency content from very fast vibration | On-chip filter helps; not measured at ≥ 50 Hz here. |
| Filter choice | Peak heights, durations | Report cutoff; use the sensitivity panel. |
| Detection thresholds | Which events exist; durations; net rotation | Report them; compare only identical settings; or use manual windows. |
| Missing/late samples | Gaps | Quality report; gaps > 0.1 s are left as NaN. |

## G6. Hypotheses worth testing (all **[HYPOTHESIS]** until validated)

Do not treat any of these as findings. They are *questions the data can help answer*, each with a way to check:

1. **Edge change appears as a roll-rate peak** shortly before the yaw-rate peak. *Check:* does the sign of roll rate flip between consecutive turns? Does its peak come before the yaw peak in most turns? Compare with video of the edge change.
2. **The yaw-rate peak occurs around the middle of the turn window.** The tool reports `yaw-peak phase` (0–1). *Check:* is it consistently near 0.5? Is that the same moment a coach calls the apex on video? (The synthetic data has 0.5 *by construction* — it proves nothing about skis.)
3. **More consistent skiers show smaller turn-to-turn variation** in peak rate and duration. *Check:* CV across turns in a session vs. across experience levels — with enough skiers and sessions.
4. **Left and right turns differ** (stance, binding, wake side). *Check:* the consistency table's left/right groups; mind the mount sign conventions.
5. **Higher speed / shorter rope → higher peak rates and shorter turns.** *Check:* that is a confounder before it is a result (G7).

**Validation against video.** Film the run at 60 fps or more. Create a shared event the IMU and camera both see: a sharp tap or stomp on the ski at the start (an acceleration spike in the data, a visible impact on video). Align the clocks on that event, then compare IMU-detected turn start/peak/end with turn phases marked by a coach or by you from video. If the timing differences are small and consistent, the detector is measuring something real; if not, change the definition. Only after this can you say a gyro feature "is" a phase.

## G7. Confounders — what can make two sessions differ without your technique changing

* **Boat speed** and **rope length**: change how fast the ski must rotate to get around a buoy.
* **Water, wake and wind**: change loads, impacts and the chatter.
* **Course position / which buoy**: later turns may differ from earlier ones. Compare matching turns or all turns, not a mix.
* **Fatigue and warm-up**: successive turns are not independent samples.
* **Sensor mounting and calibration**: even a 3° tilt moves rotation between axes.
* **Filter and thresholds**: change numbers without changing the skier.
* **Equipment** (ski, fin, binding position).

The dashboard lists every recorded difference when you compare two sessions. If a difference is **not recorded** (wind, fatigue), it can still be there — write it in the notes.

## G8. Statistics for few turns

* With ~6 turns per run, treat means as **rough**. The comparison page gives a 95 % **Welch t interval** for the difference of means and an effect size (Hedges' g). This is **not** a bootstrap: a percentile bootstrap tested at 6 turns per group covered the true value only ~89 % of the time, the Welch interval ~96 % (in simulation with bell-shaped data).
* The interval assumes roughly bell-shaped, independent turns. Successive turns on one pass are **not fully independent**, so the interval is optimistic.
* **If the interval includes 0**, the data cannot distinguish the sessions from noise. **If it excludes 0**, the samples differ — it says nothing about *why*.
* Choose the metric *before* looking. Testing many metrics will turn up a "significant" one by chance.
* **Measure your own noise floor first:** record two sessions under identical conditions and see how much the metrics differ. That spread is the smallest change you can claim to detect.
* Do not describe a bigger peak rate as "better". You need an independent measure of effectiveness (buoy approach, exit speed, coach rating) to link measurements to quality.

## G9. How to write a result honestly

> "In session 2 (18.25 m rope, 52 km/h, sensor mount ID 3f9a), left turns (n = 6) had mean peak yaw rate 171 ± 26 deg/s (SD), 15 Hz zero-phase low-pass, yaw-channel thresholds 40/20/100 deg/s. **[MEASURED → CALCULATED]**. Session 1 differed in rope length, so no like-for-like comparison was made."

Keep three lists in the write-up: **measured**, **calculated/estimated**, **hypothesised** — and the settings behind every number.

## G10. Improvements, in order of value

1. **A self-contained logger** (battery, storage on a board with more RAM and an SD slot). Required for anything the skier carries. The Python tools already read this CSV format; a new firmware needs the same columns (or small parser changes). I have not tested any specific board with this chip.
2. **Waterproof, rigid housing and a reproducible mount.**
3. **Boat speed** (GPS) and, if possible, **rope load**, to remove the biggest confounders.
4. **Video with a shared sync event** for validation (G6).
5. **Higher rate (200 Hz)** only after test 6 shows timing headroom, with the matching DLPF setting.
6. **Magnetometer-based heading** — not recommended on a boat (metal, motors).
7. A second IMU on the skier's body, to separate ski motion from body motion.


---

## Appendix: row checksum (firmware 1.1) - why and how

**Why.** On the first real 60 s bench test about 6 lines per minute arrived damaged over USB, and at least one row had
digits changed in the sequence number and timestamp but still *looked* like a valid number. A plain "does it parse?" check
cannot catch that.

**What.** Firmware 1.1 adds a last column, `crc`: two hex digits, the CRC-8 (polynomial 0x07, start 0; test value
`crc8("123456789") = 0xF4`) of all characters of the row before the final comma. The logger and the analysis recompute it;
a mismatch means the row is damaged, so it is **discarded and counted** (`crc_failures` in the `.meta.json`, "failed the
checksum" in the data-quality report) instead of being trusted. A checksum detects damage; it does not repair it - the
lost rows are still lost, so a cable/port fix is still the real cure.

**Old files.** Recordings made with firmware 1.0 (16 columns, no checksum) still load. They get a note, and the quality
report instead flags places where the time step disagrees with the sequence number (a likely damaged digit).

**Verified here:** firmware simulation (every simulated row verifies; Python and C++ agree), a test that damages 30 rows and
checks all 30 are caught, and an Uno compile (28,676 B flash, 1,238 B RAM). **Not yet verified:** on real hardware.
