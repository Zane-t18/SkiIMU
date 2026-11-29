// HOST-SIDE MOCK of the SparkFun ICM_20948 API surface used by SkiIMU_Logger.ino.
// The names/signatures below were checked against SparkFun_ICM-20948_ArduinoLibrary v1.3.2 (real compile
// for ATmega328P succeeded). The values come from a recorded "truth" file (see fw_harness.cpp).
#pragma once
#include "Arduino.h"
#include "Wire.h"

enum ICM_20948_Status_e { ICM_20948_Stat_Ok = 0, ICM_20948_Stat_Err, ICM_20948_Stat_WrongID };
enum ICM_20948_Internal_e { ICM_20948_Internal_Acc = 1, ICM_20948_Internal_Gyr = 2, ICM_20948_Internal_Mag = 4, ICM_20948_Internal_Tmp = 8, ICM_20948_Internal_Mst = 16 };
#define ICM_20948_Sample_Mode_Continuous 1
enum ICM_20948_ACCEL_CONFIG_FS_SEL_e { gpm2 = 0, gpm4, gpm8, gpm16 };
enum ICM_20948_GYRO_CONFIG_1_FS_SEL_e { dps250 = 0, dps500, dps1000, dps2000 };
enum ICM_20948_ACCEL_CONFIG_DLPCFG_e { acc_d246bw_n265bw = 0, acc_d111bw4_n136bw = 2, acc_d50bw4_n68bw8 = 3, acc_d23bw9_n34bw4 = 4, acc_d11bw5_n17bw = 5, acc_d5bw7_n8bw3 = 6, acc_d473bw_n499bw = 7 };
enum ICM_20948_GYRO_CONFIG_1_DLPCFG_e { gyr_d196bw6_n229bw8 = 0, gyr_d151bw8_n187bw6, gyr_d119bw5_n154bw3, gyr_d51bw2_n73bw3, gyr_d23bw9_n35bw9, gyr_d11bw6_n17bw8, gyr_d5bw7_n8bw9, gyr_d361bw4_n376bw5 };
struct ICM_20948_fss_t { ICM_20948_ACCEL_CONFIG_FS_SEL_e a; ICM_20948_GYRO_CONFIG_1_FS_SEL_e g; };
struct ICM_20948_dlpcfg_t { ICM_20948_ACCEL_CONFIG_DLPCFG_e a; ICM_20948_GYRO_CONFIG_1_DLPCFG_e g; };
struct ICM_20948_axis3_t { struct { int16_t x, y, z; } axes; };
struct ICM_20948_AGMT_t {
  ICM_20948_axis3_t acc, gyr, mag;
  struct { int16_t val; } tmp;
  ICM_20948_fss_t fss;
  uint8_t magStat1, magStat2;
};

// fault injection + data source (implemented in fw_harness.cpp)
struct SimSensor {
  bool begin_fail = false;
  bool read_fail = false;       // getAGMT() returns an error
  bool all_zero = false;        // bus returns all zeros
  bool mag_overflow = false;
  double accScale = 2048.0, gyrScale = 16.4;
  bool fetch(double t_s, double out[10]);   // ax ay az gx gy gz mx my mz temp
};
extern SimSensor g_sim;

class ICM_20948_I2C {
 public:
  ICM_20948_Status_e status = ICM_20948_Stat_Ok;
  ICM_20948_AGMT_t agmt{};
  void begin(TwoWire &, bool) { status = g_sim.begin_fail ? ICM_20948_Stat_Err : ICM_20948_Stat_Ok; }
  const char *statusString() { return status == ICM_20948_Stat_Ok ? "All is well." : "General Error"; }
  ICM_20948_Status_e setSampleMode(uint8_t, uint8_t) { return status = ICM_20948_Stat_Ok; }
  ICM_20948_Status_e setFullScale(uint8_t, ICM_20948_fss_t f) {
    g_sim.accScale = 32768.0 / (2 << (int)f.a);  // gpm2->16384 ... gpm16->2048
    static const double g[4] = {131.0, 65.5, 32.8, 16.4};
    g_sim.gyrScale = g[(int)f.g];
    return status = ICM_20948_Stat_Ok;
  }
  ICM_20948_Status_e setDLPFcfg(uint8_t, ICM_20948_dlpcfg_t) { return status = ICM_20948_Stat_Ok; }
  ICM_20948_Status_e enableDLPF(uint8_t, bool) { return status = ICM_20948_Stat_Ok; }
  ICM_20948_AGMT_t getAGMT();
  float accX() { return agmt.acc.axes.x / (float)g_sim.accScale * 1000.0f; }
  float accY() { return agmt.acc.axes.y / (float)g_sim.accScale * 1000.0f; }
  float accZ() { return agmt.acc.axes.z / (float)g_sim.accScale * 1000.0f; }
  float gyrX() { return agmt.gyr.axes.x / (float)g_sim.gyrScale; }
  float gyrY() { return agmt.gyr.axes.y / (float)g_sim.gyrScale; }
  float gyrZ() { return agmt.gyr.axes.z / (float)g_sim.gyrScale; }
  float magX() { return agmt.mag.axes.x * 0.15f; }
  float magY() { return agmt.mag.axes.y * 0.15f; }
  float magZ() { return agmt.mag.axes.z * 0.15f; }
  float temp() { return ((agmt.tmp.val - 21) / 333.87f) + 21.0f; }
};
