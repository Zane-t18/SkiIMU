/*
  SkiIMU_RP2040.ino   (firmware v2.0)

  On-water logger: SparkFun Thing Plus - RP2040 + SparkFun ICM-20948 (Qwiic),
  one waterproof button, a green LED, a red LED, LiPo battery.
  Each run is saved as its own CSV file in the board's 16 MB flash. At home the
  files are copied to the PC with python/pull_runs.py.

  The CSV is the SAME format as firmware v1.1 on the Uno (same columns, same
  "# " message lines, same CRC-8 row checksum), so the dashboard reads it unchanged.

  ---------------------------------------------------------------------------
  HOW A RUN IS RECORDED  (and why)
  ---------------------------------------------------------------------------
  * While recording, samples are kept in RAM (raw sensor words, 27 bytes each).
    Nothing is written to flash during the run. WHY: erasing a flash sector
    stalls the RP2040 for tens of milliseconds, which would drop samples at
    100 Hz. RAM holds MAX_RUN_S seconds (default 70 s).
  * When the run stops (button hold, serial STOP, buffer full, or sensor lost),
    the whole run is converted to CSV text and written to /runs/sNNNN.csv.
    The green+red LEDs flash together while it saves (a few seconds).
  * COST of this choice: if the battery dies DURING a run, that run is lost.
    Runs already saved are safe.
  * If a computer has the USB serial port open, every row is ALSO sent live over
    USB, exactly like the Uno version, so python/serial_logger.py still works
    for bench tests (and you can compare the live file with the saved file).

  ---------------------------------------------------------------------------
  BUTTON  (button between GPIO 18 and GND)
  ---------------------------------------------------------------------------
    State                    Short press              Hold 2 s
    Not calibrated           calibrate (3 s, still)   -
    Calibrated, ready        START a new run          calibrate again
    Recording                write a "# MARK" line    STOP and save
    Problem (red fast)       try again                -
  A press is ignored while calibrating or saving. Calibration starts 1 s after
  you let go, so the press itself does not shake the measurement.

  ---------------------------------------------------------------------------
  LEDS
  ---------------------------------------------------------------------------
    Green slow blink   calibrated and READY (press to start)
    Green fast blink   CALIBRATING - keep the ski still
    Green SOLID        RECORDING
    Green short off    marker saved
    Green+red flashing saving the run to flash - do not power off
    Green 3 blinks     run saved
    Red slow blink     not calibrated - press to calibrate
    Red fast blink     PROBLEM: ski moved during calibration, IMU not found,
                       storage full, or save failed (USB STATUS says which)
  The LED ring in the button (optional, GPIO 19) copies the green LED.
  The small blue LED on the board (GPIO 25) also copies the green LED.

  ---------------------------------------------------------------------------
  SERIAL COMMANDS (USB, any baud; Serial Monitor line ending "Newline")
  ---------------------------------------------------------------------------
    HELP, STATUS, CALIBRATE, START, STOP, MARK, INIT      as on the Uno (+MARK)
    LIST                 list the saved runs
    SEND <name>          send one file (used by pull_runs.py)
    DELETE <name>        delete one file (pull_runs.py --delete does this after
                         checking the copy)

  BOARD SETUP (Arduino IDE):
    Boards Manager URL: https://github.com/earlephilhower/arduino-pico/releases/download/global/package_rp2040_index.json
    Board:  "SparkFun Thing Plus RP2040"  (Raspberry Pi Pico/RP2040/RP2350 by Earle Philhower)
    Tools > Flash Size: "16MB (Sketch: 1MB, FS: 15MB)"   <- REQUIRED, or nothing can be saved
  LIBRARY: "SparkFun 9DoF IMU Breakout - ICM 20948 - Arduino Library" v1.3.2
*/

#include <Wire.h>
#include <LittleFS.h>
#include "hardware/gpio.h"
#include "ICM_20948.h"
#include "rowfmt.h"

// ============================================================================
// 1. USER SETTINGS
// ============================================================================
#define FW_VERSION            "2.0"
#define SAMPLE_RATE_HZ        100UL
#define AD0_VAL               1          // 1 -> IMU at 0x69 (default), 0 -> 0x68
#define MAX_RUN_S             70UL       // RAM holds this many seconds; then auto-stop + save
#define FIRST_SESSION_ID      1001UL     // RP2040 runs are numbered from 1001 (Uno runs were 1, 2, 3 ...)

// Pins (GPIO numbers = the numbers printed on the board)
#define PIN_BUTTON            18         // button NO contact; button C contact -> GND
#define PIN_RING_LED          19         // button LED ring "+" (ring "-" -> GND). Optional.
#define PIN_LED_GREEN         20         // -> resistor -> green LED (+, long leg) ; LED (-) -> GND
#define PIN_LED_RED           21         // -> resistor -> red LED   (+, long leg) ; LED (-) -> GND
#define PIN_LED_BOARD         25         // blue LED on the board

#define HOLD_MS               2000UL     // hold this long = "hold"
#define SHORT_MAX_MS          1000UL     // released before this = "short press"
#define DEBOUNCE_MS           30UL
#define CAL_SETTLE_MS         1000UL     // wait after the press before calibrating

