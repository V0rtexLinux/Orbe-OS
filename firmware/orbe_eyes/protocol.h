#pragma once
// Protocolo JSON por linha, compatível com app/screen_serial.py.
#include <stdio.h>
#include <ArduinoJson.h>
#include "eyes.h"

namespace orbe {

inline bool eq(const char *a, const char *b) { return a && !strcmp(a, b); }

// A fonte integrada é ASCII: converte acentos comuns do português.
inline size_t asciiText(const char *src, char *dst, size_t size) {
  size_t n = 0;
  if (!size) return 0;
  const uint8_t *p = (const uint8_t *)src;
  while (p && *p && n + 1 < size) {
    uint8_t c = *p++;
    if (c < 128) {
      if (c == '\t') dst[n++] = ' ';
      else if (c >= 32 && c != 127) dst[n++] = (char)c;
      else if (c == '\n') dst[n++] = ' ';
      continue;
    }
    char out = '?';
    if (c == 0xC3 && *p >= 0x80 && *p <= 0xBF) {
      uint8_t d = *p++;
      static const char map[] =
        "AAAAAAACEEEEIIIIDNOOOOOxOUUUUYTsaaaaaaaceeeeiiiidnooooo/ouuuuyty";
      // C3 80..BF representa U+00C0..U+00FF.
      out = map[d - 0x80];
      if (d == 0x9F) out = 's';
    } else if (c == 0xC2 && *p >= 0x80 && *p <= 0xBF) {
      uint8_t d = *p++;
      out = d == 0xB0 ? 'o' : (d == 0xA0 ? ' ' : '?');
    } else if ((c & 0xE0) == 0xC0 || (c & 0xF0) == 0xE0 || (c & 0xF8) == 0xF0) {
      int follow = (c & 0xE0) == 0xC0 ? 1 : ((c & 0xF0) == 0xE0 ? 2 : 3);
      while (follow-- > 0 && *p >= 0x80 && *p <= 0xBF) ++p;
    }
    dst[n++] = out;
  }
  dst[n] = 0;
  return n;
}

struct Controller {
  Eyes eyes;
  bool displayReady = true;
  bool buttonHeld = false;
  bool hostTimedOut = false;
  bool pendingSelftest = false;
  uint32_t lastHost = 0, lastActivity = 0, sleepSince = 0, selftestSince = 0;
  float fps = 0;
  uint32_t renderUs = 0, transferUs = 0;

  void begin(uint32_t now) {
    lastHost = lastActivity = now;
  }

  // Retorna true quando a resposta deve esperar o desenho do autoteste.
  bool handle(const char *line, size_t len, uint32_t now, char *out, size_t outSize) {
    if (memchr(line, 0, len)) return fail(out, outSize, "invalid_json");
    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, line, len);
    if (err || !doc.is<JsonObject>()) return fail(out, outSize, "invalid_json");
    JsonObjectConst in = doc.as<JsonObjectConst>();

    if (!in["cmd"].isUnbound()) {
      if (!in["screen"].isUnbound() || !isString(in["cmd"])) return fail(out, outSize, "invalid_command");
      const char *cmd = in["cmd"].as<const char *>();
      if (!eq(cmd, "selftest")) return fail(out, outSize, "unknown_command");
      if (!isString(in["part"])) return fail(out, outSize, "invalid_part");
      if (!eq(in["part"].as<const char *>(), "screen")) return fail(out, outSize, "unsupported_part");
      if (!displayReady) return fail(out, outSize, "display_not_ready");
      if (eyes.state == EMERGENCY || buttonHeld) return fail(out, outSize, "emergency_active");

      // Preserva o estado para voltar aos mesmos olhos depois do teste.
      savedMode = eyes.mode == Mode::PATTERN ? savedMode : eyes.mode;
      savedState = eyes.state;
      eyes.mode = Mode::PATTERN;
      ++eyes.revision;
      selftestSince = now;
      lastHost = lastActivity = now;
      hostTimedOut = false;
      pendingSelftest = true;
      snprintf(out, outSize, "{\"ok\":true,\"cmd\":\"selftest\",\"part\":\"screen\"}");
      return true;
    }

