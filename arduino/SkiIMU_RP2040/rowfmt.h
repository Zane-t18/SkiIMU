// rowfmt.h - text formatting and checksums shared by the sketch and the PC test.
// Plain C++ (no Arduino calls), so tests/rowfmt_test.cpp can compile it on a PC
// and check it against python/ski_crc.py and ski_core.py.
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <math.h>

// CRC-8/SMBUS: polynomial 0x07, start 0, no reflection. Same as firmware v1.1
// and python/ski_crc.py. Check value: crc8("123456789") == 0xF4.
static inline uint8_t crc8_update(uint8_t crc, uint8_t b) {
  crc ^= b;
  for (uint8_t i = 0; i < 8; i++) crc = (crc & 0x80) ? (uint8_t)((crc << 1) ^ 0x07) : (uint8_t)(crc << 1);
  return crc;
}

// CRC-32 (the zlib / PNG one) used to check a whole file copied to the PC.
static inline uint32_t crc32_update(uint32_t crc, const uint8_t *p, size_t n) {
  crc = ~crc;
  while (n--) {
    crc ^= *p++;
    for (uint8_t k = 0; k < 8; k++) crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
  }
  return ~crc;
}

// A tiny text builder that never overflows its buffer.
struct TextBuf {
  char  *p;
  size_t cap, len;
  TextBuf(char *buf, size_t capacity) : p(buf), cap(capacity), len(0) { if (cap) p[0] = 0; }
  void ch(char c) { if (len + 1 < cap) { p[len++] = c; p[len] = 0; } }
  void str(const char *s) { while (*s) ch(*s++); }
  void u32(uint32_t v) {
    char t[11]; int n = 0;
    do { t[n++] = (char)('0' + v % 10); v /= 10; } while (v);
    while (n) ch(t[--n]);
  }
  // Fixed-point print with 'dec' decimals (like Arduino's print(x, dec)).
  void fix(float v, uint8_t dec) {
    if (isnan(v) || isinf(v)) return;          // leaves the field empty (never invent a number)
    uint32_t scale = 1; for (uint8_t i = 0; i < dec; i++) scale *= 10;
    bool neg = v < 0; if (neg) v = -v;
    double scaled = (double)v * scale + 0.5;
    if (scaled > 4.0e9) scaled = 4.0e9;         // cannot happen with these sensors; guard anyway
    uint32_t n = (uint32_t)scaled;
    if (neg && n != 0) ch('-');
    u32(n / scale);
    if (dec) {
      ch('.');
      uint32_t frac = n % scale, d = scale / 10;
      while (d) { ch((char)('0' + (frac / d) % 10)); d /= 10; }
    }
  }
  // Session time "ms.mmm" from microseconds.
  void tms(uint32_t us) {
    u32(us / 1000u); ch('.');
    uint32_t r = us % 1000u;
    ch((char)('0' + r / 100)); ch((char)('0' + (r / 10) % 10)); ch((char)('0' + r % 10));
  }
};

// One data row, exactly the v1.1 layout:
// session_id,seq,t_ms,ax_g,ay_g,az_g,gx_dps,gy_dps,gz_dps,mx_uT,my_uT,mz_uT,temp_c,missed,cal,flags,crc
// accGyrOk=false -> the 6 motion fields and temp are EMPTY; magOk=false -> the 3 mag fields are EMPTY.
static inline size_t format_row(char *out, size_t cap, uint32_t sid, uint32_t seq, uint32_t t_us,
                                bool accGyrOk, bool magOk, const float acc[3], const float gyr[3],
                                const float mag[3], float tempC, uint32_t missed, bool cal, uint8_t flags) {
  TextBuf b(out, cap);
  b.u32(sid); b.ch(','); b.u32(seq); b.ch(','); b.tms(t_us); b.ch(',');
  if (accGyrOk) {
    for (int i = 0; i < 3; i++) { b.fix(acc[i], 4); b.ch(','); }
    for (int i = 0; i < 3; i++) { b.fix(gyr[i], 3); b.ch(','); }
  } else {
    b.str(",,,,,,");
  }
  if (accGyrOk && magOk) { for (int i = 0; i < 3; i++) { b.fix(mag[i], 2); b.ch(','); } }
  else b.str(",,,");
  if (accGyrOk) b.fix(tempC, 1);
  b.ch(',');
  b.u32(missed); b.ch(','); b.ch(cal ? '1' : '0'); b.ch(','); b.u32(flags);
  uint8_t c = 0;
  for (size_t i = 0; i < b.len; i++) c = crc8_update(c, (uint8_t)out[i]);   // checksum of everything before ",XX"
  static const char HEXDIG[] = "0123456789ABCDEF";
  b.ch(','); b.ch(HEXDIG[c >> 4]); b.ch(HEXDIG[c & 15]); b.ch('\n');
  return b.len;
}