// Same sensor settings as v1.1 (see docs/GUIDE.md A3)
#define ACC_FULL_SCALE        gpm16
#define GYR_FULL_SCALE        dps2000
#define ACC_FS_G_TEXT         "16"
#define GYR_FS_DPS_TEXT       "2000"
#define ACC_DLPF_CFG          acc_d23bw9_n34bw4
#define GYR_DLPF_CFG          gyr_d23bw9_n35bw9
#define ACC_DLPF_HZ_TEXT      "23.9"
#define GYR_DLPF_HZ_TEXT      "23.9"

#define CAL_DURATION_MS       3000UL
#define CAL_MAX_GYR_STD_DPS   0.6f
#define CAL_MAX_GYR_BIAS_DPS  15.0f
#define CAL_ACC_MAG_TOL_G     0.10f
#define SENSOR_LOST_LIMIT     100

// ============================================================================
// 2. TYPES AND GLOBALS
// ============================================================================
#define IMU_WIRE Wire1                   // Qwiic connector = I2C1 on GPIO 6 (SDA) / 7 (SCL)
const uint32_t SAMPLE_INTERVAL_US = 1000000UL / SAMPLE_RATE_HZ;
const uint32_t LATE_LIMIT_US      = SAMPLE_INTERVAL_US + SAMPLE_INTERVAL_US / 2;
const uint32_t MAX_SAMPLES        = MAX_RUN_S * SAMPLE_RATE_HZ;
const uint8_t  FUEL_GAUGE_ADDR    = 0x36;  // MAX17048 on the board, same I2C bus

const uint8_t FLAG_IMU_ERROR = 1, FLAG_MAG_INVALID = 2, FLAG_ACC_SAT = 4, FLAG_GYR_SAT = 8, FLAG_LATE = 16;

// One stored sample: raw sensor words, converted to units only when the file is written.
struct __attribute__((packed)) RawSample {
  uint32_t t_us;          // since the first sample of the run
  int16_t  acc[3], gyr[3], mag[3], tmp;
  uint8_t  flags;
  uint16_t missed;        // cumulative skipped slots at this sample
};
RawSample runBuf[MAX_SAMPLES];

// The library's unit conversions are 'protected'; this makes them usable so the
// numbers are converted with EXACTLY the same formulas as on the Uno.
class SkiICM : public ICM_20948_I2C {
 public:
  using ICM_20948::getAccMG;
  using ICM_20948::getGyrDPS;
  using ICM_20948::getMagUT;
  using ICM_20948::getTempC;
};
SkiICM myICM;

enum State : uint8_t { ST_NOT_CAL, ST_CAL_WAIT, ST_CALIBRATING, ST_READY, ST_RECORDING, ST_PROBLEM };
State state = ST_NOT_CAL;
const char *problemText = "";            // why we are in ST_PROBLEM (for STATUS)

bool     imuReady = false;
bool     fsReady  = false;
uint32_t nextSampleUs = 0, lastReadUs = 0, firstReadUs = 0;

// session bookkeeping
uint32_t sessionId = 0, seqNumber = 0, missedTotal = 0, errorRows = 0, consecErrors = 0, maxWorkUs = 0;
uint32_t sessionStartMs = 0;
bool     startedByButton = false;
char     sessionHeader[3][400];          // SESSION_START, START_BY and CAL lines (also go in the file)
#define  MAX_MARKS 64
uint32_t markSeq[MAX_MARKS];
uint8_t  nMarks = 0;
bool     liveEcho = false;               // a computer is listening: send rows live too

// calibration
bool     calValid = false;
float    calBias[3], calStd[3], calAcc[3], calTempC;
uint32_t calAtMs = 0, calN = 0, calErrors = 0, calStartMs = 0, calWaitStartMs = 0;
float    calMean[3], calM2[3], calAccSum[3], calTempSum;
bool     calStartedFromButton = false;

// button
bool     btnStable = false, btnLastRaw = false, holdFired = false;
uint32_t btnChangeMs = 0, btnDownMs = 0;

// LED effects
uint32_t effectUntilMs = 0;
uint8_t  effect = 0;                     // 1 = mark flash, 2 = saved (3 blinks)

// serial
#define CMD_BUF_SIZE 48
char     cmdBuf[CMD_BUF_SIZE];
uint8_t  cmdLen = 0;
bool     cmdOverflow = false, wasConnected = false;

// ============================================================================
// 3. HELPERS
// ============================================================================
void msg(const char *s) { if (Serial) { Serial.print("# "); Serial.println(s); } }

// Format a message with printf-style arguments (only sent if a computer is listening)
void msgf(const char *fmt, ...) {
  if (!Serial) return;
  char b[300];
  va_list ap; va_start(ap, fmt); vsnprintf(b, sizeof b, fmt, ap); va_end(ap);
  Serial.print("# "); Serial.println(b);
}

uint32_t loadLastSessionId() {
  if (!fsReady) return FIRST_SESSION_ID - 1;
  File f = LittleFS.open("/session_id.txt", "r");
  if (!f) return FIRST_SESSION_ID - 1;
  uint32_t v = (uint32_t)f.parseInt();
  f.close();
  return (v >= FIRST_SESSION_ID - 1) ? v : FIRST_SESSION_ID - 1;
}

void saveLastSessionId(uint32_t id) {
  if (!fsReady) return;
  File f = LittleFS.open("/session_id.txt", "w");
  if (f) { f.print(id); f.close(); }
}

