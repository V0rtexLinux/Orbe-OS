#pragma once
// Orbe -> orbe-bridge: conexão de saída WSS com TLS verificado e token de pareamento.
// Substitui a conexão direta device -> xAI do voice_buddy do deskbot.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include <DNSServer.h>
#include <WebServer.h>
#include <Preferences.h>
#include <atomic>
#include "config.h"
#include "link_config.h"
#include "audio.h"
#include "certs.h"
#include "ws.h"
#include "servo.h"
#include "assembly.h"

namespace linknet {

enum CommandType : uint8_t { C_HOLD, C_TAP, C_END, C_STOP, C_PORTAL, C_SERVO, C_EMERGENCY };
enum EventType : uint8_t { E_FACE, E_STATUS, E_PLAY_START, E_CANCEL, E_PORTAL, E_OFFLINE, E_ONLINE };

struct Command {
  CommandType type;
  int ch;
  int deg;
  int act;
  int id;
};
struct Event {
  EventType type;
  char text[128];
};

static QueueHandle_t commands = nullptr, events = nullptr;
static std::atomic<bool> connected{false};
static std::atomic<bool> recording{false};
static std::atomic<bool> emergency{false};
static std::atomic<bool> otaBusy{false};
static std::atomic<bool> started{false};

struct Network { char ssid[33]; char pass[65]; };
struct Networks { uint32_t count; Network n[orbe::WIFI_MAX_NETWORKS]; };
static Networks networks{};
static SemaphoreHandle_t netMutex = nullptr;
static std::atomic<bool> reconnectWifi{false};
static char portalPass[65] = "";
static char bridgeHost[128] = "";
static std::atomic<bool> bridgeChanged{false};
static bool playEnded = false;
static uint32_t connectingSince = 0, lastPing = 0;
#define ORBE_TALK_MIN_RMS 700
static uint16_t bridgePort = BRIDGE_PORT_S;

inline void emit(EventType t, const char *text = "") {
  if (!events) return;
  Event e{};
  e.type = t;
  strlcpy(e.text, text ? text : "", sizeof(e.text));
  if (xQueueSend(events, &e, 0) != pdTRUE) {
    Event discarded;
    xQueueReceive(events, &discarded, 0);
    xQueueSend(events, &e, 0);
  }
}
inline bool command(CommandType t, int ch = 0, int deg = 0, int act = 0, int id = 0) {
  if (!commands) return false;
  Command c{t, ch, deg, act, id};
  return xQueueSend(commands, &c, 0) == pdTRUE;
}

inline bool validPassword(const char *p) {
  size_t n = strlen(p);
  if (n == 0) return true;                  // Rede aberta
  if (n >= 8 && n <= 63) return true;
  if (n == 64) {
    for (size_t i = 0; i < n; ++i) if (!isxdigit((unsigned char)p[i])) return false;
    return true;
  }
  return false;
}
inline bool validHost(const char *h) {
  size_t n = strlen(h);
  if (!n || n >= sizeof(bridgeHost)) return false;
  for (size_t i = 0; i < n; ++i) {
    char c = h[i];
    if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
          (c >= '0' && c <= '9') || c == '-' || c == '.')) return false;
  }
  return true;
}

struct Lock {
  Lock() { if (netMutex) xSemaphoreTakeRecursive(netMutex, portMAX_DELAY); }
  ~Lock() { if (netMutex) xSemaphoreGiveRecursive(netMutex); }
};

static bool persist() {
  Preferences prefs;
  if (!prefs.begin("orbe-link", false)) return false;
  bool ok = prefs.putBytes("wifi", &networks, sizeof(networks)) == sizeof(networks);
  prefs.end();
  return ok;
}

