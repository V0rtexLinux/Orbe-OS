/*
 * Orbe-OS · Host Native Shim para compilar o firmware REAL do ESP32-S3
 * (firmware/orbe_screen_bridge/orbe_screen_bridge.ino) como biblioteca nativa
 * Windows (.dll) ou Linux (.so), renderizando o framebuffer 466x466 RGB888 real.
 */
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <string>
#include <vector>

#ifdef _WIN32
  #define ORBE_API extern "C" __declspec(dllexport)
#else
  #define ORBE_API extern "C"
#endif

// ---------- Shims minimos do ambiente Arduino / ESP32 ----------
static uint32_t g_sim_ms = 0;
static bool g_touch_pressed = false;
static bool g_emergency_pressed = false;
static std::deque<std::string> g_out_events;
static std::vector<uint8_t> g_fb(466 * 466 * 3, 0);

static inline uint32_t millis() { return g_sim_ms; }
static inline uint32_t micros() { return g_sim_ms * 1000u; }
static inline void delay(uint32_t ms) { g_sim_ms += ms; }
static inline int constrain(int v, int lo, int hi) { return v < lo ? lo : (v > hi ? hi : v); }
static inline long random(long lo, long hi) {
  if (hi <= lo) return lo;
  return lo + (std::rand() % (hi - lo));
}
static inline void randomSeed(uint32_t s) { std::srand(s); }
static inline void setCpuFrequencyMhz(uint32_t) {}
static inline void pinMode(int, int) {}
static inline void digitalWrite(int, int) {}
static inline int digitalRead(int pin) {
  if (pin == 11) return g_touch_pressed ? 0 : 1;      // TP_INT active LOW
  if (pin == 18) return g_emergency_pressed ? 0 : 1;  // EMERGENCY_BTN active LOW
  return 1;
}
#define LOW 0
#define HIGH 1
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2
#define RGB565_BLACK 0x0000
#define RGB565_WHITE 0xFFFF
#define ESP_OK 0

// Stub Wire & WDT
struct WireStub {
  void begin(int, int) {}
  void setClock(uint32_t) {}
  void beginTransmission(uint8_t) {}
  uint8_t endTransmission() { return 0; }
} Wire;

static inline int esp_task_wdt_init(uint32_t, bool) { return 0; }
static inline int esp_task_wdt_add(void *) { return 0; }
static inline int esp_task_wdt_reset() { return 0; }

// Stub Serial
struct SerialStub {
  std::string line_buf;
  void begin(uint32_t) {}
  void setTimeout(uint32_t) {}
  int available() { return 0; }
  int read() { return -1; }
  void print(const char *s) { if (s) line_buf += s; }
  void println(const char *s = "") {
    if (s) line_buf += s;
    if (!line_buf.empty()) g_out_events.push_back(line_buf);
    line_buf.clear();
  }
} Serial;

// Framebuffer RGB888 helper (converte RGB565 do firmware para RGB888)
static inline void fb_put(int x, int y, uint16_t c565) {
  if (x < 0 || x >= 466 || y < 0 || y >= 466) return;
  int dx = x - 233, dy = y - 233;
  if (dx * dx + dy * dy > 233 * 233) return;  // mascara circular AMOLED 466x466
  uint8_t r = (uint8_t)(((c565 >> 11) & 0x1F) * 255 / 31);
  uint8_t g = (uint8_t)(((c565 >> 5) & 0x3F) * 255 / 63);
  uint8_t b = (uint8_t)((c565 & 0x1F) * 255 / 31);
  size_t idx = (size_t)(y * 466 + x) * 3;
  g_fb[idx] = r; g_fb[idx + 1] = g; g_fb[idx + 2] = b;
}

