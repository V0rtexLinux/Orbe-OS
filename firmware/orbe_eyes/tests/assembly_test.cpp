// Testes dos detectores do modo montagem e da fiação guiada.
#include <stdio.h>
#include <math.h>
#include <vector>
#include "../assembly_sense.h"
#include "../wiring.h"

static int checks = 0, fails = 0;
#define CHECK(c) do { ++checks; if (!(c)) { ++fails; fprintf(stderr, "FALHA %s:%d: %s\n", __FILE__, __LINE__, #c); } } while (0)

static int countType(const std::vector<sense::Out> &v, sense::Event e) {
  int n = 0;
  for (auto &o : v) if (o.type == e) ++n;
  return n;
}

static void testHeat() {
  sense::Heat h;
  std::vector<sense::Out> ev;
  uint32_t now = 0;
  float t = 30;
  // Ambiente estável com ruído pequeno: nenhum evento.
  for (int i = 0; i < 40; ++i, now += 500) {
    float s[3] = {t + (i % 2) * 0.1f, t + 2, t + 8};
    sense::Out o[2];
    int n = h.update(now, s, o);
    for (int k = 0; k < n; ++k) ev.push_back(o[k]);
  }
  CHECK(ev.empty());

  // Rampa lenta de 0,05 °C/s: não é calor perto.
  for (int i = 0; i < 40; ++i, now += 500) {
    t += 0.025f;
    float s[3] = {t, t + 2, t + 8};
    sense::Out o[2];
    int n = h.update(now, s, o);
    for (int k = 0; k < n; ++k) ev.push_back(o[k]);
  }
  CHECK(countType(ev, sense::EV_HEAT_NEAR) == 0);

  // Subida rápida de ~0,6 °C/s durante 4 s: cosquinha uma vez.
  for (int i = 0; i < 8; ++i, now += 500) {
    t += 0.3f;
    float s[3] = {t, t + 2, t + 8};
    sense::Out o[2];
    int n = h.update(now, s, o);
    for (int k = 0; k < n; ++k) ev.push_back(o[k]);
  }
  CHECK(countType(ev, sense::EV_HEAT_NEAR) == 1);
  CHECK(countType(ev, sense::EV_TOO_HOT) == 0);

  // Estabiliza e esfria devagar: libera.
  for (int i = 0; i < 30; ++i, now += 500) {
    float s[3] = {t, t + 2, t + 8};
    sense::Out o[2];
    int n = h.update(now, s, o);
    for (int k = 0; k < n; ++k) ev.push_back(o[k]);
  }
  CHECK(countType(ev, sense::EV_HEAT_CLEAR) == 1);

  // Subida muito forte: too_hot.
  for (int i = 0; i < 8; ++i, now += 500) {
    t += 1.2f;
    float s[3] = {t, t + 2, t + 8};
    sense::Out o[2];
    int n = h.update(now, s, o);
    for (int k = 0; k < n; ++k) ev.push_back(o[k]);
  }
  CHECK(countType(ev, sense::EV_TOO_HOT) == 1);

  // Absoluto alto em outro sensor.
  sense::Heat h2;
  std::vector<sense::Out> ev2;
  now = 0;
  for (int i = 0; i < 4; ++i, now += 500) {
    float s[3] = {30, 61, 40};
    sense::Out o[2];
    int n = h2.update(now, s, o);
    for (int k = 0; k < n; ++k) ev2.push_back(o[k]);
  }
  CHECK(countType(ev2, sense::EV_TOO_HOT) == 1);

  // Sensor indisponível (NAN) não dispara.
  sense::Heat h3;
  int fired = 0;
  now = 0;
  for (int i = 0; i < 20; ++i, now += 500) {
    float s[3] = {NAN, NAN, NAN};
    sense::Out o[2];
    fired += h3.update(now, s, o);
  }
  CHECK(fired == 0);
}

