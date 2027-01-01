#pragma once
// Modo montagem na placa: lê sensores, aplica os detectores de assembly_sense.h,
// reage no rosto na hora e envia eventos pela serial e pela bridge.
#include <Arduino.h>
#include <Wire.h>
#include <Preferences.h>
#include <ArduinoJson.h>
#include "assembly_sense.h"
#include "wiring_hw.h"
#include "termico_hw.h"

namespace assembly {


constexpr uint8_t AXP_ADDR = 0x34;
constexpr uint32_t FACE_HOLD_MS = 2500;     // Tempo do rosto de reação antes de voltar
constexpr uint32_t BOOT_SETTLE_MS = 4000;   // Espera antes de comparar o diário
constexpr uint32_t IMU_STALE_MS = 500;

static sense::Heat heat;
static sense::I2CScan scan;
static sense::Power power;
static sense::Imu imu;
static sense::Touch touch;
static sense::Limiter limiter;

static bool mode = false;            // Modo montagem: reações faladas
static bool axpOk = false;
static bool diaryDone = false;
static uint32_t bootAt = 0;
static char diaryText[200] = "";
static bool diaryPending = false;

// Última leitura, para device_status e calibração.
static float temps[sense::HEAT_SENSORS] = {NAN, NAN, NAN};
static uint16_t battMv = 0;
static bool vbus = false, battery = false, charging = false;
static termico::Monitor thermal;
static bool chargeEnabled = false;
static int chargeMa = 0;
static uint32_t lastThermal = 0;
static bool thermalStarted = false;
static bool thermalAdcOk = false;

// Amostra do IMU publicada pela tarefa do IMU.
struct Sample { float ax, ay, az, gyro, qmiTemp; uint32_t at; uint32_t seq; };
static Sample sample = {0, 0, 1, 0, NAN, 0, 0};
static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;

// Fila para a tarefa de rede.
struct Msg { char json[640]; };
static QueueHandle_t outbox = nullptr;
static std::atomic<bool> modeNotify{false};

// Reação local pendente para o loop principal.
static char facePending[16] = "";
static std::atomic<bool> faceReady{false};

inline void publishImu(float ax, float ay, float az, float gyro, float qmiTemp, uint32_t now) {
  portENTER_CRITICAL(&mux);
  sample.ax = ax; sample.ay = ay; sample.az = az; sample.gyro = gyro;
  if (isfinite(qmiTemp)) sample.qmiTemp = qmiTemp;
  sample.at = now;
  ++sample.seq;
  portEXIT_CRITICAL(&mux);
}

static int axpRead(uint8_t reg) {
  Wire.beginTransmission(AXP_ADDR);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return -1;
  if (Wire.requestFrom((int)AXP_ADDR, 1) != 1) return -1;
  return Wire.read();
}
static bool axpWrite(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(AXP_ADDR);
  Wire.write(reg);
  Wire.write(val);
  return Wire.endTransmission() == 0;
}
static bool axpSetBit(uint8_t reg, uint8_t bit) {
  int v = axpRead(reg);
  if (v < 0) return false;
  return axpWrite(reg, (uint8_t)(v | (1 << bit)));
}
static bool axpClrBit(uint8_t reg, uint8_t bit) {
  int v = axpRead(reg);
  if (v < 0) return false;
  return axpWrite(reg, (uint8_t)(v & ~(1 << bit)));
}

// Mesmos registradores da XPowersLib: ICC em 0x62 e carga da célula no bit 1 de 0x18.
static bool axpSetChargeMa300() {
  int v = axpRead(termico::AXP_REG_ICC);
  if (v < 0) return false;
  uint8_t next = (uint8_t)((v & 0xE0) | termico::AXP_ICC_300MA);
  if ((v & 0x1F) == termico::AXP_ICC_300MA) { chargeMa = termico::CHARGE_MA; return true; }
  if (!axpWrite(termico::AXP_REG_ICC, next)) return false;
  chargeMa = termico::CHARGE_MA;
  return true;
}
static bool axpSetChargeEnabled(bool on) {
  bool ok = on ? axpSetBit(termico::AXP_REG_CHG, 1) : axpClrBit(termico::AXP_REG_CHG, 1);
  if (ok) chargeEnabled = on;
  return ok;
}
static void axpRefreshCharge() {
  int icc = axpRead(termico::AXP_REG_ICC);
  if (icc >= 0) chargeMa = termico::iccToMa((uint8_t)icc);
  int chg = axpRead(termico::AXP_REG_CHG);
  if (chg >= 0) chargeEnabled = (chg >> 1) & 1;
}
static void applyChargePolicy() {
  if (!axpOk) return;
  axpSetChargeMa300();
  if (thermal.chargeCut) axpSetChargeEnabled(false);
  else {
    axpSetChargeMa300();   // Reafirma 300 mA sempre que a carga volta
    axpSetChargeEnabled(true);
  }
  axpRefreshCharge();
}

static void saveMode() {
  Preferences p;
  if (p.begin("orbe-body", false)) { p.putBool("assembly", mode); p.end(); }
}

inline bool enabled() { return mode; }
inline void setMode(bool on) {
  if (on == mode) return;
  mode = on;
  saveMode();
  modeNotify = true;
}

static void react(sense::Event e) {
  const char *f = sense::eventFace(e);
  if (!f) return;
  strlcpy(facePending, f, sizeof(facePending));
  faceReady = true;
}

// Retira o rosto de reação, se houver.
inline bool takeFace(char *out, size_t size) {
  if (!faceReady.exchange(false)) return false;
  strlcpy(out, facePending, size);
  return true;
}

static void describe(const sense::Out &o, char *buf, size_t size) {
  switch (o.type) {
    case sense::EV_HEAT_NEAR: snprintf(buf, size, "Calor chegando perto"); break;
    case sense::EV_TOO_HOT: snprintf(buf, size, "Quente demais"); break;
    case sense::EV_PART_ADDED: snprintf(buf, size, "Peca nova: %s", sense::partName(o.addr)); break;
    case sense::EV_PART_REMOVED: snprintf(buf, size, "Peca removida: %s", sense::partName(o.addr)); break;
    case sense::EV_BOOT_DIFF: snprintf(buf, size, "%s", diaryText); break;
    default: snprintf(buf, size, "%s", sense::eventName(o.type)); break;
  }
}

static void emitEvent(const sense::Out &o, uint32_t now) {
  JsonDocument d;
  d["event"] = "body_event";
  d["name"] = sense::eventName(o.type);
  d["assembly"] = mode;
  d["critical"] = sense::critical(o.type);
  d["t_ms"] = now;
  JsonObject data = d["data"].to<JsonObject>();
  if (o.addr) {
    char a[8];
    snprintf(a, sizeof(a), "0x%02X", o.addr);
    data["addr"] = a;
    data["part"] = sense::partName(o.addr);
  }
  if (o.sensor >= 0) {
    static const char *const sn[3] = {"qmi8658", "axp2101", "esp32s3"};
    data["sensor"] = sn[o.sensor];
  }
  if (o.type == sense::EV_HEAT_NEAR || o.type == sense::EV_TOO_HOT ||
      o.type == sense::EV_HEAT_CLEAR || o.type == sense::EV_TOO_HOT_CLEAR) {
    data["rise_c"] = roundf(o.value * 10) / 10;
    if (isfinite(temps[0])) data["qmi_c"] = roundf(temps[0] * 10) / 10;
    if (isfinite(temps[1])) data["axp_c"] = roundf(temps[1] * 10) / 10;
    if (isfinite(temps[2])) data["esp_c"] = roundf(temps[2] * 10) / 10;
  } else if (o.type >= sense::EV_VBUS_IN && o.type <= sense::EV_BATTERY_LOW) {
    data["battery_mv"] = (int)o.value;
  } else if (o.value != 0) {
    data["level"] = roundf(o.value * 1000) / 1000;
  }
  if (o.type == sense::EV_BOOT_DIFF) data["diff"] = diaryText;
  char text[200];
  describe(o, text, sizeof(text));
  d["text"] = text;

  char line[512];
  size_t n = serializeJson(d, line, sizeof(line));
  if (n && n < sizeof(line)) Serial.println(line);   // Para o Pi

  // Para a bridge: mesmo conteúdo com type=body_event.
  d.remove("event");
  d["type"] = "body_event";
  Msg m{};
  n = serializeJson(d, m.json, sizeof(m.json));
  if (outbox && n && n < sizeof(m.json)) {
    if (xQueueSend(outbox, &m, 0) != pdTRUE) {
      Msg drop;
      xQueueReceive(outbox, &drop, 0);
      xQueueSend(outbox, &m, 0);
    }
  }
  react(o.type);
}

static void offer(uint32_t now, const sense::Out &o) {
  if (limiter.offer(now, o)) emitEvent(o, now);
}

// Chamado pela tarefa de rede. Devolve próximo evento pendente.
inline bool takeOutgoing(char *out, size_t size) {
  if (!outbox) return false;
  Msg m;
  if (xQueueReceive(outbox, &m, 0) != pdTRUE) return false;
  strlcpy(out, m.json, size);
  return true;
}
inline bool takeModeNotify() { return modeNotify.exchange(false); }

static void scanBus(bool seen[128]) {
  memset(seen, 0, 128 * sizeof(bool));
  for (uint8_t a = 0x08; a <= 0x77; ++a) {
    Wire.beginTransmission(a);
    seen[a] = Wire.endTransmission() == 0;
  }
}

static bool displayOkFlag = false;

static sense::Inventory inventory(const bool *stable) {
  sense::Inventory inv;
  for (int a = 1; a < 128; ++a) if (stable[a]) inv.set((uint8_t)a);
  inv.battery = battery;
  inv.display = displayOkFlag;
  inv.speaker = stable[0x18];
  inv.mic = stable[0x40];
  return inv;
}
inline void setDisplayOk(bool ok) { displayOkFlag = ok; }

static void diary(uint32_t now) {
  if (diaryDone || now - bootAt < BOOT_SETTLE_MS || !scan.ready) return;
  diaryDone = true;
  sense::Inventory cur = inventory(scan.stable);
  Preferences p;
  sense::Inventory old;
  bool have = false;
  if (p.begin("orbe-body", false)) {
    if (p.getBytesLength("inv") == sizeof(old)) have = p.getBytes("inv", &old, sizeof(old)) == sizeof(old);
    if (!have || !(old == cur)) p.putBytes("inv", &cur, sizeof(cur));
    p.end();
  }
  if (!have) return;
  int changes = sense::diffInventory(old, cur, diaryText, sizeof(diaryText));
  if (changes > 0) diaryPending = true;
}

static bool wiringOn = false;
static wiring::Detector wires;

inline void begin(bool displayOk, uint32_t now) {
  bootAt = now;
  displayOkFlag = displayOk;
  outbox = xQueueCreate(8, sizeof(Msg));
  Preferences p;
  if (p.begin("orbe-body", true)) { mode = p.getBool("assembly", false); wiringOn = p.getBool("wiring", false); wires.loadProgress(p.getUInt("wire", 0)); p.end(); }
  axpOk = axpRead(0x00) >= 0;
  if (axpOk) {
    axpSetBit(0x30, 4);   // ADC de temperatura interna do AXP2101
    axpSetBit(0x30, 0);   // ADC de tensão da bateria
    axpSetChargeMa300();
    axpSetChargeEnabled(false);  // Sem temperatura válida a carga fica cortada
  }
  thermalAdcOk = termico::hwBegin();
  pinMode(termico::NTC_ADC_GPIO, INPUT);
}

static uint32_t lastHeat = 0, lastScan = 0, lastPower = 0, lastImuSeq = 0, lastImuAt = 0;

static void pollPower(uint32_t now) {
  if (!axpOk || now - lastPower < sense::POWER_POLL_MS) return;
  lastPower = now;
  int s1 = axpRead(0x00), s2 = axpRead(0x01);
  if (s1 < 0 || s2 < 0) return;
  battery = (s1 >> 3) & 1;
  vbus = ((s2 >> 3) & 1) == 0 && ((s1 >> 5) & 1);   // VBUS presente e válido
  charging = (s2 >> 5) == 0x01;
  int hi = axpRead(0x34), lo = axpRead(0x35);
  battMv = battery && hi >= 0 && lo >= 0 ? (uint16_t)(((hi & 0x1F) << 8) | lo) : 0;
  int th = axpRead(0x3C), tl = axpRead(0x3D);
  if (th >= 0 && tl >= 0) {
    uint16_t raw = (uint16_t)(((th & 0x3F) << 8) | tl);
    temps[1] = raw ? 22.0f + (7274.0f - raw) / 20.0f : NAN;
  }
  sense::Out out[4];
  int n = power.update(vbus, battery, charging, battMv, out, 4);
  for (int i = 0; i < n; ++i) offer(now, out[i]);
}

static void emitThermal(uint32_t now) {
  JsonDocument d;
  d["event"] = "body_event";
  d["name"] = termico::stateName(thermal.state);
  d["assembly"] = mode;
  d["critical"] = termico::critical(thermal.state);
  d["t_ms"] = now;
  JsonObject data = d["data"].to<JsonObject>();
  data["state"] = termico::stateName(thermal.state);
  if (isfinite(thermal.lastTemp)) data["battery_temp_c"] = roundf(thermal.lastTemp * 10) / 10;
  if (thermal.lastMv >= 0) data["battery_ntc_mv"] = thermal.lastMv;
  data["charge_enabled"] = chargeEnabled;
  data["charge_current_ma"] = chargeMa;
  char text[160];
  if (thermal.state == termico::ST_ALERT)
    snprintf(text, sizeof(text), "Bateria em %.1f C: alerta termico", thermal.lastTemp);
  else if (thermal.state == termico::ST_CUT_HOT)
    snprintf(text, sizeof(text), "Bateria quente (%.1f C): carga cortada", thermal.lastTemp);
  else if (thermal.state == termico::ST_CUT_COLD)
    snprintf(text, sizeof(text), "Bateria fria (%.1f C): carga cortada", thermal.lastTemp);
  else if (thermal.state == termico::ST_FAULT_OPEN)
    snprintf(text, sizeof(text), "NTC da bateria aberto: carga cortada");
  else if (thermal.state == termico::ST_FAULT_SHORT)
    snprintf(text, sizeof(text), "NTC da bateria em curto: carga cortada");
  else if (thermal.state == termico::ST_ADC_UNAVAILABLE)
    snprintf(text, sizeof(text), "ADC do NTC indisponivel: carga cortada");
  else
    snprintf(text, sizeof(text), "Bateria em %.1f C (normal)", thermal.lastTemp);
  d["text"] = text;
  char line[512];
  size_t n = serializeJson(d, line, sizeof(line));
  if (n && n < sizeof(line)) Serial.println(line);
  d.remove("event");
  d["type"] = "body_event";
  Msg m{};
  n = serializeJson(d, m.json, sizeof(m.json));
  if (outbox && n && n < sizeof(m.json)) {
    if (xQueueSend(outbox, &m, 0) != pdTRUE) {
      Msg drop;
      xQueueReceive(outbox, &drop, 0);
      xQueueSend(outbox, &m, 0);
    }
  }
  const char *f = termico::stateFace(thermal.state);
  if (f) {
    strlcpy(facePending, f, sizeof(facePending));
    faceReady = true;
  }
}

static void pollThermal(uint32_t now) {
  if (thermalStarted && now - lastThermal < termico::POLL_MS) return;
  thermalStarted = true;
  lastThermal = now;
  int mv = -1;
  bool ok = thermalAdcOk && termico::hwSampleMedian(&mv);
  bool changed = ok ? thermal.applyMv(mv) : thermal.applyAdcFail();
  applyChargePolicy();
  if (changed) emitThermal(now);
}

static void pollHeat(uint32_t now, const Sample &s, bool imuFresh) {
  if (now - lastHeat < sense::HEAT_SAMPLE_MS) return;
  lastHeat = now;
  temps[0] = imuFresh ? s.qmiTemp : NAN;
  temps[2] = temperatureRead();
  sense::Out out[2];
  int n = heat.update(now, temps, out);
  for (int i = 0; i < n; ++i) offer(now, out[i]);
}

static void pollScan(uint32_t now) {
  if (now - lastScan < sense::I2C_SCAN_MS) return;
  lastScan = now;
  bool seen[128];
  scanBus(seen);
  sense::Out out[8];
  int n = scan.update(seen, out, 8);
  for (int i = 0; i < n; ++i) offer(now, out[i]);
}


static wiring::Board board;
static uint32_t lastWire = 0;

static void saveProgress();
inline void resetWiring() { wires.reset(); saveProgress(); }
inline void clearWiringFault() { wires.clearFault(); }
inline bool wiringEnabled() { return wiringOn; }
inline void setWiring(bool on) {
  wiringOn = on;
  Preferences p;
  if (p.begin("orbe-body", false)) { p.putBool("wiring", on); p.end(); }
}

static void saveProgress() {
  Preferences p;
  if (p.begin("orbe-body", false)) { p.putUInt("wire", wires.progressMask()); p.end(); }
}

static char linePending[160] = "";
static std::atomic<bool> lineReady{false};

static void emitWire(const wiring::Event &e, uint32_t now) {
  const wiring::Step &st = wiring::PLAN[e.step < 0 ? 0 : e.step];
  JsonDocument d;
  d["event"] = "body_event";
  d["name"] = wiring::resultName(e.result);
  d["assembly"] = mode;
  d["critical"] = e.result == wiring::R_WRONG;
  d["t_ms"] = now;
  JsonObject data = d["data"].to<JsonObject>();
  data["step"] = e.step + 1;
  data["id"] = st.id;
  data["part"] = st.part;
  data["pin"] = st.pin;
  if (st.gpio >= 0) data["gpio"] = st.gpio;
  data["ok"] = e.result == wiring::R_MADE;
  data["status"] = e.result == wiring::R_WRONG ? "wrong" : (e.result == wiring::R_MADE ? "ok" : "lost");
  if (e.result == wiring::R_WRONG) data["reason"] = e.reason;
  int next = wires.current();
  if (next >= 0) data["next"] = wiring::PLAN[next].next;
  char text[220];
  if (e.result == wiring::R_WRONG) snprintf(text, sizeof(text), "Conexao errada: %s", e.reason);
  else if (e.result == wiring::R_LOST) snprintf(text, sizeof(text), "Perdi a conexao de %s (%s)", st.pin, st.part);
  else snprintf(text, sizeof(text), "Senti %s de %s", st.pin, st.part);
  d["text"] = text;
  char line[560];
  size_t n = serializeJson(d, line, sizeof(line));
  if (n && n < sizeof(line)) Serial.println(line);
  d.remove("event");
  d["type"] = "body_event";
  Msg m{};
  n = serializeJson(d, m.json, sizeof(m.json));
  if (outbox && n && n < sizeof(m.json)) xQueueSend(outbox, &m, 0);
  strlcpy(facePending, e.result == wiring::R_WRONG ? "emergency" : (e.result == wiring::R_LOST ? "confused" : "happy"), sizeof(facePending));
  faceReady = true;
  strlcpy(linePending, text, sizeof(linePending));
  lineReady = true;
  saveProgress();
}

inline bool takeLine(char *out, size_t size) {
  if (!lineReady.exchange(false)) return false;
  strlcpy(out, linePending, size);
  return true;
}

static void pollWiring(uint32_t now) {
  if (!wiringOn || now - lastWire < wiring::POLL_MS) return;
  lastWire = now;
  board.battery = battery;
  board.vbus = vbus;
  wiring::Event ev[6];
  int n = wires.poll(now, board, ev, 6);
  for (int i = 0; i < n; ++i) emitWire(ev[i], now);
}

inline void poll(uint32_t now, bool pressed) {
  Sample s;
  portENTER_CRITICAL(&mux);
  s = sample;
  portEXIT_CRITICAL(&mux);
  bool fresh = s.seq && now - s.at < IMU_STALE_MS;
  if (fresh && s.seq != lastImuSeq) {
    float dt = lastImuAt ? (s.at - lastImuAt) * 0.001f : 0.005f;
    lastImuSeq = s.seq;
    lastImuAt = s.at;
    sense::Out out[4];
    int n = imu.update(now, s.ax, s.ay, s.az, s.gyro, dt, out, 4);
    for (int i = 0; i < n; ++i) offer(now, out[i]);
  }
  sense::Out t[2];
  int tn = touch.update(now, pressed, t, 2);
  for (int i = 0; i < tn; ++i) offer(now, t[i]);

  pollPower(now);
  applyChargePolicy();   // Reafirma 300 mA e o corte, mesmo se a leitura de energia falhar
  pollThermal(now);
  pollHeat(now, s, fresh);
  pollScan(now);
  diary(now);
  if (diaryPending) {
    diaryPending = false;
    sense::Out o{sense::EV_BOOT_DIFF, 0, 0, -1, 0};
    offer(now, o);
  }
  pollWiring(now);
  sense::Out q;
  int guard = 0;
  while (guard++ < 4 && limiter.pop(now, q)) emitEvent(q, now);
}

inline void status(JsonObject o) {
  o["assembly_mode"] = mode;
  o["axp2101"] = axpOk;
  JsonObject t = o["temp_c"].to<JsonObject>();
  if (isfinite(temps[0])) t["qmi8658"] = roundf(temps[0] * 10) / 10;
  if (isfinite(temps[1])) t["axp2101"] = roundf(temps[1] * 10) / 10;
  if (isfinite(temps[2])) t["esp32s3"] = roundf(temps[2] * 10) / 10;
  o["heat_rise_c"] = roundf(heat.lastRise * 10) / 10;
  o["too_hot"] = heat.hot;
  o["battery_mv"] = battMv;
  o["vbus"] = vbus;
  o["battery"] = battery;
  o["charging"] = charging;
  o["battery_thermal"] = termico::stateName(thermal.state);
  if (isfinite(thermal.lastTemp)) o["battery_temp_c"] = roundf(thermal.lastTemp * 10) / 10;
  if (thermal.lastMv >= 0) o["battery_ntc_mv"] = thermal.lastMv;
  o["charge_enabled"] = chargeEnabled;
  o["charge_current_ma"] = chargeMa;
  JsonArray a = o["i2c"].to<JsonArray>();
  for (int i = 1; i < 128; ++i) if (scan.stable[i]) {
    char b[8];
    snprintf(b, sizeof(b), "0x%02X", i);
    a.add(b);
  }
}

inline void applyFace() {}

}  // namespace assembly

