/*
 * Orbe-OS · bridge da tela (Waveshare ESP32-S3-Touch-AMOLED-1.75)
 * Japa · 2026-12-23
 *
 * Protocolo serial (115200 baud, uma linha JSON por comando):
 *   {"screen":"home"} / "status" / "text" / "clear"      -> telas originais
 *   {"screen":"eyes","data":{"mood":"happy","anim":"laugh"}}
 *       data (opcional):
 *         mood: default | happy | tired | angry
 *         anim: blink | confused | laugh
 *         pos:  N|NE|E|SE|S|SW|W|NW|default
 *         blink: 1 (liga o auto-blink)
 *         idle: 1 (olhos passeiam pela tela)
 *         look: 1 (curiosidade: olho externo cresce quando olha pro lado)
 *   Resposta: {"ok":true,"screen":"<nome>"}  ou  {"error":"..."}
 *
 * Olhos: biblioteca FluxGarage RoboEyes
 *   Arduino IDE > Sketch > Include Library > Manage Libraries > "FluxGarage RoboEyes"
 *   https://github.com/FluxGarage/RoboEyes
 *   O RoboEyes espera a API do Adafruit_GFX (clearDisplay/display); o
 *   Arduino_GFX do CO5300 nao tem esses metodos, entao o adaptador
 *   RoboEyesAdapter abaixo traduz as chamadas sem mexer na biblioteca.
 */
#include <ArduinoJson.h>
#include <Arduino_GFX_Library.h>
#include "pin_config.h"
#include <Wire.h>
#include <FluxGarage_RoboEyes.h>

Arduino_DataBus *bus = new Arduino_ESP32QSPI(
  LCD_CS, LCD_SCLK, LCD_SDIO0, LCD_SDIO1, LCD_SDIO2, LCD_SDIO3
);
Arduino_CO5300 *gfx = new Arduino_CO5300(
  bus, LCD_RESET, 0, LCD_WIDTH, LCD_HEIGHT, 6, 0, 0, 0
);

// ---------- adaptador Arduino_GFX -> API usada pelo RoboEyes ----------
// O RoboEyes chama setDisplayColors(0, 1): 0 = fundo, 1 = desenho.
// Aqui traduzimos 0 -> preto e qualquer outro valor -> cor dos olhos.
class RoboEyesAdapter {
 public:
  explicit RoboEyesAdapter(Arduino_CO5300 *g) : gfx(g) {}

  void clearDisplay() { gfx->fillScreen(RGB565_BLACK); }
  void display() {}  // CO5300 escreve direto no painel, sem framebuffer

  void fillRoundRect(int16_t x, int16_t y, int16_t w, int16_t h, int16_t r, uint16_t color) {
    if (w <= 0 || h <= 0) return;
    gfx->fillRoundRect(x, y, w, h, r, mapColor(color));
  }
  void fillTriangle(int16_t x0, int16_t y0, int16_t x1, int16_t y1, int16_t x2, int16_t y2, uint16_t color) {
    gfx->fillTriangle(x0, y0, x1, y1, x2, y2, mapColor(color));
  }

 private:
  Arduino_CO5300 *gfx;
  static constexpr uint16_t EYE_COLOR = RGB565_WHITE;  // troque por RGB565_CYAN se quiser
  uint16_t mapColor(uint16_t c) const { return c == 0 ? RGB565_BLACK : EYE_COLOR; }
};

RoboEyesAdapter eyesDisplay(gfx);
RoboEyes<RoboEyesAdapter> eyes(eyesDisplay);

// ---------- configuracao dos olhos para a tela 466x466 ----------
// RoboEyes usa byte (max 255) nas dimensoes dos olhos.
constexpr byte  EYE_W = 130;
constexpr byte  EYE_H = 150;
constexpr byte  EYE_RADIUS = 48;
constexpr int   EYE_SPACE = 56;
constexpr byte  EYE_FPS = 30;  // 466x466 limpa a tela a cada frame; se piscar, baixe para 20

// ---------- estado da tela ----------
enum ScreenId { SCR_NONE, SCR_EYES, SCR_OTHER };
ScreenId currentScreen = SCR_NONE;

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

