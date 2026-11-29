# SkiIMU RP2040 logger: setup guide (firmware 2.0)

Written 2026-10-31. Parts: SparkFun Thing Plus - RP2040 (DEV-17745), SparkFun ICM-20948 breakout, Qwiic cable, 850 mAh LiPo (PRT-13854), Adafruit 559 button, green + red 5 mm LEDs, resistors, USB-C data cable.

Status labels: **[COMPILED]** = built with the real toolchain (arduino-pico 6.3.2, SparkFun ICM-20948 library 1.3.2): 106 KB flash, 206 KB RAM of 262 KB. **[TESTED ON PC]** = the row format/checksums and `pull_runs.py` were tested in software against your `ski_core.py`. **Nothing has run on the real board yet.**

---

## 1. Do this first, on the bench, with no battery plugged in

Build and test everything powered from USB only. Plug the battery in at step 5.

## 2. Wiring

### IMU
Qwiic cable from the IMU's Qwiic socket to the Thing Plus Qwiic socket. That's it: power (3.3 V), GND, SDA (GPIO 6) and SCL (GPIO 7) all go through the cable. The IMU keeps address 0x69. The board's fuel gauge (0x36) is on the same bus; there's no conflict.

> The Uno wiring (VIN to 5 V, A4/A5) is gone. Don't connect 5 V to anything on this board: **all pins are 3.3 V.**

### Button (Adafruit 559)
The back has 5 tabs: **C** (common), **NO** (normally open), **NC** (normally closed), and the LED ring's **+** and **−**.

| Button tab | Goes to Thing Plus pin | Why |
|---|---|---|
| **C** | **GND** | |
| **NO** | **GPIO 18** | Pressing connects 18 to GND. The board's internal pull-up keeps the pin high otherwise, so you don't need a resistor. |
| NC | nothing | |
| LED ring **+** | **GPIO 19** (optional) | The ring has a built-in resistor and is rated 3–6 V. At 3.3 V it may be dim; if it's too dim, ignore it. It copies the green LED. |
| LED ring **−** | **GND** | |

### LEDs (5 mm)
Each LED: **GPIO pin → resistor → LED long leg (+); LED short leg (−) → GND.**

| LED | Pin | Resistor |
|---|---|---|
| Green | **GPIO 20** | **100 Ω** to start. A 330 Ω resistor on a 3.3 V pin can make a bright green LED (forward voltage about 3 V) almost invisible. |
| Red | **GPIO 21** | **220–330 Ω** |

These values are a rule of thumb, not measured: check them in daylight on the bench. The firmware sets these pins to 12 mA drive; with 100 Ω and a 3 V green LED the current is about 3 mA, so you are well inside the limit.

All GND wires can go to any GND pin on the board.

## 3. Install the software (once)

1. Arduino IDE → **File → Preferences → Additional boards manager URLs**, add:
   `https://github.com/earlephilhower/arduino-pico/releases/download/global/package_rp2040_index.json`
2. **Tools → Board → Boards Manager**, search **"Raspberry Pi Pico/RP2040"** by **Earle F. Philhower**, Install. (Don't use "Arduino Mbed OS RP2040": the firmware's file storage needs the Philhower core. It compiled with version 6.3.2.)
3. The SparkFun ICM-20948 library (1.3.2) is already installed from the Uno work.
4. Copy the new files (already on your PC):
   - `SkiIMU\arduino\SkiIMU_RP2040\SkiIMU_RP2040.ino` + `rowfmt.h` (same folder)
   - `SkiIMU\python\pull_runs.py`

## 4. Upload

1. Plug the board in with the USB-C **data** cable.
2. **Tools → Board → Raspberry Pi Pico/RP2040/RP2350 → SparkFun Thing Plus RP2040**.
3. **Tools → Flash Size → "16MB (Sketch: 1MB, FS: 15MB)"**. **This setting is required.** Without it there's no storage, and the red LED fast-blinks `flash_filesystem_missing`.
4. **Tools → Port →** the new COM port.
5. Click **Upload**. **The first time only:** if the IDE can't find the board, unplug it, **hold BOOT**, plug it back in, release BOOT. It shows up as a drive called **RPI-RP2**. Click Upload again. After that, normal uploads work.
6. Re-uploading the sketch **does not** erase the saved runs.

## 5. First power-up check

