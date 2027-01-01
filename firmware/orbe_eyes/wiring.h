#pragma once
// Fiação guiada: plano de montagem e detector contínuo de conexões.
// Sem Arduino: o mesmo código roda na placa e nos testes com pinos simulados.
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <math.h>

namespace wiring {

// ---------- Limiares (calibração no README, seção "Fiação guiada") ----------
constexpr uint32_t POLL_MS = 25;              // 40 Hz
constexpr uint8_t STABLE_POLLS = 4;           // ~100 ms estável para aceitar uma conexão
constexpr uint8_t LOST_POLLS = 12;            // ~300 ms ausente para declarar perda
constexpr uint32_t PROBE_PULSE_US = 60;       // Pulso curto ao testar continuidade
constexpr int ADC_FLOAT_LOW_MV = 250;         // Abaixo disso com pull nenhum: preso em GND? ver curto
constexpr int ADC_EXPECT_MIN_MV = 700;        // NTC 10k com 10k para 3V3: ~1,25-2,34 V normal
constexpr int ADC_EXPECT_MAX_MV = 2700;
constexpr int ADC_SHORT_GND_MV = 150;         // Doc NTC: < 0,15 V = curto
constexpr int ADC_OPEN_MV = 3150;             // Doc NTC: > 3,15 V = fio aberto para 3V3
constexpr int ADC_FLOAT_SPREAD_MV = 180;      // Variação típica de pino flutuante
constexpr uint8_t I2C_PARTIAL_STABLE = 3;

// Pinos que o plano pode usar. Qualquer outro é proibido para sondagem.
// Header de 8 pinos: GPIO16 (NTC), GPIO17 (livre), GPIO18 (emergência).
// GPIO43 é UART0: não sondar. Nunca: strapping 0/3/45/46, flash/PSRAM 26-37,
// QSPI 4-7/12/38/39, I2C 14/15 (só leitura de nível), toque 11/40, áudio 8/9/10/42.
inline bool safePin(int gpio) { return gpio == 16 || gpio == 17 || gpio == 18; }
inline bool inputOnlyPin(int gpio) { return gpio == 18; }  // Botão de emergência: nunca dirigir

enum Kind : uint8_t { K_POWER_BATT, K_POWER_VBUS, K_I2C, K_BUTTON_GND, K_ANALOG, K_GPIO_WIRE };
enum Level : uint8_t { L_LOW, L_HIGH, L_FLOAT };
enum Result : uint8_t { R_NONE, R_MADE, R_LOST, R_WRONG };

struct Step {
  const char *id;
  const char *part;
  const char *pin;        // Pino da peça
  int gpio;               // GPIO da placa, -1 se não for GPIO
  Kind kind;
  uint8_t i2cAddr;        // K_I2C
  int otherGpio;          // K_GPIO_WIRE: o outro pino
  const char *how;
  const char *next;       // Próximo passo falado
  bool provisional;
  bool optional;
};

// Plano gerado a partir de docs/ do Orbe-OS. Ver assembly_plan.json.
static const Step PLAN[] = {
  {"bateria", "LiPo 602535", "conector da bateria", -1, K_POWER_BATT, 0, -1,
   "AXP2101 informa bateria conectada",
   "Agora o fio amarelo do NTC da bateria no GPIO16.", false, false},
  {"ntc", "NTC 10k da LiPo 602535", "fio amarelo", 16, K_ANALOG, 0, -1,
   "ADC do GPIO16 sai do ruido e entra em 0,7-2,7 V",
   "Agora o botao de emergencia entre o GPIO18 e o GND.", false, false},
  {"emergencia", "Botao de emergencia", "terminal do botao", 18, K_BUTTON_GND, 0, -1,
   "GPIO18 com pull-up le LOW quando o botao e apertado",
   "Agora o SDA do driver de servo PCA9685 no GPIO15.", false, false},
  {"pca_sda", "PCA9685 (servos, opcional)", "SDA", 15, K_I2C, 0x41, -1,
   "Pull-ups do modulo aparecem no barramento; confirmado junto com o SCL",
   "Agora o SCL do driver de servo no GPIO14.", true, true},
  {"pca_scl", "PCA9685 (servos, opcional)", "SCL", 14, K_I2C, 0x41, -1,
   "ACK no endereco 0x41",
   "Agora GND e VCC do PCA9685, com os servos em fonte externa de 5 V.", true, true},
  {"pca_gnd", "PCA9685 (servos, opcional)", "GND", -1, K_I2C, 0x41, -1,
   "Inferido: o 0x41 so responde com GND comum (PROVISORIO)",
   "Agora coloque o Orbe no dock para testar os pinos pogo.", true, true},
  {"dock", "Dock pogo", "P1 +5V / P2 GND", -1, K_POWER_VBUS, 0, -1,
   "AXP2101 informa VBUS presente",
   "Montagem eletrica da placa concluida.", false, false},
};
constexpr int PLAN_COUNT = (int)(sizeof(PLAN) / sizeof(PLAN[0]));

// Acesso ao hardware. A placa usa GPIO/ADC/I2C reais; os testes usam simulação.
struct Backend {
  virtual ~Backend() {}
  virtual Level readPullUp(int gpio) = 0;     // Lê com pull-up fraco e restaura
  virtual Level readPullDown(int gpio) = 0;   // Lê com pull-down fraco e restaura
  virtual bool driveAndRead(int drive, int level, int read, bool pullUp) = 0;  // Pulso curto
  virtual int readMilliVolts(int gpio) = 0;
  virtual bool i2cAck(uint8_t addr) = 0;
  virtual Level lineLevel(int gpio) = 0;      // Nível atual de SDA/SCL sem mudar o barramento
  virtual bool batteryPresent() = 0;
  virtual bool vbusPresent() = 0;
};

struct Event {
  Result result = R_NONE;
  int step = -1;
  const char *reason = "";
  int gpio = -1;
};

struct StepState {
  uint8_t okCount = 0, lostCount = 0;
  bool done = false;
};

class Detector {
 public:
  StepState st[PLAN_COUNT];
  bool fault = false;
  const char *faultReason = "";
  int faultGpio = -1;
  uint32_t lastPoll = 0;
  int adcPrev = -1;
  int adcSpread = 0;
  bool sdaSeenHigh = false, sclSeenHigh = false;

