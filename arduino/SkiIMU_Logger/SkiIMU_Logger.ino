/*
  SkiIMU_Logger.ino   (firmware v1.0)

  Data logger for a SparkFun ICM-20948 9DoF IMU on an Arduino Uno Rev3.
  Built for studying slalom waterski turn dynamics, but it is a general
  "start / stop / stream a CSV over USB" IMU logger.

  HOW IT WORKS (read this first)
  ------------------------------
  * The Uno samples the IMU at a fixed rate (SAMPLE_RATE_HZ, default 100 Hz)
    using micros() timing - there are no delay() calls in the sampling path.
  * Every sample is sent over USB serial as ONE line of CSV. Nothing is stored
    on the Arduino (the Uno has only 2 KB of RAM), so a computer must be
    connected and capturing the serial stream (see python/serial_logger.py).
  * EVERY human-readable message begins with "# ". Data lines never do. So a
    program (or you) can always tell data from status messages, and the CSV
    stays clean even when you type commands during a recording.
  * Commands are typed in the Serial Monitor (set it to 250000 baud and
    "Newline" line ending). They are read without blocking the sampling.

  COMMANDS (not case sensitive)
  -----------------------------
    HELP       list the commands
    STATUS     show state, IMU health, calibration, and a live reading
    CALIBRATE  3-second stationary gyro-bias calibration (ski must be still)
    START      begin a new recording session (new session id)
    STOP       end the recording and print a session summary
    INIT       re-run IMU initialisation (use after fixing a wiring problem)

  CSV COLUMNS
  -----------
    session_id  session number (kept in EEPROM, so it survives resets)
    seq         sample counter, 0,1,2,... within the session
    t_ms        elapsed milliseconds since START (microsecond resolution,
                3 decimals). Taken from micros() right before the IMU read.
    ax_g ay_g az_g       accelerometer, units of g (1 g = 9.80665 m/s^2)
    gx_dps gy_dps gz_dps gyroscope, degrees per second
    mx_uT my_uT mz_uT    magnetometer, microtesla
    temp_c      IMU die temperature (useful: gyro bias drifts with temp)
    missed      cumulative number of sample slots that were skipped
    cal         1 = a valid gyro-bias CALIBRATE has been done since power-up
    flags       sum of: 1 IMU read failed/implausible (sensor fields EMPTY)
                        2 magnetometer invalid (mag fields EMPTY)
                        4 accelerometer saturated (hit full-scale)
                        8 gyroscope saturated (hit full-scale)
                       16 late sample (gap > 1.5 x nominal interval)
    crc         2 hex digits: CRC-8 (poly 0x07, init 0) of the row text before the last comma.
                The PC discards rows whose checksum does not match (USB damage detection).

  The values are as reported by the IMU (scaled by the factory sensitivity).
  NO bias subtraction, filtering, or axis remapping is applied here. The gyro
  bias found by CALIBRATE is written into the session header as a "# CAL" line
  and is applied later by the analysis software, so the raw data stay raw.

  Missing/invalid data are written as EMPTY fields (",,"), never as zeros.

  LIBRARY REQUIRED:  "SparkFun 9DoF IMU Breakout - ICM 20948 - Arduino Library"
                     (Library Manager). Written against v1.3.2.
  BOARD:             Arduino Uno (Tools > Board > Arduino AVR Boards > Uno)
*/

#include <Wire.h>
#include <EEPROM.h>
#include <avr/pgmspace.h>
#include "ICM_20948.h"

// ============================================================================
// 1. USER SETTINGS  (the only section you normally need to edit)
// ============================================================================

#define FW_VERSION            "1.1"
#define SERIAL_BAUD           250000UL   // 250000 is exact on a 16 MHz Uno (0% error)
#define SAMPLE_RATE_HZ        100UL      // 100 Hz = 10 ms between samples
#define AD0_VAL               1          // 1 -> I2C address 0x69 (default).
                                         // 0 -> 0x68 (if you closed the ADR jumper)
#define AUTO_START_RECORDING  0          // 0 = wait for the START command (recommended)

// Sensor ranges. If a signal ever touches full scale the flags column shows it.
#define ACC_FULL_SCALE        gpm16      // gpm2, gpm4, gpm8, gpm16
#define GYR_FULL_SCALE        dps2000    // dps250, dps500, dps1000, dps2000
#define ACC_FS_G_TEXT         "16"       // keep these TEXT copies in sync with the
#define GYR_FS_DPS_TEXT       "2000"     // two lines above (they go in the file header)

