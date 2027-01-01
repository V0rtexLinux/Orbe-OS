// Orbe-OS: olhos para Waveshare ESP32-S3-Touch-AMOLED-1.75 (SKU 31261).
// Integra o rosto, IMU, áudio e servos de summer-exe/deskbot (Apache-2.0).
// Todos os pinos, tamanhos, cores e tempos estão em config.h.
#include <Arduino.h>
#include <Wire.h>
#include <LovyanGFX.hpp>
#include <esp_heap_caps.h>
#include <esp_task_wdt.h>
#include <atomic>
#include "config.h"
#include "protocol.h"
#include "SensorQMI8658.hpp"
#include "TouchDrvCSTXXX.hpp"
#include "bridge_link.h"
#include "ota.h"
#include "assembly.h"
#include "mbedtls/platform.h"

SET_LOOP_TASK_STACK_SIZE(16 * 1024);

using namespace orbe;

class OrbeDisplay : public lgfx::LGFX_Device {
  lgfx::Bus_SPI bus;
  lgfx::Panel_CO5300 panel;

 public:
  OrbeDisplay() {
    {
      auto c = bus.config();
      c.freq_write = LCD_FREQ_HZ;
      c.freq_read = 16000000;
      c.pin_sclk = PIN_LCD_SCLK;
      c.pin_io0 = PIN_LCD_D0;
      c.pin_io1 = PIN_LCD_D1;
      c.pin_io2 = PIN_LCD_D2;
      c.pin_io3 = PIN_LCD_D3;
      c.pin_dc = -1;
      c.spi_host = SPI2_HOST;
      c.spi_mode = 0;
      c.dma_channel = SPI_DMA_CH_AUTO;
      bus.config(c);
      panel.setBus(&bus);
    }
    {
      auto c = panel.config();
      c.pin_cs = PIN_LCD_CS;
      c.pin_rst = PIN_LCD_RST;
      c.panel_width = W;
      c.panel_height = H;
      c.memory_width = W + LCD_OFFSET_X;
      c.memory_height = H + LCD_OFFSET_Y;
      c.offset_x = LCD_OFFSET_X;
      c.offset_y = LCD_OFFSET_Y;
      c.readable = false;
      c.bus_shared = false;
      panel.config(c);
    }
    setPanel(&panel);
  }
};

OrbeDisplay lcd;
LGFX_Sprite sprites[2] = {LGFX_Sprite(&lcd), LGFX_Sprite(&lcd)};
Canvas canvases[2];
Controller ctl;
uint16_t *dma[2] = {nullptr, nullptr};
int back = 0;
QueueHandle_t jobs = nullptr;
SemaphoreHandle_t transferDone = nullptr;
bool inFlight = false;
std::atomic<uint32_t> lastTransferUs{0};
Spring brightness;
int currentBrightness = -1;
LineReader reader;

struct Job {
  const uint16_t *pix;
  Frame frame;
};

// Sensores: a tarefa do IMU vem do face_loop/voice_buddy do deskbot.
static face::Tilt tilt;
static SensorQMI8658 qmi;
static bool imuOk = false;
static portMUX_TYPE imuMux = portMUX_INITIALIZER_UNLOCKED;
struct ImuShared { float x, y, rot, drift; bool dizzy; uint32_t last; };
static ImuShared imuShared = {0, 0, 0, 1, false, 0};

