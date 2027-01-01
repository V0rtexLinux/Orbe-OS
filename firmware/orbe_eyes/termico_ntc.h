#pragma once
// Proteção térmica da LiPo 602535 pelo NTC 10k (fio amarelo) no GPIO16.
// Lógica pura, igual na placa e nos testes do computador.
// Referência: app/modules/termico_ntc.py. Os estados daqui são mais específicos
// (ok/alert/cut_hot/cut_cold/fault_open/fault_short/adc_unavailable).
#include <math.h>
#include <stdint.h>

namespace termico {

// ---------- Hardware e limiares (constantes no topo) ----------
constexpr int NTC_ADC_GPIO = 16;             // Header 8P pino 8, ADC2_CH5
constexpr float VREF_V = 3.3f;               // Topo do divisor
constexpr float R_PULLUP_OHM = 10000.0f;     // 10k 1% para 3V3
constexpr float NTC_R0_OHM = 10000.0f;       // 10k @ 25 °C
constexpr float NTC_T0_K = 298.15f;
constexpr float NTC_BETA = 3950.0f;          // PROVISÓRIO: calibrar em bancada
constexpr int MV_SHORT = 150;                // < 0,15 V: curto no NTC
constexpr int MV_OPEN = 3150;                // > 3,15 V: fio aberto
constexpr float TEMP_MIN_CUT_C = 0.0f;       // <= 0 °C corta a carga
constexpr float TEMP_MIN_RESUME_C = 5.0f;    // religa só com T > 5 °C (Python: 5 < T < 36)
constexpr float TEMP_ALERT_C = 38.0f;        // >= 38 °C: alerta, carga segue
constexpr float TEMP_CUT_C = 42.0f;          // >= 42 °C corta a carga
constexpr float TEMP_RESUME_C = 36.0f;       // religa só com T < 36 °C
constexpr int MEDIAN_N = 3;                  // Mediana de 3 leituras por amostra
constexpr int ADC_RETRY = 4;                 // Tentativas curtas por leitura (ADC2/Wi-Fi)
constexpr int ADC_FAIL_N = 3;                // Amostras seguidas sem ADC -> adc_unavailable
constexpr uint32_t POLL_MS = 5000;           // Intervalo entre amostras
constexpr int CHARGE_MA = 300;               // Teto de corrente no AXP2101
constexpr uint8_t AXP_ADDR = 0x34;
constexpr uint8_t AXP_REG_CHG = 0x18;        // bit 1: carga da célula (XPowersLib)
constexpr uint8_t AXP_REG_ICC = 0x62;        // corrente constante (XPowersLib)
constexpr uint8_t AXP_ICC_300MA = 9;         // XPOWERS_AXP2101_CHG_CUR_300MA

enum State : uint8_t {
  ST_UNKNOWN, ST_OK, ST_ALERT, ST_CUT_HOT, ST_CUT_COLD,
  ST_FAULT_OPEN, ST_FAULT_SHORT, ST_ADC_UNAVAILABLE
};

inline const char *stateName(State s) {
  switch (s) {
    case ST_OK: return "ok";
    case ST_ALERT: return "alert";
    case ST_CUT_HOT: return "cut_hot";
    case ST_CUT_COLD: return "cut_cold";
    case ST_FAULT_OPEN: return "fault_open";
    case ST_FAULT_SHORT: return "fault_short";
    case ST_ADC_UNAVAILABLE: return "adc_unavailable";
    default: return "unknown";
  }
}

inline bool cutsCharge(State s) {
  return s != ST_OK && s != ST_ALERT;
}

inline bool critical(State s) { return cutsCharge(s) || s == ST_ALERT; }

inline const char *stateFace(State s) {
  if (s == ST_ALERT) return "unimpressed";
  if (cutsCharge(s)) return "emergency";
  return nullptr;
}

inline int median3(int a, int b, int c) {
  if (a > b) { int t = a; a = b; b = t; }
  if (b > c) { int t = b; b = c; c = t; }
  if (a > b) { int t = a; a = b; b = t; }
  return b;
}

// Converte mV calibrados no divisor para °C pela equação Beta. false se inválido.
inline bool mvToTempC(int mv, float *out) {
  if (!out || mv < MV_SHORT || mv > MV_OPEN) return false;
  float v = mv / 1000.0f;
  if (!(v > 0.0f) || !(v < VREF_V)) return false;
  float r = R_PULLUP_OHM * (v / (VREF_V - v));
  if (!(r > 0.0f) || !isfinite(r)) return false;
  float inv = (1.0f / NTC_T0_K) + (1.0f / NTC_BETA) * logf(r / NTC_R0_OHM);
  if (!(inv > 0.0f) || !isfinite(inv)) return false;
  float t = (1.0f / inv) - 273.15f;
  if (!isfinite(t)) return false;
  *out = t;
  return true;
}

// Corrente ICC do AXP2101 (reg 0x62, bits 4:0), tabela da XPowersLib.
inline int iccToMa(uint8_t opt) {
  opt &= 0x1F;
  if (opt == 0) return 0;
  if (opt >= 4 && opt <= 8) return 100 + (int)(opt - 4) * 25;
  if (opt >= 9 && opt <= 16) return 300 + (int)(opt - 9) * 100;
  return -1;
}

struct Monitor {
  State state = ST_UNKNOWN;
  bool chargeCut = true;     // Fail-safe: temperatura ainda desconhecida
  int lastMv = -1;
  float lastTemp = NAN;
  int adcFails = 0;
  State cutHold = ST_CUT_HOT;
  bool changed = false;

  void setState(State s) {
    if (s != state) { state = s; changed = true; }
  }

  // mv já é a mediana da amostra. Devolve true se o estado mudou.
  bool applyMv(int mv) {
    changed = false;
    lastMv = mv;
    adcFails = 0;
    if (mv > MV_OPEN) {
      lastTemp = NAN;
      chargeCut = true;
      setState(ST_FAULT_OPEN);
      return changed;
    }
    if (mv < MV_SHORT) {
      lastTemp = NAN;
      chargeCut = true;
      setState(ST_FAULT_SHORT);
      return changed;
    }
    float t;
    if (!mvToTempC(mv, &t)) {
      lastTemp = NAN;
      chargeCut = true;
      setState(ST_ADC_UNAVAILABLE);
      return changed;
    }
    lastTemp = t;
    if (t >= TEMP_CUT_C) {
      chargeCut = true;
      cutHold = ST_CUT_HOT;
      setState(ST_CUT_HOT);
    } else if (t <= TEMP_MIN_CUT_C) {
      chargeCut = true;
      cutHold = ST_CUT_COLD;
      setState(ST_CUT_COLD);
    } else if (chargeCut && (t >= TEMP_RESUME_C || t <= TEMP_MIN_RESUME_C)) {
      setState(cutHold);     // Histerese: mantém o corte
    } else if (t >= TEMP_ALERT_C) {
      chargeCut = false;
      setState(ST_ALERT);
    } else {
      chargeCut = false;
      setState(ST_OK);
    }
    return changed;
  }

  // Leitura ADC falhou, deu timeout ou veio inválida.
  bool applyAdcFail() {
    changed = false;
    lastTemp = NAN;
    chargeCut = true;        // Nunca deixa carga com temperatura desconhecida
    if (adcFails < 255) ++adcFails;
    if (adcFails >= ADC_FAIL_N) setState(ST_ADC_UNAVAILABLE);
    return changed;
  }

  bool applyMedian(const int mv[MEDIAN_N]) {
    return applyMv(median3(mv[0], mv[1], mv[2]));
  }
};

}  // namespace termico
