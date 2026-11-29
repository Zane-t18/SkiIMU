#pragma once
#include "Arduino.h"
class TwoWire {
 public:
  void begin() {}
  void setClock(uint32_t) {}
  void setWireTimeout(uint32_t = 25000, bool = false) {}
};
extern TwoWire Wire;