    if (in["screen"].isUnbound()) return fail(out, outSize, "missing_screen");
    if (!isString(in["screen"])) return fail(out, outSize, "invalid_screen");
    const char *name = in["screen"].as<const char *>();
    if (!name[0]) return fail(out, outSize, "missing_screen");

    if (eq(name, "ping")) {
      heartbeat(now);
      snprintf(out, outSize,
               "{\"ok\":true,\"screen\":\"ping\",\"fps\":%.1f,\"render_us\":%lu,\"transfer_us\":%lu}",
               (double)fps, (unsigned long)renderUs, (unsigned long)transferUs);
      return false;
    }

    bool known = eq(name, "eyes") || eq(name, "home") || eq(name, "status") ||
                 eq(name, "text") || eq(name, "clear");
    if (!known) return fail(out, outSize, "unknown_screen");
    if (!displayReady) return fail(out, outSize, "display_not_ready");
    if (!in["data"].isUnbound() && !in["data"].is<JsonObjectConst>())
      return fail(out, outSize, "invalid_data");
    JsonObjectConst data = in["data"].as<JsonObjectConst>();

    if (eq(name, "eyes")) {
      static const char *strings[] = {"state", "mood", "anim", "pos"};
      static const char *bools[] = {"blink", "idle", "online"};
      for (auto k : strings)
        if (!data[k].isUnbound() && !isString(data[k])) return fail(out, outSize, "invalid_data");
      for (auto k : bools)
        if (!data[k].isUnbound() && !data[k].is<bool>()) return fail(out, outSize, "invalid_data");

      const char *st = str(data, "state");
      const char *mood = str(data, "mood");
      const char *anim = str(data, "anim");
      const char *pos = str(data, "pos");
      bool hasState = !data["state"].isUnbound();
      bool hasX = !data["x"].isUnbound(), hasY = !data["y"].isUnbound();
      int si = hasState ? findState(st) : -1;
      if (hasState && si < 0) return fail(out, outSize, "invalid_state");

      int moodState = -1;
      bool tiredMood = false;
      if (!data["mood"].isUnbound()) {
        if (eq(mood, "happy")) moodState = HAPPY;
        else if (eq(mood, "tired")) tiredMood = true;
        else if (eq(mood, "angry")) moodState = ERROR;  // Comportamento do firmware anterior
        else if (eq(mood, "default") || eq(mood, "neutral")) moodState = IDLE;
        else {
          moodState = findState(mood);
          if (moodState < 0) return fail(out, outSize, "invalid_mood");
        }
      }
      int animState = -1;
      if (!data["anim"].isUnbound()) {
        if (eq(anim, "laugh")) animState = HAPPY;
        else if (eq(anim, "confused")) animState = THINKING;
        else if (!eq(anim, "blink")) return fail(out, outSize, "invalid_anim");
      }

      float px = 0, py = 0;
      bool hasPos = !data["pos"].isUnbound();
      if (hasPos) {
        static const char *dirs[] = {"C", "N", "NE", "E", "SE", "S", "SW", "W", "NW"};
        static const float dx[] = {0, 0, 24, 28, 24, 0, -24, -28, -24};
        static const float dy[] = {0, -20, -16, 0, 16, 20, 16, 0, -16};
        int d = -1;
        for (int i = 0; i < 9; ++i) if (eq(pos, dirs[i])) d = i;
        if (d < 0) return fail(out, outSize, "invalid_pos");
        px = dx[d] / GAZE_X; py = dy[d] / GAZE_Y;
      }
      if ((hasX && !number(data["x"])) || (hasY && !number(data["y"])))
        return fail(out, outSize, "invalid_look");
      if (hasX) px = data["x"].as<float>();
      else if (hasY && !hasPos) px = 0;
      if (hasY) py = data["y"].as<float>();
      else if (hasX && !hasPos) py = 0;
      if (px < -1 || px > 1 || py < -1 || py > 1) return fail(out, outSize, "invalid_look");

      bool changesView = hasState || !data["mood"].isUnbound() || !data["anim"].isUnbound() ||
                         hasPos || hasX || hasY || !data["idle"].isUnbound() || !data["blink"].isUnbound();
      bool indicatorOnly = !changesView && !data["online"].isUnbound();

      if (buttonHeld) {
        bool overrides = (si >= 0 && si != EMERGENCY) ||
                         (moodState >= 0 && moodState != EMERGENCY) ||
                         (animState >= 0) || eq(anim, "blink") || tiredMood ||
                         hasPos || hasX || hasY ||
                         !data["idle"].isUnbound() || !data["blink"].isUnbound();
        if (overrides) return fail(out, outSize, "emergency_active");
      }

      // Atualiza o estado somente depois de validar todos os campos.
      if (si >= 0) eyes.setState((State)si);
      if (moodState >= 0) eyes.setState((State)moodState);
      if (tiredMood) { eyes.tired = true; }
      if (eq(anim, "blink")) eyes.triggerBlink();
      if (animState >= 0) eyes.setState((State)animState);
      if (!data["blink"].isUnbound()) eyes.autoBlink = data["blink"].as<bool>();
      if (!data["idle"].isUnbound()) {
        eyes.idleGaze = data["idle"].as<bool>();
        if (eyes.idleGaze) eyes.manualGaze = false;
      }
      if (hasX || hasY) {
        if (!hasState) eyes.setState(LOOKING);
        eyes.look(px, py);
      } else if (hasPos) {
        eyes.idleGaze = false;
        eyes.look(px, py);
      }
      if (!data["online"].isUnbound()) eyes.online = data["online"].as<bool>();

      heartbeat(now);
      if (!indicatorOnly) {
        eyes.mode = Mode::EYES;
        lastActivity = now;
        if (eyes.state == SLEEP) {
          if (!trackingSleep) { trackingSleep = true; sleepSince = now; }
        } else trackingSleep = false;
        ++eyes.revision;
      }
      return ok(out, outSize, name);
    }

