// fw_harness.cpp - runs the REAL SkiIMU_Logger.ino logic on a PC with a simulated clock, serial port, EEPROM and IMU.
//
// WHAT THIS TESTS:  command handling, state machine, CSV formatting, flags, calibration logic, session ids,
//                   missed-sample accounting, error handling, and that the output parses in the analysis tool.
// WHAT IT DOES NOT TEST: the real I2C bus, the real ICM-20948, real Uno timing, USB behaviour. Those need hardware.
//
// Modes
//   scripted (default):  fw_harness <script> <truth.csv> <eeprom.bin>     (virtual time, runs as fast as possible)
//   realtime:            fw_harness --realtime <truth.csv> <eeprom.bin>    (wall-clock time; stdin/stdout = the "serial port")
//
// Script commands (one per line):  SEND <text> | RUN <seconds> | FAILIMU 0/1 | ZEROBUS 0/1 | MAGOVF 0/1 | BEGINFAIL 0/1 | GAP <ms>
#include <vector>
#include <array>
#include <fstream>
#include <sstream>
#include <iostream>
#include <deque>
#include <algorithm>
#include <unistd.h>
#include <poll.h>
#include <time.h>
#include "mock/Arduino.h"
#include "mock/Wire.h"
#include "mock/EEPROM.h"
#include "mock/ICM_20948.h"

// ---------------- simulated environment ----------------
static uint64_t g_now_us = 0;                // virtual clock
static bool g_realtime = false;
static uint64_t g_rt_start_us = 0;
static uint64_t g_tx_busy_until = 0;         // model of the 64-byte UART TX buffer drained at 250 kbaud
static const uint64_t BYTE_US = 40;          // 10 bits / 250000 baud
static std::deque<char> g_rx;
static int g_led = 0;
SerialMock Serial;
TwoWire Wire;
EEPROMClass EEPROM;
SimSensor g_sim;
uint8_t sim_eeprom[1024];
static std::string g_eeprom_path;

static uint64_t wall_us() { timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return (uint64_t)ts.tv_sec * 1000000ULL + ts.tv_nsec / 1000; }
uint32_t micros() { return g_realtime ? (uint32_t)(wall_us() - g_rt_start_us) : (uint32_t)g_now_us; }
uint32_t millis() { return micros() / 1000; }
void sim_advance_us(uint64_t us) { if (!g_realtime) g_now_us += us; }
void delay(uint32_t ms) { if (g_realtime) usleep(ms * 1000); else g_now_us += (uint64_t)ms * 1000; }
void digitalWrite(int, int v) { g_led = v; }
void sim_eeprom_save() { if (!g_eeprom_path.empty()) { std::ofstream f(g_eeprom_path, std::ios::binary); f.write((char *)sim_eeprom, sizeof sim_eeprom); } }

int SerialMock::available() { return (int)g_rx.size(); }
int SerialMock::read() { if (g_rx.empty()) return -1; char c = g_rx.front(); g_rx.pop_front(); return (unsigned char)c; }
size_t SerialMock::write(uint8_t c) {
  if (!g_realtime) {
    // blocking model: the TX ring buffer holds 64 bytes; each byte takes 40 us on the wire
    uint64_t queued = g_tx_busy_until > g_now_us ? (g_tx_busy_until - g_now_us + BYTE_US - 1) / BYTE_US : 0;
    if (queued >= 64) g_now_us = g_tx_busy_until - 63 * BYTE_US;
    g_tx_busy_until = std::max(g_tx_busy_until, g_now_us) + BYTE_US;
  }
  putchar(c);
  return 1;
}