static void imuTask(void *) {
  TickType_t last = xTaskGetTickCount();
  const TickType_t period = pdMS_TO_TICKS(1000 / IMU_HZ);
  uint32_t prev = micros(), lastShake = 0;
  float shakeE = 0;
  for (;;) {
    vTaskDelayUntil(&last, period ? period : 1);
    uint32_t t = micros();
    float ax = 0, ay = 0, az = 0, gx = 0, gy = 0, gz = 0;
    bool gOk = qmi.getGyroscope(gx, gy, gz);
    bool aOk = qmi.getAccelerometer(ax, ay, az);
    float dt = (t - prev) * 1e-6f;
    prev = t;
    if (!gOk || !aOk || !isfinite(ax) || !isfinite(ay) || !isfinite(az) ||
        !isfinite(gx) || !isfinite(gy) || !isfinite(gz)) continue;
#if ORBE_DISPLAY_ROT_CW90
    tilt.update(ax, ay, az, gx, gy, gz, dt);
#else
    tilt.update(-ay, ax, az, gx, gy, gz, dt);
#endif
    static float qmiTemp = NAN;
    static uint32_t lastTemp = 0;
    uint32_t msTemp = millis();
    if (msTemp - lastTemp >= 250) { lastTemp = msTemp; qmiTemp = qmi.getTemperature_C(); }
    assembly::publishImu(ax, ay, az, sqrtf(gx * gx + gy * gy + gz * gz), qmiTemp, msTemp);
    float m = sqrtf(ax * ax + ay * ay + az * az) - 1.f;
    shakeE = shakeE * 0.95f + m * m;
    uint32_t ms = millis();
    bool dz = false;
    if (shakeE > SHAKE_THRESH * 2 && tilt.gyro > 250.f && ms - lastShake > 3000) {
      dz = true; lastShake = ms; shakeE = 0;
    }
    portENTER_CRITICAL(&imuMux);
    imuShared.x = tilt.ox; imuShared.y = tilt.oy;
    imuShared.rot = tilt.r * 0.0174533f;
    imuShared.drift = tilt.driftScale;
    imuShared.last = ms;
    if (dz) imuShared.dizzy = true;
    portEXIT_CRITICAL(&imuMux);
  }
}

void reply(const char *s) {
  Serial.println(s);
}

// Envia somente regiões alteradas, alternando dois buffers internos de DMA.
void transferTask(void *) {
  Job job;
  for (;;) {
    xQueueReceive(jobs, &job, portMAX_DELAY);
    uint32_t start = micros();
    int idx = 0;
    lcd.startWrite();
    for (const Rect &r : job.frame.dirty) {
      if (r.empty()) continue;
      int w = r.w();
      int maxRows = (DMA_BYTES / (w * 2)) & ~1;
      for (int y = r.y0; y < r.y1; y += maxRows) {
        int rows = std::min(maxRows, r.y1 - y);
        uint16_t *dst = dma[idx];
        // Este buffer fica livre porque terminamos o envio anterior ao último
        // antes de iniciar o último envio.
#if ORBE_DISPLAY_ROT_CW90
        for (int row = 0; row < rows; ++row) {
          const uint16_t *src = job.pix + (y + row) * W + r.x0;
          for (int x = 0; x < w; ++x) dst[x * rows + (rows - 1 - row)] = src[x];
        }
        lcd.waitDMA();
        lcd.pushImageDMA(H - (y + rows), r.x0, rows, w, reinterpret_cast<const lgfx::swap565_t *>(dst));
#else
        for (int row = 0; row < rows; ++row) {
          memcpy(dst + row * w, job.pix + (y + row) * W + r.x0, (size_t)w * 2);
        }
        lcd.waitDMA();
        lcd.pushImageDMA(r.x0, y, w, rows, reinterpret_cast<const lgfx::swap565_t *>(dst));
#endif
        idx ^= 1;
      }
    }
    lcd.waitDMA();
    lcd.endWrite();
    lastTransferUs.store(micros() - start);
    xSemaphoreGive(transferDone);
  }
}

void waitTransfer() {
  if (!inFlight) return;
  xSemaphoreTake(transferDone, portMAX_DELAY);
  inFlight = false;
  ctl.transferUs = lastTransferUs.load();
}

void drawLineBlock(LGFX_Sprite &s, const char *str, int &y, int maxLines) {
  constexpr int CHARS = 26;  // Fonte de 6 px, escala 2: 312 px
  const char *p = str;
  for (int line = 0; *p && line < maxLines; ++line) {
    while (*p == ' ') ++p;
    if (!*p) break;
    size_t n = 0, split = 0;
    while (p[n] && n < CHARS) {
      if (p[n] == ' ') split = n;
      ++n;
    }
    if (p[n] && p[n] != ' ' && split) n = split;
    char buf[CHARS + 1];
    memcpy(buf, p, n);
    buf[n] = 0;
    s.drawString(buf, W / 2, y);
    y += 24;
    p += n;
  }
}

