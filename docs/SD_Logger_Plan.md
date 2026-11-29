# SkiIMU on-water logger: plan and notes (SD card + button)

Status: **PLAN ONLY. No code written, nothing tested on hardware.** Written 2026-10-26 from the design discussion.
Related: docs/GUIDE.md (USB bench system, firmware 1.1), Step2 pressure-sensor notes (project doc).

## 1. Why this exists
- On the water the logger cannot be tethered by a USB cable (safety, and the Uno cannot store a run: 2 KB RAM).
- Bench results so far (USB version, firmware 1.1): the last two 60 s runs were clean (0 bad lines, 0 checksum failures, missed=0). An earlier run lost STOP and ~6 rows/min of data over USB. An SD logger avoids the USB link during a run.
- The analysis software only needs the CSV, so the SD version must write the **same CSV format** (header ending in `,crc`, `# SESSION_START`, `# CAL`, `# SESSION_STOP` lines, CRC-8 on every row).
- The `.meta.json` is made by the PC logger. With SD there is none; the dashboard form lets you type rope length, speed and notes after loading a file.

## 2. Decisions made
| Topic | Decision |
|---|---|
| Boat GPS (ZeroOff) alignment | **Dropped.** No data export is available. The course is found from the six turns in the data itself. |
| Starting a run | Button on the ski. Press 1 = calibrate (ski still on the dock). Press 2 = start recording. |
| Runs | About 30 s each, one file per run, stopped at each end of the lake. About 270 KB per run. |
| Auto-stop | 10 minutes as a safety net (user OK with this). Possible shorter auto-stop (about 45 s) as a setting: undecided. |
| LEDs | Two: green and red. |
| Prototype board | A new board will be bought (not the Uno). Name of board and SD adapter: **TBD**. |
| Case | 3D-printed, sealed. Conformal coating on the circuit board. |

## 3. Button behavior (draft)
| State | Short press | Hold 2 s |
|---|---|---|
| Not calibrated (just powered on) | Calibrate for 3 s (ski still) | nothing |
| Calibrated, ready | **Start a new recording** (new numbered file) | Calibrate again |
| Recording | Write a marker line (`# MARK`) | **Stop**, write `# SESSION_STOP`, close file |
| Any state, 10 min no stop | Auto-stop and close the file | |

One calibration is reused for the next runs until power-off or a new calibration.

## 4. LED signals (draft). GREEN SOLID = RECORDING
| LED | Pattern | Meaning |
|---|---|---|
| Green | Slow blink | Calibrated and **ready** (press to start) |
| Green | Fast blink | **Calibrating**, keep the ski still |
| Green | **Solid** | **RECORDING** |
| Green | Brief off-flash | Marker saved |
| Green | 3 quick blinks, then slow blink | Recording stopped, file saved |
| Red | Slow blink | **Not calibrated**, press to calibrate |
| Red | Fast blink | **Problem**: ski moved during calibration (try again), no SD card, card full, or sensor not found |
| Red | Off | OK |

## 5. Safety and reliability rules
- Ignore button presses for the first moment of calibration (no accidental restart).
- If the ski moves during calibration: red fast blink, wait for another press. Never record with a bad bias.
- Flush the file to the card regularly, so a power loss costs seconds, not the run. The analysis already handles a file with no `# SESSION_STOP`.
- Never overwrite an old file; each run gets its own numbered file.
- Keep the CRC-8 on every row (it also catches bad SD writes).
- Record button events in the file as `# BUTTON ...` / `# MARK` lines so the analysis has "calibration finished" and "run start" references.

## 6. Hardware concerns (not yet verified)
1. **Arduino Uno + SD is risky:** 2 KB RAM, the sketch already uses about 1.2 KB, an SD library needs roughly half a KB, and card writes can pause tens of ms at 100 Hz. Use a board with more RAM (example: Adafruit Feather RP2040 Adalogger, microSD, 3.3 V, about $15). Check pins and the SD library for whichever board is chosen **before** writing the sketch.
2. **Conformal coating is not waterproofing.** The case seal is. FDM prints leak through the layers: use a gasket or O-ring lid, seal or epoxy-coat the print, and do a submerged tissue test before putting the electronics in. Do not coat the SD slot, connectors or button contacts.
3. **SD card slot is a weak point** (vibration, opening the case to read it). Consider a way to copy files without opening the case.
4. **Power:** small LiPo, a way to charge or switch without opening the case, a battery-life estimate.
5. **Button:** must be reliably pressable with a wet or gloved hand (user says reachable on the ski). Debounce in firmware.

## 7. Open questions
- Exact board and SD adapter?
- Auto-stop at 10 min only, or also a shorter (about 45 s) auto-stop with hold-to-stop as an override?
- Where on the ski will the case mount, and how will the sensor axes be oriented (needed for the mounting calibration)?
- Step 2: photos and measurements of the Reflex binding and plate for the pressure-sensor design.

## 8. Work still to do
1. Pick the board; check RAM, pins and SD library.
2. Port the sketch (same CSV format, button state machine, LEDs, SD writes with regular flush).
3. Test on the bench: all states, file closing on power loss, a 10 minute soak test, timing (`max_work_us` margin, no dropped samples during card writes).
4. Add a "find the course in a longer file" step to the analysis and the time-of-peak-acceleration metric (user: rope loads after the buoy).
5. Build and water-test the case (tissue test first).