1. Open the Serial Monitor (any baud rate, **Newline**). You should see:
   `# BOOT SkiIMU_RP2040 fw=2.0` and `# READY imu=OK ...` (unlike the Uno, the board doesn't reset when the port opens; it prints this banner whenever a program connects).
2. Both LEDs blink once at power-on (a lamp test). Then the **red slow flash** means "not calibrated".
3. Send `STATUS`: check `imu=OK`, `storage_total_kb≈15000`, a `LIVE` reading (|a| ≈ 1 g), and `battery=fuel_gauge_not_answering` (no battery yet, which is normal).
4. Test the button: short press → green fast blink (calibrating, keep it still) → green slow flash (ready). Press → green solid (recording). Short press → green blinks off briefly (a mark). Hold 2 s → green + red on (saving) → 3 green blinks (saved). Send `LIST` to see `s1001.csv`.

## 6. Battery and charging

**Plugging in:** the JST connector only fits one way. **Before the first plug-in, check the polarity:** the board's battery connector has **+** and **−** printed next to it. The **red** wire must go to **+**. A reversed battery can destroy the board. Don't force a plug that won't go in easily.

**Charging:** leave the battery plugged into the board, then plug USB-C into a computer or a USB phone charger. The board's MCP73831 charger charges at **500 mA**, so an empty 850 mAh cell takes about **2 hours** (estimate). The charger stops by itself when the battery is full. The firmware keeps running while it charges. `STATUS` shows `battery_v` and `battery_pct` (the pct reading from the fuel gauge needs a few charge cycles to become accurate).

**LiPo safety (important near water and in a sealed case):**
- Charge at room temperature, on a hard surface, while you're around. Not in a closed bag, not in the sun, not in a cold car.
- Don't charge a battery that is puffed up, damaged or got wet. Retire it.
- Don't let the wires short. (Clip the wires one at a time if you ever cut them. SparkFun's guide shows this.)
- The cell is "protected" (it has a protection circuit), but that is a backup, not a reason to skip the rules above.

**Battery life (estimate, not measured):** the board draws about 24 mA idle (per SparkFun); with the IMU and LEDs, about 30–35 mA total → **about 24 hours** on 850 mAh. A day on the water should be fine. Measure the real number: leave it recording/idling and check `battery_pct`.

**There's no on/off switch** on this board. Options:
- v1: unplug the battery connector inside the case when you're done.
- Later: a small switch between the **EN** pin and **GND** (closed = off) turns off the 3.3 V regulator. A waterproof one needs another hole in the case. Not built or tested yet.

## 7. Using it on the water

| You do | LEDs |
|---|---|
| Power on (ski still on the dock) | red slow flash = not calibrated |
| **Press once**, then don't touch it. It waits 1 s, then measures for 3 s | green fast blink |
| Calibrated | green slow flash = ready |
| **Press** at the start of a pass | **green solid = recording** |
| **Press** during the run (optional): adds a `# MARK` to the file | green blinks off briefly |
| **Hold 2 s** at the end of the lake | green+red = saving (a few seconds), then 3 green blinks |
| Next pass: press to start again (same calibration) | |
| Hold 2 s while ready = calibrate again | |
| **Red fast blink** = problem (ski moved while calibrating, IMU cable, storage full). Press to try again. `STATUS` over USB says which. | |

- **One run can be up to 70 s.** After that it stops and saves by itself (`reason=buffer_full`). A 30 s run is about 300 KB; 15 MB holds about 50 of them.
- **Change from the plan:** the run is kept in RAM and saved to flash when it stops, not written during the run. Writing flash pauses the chip long enough to drop samples at 100 Hz. **The trade-off: if the battery dies or you unplug it while green is solid, you lose that run** (only that one).
- Recalibrate if the temperature changes a lot (out of a warm car into cold water).

## 8. Getting the runs onto the PC

1. Plug in USB. Close the Serial Monitor, the dashboard's logger, and anything else using the port.
2. In the `SkiIMU` folder: `python python/pull_runs.py`
   - Copies each run to `data/raw/RP2040_s1001.csv` and checks the file CRC-32, every row's checksum, and the row count against `SESSION_STOP`.
   - `--delete` also deletes each run from the board **after** its copy passed every check. A copy that fails is never deleted.
   - `--list` only shows what's on the board.
3. Open the dashboard as before. Type rope length, speed, etc. in the notes form.

## 9. Bench tests for the new board (add to the bench log)

1. Step 5 above (boot, STATUS, button flow, LIST).
2. **Timing:** record 60 s still with the button → pull → dashboard quality OK; `missed=0`; check `max_work_us` in `SESSION_STOP` (should be far below 10,000).
3. **Live vs saved:** run `python python/serial_logger.py`, `calibrate`, `start`, wait, `stop`. The board sends rows live **and** saves the file. Pull the file and compare it with the logger's copy: they should be identical except for message lines.
4. **Power loss:** start a run, unplug USB (no battery). Plug back in, `LIST`: the earlier runs must still be there.
5. **Auto-stop:** record for more than 70 s → `reason=buffer_full`, and the file is saved.
6. **Battery:** run from the battery only, with USB unplugged, for a full test session; afterwards check `battery_pct`.
7. Redo Part F tests 3, 5, 8 (axes) and 14 with the new board in its case.

## 10. Serial commands (USB)

`HELP`, `STATUS`, `CALIBRATE`, `START`, `STOP`, `MARK`, `INIT`, `LIST`, `SEND <name>`, `DELETE <name>`. Not case sensitive. `LIST`/`SEND`/`DELETE` are refused while recording.

## 11. Pin summary

| Thing Plus | Connects to |
|---|---|
| Qwiic socket | ICM-20948 (Qwiic cable) |
| GPIO 18 | button NO |
| GPIO 19 | button ring LED + (optional) |
| GPIO 20 | 100 Ω → green LED + |
| GPIO 21 | 220–330 Ω → red LED + |
| GND | button C, ring −, both LED − |
| JST | 850 mAh LiPo (red = +) |
| USB-C | upload, charging, pulling runs |