// Adiciona ou atualiza uma rede. Se estiver cheio, remove a mais antiga.
inline const char *saveWifi(const char *ssid, const char *pass) {
  size_t n = strlen(ssid);
  if (!n || n > 32) return "invalid_ssid";
  if (!validPassword(pass)) return "invalid_wifi_password";
  if (!netMutex) return "link_unavailable";
  Lock lock;
  int idx = -1;
  for (uint32_t i = 0; i < networks.count; ++i)
    if (!strcmp(networks.n[i].ssid, ssid)) idx = (int)i;
  if (idx < 0) {
    if (networks.count == orbe::WIFI_MAX_NETWORKS) {
      memmove(&networks.n[0], &networks.n[1], sizeof(Network) * (orbe::WIFI_MAX_NETWORKS - 1));
      --networks.count;
    }
    idx = (int)networks.count++;
  }
  memset(&networks.n[idx], 0, sizeof(Network));
  strlcpy(networks.n[idx].ssid, ssid, sizeof(networks.n[idx].ssid));
  strlcpy(networks.n[idx].pass, pass, sizeof(networks.n[idx].pass));
  if (!persist()) return "storage_failed";
  reconnectWifi = WiFi.status() != WL_CONNECTED;
  return nullptr;
}
inline const char *forgetWifi(const char *ssid) {
  if (!netMutex) return "link_unavailable";
  Lock lock;
  for (uint32_t i = 0; i < networks.count; ++i) {
    if (!strcmp(networks.n[i].ssid, ssid)) {
      memmove(&networks.n[i], &networks.n[i + 1], sizeof(Network) * (networks.count - i - 1));
      --networks.count;
      memset(&networks.n[networks.count], 0, sizeof(Network));
      return persist() ? nullptr : "storage_failed";
    }
  }
  return "wifi_not_found";
}
inline void listWifi(JsonArray a) {
  Lock lock;
  for (uint32_t i = 0; i < networks.count; ++i) a.add(networks.n[i].ssid);  // Nunca retorna senhas
}
inline const char *saveBridge(const char *host) {
  if (!validHost(host)) return "invalid_bridge_host";
  if (!netMutex) return "link_unavailable";
  Lock lock;
  Preferences prefs;
  if (!prefs.begin("orbe-link", false)) return "storage_failed";
  size_t n = prefs.putString("host", host);
  prefs.end();
  if (!n) return "storage_failed";
  strlcpy(bridgeHost, host, sizeof(bridgeHost));
  bridgeChanged = true;
  return nullptr;
}
static WsClient ws;
static DNSServer dns;
static WebServer portal(80);
static bool portalActive = false, portalInit = false;
static uint32_t portalSince = 0;
static const uint32_t PORTAL_MS = 300000;

static String htmlEscape(const String &s) {
  String o;
  for (size_t i = 0; i < s.length(); ++i) {
    char c = s[i];
    switch (c) {
      case '&': o += "&amp;"; break;
      case '<': o += "&lt;"; break;
      case '>': o += "&gt;"; break;
      case '"': o += "&quot;"; break;
      case '\'': o += "&#39;"; break;
      default: o += c;
    }
  }
  return o;
}

static void portalPage() {
  String h = "<!doctype html><html lang='pt-BR'><meta charset='utf-8'>"
             "<meta name='viewport' content='width=device-width,initial-scale=1'>"
             "<title>Orbe - Wi-Fi</title><body style='font-family:sans-serif;max-width:28em;margin:2em auto'>"
             "<h1>Orbe: redes Wi-Fi</h1><ul>";
  {
    Lock lock;
    for (uint32_t i = 0; i < networks.count; ++i) {
      h += "<li>" + htmlEscape(String(networks.n[i].ssid)) + "</li>";
    }
  }
  h += "</ul><form method='post' action='/save'>"
       "<p>Nome da rede (2,4 GHz)<br><input name='ssid' maxlength='32' required></p>"
       "<p>Senha<br><input name='password' type='password' maxlength='64'></p>"
       "<p>Servidor da bridge (opcional)<br><input name='host' maxlength='127' placeholder='orbe.seu-dominio.com'></p>"
       "<button type='submit'>Salvar</button></form>"
       "<form method='post' action='/forget'><p>Esquecer uma rede<br><input name='ssid' maxlength='32' required></p>"
       "<button type='submit'>Esquecer</button></form>"
       "<form method='post' action='/close'><button type='submit'>Fechar configuração</button></form></body></html>";
  portal.send(200, "text/html; charset=utf-8", h);
}

