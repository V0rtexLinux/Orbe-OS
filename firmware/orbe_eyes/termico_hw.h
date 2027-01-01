#pragma once
// ADC2 do GPIO16 com mV calibrados. analogReadMilliVolts() devolve 0 se o
// oneshot falhar (timeout com Wi-Fi); aqui a falha fica visível para o fail-safe.
#include <Arduino.h>
#include "esp_adc/adc_oneshot.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "termico_ntc.h"

namespace termico {

static adc_oneshot_unit_handle_t adcUnit = nullptr;
static adc_cali_handle_t adcCali = nullptr;
static adc_channel_t adcChan = ADC_CHANNEL_5;
static bool adcReady = false;

inline bool hwBegin() {
  if (adcReady) return true;
  adc_unit_t unit = ADC_UNIT_2;
  if (adc_oneshot_io_to_channel(NTC_ADC_GPIO, &unit, &adcChan) != ESP_OK) return false;
  adc_oneshot_unit_init_cfg_t init = {};
  init.unit_id = unit;
  init.ulp_mode = ADC_ULP_MODE_DISABLE;
  if (adc_oneshot_new_unit(&init, &adcUnit) != ESP_OK) return false;
  adc_oneshot_chan_cfg_t cfg = {};
  cfg.bitwidth = ADC_BITWIDTH_DEFAULT;
  cfg.atten = ADC_ATTEN_DB_12;             // Faixa até ~3,1 V; aberto satura acima de 3,15 V
  if (adc_oneshot_config_channel(adcUnit, adcChan, &cfg) != ESP_OK) return false;
#if ADC_CALI_SCHEME_CURVE_FITTING_SUPPORTED
  adc_cali_curve_fitting_config_t cali = {};
  cali.unit_id = unit;
  cali.chan = adcChan;
  cali.atten = ADC_ATTEN_DB_12;
  cali.bitwidth = ADC_BITWIDTH_DEFAULT;
  if (adc_cali_create_scheme_curve_fitting(&cali, &adcCali) != ESP_OK) return false;
#else
  return false;
#endif
  adcReady = true;
  return true;
}

// Uma leitura calibrada. false em timeout, falha ou valor inválido.
inline bool hwReadMv(int *mv) {
  if (!mv || !hwBegin()) return false;
  int value = 0;
  for (int i = 0; i < ADC_RETRY; ++i) {
    esp_err_t err = adc_oneshot_get_calibrated_result(adcUnit, adcCali, adcChan, &value);
    if (err == ESP_OK && value >= 0 && value <= 3300) {
      *mv = value;
      return true;
    }
  }
  return false;
}

// Mediana de 3 leituras. false se qualquer uma falhar após as tentativas.
inline bool hwSampleMedian(int *mv) {
  int s[MEDIAN_N];
  for (int i = 0; i < MEDIAN_N; ++i) {
    if (!hwReadMv(&s[i])) return false;
  }
  if (mv) *mv = median3(s[0], s[1], s[2]);
  return true;
}

}  // namespace termico