  int current() const {
    for (int i = 0; i < PLAN_COUNT; ++i) if (!st[i].done) return i;
    return -1;
  }
  int doneCount() const {
    int n = 0;
    for (int i = 0; i < PLAN_COUNT; ++i) n += st[i].done;
    return n;
  }
  uint32_t progressMask() const {
    uint32_t m = 0;
    for (int i = 0; i < PLAN_COUNT; ++i) if (st[i].done) m |= 1u << i;
    return m;
  }
  void loadProgress(uint32_t m) {
    for (int i = 0; i < PLAN_COUNT; ++i) st[i].done = (m >> i) & 1u;
  }
  void reset() {
    for (int i = 0; i < PLAN_COUNT; ++i) st[i] = StepState{};
    fault = false;
  }

  // Um passo do laço. Chamar a cada POLL_MS. Retorna quantidade de eventos.
  int poll(uint32_t now, Backend &b, Event *out, int cap) {
    if (now - lastPoll < POLL_MS) return 0;
    lastPoll = now;
    int n = 0;
    if (fault) return 0;   // Sondagem abortada até o usuário limpar a falha

    // Segurança: curto e pinos trocados são verificados antes de qualquer avanço.
    if (checkFaults(b, out, cap, n)) return n;

    for (int i = 0; i < PLAN_COUNT && n < cap; ++i) {
      bool seen = detect(i, b);
      StepState &s = st[i];
      if (!s.done) {
        if (seen) {
          if (s.okCount < 255) ++s.okCount;
          if (s.okCount >= STABLE_POLLS) {
            s.done = true;
            s.lostCount = 0;
            out[n++] = Event{R_MADE, i, "ok", PLAN[i].gpio};
          }
        } else s.okCount = 0;
      } else {
        if (!seen && PLAN[i].kind != K_BUTTON_GND) {  // Botão solto não é perda
          if (s.lostCount < 255) ++s.lostCount;
          if (s.lostCount >= LOST_POLLS) {
            s.done = false;
            s.okCount = 0;
            out[n++] = Event{R_LOST, i, "lost", PLAN[i].gpio};
          }
        } else s.lostCount = 0;
      }
    }
    return n;
  }

