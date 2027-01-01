// Testes e renderização no computador, usando o mesmo código da placa.
#include <assert.h>
#include <chrono>
#include <stdio.h>
#include <string>
#include <vector>
#include <sys/stat.h>
#include "../protocol.h"
#include "../link_config.h"

using namespace orbe;

static Controller ctl;
static std::string response;
static int checks = 0;
#define CHECK(c) do { ++checks; if (!(c)) { fprintf(stderr, "FALHA %s:%d: %s\nRESPOSTA: %s\n", __FILE__, __LINE__, #c, response.c_str()); exit(1); } } while (0)

static void sendBytes(const std::string &s, uint32_t now = 1000) {
  static LineReader reader;
  for (unsigned char c : s) {
    auto r = reader.feed((char)c);
    if (r == LineReader::NONE) continue;
    char out[192] = {};
    if (r == LineReader::TOO_LONG) Controller::fail(out, sizeof(out), "line_too_long");
    else if (reader.len) ctl.handle(reader.buf, reader.len, now, out, sizeof(out));
    response = out;
    reader.reset();
  }
}
static void send(const std::string &s, uint32_t now = 1000) { sendBytes(s + "\n", now); }
static void reset() { ctl = Controller{}; ctl.begin(1000); }
static void expectOk() { CHECK(response.find("\"ok\":true") != std::string::npos); }
static void expectErr(const char *e) {
  CHECK(response == std::string("{\"error\":\"") + e + "\"}");
}
static void state(const char *s, uint32_t now = 1000) {
  send(std::string("{\"screen\":\"eyes\",\"data\":{\"state\":\"") + s + "\"}}", now);
  expectOk();
}
static void advance(float seconds) {
  int n = (int)lroundf(seconds * 60);
  for (int i = 0; i < n; ++i) ctl.eyes.update(1.0f / 60.0f);
}

static void save(const std::string &dir, const std::string &name, const Canvas &c) {
  std::string path = dir + "/" + name + ".ppm";
  FILE *f = fopen(path.c_str(), "wb");
  CHECK(f != nullptr);
  fprintf(f, "P6\n%d %d\n255\n", W, H);
  for (int i = 0; i < W * H; ++i) {
    uint16_t v = __builtin_bswap16(c.pix[i]);
    unsigned char rgb[3] = {
      (unsigned char)(((v >> 11) & 31) * 255 / 31),
      (unsigned char)(((v >> 5) & 63) * 255 / 63),
      (unsigned char)((v & 31) * 255 / 31)
    };
    fwrite(rgb, 1, 3, f);
  }
  fclose(f);
}