// On-chip digital low-pass filters (anti-aliasing before we sample).
// Rule of thumb: bandwidth <= about half the sample rate.
//   100 Hz sampling -> 23.9 Hz bandwidth (default below)
//   200 Hz sampling -> use acc_d50bw4_n68bw8 / gyr_d51bw2_n73bw3 (and "50.4"/"51.2")
#define ACC_DLPF_CFG          acc_d23bw9_n34bw4
#define GYR_DLPF_CFG          gyr_d23bw9_n35bw9
#define ACC_DLPF_HZ_TEXT      "23.9"
#define GYR_DLPF_HZ_TEXT      "23.9"

// Gyro-bias calibration limits (CALIBRATE command)
#define CAL_DURATION_MS       3000UL
#define CAL_MAX_GYR_STD_DPS   0.6f       // more noise than this => ski was moving
#define CAL_MAX_GYR_BIAS_DPS  15.0f      // bias larger than this => something is wrong
#define CAL_ACC_MAG_TOL_G     0.10f      // |mean accel| must be 1 g +/- this

// Stop automatically if the IMU fails this many reads in a row (100 = 1 s at 100 Hz)
#define SENSOR_LOST_LIMIT     100

// ============================================================================
// 2. CONSTANTS, TYPES, GLOBALS
// ============================================================================

#define WIRE_PORT Wire
const uint32_t SAMPLE_INTERVAL_US = 1000000UL / SAMPLE_RATE_HZ;
const uint32_t LATE_LIMIT_US      = SAMPLE_INTERVAL_US + SAMPLE_INTERVAL_US / 2;  // 1.5 intervals

// flags column bits
const uint8_t FLAG_IMU_ERROR   = 1;
const uint8_t FLAG_MAG_INVALID = 2;
const uint8_t FLAG_ACC_SAT     = 4;
const uint8_t FLAG_GYR_SAT     = 8;
const uint8_t FLAG_LATE        = 16;

enum Mode : uint8_t { MODE_IDLE, MODE_RECORDING, MODE_CALIBRATING };

struct Sample {
  bool    accGyrOk;          // accelerometer/gyro/temperature fields are valid
  bool    magOk;             // magnetometer fields are valid
  uint8_t flags;             // FLAG_* bits (the per-sample hardware ones)
  float   ax_g, ay_g, az_g;
  float   gx_dps, gy_dps, gz_dps;
  float   mx_uT, my_uT, mz_uT;
  float   temp_c;
};

ICM_20948_I2C myICM;

Mode     mode          = MODE_IDLE;
bool     imuReady      = false;
uint32_t nextSampleUs  = 0;      // when the next sample is due
uint32_t lastReadUs    = 0;      // micros() at the previous IMU read

// --- session bookkeeping ---
uint32_t sessionId     = 0;      // id of the current / most recent session
uint32_t seqNumber     = 0;      // samples written in this session
uint32_t missedTotal   = 0;      // sample slots skipped in this session
uint32_t errorRows     = 0;      // rows written with the IMU-error flag
uint32_t consecErrors  = 0;      // consecutive failed reads
uint32_t maxWorkUs     = 0;      // longest time one sampling tick took (incl. printing)
uint32_t elapsedMs     = 0;      // session time: whole milliseconds ...
uint16_t elapsedSubUs  = 0;      // ... plus leftover microseconds (0..999)
uint32_t sessionBootMs = 0;      // millis() when the session started

// --- gyro-bias calibration result (kept until power-down) ---
bool     calValid      = false;
float    calBias[3]    = {0, 0, 0};   // dps
float    calStd[3]     = {0, 0, 0};   // dps
float    calAcc[3]     = {0, 0, 0};   // g (mean accelerometer vector while still)
float    calTempC      = 0;
uint32_t calAtMs       = 0;

// --- calibration accumulators (Welford running mean / variance) ---
uint32_t calN = 0, calErrors = 0, calStartMs = 0;
float    calMean[3], calM2[3], calAccSum[3], calTempSum;

Sample   lastSample;             // most recent reading (for STATUS)
bool     haveLastSample = false;

// --- serial command buffer ---
#define CMD_BUF_SIZE 24
char    cmdBuf[CMD_BUF_SIZE];
uint8_t cmdLen      = 0;
bool    cmdOverflow = false;

// --- EEPROM layout for the persistent session counter ---
struct SessionStore { uint16_t magic; uint32_t lastId; };
const uint16_t SESSION_MAGIC = 0x5B1E;

// ============================================================================
// 3. SMALL HELPERS
// ============================================================================

void printHashPrefix() { Serial.print(F("# ")); }

uint32_t loadLastSessionId() {
  SessionStore s;
  EEPROM.get(0, s);
  return (s.magic == SESSION_MAGIC) ? s.lastId : 0;
}

void saveLastSessionId(uint32_t id) {
  SessionStore s = { SESSION_MAGIC, id };
  EEPROM.put(0, s);              // put() only rewrites bytes that changed
}

