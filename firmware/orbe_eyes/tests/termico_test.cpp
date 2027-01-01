// Testes da proteção térmica do NTC: conversão, mediana, limiares, histerese,
// falha de sensor e falha de ADC, com backend simulado.
#include <math.h>
#include <stdio.h>
#include "../termico_ntc.h"

static int checks = 0, fails = 0;
#define CHECK(c) do { ++checks; if (!(c)) { ++fails; fprintf(stderr, "FALHA %s:%d: %s\n", __FILE__, __LINE__, #c); } } while (0)

static int mvOfC(float tc) {
  float tk = tc + 273.15f;
  float r = termico::NTC_R0_OHM * expf(termico::NTC_BETA * (1.0f / tk - 1.0f / termico::NTC_T0_K));
  float v = termico::VREF_V * r / (termico::R_PULLUP_OHM + r);
  return (int)lroundf(v * 1000.0f);
}

struct SimAdc {
  int mv[3] = {1650, 1650, 1650};
  bool fail[3] = {false, false, false};
  int i = 0;
  bool read(int *out) {
    int k = i % 3;
    ++i;
    if (fail[k]) return false;
    *out = mv[k];
    return true;
  }
  bool sample(int *median) {
    int s[3];
    for (int n = 0; n < 3; ++n) if (!read(&s[n])) return false;
    *median = termico::median3(s[0], s[1], s[2]);
    return true;
  }
};

static void testConvert() {
  float t = 0;
  CHECK(termico::mvToTempC(1650, &t));
  CHECK(fabsf(t - 25.0f) < 0.2f);
  CHECK(termico::mvToTempC(mvOfC(0), &t) && fabsf(t - 0.0f) < 0.3f);
  CHECK(termico::mvToTempC(mvOfC(42), &t) && fabsf(t - 42.0f) < 0.3f);
  CHECK(termico::mvToTempC(mvOfC(38), &t) && fabsf(t - 38.0f) < 0.3f);
  CHECK(!termico::mvToTempC(100, &t));
  CHECK(!termico::mvToTempC(3200, &t));
  CHECK(!termico::mvToTempC(149, &t));
  CHECK(termico::mvToTempC(150, &t));
  CHECK(termico::mvToTempC(3150, &t));
}

static void testMedian() {
  CHECK(termico::median3(1650, 3290, 1650) == 1650);
  CHECK(termico::median3(1200, 1650, 1800) == 1650);
  CHECK(termico::median3(10, 20, 30) == 20);
  termico::Monitor m;
  int s[3] = {1650, 3290, 1650};  // Pico filtrado, como no teste Python
  m.applyMedian(s);
  CHECK(m.state == termico::ST_OK);
  CHECK(!m.chargeCut);
  CHECK(fabsf(m.lastTemp - 25.0f) < 0.3f);
}

static void testThresholdsHysteresis() {
  termico::Monitor m;
  CHECK(m.chargeCut);  // Sem leitura: carga cortada
  m.applyMv(1650);
  CHECK(m.state == termico::ST_OK && !m.chargeCut);

  m.applyMv(1200);  // ~38,1 °C
  CHECK(m.state == termico::ST_ALERT && !m.chargeCut);

  m.applyMv(1000);  // ~45 °C
  CHECK(m.state == termico::ST_CUT_HOT && m.chargeCut);

  m.applyMv(1250);  // ~36,6 °C: ainda em histerese
  CHECK(m.state == termico::ST_CUT_HOT && m.chargeCut);

  m.applyMv(1268);  // ~36 °C ainda não religa (Python: T < 36)
  CHECK(m.chargeCut);

  m.applyMv(1650);
  CHECK(m.state == termico::ST_OK && !m.chargeCut);

  m.applyMv(2600);  // ~ -1,9 °C
  CHECK(m.state == termico::ST_CUT_COLD && m.chargeCut);

  m.applyMv(2400);  // ~4,4 °C ainda não religa (Python: T > 5)
  CHECK(m.chargeCut && m.state == termico::ST_CUT_COLD);

  m.applyMv(1650);
  CHECK(m.state == termico::ST_OK && !m.chargeCut);
}

static void testFault() {
  termico::Monitor m;
  m.applyMv(1650);
  m.applyMv(3200);
  CHECK(m.state == termico::ST_FAULT_OPEN && m.chargeCut);
  CHECK(!isfinite(m.lastTemp));
  m.applyMv(100);
  CHECK(m.state == termico::ST_FAULT_SHORT && m.chargeCut);
  m.applyMv(1650);
  CHECK(m.state == termico::ST_OK && !m.chargeCut);
}

static void testAdcFail() {
  termico::Monitor m;
  SimAdc adc;
  int mv = 0;
  CHECK(adc.sample(&mv));
  m.applyMv(mv);
  CHECK(m.state == termico::ST_OK && !m.chargeCut);

  adc.fail[0] = adc.fail[1] = adc.fail[2] = true;
  CHECK(!adc.sample(&mv));
  m.applyAdcFail();
  CHECK(m.chargeCut);  // Já corta na primeira falha
  CHECK(m.state == termico::ST_OK);  // Ainda não reporta adc_unavailable
  CHECK(!adc.sample(&mv));
  m.applyAdcFail();
  CHECK(m.chargeCut && m.state != termico::ST_ADC_UNAVAILABLE);
  CHECK(!adc.sample(&mv));
  CHECK(m.applyAdcFail());
  CHECK(m.state == termico::ST_ADC_UNAVAILABLE && m.chargeCut);

  adc.fail[0] = adc.fail[1] = adc.fail[2] = false;
  adc.i = 0;
  CHECK(adc.sample(&mv));
  m.applyMv(mv);
  CHECK(m.state == termico::ST_OK && !m.chargeCut);
}

static void testIcc() {
  CHECK(termico::iccToMa(9) == 300);
  CHECK(termico::iccToMa(10) == 400);
  CHECK(termico::CHARGE_MA == 300);
  CHECK(termico::AXP_ICC_300MA == 9);
}

int main() {
  testConvert();
  testMedian();
  testThresholdsHysteresis();
  testFault();
  testAdcFail();
  testIcc();
  printf("Testes termicos: %d verificações, %d falhas.\n", checks, fails);
  return fails ? 1 : 0;
}