// Battery: MAX17048 fuel gauge. Returns false if it does not answer.
bool readBattery(float &volts, float &pct) {
  uint8_t raw[4];
  for (uint8_t i = 0; i < 2; i++) {
    IMU_WIRE.beginTransmission(FUEL_GAUGE_ADDR);
    IMU_WIRE.write(i == 0 ? 0x02 : 0x04);            // 0x02 VCELL, 0x04 SOC
    if (IMU_WIRE.endTransmission(false) != 0) return false;
    if (IMU_WIRE.requestFrom(FUEL_GAUGE_ADDR, (uint8_t)2) != 2) return false;
    raw[2 * i] = IMU_WIRE.read(); raw[2 * i + 1] = IMU_WIRE.read();
  }
  volts = ((raw[0] << 8) | raw[1]) * 78.125e-6f;     // datasheet: 78.125 uV per bit
  pct   = raw[2] + raw[3] / 256.0f;                  // datasheet: 1/256 % per bit
  return true;
}

void setProblem(const char *why) {
  state = ST_PROBLEM;
  problemText = why;
  msgf("ERROR %s", why);
}

void setLeds(bool g, bool r) {
  digitalWrite(PIN_LED_GREEN, g); digitalWrite(PIN_RING_LED, g); digitalWrite(PIN_LED_BOARD, g);
  digitalWrite(PIN_LED_RED, r);
}

void updateLeds() {
  uint32_t ms = millis();
  bool slow = (ms % 1000) < 150;          // short flash once a second (easy on the battery)
  bool fast = (ms / 100) % 2;
  if (effect && (int32_t)(effectUntilMs - ms) > 0) {
    if (effect == 1) { setLeds(false, false); return; }                       // marker: green off briefly
    if (effect == 2) { setLeds(((effectUntilMs - ms) / 150) % 2, false); return; }  // saved: 3 blinks
  }
  effect = 0;
  switch (state) {
    case ST_NOT_CAL:     setLeds(false, slow); break;
    case ST_CAL_WAIT:
    case ST_CALIBRATING: setLeds(fast, false); break;
    case ST_READY:       setLeds(slow, false); break;
    case ST_RECORDING:   setLeds(true, false); break;
    case ST_PROBLEM:     setLeds(false, fast); break;
  }
}

// ============================================================================
// 4. IMU
// ============================================================================
bool configureImu() {
  myICM.setSampleMode((ICM_20948_Internal_Acc | ICM_20948_Internal_Gyr), ICM_20948_Sample_Mode_Continuous);
  if (myICM.status != ICM_20948_Stat_Ok) return false;
  ICM_20948_fss_t fss; fss.a = ACC_FULL_SCALE; fss.g = GYR_FULL_SCALE;
  myICM.setFullScale((ICM_20948_Internal_Acc | ICM_20948_Internal_Gyr), fss);
  if (myICM.status != ICM_20948_Stat_Ok) return false;
  ICM_20948_dlpcfg_t dlp; dlp.a = ACC_DLPF_CFG; dlp.g = GYR_DLPF_CFG;
  myICM.setDLPFcfg((ICM_20948_Internal_Acc | ICM_20948_Internal_Gyr), dlp);
  if (myICM.status != ICM_20948_Stat_Ok) return false;
  myICM.enableDLPF(ICM_20948_Internal_Acc, true);
  if (myICM.status != ICM_20948_Stat_Ok) return false;
  myICM.enableDLPF(ICM_20948_Internal_Gyr, true);
  return myICM.status == ICM_20948_Stat_Ok;
}

// One burst read into a RawSample. Same checks as v1.1. Never invents data.
bool readImu(RawSample &r) {
  r.flags = 0;
  myICM.getAGMT();
  if (myICM.status != ICM_20948_Stat_Ok) { r.flags |= FLAG_IMU_ERROR; return false; }
  const ICM_20948_AGMT_t &a = myICM.agmt;
  if (a.acc.axes.x == a.acc.axes.y && a.acc.axes.y == a.acc.axes.z && a.acc.axes.z == a.gyr.axes.x &&
      a.gyr.axes.x == a.gyr.axes.y && a.gyr.axes.y == a.gyr.axes.z) { r.flags |= FLAG_IMU_ERROR; return false; }
  r.acc[0] = a.acc.axes.x; r.acc[1] = a.acc.axes.y; r.acc[2] = a.acc.axes.z;
  r.gyr[0] = a.gyr.axes.x; r.gyr[1] = a.gyr.axes.y; r.gyr[2] = a.gyr.axes.z;
  r.mag[0] = a.mag.axes.x; r.mag[1] = a.mag.axes.y; r.mag[2] = a.mag.axes.z;
  r.tmp = a.tmp.val;
  for (int i = 0; i < 3; i++) {
    if (r.acc[i] == 32767 || r.acc[i] == -32768) r.flags |= FLAG_ACC_SAT;
    if (r.gyr[i] == 32767 || r.gyr[i] == -32768) r.flags |= FLAG_GYR_SAT;
  }
  bool hofl = (a.magStat2 & 0x08) != 0;
  bool allZero = (r.mag[0] == 0 && r.mag[1] == 0 && r.mag[2] == 0);
  if (hofl || allZero) r.flags |= FLAG_MAG_INVALID;
  return true;
}