// Print the session time as "ms.mmm" with exactly 3 decimals.
void printElapsed(Print &out) {
  out.print(elapsedMs);
  out.write('.');
  if (elapsedSubUs < 100) out.write('0');
  if (elapsedSubUs < 10)  out.write('0');
  out.print(elapsedSubUs);
}

// ---- Row checksum --------------------------------------------------------
// Every CSV row ends with ",XX": two hex digits = CRC-8 (polynomial 0x07,
// start value 0, the standard "CRC-8/SMBUS", check value 0xF4 for the text
// "123456789") of ALL the characters of the row before that last comma.
// WHY: over a USB link a dropped or changed character can still leave a
// number that looks valid (for example 1.0283 -> 1.083). The computer
// recomputes the checksum and throws away any row that does not match.
// The CRC is updated as each character is sent, so no row buffer (and no
// extra RAM) is needed. Nibble table in flash = fast on an 8-bit chip.
const uint8_t CRC8_NIBBLE[16] PROGMEM = {
  0x00,0x07,0x0E,0x09,0x1C,0x1B,0x12,0x15,0x38,0x3F,0x36,0x31,0x24,0x23,0x2A,0x2D };

class CrcSerial : public Print {
 public:
  uint8_t crc = 0;
  using Print::write;
  size_t write(uint8_t b) override {
    crc = pgm_read_byte(&CRC8_NIBBLE[(crc >> 4) ^ (b >> 4)])   ^ (uint8_t)(crc << 4);
    crc = pgm_read_byte(&CRC8_NIBBLE[(crc >> 4) ^ (b & 0x0F)]) ^ (uint8_t)(crc << 4);
    return Serial.write(b);
  }
};
CrcSerial rowOut;

// Add dtUs microseconds to the session clock without ever overflowing.
void advanceClock(uint32_t dtUs) {
  elapsedMs    += dtUs / 1000UL;
  elapsedSubUs += (uint16_t)(dtUs % 1000UL);
  if (elapsedSubUs >= 1000) { elapsedSubUs -= 1000; elapsedMs++; }
}

void updateLed() {
  // Onboard LED (D13): solid = recording, fast blink = calibrating,
  // slow blink = IMU not working, off = idle and healthy.
  bool on = false;
  uint32_t ms = millis();
  if (!imuReady)                     on = ((ms / 250) % 2) == 0;
  else if (mode == MODE_CALIBRATING) on = ((ms / 100) % 2) == 0;
  else if (mode == MODE_RECORDING)   on = true;
  digitalWrite(LED_BUILTIN, on ? HIGH : LOW);
}

// ============================================================================
// 4. IMU: initialisation and reading
// ============================================================================

bool configureImu() {
  // Continuous sampling of accelerometer and gyroscope
  myICM.setSampleMode((ICM_20948_Internal_Acc | ICM_20948_Internal_Gyr), ICM_20948_Sample_Mode_Continuous);
  if (myICM.status != ICM_20948_Stat_Ok) return false;

  // Full-scale ranges
  ICM_20948_fss_t fss;
  fss.a = ACC_FULL_SCALE;
  fss.g = GYR_FULL_SCALE;
  myICM.setFullScale((ICM_20948_Internal_Acc | ICM_20948_Internal_Gyr), fss);
  if (myICM.status != ICM_20948_Stat_Ok) return false;

  // Digital low-pass filter bandwidths, then switch the filters ON
  ICM_20948_dlpcfg_t dlp;
  dlp.a = ACC_DLPF_CFG;
  dlp.g = GYR_DLPF_CFG;
  myICM.setDLPFcfg((ICM_20948_Internal_Acc | ICM_20948_Internal_Gyr), dlp);
  if (myICM.status != ICM_20948_Stat_Ok) return false;
  myICM.enableDLPF(ICM_20948_Internal_Acc, true);
  if (myICM.status != ICM_20948_Stat_Ok) return false;
  myICM.enableDLPF(ICM_20948_Internal_Gyr, true);
  if (myICM.status != ICM_20948_Stat_Ok) return false;
  return true;
}