static void testI2C() {
  sense::I2CScan sc;
  bool seen[128] = {};
  seen[0x18] = seen[0x34] = seen[0x40] = seen[0x5A] = seen[0x6B] = true;
  sense::Out o[8];
  CHECK(sc.update(seen, o, 8) == 0);
  // Ruído de uma leitura só não conta.
  seen[0x41] = true;
  CHECK(sc.update(seen, o, 8) == 0);
  seen[0x41] = false;
  CHECK(sc.update(seen, o, 8) == 0);
  seen[0x41] = true;
  CHECK(sc.update(seen, o, 8) == 0);
  int n = sc.update(seen, o, 8);
  CHECK(n == 1 && o[0].type == sense::EV_PART_ADDED && o[0].addr == 0x41);
  CHECK(!strcmp(sense::partName(0x41), "PCA9685 (servos)"));
  // Remoção estável.
  seen[0x41] = false;
  sc.update(seen, o, 8);
  n = sc.update(seen, o, 8);
  CHECK(n == 1 && o[0].type == sense::EV_PART_REMOVED && o[0].addr == 0x41);
  // Peça interna que some.
  seen[0x18] = false;
  sc.update(seen, o, 8);
  n = sc.update(seen, o, 8);
  CHECK(n == 1 && o[0].type == sense::EV_PART_REMOVED && o[0].addr == 0x18);
}

static void testPower() {
  sense::Power p;
  sense::Out o[4];
  CHECK(p.update(false, true, false, 3900, o, 4) == 0);
  CHECK(p.update(true, true, false, 3900, o, 4) == 0);
  int n = p.update(true, true, false, 3900, o, 4);
  CHECK(n == 1 && o[0].type == sense::EV_VBUS_IN);
  // Oscilação curta não conta.
  p.update(false, true, false, 3900, o, 4);
  n = p.update(true, true, false, 3900, o, 4);
  CHECK(n == 0);
  p.update(true, true, true, 3950, o, 4);
  n = p.update(true, true, true, 3950, o, 4);
  CHECK(n == 1 && o[0].type == sense::EV_CHARGE_START);
  p.update(true, false, false, 0, o, 4);
  n = p.update(true, false, false, 0, o, 4);
  CHECK(n >= 1 && o[0].type == sense::EV_BATTERY_OUT);
  p.update(true, true, false, 3400, o, 4);
  n = p.update(true, true, false, 3400, o, 4);
  bool low = false;
  for (int i = 0; i < n; ++i) if (o[i].type == sense::EV_BATTERY_LOW) low = true;
  CHECK(low);
}

static void testImu() {
  sense::Imu imu;
  std::vector<sense::Out> ev;
  uint32_t now = 0;
  auto step = [&](float ax, float ay, float az, float g) {
    sense::Out o[4];
    int n = imu.update(now, ax, ay, az, g, 0.005f, o, 4);
    for (int k = 0; k < n; ++k) ev.push_back(o[k]);
    now += 5;
  };
  for (int i = 0; i < 400; ++i) step(0, 0, 1, 0);
  CHECK(ev.empty());
  // Batidinha
  step(0, 0, 1.8f, 5);
  for (int i = 0; i < 40; ++i) step(0, 0, 1, 0);
  CHECK(countType(ev, sense::EV_TAP) == 1);
  // Chacoalhada
  for (int i = 0; i < 300; ++i) step(0, 0, 1 + ((i % 4) < 2 ? 0.9f : -0.9f), 120);
  CHECK(countType(ev, sense::EV_SHAKE) >= 1);
  for (int i = 0; i < 400; ++i) step(0, 0, 1, 0);

  // Parafusadeira: vibração rápida e fraca
  sense::Imu v;
  std::vector<sense::Out> evv;
  now = 0;
  auto stepv = [&](float az) {
    sense::Out o[4];
    int n = v.update(now, 0, 0, az, 1, 0.005f, o, 4);
    for (int k = 0; k < n; ++k) evv.push_back(o[k]);
    now += 5;
  };
  for (int i = 0; i < 300; ++i) stepv(1);
  for (int i = 0; i < 400; ++i) stepv(1 + ((i % 2) ? 0.08f : -0.08f));
  CHECK(countType(evv, sense::EV_VIBRATION) >= 1);
  CHECK(countType(evv, sense::EV_SHAKE) == 0);

  // Virar de cabeça para baixo
  sense::Imu f;
  std::vector<sense::Out> evf;
  now = 0;
  auto stepf = [&](float az, float g) {
    sense::Out o[4];
    int n = f.update(now, 0, 0, az, g, 0.005f, o, 4);
    for (int k = 0; k < n; ++k) evf.push_back(o[k]);
    now += 5;
  };
  for (int i = 0; i < 400; ++i) stepf(1, 0);
  for (int i = 0; i < 100; ++i) stepf(0.2f, 150);
  for (int i = 0; i < 400; ++i) stepf(-1, 0);
  CHECK(countType(evf, sense::EV_FLIP) == 1);
}