void toUnits(const RawSample &r, float acc[3], float gyr[3], float mag[3], float &tempC) {
  for (int i = 0; i < 3; i++) {
    acc[i] = myICM.getAccMG(r.acc[i]) / 1000.0f;     // library gives milli-g
    gyr[i] = myICM.getGyrDPS(r.gyr[i]);
    mag[i] = myICM.getMagUT(r.mag[i]);
  }
  tempC = myICM.getTempC(r.tmp);
}

bool initImu() {
  imuReady = false;
  for (uint8_t attempt = 1; attempt <= 3; attempt++) {
    myICM.begin(IMU_WIRE, AD0_VAL);
    if (myICM.status == ICM_20948_Stat_Ok) break;
    msgf("IMU init attempt %u failed: %s", attempt, myICM.statusString());
    delay(200);
  }
  if (myICM.status != ICM_20948_Stat_Ok) { msg("ERROR IMU not found. Check the Qwiic cable and AD0_VAL/address."); return false; }
  if (!configureImu()) { msgf("ERROR IMU configuration failed: %s", myICM.statusString()); return false; }
  delay(100);
  RawSample probe;
  if (!readImu(probe)) { msg("ERROR IMU initialised but test read failed or returned garbage."); return false; }
  imuReady = true;
  return true;
}

// ============================================================================
// 5. CALIBRATION
// ============================================================================
void requestCalibration(bool fromButton) {
  if (state == ST_RECORDING) { msg("ERROR cannot CALIBRATE while recording. Send STOP first."); return; }
  if (state == ST_CALIBRATING || state == ST_CAL_WAIT) { msg("WARN calibration already running."); return; }
  if (!imuReady && !initImu()) { setProblem("imu_not_found"); return; }
  calStartedFromButton = fromButton;
  calWaitStartMs = millis();
  state = ST_CAL_WAIT;                    // wait CAL_SETTLE_MS (button) so the press does not shake it
  if (!fromButton) calWaitStartMs -= CAL_SETTLE_MS;
}

void beginCalibration() {
  calN = 0; calErrors = 0; calTempSum = 0;
  for (int i = 0; i < 3; i++) { calMean[i] = 0; calM2[i] = 0; calAccSum[i] = 0; }
  calStartMs = millis();
  nextSampleUs = micros();
  state = ST_CALIBRATING;
  msgf("CAL_START keep the ski completely still for %lu s...", CAL_DURATION_MS / 1000UL);
}

void calFail(const char *why) {
  msgf("CAL_FAIL reason=%s%s", why, calValid ? " (previous calibration kept for serial START; press button to retry)" : " (no valid calibration yet)");
  if (calStartedFromButton) { state = ST_PROBLEM; problemText = why; }   // red fast: never record with a bad bias
  else state = calValid ? ST_READY : ST_NOT_CAL;
}

void finishCalibration() {
  const uint32_t expected = (CAL_DURATION_MS * SAMPLE_RATE_HZ) / 1000UL;
  if (calN < (expected * 8UL) / 10UL) { calFail("too_few_valid_samples"); return; }
  float sdv[3], accMean[3];
  for (int i = 0; i < 3; i++) { sdv[i] = sqrtf(calM2[i] / (float)(calN - 1)); accMean[i] = calAccSum[i] / (float)calN; }
  float accMag = sqrtf(accMean[0] * accMean[0] + accMean[1] * accMean[1] + accMean[2] * accMean[2]);
  for (int i = 0; i < 3; i++) {
    if (sdv[i] > CAL_MAX_GYR_STD_DPS)             { calFail("ski_was_moving_gyro_noisy"); return; }
    if (fabsf(calMean[i]) > CAL_MAX_GYR_BIAS_DPS) { calFail("gyro_bias_implausibly_large"); return; }
  }
  if (fabsf(accMag - 1.0f) > CAL_ACC_MAG_TOL_G)   { calFail("accel_magnitude_not_1g_ski_moving_or_sensor_fault"); return; }
  for (int i = 0; i < 3; i++) { calBias[i] = calMean[i]; calStd[i] = sdv[i]; calAcc[i] = accMean[i]; }
  calTempC = calTempSum / (float)calN;
  calAtMs = millis();
  calValid = true;
  state = ST_READY;
  msgf("CAL_OK gyro_bias_dps=%.4f,%.4f,%.4f gyro_std_dps=%.4f,%.4f,%.4f acc_rest_g=%.4f,%.4f,%.4f acc_mag_g=%.4f temp_c=%.1f",
       calBias[0], calBias[1], calBias[2], calStd[0], calStd[1], calStd[2], calAcc[0], calAcc[1], calAcc[2], accMag, calTempC);
}

void calibrationTick() {
  RawSample r;
  if (readImu(r)) {
    float acc[3], gyr[3], mag[3], t;
    toUnits(r, acc, gyr, mag, t);
    calN++;
    for (int i = 0; i < 3; i++) {                 // Welford running mean / variance
      float d = gyr[i] - calMean[i];
      calMean[i] += d / (float)calN;
      calM2[i] += d * (gyr[i] - calMean[i]);
      calAccSum[i] += acc[i];
    }
    calTempSum += t;
  } else calErrors++;
  nextSampleUs += SAMPLE_INTERVAL_US;
  if ((int32_t)(micros() - nextSampleUs) > (int32_t)SAMPLE_INTERVAL_US) nextSampleUs = micros();
  if (calErrors > 50) { imuReady = false; calFail("imu_read_errors"); return; }
  if (millis() - calStartMs >= CAL_DURATION_MS) finishCalibration();
}