// Telas antigas de texto usam a fonte integrada do LovyanGFX.
void renderText(uint16_t *pix, const char *title, const char *text) {
  for (int i = 0; i < 2; ++i) {
    if (canvases[i].pix != pix) continue;
    LGFX_Sprite &s = sprites[i];
    s.setFont(&lgfx::fonts::Font0);
    s.setTextSize(2);
    s.setTextDatum(lgfx::textdatum_t::top_center);
    s.setTextColor(TFT_WHITE);
    int y = 120;
    if (*title) {
      drawLineBlock(s, title, y, 2);
      y += 16;
    }
    drawLineBlock(s, text, y, 8);
    return;
  }
}

uint32_t renderedRevision = UINT32_MAX;
uint32_t frameCount = 0, fpsSince = 0;

void present(bool force = false) {
  if (!ctl.displayReady) return;
  // Telas de texto são estáticas: não retransmite sem alteração.
  if (!force && ctl.eyes.mode == Mode::TEXT && renderedRevision == ctl.eyes.revision) return;

  Canvas &c = canvases[back];
  uint32_t start = micros();
  ctl.eyes.render(c);  // Desenha enquanto o outro núcleo envia o quadro anterior.
  ctl.renderUs = micros() - start;

  waitTransfer();
  Job job{c.pix, ctl.eyes.changes(c)};
  inFlight = true;
  xQueueSend(jobs, &job, portMAX_DELAY);
  back ^= 1;
  renderedRevision = ctl.eyes.revision;
  ++frameCount;

  uint32_t now = millis();
  if (now - fpsSince >= 1000) {
    ctl.fps = frameCount * 1000.0f / (float)(now - fpsSince);
    frameCount = 0;
    fpsSince = now;
  }
}

void updateBrightness(float dt) {
  uint32_t now = millis();
  int target = ctl.brightnessTarget(now);
  if (dt > 0) {
    int n = (int)ceilf(dt / PHYSICS_STEP);
    for (int i = 0; i < n; ++i) brightness.step((float)target, dt / n, 12.0f, 1.0f);
  }
  if (fabsf(brightness.x - target) < 0.5f) brightness.snap((float)target);
  int value = clampi((int)lroundf(brightness.x), 0, 255);
  if (value != currentBrightness && ctl.displayReady) {
    waitTransfer();  // O painel pertence à tarefa de transferência até terminar.
    lcd.setBrightness((uint8_t)value);
    currentBrightness = value;
  }
}

void eventTouch(const char *action) {
  Serial.printf("{\"event\":\"touch\",\"action\":\"%s\"}\n", action);
}

void pollEmergency(uint32_t now) {
  static int last = HIGH;
  static uint32_t changed = 0;
  int reading = digitalRead(PIN_EMERGENCY);
  if (reading != last) {
    last = reading;
    changed = now;
  }
  if (now - changed < EMERGENCY_DEBOUNCE_MS) return;
  if (reading == LOW && !ctl.buttonHeld) {
    ctl.emergency(now);
    Serial.printf("{\"event\":\"emergency\",\"gpio\":%d}\n", PIN_EMERGENCY);
  } else if (reading == HIGH && ctl.buttonHeld) {
    ctl.buttonHeld = false;
  }
}

TouchDrvCST92xx touchDriver;
bool touchDriverOk = false;
bool conversationActive = false;
uint32_t conversationSince = 0;
bool tapTalk = false;

bool readTouch(uint32_t now) {
  static bool pressed = false;
  static uint32_t lastPoll = 0;
  if (!touchDriverOk) return digitalRead(PIN_TP_INT) == LOW;
  if (now - lastPoll >= 25) {
    lastPoll = now;
    int16_t x = 0, y = 0;
    pressed = touchDriver.getPoint(&x, &y, 1) > 0;
  }
  return pressed;
}