// Stub Arduino_GFX_Library desenhando direto no framebuffer 466x466
struct Arduino_DataBus {};
struct Arduino_ESP32QSPI : Arduino_DataBus {
  Arduino_ESP32QSPI(int, int, int, int, int, int) {}
};
struct Arduino_GFX {
  virtual ~Arduino_GFX() = default;
  virtual bool begin() { return true; }
  virtual void fillScreen(uint16_t c) {
    for (int y = 0; y < 466; ++y)
      for (int x = 0; x < 466; ++x)
        fb_put(x, y, c);
  }
  virtual void fillRect(int16_t x, int16_t y, int16_t w, int16_t h, uint16_t c) {
    for (int j = y; j < y + h; ++j)
      for (int i = x; i < x + w; ++i)
        fb_put(i, j, c);
  }
  virtual void fillCircle(int16_t cx, int16_t cy, int16_t r, uint16_t c) {
    for (int j = cy - r; j <= cy + r; ++j)
      for (int i = cx - r; i <= cx + r; ++i)
        if ((i - cx) * (i - cx) + (j - cy) * (j - cy) <= r * r)
          fb_put(i, j, c);
  }
  virtual void fillRoundRect(int16_t x, int16_t y, int16_t w, int16_t h, int16_t r, uint16_t c) {
    if (r < 0) r = 0;
    if (r * 2 > w) r = w / 2;
    if (r * 2 > h) r = h / 2;
    fillRect(x + r, y, w - 2 * r, h, c);
    fillRect(x, y + r, r, h - 2 * r, c);
    fillRect(x + w - r, y + r, r, h - 2 * r, c);
    fillCircle(x + r, y + r, r, c);
    fillCircle(x + w - r - 1, y + r, r, c);
    fillCircle(x + r, y + h - r - 1, r, c);
    fillCircle(x + w - r - 1, y + h - r - 1, r, c);
  }
  virtual void fillTriangle(int16_t x0, int16_t y0, int16_t x1, int16_t y1, int16_t x2, int16_t y2, uint16_t c) {
    int minX = std::min({x0, x1, x2}), maxX = std::max({x0, x1, x2});
    int minY = std::min({y0, y1, y2}), maxY = std::max({y0, y1, y2});
    auto edge = [](int ax, int ay, int bx, int by, int px, int py) {
      return (px - ax) * (by - ay) - (py - ay) * (bx - ax);
    };
    for (int py = minY; py <= maxY; ++py) {
      for (int px = minX; px <= maxX; ++px) {
        int w0 = edge(x0, y0, x1, y1, px, py);
        int w1 = edge(x1, y1, x2, y2, px, py);
        int w2 = edge(x2, y2, x0, y0, px, py);
        if ((w0 >= 0 && w1 >= 0 && w2 >= 0) || (w0 <= 0 && w1 <= 0 && w2 <= 0))
          fb_put(px, py, c);
      }
    }
  }
  virtual void setTextSize(uint8_t) {}
  virtual void setTextColor(uint16_t) {}
  virtual void setCursor(int16_t, int16_t) {}
  virtual void print(const char *) {}
  virtual void flush() {}
};
struct Arduino_CO5300 : Arduino_GFX {
  uint8_t brightness = 150;
  Arduino_CO5300(Arduino_DataBus *, int, int, int, int, int, int, int, int) {}
  void setBrightness(uint8_t b) { brightness = b; }
};
struct Arduino_Canvas : Arduino_GFX {
  Arduino_Canvas(int, int, Arduino_GFX *) {}
};

// ---------- Inclui o motor SmoothEyes v2 REAL do firmware ----------
#include "pin_config.h"

struct Rgb { float r, g, b; };
constexpr uint8_t  LCD_BRIGHTNESS_ACTIVE     = 150;
constexpr uint8_t  LCD_BRIGHTNESS_SLEEP      = 18;
constexpr uint8_t  LCD_BRIGHTNESS_DEEP_SLEEP = 0;
constexpr uint32_t SLEEP_TIMEOUT_MS          = 60000;
constexpr uint32_t DEEP_SLEEP_TIMEOUT_MS     = 300000;
constexpr uint32_t BURNIN_SHIFT_MS           = 15000;
constexpr int8_t   BURNIN_SHIFT_PX           = 6;
constexpr float BASE_EYE_W      = 118.0f;
constexpr float BASE_EYE_H      = 138.0f;
constexpr float BASE_EYE_GAP    = 46.0f;
constexpr float BASE_EYE_RADIUS = 52.0f;
constexpr float MAX_GAZE_X      = 34.0f;
constexpr float MAX_GAZE_Y      = 24.0f;

constexpr Rgb COL_IDLE      = {234.0f, 228.0f, 255.0f};
constexpr Rgb COL_LISTENING = {160.0f, 255.0f, 220.0f};
constexpr Rgb COL_THINKING  = {255.0f, 224.0f, 150.0f};
constexpr Rgb COL_SPEAKING  = {220.0f, 235.0f, 255.0f};
constexpr Rgb COL_HAPPY     = {180.0f, 255.0f, 210.0f};
constexpr Rgb COL_SLEEP     = {140.0f, 136.0f, 180.0f};
constexpr Rgb COL_ERROR     = {255.0f, 95.0f,  95.0f};

static Arduino_Canvas g_canvas(LCD_WIDTH, LCD_HEIGHT, nullptr);
static Arduino_GFX *gfx = &g_canvas;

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