static void closePortal() {
  if (!portalActive) return;
  dns.stop();
  portal.stop();
  portalActive = false;
  WiFi.softAPdisconnect(true);
  WiFi.mode(WIFI_STA);
  emit(E_PORTAL, "");
}

static void openPortal() {
  if (portalActive) { portalSince = millis(); return; }
  if (!portalInit) {
    portal.on("/", HTTP_GET, portalPage);
    portal.on("/save", HTTP_POST, []() {
      String ssid = portal.arg("ssid"), pass = portal.arg("password"), host = portal.arg("host");
      host.trim();
      if (host.length() && !validHost(host.c_str())) {
        portal.send(400, "text/plain; charset=utf-8", "Servidor inválido. Use somente o nome, sem https://.");
        return;
      }
      const char *err = saveWifi(ssid.c_str(), pass.c_str());
      if (!err && host.length()) err = saveBridge(host.c_str());
      if (err) { portal.send(400, "text/plain; charset=utf-8", err); return; }
      portal.send(200, "text/html; charset=utf-8", "Rede salva. O Orbe vai tentar conectar. <a href='/'>Voltar</a>");
    });
    portal.on("/forget", HTTP_POST, []() {
      const char *err = forgetWifi(portal.arg("ssid").c_str());
      portal.send(err ? 400 : 200, "text/plain; charset=utf-8", err ? err : "Rede removida.");
    });
    portal.on("/close", HTTP_POST, []() {
      portal.send(200, "text/plain; charset=utf-8", "Configuracao encerrada.");
      portalSince = millis() - PORTAL_MS;
    });
    portal.onNotFound([]() {
      portal.sendHeader("Location", "http://192.168.4.1/", true);
      portal.send(302, "text/plain", "");
    });
    portalInit = true;
  }
  WiFi.mode(WIFI_AP_STA);
  if (strlen(WIFI_SETUP_PASSWORD_S) >= 8) strlcpy(portalPass, WIFI_SETUP_PASSWORD_S, sizeof(portalPass));
  else snprintf(portalPass, sizeof(portalPass), "%08lx%04lx", (unsigned long)esp_random(), (unsigned long)(esp_random() & 0xffff));
  if (!WiFi.softAP("Orbe-Setup", portalPass)) {
    emit(E_STATUS, "Falha ao abrir configuracao Wi-Fi");
    return;
  }
  dns.start(53, "*", WiFi.softAPIP());
  portal.begin();
  portalActive = true;
  portalSince = millis();
  char msg[128];
  snprintf(msg, sizeof(msg), "Orbe-Setup senha: %s", portalPass);
  emit(E_PORTAL, msg);
}

// Estado da sessão, usado somente pela tarefa de rede.
static bool playActive = false;
static int playId = 0;
static bool discardPlay = false;
static bool tapRecording = false, heardSpeech = false;
static uint32_t recordStart = 0, lastSpeech = 0, lastRx = 0;
static uint8_t *message = nullptr;
static const size_t MSG_CAP = 4096;
static size_t msgLen = 0;
static uint8_t msgOp = 0;

// Pré-gravação local: nunca é enviada antes de o usuário tocar na tela.
static const size_t PRE_BYTES = 16000 * 2 / 2;   // 500 ms
static uint8_t *pre = nullptr;
static size_t preLen = 0;

static bool sendJson(JsonDocument &d) {
  if (!connected.load() || !ws.open) return false;
  char b[384];
  size_t n = serializeJson(d, b, sizeof(b));
  if (!n || n >= sizeof(b)) return false;
  return ws.sendText(b, n);
}
static bool sendType(const char *type) {
  JsonDocument d;
  d["type"] = type;
  return sendJson(d);
}

static void stopPlayback() {
  if (playActive) discardPlay = true;
  playActive = false;
  playEnded = false;
  audio::flushPlay = true;
}

