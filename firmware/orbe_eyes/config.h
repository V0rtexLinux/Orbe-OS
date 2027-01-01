#pragma once
#include <stdint.h>
#include <stddef.h>

// Waveshare ESP32-S3-Touch-AMOLED-1.75, SKU 31261 (padrão).
// https://github.com/waveshareteam/ESP32-S3-Touch-AMOLED-1.75/blob/main/docs/HARDWARE_REFERENCE.md
// Opções de compilação. Servos desligados porque o Orbe ainda não tem servos.
#ifndef ORBE_ENABLE_SERVOS
#define ORBE_ENABLE_SERVOS 0
#endif
// 1: gira 90 graus no sentido horário, como o voice_buddy (USB-C embaixo).
#ifndef ORBE_DISPLAY_ROT_CW90
#define ORBE_DISPLAY_ROT_CW90 0
#endif
// Demo do face_loop: 1 alterna automaticamente entre todas as poses do deskbot.
#ifndef ORBE_DEMO
#define ORBE_DEMO 0
#endif

namespace orbe {

// ---------- Pinos e tela ----------
constexpr int PIN_LCD_D0 = 4, PIN_LCD_D1 = 5, PIN_LCD_D2 = 6, PIN_LCD_D3 = 7;
constexpr int PIN_LCD_CS = 12, PIN_LCD_SCLK = 38, PIN_LCD_RST = 39;
constexpr int PIN_I2C_SDA = 15, PIN_I2C_SCL = 14;
constexpr int PIN_TP_INT = 11, PIN_TP_RST = 40;
constexpr int PIN_EMERGENCY = 18;          // Header de 8 pinos, pino 7; ativo em LOW
constexpr int PIN_NTC = 16;                // Header de 8 pinos, pino 8; NTC da LiPo (ADC2_CH5)
constexpr uint8_t TOUCH_ADDR = 0x5A;

constexpr int W = 466, H = 466;
constexpr int LCD_OFFSET_X = 6, LCD_OFFSET_Y = 0;
constexpr uint32_t LCD_FREQ_HZ = 40000000; // Clock oficial da Waveshare
constexpr int DMA_BYTES = 16384;          // Dois buffers internos de transferência
constexpr int CPU_ACTIVE_MHZ = 240;

// ---------- Tamanhos dos olhos (pixels) ----------
constexpr float EYE_W = 122.0f, EYE_H = 148.0f, EYE_GAP = 48.0f;
constexpr float EYE_RADIUS = 0.40f;        // Fração do menor lado
constexpr float CENTER_X = 233.0f, CENTER_Y = 220.0f;
constexpr float GAZE_X = 30.0f, GAZE_Y = 24.0f;
constexpr float SACCADE_X = 12.0f, SACCADE_Y = 8.0f;
constexpr float SQUASH = 0.16f;            // Alargamento ao fechar os olhos
constexpr float BURNIN_PX = 4.0f;
constexpr float STATUS_Y = 428.0f, STATUS_R = 5.5f;

// ---------- Cores RGB888 ----------
constexpr uint32_t COL_BG = 0x000000;
constexpr uint32_t COL_WHITE = 0xFFFFFF;
constexpr uint32_t COL_EMERGENCY = 0xFF4038;
constexpr uint32_t COL_ERROR = 0xFF9A70;
constexpr uint32_t COL_ONLINE = 0x50DCB4;
constexpr uint32_t COL_OFFLINE = 0xFFB43C;

// ---------- Brilho (AMOLED, comando CO5300 0x51) ----------
constexpr int BRIGHT_ACTIVE = 150, BRIGHT_SLEEP = 18, BRIGHT_OFF = 0;

// ---------- Tempos ----------
constexpr uint32_t FRAME_US = 16667;       // 60 FPS
constexpr uint32_t BLINK_MIN_MS = 2400, BLINK_MAX_MS = 5800;
constexpr uint32_t BLINK_CLOSED_MS = 85;
constexpr uint32_t SACCADE_MIN_MS = 900, SACCADE_MAX_MS = 3000;
constexpr uint32_t HOST_TIMEOUT_MS = 30000;
constexpr uint32_t YAWN_AFTER_MS = 58200, YAWN_MS = 1800;
constexpr uint32_t AUTO_SLEEP_MS = 60000;
constexpr uint32_t DEEP_SLEEP_MS = 300000;
constexpr uint32_t BURNIN_MS = 15000;
constexpr uint32_t SELFTEST_MS = 3000;
constexpr uint32_t TAP_HAPPY_MS = 1500;
constexpr uint32_t EMERGENCY_DEBOUNCE_MS = 60;
constexpr uint32_t TOUCH_DEBOUNCE_MS = 40, TOUCH_LONG_MS = 700;

// ---------- Física (rad/s e fator de amortecimento) ----------
constexpr float SPRING_OMEGA = 15.0f, SPRING_ZETA = 0.76f;
constexpr float GAZE_OMEGA = 23.0f, GAZE_ZETA = 0.80f;
constexpr float BLINK_CLOSE_OMEGA = 72.0f;
constexpr float BLINK_OPEN_OMEGA = 32.0f, BLINK_OPEN_ZETA = 0.58f;
constexpr float PHYSICS_STEP = 1.0f / 240.0f;
constexpr float MAX_DT = 0.10f;

// ---------- Rosto deskbot e dispositivos adicionais ----------
constexpr float MANUAL_GAZE_X = 70.0f, MANUAL_GAZE_Y = 42.0f;
constexpr float DIZZY_RAD_S = 2.4f;
constexpr uint32_t DIZZY_MS = 2000;
constexpr float PRIVACY_Y = 44.0f;
constexpr int BAND_X = 80, BAND_Y = 60, BAND_WIDTH = 306;
constexpr int IMU_HZ = 200;
constexpr float SHAKE_THRESH = 8.0f;

constexpr int PIN_AUDIO_MCLK = 42, PIN_AUDIO_BCLK = 9, PIN_AUDIO_WS = 45;
constexpr int PIN_AUDIO_DOUT = 8, PIN_AUDIO_DIN = 10, PIN_AUDIO_PA = 46;
constexpr uint32_t RECORD_MAX_MS = 15000, TAP_SILENCE_MS = 1400, TAP_NO_SPEECH_MS = 3500;
constexpr uint32_t BOT_TIMEOUT_MS = 180000;
constexpr uint32_t WIFI_ATTEMPT_MS = 8000, WIFI_RETRY_MS = 10000;
constexpr uint32_t BRIDGE_BACKOFF_MIN_MS = 1000, BRIDGE_BACKOFF_MAX_MS = 30000;
constexpr int WIFI_MAX_NETWORKS = 5;

// ---------- Serial ----------
constexpr uint32_t SERIAL_BAUD = 115200;
constexpr size_t SERIAL_MAX_LINE = 4096;   // Mesmo limite de envio do Pi
constexpr size_t SERIAL_POLL_BUDGET = 1024;
constexpr size_t TEXT_MAX = 255;

}  // namespace orbe