static void testTouchAndLimit() {
  sense::Touch t;
  sense::Out o[2];
  CHECK(t.update(0, true, o, 2) == 0);
  CHECK(t.update(100, false, o, 2) == 1 && o[0].type == sense::EV_TOUCH_POKE);
  t.update(1000, true, o, 2);
  int n = t.update(2600, true, o, 2);
  CHECK(n == 1 && o[0].type == sense::EV_TOUCH_HOLD);
  CHECK(t.update(2700, false, o, 2) == 0);

  sense::Limiter lim;
  sense::Out a{sense::EV_TAP, 0, 0, -1, 0};
  CHECK(lim.offer(10000, a));
  CHECK(!lim.offer(10500, a));
  sense::Out b{sense::EV_SHAKE, 0, 0, -1, 0};
  CHECK(!lim.offer(10600, b));  // intervalo global
  sense::Out hot{sense::EV_TOO_HOT, 0, 0, -1, 0};
  CHECK(lim.offer(10650, hot)); // crítico passa
  sense::Out got;
  bool released = false;
  for (uint32_t now = 10700; now < 20000; now += 100) if (lim.pop(now, got)) released = true;
  CHECK(released);
}

static void testDiary() {
  sense::Inventory a, b;
  a.set(0x18); a.set(0x40); a.display = true;
  b = a;
  b.speaker = true;
  char buf[160];
  // speaker flag separado do endereço
  int n = sense::diffInventory(a, b, buf, sizeof(buf));
  CHECK(n == 1);
  b.set(0x41);
  n = sense::diffInventory(a, b, buf, sizeof(buf));
  CHECK(n == 2);
  CHECK(strstr(buf, "PCA9685") != nullptr);
}

struct Sim : wiring::Backend {
  wiring::Level up[64], down[64], line[64];
  int mv[64];
  bool ack[128] = {};
  bool batt = false, vbus = false;
  bool follow = false;
  int drives = 0;
  Sim() {
    for (int i = 0; i < 64; ++i) { up[i] = wiring::L_HIGH; down[i] = wiring::L_LOW; line[i] = wiring::L_HIGH; mv[i] = 1600; }
    mv[16] = 0; // flutuante tratado abaixo
    floatNoise = true;
  }
  bool floatNoise = true;
  int noise = 0;
  wiring::Level readPullUp(int g) override { return up[g]; }
  wiring::Level readPullDown(int g) override { return down[g]; }
  bool driveAndRead(int, int level, int, bool pullUp) override {
    ++drives;
    if (follow) return level != 0;
    return pullUp ? true : false;
  }
  int readMilliVolts(int g) override {
    if (g == 16 && floatNoise) { noise = (noise + 137) % 400; return 200 + noise * 6; }
    return mv[g];
  }
  bool i2cAck(uint8_t a) override { return ack[a]; }
  wiring::Level lineLevel(int g) override { return line[g]; }
  bool batteryPresent() override { return batt; }
  bool vbusPresent() override { return vbus; }
};