  void clearFault() { fault = false; faultReason = ""; faultGpio = -1; }

 private:
  bool detect(int i, Backend &b) {
    const Step &s = PLAN[i];
    switch (s.kind) {
      case K_POWER_BATT: return b.batteryPresent();
      case K_POWER_VBUS: return b.vbusPresent();
      case K_I2C: return b.i2cAck(s.i2cAddr);
      case K_BUTTON_GND: return b.readPullUp(s.gpio) == L_LOW;
      case K_ANALOG: {
        int mv = b.readMilliVolts(s.gpio);
        if (mv < 0) return false;
        int spread = adcPrev >= 0 ? (mv > adcPrev ? mv - adcPrev : adcPrev - mv) : 0;
        adcPrev = mv;
        if (spread > ADC_FLOAT_SPREAD_MV) { adcSpread = spread; return false; }
        if (adcSpread > ADC_FLOAT_SPREAD_MV) adcSpread -= adcSpread / 3 + 1;
        if (adcSpread > ADC_FLOAT_SPREAD_MV) return false;  // Pino flutuante oscila
        return mv >= ADC_EXPECT_MIN_MV && mv <= ADC_EXPECT_MAX_MV;
      }
      case K_GPIO_WIRE: {
        if (!safePin(s.gpio) || !safePin(s.otherGpio)) return false;
        if (inputOnlyPin(s.gpio)) return false;
        // Padrão: nível alto e baixo no pino de origem devem aparecer no destino.
        bool hi = b.driveAndRead(s.gpio, 1, s.otherGpio, false);
        bool lo = !b.driveAndRead(s.gpio, 0, s.otherGpio, false);
        return hi && lo;
      }
    }
    return false;
  }

  bool checkFaults(Backend &b, Event *out, int cap, int &n) {
    // Barramento I2C preso em LOW.
    if (b.lineLevel(15) == L_LOW && b.lineLevel(14) == L_LOW) {
      return raise(out, cap, n, "barramento I2C preso em GND", 15);
    }
    // NTC: curto ao GND ou ao 3V3.
    int mv = b.readMilliVolts(16);
    if (mv >= 0 && mv < ADC_SHORT_GND_MV && st[1].done) {
      return raise(out, cap, n, "GPIO16 em curto com GND", 16);
    }
    // Pino trocado: sinal do botão aparece no GPIO17 em vez do GPIO18.
    if (!st[2].done && b.readPullUp(17) == L_LOW && b.readPullUp(18) == L_HIGH) {
      return raise(out, cap, n, "sinal no GPIO17, esperado no GPIO18", 17);
    }
    // Dois pinos do header em curto: GPIO17 segue GPIO16 quando dirigido.
    // GPIO16 é entrada do NTC; só dirigir GPIO17, que é livre, e observar GPIO16 pelo ADC.
    if (safePin(17) && !inputOnlyPin(17)) {
      int before = b.readMilliVolts(16);
      bool followsLow = !b.driveAndRead(17, 0, 16, false);
      int after = b.readMilliVolts(16);
      (void)after;
      if (before > ADC_EXPECT_MIN_MV && followsLow && b.readMilliVolts(16) < ADC_SHORT_GND_MV) {
        return raise(out, cap, n, "GPIO16 e GPIO17 em curto", 17);
      }
    }
    return false;
  }

  bool raise(Event *out, int cap, int &n, const char *reason, int gpio) {
    fault = true;
    faultReason = reason;
    faultGpio = gpio;
    if (n < cap) out[n++] = Event{R_WRONG, current(), reason, gpio};
    return true;
  }
};

inline bool wireFollows(Backend &b, int drive, int read) {
  if (!safePin(drive) || !safePin(read) || drive == read) return false;
  if (inputOnlyPin(drive)) return false;
  bool hi = b.driveAndRead(drive, 1, read, false);
  bool lo = !b.driveAndRead(drive, 0, read, false);
  return hi && lo;
}

inline const char *resultName(Result r) {
  switch (r) {
    case R_MADE: return "connection_made";
    case R_LOST: return "connection_lost";
    case R_WRONG: return "connection_wrong";
    default: return "none";
  }
}

}  // namespace wiring
