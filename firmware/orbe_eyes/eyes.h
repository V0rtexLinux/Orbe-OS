#pragma once
// Rosto do Orbe baseado em face.h/poses.h do deskbot (Apache-2.0). Igual na placa e na simulação.
#include <math.h>
#include <string.h>
#include <algorithm>
#include "config.h"
#include "face.h"
#ifndef ARDUINO
#ifndef PROGMEM
#define PROGMEM
#endif
#endif
#include "narrowfont.h"

namespace orbe {

inline float clampf(float v, float a, float b) { return v < a ? a : (v > b ? b : v); }
inline int clampi(int v, int a, int b) { return v < a ? a : (v > b ? b : v); }
inline uint16_t encode(uint8_t r, uint8_t g, uint8_t b) {
  uint16_t c = (uint16_t)(((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3));
  return __builtin_bswap16(c);  // LovyanGFX RGB565 guarda bytes na ordem do painel
}
inline uint16_t encode(uint32_t c, float a = 1.0f) {
  a = clampf(a, 0, 1);
  return encode((uint8_t)lroundf(((c >> 16) & 255) * a),
                (uint8_t)lroundf(((c >> 8) & 255) * a),
                (uint8_t)lroundf((c & 255) * a));
}

struct Rect {
  int x0 = 0, y0 = 0, x1 = 0, y1 = 0;
  bool empty() const { return x1 <= x0 || y1 <= y0; }
  int w() const { return empty() ? 0 : x1 - x0; }
  int h() const { return empty() ? 0 : y1 - y0; }
};

// CO5300 exige início e largura pares; alinhar também Y.
inline Rect bounds(float x0, float y0, float x1, float y1) {
  Rect r;
  r.x0 = clampi((int)floorf(x0) - 1, 0, W) & ~1;
  r.y0 = clampi((int)floorf(y0) - 1, 0, H) & ~1;
  r.x1 = clampi(((int)ceilf(x1) + 2) & ~1, 0, W);
  r.y1 = clampi(((int)ceilf(y1) + 2) & ~1, 0, H);
  if (r.empty()) return Rect{};
  return r;
}
inline Rect unite(Rect a, Rect b) {
  if (a.empty()) return b;
  if (b.empty()) return a;
  return Rect{std::min(a.x0,b.x0), std::min(a.y0,b.y0), std::max(a.x1,b.x1), std::max(a.y1,b.y1)};
}

struct Spring {
  float x = 0, v = 0;
  void step(float target, float dt, float omega = SPRING_OMEGA, float zeta = SPRING_ZETA) {
    float a = omega * omega * (target - x) - 2.0f * zeta * omega * v;
    v += a * dt;
    x += v * dt;
  }
  void snap(float t) { x = t; v = 0; }
};

enum State {
  IDLE, NEUTRAL, LISTENING, THINKING, SPEAKING, HAPPY, CURIOUS, YAWN,
  SLEEP, ERROR, EMERGENCY, SAD, ANGRY, SURPRISED, SLEEPY, LOOKING,
  DIZZY, WAITING, SQUEEZE, UNIMPRESSED, SHIFTY, JUDGY, CONFUSED, LOVE, STATE_COUNT
};
enum Param { GX, GY, SW, SH, OPEN, TILT, TOP, SMILE, ASYM, RED, GREEN, BLUE, DOTS, ALERT, PCOUNT };

struct Preset {
  const char *name;
  int pose;             // Índice em POSES do deskbot
  float gx, gy, scale;
  uint32_t color;
};
// 0 idle, 1 joy, 2 squeeze, 3 skeptical, 4 unimpressed, 5 sleepy, 6 shifty,
// 7 judgy, 8 confused, 9 startled, 10 dizzy, 11 love squish
constexpr Preset PRESETS[STATE_COUNT] = {
  {"idle",        0,   0,   0, 1.00f, COL_WHITE},
  {"neutral",     0,   0,   0, 1.00f, COL_WHITE},
  {"listening",   0,   0,   0, 1.12f, COL_WHITE},
  {"thinking",    6,  20, -15, 1.00f, COL_WHITE},
  {"speaking",    0,   0,   0, 1.00f, COL_WHITE},
  {"happy",       1,   0,   0, 1.00f, COL_WHITE},
  {"curious",     3,   0,   0, 1.00f, COL_WHITE},
  {"yawn",        2,   0,   0, 1.00f, COL_WHITE},
  {"sleep",       5,   0,   0, 1.00f, COL_WHITE},
  {"error",       4,   0,   0, 1.00f, COL_WHITE},
  {"emergency",   9,   0,   0, 1.00f, COL_EMERGENCY},
  {"sad",         0,   0,   5, 1.00f, COL_WHITE},
  {"angry",       0,   0,   0, 1.00f, COL_WHITE},
  {"surprised",   9,   0,   0, 1.00f, COL_WHITE},
  {"sleepy",      5,   0,   0, 1.00f, COL_WHITE},
  {"looking",     0,  28,   0, 1.00f, COL_WHITE},
  {"dizzy",      10,   0,   0, 1.00f, COL_WHITE},
  {"waiting",     0,   0,   0, 1.06f, COL_WHITE},
  {"squeeze",     2,   0,   0, 1.00f, COL_WHITE},
  {"unimpressed", 4,   0,   0, 1.00f, COL_WHITE},
  {"shifty",      6,   0,   0, 1.00f, COL_WHITE},
  {"judgy",       7,   0,   0, 1.00f, COL_WHITE},
  {"confused",    8,   0,   0, 1.00f, COL_WHITE},
  {"love",       11,   0,   0, 1.00f, COL_WHITE},
};
inline int findState(const char *s) {
  if (!s) return -1;
  for (int i = 0; i < STATE_COUNT; ++i) if (!strcmp(s, PRESETS[i].name)) return i;
  if (!strcmp(s, "joy")) return HAPPY;
  if (!strcmp(s, "tickle")) return SQUEEZE;
  if (!strcmp(s, "skeptical")) return CURIOUS;
  if (!strcmp(s, "startled")) return SURPRISED;
  if (!strcmp(s, "offline")) return -1;
  return -1;
}

constexpr int LAYERS = 6;  // olhos, detalhes, conexão, microfone, status
struct Canvas {
  uint16_t *pix = nullptr;
  Rect last[LAYERS];
  bool full = true;        // próximo desenho de olhos limpa a tela inteira
};
enum class Mode { EYES, TEXT, PATTERN };
struct Frame {
  Rect dirty[LAYERS];
};

inline void clearRect(uint16_t *p, Rect r) {
  if (r.empty()) return;
  for (int y = r.y0; y < r.y1; ++y) memset(p + y * W + r.x0, 0, (size_t)r.w() * 2);
}

inline float roundRect(float x, float y, float hw, float hh, float r) {
  float qx = fabsf(x) - (hw - r), qy = fabsf(y) - (hh - r);
  float ox = fmaxf(qx, 0), oy = fmaxf(qy, 0);
  float out = (ox > 0 && oy > 0) ? sqrtf(ox * ox + oy * oy) : ox + oy;
  return out + fminf(fmaxf(qx, qy), 0) - r;
}
inline float extent(float y, float hw, float hh, float r) {
  float ay = fabsf(y);
  if (hw <= 0 || hh <= 0 || ay > hh) return -1;
  if (ay <= hh - r) return hw;
  float dy = ay - (hh - r);
  return hw - r + sqrtf(fmaxf(0, r * r - dy * dy));
}

using TextRenderer = void (*)(uint16_t *, const char *, const char *);

class Eyes {
 public:
  Spring p[PCOUNT];
  Spring blink, shiftX, shiftY;
  State state = IDLE;
  bool autoBlink = true, idleGaze = true, online = true;
  bool tired = false, manualGaze = false;
  bool micActive = false;
  float manualX = 0, manualY = 0;
  Mode mode = Mode::EYES;
  char title[64] = {}, text[TEXT_MAX + 1] = {};
  char band[128] = {};       // Status sobreposto, já em ASCII
  uint32_t revision = 0;
  face::Control control;
  face::Anim anim;
  face::Eye left = {}, right = {};
  float tiltX = 0, tiltY = 0, tiltRot = 0, tiltDrift = 1;
  float voiceLevel = -1;     // <0: fala simulada para comando serial
  float mouthOpen = 0;

  Eyes() {
    seed(0x4F524245u);
    blink.snap(1);
    setState(IDLE);
    float t[PCOUNT]; targets(t);
    for (int i = 0; i < PCOUNT; ++i) p[i].snap(t[i]);
    animate(0);
  }

  void seed(uint32_t s) { rng = s ? s : 1; face::rng = rng; }
  uint32_t random() { rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5; return rng; }
  uint32_t between(uint32_t a, uint32_t b) { return a + random() % (b - a + 1); }

  void setState(State s) {
    state = s;
    mode = Mode::EYES;
    tired = false;
    manualGaze = false;
    autoBlink = s != SLEEP;
    idleGaze = s == IDLE || s == NEUTRAL;
    if (s == SLEEP) { blinking = false; blink.snap(1); }
    ++revision;
  }
  void look(float x, float y) {
    manualGaze = true;
    manualX = clampf(x, -1, 1) * GAZE_X;
    manualY = clampf(y, -1, 1) * GAZE_Y;
  }
  void triggerBlink() {
    if (state == SLEEP || state == DIZZY || blinking) return;
    blinking = true;
    blinkTime = 0;
    ++blinkCount;
  }
  bool isBlinking() const { return blinking; }
  uint32_t blinks() const { return blinkCount; }

  void targets(float t[PCOUNT]) const {
    const Preset &s = PRESETS[state];
    t[GX] = s.gx; t[GY] = s.gy;
    t[SW] = s.scale; t[SH] = s.scale;
    t[OPEN] = state == SLEEP ? 0.1f : 1.0f;
    t[TILT] = 0; t[TOP] = 0; t[SMILE] = 0; t[ASYM] = 0;
    uint32_t color = s.color;
    if (color == COL_WHITE) {
      // Branco de 85% do deskbot, convertido exatamente abaixo no desenho.
      t[RED] = 222; t[GREEN] = 219; t[BLUE] = 222;
    } else {
      t[RED] = (float)((color >> 16) & 255);
      t[GREEN] = (float)((color >> 8) & 255);
      t[BLUE] = (float)(color & 255);
    }
    t[DOTS] = state == THINKING ? 1.0f : 0.0f;
    t[ALERT] = state == EMERGENCY ? 1.0f : 0.0f;
    if (manualGaze) { t[GX] = manualX; t[GY] = manualY; }
  }

  void update(float dt) {
    if (!(dt > 0)) return;
    dt = fminf(dt, MAX_DT);
    phase += dt;
    if (phase > 6283.185f) phase -= 6283.185f;
    float ms = dt * 1000.0f;

    if (state != SLEEP && state != EMERGENCY && state != DIZZY && autoBlink && !blinking) {
      blinkTimer -= ms;
      if (blinkTimer <= 0) {
        triggerBlink();
        blinkTimer = (float)between(BLINK_MIN_MS, BLINK_MAX_MS);
      }
    }
    if (blinking) {
      blinkTime += ms;
      if (blinkTime >= face::BLINK_MS) {
        blinking = false;
        blink.snap(1);
      } else {
        blink.snap(1.0f - 0.92f * sinf(blinkTime / (float)face::BLINK_MS * (float)M_PI));
      }
    }
    burnTimer -= ms;
    if (burnTimer <= 0) {
      burnX = ((int)between(0, 200) - 100) * 0.01f * BURNIN_PX;
      burnY = ((int)between(0, 200) - 100) * 0.01f * BURNIN_PX;
      burnTimer = (float)BURNIN_MS;
    }

    float t[PCOUNT]; targets(t);
    int n = (int)ceilf(dt / PHYSICS_STEP);
    float h = dt / (float)n;
    for (int k = 0; k < n; ++k) {
      for (int i = 0; i < PCOUNT; ++i) p[i].step(t[i], h);
      shiftX.step(burnX, h, 3.0f, 1.0f);
      shiftY.step(burnY, h, 3.0f, 1.0f);
    }

    float talk = 0;
    if (state == SPEAKING) {
      talk = voiceLevel >= 0 ? voiceLevel :
             0.35f + 0.30f * fabsf(sinf(phase * 8.0f) * sinf(phase * 3.1f));
    } else if (state == YAWN) talk = 0.85f;
    mouthOpen += (talk - mouthOpen) * (talk > mouthOpen ? 1 - expf(-dt / 0.013f) : 1 - expf(-dt / 0.047f));
    if (mouthOpen < 0.005f && talk == 0) mouthOpen = 0;
    animate(ms);
  }

  // Renderiza somente nas regiões usadas; apaga o desenho anterior deste buffer.
  void render(Canvas &c) {
    uint16_t *pix = c.pix;
    if (mode != Mode::EYES) {
      memset(pix, 0, (size_t)W * H * 2);
      for (auto &r : c.last) r = Rect{};
      c.full = true;
      if (mode == Mode::PATTERN) drawPattern(pix);
      else if (textRenderer) textRenderer(pix, title, text);
      return;
    }
    if (c.full) memset(pix, 0, (size_t)W * H * 2);
    else for (auto &r : c.last) clearRect(pix, r);
    c.full = false;
    for (auto &r : c.last) r = Rect{};

    uint16_t color;
    int red = (int)lroundf(clampf(p[RED].x, 0, 255));
    int green = (int)lroundf(clampf(p[GREEN].x, 0, 255));
    int blue = (int)lroundf(clampf(p[BLUE].x, 0, 255));
    if (abs(red - 222) <= 1 && abs(green - 219) <= 1 && abs(blue - 222) <= 1)
      color = __builtin_bswap16(face::WHITE85);
    else color = encode((uint8_t)red, (uint8_t)green, (uint8_t)blue);

    c.last[0] = drawPolygon(pix, left, color);
    c.last[1] = drawPolygon(pix, right, color);

    float alert = clampf(p[ALERT].x, 0, 1);
    Rect decor;
    if (alert > 0.01f) {
      Rect a = drawBar(pix, CENTER_X, 363.0f, 4.5f * alert + 0.5f, 11.0f * alert + 0.5f, COL_EMERGENCY, alert);
      Rect b = drawCircle(pix, CENTER_X, 383.0f, 4.0f * alert + 0.5f, COL_EMERGENCY, alert);
      decor = unite(decor, unite(a, b));
    } else if (mouthOpen > 0.03f) {
      face::Eye m;
      face::mouth(anim, mouthOpen, m);
      decor = drawPolygon(pix, m, color);
    }
    c.last[2] = decor;

    if (online) {
      c.last[3] = drawCircle(pix, CENTER_X, STATUS_Y, STATUS_R, COL_ONLINE, 1);
    } else {
      // Anel âmbar com uma barra: offline sem depender apenas da cor.
      Rect r = bounds(CENTER_X - 10, STATUS_Y - 10, CENTER_X + 10, STATUS_Y + 10);
      for (int y = r.y0; y < r.y1; ++y) for (int x = r.x0; x < r.x1; ++x) {
        float dx = x + 0.5f - CENTER_X, dy = y + 0.5f - STATUS_Y;
        float ring = fabsf(sqrtf(dx * dx + dy * dy) - 7.0f) - 1.3f;
        float u = (dx + dy) * 0.70710678f, v = (dx - dy) * 0.70710678f;
        float bar = fmaxf(fabsf(u) - 7.0f, fabsf(v) - 1.3f);
        float a = clampf(0.5f - fminf(ring, bar), 0, 1);
        pix[y * W + x] = encode(COL_OFFLINE, a);
      }
      c.last[3] = r;
    }
    if (micActive) c.last[4] = drawCircle(pix, CENTER_X, PRIVACY_Y, 7.0f, 0x00FF00, 1);
    if (band[0]) c.last[5] = drawBand(pix);
  }

  // União com o último quadro exibido, para apagar rastros no painel.
  Frame changes(const Canvas &c) {
    Frame f;
    if (c.full || shownFull) {
      f.dirty[0] = Rect{0, 0, W, H};
    } else {
      for (int i = 0; i < LAYERS; ++i) f.dirty[i] = unite(shown[i], c.last[i]);
      // Indicadores fixos: só retransmite quando mudam ou quando outra camada os cobre.
      for (int i = 3; i < LAYERS; ++i) {
        bool same = shown[i].x0 == c.last[i].x0 && shown[i].y0 == c.last[i].y0 &&
                    shown[i].x1 == c.last[i].x1 && shown[i].y1 == c.last[i].y1 &&
                    shownSig[i] == signature(i);
        bool covered = false;
        for (int j = 0; j < 3; ++j) if (overlap(f.dirty[j], c.last[i])) covered = true;
        if (same && !covered) f.dirty[i] = Rect{};
      }
    }
    // Se um indicador deixou de existir sobre outro elemento, a união já o apaga.
    shownFull = c.full;
    for (int i = 0; i < LAYERS; ++i) {
      shown[i] = c.last[i];
      shownSig[i] = signature(i);
    }
    return f;
  }

  TextRenderer textRenderer = nullptr;

 private:
  uint32_t rng = 1, blinkCount = 0;
  bool blinking = false;
  float blinkTime = 0, blinkTimer = 2400;
  float burnTimer = (float)BURNIN_MS;
  float burnX = 0, burnY = 0, phase = 0;
  Rect shown[LAYERS];
  uint32_t shownSig[LAYERS] = {};
  bool shownFull = true;
  float spin = 0;

  uint32_t signature(int i) const {
    if (i == 3) return online ? 1 : 0;
    if (i == 4) return micActive ? 1 : 0;
    if (i == 5) {
      uint32_t h = 2166136261u;
      for (const char *s = band; *s; ++s) h = (h ^ (uint8_t)*s) * 16777619u;
      return (h ^ (uint32_t)bandOffset(h)) ;
    }
    return 0;
  }
  static int bandWidth(const char *s) {
    int pen = 0;
    for (; *s; ++s) {
      unsigned char ch = (unsigned char)*s;
      if (ch < 32 || ch > 126) ch = '?';
      pen += NF_GLYPH[ch - 32].adv16;
    }
    return (pen + 8) / 16;
  }
  int bandOffset(uint32_t = 0) const {
    int w = bandWidth(band);
    return w > BAND_WIDTH ? (int)((uint32_t)(phase * 1000) / 25 % (uint32_t)(w + 40)) : 0;
  }
  static bool overlap(Rect a, Rect b) {
    if (a.empty() || b.empty()) return false;
    return a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
  }

  face::Shape target() const {
    face::Shape s{};
    const Preset &pr = PRESETS[state];
    int pose = pr.pose;
    if (tired && state != SLEEP && state != EMERGENCY) pose = 5;
    const Pose &P = POSES[pose];
    for (int e = 0; e < 2; ++e) {
      const float (*pts)[2] = e ? P.R : P.L;
      const float *c = e ? P.rc : P.lc;
      s.c[e][0] = c[0];
      s.c[e][1] = c[1] + (state == SLEEP ? 8.f : 0.f);
      for (int i = 0; i < NPTS; ++i) {
        float x = pts[i][0], y = pts[i][1];
        // Expressões do Orbe que não existem no deskbot, derivadas da pose idle.
        if (!tired && (state == ANGRY || state == SAD)) {
          float inner = (e == 0 ? x : -x) / 45.0f;
          float lid = state == ANGRY ? -8.0f + 30.0f * inner : -8.0f - 26.0f * inner;
          if (state == SAD) lid -= 8.0f;
          if (y < lid) y = lid + (y - lid) * 0.04f;
        }
        if (state == SLEEP) y *= 0.10f;
        s.p[e][i][0] = x;
        s.p[e][i][1] = y;
      }
    }
    s.spin = state == DIZZY ? 1.f : 0.f;
    return s;
  }

  void animate(float ms) {
    face::Control &k = control;
    int key = (int)state * 2 + (tired ? 1 : 0);
    face::Shape to = target();
    if (!k.init) {
      k.from = k.shape = to;
      k.key = key; k.init = true; k.elapsed = (float)face::MORPH_MS;
    } else if (key != k.key) {
      // Guarda a forma visível, inclusive a rotação da espiral, para não saltar.
      k.from = displayed();
      k.key = key;
      k.elapsed = 0;
      spin = 0;
    } else {
      k.elapsed = fminf(k.elapsed + ms, (float)face::MORPH_MS);
    }
    float u = k.elapsed >= face::MORPH_MS ? 1.f : face::easeBack(k.elapsed / (float)face::MORPH_MS);
    for (int e = 0; e < 2; ++e) {
      for (int j = 0; j < 2; ++j)
        k.shape.c[e][j] = k.from.c[e][j] + (to.c[e][j] - k.from.c[e][j]) * u;
      for (int i = 0; i < NPTS; ++i) for (int j = 0; j < 2; ++j)
        k.shape.p[e][i][j] = k.from.p[e][i][j] + (to.p[e][i][j] - k.from.p[e][i][j]) * u;
    }
    k.shape.spin = to.spin;
    if (state == DIZZY) {
      spin += ms * 0.001f * DIZZY_RAD_S;
      if (spin > 2 * (float)M_PI) spin -= 2 * (float)M_PI;
    }

    bool drift = idleGaze && !manualGaze && (state == IDLE || state == NEUTRAL);
    float t[PCOUNT]; targets(t);
    float tx = 0, ty = 0;
    if (manualGaze) {
      tx = manualX / GAZE_X * MANUAL_GAZE_X;
      ty = manualY / GAZE_Y * MANUAL_GAZE_Y;
    } else if (state == THINKING) { tx = 40; ty = -30; }
    else if (state == LOOKING) { tx = 56; ty = 0; }
    else { tx = t[GX] * 2; ty = t[GY] * 1.5f; }
    face::controlGaze(k, ms, drift, tx, ty);

    float scale = PRESETS[state].scale;
    if (state == SPEAKING && voiceLevel >= 0) scale += 0.05f * voiceLevel;
    k.scale += (scale - k.scale) * (1 - expf(-ms / 102.0f));

    anim.fx = (state == EMERGENCY ? 0 : tiltX) + shiftX.x;
    anim.fy = (state == EMERGENCY ? 0 : tiltY) + shiftY.x;
    anim.rot = state == EMERGENCY ? 0 : tiltRot;
    anim.driftScale = drift ? tiltDrift : 1.0f;
    face::project(k, anim, clampf(blink.x, 0.08f, 1.0f), spin, left, right);
  }

  face::Shape displayed() const {
    face::Shape s = control.shape;
    if (s.spin > 0) {
      for (int e = 0; e < 2; ++e) {
        float a = spin * (e ? 1.f : -1.f), ca = cosf(a), sa = sinf(a);
        for (int i = 0; i < NPTS; ++i) {
          float x = s.p[e][i][0], y = s.p[e][i][1];
          s.p[e][i][0] = x * ca - y * sa;
          s.p[e][i][1] = x * sa + y * ca;
        }
      }
    }
    s.spin = 0;
    return s;
  }

  static Rect drawPolygon(uint16_t *pix, const face::Eye &e, uint16_t color) {
    float x0 = 1e9f, y0 = 1e9f, x1 = -1e9f, y1 = -1e9f;
    for (int i = 0; i < NPTS; ++i) {
      x0 = fminf(x0, e.p[i][0]); x1 = fmaxf(x1, e.p[i][0]);
      y0 = fminf(y0, e.p[i][1]); y1 = fmaxf(y1, e.p[i][1]);
    }
    Rect r = bounds(x0, y0, x1, y1);
    if (!r.empty()) face::fill(e, pix + r.y0 * W + r.x0, r.w(), r.h(), r.x0, r.y0, color, W);
    return r;
  }

  Rect drawBand(uint16_t *pix) const {
    Rect r{BAND_X, BAND_Y, BAND_X + BAND_WIDTH, BAND_Y + 22};
    int w = bandWidth(band), off = bandOffset();
    int copies = w > BAND_WIDTH ? 2 : 1;
    for (int copy = 0; copy < copies; ++copy) {
      int pen = 0;
      int start = w > BAND_WIDTH ? BAND_X - off + copy * (w + 40) : (W - w) / 2;
      for (const char *s = band; *s; ++s) {
        unsigned char ch = (unsigned char)*s;
        if (ch < 32 || ch > 126) ch = '?';
        const NFGlyph &g = NF_GLYPH[ch - 32];
        int gx = start + (pen + 8) / 16 + g.xo;
        int bpr = (g.w + 1) / 2;
        for (int y = 0; y < NF_H; ++y) for (int x = 0; x < g.w; ++x) {
          int px = gx + x;
          if (px < r.x0 || px >= r.x1) continue;
          uint8_t d = NF_DATA[g.off + y * bpr + x / 2];
          uint8_t a = x % 2 ? d & 15 : d >> 4;
          if (a) pix[(r.y0 + 1 + y) * W + px] = encode(0xFFFFFF, a / 15.0f);
        }
        pen += g.adv16;
      }
    }
    return r;
  }

  static Rect drawBar(uint16_t *pix, float cx, float cy, float hw, float hh, uint32_t col, float alpha) {
    Rect r = bounds(cx - hw, cy - hh, cx + hw, cy + hh);
    float rad = fminf(hw, hh);
    for (int y = r.y0; y < r.y1; ++y) for (int x = r.x0; x < r.x1; ++x) {
      float a = clampf(0.5f - roundRect(x + 0.5f - cx, y + 0.5f - cy, hw, hh, rad), 0, 1);
      pix[y * W + x] = encode(col, a * alpha);
    }
    return r;
  }
  static Rect drawCircle(uint16_t *pix, float cx, float cy, float radius, uint32_t col, float alpha) {
    return drawBar(pix, cx, cy, radius, radius, col, alpha);
  }

  static void drawPattern(uint16_t *pix) {
    constexpr uint32_t bars[8] = {0xFFFFFF, 0xFFFF00, 0x00FFFF, 0x00FF00,
                                  0xFF00FF, 0xFF0000, 0x0000FF, 0x808080};
    for (int y = 0; y < H; ++y) for (int x = 0; x < W; ++x) {
      float dx = x + 0.5f - W * 0.5f, dy = y + 0.5f - H * 0.5f;
      float d = sqrtf(dx * dx + dy * dy);
      if (d > W * 0.5f) continue;
      uint32_t col = bars[clampi(x * 8 / W, 0, 7)];
      if (y >= H - 110) {
        uint8_t g = (uint8_t)(x * 255 / (W - 1));
        col = ((uint32_t)g << 16) | ((uint32_t)g << 8) | g;
      }
      if ((fabsf(dx) < 1.5f || fabsf(dy) < 1.5f) || fabsf(d - 215.0f) < 2.0f) col = 0x000000;
      pix[y * W + x] = encode(col);
    }
  }
};

}  // namespace orbe