// Reads one sample. Returns true if accelerometer+gyro data are usable.
// Fills s.flags with the per-sample hardware flags. Never fabricates data.
bool readImu(Sample &s) {
  s.flags = 0;
  s.accGyrOk = false;
  s.magOk = false;

  myICM.getAGMT();                      // one burst read of accel, gyro, temp, mag
  if (myICM.status != ICM_20948_Stat_Ok) {
    s.flags |= FLAG_IMU_ERROR;
    return false;
  }

  const ICM_20948_AGMT_t &a = myICM.agmt;

  // Plausibility: if all six raw words are identical (all 0x0000 or all 0xFFFF)
  // the bus returned garbage - real sensors never do this.
  if (a.acc.axes.x == a.acc.axes.y && a.acc.axes.y == a.acc.axes.z &&
      a.acc.axes.z == a.gyr.axes.x && a.gyr.axes.x == a.gyr.axes.y &&
      a.gyr.axes.y == a.gyr.axes.z) {
    s.flags |= FLAG_IMU_ERROR;
    return false;
  }

  // Saturation: raw 16-bit word at its limit means the true value was clipped
  if (a.acc.axes.x == 32767 || a.acc.axes.x == -32768 ||
      a.acc.axes.y == 32767 || a.acc.axes.y == -32768 ||
      a.acc.axes.z == 32767 || a.acc.axes.z == -32768) s.flags |= FLAG_ACC_SAT;
  if (a.gyr.axes.x == 32767 || a.gyr.axes.x == -32768 ||
      a.gyr.axes.y == 32767 || a.gyr.axes.y == -32768 ||
      a.gyr.axes.z == 32767 || a.gyr.axes.z == -32768) s.flags |= FLAG_GYR_SAT;

  s.ax_g   = myICM.accX() / 1000.0f;    // library returns milli-g
  s.ay_g   = myICM.accY() / 1000.0f;
  s.az_g   = myICM.accZ() / 1000.0f;
  s.gx_dps = myICM.gyrX();
  s.gy_dps = myICM.gyrY();
  s.gz_dps = myICM.gyrZ();
  s.temp_c = myICM.temp();
  s.accGyrOk = true;

  // Magnetometer validity: AK09916 ST2 bit 3 (HOFL) = magnetic overflow;
  // an all-zero reading means the IMU's internal I2C master is not delivering.
  bool hofl    = (a.magStat2 & 0x08) != 0;
  bool allZero = (a.mag.axes.x == 0 && a.mag.axes.y == 0 && a.mag.axes.z == 0);
  if (hofl || allZero) {
    s.flags |= FLAG_MAG_INVALID;
  } else {
    s.mx_uT = myICM.magX();
    s.my_uT = myICM.magY();
    s.mz_uT = myICM.magZ();
    s.magOk = true;
  }
  return true;
}

bool initImu() {
  imuReady = false;
  for (uint8_t attempt = 1; attempt <= 3; attempt++) {
    myICM.begin(WIRE_PORT, AD0_VAL);
    if (myICM.status == ICM_20948_Stat_Ok) break;
    printHashPrefix();
    Serial.print(F("IMU init attempt "));
    Serial.print(attempt);
    Serial.print(F(" failed: "));
    Serial.println(myICM.statusString());
    delay(200);
  }
  if (myICM.status != ICM_20948_Stat_Ok) {
    printHashPrefix();
    Serial.println(F("ERROR IMU not found. Check wiring (VIN, GND, DA->A4, CL->A5) and AD0_VAL/address."));
    return false;
  }
  if (!configureImu()) {
    printHashPrefix();
    Serial.print(F("ERROR IMU configuration failed: "));
    Serial.println(myICM.statusString());
    return false;
  }
  delay(100);                            // let the filters settle
  Sample probe;
  if (!readImu(probe)) {
    printHashPrefix();
    Serial.println(F("ERROR IMU initialised but test read failed or returned garbage."));
    return false;
  }
  imuReady = true;
  return true;
}

// ============================================================================
// 5. SESSION CONTROL: START / STOP
// ============================================================================

void printSessionHeader() {
  printHashPrefix();
  Serial.print(F("SESSION_START id="));      Serial.print(sessionId);
  Serial.print(F(" fw="));                    Serial.print(F(FW_VERSION));
  Serial.print(F(" rate_hz="));               Serial.print(SAMPLE_RATE_HZ);
  Serial.print(F(" acc_fs_g="));              Serial.print(F(ACC_FS_G_TEXT));
  Serial.print(F(" gyr_fs_dps="));            Serial.print(F(GYR_FS_DPS_TEXT));
  Serial.print(F(" acc_dlpf_hz="));           Serial.print(F(ACC_DLPF_HZ_TEXT));
  Serial.print(F(" gyr_dlpf_hz="));           Serial.print(F(GYR_DLPF_HZ_TEXT));
  Serial.print(F(" baud="));                  Serial.print(SERIAL_BAUD);
  Serial.print(F(" boot_ms="));               Serial.println(sessionBootMs);

  printHashPrefix();
  if (calValid) {
    Serial.print(F("CAL gyro_bias_dps="));
    Serial.print(calBias[0], 4); Serial.write(','); Serial.print(calBias[1], 4); Serial.write(','); Serial.print(calBias[2], 4);
    Serial.print(F(" gyro_std_dps="));
    Serial.print(calStd[0], 4);  Serial.write(','); Serial.print(calStd[1], 4);  Serial.write(','); Serial.print(calStd[2], 4);
    Serial.print(F(" acc_rest_g="));
    Serial.print(calAcc[0], 4);  Serial.write(','); Serial.print(calAcc[1], 4);  Serial.write(','); Serial.print(calAcc[2], 4);
    Serial.print(F(" cal_temp_c="));        Serial.print(calTempC, 1);
    Serial.print(F(" cal_age_s="));         Serial.println((millis() - calAtMs) / 1000UL);
  } else {
    Serial.println(F("CAL none (run CALIBRATE before START for a gyro bias estimate)"));
  }

  Serial.println(F("session_id,seq,t_ms,ax_g,ay_g,az_g,gx_dps,gy_dps,gz_dps,mx_uT,my_uT,mz_uT,temp_c,missed,cal,flags,crc"));
}

