/*
 * Orbe-OS · bridge da tela (Waveshare ESP32-S3-Touch-AMOLED-1.75 SKU 31261)
 * Japa · 2026-12-23
 *
 * Plataforma: ESP32-S3 (Arduino-ESP32, habilitar PSRAM: OPI PSRAM + USB CDC On Boot)
 * Comunicacao: USB-CDC 115200 bps (/dev/ttyACM0)
 * Bibliotecas: ArduinoJson (>=6) e Arduino_GFX_Library (CO5300 + Arduino_Canvas)
 *
 * Recursos:
 *   - Motor SmoothEyes 60 FPS em PSRAM (zero flicker, cor padrao branco-lavanda #EAE4FF).
 *   - Modo Sono + anti-burn-in: apos 60 s de inatividade, fecha os olhos, reduz brilho
 *     e aplica pixel-shift suave; acorda com comando serial, toque ou botao de emergencia.
 *   - Touch CST9217 (I2C 0x5A, TP_INT GPIO11, TP_RESET GPIO40):
 *       tap (<700 ms)        -> olhos happy + {"event":"touch","action":"tap"}
 *       long_press (>=700 ms)-> {"event":"touch","action":"long_press"}
 *   - Botao de emergencia fisico (GPIO18, INPUT_PULLUP): {"event":"emergency","gpio":18}
 */
#include <ArduinoJson.h>
#include <Arduino_GFX_Library.h>
#include <Wire.h>
#include <esp_task_wdt.h>
#include <math.h>
#include "pin_config.h"

// ---------- Constantes de configuracao, energia e seguranca ----------
constexpr uint8_t  LCD_BRIGHTNESS_ACTIVE     = 150;
constexpr uint8_t  LCD_BRIGHTNESS_SLEEP      = 18;
constexpr uint8_t  LCD_BRIGHTNESS_DEEP_SLEEP = 0;       // apaga painel apos 5 min em sono
constexpr uint32_t FRAME_INTERVAL_US         = 16667;   // ~60 FPS
constexpr uint32_t SLEEP_FRAME_INTERVAL_US   = 66667;   // ~15 FPS em sono leve
constexpr uint32_t SLEEP_TIMEOUT_MS          = 60000;   // 60 s sem atividade -> sono
constexpr uint32_t DEEP_SLEEP_TIMEOUT_MS     = 300000;  // 5 min em sono -> brilho 0
constexpr uint32_t CPU_FREQ_ACTIVE_MHZ       = 240;     // clock normal (60 FPS suave)
constexpr uint32_t CPU_FREQ_SLEEP_MHZ        = 80;      // APB=80 MHz: mantem USB-CDC e QSPI estaveis
constexpr uint32_t BURNIN_SHIFT_MS       = 15000;   // pixel-shift a cada 15 s
constexpr int8_t   BURNIN_SHIFT_PX       = 6;
constexpr size_t   SERIAL_POLL_BUDGET    = 512;     // max bytes/loop para nao atrasar emergencia/toque
constexpr uint32_t WDT_TIMEOUT_S         = 10;      // Task Watchdog (panic=true) para autorrecuperacao

// Touch CST9217 (I2C)
constexpr uint8_t  CST9217_ADDR          = 0x5A;
constexpr uint32_t TOUCH_LONG_PRESS_MS   = 700;
constexpr uint32_t TOUCH_DEBOUNCE_MS     = 40;

// Geometria base dos olhos (tela circular 466x466)
constexpr float BASE_EYE_W      = 118.0f;
constexpr float BASE_EYE_H      = 138.0f;
constexpr float BASE_EYE_GAP    = 46.0f;
constexpr float BASE_EYE_RADIUS = 52.0f;
constexpr float MAX_GAZE_X      = 34.0f;
constexpr float MAX_GAZE_Y      = 24.0f;

