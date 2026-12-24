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