void startRecording() {
  if (mode == MODE_RECORDING) {
    printHashPrefix(); Serial.print(F("WARN already recording session ")); Serial.print(sessionId);
    Serial.println(F(". Send STOP first. (Nothing was changed.)"));
    return;
  }
  if (mode == MODE_CALIBRATING) {
    printHashPrefix(); Serial.println(F("ERROR busy calibrating. Wait for CAL_OK/CAL_FAIL or send STOP to cancel."));
    return;
  }
  if (!imuReady) {
    printHashPrefix(); Serial.println(F("ERROR cannot START: IMU not initialised. Fix wiring, then send INIT."));
    return;
  }
  if (!calValid) {
    printHashPrefix(); Serial.println(F("WARN no gyro calibration this power-up; gyro bias will be unknown. (Send STOP, CALIBRATE, START to fix.)"));
  }

  sessionId = loadLastSessionId() + 1;
  saveLastSessionId(sessionId);

  seqNumber = 0; missedTotal = 0; errorRows = 0; consecErrors = 0; maxWorkUs = 0;
  elapsedMs = 0; elapsedSubUs = 0;
  sessionBootMs = millis();

  printSessionHeader();

  mode = MODE_RECORDING;
  lastReadUs   = micros();
  nextSampleUs = lastReadUs;             // first sample is taken immediately
}

void stopRecording(const __FlashStringHelper *reason) {
  if (mode != MODE_RECORDING) {
    printHashPrefix(); Serial.println(F("WARN not recording."));
    return;
  }
  mode = MODE_IDLE;
  printHashPrefix();
  Serial.print(F("SESSION_STOP id="));     Serial.print(sessionId);
  Serial.print(F(" samples="));            Serial.print(seqNumber);
  Serial.print(F(" missed="));             Serial.print(missedTotal);
  Serial.print(F(" error_rows="));         Serial.print(errorRows);
  Serial.print(F(" duration_ms="));        Serial.print(elapsedMs);
  Serial.print(F(" max_work_us="));        Serial.print(maxWorkUs);
  Serial.print(F(" interval_us="));        Serial.print(SAMPLE_INTERVAL_US);
  Serial.print(F(" reason="));             Serial.println(reason);
  printHashPrefix();
  Serial.println(F("RECORDING ENDED. Data already sent to the computer is unaffected."));
}

// ============================================================================
// 6. CALIBRATION (gyroscope bias, ski held completely still)
// ============================================================================

void startCalibration() {
  if (mode == MODE_RECORDING) {
    printHashPrefix(); Serial.println(F("ERROR cannot CALIBRATE while recording. Send STOP first."));
    return;
  }
  if (mode == MODE_CALIBRATING) {
    printHashPrefix(); Serial.println(F("WARN calibration already running."));
    return;
  }
  if (!imuReady) {
    printHashPrefix(); Serial.println(F("ERROR cannot CALIBRATE: IMU not initialised. Send INIT."));
    return;
  }
  calN = 0; calErrors = 0; calTempSum = 0;
  for (uint8_t i = 0; i < 3; i++) { calMean[i] = 0; calM2[i] = 0; calAccSum[i] = 0; }
  calStartMs = millis();
  mode = MODE_CALIBRATING;
  nextSampleUs = micros();
  printHashPrefix();
  Serial.print(F("CAL_START keep the ski completely still for "));
  Serial.print(CAL_DURATION_MS / 1000UL);
  Serial.println(F(" s..."));
}

void calFail(const __FlashStringHelper *why) {
  mode = MODE_IDLE;
  printHashPrefix();
  Serial.print(F("CAL_FAIL reason="));
  Serial.print(why);
  Serial.println(calValid ? F(" (previous calibration kept)") : F(" (no valid calibration yet)"));
}