// Paleta suave em RGB888
struct Rgb { float r, g, b; };
constexpr Rgb COL_IDLE      = {234.0f, 228.0f, 255.0f};  // branco-lavanda (#EAE4FF)
constexpr Rgb COL_LISTENING = {160.0f, 255.0f, 220.0f};  // menta suave
constexpr Rgb COL_THINKING  = {255.0f, 224.0f, 150.0f};  // ambar suave
constexpr Rgb COL_SPEAKING  = {220.0f, 235.0f, 255.0f};  // azul-branco luminoso
constexpr Rgb COL_HAPPY     = {180.0f, 255.0f, 210.0f};  // verde claro alegre
constexpr Rgb COL_SLEEP     = {140.0f, 136.0f, 180.0f};  // lavanda suave apagado
constexpr Rgb COL_ERROR     = {255.0f, 95.0f,  95.0f};   // vermelho alerta

Arduino_DataBus *bus = new Arduino_ESP32QSPI(
  LCD_CS, LCD_SCLK, LCD_SDIO0, LCD_SDIO1, LCD_SDIO2, LCD_SDIO3
);
Arduino_CO5300 *panel = new Arduino_CO5300(
  bus, LCD_RESET, 0, LCD_WIDTH, LCD_HEIGHT, 6, 0, 0, 0
);
Arduino_Canvas *canvas = new Arduino_Canvas(LCD_WIDTH, LCD_HEIGHT, panel);
Arduino_GFX *gfx = nullptr;

static inline uint16_t toRgb565(const Rgb &c) {
  uint8_t r = (uint8_t)constrain((int)lroundf(c.r), 0, 255);
  uint8_t g = (uint8_t)constrain((int)lroundf(c.g), 0, 255);
  uint8_t b = (uint8_t)constrain((int)lroundf(c.b), 0, 255);
  return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3);
}

static inline float smoothLerp(float cur, float tgt, float speed, float dt) {
  float k = 1.0f - expf(-speed * dt);
  return cur + (tgt - cur) * k;
}

// ---------- Motor de olhos organicos 60 FPS ----------
struct SmoothEyes {
  float gazeX = 0.0f, gazeY = 0.0f;
  float tgtX = 0.0f,  tgtY = 0.0f;
  float scaleW = 1.0f, scaleH = 1.0f;
  float tgtScaleW = 1.0f, tgtScaleH = 1.0f;

  float openAmt = 1.0f;
  float tgtOpen = 1.0f;
  float happyCurve = 0.0f, tgtHappy = 0.0f;
  float topLid = 0.0f,     tgtTopLid = 0.0f;
  float angryTilt = 0.0f,  tgtAngry = 0.0f;
  float shiftX = 0.0f,     shiftY = 0.0f;  // anti-burn-in

  Rgb color = COL_IDLE;
  Rgb tgtColor = COL_IDLE;

  bool autoBlink = true;
  bool idleGaze  = true;
  bool pulseSpeak = false;
  bool sleeping = false;
  bool emergencyActive = false;
  bool isOnline = true;
  bool curiousMode = false;
  bool yawning = false;
  uint32_t yawnStartMs = 0;
  uint32_t nextBlinkMs = 2400;
  uint32_t blinkStartMs = 0;
  bool blinking = false;
  uint32_t nextGazeMs = 1800;
  uint32_t nextShiftMs = BURNIN_SHIFT_MS;
  float animPhase = 0.0f;

  void reset() {
    sleeping = false;
    emergencyActive = false;
    tgtOpen = 1.0f;
    tgtX = tgtY = 0.0f;
    tgtScaleW = tgtScaleH = 1.0f;
    tgtHappy = tgtTopLid = tgtAngry = 0.0f;
    tgtColor = COL_IDLE;
    autoBlink = true;
    idleGaze = true;
    pulseSpeak = false;
    nextBlinkMs = millis() + 2000;
    nextGazeMs = millis() + 1500;
  }

  void triggerBlink() {
    blinking = true;
    blinkStartMs = millis();
  }