// ============================================================================
// 6. START / STOP / SAVE
// ============================================================================
void buildHeader() {
  float bv = NAN, bp = NAN;
  bool haveBatt = readBattery(bv, bp);
  char batt[40];
  if (haveBatt) snprintf(batt, sizeof batt, " batt_v=%.3f batt_pct=%.1f", bv, bp); else batt[0] = 0;
  snprintf(sessionHeader[0], sizeof sessionHeader[0],
           "SESSION_START id=%lu fw=%s board=rp2040_thingplus rate_hz=%lu acc_fs_g=%s gyr_fs_dps=%s "
           "acc_dlpf_hz=%s gyr_dlpf_hz=%s baud=usb boot_ms=%lu%s",
           sessionId, FW_VERSION, SAMPLE_RATE_HZ, ACC_FS_G_TEXT, GYR_FS_DPS_TEXT, ACC_DLPF_HZ_TEXT, GYR_DLPF_HZ_TEXT,
           sessionStartMs, batt);
  snprintf(sessionHeader[1], sizeof sessionHeader[1], "START_BY %s", startedByButton ? "button" : "serial");
  if (calValid)
    snprintf(sessionHeader[2], sizeof sessionHeader[2],
             "CAL gyro_bias_dps=%.4f,%.4f,%.4f gyro_std_dps=%.4f,%.4f,%.4f acc_rest_g=%.4f,%.4f,%.4f cal_temp_c=%.1f cal_age_s=%lu",
             calBias[0], calBias[1], calBias[2], calStd[0], calStd[1], calStd[2], calAcc[0], calAcc[1], calAcc[2],
             calTempC, (millis() - calAtMs) / 1000UL);
  else
    snprintf(sessionHeader[2], sizeof sessionHeader[2], "CAL none (run CALIBRATE before START for a gyro bias estimate)");
}

static const char *CSV_HEADER = "session_id,seq,t_ms,ax_g,ay_g,az_g,gx_dps,gy_dps,gz_dps,mx_uT,my_uT,mz_uT,temp_c,missed,cal,flags,crc";

void startRecording(bool fromButton) {
  if (state == ST_RECORDING) { msgf("WARN already recording session %lu. Send STOP first. (Nothing was changed.)", sessionId); return; }
  if (state == ST_CALIBRATING || state == ST_CAL_WAIT) { msg("ERROR busy calibrating. Wait for CAL_OK/CAL_FAIL."); return; }
  if (!imuReady) { msg("ERROR cannot START: IMU not initialised. Check the cable, then send INIT."); return; }
  if (!fsReady) { setProblem("flash_filesystem_missing_set_Flash_Size_FS_15MB"); return; }
  FSInfo fi; LittleFS.info(fi);
  if (fi.totalBytes - fi.usedBytes < MAX_SAMPLES * 100UL + 65536UL) { setProblem("storage_full_pull_and_delete_runs"); return; }
  if (!calValid) msg("WARN no gyro calibration this power-up; gyro bias will be unknown.");

  sessionId = loadLastSessionId() + 1;
  saveLastSessionId(sessionId);            // written now (before the run), so ids never repeat
  seqNumber = missedTotal = errorRows = consecErrors = maxWorkUs = 0;
  nMarks = 0;
  startedByButton = fromButton;
  sessionStartMs = millis();
  buildHeader();
  liveEcho = (bool)Serial;
  if (liveEcho) {
    for (int i = 0; i < 3; i++) { Serial.print("# "); Serial.println(sessionHeader[i]); }
    Serial.println(CSV_HEADER);
  }
  state = ST_RECORDING;
  lastReadUs = firstReadUs = micros();
  nextSampleUs = lastReadUs;
}

void addMark() {
  if (state != ST_RECORDING) { msg("WARN MARK only while recording."); return; }
  if (nMarks < MAX_MARKS) markSeq[nMarks++] = seqNumber;
  if (liveEcho) { Serial.print("# MARK seq="); Serial.println(seqNumber); }
  effect = 1; effectUntilMs = millis() + 300;
}

// Writes the whole run as CSV text. Returns true if every byte was written.
bool saveRun(const char *reason, uint32_t durationMs) {
  char path[32];
  snprintf(path, sizeof path, "/runs/s%04lu.csv", sessionId);
  File f = LittleFS.open(path, "w");
  if (!f) return false;
  static char chunk[4096];
  size_t used = 0;
  bool ok = true;
  auto put = [&](const char *s, size_t n) {
    if (used + n > sizeof chunk) { if (f.write((const uint8_t *)chunk, used) != used) ok = false; used = 0; }
    memcpy(chunk + used, s, n); used += n;
  };
  char line[420];
  for (int i = 0; i < 3; i++) { int n = snprintf(line, sizeof line, "# %s\n", sessionHeader[i]); put(line, n); }
  put(CSV_HEADER, strlen(CSV_HEADER)); put("\n", 1);
  uint8_t m = 0;
  float acc[3], gyr[3], mag[3], t;
  for (uint32_t i = 0; i < seqNumber && ok; i++) {
    while (m < nMarks && markSeq[m] == i) { int n = snprintf(line, sizeof line, "# MARK seq=%lu\n", i); put(line, n); m++; }
    const RawSample &r = runBuf[i];
    bool accOk = !(r.flags & FLAG_IMU_ERROR);
    bool magOk = accOk && !(r.flags & FLAG_MAG_INVALID);
    if (accOk) toUnits(r, acc, gyr, mag, t);
    size_t n = format_row(line, sizeof line, sessionId, i, r.t_us, accOk, magOk, acc, gyr, mag, t, r.missed, calValid, r.flags);
    put(line, n);
    if ((i & 255) == 0) updateLeds();
  }
  int n = snprintf(line, sizeof line,
                   "# SESSION_STOP id=%lu samples=%lu missed=%lu error_rows=%lu duration_ms=%lu max_work_us=%lu interval_us=%lu reason=%s\n",
                   sessionId, seqNumber, missedTotal, errorRows, durationMs, maxWorkUs, SAMPLE_INTERVAL_US, reason);
  put(line, n);
  if (used && f.write((const uint8_t *)chunk, used) != used) ok = false;
  f.close();
  return ok;
}