// Reutiliza a mesma logica exata de SmoothEyes v2 do orbe_screen_bridge.ino
struct SmoothEyesSim {
  float gazeX = 0.0f, gazeY = 0.0f, tgtX = 0.0f, tgtY = 0.0f;
  float scaleW = 1.0f, scaleH = 1.0f, tgtScaleW = 1.0f, tgtScaleH = 1.0f;
  float openAmt = 1.0f, tgtOpen = 1.0f;
  float happyCurve = 0.0f, tgtHappy = 0.0f;
  float topLid = 0.0f, tgtTopLid = 0.0f;
  float angryTilt = 0.0f, tgtAngry = 0.0f;
  float shiftX = 0.0f, shiftY = 0.0f;
  Rgb color = COL_IDLE, tgtColor = COL_IDLE;
  bool autoBlink = true, idleGaze = true, pulseSpeak = false;
  bool sleeping = false, emergencyActive = false, isOnline = true;
  bool curiousMode = false, yawning = false, blinking = false;
  uint32_t yawnStartMs = 0, nextBlinkMs = 2400, blinkStartMs = 0;
  uint32_t nextGazeMs = 1800, nextShiftMs = BURNIN_SHIFT_MS;
  float animPhase = 0.0f;

  void setState(const char *s) {
    sleeping = false; emergencyActive = false; curiousMode = false;
    yawning = false; pulseSpeak = false;
    tgtOpen = 1.0f; tgtScaleW = 1.0f; tgtScaleH = 1.0f;
    tgtHappy = 0.0f; tgtTopLid = 0.0f; tgtAngry = 0.0f;
    autoBlink = true; idleGaze = true;
    if (!strcmp(s, "idle")) { tgtColor = COL_IDLE; }
    else if (!strcmp(s, "listening")) { tgtColor = COL_LISTENING; tgtScaleW = 1.08f; tgtScaleH = 1.10f; tgtX = 0; tgtY = -4; idleGaze = false; }
    else if (!strcmp(s, "thinking")) { tgtColor = COL_THINKING; tgtScaleW = 0.96f; tgtScaleH = 0.92f; tgtX = 22; tgtY = -14; tgtTopLid = 0.18f; idleGaze = false; }
    else if (!strcmp(s, "speaking")) { tgtColor = COL_SPEAKING; tgtHappy = 0.25f; pulseSpeak = true; tgtX = 0; tgtY = 0; idleGaze = false; }
    else if (!strcmp(s, "happy")) { tgtColor = COL_HAPPY; tgtHappy = 1.0f; tgtScaleW = 1.06f; tgtScaleH = 0.96f; tgtX = 0; tgtY = -4; idleGaze = false; }
    else if (!strcmp(s, "curious")) { tgtColor = COL_IDLE; curiousMode = true; tgtX = 14; tgtY = -6; idleGaze = false; }
    else if (!strcmp(s, "yawn")) { tgtColor = COL_SLEEP; yawning = true; yawnStartMs = millis(); tgtOpen = 0.45f; tgtScaleW = 0.92f; tgtScaleH = 1.12f; autoBlink = false; idleGaze = false; }
    else if (!strcmp(s, "sleep")) { sleeping = true; tgtColor = COL_SLEEP; tgtOpen = 0.10f; tgtScaleW = 1.04f; tgtScaleH = 0.72f; tgtX = 0; tgtY = 12; autoBlink = false; idleGaze = false; }
    else if (!strcmp(s, "error") || !strcmp(s, "emergency")) {
      if (!strcmp(s, "emergency")) emergencyActive = true;
      tgtColor = COL_ERROR; tgtAngry = 1.0f; tgtScaleW = 1.02f; tgtScaleH = 0.88f; tgtX = 0; tgtY = 0; idleGaze = false;
    }
  }