  void setState(const char *s) {
    sleeping = false;
    emergencyActive = false;
    curiousMode = false;
    yawning = false;
    pulseSpeak = false;
    tgtOpen = 1.0f;
    tgtScaleW = 1.0f;
    tgtScaleH = 1.0f;
    tgtHappy = 0.0f;
    tgtTopLid = 0.0f;
    tgtAngry = 0.0f;
    tgtX = 0.0f;
    tgtY = 0.0f;
    autoBlink = true;
    idleGaze = false;

    if (!strcmp(s, "idle")) {
      tgtColor = COL_IDLE;
      idleGaze = true;
    } else if (!strcmp(s, "listening")) {
      tgtColor = COL_LISTENING;
      tgtScaleW = 1.06f;
      tgtScaleH = 1.08f;
    } else if (!strcmp(s, "thinking")) {
      tgtColor = COL_THINKING;
      tgtX = 18.0f;
      tgtY = -14.0f;
      tgtTopLid = 0.22f;
    } else if (!strcmp(s, "speaking")) {
      tgtColor = COL_SPEAKING;
      tgtHappy = 0.35f;
      pulseSpeak = true;
    } else if (!strcmp(s, "happy")) {
      tgtColor = COL_HAPPY;
      tgtHappy = 0.85f;
      tgtScaleW = 1.08f;
      tgtScaleH = 0.92f;
    } else if (!strcmp(s, "curious")) {
      curiousMode = true;
      tgtColor = COL_IDLE;
      tgtX = 24.0f;
      tgtY = -6.0f;
      tgtScaleH = 1.06f;
    } else if (!strcmp(s, "yawn")) {
      yawning = true;
      yawnStartMs = millis();
      tgtColor = COL_SLEEP;
      tgtTopLid = 0.45f;
      tgtScaleH = 0.72f;
      tgtScaleW = 1.12f;
    } else if (!strcmp(s, "sleep")) {
      sleeping = true;
      tgtColor = COL_SLEEP;
      tgtOpen = 0.06f;
      autoBlink = false;
      idleGaze = false;
    } else if (!strcmp(s, "error") || !strcmp(s, "emergency")) {
      if (!strcmp(s, "emergency")) emergencyActive = true;
      tgtColor = COL_ERROR;
      tgtAngry = 0.90f;
      tgtScaleH = 0.85f;
      autoBlink = false;
    }
  }

  void update(float dt, uint32_t nowMs) {
    animPhase += dt;

    // Anti-burn-in: deslocamento sutil a cada 15 s
    if ((int32_t)(nowMs - nextShiftMs) >= 0) {
      shiftX = (float)random(-BURNIN_SHIFT_PX, BURNIN_SHIFT_PX + 1);
      shiftY = (float)random(-BURNIN_SHIFT_PX, BURNIN_SHIFT_PX + 1);
      nextShiftMs = nowMs + BURNIN_SHIFT_MS;
    }

    if (autoBlink && !sleeping && !blinking && (int32_t)(nowMs - nextBlinkMs) >= 0) {
      triggerBlink();
      nextBlinkMs = nowMs + random(2600, 5600);
    }
    if (blinking) {
      float p = (nowMs - blinkStartMs) / 160.0f;
      if (p >= 1.0f) {
        blinking = false;
        openAmt = tgtOpen;
      } else {
        openAmt = max(0.06f, tgtOpen * (1.0f - sinf(p * PI)));
      }
    } else {
      openAmt = smoothLerp(openAmt, tgtOpen, sleeping ? 4.0f : 18.0f, dt);
    }

    if (idleGaze && !sleeping && (int32_t)(nowMs - nextGazeMs) >= 0) {
      tgtX = random(-28, 29);
      tgtY = random(-16, 17);
      nextGazeMs = nowMs + random(1600, 3800);
    }

    float breathH = 1.0f + 0.025f * sinf(animPhase * (pulseSpeak ? 9.0f : (sleeping ? 1.0f : 2.1f)));
    float breathW = 1.0f - 0.015f * sinf(animPhase * (pulseSpeak ? 9.0f : (sleeping ? 1.0f : 2.1f)));

    gazeX      = smoothLerp(gazeX, tgtX, 7.5f, dt);
    gazeY      = smoothLerp(gazeY, tgtY, 7.5f, dt);
    scaleW     = smoothLerp(scaleW, tgtScaleW * breathW, 9.0f, dt);
    scaleH     = smoothLerp(scaleH, tgtScaleH * breathH, 9.0f, dt);
    happyCurve = smoothLerp(happyCurve, tgtHappy, 8.0f, dt);
    topLid     = smoothLerp(topLid, tgtTopLid, 8.0f, dt);
    angryTilt  = smoothLerp(angryTilt, tgtAngry, 10.0f, dt);
    color.r    = smoothLerp(color.r, tgtColor.r, 6.0f, dt);
    color.g    = smoothLerp(color.g, tgtColor.g, 6.0f, dt);
    color.b    = smoothLerp(color.b, tgtColor.b, 6.0f, dt);
  }