static void tests() {
  reset();
  for (int i = 0; i < STATE_COUNT; ++i) {
    state(PRESETS[i].name);
    CHECK(ctl.eyes.state == i);
    CHECK(response == "{\"ok\":true,\"screen\":\"eyes\"}");
  }
  state("idle");
  send("{\"screen\":\"eyes\",\"data\":{\"online\":false}}");
  expectOk(); CHECK(!ctl.eyes.online); CHECK(ctl.eyes.state == IDLE);
  send("{\"screen\":\"eyes\",\"data\":{\"online\":true}}");
  expectOk(); CHECK(ctl.eyes.online);

  send("{\"screen\":\"eyes\",\"data\":{\"state\":\"looking\",\"x\":-1,\"y\":0.5}}");
  expectOk(); CHECK(ctl.eyes.state == LOOKING);
  float t[PCOUNT]; ctl.eyes.targets(t);
  CHECK(t[GX] == -GAZE_X && fabsf(t[GY] - 0.5f * GAZE_Y) < .001f);
  send("{\"screen\":\"eyes\",\"data\":{\"pos\":\"NW\"}}");
  expectOk(); CHECK(ctl.eyes.manualGaze && ctl.eyes.manualX < 0 && ctl.eyes.manualY < 0);
  send("{\"screen\":\"eyes\",\"data\":{\"mood\":\"tired\"}}");
  expectOk(); CHECK(ctl.eyes.tired);
  send("{\"screen\":\"eyes\",\"data\":{\"mood\":\"default\"}}");
  expectOk(); CHECK(ctl.eyes.state == IDLE && !ctl.eyes.tired);
  send("{\"screen\":\"eyes\",\"data\":{\"anim\":\"confused\"}}");
  expectOk(); CHECK(ctl.eyes.state == THINKING);
  send("{\"screen\":\"eyes\",\"data\":{\"blink\":false,\"idle\":false}}");
  expectOk(); CHECK(!ctl.eyes.autoBlink && !ctl.eyes.idleGaze);

  const char *screens[] = {"home", "status", "text", "clear"};
  for (auto s : screens) {
    send(std::string("{\"screen\":\"") + s + "\",\"data\":{\"texto\":\"Ligação\"}}");
    expectOk(); CHECK(ctl.eyes.mode == Mode::TEXT);
    if (strcmp(s, "clear")) CHECK(!strcmp(ctl.eyes.text, "Ligacao"));
  }
  send("{\"screen\":\"ping\"}"); expectOk();

  // Toda entrada inválida deve responder com erro sem alterar o estado anterior.
  reset(); state("happy");
  const char *bad[] = {
    "{", "[]", "null", "123", "\"texto\"", "{}",
    "{\"screen\":3}",
    "{\"screen\":\"nao_existe\"}",
    "{\"screen\":\"eyes\",\"data\":[]}",
    "{\"screen\":\"eyes\",\"data\":null}",
    "{\"screen\":\"eyes\",\"data\":{\"state\":\"inexistente\"}}",
    "{\"screen\":\"eyes\",\"data\":{\"state\":3}}",
    "{\"screen\":\"eyes\",\"data\":{\"state\":null}}",
    "{\"screen\":\"eyes\",\"data\":{\"state\":\"happy\\u0000x\"}}",
    "{\"screen\":\"eyes\",\"data\":{\"state\":\"sad\",\"online\":\"false\"}}",
    "{\"screen\":\"eyes\",\"data\":{\"x\":2}}",
    "{\"screen\":\"eyes\",\"data\":{\"x\":true}}",
    "{\"screen\":\"eyes\",\"data\":{\"y\":\"0\"}}",
    "{\"screen\":\"eyes\",\"data\":{\"pos\":\"INVALIDO\"}}",
    "{\"screen\":\"eyes\",\"data\":{\"anim\":\"xyz\"}}",
    "{\"screen\":\"text\",\"data\":{\"text\":42}}",
    "{\"cmd\":\"selftest\",\"part\":\"motor\"}",
    "{\"cmd\":\"selftest\"}",
    "{\"cmd\":\"outro\"}"
  };
  for (auto b : bad) {
    send(b);
    if (response.find("\"error\"") == std::string::npos) fprintf(stderr, "Entrada aceita: %s\n", b);
    CHECK(response.find("\"error\"") != std::string::npos);
    CHECK(ctl.eyes.state == HAPPY && ctl.eyes.online);
  }
  std::string nul = "{\"screen\":\"ping\"}";
  nul.insert(3, 1, '\0');
  send(nul); expectErr("invalid_json");

  send(std::string(10000, 'x')); expectErr("line_too_long");
  state("sad"); CHECK(ctl.eyes.state == SAD);
  std::string exact = "{\"screen\":\"ping\"}";
  exact.resize(SERIAL_MAX_LINE, ' ');
  send(exact); expectOk();
  send(exact + " "); expectErr("line_too_long");
  sendBytes(std::string("{\"screen\":") );
  sendBytes(std::string("\"ping\"}\r\n")); expectOk();

  // Tempo sem host: erros e estado inválido não renovam a conexão ativa.
  reset(); state("angry", 1000);
  send("{", 20000);
  ctl.tick(1000 + HOST_TIMEOUT_MS - 1); CHECK(ctl.eyes.state == ANGRY);
  ctl.tick(1000 + HOST_TIMEOUT_MS); CHECK(ctl.eyes.state == IDLE);
  reset(); state("happy", 1000);
  send("{\"screen\":\"ping\"}", 20000);
  ctl.tick(1000 + HOST_TIMEOUT_MS); CHECK(ctl.eyes.state == HAPPY);

  reset(); state("sleep");
  CHECK(ctl.brightnessTarget(1000) == BRIGHT_SLEEP);
  send("{\"screen\":\"eyes\",\"data\":{\"online\":false}}", 2000);
  CHECK(ctl.eyes.state == SLEEP);
  ctl.tick(1000 + HOST_TIMEOUT_MS); CHECK(ctl.eyes.state == SLEEP);
  CHECK(ctl.brightnessTarget(1000 + DEEP_SLEEP_MS) == BRIGHT_OFF);
  state("idle", 400000); CHECK(ctl.brightnessTarget(400000) == BRIGHT_ACTIVE);

  reset(); state("sleep");
  send("{\"cmd\":\"selftest\",\"part\":\"screen\"}");
  expectOk(); CHECK(ctl.eyes.mode == Mode::PATTERN);
  CHECK(ctl.brightnessTarget(1000) == BRIGHT_ACTIVE);
  ctl.tick(1000 + SELFTEST_MS);
  CHECK(ctl.eyes.mode == Mode::EYES && ctl.eyes.state == SLEEP);

  reset(); ctl.displayReady = false;
  send("{\"cmd\":\"selftest\",\"part\":\"screen\"}");
  expectErr("display_not_ready");

  reset(); ctl.emergency(1000);
  CHECK(ctl.eyes.state == EMERGENCY);
  send("{\"cmd\":\"selftest\",\"part\":\"screen\"}"); expectErr("emergency_active");
  send("{\"screen\":\"eyes\",\"data\":{\"state\":\"happy\"}}"); expectErr("emergency_active");
  ctl.tick(1000 + HOST_TIMEOUT_MS); CHECK(ctl.eyes.state == EMERGENCY);
  ctl.buttonHeld = false;
  state("idle", 32000); CHECK(ctl.eyes.state == IDLE);

  reset();
  ctl.tick(1000 + YAWN_AFTER_MS); CHECK(ctl.eyes.state == YAWN);
  ctl.tick(1000 + AUTO_SLEEP_MS); CHECK(ctl.eyes.state == SLEEP);

  // Reinício do contador millis().
  reset(); ctl.begin(UINT32_MAX - 100);
  state("happy", UINT32_MAX - 100);
  ctl.tick(100); CHECK(ctl.eyes.state == HAPPY);
  ctl.tick(HOST_TIMEOUT_MS); CHECK(ctl.eyes.state == IDLE);

  // Morph de 260 ms entre as poses originais do deskbot.
  reset(); ctl.eyes.autoBlink = false;
  CHECK(!strcmp(POSES[0].name, "idle"));
  CHECK(fabsf(ctl.eyes.control.shape.p[0][0][0] - POSES[0].L[0][0]) < .001f);
  ctl.eyes.setState(SURPRISED);
  ctl.eyes.autoBlink = false;
  ctl.eyes.update(1.0f / 60);
  ctl.eyes.update(1.0f / 60);
  float first=ctl.eyes.control.shape.p[0][0][0];
  CHECK(first != POSES[0].L[0][0]);
  CHECK(ctl.eyes.control.elapsed < face::MORPH_MS);

  // Interromper uma transição começa exatamente na forma visível.
  face::Shape before=ctl.eyes.control.shape;
  ctl.eyes.setState(HAPPY);
  ctl.eyes.update(1.0f / 60);
  for(int i=0;i<NPTS;++i)
    CHECK(fabsf(ctl.eyes.control.from.p[0][i][0]-before.p[0][i][0])<.001f);
  ctl.eyes.setState(SURPRISED);
  advance(.3f);
  for(int i=0;i<NPTS;++i) {
    CHECK(fabsf(ctl.eyes.control.shape.p[0][i][0]-POSES[9].L[i][0])<.001f);
    CHECK(fabsf(ctl.eyes.control.shape.p[1][i][1]-POSES[9].R[i][1])<.001f);
  }

  reset();
  state("dizzy"); CHECK(ctl.eyes.state==DIZZY);
  advance(.5f);
  face::Eye spiral=ctl.eyes.left;
  advance(.3f);
  float motion=0;
  for(int i=0;i<NPTS;++i) motion+=fabsf(spiral.p[i][0]-ctl.eyes.left.p[i][0])+fabsf(spiral.p[i][1]-ctl.eyes.left.p[i][1]);
  CHECK(motion>10);
  state("joy"); CHECK(ctl.eyes.state==HAPPY);
  state("waiting"); CHECK(ctl.eyes.state==WAITING);

  reset();
  ctl.eyes.autoBlink=false;
  advance(.1f);
  float center=ctl.eyes.left.p[0][0];
  ctl.eyes.tiltX=40;
  ctl.eyes.update(1.0f/60);
  CHECK(ctl.eyes.left.p[0][0]>center+10);
  face::Tilt tilt;
  for(int i=0;i<200;++i) tilt.update(0,0,1,0,0,0,.005f);
  bool moved=false;
  for(int i=0;i<100;++i) { tilt.update(.5f,0,.866f,0,100,0,.005f); moved=moved || fabsf(tilt.ox)>1; }
  CHECK(moved);

  reset(); state("speaking");
  ctl.eyes.voiceLevel=.8f; advance(.4f);
  CHECK(ctl.eyes.mouthOpen>.5f);
  ctl.eyes.voiceLevel=0; advance(.5f);
  CHECK(ctl.eyes.mouthOpen<.03f);

  CHECK(ORBE_ENABLE_SERVOS==0);
  CHECK(!linkcfg::configured());
  CHECK(linkcfg::clampServo(90)==30);
  CHECK(linkcfg::clampServo(-90)==-30);
  CHECK(linkcfg::clampServo(12)==12);

  reset();
  uint32_t lastBlink = 0;
  int lastFrame = 0;
  std::vector<int> intervals;
  float minBlink = 1, maxBlink = 1;
  std::vector<uint16_t> a(W * H), b(W * H), panel(W * H, 0), ref(W * H);
  Canvas ca, cb, cr;
  ca.pix = a.data(); cb.pix = b.data(); cr.pix = ref.data();

  for (int f = 0; f < 60 * 30; ++f) {
    if (f % 90 == 0) {
      ctl.eyes.setState((State)((f / 90) % STATE_COUNT));
      if (ctl.eyes.state == SLEEP) ctl.eyes.setState(IDLE);
    }
    if (f % 120 == 0 && f % 90 != 0) ctl.eyes.online = !ctl.eyes.online;
    if (f == 600 || f == 900) { ctl.eyes.mode = Mode::PATTERN; }
    if (f == 605 || f == 905) { ctl.eyes.mode = Mode::EYES; }
    ctl.eyes.update(1.0f / 60);
    if (ctl.eyes.blinks() != lastBlink) {
      if (lastBlink) intervals.push_back(f - lastFrame);
      lastBlink = ctl.eyes.blinks();
      lastFrame = f;
    }
    minBlink = fminf(minBlink, ctl.eyes.blink.x);
    maxBlink = fmaxf(maxBlink, ctl.eyes.blink.x);
    for (int i = 0; i < PCOUNT; ++i) CHECK(isfinite(ctl.eyes.p[i].x));
    if (f % 3 == 0 || f == 600 || f == 605) {
      Canvas &c = (f / 3) % 2 ? ca : cb;
      ctl.eyes.render(c);
      Frame fr = ctl.eyes.changes(c);
      for (const Rect &r : fr.dirty) {
        if (r.empty()) continue;
        CHECK(r.x0 >= 0 && r.y0 >= 0 && r.x1 <= W && r.y1 <= H);
        CHECK((r.x0 % 2) == 0 && (r.w() % 2) == 0);
        for (int y = r.y0; y < r.y1; ++y)
          memcpy(panel.data() + y * W + r.x0, c.pix + y * W + r.x0, (size_t)r.w() * 2);
      }
      cr.full = true;
      ctl.eyes.render(cr);
      if (panel != ref || (c.pix == a.data() ? a != ref : b != ref)) {
        int diff = 0;
        for (int i = 0; i < W * H; ++i) if (c.pix[i] != ref[i]) ++diff;
        fprintf(stderr, "Diferença no quadro %d: %d pixels locais\n", f, diff);
      }
      CHECK(panel == ref);
    }
  }
  CHECK(ctl.eyes.blinks() >= 4);
  CHECK(minBlink < .15f);
  CHECK(fabsf(maxBlink - 1.0f) < .001f);  // Piscada senoidal de 180 ms do deskbot.
  bool varied = false;
  for (size_t i = 1; i < intervals.size(); ++i) if (abs(intervals[i] - intervals[0]) > 10) varied = true;
  CHECK(varied);

  // Fuzz determinístico do parser.
  reset();
  uint32_t rng = 12345;
  for (int n = 0; n < 2000; ++n) {
    std::string s;
    rng = rng * 1664525u + 1013904223u;
    int len = 1 + (rng % 120);
    for (int i = 0; i < len; ++i) {
      rng = rng * 1664525u + 1013904223u;
      char c = (char)(1 + (rng % 254));
      if (c == '\n' || c == '\r') c = 'x';
      s += c;
    }
    response.clear();
    send(s);
    CHECK(response.find("\"error\"") != std::string::npos || response.find("\"ok\"") != std::string::npos);
  }
  printf("Testes host: %d verificações, 0 falhas.\n", checks);
}