void setupEyes() {
  eyes.begin(LCD_WIDTH, LCD_HEIGHT, EYE_FPS);
  eyes.setWidth(EYE_W, EYE_W);
  eyes.setHeight(EYE_H, EYE_H);
  eyes.setBorderradius(EYE_RADIUS, EYE_RADIUS);
  eyes.setSpacebetween(EYE_SPACE);
  eyes.setDisplayColors(0, 1);
  eyes.setMood(DEFAULT);
  eyes.setCuriosity(false);        // zera o look entre sessoes
  eyes.setIdleMode(false);
  eyes.setAutoblinker(true, 3, 3);  // pisca a cada 3 a 6 s

  // Reset de estado: a lib guarda one-shots pendentes e flickers ate serem
  // desenhados; se a tela trocar antes do primeiro frame, reaparecem depois.
  eyes.laugh = 0;     eyes.laughToggle = 1;
  eyes.confused = 0;  eyes.confusedToggle = 1;
  eyes.vFlicker = 0;   eyes.hFlicker = 0;

  // Recentraliza os olhos. Nao da para usar setPosition(DEFAULT) aqui:
  // ele calcula com eyeLwidthCurrent (ainda 36 no boot, nao 130), o que
  // jogaria o olho esquerdo para x=192 em vez de 75.
  int cx = (LCD_WIDTH - EYE_W * 2 - EYE_SPACE) / 2;
  int cy = (LCD_HEIGHT - EYE_H) / 2;
  eyes.eyeLx = eyes.eyeLxNext = cx;
  eyes.eyeLy = eyes.eyeLyNext = cy;

  eyes.open();
}

// Aplica os parametros opcionais de {"screen":"eyes","data":{...}}
void applyEyesData(JsonObjectConst data) {
  const char *mood = data["mood"] | "default";
  if (!strcmp(mood, "happy")) eyes.setMood(HAPPY);
  else if (!strcmp(mood, "tired")) eyes.setMood(TIRED);
  else if (!strcmp(mood, "angry")) eyes.setMood(ANGRY);
  else eyes.setMood(DEFAULT);

  const char *anim = data["anim"] | "";
  if (!strcmp(anim, "blink")) eyes.blink();
  else if (!strcmp(anim, "confused")) eyes.anim_confused();
  else if (!strcmp(anim, "laugh")) eyes.anim_laugh();

  const char *pos = data["pos"] | "";
  if (pos[0]) {
    if (!strcmp(pos, "N")) eyes.setPosition(N);
    else if (!strcmp(pos, "NE")) eyes.setPosition(NE);
    else if (!strcmp(pos, "E")) eyes.setPosition(E);
    else if (!strcmp(pos, "SE")) eyes.setPosition(SE);
    else if (!strcmp(pos, "S")) eyes.setPosition(S);
    else if (!strcmp(pos, "SW")) eyes.setPosition(SW);
    else if (!strcmp(pos, "W")) eyes.setPosition(W);
    else if (!strcmp(pos, "NW")) eyes.setPosition(NW);
    else eyes.setPosition(DEFAULT);
  }

  if (data.containsKey("blink")) eyes.setAutoblinker(data["blink"] | true, 3, 3);
  if (data.containsKey("idle")) eyes.setIdleMode(data["idle"] | false, 2, 3);
  if (data.containsKey("look")) eyes.setCuriosity(data["look"] | false);
  eyes.open();
}

void setup() {
  Serial.begin(115200);
  Wire.begin(IIC_SDA, IIC_SCL);
  if (!gfx->begin()) { errorReply("display_init_failed"); return; }
  gfx->fillScreen(RGB565_BLACK);
  gfx->setBrightness(128);
  setupEyes();
  currentScreen = SCR_EYES;  // tela inicial: olhos
}

// ---------- leitura nao bloqueante da serial ----------
String serialLine;

void handleLine(const String &line) {
  if (!line.length()) return;
  StaticJsonDocument<2048> in;
  if (deserializeJson(in, line)) { errorReply("invalid_json"); return; }

  const char *name = in["screen"] | "";
  if (!name[0]) { errorReply("missing_screen"); return; }
  bool known = !strcmp(name, "home") || !strcmp(name, "status") ||
               !strcmp(name, "text") || !strcmp(name, "clear") ||
               !strcmp(name, "eyes");
  if (!known) { errorReply("unknown_screen"); return; }
  if (!gfx) { errorReply("display_not_initialized"); return; }

  if (!strcmp(name, "eyes")) {
    if (currentScreen != SCR_EYES) {
      setupEyes();
      currentScreen = SCR_EYES;
    }
    applyEyesData(in["data"].as<JsonObjectConst>());
    okReply(name);
    return;
  }

  // Telas fixas: para os olhos e redesenha o conteudo.
  currentScreen = SCR_OTHER;
  gfx->fillScreen(RGB565_BLACK);
  if (!strcmp(name, "text")) {
    const char *text = in["data"]["text"] | "";
    gfx->setCursor(24, 220);
    gfx->setTextColor(RGB565_WHITE);
    gfx->setTextSize(2);
    gfx->print(text);
  }
  okReply(name);
}

// Monta a linha em paralelo a animacao; nunca espera pelo '\n'.
void pollSerial() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\n') {
      handleLine(serialLine);
      serialLine = "";
    } else if (c != '\r' && serialLine.length() < 1024) {
      serialLine += c;
    }
  }
}

void loop() {
  // 1) Olhos animam continuamente enquanto a tela atual for "eyes".
  if (currentScreen == SCR_EYES) eyes.update();

  // 2) Comandos da serial entram linha a linha, sem bloquear a animacao.
  pollSerial();
}