  void drawEye(Arduino_GFX *g, float cx, float cy, float w, float h, bool isLeft, uint16_t col) {
    float effH = max(8.0f, h * openAmt);
    float effW = w * (1.0f + (1.0f - openAmt) * 0.14f);
    float r = min(BASE_EYE_RADIUS, min(effW * 0.48f, effH * 0.48f));

    int16_t x0 = (int16_t)lroundf(cx - effW * 0.5f);
    int16_t y0 = (int16_t)lroundf(cy - effH * 0.5f);
    int16_t iw = (int16_t)lroundf(effW);
    int16_t ih = (int16_t)lroundf(effH);
    int16_t ir = (int16_t)lroundf(r);

    g->fillRoundRect(x0, y0, iw, ih, ir, col);

    if (happyCurve > 0.02f && effH > 24.0f) {
      int16_t maskR = (int16_t)lroundf(effW * 0.72f);
      int16_t maskY = (int16_t)lroundf(cy + effH * (0.95f - 0.52f * happyCurve));
      g->fillCircle((int16_t)lroundf(cx), maskY, maskR, RGB565_BLACK);
    }
    if (topLid > 0.02f) {
      int16_t lidH = (int16_t)lroundf(effH * topLid);
      g->fillRect(x0 - 2, y0 - 2, iw + 4, lidH, RGB565_BLACK);
    }
    if (angryTilt > 0.02f) {
      int16_t drop = (int16_t)lroundf(effH * 0.42f * angryTilt);
      if (isLeft) {
        g->fillTriangle(x0 - 2, y0 - 2, x0 + iw + 2, y0 - 2, x0 + iw + 2, y0 + drop, RGB565_BLACK);
      } else {
        g->fillTriangle(x0 - 2, y0 - 2, x0 + iw + 2, y0 - 2, x0 - 2, y0 + drop, RGB565_BLACK);
      }
    }
  }

  void render(Arduino_GFX *g) {
    g->fillScreen(RGB565_BLACK);
    uint16_t col = toRgb565(color);

    float wL = BASE_EYE_W * scaleW * (1.0f - (gazeX / MAX_GAZE_X) * 0.06f);
    float wR = BASE_EYE_W * scaleW * (1.0f + (gazeX / MAX_GAZE_X) * 0.06f);
    float hL = BASE_EYE_H * scaleH;
    float hR = BASE_EYE_H * scaleH;

    float centerX = LCD_WIDTH * 0.5f + gazeX + shiftX;
    float centerY = LCD_HEIGHT * 0.5f + gazeY + shiftY;
    float halfSep = (BASE_EYE_W + BASE_EYE_GAP) * 0.5f;

    if (curiousMode) { hR *= 1.14f; hL *= 0.90f; }
    drawEye(g, centerX - halfSep, centerY, wL, hL, true, col);
    drawEye(g, centerX + halfSep, centerY, wR, hR, false, col);
    // Indicador discreto online/offline na base da tela circular (r=5 px)
    uint16_t dotCol = isOnline ? toRgb565({80.0f, 220.0f, 180.0f}) : toRgb565({255.0f, 180.0f, 60.0f});
    g->fillCircle(LCD_WIDTH / 2 + (int16_t)shiftX, LCD_HEIGHT - 28 + (int16_t)shiftY, 5, dotCol);
  }
};

SmoothEyes eyes;
enum ScreenId { SCR_EYES, SCR_OTHER };
ScreenId currentScreen = SCR_EYES;
bool useCanvas = false;

// Energia / sono
uint32_t lastActivityMs = 0;
uint8_t currentBrightness = LCD_BRIGHTNESS_ACTIVE;

// Botao de emergencia (GPIO18)
bool lastEmergReading = HIGH;
bool emergLatched = false;
uint32_t lastEmergChangeMs = 0;

// Touch CST9217 (TP_INT GPIO11 ativo LOW durante toque)
bool touchDown = false;
bool touchLongSent = false;
uint32_t touchDownMs = 0;

bool cpuLowPower = false;
bool sleepTimerActive = false;
uint32_t sleepEnteredMs = 0;