void stopRecording(const char *reason) {
  if (state != ST_RECORDING) { msg("WARN not recording."); return; }
  uint32_t durationMs = seqNumber ? runBuf[seqNumber - 1].t_us / 1000UL : 0;
  if (liveEcho) {
    msgf("SESSION_STOP id=%lu samples=%lu missed=%lu error_rows=%lu duration_ms=%lu max_work_us=%lu interval_us=%lu reason=%s",
         sessionId, seqNumber, missedTotal, errorRows, durationMs, maxWorkUs, SAMPLE_INTERVAL_US, reason);
  }
  // Saving: green + red flash together
  digitalWrite(PIN_LED_GREEN, HIGH); digitalWrite(PIN_LED_RED, HIGH);
  uint32_t t0 = millis();
  bool ok = saveRun(reason, durationMs);
  if (ok) {
    msgf("SAVED file=s%04lu.csv rows=%lu save_ms=%lu", sessionId, seqNumber, millis() - t0);
    state = calValid ? ST_READY : ST_NOT_CAL;
    if (!imuReady) setProblem("imu_stopped_responding");
    effect = 2; effectUntilMs = millis() + 900;
  } else {
    setProblem("save_failed_flash_full_or_error");
  }
}

void recordingTick() {
  uint32_t tRead = micros();
  uint32_t dtUs = tRead - lastReadUs;
  lastReadUs = tRead;
  uint8_t extra = 0;
  if (seqNumber > 0 && dtUs > LATE_LIMIT_US) {
    extra |= FLAG_LATE;
    uint32_t slots = (dtUs + SAMPLE_INTERVAL_US / 2) / SAMPLE_INTERVAL_US;
    if (slots > 1) missedTotal += (slots - 1);
  }
  RawSample &r = runBuf[seqNumber];
  bool ok = readImu(r);
  r.t_us = tRead - firstReadUs;
  r.flags |= extra;
  r.missed = (uint16_t)(missedTotal > 65535 ? 65535 : missedTotal);
  if (ok) consecErrors = 0; else { consecErrors++; errorRows++; }

  if (liveEcho) {
    if (!Serial) liveEcho = false;          // computer went away: keep recording to RAM only
    else {
      char line[200];
      float acc[3], gyr[3], mag[3], t;
      bool accOk = ok, magOk = ok && !(r.flags & FLAG_MAG_INVALID);
      if (accOk) toUnits(r, acc, gyr, mag, t);
      size_t n = format_row(line, sizeof line, sessionId, seqNumber, r.t_us, accOk, magOk, acc, gyr, mag, t, missedTotal, calValid, r.flags);
      Serial.write((const uint8_t *)line, n);
    }
  }
  seqNumber++;
  nextSampleUs += SAMPLE_INTERVAL_US;
  if ((int32_t)(micros() - nextSampleUs) > (int32_t)SAMPLE_INTERVAL_US) nextSampleUs = micros();
  uint32_t work = micros() - tRead;
  if (work > maxWorkUs) maxWorkUs = work;

  if (consecErrors >= SENSOR_LOST_LIMIT) {
    msg("ERROR IMU stopped responding - recording stopped automatically.");
    imuReady = false;
    stopRecording("sensor_lost");
  } else if (seqNumber >= MAX_SAMPLES) {
    msg("WARN run reached MAX_RUN_S - stopped and saved automatically.");
    stopRecording("buffer_full");
  }
}

// ============================================================================
// 7. BUTTON
// ============================================================================
void onShortPress() {
  switch (state) {
    case ST_NOT_CAL:   requestCalibration(true); break;
    case ST_READY:     startRecording(true); break;
    case ST_RECORDING: addMark(); break;
    case ST_PROBLEM:
      if (!imuReady && !initImu()) { setProblem("imu_not_found"); break; }
      requestCalibration(true);
      break;
    default: break;                          // calibrating: ignored
  }
}

void onHold() {
  if (state == ST_RECORDING) stopRecording("button_stop");
  else if (state == ST_READY) requestCalibration(true);
}

