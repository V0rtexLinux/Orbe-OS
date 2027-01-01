#pragma once
// Baseado em voice_buddy/servo.h e servo_snippet/servo_ctl.h do deskbot (Apache-2.0).
// Alterado para o Orbe: desligado por padrão; usa o barramento compartilhado SDA15/SCL14
// e PCA9685 em 0x41..0x47, preservando emergência (GPIO18) e NTC (GPIO16).
#include <Arduino.h>
#include <atomic>
#include "config.h"
#include "link_config.h"
#if ORBE_ENABLE_SERVOS
#include <Wire.h>
#endif

namespace servo {
static const int MAX_DEG = linkcfg::SERVO_LIMIT_DEG;
enum Act : uint8_t { A_WIGGLE, A_CENTER, A_ANGLE };
static std::atomic<bool> blocked{false};
static std::atomic<uint32_t> stops{0};

#if ORBE_ENABLE_SERVOS
static const uint16_t US_CENTER = 1500, US_MIN = 1200, US_MAX = 1800;
static std::atomic<uint8_t> addr{0};
struct Cmd { uint8_t ch; Act act; int8_t deg; uint32_t generation; };
static QueueHandle_t q = nullptr;
static std::atomic<bool> busy{false};
static const int SDA_PIN = orbe::PIN_I2C_SDA, SCL_PIN = orbe::PIN_I2C_SCL;

static bool wr(uint8_t a, uint8_t r, const uint8_t *d, size_t n) {
  Wire.beginTransmission(a); Wire.write(r);
  for (size_t i = 0; i < n; ++i) Wire.write(d[i]);
  return Wire.endTransmission() == 0;
}
static int rd(uint8_t a, uint8_t r) {
  Wire.beginTransmission(a); Wire.write(r);
  if (Wire.endTransmission(false)) return -1;
  if (Wire.requestFrom((int)a, 1) != 1) return -1;
  return Wire.read();
}
static bool pulse(uint8_t ch, uint16_t us) {
  uint8_t a = addr.load();
  if (!a || ch > 1) return false;
  uint8_t d[4] = {0, 0, 0, 0x10};
  if (us) {
    if (us < US_MIN) us = US_MIN;
    if (us > US_MAX) us = US_MAX;
    uint16_t t = (uint16_t)(((uint32_t)us * 4096UL + 9994UL) / 19988UL);
    d[2] = t & 0xFF; d[3] = (t >> 8) & 0x0F;
  }
  return wr(a, (uint8_t)(0x06 + 4 * ch), d, 4);
}
static uint16_t usFor(int deg) {
  return (uint16_t)(US_CENTER + linkcfg::clampServo(deg) * 10);
}
static bool init() {
  static bool ready = false;
  if (ready) return true;
  uint8_t a = addr.load();
  const uint8_t sleep = 0x30;   // AI | SLEEP; sem all-call no barramento compartilhado
  const uint8_t pre = 121;      // 50 Hz
  const uint8_t wake = 0x20;
  const uint8_t mode2 = 0x04;
  bool ok = pulse(0, 0) && pulse(1, 0) &&
            wr(a, 0x00, &sleep, 1) && wr(a, 0xFE, &pre, 1) && wr(a, 0x01, &mode2, 1) &&
            wr(a, 0x00, &wake, 1);
  delay(2);
  ready = ok && rd(a, 0xFE) == 121;
  return ready;
}
static bool cancelled(const Cmd &c) {
  return blocked.load() || c.generation != stops.load() ||
         digitalRead(orbe::PIN_EMERGENCY) == LOW;
}
static bool hold(const Cmd &c, int deg, int ms) {
  if (cancelled(c)) return false;
  if (!pulse(c.ch, usFor(deg))) return false;
  for (int t = 0; t < ms; t += 10) {
    if (cancelled(c)) return false;
    delay(10);
  }
  return !cancelled(c);
}
static void task(void *) {
  Cmd c;
  for (;;) {
    if (xQueueReceive(q, &c, portMAX_DELAY) != pdTRUE) continue;
    busy = true;
    if (!cancelled(c) && init()) {
      if (c.act == A_WIGGLE) {
        const int seq[4] = {0, 25, -25, 0};
        const int ms[4] = {350, 450, 550, 400};
        for (int i = 0; i < 4; ++i) if (!hold(c, seq[i], ms[i])) break;
      } else {
        hold(c, c.act == A_CENTER ? 0 : c.deg, 600);
      }
      pulse(c.ch, 0);   // Libera o servo depois de cada movimento.
    }
    busy = false;
  }
}
static const char *request(int ch, Act act, int deg = 0) {
  if (blocked.load() || digitalRead(orbe::PIN_EMERGENCY) == LOW) return "emergency_active";
  if (ch != 0 && ch != 1) return "invalid_channel";
  if (!addr.load()) return "no_pca9685";
  if (digitalRead(orbe::PIN_EMERGENCY) == LOW) return "emergency_active";
  Cmd c = {(uint8_t)ch, act, (int8_t)linkcfg::clampServo(deg), stops.load()};
  if (!q || xQueueSend(q, &c, 0) != pdTRUE) return "servo_busy";
  return nullptr;
}
static void begin() {
  // 0x40 é o ES7210; nunca escrever nesse endereço.
  for (uint8_t a = 0x41; a <= 0x47; ++a) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() != 0) continue;
    if (rd(a, 0x02) == 0xE2 && rd(a, 0x05) == 0xE0) { addr = a; break; }
  }
  if (!addr.load()) return;
  q = xQueueCreate(4, sizeof(Cmd));
  if (!q || xTaskCreatePinnedToCore(task, "servo", 3072, nullptr, 1, nullptr, 1) != pdPASS) {
    addr = 0;
  }
}
static void stop() {
  blocked = true;
  ++stops;
  if (q) xQueueReset(q);
}
#else
static const char *request(int, Act, int = 0) { return "servos_disabled"; }
static void begin() {}
static void stop() { blocked = true; ++stops; }
#endif

inline void setBlocked(bool b) {
  if (b) { if (!blocked.load()) stop(); }
  else blocked = false;
}
}  // namespace servo