void enterSleepPower(uint32_t nowMs) {
  if (!sleepTimerActive) {
    sleepEnteredMs = nowMs;
    sleepTimerActive = true;
  }
  if (currentBrightness != LCD_BRIGHTNESS_SLEEP && currentBrightness != LCD_BRIGHTNESS_DEEP_SLEEP) {
    currentBrightness = LCD_BRIGHTNESS_SLEEP;
    if (gfx) panel->setBrightness(currentBrightness);
  }
  if (!cpuLowPower) {
    setCpuFrequencyMhz(CPU_FREQ_SLEEP_MHZ);
    cpuLowPower = true;
  }
}

void wakeUp() {
  lastActivityMs = millis();
  sleepTimerActive = false;
  sleepEnteredMs = 0;
  if (cpuLowPower) {
    setCpuFrequencyMhz(CPU_FREQ_ACTIVE_MHZ);
    cpuLowPower = false;
  }
  if (eyes.sleeping) {
    eyes.setState("idle");
  }
  if (currentBrightness != LCD_BRIGHTNESS_ACTIVE) {
    currentBrightness = LCD_BRIGHTNESS_ACTIVE;
    if (gfx) panel->setBrightness(currentBrightness);
  }
}

void checkSleepMode(uint32_t nowMs) {
  if (eyes.emergencyActive) return;
  if (currentScreen != SCR_EYES && (nowMs - lastActivityMs) >= SLEEP_TIMEOUT_MS) {
    currentScreen = SCR_EYES;
    eyes.setState("sleep");
    enterSleepPower(nowMs);
  }
  if (!eyes.sleeping && !eyes.yawning && currentScreen == SCR_EYES && (nowMs - lastActivityMs) >= (SLEEP_TIMEOUT_MS - 1800)) {
    eyes.setState("yawn");
  }
  if (eyes.yawning && (nowMs - eyes.yawnStartMs) >= 1800) {
    eyes.setState("sleep");
    enterSleepPower(nowMs);
  }
  if (eyes.sleeping && sleepTimerActive &&
      currentBrightness != LCD_BRIGHTNESS_DEEP_SLEEP &&
      (nowMs - sleepEnteredMs) >= DEEP_SLEEP_TIMEOUT_MS) {
    currentBrightness = LCD_BRIGHTNESS_DEEP_SLEEP;
    if (gfx) panel->setBrightness(currentBrightness);
  }
}

void sendTouchEvent(const char *action) {
  StaticJsonDocument<96> ev;
  ev["event"] = "touch";
  ev["action"] = action;
  serializeJson(ev, Serial);
  Serial.println();
}

void pollTouch(uint32_t nowMs) {
  bool pressed = (digitalRead(TP_INT) == LOW);
  if (pressed && !touchDown) {
    touchDown = true;
    touchLongSent = false;
    touchDownMs = nowMs;
    wakeUp();
  } else if (pressed && touchDown && !touchLongSent && (nowMs - touchDownMs) >= TOUCH_LONG_PRESS_MS) {
    touchLongSent = true;
    sendTouchEvent("long_press");
  } else if (!pressed && touchDown) {
    uint32_t dur = nowMs - touchDownMs;
    touchDown = false;
    if (!touchLongSent && dur >= TOUCH_DEBOUNCE_MS) {
      if (!eyes.emergencyActive) {
        currentScreen = SCR_EYES;
        eyes.setState("happy");
        eyes.triggerBlink();
      }
      sendTouchEvent("tap");
    }
  }
}

void errorReply(const char *s) {
  StaticJsonDocument<96> d;
  d["error"] = s;
  serializeJson(d, Serial);
  Serial.println();
}

void okReply(const char *name) {
  StaticJsonDocument<128> out;
  out["ok"] = true;
  out["screen"] = name;
  serializeJson(out, Serial);
  Serial.println();
}

void flushFrame() {
  if (useCanvas) canvas->flush();
}