static void disconnectBridge() {
  bool was = connected.exchange(false);
  recording = false;
  if (audio::ok) {
    audio::uplinkEnabled = false;
    audio::flushPlay = true;
  }
  ws.c.stop();
  ws.open = false;
  playActive = false;
  discardPlay = false;
  msgLen = 0; msgOp = 0; preLen = 0;
  if (was) emit(E_OFFLINE);
  connected = false;
}

static void connectWifi() {
  Networks copy{};
  { Lock lock; copy = networks; }
  if (!copy.count) return;
  WiFi.mode(portalActive ? WIFI_AP_STA : WIFI_STA);
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(true);
  int16_t found = WiFi.scanNetworks(false, true);
  bool tried[orbe::WIFI_MAX_NETWORKS] = {};
  // Tenta primeiro as redes salvas com sinal mais forte.
  for (;;) {
    int best = -1;
    int bestRssi = -10000;
    for (uint32_t i = 0; i < copy.count; ++i) {
      if (tried[i]) continue;
      for (int j = 0; j < found; ++j) {
        if (WiFi.SSID(j) == copy.n[i].ssid && WiFi.RSSI(j) > bestRssi) {
          best = (int)i; bestRssi = WiFi.RSSI(j);
        }
      }
    }
    if (best < 0) break;
    tried[best] = true;
    WiFi.begin(copy.n[best].ssid, copy.n[best].pass);
    uint32_t t = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - t < orbe::WIFI_ATTEMPT_MS) {
      if (portalActive) { dns.processNextRequest(); portal.handleClient(); }
      if (otaBusy.load()) break;
      delay(20);
    }
    if (WiFi.status() == WL_CONNECTED) break;
  }
  WiFi.scanDelete();
  // Redes ocultas: tenta diretamente as que não apareceram na busca.
  for (uint32_t i = 0; i < copy.count && WiFi.status() != WL_CONNECTED; ++i) {
    if (tried[i] || portalActive || otaBusy.load()) continue;
    WiFi.begin(copy.n[i].ssid, copy.n[i].pass);
    uint32_t t = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - t < orbe::WIFI_ATTEMPT_MS) delay(20);
  }
  memset(&copy, 0, sizeof(copy));
}

static void finishRecording(bool cancel) {
  if (!recording.load()) return;
  recording = false;
  tapRecording = false;
  cancel = cancel || !heardSpeech || emergency.load();
  preLen = 0;
  sendType(cancel ? "listen.cancel" : "listen.end");
  if (cancel) emit(E_CANCEL);
  else emit(E_FACE, "thinking");
}

static void startRecording(bool tap) {
  if (!connected.load() || !audio::ok || emergency.load() || otaBusy.load()) {
    emit(E_CANCEL);
    return;
  }
  if (recording.load()) return;
  audio::flushPlay = true;
  if (playActive) discardPlay = true;
  playActive = false;
  if (!sendType("listen.start")) { disconnectBridge(); return; }
  recording = true;
  tapRecording = tap;
  heardSpeech = false;
  recordStart = lastSpeech = millis();
  emit(E_FACE, "listening");
  // Inclui até 200 ms anteriores ao reconhecimento do toque longo.
  if (pre && preLen) {
    size_t n = preLen > 6400 ? 6400 : preLen;
    n &= ~(size_t)1;
    if (!ws.sendBinary(pre + preLen - n, n)) { disconnectBridge(); return; }
  }
  preLen = 0;
}

static float chunkRms(const uint8_t *b, size_t n) {
  if (n < 2) return 0;
  uint64_t sum = 0;
  for (size_t i = 0; i + 1 < n; i += 2) {
    int16_t v = (int16_t)((uint16_t)b[i] | ((uint16_t)b[i + 1] << 8));
    sum += (uint32_t)((int32_t)v * (int32_t)v);
  }
  return sqrtf((float)sum / (float)(n / 2));
}

static uint8_t uplink[2048];