void pollTouch(uint32_t now) {
  static bool down = false, longSent = false, woke = false;
  bool pressed = readTouch(now);
  static uint32_t since = 0;
  bool online = linknet::connected.load() && audio::ok;

  if (pressed && !down) {
    down = true;
    longSent = false;
    woke = ctl.eyes.state == SLEEP;
    since = now;
    if (woke) ctl.eyes.setState(IDLE);
    ctl.lastActivity = now;
  } else if (pressed && down && !longSent && now - since >= (online ? 300u : TOUCH_LONG_MS)) {
    longSent = true;
    eventTouch("long_press");
    if (online && !woke && !ctl.buttonHeld && ctl.eyes.state != EMERGENCY &&
        ctl.eyes.mode != Mode::PATTERN && !linknet::otaBusy.load()) {
      if (tapTalk) {
        // Já estava gravando por toque; segurar encerra ao soltar.
      } else {
        linknet::command(linknet::C_HOLD);
      }
    }
  } else if (!pressed && down) {
    down = false;
    if (longSent) {
      if (online && !woke) {
        linknet::command(linknet::C_END);
        tapTalk = false;
      }
    } else if (now - since >= TOUCH_DEBOUNCE_MS) {
      eventTouch("tap");
      ctl.lastActivity = now;
      if (ctl.eyes.state == EMERGENCY || ctl.buttonHeld) return;
      if (online && !woke && ctl.eyes.mode != Mode::PATTERN && !linknet::otaBusy.load()) {
        if (tapTalk || linknet::recording.load()) {
          linknet::command(linknet::C_END);
          tapTalk = false;
        } else if (conversationActive) {
          linknet::command(linknet::C_STOP);
          tapTalk = false;
        } else {
          tapTalk = linknet::command(linknet::C_TAP);
        }
      } else if (!woke) {
        ctl.tap(now);
      }
    }
  }
}

// Comandos adicionais de configuração; os demais seguem para o protocolo original.
bool deviceCommand(const char *line, size_t len, char *out, size_t size) {
  JsonDocument doc;
  if (memchr(line, 0, len) || deserializeJson(doc, line, len) || !doc.is<JsonObject>()) return false;
  JsonObjectConst in = doc.as<JsonObjectConst>();
  if (!in["cmd"].is<const char *>() || !in["screen"].isUnbound()) return false;
  const char *cmd = in["cmd"].as<const char *>();
  static const char *known[] = {"wifi_add", "wifi_list", "wifi_forget", "wifi_setup",
                                "bridge_set", "device_status", "talk", "stop", "servo",
                                "assembly_mode", "wiring_mode", "wiring_reset", "wiring_clear_fault"};
  bool match = false;
  for (auto k : known) if (!strcmp(cmd, k)) match = true;
  if (!match) return false;

  auto fail = [&](const char *e) {
    snprintf(out, size, "{\"error\":\"%s\"}", e);
    return true;
  };
  auto valid = [&](const char *key) {
    if (!in[key].is<JsonString>()) return false;
    JsonString v = in[key].as<JsonString>();
    return v.size() == strlen(v.c_str());
  };
  const char *err = nullptr;
  bool blocked = ctl.buttonHeld || ctl.eyes.state == EMERGENCY;

  if (!strcmp(cmd, "wifi_add")) {
    if (!valid("ssid") || !valid("password")) return fail("invalid_data");
    err = linknet::saveWifi(in["ssid"].as<const char *>(), in["password"].as<const char *>());
  } else if (!strcmp(cmd, "wifi_forget")) {
    if (!valid("ssid")) return fail("invalid_data");
    err = linknet::forgetWifi(in["ssid"].as<const char *>());
  } else if (!strcmp(cmd, "wifi_setup")) {
    if (blocked) return fail("emergency_active");
    if (!linknet::openSetup()) return fail("bridge_not_configured");
  } else if (!strcmp(cmd, "bridge_set")) {
    if (!valid("host")) return fail("invalid_data");
    err = linknet::saveBridge(in["host"].as<const char *>());
  } else if (!strcmp(cmd, "wifi_list") || !strcmp(cmd, "device_status")) {
    JsonDocument d;
    d["ok"] = true;
    d["cmd"] = cmd;
    if (!strcmp(cmd, "wifi_list")) {
      linknet::listWifi(d["networks"].to<JsonArray>());
    } else {
      d["configured"] = linkcfg::configured();
      d["wifi"] = WiFi.status() == WL_CONNECTED;
      d["bridge"] = linknet::connected.load();
      d["audio"] = audio::ok;
      d["imu"] = imuOk;
      d["servos"] = (bool)ORBE_ENABLE_SERVOS;
      assembly::status(d.as<JsonObject>());
      d["recording"] = linknet::recording.load();
      d["face"] = PRESETS[ctl.eyes.state].name;
    }
    if (measureJson(d) + 1 > size) return fail("response_too_large");
    serializeJson(d, out, size);
    return true;
  } else if (!strcmp(cmd, "talk")) {
    if (blocked) return fail("emergency_active");
    if (!valid("action")) return fail("invalid_data");
    const char *action = in["action"].as<const char *>();
    if (!strcmp(action, "start")) {
      if (!linknet::connected.load()) return fail("bridge_offline");
      if (!audio::ok) return fail("audio_unavailable");
      if (linknet::otaBusy.load()) return fail("ota_busy");
      ctl.lastActivity = millis();
      tapTalk = linknet::command(linknet::C_TAP);
      if (!tapTalk) err = "busy";
    } else if (!strcmp(action, "stop")) {
      tapTalk = false;
      if (!linknet::command(linknet::C_END)) err = "busy";
    } else return fail("invalid_action");
  } else if (!strcmp(cmd, "stop")) {
    tapTalk = false;
    if (!linknet::command(linknet::C_STOP)) err = "busy";
  } else if (!strcmp(cmd, "assembly_mode") || !strcmp(cmd, "wiring_mode")) {
    if (!in["enabled"].isUnbound()) {
      if (!in["enabled"].is<bool>()) return fail("invalid_data");
      bool on = in["enabled"].as<bool>();
      if (!strcmp(cmd, "assembly_mode")) assembly::setMode(on);
      else assembly::setWiring(on);
    }
    JsonDocument d;
    d["ok"] = true;
    d["cmd"] = cmd;
    d["assembly_mode"] = assembly::enabled();
    d["wiring_mode"] = assembly::wiringEnabled();
    serializeJson(d, out, size);
    return true;
  } else if (!strcmp(cmd, "wiring_reset")) {
    assembly::resetWiring();
    snprintf(out, size, "{\"ok\":true,\"cmd\":\"wiring_reset\"}");
    return true;
  } else if (!strcmp(cmd, "wiring_clear_fault")) {
    assembly::clearWiringFault();
    snprintf(out, size, "{\"ok\":true,\"cmd\":\"wiring_clear_fault\"}");
    return true;
  } else if (!strcmp(cmd, "servo")) {
    if (blocked) return fail("emergency_active");
    if (linknet::otaBusy.load()) return fail("ota_busy");
    if (!in["channel"].is<int>()) return fail("invalid_channel");
    const char *action = "wiggle";
    if (!in["action"].isUnbound()) {
      if (!valid("action")) return fail("invalid_data");
      action = in["action"].as<const char *>();
    }
    servo::Act a = servo::A_WIGGLE;
    if (!strcmp(action, "center")) a = servo::A_CENTER;
    else if (!strcmp(action, "angle")) a = servo::A_ANGLE;
    else if (strcmp(action, "wiggle")) return fail("invalid_action");
    float deg = 0;
    if (!in["angle_deg"].isUnbound()) {
      if (in["angle_deg"].is<bool>() || !(in["angle_deg"].is<float>() || in["angle_deg"].is<int>()))
        return fail("invalid_angle");
      deg = in["angle_deg"].as<float>();
      if (!isfinite(deg)) return fail("invalid_angle");
    }
    deg = fmaxf(-30, fminf(30, deg));
    err = servo::request(in["channel"].as<int>(), a, (int)lroundf(deg));
  }
  if (err) return fail(err);
  snprintf(out, size, "{\"ok\":true,\"cmd\":\"%s\"}", cmd);
  return true;
}

