#pragma once

// Waveshare ESP32-S3-Touch-AMOLED-1.75 (variante padrao SKU 31261)
// Display QSPI CO5300 (466x466 circular)
#define LCD_SDIO0 4
#define LCD_SDIO1 5
#define LCD_SDIO2 6
#define LCD_SDIO3 7
#define LCD_SCLK 38
#define LCD_CS 12
#define LCD_RESET 39
#define LCD_WIDTH 466
#define LCD_HEIGHT 466

// Touch capacitivo I2C (CST9217)
#define IIC_SDA 15
#define IIC_SCL 14
#define TP_INT 11
#define TP_RESET 40

// Seguranca: botao de emergencia fisico (ativo em LOW com INPUT_PULLUP)
// Livre na variante padrao SKU 31261 (na variante -G usar GPIO16)
#define EMERGENCY_BTN_GPIO 18
#define EMERGENCY_DEBOUNCE_MS 60

// Comunicacao serial USB-CDC com Raspberry Pi Zero 2 W (/dev/ttyACM0)
#define SERIAL_BAUD 115200
#define SERIAL_MAX_LINE 1024

// Monitoramento termico da LiPo 602535 (fio amarelo NTC 10k, divisor 10k para 3V3 + 100 nF)
// Header 8P Pino 8: GPIO16 (ADC2_CH5) - usar adc_oneshot_read com retry curto e mediana de 3 amostras a cada 5s
#define NTC_ADC_GPIO 16
#define NTC_R_PULLUP_OHM 10000.0f
#define NTC_R0_OHM 10000.0f
#define NTC_BETA 3950.0f
#define NTC_VREF_V 3.3f
#define NTC_TEMP_MIN_CUTOFF_C 0.0f
#define NTC_TEMP_MIN_RESUME_C 5.0f
#define NTC_TEMP_WARN_C 38.0f
#define NTC_TEMP_CUTOFF_C 42.0f
#define NTC_TEMP_RESUME_C 36.0f
#define NTC_SAMPLES_MEDIAN 3
#define NTC_POLL_INTERVAL_MS 5000
#define AXP2101_I2C_ADDR 0x34