static bool pumpMic() {
  if (!audio::ok) return true;
  uint32_t now = millis();
  int rounds = 0;
  while (rounds++ < 4) {
    size_t used = audio::up.used();
    size_t threshold = recording.load() ? sizeof(uplink) : 512;
    if (used < threshold) break;
    size_t n = used >= sizeof(uplink) ? sizeof(uplink) : (used & ~(size_t)1);
    if (!recording.load() && n > 512) n = 512;
    n = audio::up.read(uplink, n);
    if (!n) break;
    float level = chunkRms(uplink, n);
    float thresholdLevel = fmaxf((float)ORBE_TALK_MIN_RMS, audio::floorRms * 3.0f);
    bool voice = level >= thresholdLevel && !emergency.load();
    if (recording.load()) {
      if (voice) { heardSpeech = true; lastSpeech = now; }
      if (!ws.sendBinary(uplink, n)) return false;
    } else if (pre) {
      if (n >= PRE_BYTES) {
        memcpy(pre, uplink + n - PRE_BYTES, PRE_BYTES);
        preLen = PRE_BYTES;
      } else {
        if (preLen + n > PRE_BYTES) {
          size_t drop = (preLen + n - PRE_BYTES + 1) & ~(size_t)1;
          if (drop > preLen) drop = preLen;
          memmove(pre, pre + drop, preLen - drop);
          preLen -= drop;
        }
        memcpy(pre + preLen, uplink, n);
        preLen += n;
      }
    }
  }
  if (recording.load()) {
    if (emergency.load()) finishRecording(true);
    else if (now - recordStart >= orbe::RECORD_MAX_MS) finishRecording(false);
    else if (tapRecording && heardSpeech && now - lastSpeech >= orbe::TAP_SILENCE_MS) finishRecording(false);
    else if (tapRecording && !heardSpeech && now - recordStart >= orbe::TAP_NO_SPEECH_MS) finishRecording(true);
  }
  return connected.load();
}

static void handleMessage(size_t len) {
  JsonDocument d;
  if (deserializeJson(d, (const char *)message, len)) return;
  const char *type = d["type"] | "";
  if (!strcmp(type, "welcome")) {
    connected = true;
    if (audio::ok) {
      audio::up.skip(audio::up.used());
      audio::uplinkEnabled = !emergency.load();
    }
    emit(E_ONLINE);
    if (emergency.load()) {
      JsonDocument e; e["type"] = "emergency"; e["active"] = true; sendJson(e);
    }
    return;
  }
  if (!connected.load()) return;

  if (!strcmp(type, "ping")) { sendType("pong"); return; }
  if (!strcmp(type, "stop")) {
    playActive = false;
    discardPlay = true;
    audio::flushPlay = true;
    emit(E_CANCEL);
    return;
  }
  if (emergency.load()) {
    if (!strcmp(type, "play.start")) discardPlay = true;
    return;
  }
  if (!strcmp(type, "face")) {
    if (!recording.load()) emit(E_FACE, d["state"] | "idle");
  } else if (!strcmp(type, "status")) {
    emit(E_STATUS, d["text"] | "");
  } else if (!strcmp(type, "play.start")) {
    if (recording.load()) { discardPlay = true; return; }
    playId = d["id"] | 0;
    playEnded = false;
    playActive = true;
    discardPlay = false;
    audio::drainAll = false;
    audio::respStart = true;
    audio::rsPlayedMs = 0;
    char state[128];
    strlcpy(state, d["face"] | "speaking", sizeof(state));
    emit(E_PLAY_START, state);
  } else if (!strcmp(type, "play.end")) {
    if (playActive && (int)(d["id"] | 0) == playId) {
      audio::drainAll = true;
      playEnded = true;
    }
    discardPlay = false;
  } else if (!strcmp(type, "assembly_mode")) {
    if (d["enabled"].is<bool>()) assembly::setMode(d["enabled"].as<bool>());
    if (d["wiring"].is<bool>()) assembly::setWiring(d["wiring"].as<bool>());
  } else if (!strcmp(type, "servo")) {
    int id = d["id"] | 0;
    int ch = d["channel"] | -1;
    const char *action = d["action"] | "wiggle";
    float deg = d["angle_deg"] | 0.0f;
    const char *err = nullptr;
    servo::Act a = servo::A_WIGGLE;
    if (!strcmp(action, "center")) a = servo::A_CENTER;
    else if (!strcmp(action, "angle")) a = servo::A_ANGLE;
    else if (strcmp(action, "wiggle")) err = "invalid_action";
    if (!isfinite(deg)) err = "invalid_angle";
    if (!err) {
      deg = fmaxf(-30.0f, fminf(30.0f, deg));
      err = servo::request(ch, a, (int)lroundf(deg));
    }
    JsonDocument r;
    r["type"] = "servo.result"; r["id"] = id; r["ok"] = err == nullptr;
    if (err) r["error"] = err;
    sendJson(r);
  }
}