void applyEyesData(JsonObjectConst data) {
  const char *state = data["state"] | "";
  if (state[0]) eyes.setState(state);

  if (data.containsKey("mood")) {
    const char *mood = data["mood"] | "default";
    if (!strcmp(mood, "happy")) eyes.setState("happy");
    else if (!strcmp(mood, "tired")) { eyes.tgtTopLid = 0.35f; eyes.tgtHappy = 0.0f; }
    else if (!strcmp(mood, "angry")) eyes.setState("error");
    else eyes.setState("idle");
  }

  const char *anim = data["anim"] | "";
  if (!strcmp(anim, "blink")) eyes.triggerBlink();
  else if (!strcmp(anim, "laugh")) eyes.setState("happy");
  else if (!strcmp(anim, "confused")) eyes.setState("thinking");

  const char *pos = data["pos"] | "";
  if (pos[0]) {
    eyes.idleGaze = false;
    if (!strcmp(pos, "N"))       { eyes.tgtX = 0;  eyes.tgtY = -20; }
    else if (!strcmp(pos, "NE")) { eyes.tgtX = 24; eyes.tgtY = -16; }
    else if (!strcmp(pos, "E"))  { eyes.tgtX = 28; eyes.tgtY = 0; }
    else if (!strcmp(pos, "SE")) { eyes.tgtX = 24; eyes.tgtY = 16; }
    else if (!strcmp(pos, "S"))  { eyes.tgtX = 0;  eyes.tgtY = 20; }
    else if (!strcmp(pos, "SW")) { eyes.tgtX = -24; eyes.tgtY = 16; }
    else if (!strcmp(pos, "W"))  { eyes.tgtX = -28; eyes.tgtY = 0; }
    else if (!strcmp(pos, "NW")) { eyes.tgtX = -24; eyes.tgtY = -16; }
    else                         { eyes.tgtX = 0;  eyes.tgtY = 0; }
  }

  if (data.containsKey("blink")) eyes.autoBlink = data["blink"] | true;
  if (data.containsKey("idle"))   eyes.idleGaze  = data["idle"] | false;
  if (data.containsKey("online")) eyes.isOnline  = data["online"] | true;
}

void pollEmergencyButton() {
  bool reading = digitalRead(EMERGENCY_BTN_GPIO);
  if (reading != lastEmergReading) {
    lastEmergChangeMs = millis();
    lastEmergReading = reading;
  }
  if ((millis() - lastEmergChangeMs) > EMERGENCY_DEBOUNCE_MS) {
    if (reading == LOW && !emergLatched) {
      emergLatched = true;
      wakeUp();
      currentScreen = SCR_EYES;
      eyes.setState("emergency");
      StaticJsonDocument<96> ev;
      ev["event"] = "emergency";
      ev["gpio"] = EMERGENCY_BTN_GPIO;
      serializeJson(ev, Serial);
      Serial.println();
    } else if (reading == HIGH) {
      emergLatched = false;
    }
  }
}

void initTouchReset() {
  pinMode(TP_INT, INPUT_PULLUP);
  pinMode(TP_RESET, OUTPUT);
  digitalWrite(TP_RESET, LOW);
  delay(10);
  digitalWrite(TP_RESET, HIGH);
  delay(50);
  // Ping opcional no CST9217 (nao trava se touch estiver desconectado)
  Wire.beginTransmission(CST9217_ADDR);
  Wire.endTransmission();
}

void initTaskWatchdog() {
#if defined(ESP_IDF_VERSION_MAJOR) && ESP_IDF_VERSION_MAJOR >= 5
  esp_task_wdt_config_t wdt_cfg = {
    .timeout_ms = WDT_TIMEOUT_S * 1000,
    .idle_core_mask = 0,
    .trigger_panic = true,
  };
  if (esp_task_wdt_reconfigure(&wdt_cfg) != ESP_OK) {
    esp_task_wdt_init(&wdt_cfg);
  }
#else
  esp_task_wdt_init(WDT_TIMEOUT_S, true);
#endif
  esp_task_wdt_add(NULL);
}

void setup() {
  Serial.begin(SERIAL_BAUD);
  initTaskWatchdog();
  pinMode(EMERGENCY_BTN_GPIO, INPUT_PULLUP);
  Wire.begin(IIC_SDA, IIC_SCL);
  Wire.setTimeOut(50);
  initTouchReset();

  if (canvas->begin()) {
    useCanvas = true;
    gfx = canvas;
  } else if (panel->begin()) {
    useCanvas = false;
    gfx = panel;
  } else {
    gfx = nullptr;
    errorReply("display_init_failed");
    return;
  }

  panel->setBrightness(LCD_BRIGHTNESS_ACTIVE);
  eyes.reset();
  lastActivityMs = millis();
  currentScreen = SCR_EYES;
}