void finishCalibration() {
  const uint32_t expected = (CAL_DURATION_MS * SAMPLE_RATE_HZ) / 1000UL;
  if (calN < (expected * 8UL) / 10UL) { calFail(F("too_few_valid_samples")); return; }

  float sdv[3], accMean[3];
  for (uint8_t i = 0; i < 3; i++) {
    sdv[i]     = sqrt(calM2[i] / (float)(calN - 1));
    accMean[i] = calAccSum[i] / (float)calN;
  }
  float accMag = sqrt(accMean[0] * accMean[0] + accMean[1] * accMean[1] + accMean[2] * accMean[2]);

  for (uint8_t i = 0; i < 3; i++) {
    if (sdv[i] > CAL_MAX_GYR_STD_DPS)            { calFail(F("ski_was_moving_gyro_noisy")); return; }
    if (fabs(calMean[i]) > CAL_MAX_GYR_BIAS_DPS) { calFail(F("gyro_bias_implausibly_large")); return; }
  }
  if (fabs(accMag - 1.0f) > CAL_ACC_MAG_TOL_G)   { calFail(F("accel_magnitude_not_1g_ski_moving_or_sensor_fault")); return; }

  for (uint8_t i = 0; i < 3; i++) { calBias[i] = calMean[i]; calStd[i] = sdv[i]; calAcc[i] = accMean[i]; }
  calTempC = calTempSum / (float)calN;
  calAtMs  = millis();
  calValid = true;
  mode = MODE_IDLE;

  printHashPrefix();
  Serial.print(F("CAL_OK gyro_bias_dps="));
  Serial.print(calBias[0], 4); Serial.write(','); Serial.print(calBias[1], 4); Serial.write(','); Serial.print(calBias[2], 4);
  Serial.print(F(" gyro_std_dps="));
  Serial.print(calStd[0], 4);  Serial.write(','); Serial.print(calStd[1], 4);  Serial.write(','); Serial.print(calStd[2], 4);
  Serial.print(F(" acc_rest_g="));
  Serial.print(calAcc[0], 4);  Serial.write(','); Serial.print(calAcc[1], 4);  Serial.write(','); Serial.print(calAcc[2], 4);
  Serial.print(F(" acc_mag_g="));  Serial.print(accMag, 4);
  Serial.print(F(" temp_c="));     Serial.println(calTempC, 1);
}

// ============================================================================
// 7. THE SAMPLING TICK (called whenever a sample is due)
// ============================================================================

void printCsvRow(const Sample &s, uint8_t flags) {
  rowOut.crc = 0;
  rowOut.print(sessionId);  rowOut.write(',');
  rowOut.print(seqNumber);  rowOut.write(',');
  printElapsed(rowOut);     rowOut.write(',');
  if (s.accGyrOk) {
    rowOut.print(s.ax_g, 4);   rowOut.write(',');
    rowOut.print(s.ay_g, 4);   rowOut.write(',');
    rowOut.print(s.az_g, 4);   rowOut.write(',');
    rowOut.print(s.gx_dps, 3); rowOut.write(',');
    rowOut.print(s.gy_dps, 3); rowOut.write(',');
    rowOut.print(s.gz_dps, 3); rowOut.write(',');
  } else {
    rowOut.print(F(",,,,,,"));           // 6 empty fields: never fabricate values
  }
  if (s.accGyrOk && s.magOk) {
    rowOut.print(s.mx_uT, 2);  rowOut.write(',');
    rowOut.print(s.my_uT, 2);  rowOut.write(',');
    rowOut.print(s.mz_uT, 2);  rowOut.write(',');
  } else {
    rowOut.print(F(",,,"));              // 3 empty fields
  }
  if (s.accGyrOk) rowOut.print(s.temp_c, 1);
  rowOut.write(',');
  rowOut.print(missedTotal); rowOut.write(',');
  rowOut.print(calValid ? 1 : 0); rowOut.write(',');
  rowOut.print(flags);
  Serial.write(',');                       // the checksum is NOT part of its own input
  Serial.write("0123456789ABCDEF"[rowOut.crc >> 4]);
  Serial.write("0123456789ABCDEF"[rowOut.crc & 0x0F]);
  Serial.write('\n');
}