static bool pollFrame() {
  if (ws.c.available() < 2) return ws.c.connected();
  uint8_t h[2];
  if (!ws.readExact(h, 2)) return false;
  lastRx = millis();
  bool fin = (h[0] & 0x80) != 0;
  uint8_t op = h[0] & 0x0f;
  uint64_t len = h[1] & 0x7f;
  if (h[0] & 0x70 || h[1] & 0x80) return false;
  if (len == 126) {
    uint8_t e[2]; if (!ws.readExact(e, 2)) return false;
    len = ((uint64_t)e[0] << 8) | e[1];
  } else if (len == 127) {
    uint8_t e[8]; if (!ws.readExact(e, 8)) return false;
    len = 0;
    for (int i = 0; i < 8; ++i) len = (len << 8) | e[i];
  }
  if (op >= 8) {
    if (len > 125) return false;
    uint8_t cb[125];
    if (len && !ws.readExact(cb, (size_t)len)) return false;
    if (op == 9) return ws.sendFrame(0xA, cb, (size_t)len);
    if (op == 8) return false;
    return true;
  }
  if (op != 0) {
    if (op != 1 && op != 2) return false;
    msgOp = op; msgLen = 0;
  }
  if (msgOp == 1) {
    if (len > MSG_CAP - 1 || msgLen + len > MSG_CAP - 1) return false;
    if (len && !ws.readExact(message + msgLen, (size_t)len)) return false;
    msgLen += (size_t)len;
    if (fin) {
      message[msgLen] = 0;
      handleMessage(msgLen);
      msgLen = 0; msgOp = 0;
    }
    return true;
  }
  if (msgOp == 2) {
    static uint8_t tmp[2048];
    while (len) {
      size_t n = len > sizeof(tmp) ? sizeof(tmp) : (size_t)len;
      if (!ws.readExact(tmp, n)) return false;
      len -= n;
      if (playActive && !discardPlay && !emergency.load() && audio::ok) {
        if (audio::play.space() < n) return false;
        audio::play.write(tmp, n);
      }
    }
    if (fin) msgOp = 0;
    return true;
  }
  return false;
}

static void handleCommand(const Command &c) {
  switch (c.type) {
    case C_HOLD:
    case C_TAP:
      startRecording(c.type == C_TAP);
      break;
    case C_END:
      if (recording.load()) {
        // Envia o restante do áudio capturado antes de encerrar.
        if (audio::ok) {
          size_t n;
          int guard = 0;
          while ((n = audio::up.used() & ~(size_t)1) > 0 && guard++ < 16) {
            if (n > sizeof(uplink)) n = sizeof(uplink);
            n = audio::up.read(uplink, n);
            if (chunkRms(uplink, n) >= ORBE_TALK_MIN_RMS) heardSpeech = true;
            if (!ws.sendBinary(uplink, n)) break;
          }
        }
        finishRecording(false);
      }
      break;
    case C_STOP:
      if (recording.load()) finishRecording(true);
      stopPlayback();
      if (connected.load()) sendType("stop");
      emit(E_CANCEL);
      break;
    case C_PORTAL:
      openPortal();
      break;
    case C_SERVO:
      break;
    case C_EMERGENCY:
      break;
  }
}