    static const char *textKeys[] = {"title", "subtitle", "text", "texto", "detail"};
    for (auto k : textKeys)
      if (!data[k].isUnbound() && !isString(data[k])) return fail(out, outSize, "invalid_data");
    if (buttonHeld) return fail(out, outSize, "emergency_active");

    eyes.title[0] = eyes.text[0] = 0;
    if (eyes.state == EMERGENCY || eyes.state == SLEEP) eyes.setState(IDLE);
    trackingSleep = false;
    if (eq(name, "clear")) {
      eyes.mode = Mode::TEXT;
    } else {
      const char *body = first(data, "text", "texto");
      if (eq(name, "home")) {
        asciiText(data["title"].isUnbound() ? "Orbe-OS" : str(data, "title"), eyes.title, sizeof(eyes.title));
        if (!*body) body = str(data, "subtitle");
      } else if (eq(name, "status")) {
        asciiText(data["title"].isUnbound() ? "STATUS" : str(data, "title"), eyes.title, sizeof(eyes.title));
        if (!*body) body = str(data, "detail");
      }
      asciiText(body, eyes.text, sizeof(eyes.text));
      eyes.mode = Mode::TEXT;
    }
    ++eyes.revision;
    heartbeat(now);
    lastActivity = now;
    return ok(out, outSize, name);
  }

  void emergency(uint32_t now) {
    buttonHeld = true;
    eyes.setState(EMERGENCY);
    trackingSleep = false;
    lastActivity = now;
  }

  void tap(uint32_t now) {
    lastActivity = now;
    if (eyes.state == EMERGENCY || buttonHeld) return;
    eyes.setState(HAPPY);
    eyes.triggerBlink();
    trackingSleep = false;
    tapActive = true;
    tapSince = now;
    tapRevision = eyes.revision;
  }