void pollButton() {
  bool raw = digitalRead(PIN_BUTTON) == LOW;   // pressed = pulled to GND
  uint32_t ms = millis();
  if (raw != btnLastRaw) { btnLastRaw = raw; btnChangeMs = ms; }
  if (ms - btnChangeMs < DEBOUNCE_MS) return;
  if (raw != btnStable) {
    btnStable = raw;
    if (raw) { btnDownMs = ms; holdFired = false; }
    else if (!holdFired && ms - btnDownMs < SHORT_MAX_MS) onShortPress();
  } else if (raw && !holdFired && ms - btnDownMs >= HOLD_MS) {
    holdFired = true;                          // act at 2 s while still held
    onHold();
  }
}

// ============================================================================
// 8. SERIAL COMMANDS
// ============================================================================
void printBanner() {
  msgf("BOOT SkiIMU_RP2040 fw=%s baud=usb", FW_VERSION);
  if (imuReady) msgf("READY imu=OK rate_hz=%lu. Send HELP for commands. Not recording.", SAMPLE_RATE_HZ);
  else msg("READY imu=FAILED. Fix the problem, then send INIT.");
}

void printHelp() {
  msg("---- SkiIMU_RP2040 commands (not case sensitive) ----");
  msg("HELP | STATUS | CALIBRATE | START | STOP | MARK | INIT");
  msg("LIST            list saved runs");
  msg("SEND <name>     send one saved run (pull_runs.py uses this)");
  msg("DELETE <name>   delete one saved run");
  msg("Lines starting with '# ' are messages; all other lines are CSV data.");
}

const char *stateName() {
  switch (state) {
    case ST_NOT_CAL: return "NOT_CALIBRATED"; case ST_CAL_WAIT: case ST_CALIBRATING: return "CALIBRATING";
    case ST_READY: return "READY"; case ST_RECORDING: return "RECORDING"; default: return "PROBLEM";
  }
}

void printStatus() {
  msgf("STATUS fw=%s board=rp2040_thingplus state=%s imu=%s i2c_addr=%s rate_hz=%lu uptime_s=%lu",
       FW_VERSION, stateName(), imuReady ? "OK" : "NOT_READY", AD0_VAL ? "0x69" : "0x68", SAMPLE_RATE_HZ, millis() / 1000UL);
  if (state == ST_PROBLEM) msgf("STATUS problem=%s", problemText);
  if (state == ST_RECORDING)
    msgf("STATUS session=%lu samples=%lu missed=%lu error_rows=%lu max_work_us=%lu ram_left_s=%lu",
         sessionId, seqNumber, missedTotal, errorRows, maxWorkUs, (MAX_SAMPLES - seqNumber) / SAMPLE_RATE_HZ);
  else
    msgf("STATUS last_session_id=%lu next_session_id=%lu", loadLastSessionId(), loadLastSessionId() + 1);
  if (calValid) msgf("STATUS cal=VALID gyro_bias_dps=%.3f,%.3f,%.3f age_s=%lu", calBias[0], calBias[1], calBias[2], (millis() - calAtMs) / 1000UL);
  else msg("STATUS cal=NONE (run CALIBRATE)");
  float bv, bp;
  if (readBattery(bv, bp)) msgf("STATUS battery_v=%.3f battery_pct=%.1f", bv, bp);
  else msg("STATUS battery=fuel_gauge_not_answering");
  if (fsReady) { FSInfo fi; LittleFS.info(fi); msgf("STATUS storage_used_kb=%lu storage_total_kb=%lu", (uint32_t)(fi.usedBytes / 1024), (uint32_t)(fi.totalBytes / 1024)); }
  else msg("STATUS storage=NOT_MOUNTED (Tools > Flash Size must include FS, e.g. 'FS: 15MB')");
  if (imuReady && state != ST_RECORDING && state != ST_CALIBRATING) {
    RawSample r;
    if (readImu(r)) {
      float a[3], g[3], m[3], t; toUnits(r, a, g, m, t);
      msgf("LIVE acc_g=%.3f,%.3f,%.3f gyr_dps=%.2f,%.2f,%.2f temp_c=%.1f", a[0], a[1], a[2], g[0], g[1], g[2], t);
    } else msg("ERROR live read failed");
  }
}

void listRuns() {
  if (!fsReady) { msg("ERROR storage not mounted"); return; }
  uint32_t count = 0;
  Dir d = LittleFS.openDir("/runs");
  while (d.next()) {
    if (d.isFile()) { msgf("FILE name=%s bytes=%lu", d.fileName().c_str(), (uint32_t)d.fileSize()); count++; }
  }
  FSInfo fi; LittleFS.info(fi);
  msgf("LIST_END count=%lu free_kb=%lu", count, (uint32_t)((fi.totalBytes - fi.usedBytes) / 1024));
}

bool safeName(const char *n) {               // only names like s1001.csv, no paths
  if (!*n || strlen(n) > 20) return false;
  for (const char *p = n; *p; p++) if (!(isalnum((unsigned char)*p) || *p == '.' || *p == '_')) return false;
  return true;
}

void sendRun(const char *name) {
  char path[40]; snprintf(path, sizeof path, "/runs/%s", name);
  if (!safeName(name) || !LittleFS.exists(path)) { msgf("ERROR no such file '%s'. Send LIST.", name); return; }
  File f = LittleFS.open(path, "r");
  if (!f) { msgf("ERROR cannot open '%s'", name); return; }
  uint32_t size = f.size(), crc = 0, sent = 0;
  msgf("FILE_BEGIN name=%s bytes=%lu", name, size);
  static uint8_t buf[2048];
  while (sent < size) {
    int n = f.read(buf, sizeof buf);
    if (n <= 0) break;
    crc = crc32_update(crc, buf, n);
    Serial.write(buf, n);
    sent += n;
  }
  f.close();
  Serial.flush();
  msgf("FILE_END name=%s bytes=%lu crc32=%08lX", name, sent, crc);
}