static void task(void *) {
  message = (uint8_t *)heap_caps_malloc(MSG_CAP, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  pre = (uint8_t *)heap_caps_malloc(PRE_BYTES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  if (!message) { vTaskDelete(nullptr); return; }
  uint32_t backoff = orbe::BRIDGE_BACKOFF_MIN_MS;
  uint32_t nextTry = 0, nextWifi = 0;
  bool wifiTried = false, bridgeTried = false;
  bool lastEmergency = emergency.load();
  bool offlineWifi = true, autoPortal = false;
  uint32_t offlineSince = millis();
  { Lock lock; if (!networks.count) openPortal(); }
  for (;;) {
    Command c;
    while (xQueueReceive(commands, &c, 0) == pdTRUE) handleCommand(c);

    if (portalActive) {
      dns.processNextRequest();
      portal.handleClient();
      if (millis() - portalSince >= PORTAL_MS) closePortal();
    }
    bool em = emergency.load();
    if (em != lastEmergency) {
      lastEmergency = em;
      if (em) {
        if (recording.load()) finishRecording(true);
        stopPlayback();
      }
      if (audio::ok) audio::uplinkEnabled = connected.load() && !em;
      preLen = 0;
      if (connected.load()) {
        JsonDocument d; d["type"] = "emergency"; d["active"] = em; sendJson(d);
      }
    }

    if (otaBusy.load()) {
      if (ws.open || connected.load()) disconnectBridge();
      delay(20);
      continue;
    }
    if (bridgeChanged.exchange(false)) {
      disconnectBridge();
      bridgeTried = false;
      backoff = orbe::BRIDGE_BACKOFF_MIN_MS;
    }
    if (WiFi.status() != WL_CONNECTED) {
      if (!offlineWifi) { offlineWifi = true; offlineSince = millis(); autoPortal = false; }
      if (!autoPortal && !portalActive && millis() - offlineSince >= 60000) {
        autoPortal = true;
        openPortal();
      }
      if (ws.open || connected.load()) disconnectBridge();
      if (!wifiTried || reconnectWifi.exchange(false) || (int32_t)(millis() - nextWifi) >= 0) {
        wifiTried = true;
        connectWifi();
        nextWifi = millis() + orbe::WIFI_RETRY_MS;
      }
      delay(20);
      continue;
    }
    offlineWifi = false;
    reconnectWifi = false;

    if (!ws.open) {
      connected = false;
      if (!bridgeTried || (int32_t)(millis() - nextTry) >= 0) {
        bridgeTried = true;
        char host[128];
        { Lock lock; strlcpy(host, bridgeHost, sizeof(host)); }
        bool ok = validHost(host) &&
                  ws.connect(host, bridgePort, "/device", DEVICE_TOKEN_S, BRIDGE_ROOT_CA, DEVICE_ID_S);
        if (ok) {
          msgLen = 0; msgOp = 0; playActive = false; discardPlay = false; playEnded = false;
          lastRx = millis();
          JsonDocument h;
          h["type"] = "hello";
          h["device_id"] = DEVICE_ID_S;
          h["firmware"] = "orbe-1";
          h["servos"] = (bool)ORBE_ENABLE_SERVOS;
          h["assembly"] = assembly::enabled();
          char b[192];
          size_t n = serializeJson(h, b, sizeof(b));
          ok = ws.sendText(b, n);
        }
        if (ok) {
          // Tempo exponencial também vale se a bridge aceitar e fechar logo em seguida.
          connectingSince = millis();
        } else {
          disconnectBridge();
          nextTry = millis() + backoff;
          backoff = min<uint32_t>(backoff * 2, orbe::BRIDGE_BACKOFF_MAX_MS);
        }
      }
      delay(10);
      continue;
    }

    bool fail = false;
    int guard = 0;
    while (ws.c.available() >= 2 && guard++ < 12) {
      if (!pollFrame()) { fail = true; break; }
    }
    if (!fail && connected.load()) {
      if (millis() - connectingSince > 10000) backoff = orbe::BRIDGE_BACKOFF_MIN_MS;
      fail = !pumpMic();
      if (playActive && playEnded && (!audio::ok || (audio::play.used() == 0 && !audio::playing))) {
        JsonDocument d; d["type"] = "played"; d["id"] = playId;
        if (!sendJson(d)) fail = true;
        playActive = false;
        playEnded = false;
      }
    } else if (!connected.load() && millis() - connectingSince > 8000) fail = true;

    uint32_t now = millis();
    if (!fail && connected.load()) {
      char body[640];
      int sent = 0;
      while (sent++ < 3 && assembly::takeOutgoing(body, sizeof(body))) {
        if (!ws.sendText(body, strlen(body))) { fail = true; break; }
      }
      if (assembly::takeModeNotify()) {
        JsonDocument md;
        md["type"] = "assembly_mode";
        md["enabled"] = assembly::enabled();
        md["wiring"] = assembly::wiringEnabled();
        if (!sendJson(md)) fail = true;
      }
    }
    if (!fail && connected.load() && now - lastPing > 15000) {
      lastPing = now;
      fail = !sendType("ping");
    }
    if (!fail && now - lastRx > 45000) fail = true;
    if (!ws.c.connected()) fail = true;
    if (fail) {
      disconnectBridge();
      playEnded = false;
      nextTry = millis() + backoff;
      backoff = min<uint32_t>(backoff * 2, orbe::BRIDGE_BACKOFF_MAX_MS);
      bridgeTried = true;
    }
    delay(2);
  }
}

inline void begin(bool allowTask) {
  netMutex = xSemaphoreCreateRecursiveMutex();
  commands = xQueueCreate(12, sizeof(Command));
  events = xQueueCreate(16, sizeof(Event));
  if (!netMutex || !commands || !events) return;

  pinMode(orbe::PIN_AUDIO_PA, OUTPUT);
  digitalWrite(orbe::PIN_AUDIO_PA, LOW);

  Preferences prefs;
  if (prefs.begin("orbe-link", false)) {
    if (prefs.getBytesLength("wifi") == sizeof(networks))
      prefs.getBytes("wifi", &networks, sizeof(networks));
    if (networks.count > orbe::WIFI_MAX_NETWORKS) memset(&networks, 0, sizeof(networks));
    String savedHost = prefs.getString("host", "");
    strlcpy(bridgeHost, savedHost.length() ? savedHost.c_str() : BRIDGE_HOST_S, sizeof(bridgeHost));
    // A rede inicial de secrets.h é importada somente uma vez ou quando muda.
    if (WIFI_SSID_S[0]) {
      String seeded = String(WIFI_SSID_S) + "\n" + String(WIFI_PASS_S);
      uint32_t hash = 2166136261u;
      for (size_t i = 0; i < seeded.length(); ++i) hash = (hash ^ (uint8_t)seeded[i]) * 16777619u;
      if (prefs.getUInt("seed", 0) != hash || !prefs.isKey("seed")) {
        if (!saveWifi(WIFI_SSID_S, WIFI_PASS_S)) prefs.putUInt("seed", hash);
      }
    }
    prefs.end();
  } else {
    strlcpy(bridgeHost, BRIDGE_HOST_S, sizeof(bridgeHost));
  }
  if (!allowTask || !linkcfg::configured()) return;

  WiFi.persistent(false);
  if (audio::begin()) {
    if (xTaskCreatePinnedToCore(audio::task, "audio", 8192, nullptr, 6, nullptr, 0) != pdPASS) {
      audio::ok = false;
      digitalWrite(orbe::PIN_AUDIO_PA, LOW);
    }
  } else {
    digitalWrite(orbe::PIN_AUDIO_PA, LOW);
  }
  if (xTaskCreatePinnedToCore(task, "orbe_link", 16384, nullptr, 3, nullptr, 1) == pdPASS)
    started = true;
}

inline bool openSetup() {
  if (started.load()) return command(C_PORTAL);
  return false;
}
}  // namespace linknet