void recordingTick() {
  uint32_t tRead = micros();
  uint32_t dtUs  = tRead - lastReadUs;   // unsigned math is correct across micros() rollover
  lastReadUs = tRead;

  uint8_t extraFlags = 0;
  if (seqNumber > 0) {
    advanceClock(dtUs);
    if (dtUs > LATE_LIMIT_US) {
      extraFlags |= FLAG_LATE;
      uint32_t slots = (dtUs + SAMPLE_INTERVAL_US / 2) / SAMPLE_INTERVAL_US;   // rounded
      if (slots > 1) missedTotal += (slots - 1);
    }
  }

  Sample s;
  bool ok = readImu(s);
  if (ok) { consecErrors = 0; lastSample = s; haveLastSample = true; }
  else    { consecErrors++; errorRows++; }

  printCsvRow(s, s.flags | extraFlags);
  seqNumber++;

  // Schedule the next sample on the original grid; if we fell more than one
  // slot behind, restart the grid from now instead of firing a burst.
  nextSampleUs += SAMPLE_INTERVAL_US;
  if ((int32_t)(micros() - nextSampleUs) > (int32_t)SAMPLE_INTERVAL_US) nextSampleUs = micros();

  uint32_t work = micros() - tRead;
  if (work > maxWorkUs) maxWorkUs = work;

  if (consecErrors >= SENSOR_LOST_LIMIT) {
    printHashPrefix();
    Serial.println(F("ERROR IMU stopped responding - recording stopped automatically."));
    imuReady = false;
    stopRecording(F("sensor_lost"));
  }
}

void calibrationTick() {
  Sample s;
  if (readImu(s) && s.accGyrOk) {
    calN++;
    float g[3] = { s.gx_dps, s.gy_dps, s.gz_dps };
    float a[3] = { s.ax_g, s.ay_g, s.az_g };
    for (uint8_t i = 0; i < 3; i++) {       // Welford's online mean/variance
      float d = g[i] - calMean[i];
      calMean[i] += d / (float)calN;
      calM2[i]   += d * (g[i] - calMean[i]);
      calAccSum[i] += a[i];
    }
    calTempSum += s.temp_c;
  } else {
    calErrors++;
  }
  nextSampleUs += SAMPLE_INTERVAL_US;
  if ((int32_t)(micros() - nextSampleUs) > (int32_t)SAMPLE_INTERVAL_US) nextSampleUs = micros();

  if (calErrors > 50) { calFail(F("imu_read_errors")); imuReady = false; return; }
  if (millis() - calStartMs >= CAL_DURATION_MS) finishCalibration();
}

// ============================================================================
// 8. COMMAND INTERPRETER
// ============================================================================

void printHelp() {
  Serial.println(F("# ---- SkiIMU_Logger commands (not case sensitive) ----"));
  Serial.println(F("# HELP       this list"));
  Serial.println(F("# STATUS     state, IMU health, calibration, live reading"));
  Serial.println(F("# CALIBRATE  3 s gyro-bias calibration (keep the ski still)"));
  Serial.println(F("# START      begin a new recording session"));
  Serial.println(F("# STOP       end the recording"));
  Serial.println(F("# INIT       re-initialise the IMU after a wiring fix"));
  Serial.println(F("# Lines starting with '# ' are messages; all other lines are CSV data."));
}

void printLiveReading(const Sample &s) {
  printHashPrefix();
  Serial.print(F("LIVE acc_g="));
  Serial.print(s.ax_g, 3); Serial.write(','); Serial.print(s.ay_g, 3); Serial.write(','); Serial.print(s.az_g, 3);
  Serial.print(F(" gyr_dps="));
  Serial.print(s.gx_dps, 2); Serial.write(','); Serial.print(s.gy_dps, 2); Serial.write(','); Serial.print(s.gz_dps, 2);
  if (s.magOk) {
    Serial.print(F(" mag_uT="));
    Serial.print(s.mx_uT, 1); Serial.write(','); Serial.print(s.my_uT, 1); Serial.write(','); Serial.print(s.mz_uT, 1);
  } else {
    Serial.print(F(" mag_uT=INVALID"));
  }
  Serial.print(F(" temp_c=")); Serial.println(s.temp_c, 1);
}

