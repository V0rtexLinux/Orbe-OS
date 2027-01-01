#pragma once
// Backend real da fiação guiada. Só usa pull fraco e pulsos curtos em pinos seguros.
#include <Arduino.h>
#include <Wire.h>
#include "driver/gpio.h"
#include "wiring.h"
#include "termico_hw.h"

namespace wiring {

struct Board : Backend {
  Level readPullUp(int gpio) override {
    if (!safePin(gpio)) return L_FLOAT;
    pinMode(gpio, INPUT_PULLUP);
    delayMicroseconds(80);
    int v = digitalRead(gpio);
    pinMode(gpio, gpio == 18 ? INPUT_PULLUP : INPUT);
    return v ? L_HIGH : L_LOW;
  }
  Level readPullDown(int gpio) override {
    if (!safePin(gpio) || inputOnlyPin(gpio)) return L_FLOAT;
    pinMode(gpio, INPUT_PULLDOWN);
    delayMicroseconds(80);
    int v = digitalRead(gpio);
    pinMode(gpio, INPUT);
    return v ? L_HIGH : L_LOW;
  }
  bool driveAndRead(int drive, int level, int read, bool pullUp) override {
    if (!safePin(drive) || !safePin(read) || inputOnlyPin(drive) || drive == read) return false;
    pinMode(read, pullUp ? INPUT_PULLUP : INPUT_PULLDOWN);
    pinMode(drive, OUTPUT);
    digitalWrite(drive, level ? HIGH : LOW);
    delayMicroseconds(PROBE_PULSE_US);
    bool v = digitalRead(read) == HIGH;
    pinMode(drive, INPUT);     // Solta o pino logo após o pulso
    pinMode(read, INPUT);
    return v;
  }
  int readMilliVolts(int gpio) override {
    if (gpio != 16) return -1;
    int mv = -1;
    // Mesmo ADC2 do NTC: falha vira -1 para a fiação não aceitar leitura falsa.
    return termico::hwReadMv(&mv) ? mv : -1;
  }
  bool i2cAck(uint8_t addr) override {
    Wire.beginTransmission(addr);
    return Wire.endTransmission() == 0;
  }
  Level lineLevel(int gpio) override {
    // Lê o nível do pad sem reconfigurar o barramento I2C.
    return gpio_get_level((gpio_num_t)gpio) ? L_HIGH : L_LOW;
  }
  bool batteryPresent() override { return battery; }
  bool vbusPresent() override { return vbus; }
  bool battery = false;
  bool vbus = false;
};

}  // namespace wiring