void deleteRun(const char *name) {
  char path[40]; snprintf(path, sizeof path, "/runs/%s", name);
  if (!safeName(name) || !LittleFS.exists(path)) { msgf("ERROR no such file '%s'", name); return; }
  if (LittleFS.remove(path)) msgf("DELETED name=%s", name); else msgf("ERROR could not delete '%s'", name);
}

void executeCommand(char *line) {
  char *arg = strchr(line, ' ');
  if (arg) { *arg++ = 0; while (*arg == ' ') arg++; } else arg = (char *)"";
  for (char *p = line; *p; p++) *p = toupper((unsigned char)*p);
  for (char *p = arg; *p; p++) *p = tolower((unsigned char)*p);
  if      (!strcmp(line, "START"))     startRecording(false);
  else if (!strcmp(line, "STOP")) {
    if (state == ST_RECORDING) stopRecording("user_stop");
    else if (state == ST_CALIBRATING || state == ST_CAL_WAIT) { state = calValid ? ST_READY : ST_NOT_CAL; msg("CAL_CANCELLED"); }
    else msg("WARN not recording.");
  }
  else if (!strcmp(line, "STATUS"))    printStatus();
  else if (!strcmp(line, "CALIBRATE")) requestCalibration(false);
  else if (!strcmp(line, "MARK"))      addMark();
  else if (!strcmp(line, "HELP"))      printHelp();
  else if (!strcmp(line, "INIT")) {
    if (state == ST_RECORDING || state == ST_CALIBRATING) msg("ERROR INIT only allowed when idle. Send STOP first.");
    else if (initImu()) { msg("IMU_OK initialised"); state = calValid ? ST_READY : ST_NOT_CAL; }
    else setProblem("imu_not_found");
  }
  else if (state == ST_RECORDING && (!strcmp(line, "LIST") || !strcmp(line, "SEND") || !strcmp(line, "DELETE")))
    msg("ERROR not while recording. Send STOP first.");
  else if (!strcmp(line, "LIST"))      listRuns();
  else if (!strcmp(line, "SEND"))      sendRun(arg);
  else if (!strcmp(line, "DELETE"))    deleteRun(arg);
  else msgf("ERROR unknown command '%s'. Send HELP for the list.", line);
}

void pollSerial() {
  bool conn = (bool)Serial;
  if (conn && !wasConnected && state != ST_RECORDING) { delay(50); printBanner(); }  // like the Uno's reset-on-open
  wasConnected = conn;
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (cmdOverflow) msg("ERROR command too long, ignored.");
      else if (cmdLen > 0) { cmdBuf[cmdLen] = 0; executeCommand(cmdBuf); }
      cmdLen = 0; cmdOverflow = false;
    } else if ((c == ' ' || c == '\t') && (cmdLen == 0 || cmdBuf[cmdLen - 1] == ' ')) {
      // skip leading/double spaces; one space separates command and argument
    } else if (cmdLen < CMD_BUF_SIZE - 1) {
      cmdBuf[cmdLen++] = (c == '\t') ? ' ' : c;
    } else cmdOverflow = true;
  }
  if (cmdLen && cmdBuf[cmdLen - 1] == ' ' && !Serial.available()) { /* trailing space trimmed at execute */ }
}

// ============================================================================
// 9. setup() / loop()
// ============================================================================
void setup() {
  pinMode(PIN_BUTTON, INPUT_PULLUP);
  const uint8_t outs[] = { PIN_LED_GREEN, PIN_LED_RED, PIN_RING_LED, PIN_LED_BOARD };
  for (uint8_t p : outs) { pinMode(p, OUTPUT); gpio_set_drive_strength(p, GPIO_DRIVE_STRENGTH_12MA); }
  setLeds(true, true); delay(200); setLeds(false, false);     // lamp test: both LEDs blink once at power-on

  Serial.begin(115200);                       // USB: the number is ignored
  IMU_WIRE.setSDA(6); IMU_WIRE.setSCL(7);
  IMU_WIRE.begin();
  IMU_WIRE.setClock(400000);
  IMU_WIRE.setTimeout(3, true);               // ms; never hang forever on a stuck bus

  fsReady = LittleFS.begin();
  if (fsReady && !LittleFS.exists("/runs")) LittleFS.mkdir("/runs");

  if (!initImu()) setProblem("imu_not_found");
  else if (!fsReady) setProblem("flash_filesystem_missing_set_Flash_Size_FS_15MB");
  else state = ST_NOT_CAL;
}

void loop() {
  pollSerial();
  pollButton();
  updateLeds();

  if (state == ST_CAL_WAIT && millis() - calWaitStartMs >= CAL_SETTLE_MS) beginCalibration();
  if (state != ST_RECORDING && state != ST_CALIBRATING) return;
  if ((int32_t)(micros() - nextSampleUs) < 0) return;
  if (state == ST_RECORDING) recordingTick();
  else calibrationTick();
}