  void tick(uint32_t now) {
    if (eyes.mode == Mode::PATTERN && now - selftestSince >= SELFTEST_MS) {
      eyes.mode = savedMode;
      ++eyes.revision;
    }
    if (tapActive) {
      if (eyes.revision != tapRevision) tapActive = false;
      else if (now - tapSince >= TAP_HAPPY_MS) {
        tapActive = false;
        eyes.setState(IDLE);
      }
    }

    if (!hostTimedOut && now - lastHost >= HOST_TIMEOUT_MS) {
      hostTimedOut = true;
      // Emergência e sono permanecem; os demais estados voltam ao repouso.
      if (eyes.state != EMERGENCY && eyes.state != SLEEP) {
        Mode keep = eyes.mode == Mode::PATTERN ? Mode::PATTERN : Mode::EYES;
        eyes.setState(IDLE);
        eyes.mode = keep;
        savedMode = Mode::EYES;
      }
    }

    if (eyes.state == EMERGENCY || buttonHeld) return;

    if (eyes.state != SLEEP) {
      uint32_t idle = now - lastActivity;
      if (idle >= AUTO_SLEEP_MS) {
        eyes.setState(SLEEP);
        trackingSleep = true;
        sleepSince = now;
      } else if (idle >= YAWN_AFTER_MS && eyes.mode == Mode::EYES &&
                 (eyes.state == IDLE || eyes.state == NEUTRAL)) {
        eyes.setState(YAWN);
      }
    } else if (!trackingSleep) {
      trackingSleep = true;
      sleepSince = now;
    }
  }

  int brightnessTarget(uint32_t now) const {
    if (eyes.state == EMERGENCY || eyes.mode == Mode::PATTERN) return BRIGHT_ACTIVE;
    if (eyes.state == SLEEP) {
      if (trackingSleep && now - sleepSince >= DEEP_SLEEP_MS) return BRIGHT_OFF;
      return BRIGHT_SLEEP;
    }
    return BRIGHT_ACTIVE;
  }

  static bool fail(char *out, size_t n, const char *e) {
    snprintf(out, n, "{\"error\":\"%s\"}", e);
    return false;
  }
  static bool ok(char *out, size_t n, const char *name) {
    snprintf(out, n, "{\"ok\":true,\"screen\":\"%s\"}", name);
    return false;
  }

 private:
  Mode savedMode = Mode::EYES;
  State savedState = IDLE;
  bool trackingSleep = false;
  bool tapActive = false;
  uint32_t tapSince = 0, tapRevision = 0;

  void heartbeat(uint32_t now) { lastHost = now; hostTimedOut = false; }
  static bool isString(JsonVariantConst v) {
    if (!v.is<JsonString>()) return false;
    JsonString s = v.as<JsonString>();
    return s.c_str() && strlen(s.c_str()) == s.size();
  }
  static bool number(JsonVariantConst v) {
    if (v.is<bool>() || !(v.is<float>() || v.is<double>() || v.is<int>())) return false;
    return isfinite(v.as<float>());
  }
  static const char *str(JsonObjectConst d, const char *k) {
    const char *s = d[k].as<const char *>();
    return s ? s : "";
  }
  static const char *first(JsonObjectConst d, const char *a, const char *b) {
    const char *s = str(d, a);
    return *s ? s : str(d, b);
  }
};

// Monta linhas sem alocação. Ao estourar, descarta até o próximo \n.
struct LineReader {
  char buf[SERIAL_MAX_LINE + 1] = {};
  size_t len = 0;
  bool overflow = false;

  enum Result { NONE, LINE, TOO_LONG };
  Result feed(char c) {
    if (c == '\n') {
      buf[len] = 0;
      return overflow ? TOO_LONG : LINE;
    }
    if (c == '\r') return NONE;
    if (len < SERIAL_MAX_LINE) buf[len++] = c;
    else overflow = true;
    return NONE;
  }
  void reset() { len = 0; overflow = false; }
};

}  // namespace orbe
