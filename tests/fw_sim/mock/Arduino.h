// Minimal HOST-SIDE stand-in for Arduino.h, used ONLY by the firmware simulator in tests/fw_sim.
// It lets the real SkiIMU_Logger.ino logic run on a PC so its serial output can be checked.
// It is NOT the real Arduino core and says nothing about real timing on the Uno.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cmath>
#include <cstdlib>
#include <string>

class __FlashStringHelper;
#define F(x) (reinterpret_cast<const __FlashStringHelper *>(x))
#define PSTR(x) (x)
#define LED_BUILTIN 13
#define HIGH 1
#define LOW 0
#define OUTPUT 1

// ---- simulated time (see fw_harness.cpp) ----
uint32_t micros();
uint32_t millis();
void delay(uint32_t ms);
void sim_advance_us(uint64_t us);
inline void pinMode(int, int) {}
void digitalWrite(int pin, int val);

#define PROGMEM
#define pgm_read_byte(addr) (*(const uint8_t *)(addr))

class Print {
 public:
  virtual ~Print() {}
  virtual size_t write(uint8_t c) = 0;
  size_t write(char c) { return write((uint8_t)c); }
  size_t print(const char *s) { size_t n = 0; while (*s) n += write((uint8_t)*s++); return n; }
  size_t print(const __FlashStringHelper *s) { return print(reinterpret_cast<const char *>(s)); }
  size_t print(unsigned char v) { return print((unsigned long)v); }
  size_t print(char c) { return write((uint8_t)c); }
  size_t print(int v) { return print((long)v); }
  size_t print(unsigned int v) { return print((unsigned long)v); }
  size_t print(long v) { char b[32]; snprintf(b, sizeof b, "%ld", v); return print(b); }
  size_t print(unsigned long v) { char b[32]; snprintf(b, sizeof b, "%lu", v); return print(b); }
  size_t print(double v, int digits = 2) { char b[64]; snprintf(b, sizeof b, "%.*f", digits, v); return print(b); }
  size_t println() { return write((uint8_t)'\r') + write((uint8_t)'\n'); }
  template <typename T> size_t println(T v) { return print(v) + println(); }
  template <typename T> size_t println(T v, int d) { return print(v, d) + println(); }
};

struct SerialMock : public Print {
  void begin(unsigned long) {}
  int available();
  int read();
  void flush() {}
  using Print::write;
  size_t write(uint8_t c) override;
};
extern SerialMock Serial;