void printStatus() {
  printHashPrefix();
  Serial.print(F("STATUS fw=")); Serial.print(F(FW_VERSION));
  Serial.print(F(" mode="));
  Serial.print(mode == MODE_RECORDING ? F("RECORDING") : (mode == MODE_CALIBRATING ? F("CALIBRATING") : F("IDLE")));
  Serial.print(F(" imu=")); Serial.print(imuReady ? F("OK") : F("NOT_READY"));
  Serial.print(F(" i2c_addr=")); Serial.print(AD0_VAL ? F("0x69") : F("0x68"));
  Serial.print(F(" rate_hz=")); Serial.print(SAMPLE_RATE_HZ);
  Serial.print(F(" uptime_s=")); Serial.println(millis() / 1000UL);

  printHashPrefix();
  if (mode == MODE_RECORDING) {
    Serial.print(F("STATUS session="));  Serial.print(sessionId);
    Serial.print(F(" samples="));        Serial.print(seqNumber);
    Serial.print(F(" missed="));         Serial.print(missedTotal);
    Serial.print(F(" error_rows="));     Serial.print(errorRows);
    Serial.print(F(" max_work_us="));    Serial.println(maxWorkUs);
  } else {
    Serial.print(F("STATUS last_session_id=")); Serial.print(loadLastSessionId());
    Serial.print(F(" next_session_id="));       Serial.println(loadLastSessionId() + 1);
  }

  printHashPrefix();
  if (calValid) {
    Serial.print(F("STATUS cal=VALID gyro_bias_dps="));
    Serial.print(calBias[0], 3); Serial.write(','); Serial.print(calBias[1], 3); Serial.write(','); Serial.print(calBias[2], 3);
    Serial.print(F(" age_s=")); Serial.println((millis() - calAtMs) / 1000UL);
  } else {
    Serial.println(F("STATUS cal=NONE (run CALIBRATE)"));
  }

  if (!imuReady) return;
  if (mode == MODE_IDLE) {                 // idle: take a fresh reading
    Sample s;
    if (readImu(s) && s.accGyrOk) printLiveReading(s);
    else { printHashPrefix(); Serial.println(F("ERROR live read failed")); }
  } else if (haveLastSample) {             // busy: report the latest one we have
    printLiveReading(lastSample);
  }
}

void executeCommand(const char *cmd) {
  if      (strcmp(cmd, "START") == 0)     startRecording();
  else if (strcmp(cmd, "STOP") == 0) {
    if (mode == MODE_RECORDING)            stopRecording(F("user_stop"));
    else if (mode == MODE_CALIBRATING)   { mode = MODE_IDLE; printHashPrefix(); Serial.println(F("CAL_CANCELLED")); }
    else { printHashPrefix(); Serial.println(F("WARN not recording.")); }
  }
  else if (strcmp(cmd, "STATUS") == 0)    printStatus();
  else if (strcmp(cmd, "CALIBRATE") == 0) startCalibration();
  else if (strcmp(cmd, "HELP") == 0)      printHelp();
  else if (strcmp(cmd, "INIT") == 0) {
    if (mode != MODE_IDLE) { printHashPrefix(); Serial.println(F("ERROR INIT only allowed when idle. Send STOP first.")); }
    else if (initImu())    { printHashPrefix(); Serial.println(F("IMU_OK initialised")); }
  }
  else {
    printHashPrefix();
    Serial.print(F("ERROR unknown command '")); Serial.print(cmd);
    Serial.println(F("'. Send HELP for the list."));
  }
}

// Reads whatever bytes have arrived. Never waits, so sampling is not delayed.
void pollSerial() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (cmdOverflow) {
        printHashPrefix(); Serial.println(F("ERROR command too long, ignored."));
      } else if (cmdLen > 0) {
        cmdBuf[cmdLen] = '\0';
        executeCommand(cmdBuf);
      }
      cmdLen = 0;
      cmdOverflow = false;
    } else if (c == ' ' || c == '\t') {
      // ignore whitespace inside/around commands
    } else if (cmdLen < CMD_BUF_SIZE - 1) {
      cmdBuf[cmdLen++] = (c >= 'a' && c <= 'z') ? (char)(c - 32) : c;   // to upper case
    } else {
      cmdOverflow = true;
    }
  }
}

// ============================================================================
// 9. setup() and loop()
// ============================================================================

void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
  Serial.begin(SERIAL_BAUD);

  WIRE_PORT.begin();
  WIRE_PORT.setClock(400000);
  WIRE_PORT.setWireTimeout(3000, true);  // never hang forever on a stuck I2C bus (AVR core >= 1.8.3)

  printHashPrefix();
  Serial.print(F("BOOT SkiIMU_Logger fw=")); Serial.print(F(FW_VERSION));
  Serial.print(F(" baud=")); Serial.println(SERIAL_BAUD);

  if (initImu()) {
    printHashPrefix(); Serial.print(F("READY imu=OK rate_hz=")); Serial.print(SAMPLE_RATE_HZ);
    Serial.println(F(". Send HELP for commands. Not recording."));
  } else {
    printHashPrefix(); Serial.println(F("READY imu=FAILED. Fix the problem, then send INIT."));
  }

#if AUTO_START_RECORDING
  if (imuReady) startRecording();
#endif
}

void loop() {
  pollSerial();
  updateLed();

  if (mode == MODE_IDLE) return;

  if ((int32_t)(micros() - nextSampleUs) < 0) return;   // not time yet

  if (mode == MODE_RECORDING)        recordingTick();
  else if (mode == MODE_CALIBRATING) calibrationTick();
}