char serialBuf[SERIAL_MAX_LINE + 1];
size_t serialLen = 0;
bool serialOverflow = false;

size_t normalizeUtf8ToAscii(const char *src, char *dst, size_t dstSize) {
  if (!dst || dstSize == 0) return 0;
  if (!src) { dst[0] = '\0'; return 0; }
  size_t out = 0;
  const uint8_t *p = (const uint8_t *)src;
  while (*p && out + 1 < dstSize) {
    uint8_t c = *p++;
    if (c < 0x80) {
      if (c == '\t') {
        dst[out++] = ' ';
      } else if ((c < 0x20 && c != '\n') || c == 0x7F) {
        continue;
      } else {
        dst[out++] = (char)c;
      }
    } else if (c == 0xC3 && *p) {
      uint8_t c2 = *p++;
      char rep = '?';
      switch (c2) {
        case 0xA0: case 0xA1: case 0xA2: case 0xA3: case 0xA4: rep = 'a'; break;
        case 0x80: case 0x81: case 0x82: case 0x83: case 0x84: rep = 'A'; break;
        case 0xA8: case 0xA9: case 0xAA: case 0xAB: rep = 'e'; break;
        case 0x88: case 0x89: case 0x8A: case 0x8B: rep = 'E'; break;
        case 0xAC: case 0xAD: case 0xAE: case 0xAF: rep = 'i'; break;
        case 0x8C: case 0x8D: case 0x8E: case 0x8F: rep = 'I'; break;
        case 0xB2: case 0xB3: case 0xB4: case 0xB5: case 0xB6: rep = 'o'; break;
        case 0x92: case 0x93: case 0x94: case 0x95: case 0x96: rep = 'O'; break;
        case 0xB9: case 0xBA: case 0xBB: case 0xBC: rep = 'u'; break;
        case 0x99: case 0x9A: case 0x9B: case 0x9C: rep = 'U'; break;
        case 0xA7: rep = 'c'; break;
        case 0x87: rep = 'C'; break;
        case 0xB1: rep = 'n'; break;
        case 0x91: rep = 'N'; break;
        default: rep = '?'; break;
      }
      dst[out++] = rep;
    } else if (c == 0xC2 && *p) {
      uint8_t c2 = *p++;
      if (c2 == 0xB0) dst[out++] = (char)247;  // simbolo de grau na fonte CP437
      else if (c2 == 0xA0) dst[out++] = ' ';
    } else if ((c & 0xE0) == 0xC0 && *p) {
      p++;
    } else if ((c & 0xF0) == 0xE0 && p[0] && p[1]) {
      p += 2;
    } else if ((c & 0xF8) == 0xF0 && p[0] && p[1] && p[2]) {
      p += 3;
    }
  }
  dst[out] = '\0';
  return out;
}

void drawWrappedText(const char *text, int16_t x, int16_t y, int16_t maxW,
                     uint8_t textSize, uint16_t color, uint8_t maxLines) {
  if (!gfx || !text || !text[0] || maxLines == 0) return;
  char cleanBuf[256];
  normalizeUtf8ToAscii(text, cleanBuf, sizeof(cleanBuf));
  if (!cleanBuf[0]) return;
  const int16_t charW = 6 * textSize;
  const int16_t lineH = 10 * textSize;
  const size_t maxChars = max<size_t>(1, (size_t)(maxW / charW));
  gfx->setTextColor(color);
  gfx->setTextSize(textSize);

  const char *p = cleanBuf;
  uint8_t lineIdx = 0;
  char lineBuf[64];
  while (*p && lineIdx < maxLines) {
    while (*p == ' ') p++;
    if (!*p) break;
    size_t len = 0;
    size_t lastSpace = 0;
    while (p[len] && p[len] != '\n' && len < maxChars && len < sizeof(lineBuf) - 1) {
      if (p[len] == ' ') lastSpace = len;
      len++;
    }
    if (p[len] && p[len] != '\n' && p[len] != ' ' && lastSpace > 0) {
      len = lastSpace;
    }
    memcpy(lineBuf, p, len);
    lineBuf[len] = '\0';
    gfx->setCursor(x, y + (int16_t)(lineIdx * lineH));
    gfx->print(lineBuf);
    p += len;
    if (*p == '\n') p++;
    lineIdx++;
  }
}