static void previews(const std::string &dir) {
  std::vector<uint16_t> a(W * H);
  Canvas c; c.pix = a.data();
  for (int i = 0; i < STATE_COUNT; ++i) {
    reset();
    state(PRESETS[i].name);
    ctl.eyes.autoBlink = false;
    advance(1.5f);
    ctl.eyes.render(c);
    save(dir, PRESETS[i].name, c);
  }
  const char *dirs[] = {"esquerda", "direita"};
  for (int i = 0; i < 2; ++i) {
    reset();
    send(std::string("{\"screen\":\"eyes\",\"data\":{\"state\":\"looking\",\"x\":") +
         (i ? "1" : "-1") + ",\"y\":" + (i ? "-0.5" : "0.3") + "}}");
    ctl.eyes.autoBlink = false;
    advance(1.5f);
    ctl.eyes.render(c);
    save(dir, std::string("looking_") + dirs[i], c);
  }
  reset();
  send("{\"screen\":\"eyes\",\"data\":{\"online\":false}}");
  ctl.eyes.autoBlink = false;
  advance(1.5f);
  ctl.eyes.render(c);
  save(dir, "offline", c);

  reset();
  advance(1.0f);
  ctl.eyes.triggerBlink();
  for (int i = 0; i < 5; ++i) ctl.eyes.update(1.0f / 60);
  c.full = true; ctl.eyes.render(c); save(dir, "blink_fechado", c);
  for (int i = 0; i < 4; ++i) ctl.eyes.update(1.0f / 60);
  ctl.eyes.render(c); save(dir, "blink_abrindo", c);

  reset();
  send("{\"cmd\":\"selftest\",\"part\":\"screen\"}");
  ctl.eyes.render(c); save(dir, "selftest", c);

  reset();
  ctl.eyes.setState(HAPPY); ctl.eyes.autoBlink=false;
  ctl.eyes.micActive=true;
  strcpy(ctl.eyes.band,"Orbe pronto");
  advance(.6f); ctl.eyes.render(c); save(dir,"status",c);

  // GIF: 20 quadros por segundo, com intervalos para ver cada expressão.
  std::string gif=dir+"/gif";
  mkdir(gif.c_str(),0700);
  reset(); ctl.eyes.autoBlink=false;
  const State sequence[]={IDLE,HAPPY,CURIOUS,SURPRISED,THINKING,LISTENING,
                          SPEAKING,ANGRY,SAD,DIZZY,SLEEPY,IDLE};
  int frameNo=0;
  for(State st:sequence) {
    ctl.eyes.setState(st);
    ctl.eyes.autoBlink=false;
    for(int f=0;f<18;++f) {
      if(st==IDLE && frameNo>0 && f==3) ctl.eyes.triggerBlink();
      ctl.eyes.update(1.0f/20);
      ctl.eyes.render(c);
      char name[64];
      snprintf(name,sizeof(name),"/gif/%04d",frameNo++);
      std::string path=dir+name+".ppm";
      // Usa a mesma conversão RGB e depois move para a subpasta.
      save(dir,"gif_tmp",c);
      CHECK(rename((dir+"/gif_tmp.ppm").c_str(),path.c_str())==0);
    }
  }

  // Mede desenho e quantidade de pixels transferidos em uma sequência animada.
  reset();
  std::vector<uint16_t> b(W * H);
  Canvas d; d.pix = b.data();
  size_t pixels = 0, maxPixels = 0;
  double totalRender = 0, maxRender = 0;
  const int frames = 600;
  for (int f = -1; f < frames; ++f) {
    if (f >= 0 && f % 100 == 0) {
      const State seq[] = {IDLE, HAPPY, SAD, ANGRY, SURPRISED, THINKING};
      ctl.eyes.setState(seq[f / 100]);
    }
    ctl.eyes.update(1.0f / 60);
    Canvas &cur = ((f + 2) % 2) ? c : d;
    auto t0 = std::chrono::steady_clock::now();
    ctl.eyes.render(cur);
    Frame fr = ctl.eyes.changes(cur);
    auto t1 = std::chrono::steady_clock::now();
    if (f < 0) continue;
    double us = std::chrono::duration<double, std::micro>(t1 - t0).count();
    totalRender += us; maxRender = fmax(maxRender, us);
    size_t count = 0;
    for (auto &r : fr.dirty) count += (size_t)r.w() * r.h();
    pixels += count; maxPixels = std::max(maxPixels, count);
  }
  // Referência adicional: desenho completo.
  double fullUs = 0;
  ctl.eyes.setState(IDLE); advance(1);
  for (int i = 0; i < 30; ++i) {
    c.full = true;
    auto t0 = std::chrono::steady_clock::now();
    ctl.eyes.render(c);
    fullUs += std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now() - t0).count();
  }
  fullUs /= 30;

  std::string path = dir + "/benchmark.json";
  FILE *f = fopen(path.c_str(), "w");
  CHECK(f);
  double avg = (double)pixels / frames;
  double fullTransfer = (double)W * H * 16 / ((double)LCD_FREQ_HZ * 4) * 1000;
  double avgTransfer = avg * 16 / ((double)LCD_FREQ_HZ * 4) * 1000;
  double maxTransfer = maxPixels * 16.0 / ((double)LCD_FREQ_HZ * 4) * 1000;
  fprintf(f,
    "{\n"
    "  \"frames\": %d,\n"
    "  \"host_render_avg_us\": %.1f,\n"
    "  \"host_render_max_us\": %.1f,\n"
    "  \"host_full_eyes_render_avg_us\": %.1f,\n"
    "  \"avg_transfer_pixels\": %.1f,\n"
    "  \"max_transfer_pixels\": %zu,\n"
    "  \"qspi_hz\": %u,\n"
    "  \"estimated_full_transfer_ms\": %.2f,\n"
    "  \"estimated_avg_transfer_ms\": %.2f,\n"
    "  \"estimated_max_transfer_ms\": %.2f\n"
    "}\n",
    frames, totalRender / frames, maxRender, fullUs, avg, maxPixels,
    (unsigned)LCD_FREQ_HZ, fullTransfer, avgTransfer, maxTransfer);
  fclose(f);
  printf("Prévia e benchmark salvos em %s\n", dir.c_str());
}

int main(int argc, char **argv) {
  tests();
  if (argc > 1) previews(argv[1]);
  return 0;
}