// ---------------- truth data (1 kHz, sensor frame, physical units) ----------------
static std::vector<std::array<double, 10>> g_truth;
static double g_truth_t0 = 0.0;
static void load_truth(const char *path) {
  std::ifstream f(path);
  std::string line;
  std::getline(f, line);                         // header
  while (std::getline(f, line)) {
    std::array<double, 10> r; std::stringstream ss(line); std::string tok; int k = -1; bool ok = true;
    while (std::getline(ss, tok, ',')) { if (k >= 0 && k < 10) r[k] = atof(tok.c_str()); k++; }
    if (k >= 10) g_truth.push_back(r); else ok = false;
    (void)ok;
  }
}
bool SimSensor::fetch(double t_s, double out[10]) {
  if (g_truth.empty()) return false;
  long i = (long)llround(t_s * 1000.0);
  if (i < 0) i = 0;
  if (i >= (long)g_truth.size()) i = (long)g_truth.size() - 1;
  for (int k = 0; k < 10; k++) out[k] = g_truth[i][k];
  return true;
}
static int16_t clip16(double v) { v = std::round(v); return (int16_t)std::max(-32768.0, std::min(32767.0, v)); }
ICM_20948_AGMT_t ICM_20948_I2C::getAGMT() {
  sim_advance_us(1200);                          // approx. time of a 23-byte I2C burst + bank switching at 400 kHz
  if (g_sim.read_fail) { status = ICM_20948_Stat_Err; return agmt; }
  status = ICM_20948_Stat_Ok;
  double v[10] = {0};
  double t = (double)(g_realtime ? (wall_us() - g_rt_start_us) : g_now_us) / 1e6 - g_truth_t0;
  g_sim.fetch(t, v);
  if (g_sim.all_zero) { memset(&agmt, 0, sizeof agmt); return agmt; }
  agmt.acc.axes.x = clip16(v[0] * g_sim.accScale); agmt.acc.axes.y = clip16(v[1] * g_sim.accScale); agmt.acc.axes.z = clip16(v[2] * g_sim.accScale);
  agmt.gyr.axes.x = clip16(v[3] * g_sim.gyrScale); agmt.gyr.axes.y = clip16(v[4] * g_sim.gyrScale); agmt.gyr.axes.z = clip16(v[5] * g_sim.gyrScale);
  agmt.mag.axes.x = clip16(v[6] / 0.15); agmt.mag.axes.y = clip16(v[7] / 0.15); agmt.mag.axes.z = clip16(v[8] / 0.15);
  agmt.tmp.val = clip16((v[9] - 21.0) * 333.87 + 21.0);
  agmt.magStat1 = 1; agmt.magStat2 = g_sim.mag_overflow ? 0x08 : 0;
  return agmt;
}

// ---------------- the firmware under test ----------------
#include "../../arduino/SkiIMU_Logger/SkiIMU_Logger.ino"

static void pump_stdin() {
  pollfd p{0, POLLIN, 0};
  while (poll(&p, 1, 0) > 0 && (p.revents & POLLIN)) {
    char buf[256]; ssize_t n = read(0, buf, sizeof buf);
    if (n <= 0) { g_rx.push_back('\0'); break; }
    for (ssize_t i = 0; i < n; i++) g_rx.push_back(buf[i]);
    p.revents = 0;
  }
}

int main(int argc, char **argv) {
  if (argc < 4) { fprintf(stderr, "usage: fw_harness <script|--realtime> <truth.csv> <eeprom.bin>\n"); return 2; }
  std::string mode = argv[1];
  g_realtime = (mode == "--realtime");
  load_truth(argv[2]);
  g_eeprom_path = argv[3];
  memset(sim_eeprom, 0xFF, sizeof sim_eeprom);
  { std::ifstream f(g_eeprom_path, std::ios::binary); if (f) f.read((char *)sim_eeprom, sizeof sim_eeprom); }
  setvbuf(stdout, nullptr, g_realtime ? _IOLBF : _IOFBF, 1 << 16);
  if (g_realtime) g_rt_start_us = wall_us();

  if (getenv("SIM_BEGIN_FAIL")) g_sim.begin_fail = true;   // boot with the IMU missing
  setup();
  if (g_realtime) {
    setvbuf(stdout, nullptr, _IONBF, 0);
    for (;;) { pump_stdin(); if (!g_rx.empty() && g_rx.back() == '\0') break; loop(); usleep(50); fflush(stdout); }
    return 0;
  }
  std::ifstream sc(mode);
  std::string line;
  while (std::getline(sc, line)) {
    if (line.empty() || line[0] == '%') continue;
    std::stringstream ss(line); std::string cmd; ss >> cmd;
    std::string rest; std::getline(ss, rest); if (!rest.empty() && rest[0] == ' ') rest.erase(0, 1);
    if (cmd == "SEND") { for (char c : rest) g_rx.push_back(c); g_rx.push_back('\n'); }
    else if (cmd == "RUN") {
      uint64_t end = g_now_us + (uint64_t)(atof(rest.c_str()) * 1e6);
      while (g_now_us < end) { loop(); g_now_us += 30; }
    }
    else if (cmd == "FAILIMU") g_sim.read_fail = atoi(rest.c_str());
    else if (cmd == "ZEROBUS") g_sim.all_zero = atoi(rest.c_str());
    else if (cmd == "MAGOVF") g_sim.mag_overflow = atoi(rest.c_str());
    else if (cmd == "BEGINFAIL") g_sim.begin_fail = atoi(rest.c_str());
    else if (cmd == "GAP") g_now_us += (uint64_t)(atof(rest.c_str()) * 1000);   // simulate the MCU being stuck
    else if (cmd == "TRUTHOFFSET") g_truth_t0 = atof(rest.c_str());
    else fprintf(stderr, "harness: unknown script command '%s'\n", cmd.c_str());
  }
  fflush(stdout);
  return 0;
}
