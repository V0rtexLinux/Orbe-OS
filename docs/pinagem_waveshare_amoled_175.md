# Pinagem — Waveshare ESP32-S3-Touch-AMOLED-1.75 (SKU 31261)

**Versão:** 2.0 (2026-12-23 — Ciclo 18)  
**Status:** **Confirmado** para a variante padrão **SKU 31261** (header de 8 pinos com GPIO18 livre).  
**Fontes:** [HARDWARE_REFERENCE.md oficial (GitHub)](https://github.com/waveshareteam/ESP32-S3-Touch-AMOLED-1.75/blob/main/HARDWARE_REFERENCE.md), [LCDUltraPro](https://lcdultrapro.com/boards/waveshare-esp32s3-touch-amoled-1-75) e [documentação Waveshare](https://docs.waveshare.com/ESP32-S3-Touch-AMOLED-1.75) (confirmado no Ciclo 15 por `@Proxy`).

---

## 1. Mapa de GPIOs Internos (Fixos)

| Função | GPIO | Observação |
|---|---|---|
| Display CO5300 (QSPI) | GPIO4, 5, 6, 7, 12 (CS), 38 (SCLK), 39 (RESET) | Fixo no hardware/firmware (`pin_config.h`). Não reutilizar. |
| Touch CST9217 (I²C SDA / SCL) | GPIO15 (SDA) / GPIO14 (SCL) | Endereço I²C `0x5A`. |
| Touch CST9217 (INT / RESET) | GPIO11 (INT) / GPIO40 (RESET) | Leitura não bloqueante (`tap` < 700 ms, `long_press` ≥ 700 ms). |
| UART0 (Console / Debug) | GPIO43 (TX) / GPIO44 (RX) | Ponte serial principal com o Pi usa USB CDC (`/dev/ttyACM0`, 115200 bps). |

---

## 2. Header de Expansão de 8 Pinos (2,54 mm — SKU 31261)

| Pino (Header 8P) | Sinal / GPIO | Uso no Orbe-OS |
|---|---|---|
| **Pino 5** | `GPIO43 / U0TXD` | Livre / debug UART0 |
| **Pino 6** | `GPIO17` | Livre para expansão |
| **Pino 7** | **`GPIO18`** | **Botão de Emergência** (`INPUT_PULLUP`, ativo em `LOW`, capacitor 100 nF para GND) |
| **Pino 8** | `GPIO16` | Livre para expansão |

> **Atenção:** na variante `-G` (SKU 31264, com GNSS integrado), GPIO17 e GPIO18 podem estar roteados ao LC76G. O Orbe-OS utiliza a **variante padrão SKU 31261**, mantendo o **Pino 7 (`GPIO18`)** livre.

---

## 3. Botão de Emergência (Confirmado)

- **Pino:** **Pino 7 do header (`GPIO18`)**, configurado como `INPUT_PULLUP` com debounce em firmware (`60 ms`) e capacitor cerâmico de **100 nF** em paralelo para `GND`.
- **Comportamento:** ao detectar `LOW`, envia `{"event":"emergency","gpio":18}` para o Pi Zero 2 W, interrompendo imediatamente áudio, gravação PTT e navegação GPS ativa, além de sincronizar a tela em estado `emergency`.