static int run(wiring::Detector &d, Sim &s, uint32_t &now, int polls, wiring::Result want, int *step = nullptr) {
  int hits = 0;
  for (int i = 0; i < polls; ++i) {
    now += wiring::POLL_MS;
    wiring::Event ev[6];
    int n = d.poll(now, s, ev, 6);
    for (int k = 0; k < n; ++k) if (ev[k].result == want) { ++hits; if (step) *step = ev[k].step; }
  }
  return hits;
}

static void testWiring() {
  wiring::Detector d;
  Sim s;
  uint32_t now = 0;
  CHECK(run(d, s, now, 10, wiring::R_MADE) == 0);
  s.batt = true;
  int step = -1;
  CHECK(run(d, s, now, 8, wiring::R_MADE, &step) == 1 && step == 0);

  s.floatNoise = false;
  s.mv[16] = 1650;
  CHECK(run(d, s, now, 8, wiring::R_MADE, &step) == 1 && step == 1);

  s.up[18] = wiring::L_LOW;
  CHECK(run(d, s, now, 8, wiring::R_MADE, &step) == 1 && step == 2);
  s.up[18] = wiring::L_HIGH;  // soltar o botão não perde a conexão
  CHECK(run(d, s, now, 20, wiring::R_LOST) == 0);

  s.ack[0x41] = true;
  int made = run(d, s, now, 8, wiring::R_MADE);
  CHECK(made == 3);  // sda, scl e gnd inferidos juntos
  CHECK(d.st[3].done && d.st[4].done && d.st[5].done);

  s.vbus = true;
  CHECK(run(d, s, now, 8, wiring::R_MADE, &step) == 1 && step == 6);
  CHECK(d.current() == -1);

  // Perda da bateria
  s.batt = false;
  CHECK(run(d, s, now, 20, wiring::R_LOST, &step) == 1 && step == 0);

  // Progresso salvo
  uint32_t m = d.progressMask();
  wiring::Detector d2;
  d2.loadProgress(m);
  CHECK(d2.progressMask() == m);
}

static void testWrong() {
  wiring::Detector d;
  Sim s;
  uint32_t now = 0;
  s.up[17] = wiring::L_LOW;
  s.up[18] = wiring::L_HIGH;
  int step = -1;
  CHECK(run(d, s, now, 4, wiring::R_WRONG, &step) == 1);
  CHECK(d.fault);
  int drives = s.drives;
  CHECK(run(d, s, now, 10, wiring::R_MADE) == 0);
  CHECK(s.drives == drives);  // aborta sondagem
  d.clearFault();
  s.up[17] = wiring::L_HIGH;

  // I2C preso
  s.line[15] = wiring::L_LOW;
  s.line[14] = wiring::L_LOW;
  CHECK(run(d, s, now, 3, wiring::R_WRONG) == 1);
  d.clearFault();
  s.line[15] = s.line[14] = wiring::L_HIGH;

  // Curto GPIO16-GPIO17 depois do NTC conectado
  s.batt = true;
  run(d, s, now, 8, wiring::R_MADE);
  s.floatNoise = false;
  s.mv[16] = 1650;
  run(d, s, now, 24, wiring::R_MADE);
  CHECK(d.st[1].done);
  s.follow = true;
  // O teste de curto lê ADC depois de puxar GPIO17. Sim: se follow, mv cai.
  struct Sim2 : Sim {};
  s.mv[16] = 100;
  // curto ao GND
  CHECK(run(d, s, now, 3, wiring::R_WRONG) >= 1);
}

static void testWire() {
  Sim s;
  CHECK(!wiring::wireFollows(s, 17, 16));
  s.follow = true;
  CHECK(wiring::wireFollows(s, 17, 16));
  CHECK(!wiring::wireFollows(s, 18, 16));  // GPIO18 nunca é dirigido
  CHECK(!wiring::wireFollows(s, 4, 16));   // QSPI proibido
}

int main() {
  testHeat();
  testI2C();
  testPower();
  testImu();
  testTouchAndLimit();
  testDiary();
  testWiring();
  testWrong();
  testWire();
  printf("Testes montagem: %d verificações, %d falhas.\n", checks, fails);
  return fails ? 1 : 0;
}