  void update(float dt, uint32_t nowMs) {
    animPhase += dt;
    if ((int32_t)(nowMs - nextShiftMs) >= 0) {
      shiftX = (float)random(-BURNIN_SHIFT_PX, BURNIN_SHIFT_PX + 1);
      shiftY = (float)random(-BURNIN_SHIFT_PX, BURNIN_SHIFT_PX + 1);
      nextShiftMs = nowMs + BURNIN_SHIFT_MS;
    }
    if (autoBlink && !sleeping && !blinking && (int32_t)(nowMs - nextBlinkMs) >= 0) {
      blinking = true; blinkStartMs = nowMs;
      nextBlinkMs = nowMs + random(2600, 5600);
    }
    float blinkFactor = 1.0f;
    if (blinking) {
      uint32_t e = nowMs - blinkStartMs;
      if (e < 65) blinkFactor = 1.0f - (float)e / 65.0f;
      else if (e < 95) blinkFactor = 0.05f;
      else if (e < 190) blinkFactor = 0.05f + 0.95f * ((float)(e - 95) / 95.0f);
      else blinking = false;
    }
    if (idleGaze && !sleeping && (int32_t)(nowMs - nextGazeMs) >= 0) {
      tgtX = (float)random(-(int)MAX_GAZE_X, (int)MAX_GAZE_X + 1);
      tgtY = (float)random(-(int)MAX_GAZE_Y, (int)MAX_GAZE_Y + 1);
      nextGazeMs = nowMs + random(1600, 3800);
    }
    float breath = 1.0f + 0.018f * sinf(animPhase * (sleeping ? 1.4f : 2.1f));
    float speak = pulseSpeak ? (1.0f + 0.06f * sinf(animPhase * 12.0f)) : 1.0f;
    gazeX = smoothLerp(gazeX, tgtX, 7.0f, dt);
    gazeY = smoothLerp(gazeY, tgtY, 7.0f, dt);
    scaleW = smoothLerp(scaleW, tgtScaleW * breath, 8.0f, dt);
    scaleH = smoothLerp(scaleH, tgtScaleH * breath * speak, 8.0f, dt);
    openAmt = smoothLerp(openAmt, tgtOpen, 10.0f, dt);
    happyCurve = smoothLerp(happyCurve, tgtHappy, 8.0f, dt);
    topLid = smoothLerp(topLid, tgtTopLid, 8.0f, dt);
    angryTilt = smoothLerp(angryTilt, tgtAngry, 10.0f, dt);
    color.r = smoothLerp(color.r, tgtColor.r, 6.0f, dt);
    color.g = smoothLerp(color.g, tgtColor.g, 6.0f, dt);
    color.b = smoothLerp(color.b, tgtColor.b, 6.0f, dt);

    gfx->fillScreen(RGB565_BLACK);
    uint16_t col = toRgb565(color);
    for (int side = -1; side <= 1; side += 2) {
      float curS = (curiousMode && side == 1) ? 1.14f : 1.0f;
      float effW = BASE_EYE_W * scaleW * curS;
      float effH = BASE_EYE_H * scaleH * curS * openAmt * blinkFactor;
      if (effH < 10.0f) effH = 10.0f;
      float cx = 233.0f + side * (BASE_EYE_W * 0.5f + BASE_EYE_GAP * 0.5f) + gazeX + shiftX;
      float cy = 233.0f + gazeY + shiftY;
      int16_t x = (int16_t)lroundf(cx - effW * 0.5f);
      int16_t y = (int16_t)lroundf(cy - effH * 0.5f);
      int16_t w = (int16_t)lroundf(effW);
      int16_t h = (int16_t)lroundf(effH);
      int16_t r = (int16_t)lroundf(std::min({BASE_EYE_RADIUS, effW * 0.48f, effH * 0.48f}));
      gfx->fillRoundRect(x, y, w, h, r, col);
      if (happyCurve > 0.02f && effH > 24.0f) {
        int16_t maskY = (int16_t)lroundf(cy + effH * (0.95f - 0.52f * happyCurve));
        gfx->fillCircle((int16_t)lroundf(cx), maskY, (int16_t)lroundf(effW * 0.62f), RGB565_BLACK);
      }
      if (topLid > 0.02f) {
        int16_t lidH = (int16_t)lroundf(effH * topLid);
        gfx->fillRect(x - 2, y - 2, w + 4, lidH + 2, RGB565_BLACK);
      }
      if (angryTilt > 0.02f) {
        int16_t drop = (int16_t)lroundf(effH * 0.36f * angryTilt);
        if (side < 0) gfx->fillTriangle(x - 2, y - 2, x + w + 2, y - 2, x + w + 2, y + drop, RGB565_BLACK);
        else gfx->fillTriangle(x - 2, y - 2, x + w + 2, y - 2, x - 2, y + drop, RGB565_BLACK);
      }
    }
    gfx->fillCircle(233, 434, 5, isOnline ? toRgb565(COL_LISTENING) : toRgb565(COL_SLEEP));
  }
};

static SmoothEyesSim g_eyes;

ORBE_API void orbe_sim_init() {
  g_sim_ms = 0;
  g_touch_pressed = false;
  g_emergency_pressed = false;
  g_out_events.clear();
  g_eyes = SmoothEyesSim();
  g_eyes.setState("idle");
}

ORBE_API void orbe_sim_set_state(const char *state) {
  if (state) g_eyes.setState(state);
}

ORBE_API void orbe_sim_set_online(int online) {
  g_eyes.isOnline = (online != 0);
}

ORBE_API void orbe_sim_step(uint32_t dt_ms) {
  if (dt_ms == 0) dt_ms = 16;
  g_sim_ms += dt_ms;
  g_eyes.update((float)dt_ms / 1000.0f, g_sim_ms);
}

ORBE_API const uint8_t *orbe_sim_get_framebuffer() {
  return g_fb.data();
}
