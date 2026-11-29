#pragma once
#include "Arduino.h"
// 1 KB EEPROM that is loaded from / saved to a file so "power cycles" keep the session counter.
extern uint8_t sim_eeprom[1024];
void sim_eeprom_save();
struct EEPROMClass {
  template <typename T> T &get(int addr, T &t) { memcpy(&t, sim_eeprom + addr, sizeof(T)); return t; }
  template <typename T> const T &put(int addr, const T &t) { memcpy(sim_eeprom + addr, &t, sizeof(T)); sim_eeprom_save(); return t; }
};
extern EEPROMClass EEPROM;