void pollSerial() {
  size_t count = 0;
  while (Serial.available() && count < SERIAL_POLL_BUDGET) {
    ++count;
    char c = (char)Serial.read();
    LineReader::Result result = reader.feed(c);
    if (result == LineReader::NONE) continue;
    uint32_t now = millis();
    if (result == LineReader::TOO_LONG) {
      reply("{\"error\":\"line_too_long\"}");
    } else {
      bool content = false;
      for (size_t i = 0; i < reader.len; ++i) {
        char b = reader.buf[i];
        if (b != ' ' && b != '\t') { content = true; break; }
      }
      if (content) {
        char out[768];
        bool deferred = false;
        if (!deviceCommand(reader.buf, reader.len, out, sizeof(out)))
          deferred = ctl.handle(reader.buf, reader.len, now, out, sizeof(out));
        if (deferred) {
          updateBrightness(0);
          present(true);
          waitTransfer();
          ctl.pendingSelftest = false;
          brightness.snap((float)BRIGHT_ACTIVE);
          updateBrightness(0);
        }
        reply(out);
      }
    }
    reader.reset();
  }
}

#define TLS_PSRAM 1
namespace {
void *tlsCalloc(size_t n, size_t sz) {
  if (n && sz > SIZE_MAX / n) return nullptr;
  void *p = nullptr;
  if (n * sz >= 4096) p = heap_caps_calloc(n, sz, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  if (!p) p = heap_caps_calloc(n, sz, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
  if (!p) p = heap_caps_calloc(n, sz, MALLOC_CAP_8BIT);
  return p;
}
void tlsFree(void *p) { heap_caps_free(p); }
}

void setup() {
#if TLS_PSRAM
  mbedtls_platform_set_calloc_free(tlsCalloc, tlsFree);
#endif
  Serial.setRxBufferSize(8192);
  Serial.begin(SERIAL_BAUD);
  setCpuFrequencyMhz(CPU_ACTIVE_MHZ);

  esp_task_wdt_config_t wdt = {};
  wdt.timeout_ms = 10000;
  wdt.idle_core_mask = 0;
  wdt.trigger_panic = true;
  if (esp_task_wdt_reconfigure(&wdt) != ESP_OK) esp_task_wdt_init(&wdt);
  esp_task_wdt_add(NULL);

  pinMode(PIN_EMERGENCY, INPUT_PULLUP);
  pinMode(PIN_TP_INT, INPUT_PULLUP);
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  Wire.setTimeOut(50);
  pinMode(PIN_TP_RST, OUTPUT);
  digitalWrite(PIN_TP_RST, LOW);
  delay(10);
  digitalWrite(PIN_TP_RST, HIGH);
  delay(50);
  Wire.beginTransmission(TOUCH_ADDR);
  Wire.endTransmission();  // Toque ausente não impede o uso dos olhos.

  ctl.eyes.online = false;
  bool ok = psramFound() && lcd.init();
  if (ok) {
    lcd.setBrightness(0);
    lcd.initDMA();
    for (int i = 0; i < 2; ++i) {
      sprites[i].setPsram(true);
      sprites[i].setColorDepth(16);
      void *p = sprites[i].createSprite(W, H);
      dma[i] = (uint16_t *)heap_caps_aligned_alloc(64, DMA_BYTES, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
      if (!p || !dma[i]) { ok = false; break; }
      canvases[i].pix = (uint16_t *)p;
      memset(p, 0, (size_t)W * H * 2);
    }
  }
  if (ok) {
    jobs = xQueueCreate(1, sizeof(Job));
    transferDone = xSemaphoreCreateBinary();
    ok = jobs && transferDone &&
         xTaskCreatePinnedToCore(transferTask, "orbe_dma", 4096, nullptr, 2, nullptr, 0) == pdPASS;
  }
  ctl.displayReady = ok;
  ctl.eyes.textRenderer = renderText;
  ctl.eyes.seed(esp_random());

  // Áudio primeiro, antes das tarefas que compartilham o I²C.
  if (digitalRead(PIN_EMERGENCY) == LOW) {
    ctl.emergency(millis());
    linknet::emergency = true;
    audio::muted = true;
    servo::setBlocked(true);
  }
  linknet::begin(psramFound());

  touchDriver.setPins(PIN_TP_RST, PIN_TP_INT);
  touchDriverOk = touchDriver.begin(Wire, TOUCH_ADDR, PIN_I2C_SDA, PIN_I2C_SCL);

  if (qmi.begin(Wire, QMI8658_L_SLAVE_ADDRESS, PIN_I2C_SDA, PIN_I2C_SCL) ||
      qmi.begin(Wire, QMI8658_H_SLAVE_ADDRESS, PIN_I2C_SDA, PIN_I2C_SCL)) {
    qmi.configAccelerometer(SensorQMI8658::ACC_RANGE_4G, SensorQMI8658::ACC_ODR_1000Hz, SensorQMI8658::LPF_MODE_0);
    qmi.enableAccelerometer();
    qmi.configGyroscope(SensorQMI8658::GYR_RANGE_512DPS, SensorQMI8658::GYR_ODR_896_8Hz, SensorQMI8658::LPF_MODE_3);
    qmi.enableGyroscope();
    imuOk = xTaskCreatePinnedToCore(imuTask, "imu", 4096, nullptr, 3, nullptr, 0) == pdPASS;
  }
  Wire.setClock(400000);
  Wire.setTimeOut(50);
  servo::begin();
  ota::begin();
  assembly::begin(ctl.displayReady, millis());

  ctl.begin(millis());
  fpsSince = millis();
  if (!ok) {
    reply("{\"error\":\"display_init_failed\"}");
    return;
  }
  lcd.setBrightness(BRIGHT_ACTIVE);
  currentBrightness = BRIGHT_ACTIVE;
  brightness.snap((float)BRIGHT_ACTIVE);
}

static bool dizzyActive = false;
static State dizzyPrevious = IDLE;
static uint32_t dizzySince = 0, dizzyRevision = 0;
static bool portalShown = false;
static char portalText[128] = "";

void showFace(orbe::State st) {
  if (ctl.buttonHeld || ctl.eyes.state == EMERGENCY) return;
  if (ctl.eyes.mode == Mode::PATTERN) return;
  dizzyActive = false;
  ctl.eyes.setState(st);
  ctl.lastActivity = millis();
  ctl.lastHost = millis();
}

void pollLink(uint32_t now) {
  bool em = ctl.buttonHeld || ctl.eyes.state == EMERGENCY;
  audio::muted = em;
  linknet::emergency = em;
  servo::setBlocked(em || linknet::otaBusy.load());
  ctl.eyes.micActive = linknet::recording.load() && !em;
  ctl.eyes.voiceLevel = (conversationActive && ctl.eyes.state == SPEAKING && audio::ok)
                            ? (float)audio::level : -1.0f;

  linknet::Event e;
  int count = 0;
  while (linknet::events && count++ < 16 && xQueueReceive(linknet::events, &e, 0) == pdTRUE) {
    switch (e.type) {
      case linknet::E_ONLINE:
        ctl.eyes.online = true;
        break;
      case linknet::E_OFFLINE:
        ctl.eyes.online = false;
        conversationActive = false;
        tapTalk = false;
        ctl.eyes.band[0] = 0;
        if (!em && ctl.eyes.mode == Mode::EYES &&
            (ctl.eyes.state == LISTENING || ctl.eyes.state == THINKING ||
             ctl.eyes.state == SPEAKING || ctl.eyes.state == WAITING)) {
          showFace(IDLE);
        }
        break;
      case linknet::E_FACE:
      case linknet::E_PLAY_START: {
        int st = findState(e.text);
        if (st < 0 || st == EMERGENCY) break;
        if (e.type == linknet::E_PLAY_START) {
          // A boca e o movimento são animados no estado speaking.
          st = SPEAKING;
        }
        conversationActive = st == LISTENING || st == THINKING || st == SPEAKING;
        if (st != LISTENING) tapTalk = false;
        conversationSince = now;
        if (st == IDLE && ctl.eyes.mode == Mode::TEXT) break;  // Preserva tela enviada pelo Pi.
        showFace((State)st);
        break;
      }
      case linknet::E_STATUS:
        asciiText(e.text, ctl.eyes.band, sizeof(ctl.eyes.band));
        ctl.lastActivity = now;
        ++ctl.eyes.revision;
        break;
      case linknet::E_CANCEL:
        conversationActive = false;
        tapTalk = false;
        if (!em && ctl.eyes.mode == Mode::EYES) showFace(IDLE);
        break;
      case linknet::E_PORTAL:
        if (e.text[0]) {
          portalShown = true;
          strlcpy(portalText, e.text, sizeof(portalText));
          ctl.lastActivity = now;
          if (!em && ctl.eyes.state == SLEEP) ctl.eyes.setState(IDLE);
          const char *pw = strstr(portalText, "senha: ");
          strlcpy(ctl.eyes.title, "Orbe-Setup", sizeof(ctl.eyes.title));
          snprintf(ctl.eyes.text, sizeof(ctl.eyes.text), "Senha: %s 192.168.4.1", pw ? pw + 7 : "");
          if (!em) ctl.eyes.mode = Mode::TEXT;
          ++ctl.eyes.revision;
        } else if (portalShown) {
          portalShown = false;
          if (!em && ctl.eyes.mode == Mode::TEXT && !strcmp(ctl.eyes.title, "Orbe-Setup"))
            ctl.eyes.setState(IDLE);
        }
        break;
    }
  }

  if (conversationActive) {
    if (ctl.eyes.state == LISTENING || ctl.eyes.state == THINKING || ctl.eyes.state == SPEAKING) {
      ctl.lastActivity = now;
      ctl.lastHost = now;
    }
    if (now - conversationSince > BOT_TIMEOUT_MS) {
      conversationActive = false;
      tapTalk = false;
      if (!em && ctl.eyes.mode == Mode::EYES) showFace(IDLE);
    }
  }
  if (portalShown) {
    ctl.lastActivity = now;
    ctl.lastHost = now;
  }

  ImuShared im{};
  portENTER_CRITICAL(&imuMux);
  im = imuShared;
  imuShared.dizzy = false;
  portEXIT_CRITICAL(&imuMux);
  if (imuOk && im.last && now - im.last < 500) {
    ctl.eyes.tiltX = im.x; ctl.eyes.tiltY = im.y;
    ctl.eyes.tiltRot = im.rot; ctl.eyes.tiltDrift = im.drift;
  } else {
    ctl.eyes.tiltX = ctl.eyes.tiltY = ctl.eyes.tiltRot = 0;
    ctl.eyes.tiltDrift = 1;
  }

  if (im.dizzy && !em && !conversationActive && ctl.eyes.mode == Mode::EYES) {
    if (!dizzyActive) dizzyPrevious = ctl.eyes.state == SLEEP ? IDLE : ctl.eyes.state;
    showFace(DIZZY);
    dizzyActive = true;
    dizzySince = now;
    dizzyRevision = ctl.eyes.revision;
  }
  if (dizzyActive) {
    if (ctl.eyes.revision != dizzyRevision || ctl.eyes.state != DIZZY) dizzyActive = false;
    else if (now - dizzySince >= DIZZY_MS) {
      dizzyActive = false;
      if (!em) ctl.eyes.setState(dizzyPrevious == DIZZY ? IDLE : dizzyPrevious);
    }
  }

#if ORBE_DEMO
  static uint32_t demoSince = 0;
  static int demoIndex = 0;
  if (!em && !conversationActive && ctl.eyes.mode == Mode::EYES && now - demoSince >= 1800) {
    static const State demo[] = {IDLE, HAPPY, SQUEEZE, CURIOUS, UNIMPRESSED, SLEEPY,
                                 SHIFTY, JUDGY, CONFUSED, SURPRISED, DIZZY, LOVE};
    demoSince = now;
    ctl.eyes.setState(demo[demoIndex]);
    demoIndex = (demoIndex + 1) % (int)(sizeof(demo) / sizeof(demo[0]));
    ctl.lastActivity = now;
    ctl.lastHost = now;
  }
#endif
}

void loop() {
  static uint32_t nextUs = micros();
  static uint32_t lastUs = micros();
  esp_task_wdt_reset();

  uint32_t now = millis();
  pollEmergency(now);
  pollTouch(now);
  pollSerial();
  // Sincroniza a emergência antes e depois da leitura da serial.
  if (ctl.buttonHeld || ctl.eyes.state == EMERGENCY) {
    audio::muted = true;
    linknet::emergency = true;
    servo::setBlocked(true);
  }
  pollLink(millis());
  assembly::poll(millis(), readTouch(millis()));
  {
    char face[16];
    if (assembly::takeFace(face, sizeof(face))) {
      int st = findState(face);
      if (st >= 0 && !ctl.buttonHeld && ctl.eyes.state != EMERGENCY && ctl.eyes.mode == Mode::EYES)
        showFace((State)st);
    }
    char line[160];
    if (assembly::takeLine(line, sizeof(line))) {
      asciiText(line, ctl.eyes.band, sizeof(ctl.eyes.band));
      ++ctl.eyes.revision;
    }
  }
  ctl.tick(millis());

  uint32_t nowUs = micros();
  if ((int32_t)(nowUs - nextUs) >= 0) {
    nextUs += FRAME_US;
    if ((int32_t)(nowUs - nextUs) >= (int32_t)FRAME_US) nextUs = nowUs + FRAME_US;
    float dt = fminf((nowUs - lastUs) * 1e-6f, MAX_DT);
    lastUs = nowUs;
    if (ctl.displayReady) {
      updateBrightness(dt);
      // Painel apagado após sono prolongado: não gasta energia redesenhando.
      if (currentBrightness != BRIGHT_OFF || ctl.brightnessTarget(millis()) != BRIGHT_OFF) {
        ctl.eyes.update(dt);
        present();
      }
    }
  }
  delay(1);
}