void handleLine(const char *line) {
  if (!line || !line[0]) return;
  StaticJsonDocument<2048> in;
  if (deserializeJson(in, line) || !in.is<JsonObject>()) { errorReply("invalid_json"); return; }

  const char *name = in["screen"] | "";
  if (!name[0]) { errorReply("missing_screen"); return; }
  if (!strcmp(name, "ping")) { okReply("ping"); return; }

  bool known = !strcmp(name, "home") || !strcmp(name, "status") ||
               !strcmp(name, "text") || !strcmp(name, "clear") ||
               !strcmp(name, "eyes");
  if (!known) { errorReply("unknown_screen"); return; }

  if (!strcmp(name, "eyes")) {
    if (!gfx) { errorReply("display_not_ready"); return; }
    const char *st = in["data"]["state"] | "";
    if (!strcmp(st, "sleep")) {
      enterSleepPower(millis());
    } else {
      wakeUp();
    }
    currentScreen = SCR_EYES;
    applyEyesData(in["data"].as<JsonObjectConst>());
    okReply(name);
    return;
  }

  if (!gfx) { errorReply("display_not_ready"); return; }
  wakeUp();
  eyes.emergencyActive = false;
  currentScreen = SCR_OTHER;
  gfx->fillScreen(RGB565_BLACK);
  if (!strcmp(name, "text")) {
    const char *text = in["data"]["text"] | "";
    drawWrappedText(text, 72, 130, 322, 2, RGB565_WHITE, 8);
  } else if (!strcmp(name, "home")) {
    const char *title = in["data"]["title"] | "Orbe-OS";
    const char *sub   = in["data"]["subtitle"] | (in["data"]["text"] | "");
    drawWrappedText(title, 72, 145, 322, 3, toRgb565(COL_IDLE), 2);
    if (sub[0]) drawWrappedText(sub, 72, 225, 322, 2, RGB565_WHITE, 5);
  } else if (!strcmp(name, "status")) {
    const char *title = in["data"]["title"] | "STATUS";
    const char *body  = in["data"]["text"] | (in["data"]["detail"] | "");
    drawWrappedText(title, 72, 125, 322, 2, toRgb565(COL_LISTENING), 2);
    if (body[0]) drawWrappedText(body, 72, 185, 322, 2, RGB565_WHITE, 6);
  }
  flushFrame();
  okReply(name);
}

void pollSerial() {
  size_t readCount = 0;
  while (Serial.available() && readCount < SERIAL_POLL_BUDGET) {
    readCount++;
    char c = (char)Serial.read();
    if (c == '\n') {
      if (serialOverflow) {
        errorReply("line_too_long");
      } else {
        serialBuf[serialLen] = '\0';
        handleLine(serialBuf);
      }
      serialLen = 0;
      serialOverflow = false;
    } else if (c != '\r') {
      if (serialLen < SERIAL_MAX_LINE) {
        serialBuf[serialLen++] = c;
      } else {
        serialOverflow = true;
      }
    }
  }
}

uint32_t lastFrameUs = 0;

void loop() {
  esp_task_wdt_reset();
  uint32_t nowMs = millis();
  pollSerial();
  pollEmergencyButton();
  pollTouch(nowMs);
  checkSleepMode(nowMs);

  if (!gfx) { delay(20); return; }
  if (currentBrightness == LCD_BRIGHTNESS_DEEP_SLEEP) {
    delay(20);
    return;
  }

  if (currentScreen != SCR_EYES) {
    delay(10);
    return;
  }

  uint32_t frameIntervalUs = eyes.sleeping ? SLEEP_FRAME_INTERVAL_US : FRAME_INTERVAL_US;
  uint32_t nowUs = micros();
  if ((nowUs - lastFrameUs) >= frameIntervalUs) {
    float dt = min(0.05f, (nowUs - lastFrameUs) * 1e-6f);
    lastFrameUs = nowUs;
    eyes.update(dt, nowMs);
    eyes.render(gfx);
    flushFrame();
  } else {
    delay(eyes.sleeping ? 10 : 1);
  }
}
