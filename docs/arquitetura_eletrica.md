# Arquitetura Elétrica e Orçamento de Energia — Orbe-OS (Pingente IA)

Versão: 2.1 (2026-12-23 — Ciclo 21, alinhado a S45wifi power_save off)  
Responsável: `@Volt`  
Status: **Fechado e alinhado aos datasheets da Etapa 2 (`@Proxy`) e Firmware v2 (`@Japa`)**

---

## 1. Visão Geral e Resolução de Conflitos

### 1.1 Barramentos e Conflito de UART (Resolvido)
O Raspberry Pi Zero 2 W possui duas UARTs internas e uma porta USB OTG de dados. Com base em `board/pingente/config.txt`, `board/pingente/linux.fragment` (`CONFIG_USB_ACM=y`) e `app/screen_serial.py`, a divisão fica **sem conflitos**:

| Barramento / Interface | Recurso no Pi Zero 2 W | Periférico | Observação |
|---|---|---|---|
| **UART PL011** (`/dev/ttyAMA0`) | Interno (sem pinos externos) | Bluetooth (fone) | Mantido exclusivo para áudio BT estável. |
| **Mini-UART** (`/dev/ttyS0`) | GPIO15 (RXD, pino 10) / GPIO14 (TXD, pino 8) | GPS NEO-6M (GY-NEO6MV2) | `enable_uart=1` e `core_freq=250` no `config.txt`. TX do GPS → GPIO15 via resistor 1 kΩ. |
| **USB OTG (dados)** | Porta micro-USB `USB` | Waveshare ESP32-S3-Touch-AMOLED-1.75 (SKU 31261) | `screen_serial.py` usa `/dev/ttyACM0` (115200 bps). **Não disputa UART com o GPS.** |
| **CSI (22 pinos)** | Conector CSI estreito | Câmera CSI OV5647 5 MP | Cabo flat dedicado Pi Zero (22 pinos). `camera_auto_detect=1`. |
| **GPIO Digital (entrada)** | GPIO17 (pino 11) | Botão push-to-talk (PTT) | `gpio-key`, `active_low=1`, `gpio_pull=up`, debounce 100 nF. |
| **GPIO Digital (saída)** | GPIO27 (pino 13) | LED de status | `gpio-led`, `/sys/class/leds/pingente`, resistor 330 Ω (~3,9 mA). |

### 1.2 Nível Lógico
- **Todo o sistema opera em 3,3 V lógico** (Pi Zero 2 W, ESP32-S3, GPS NEO-6M).
- Os pinos GPIO do Pi Zero 2 W **não são tolerantes a 5 V**.
- **GY-NEO6MV2 (confirmado na Etapa 2)**: possui LDO 3,3 V embarcado. Deve ser alimentado com **`VCC = 5,0 V`** (evitando queda por *dropout* do LDO), enquanto o sinal **`TX` permanece em 3,3 V** (confirmar no multímetro antes de ligar ao GPIO15 e manter resistor série de **1 kΩ**).

### 1.3 Mapa de Pinos — Waveshare ESP32-S3-Touch-AMOLED-1.75 (Padrão, SKU 31261)
Conforme `firmware/orbe_screen_bridge/pin_config.h`:
- **Display CO5300 (QSPI)**: GPIO4, 5, 6, 7, 12 (CS), 38 (SCLK), 39 (RESET) — fixos.
- **Touch CST9217 (I²C `0x5A`)**: GPIO15 (SDA), GPIO14 (SCL), GPIO11 (INT), GPIO40 (RESET) — fixos.
- **UART0**: GPIO43 (TX) / GPIO44 (RX) — console/debug.
- **Botão de emergência**: **GPIO18** (`INPUT_PULLUP`, acionado em LOW, debounce 100 nF + 60 ms em firmware) — livre e confirmado na variante padrão SKU 31261.

---

## 2. Diagrama ASCII Ponto a Ponto

```text
                       [USB-C Carga 5V]
                              |
                              v
+------------------+   +---------------------+   +-----------+   +-------------+
| LiPo 1S 2500mAh  |   | Módulo IP5306 USB-C |   | PTC 3,0 A |   | Chave Geral |
| 3,7V 2C c/ PCM   |==>| (Carregador 2,1A +  |==>| (RXEF300) |==>|   >= 3 A    |
| (22 AWG)         |   |  Boost 5V / 2,4A +  |   +-----------+   +------+------+
+------------------+   |  Power-Path)        |                          |
                       +----------+----------+                          |
                                  | GND (Estrela, 22 AWG)               | +5V (22 AWG)
                                  v                                     v
      =========================================================================
      BARRAMENTO 5V / GND EM ESTRELA  (C_bulk = 470uF/16V + 100nF junto ao Pi)
      =========================================================================
         |                         |                              |
         | (22 AWG)                | (22 AWG)                     | (26 AWG)
         v                         v                              v
+--------------------+    +--------------------+       +---------------------+
| Raspberry Pi       |    | Waveshare ESP32-S3 |       | GPS GY-NEO6MV2      |
| Zero 2 W           |    | Touch-AMOLED 1.75" |       | VCC = 5V (LDO 3,3V) |
|                    |    | (SKU 31261)        |       | + 10uF // 100nF     |
| USB OTG (D+/D-) <=========> USB-C (D+/D-)    |       |                     |
|   (/dev/ttyACM0)   |    |   (115200 bps)     |       | TX (3,3V) --[1kΩ]---+
|                    |    |                    |       +---------------------+
| GPIO15 (RXD, P10) <--------------------------------------------------------+
| GPIO17 (PTT, P11) ------+--[Botão PTT]-- GND    (100nF // botão)
| GPIO27 (LED, P13) ------+--[330Ω]--|>|-- GND    (LED Status ~3,9mA)
| CSI (22 pinos) =========> Câmera OV5647 5MP
+--------------------+    | GPIO18 (EMERG) ----+--[Botão Emerg.]-- GND (100nF)
                          +--------------------+
```

> **Nota anti-back-powering**: ao conectar o ESP32-S3 ou o Pi ao PC para gravação/debug, **desligar a chave geral** (ou usar cabo USB com linha +5V isolada / diodo Schottky **SS34** em série no ramo de alimentação externa) para evitar conflito entre o 5 V do IP5306 e o 5 V da porta USB do PC.

---

## 3. Tabela de Ligações (Origem → Destino)

| Origem (Módulo / Pino) | Destino (Módulo / Pino) | Função / Sinal | Tensão | Cor do Fio | Bitola | Proteção / Componente |
|---|---|---|---|---|---|---|
| Bateria LiPo 1S (`+`) | IP5306 (`BAT+`) | Alimentação bateria | 3,0–4,2 V | Vermelho | 22 AWG | PCM interno da célula + **PTC 3,0 A (RXEF300)** próximo ao `+` |
| Bateria LiPo 1S (`-`) | IP5306 (`BAT-`) | Retorno bateria | 0 V | Preto | 22 AWG | — |
| IP5306 (`VOUT+ 5V`) | Chave Geral (Term. 1) | Corte do barramento 5 V | 5,0–5,1 V | Vermelho | 22 AWG | Chave deslizante/tátil **≥ 3 A** |
| Chave Geral (Term. 2) | Nó Estrela `+5V` | Distribuição 5 V | 5,0–5,1 V | Vermelho | 22 AWG | — |
| IP5306 (`GND`) | Nó Estrela `GND` | Retorno comum | 0 V | Preto | 22 AWG | — |
| Nó Estrela `+5V` / `GND` | Pi Zero 2 W (`5V` P2 / `GND` P6) | Alimentação Pi | 5,0–5,1 V | Vermelho / Preto | 22 AWG | **470 µF (10–16 V) + 100 nF** em paralelo junto ao Pi |
| Nó Estrela `+5V` / `GND` | ESP32-S3 (`5V` / `GND`) | Alimentação tela | 5,0–5,1 V | Vermelho / Preto | 22 AWG | **100 nF** local; ver nota anti-back-powering |
| Pi Zero 2 W (`USB` OTG D+/D-) | ESP32-S3 (`USB-C` D+/D-) | Ponte serial (`/dev/ttyACM0`) | 3,3 V diff | Verde / Branco | Cabo USB curto | Sem 5 V paralelo quando ligado ao PC |
| Nó Estrela `+5V` / `GND` | GPS GY-NEO6MV2 (`VCC` / `GND`) | Alimentação GPS (LDO 3,3 V) | 5,0 V | Laranja / Preto | 26 AWG | **10 µF + 100 nF** junto ao GPS |
| GPS GY-NEO6MV2 (`TX`) | Pi Zero 2 W (`GPIO15` / P10) | Dados NMEA (`/dev/ttyS0`) | 3,3 V | Amarelo | 28 AWG | Resistor série **1 kΩ** (proteção alimentação assimétrica) |
| Pi Zero 2 W (`GPIO17`, P11) | Botão PTT (Term. 1) | Push-to-talk (`active_low`) | 3,3 V | Azul | 28 AWG | Capacitor **100 nF** entre GPIO17 e GND (debounce) |
| Botão PTT (Term. 2) | Pi Zero 2 W (`GND`, P14) | Retorno PTT | 0 V | Preto | 28 AWG | — |
| Pi Zero 2 W (`GPIO27`, P13) | Resistor **330 Ω** → Ânodo LED | LED de status | 3,3 V | Verde | 28 AWG | Resistor **330 Ω (1/8 W ou 1/4 W)** limita a ~3,9 mA |
| Cátodo LED | Pi Zero 2 W (`GND`, P20) | Retorno LED | 0 V | Preto | 28 AWG | — |
| Pi Zero 2 W (`CSI` 22p) | Câmera OV5647 5 MP | Vídeo/foto | 3,3 V | Cabo flat FFC | — | Afastar cabo flat da antena Wi-Fi/GPS |
| ESP32-S3 (`GPIO18`) | Botão Emergência (Term. 1) | Emergência (`INPUT_PULLUP`) | 3,3 V | Roxo | 28 AWG | Capacitor **100 nF** entre GPIO18 e GND (debounce) |
| Botão Emergência (Term. 2) | ESP32-S3 (`GND`) | Retorno emergência | 0 V | Preto | 28 AWG | — |

---

## 4. Orçamento de Energia e Plano de Economia em Standby (Meta > 5 h)

> **Decisão de arquitetura (Ciclo 19 / Ciclo 21):** `S45wifi` mantém `iw dev wlan0 set power_save off` de forma fixa para evitar engasgos no áudio Bluetooth compartilhado do chip CYW43436 no Pi Zero 2 W. O orçamento abaixo reflete **esse cenário real** (sem `power_save on` no Wi-Fi) e compensa os `+40–60 mA` com mitigações de baixo risco que não afetam o áudio BT.

### 4.1 Consumo Ativo vs. Standby (Barramento 5 V)

| Subsistema | Pico (Ativo Máx.) | Médio (Conversa/Uso) | Standby Sem Mitigações (`power_save off`) | Standby Mitigado (`power_save off`) | Como atinge o Standby Mitigado |
|---|---|---|---|---|---|
| Raspberry Pi Zero 2 W | 950 mA | 400 mA | 230 mA | **200 mA** | `wlan0 power_save off` mantido; **HDMI desativado** (`-22 mA`) + **LED ACT desligado** (`-6 mA`) + CPU idle. |
| Câmera CSI OV5647 | 200 mA | 50 mA | 0 mA | **0 mA** | Desligada fora do comando `olhar_camera`. |
| Waveshare ESP32-S3 AMOLED 1.75" | 350 mA | 150 mA | 45 mA | **25 mA** | **Modo Sono** (`60 s`, brilho `18`, fundo preto) + redução de clock para `80 MHz` em sleep / tela `0` após 5 min (`-20 mA`). |
| GPS GY-NEO6MV2 | 67 mA | 47 mA | 35 mA | **15 mA** | Modo *Power Save* UBX (`PSMCT`, atualização reduzida em repouso: `-20 mA`). |
| LED de status + perdas | 15 mA | 10 mA | 5 mA | **5 mA** | LED apagado em repouso. |
| **TOTAL NO BARRAMENTO 5 V** | **~1,58 A (~7,9 W)** | **~657 mA (~3,3 W)** | **~315 mA (~1,58 W)** | **~245 mA (~1,23 W)** | **Ganho líquido de ~70 mA (~0,35 W) mantendo BT estável.** |

### 4.2 Dimensionamento e Autonomia (LiPo 1S 2500 mAh / 9,25 Wh + IP5306 η ≈ 88%)
- **Energia útil na saída 5 V**: `9,25 Wh × 0,88 ≈ 8,14 Wh`.
- **Uso contínuo pesado** (100% ativo, `3,3 W`): `8,14 / 3,3 ≈ 2,4 h`.
- **Uso intermitente real (15% ativo a 3,3 W + 85% em Standby)**:
  - **Sem mitigações (`wlan0 power_save off`, standby `1,58 W`)**: potência média `~1,84 W` → **~4,4 horas** *(abaixo da meta de 5 h)*.
  - **Com mitigações de baixo risco (standby `1,23 W`)**: potência média `~1,54 W` → **~5,3 horas** *(atinge a meta > 5 h mantendo `wlan0 power_save off` e áudio BT estável)*.
- **Margem do Boost IP5306 (2,4 A)**: `2,4 A / 1,58 A = 1,52` (**+52% de margem** sobre o pico).
- **Corrente de pico na LiPo (a 3,3 V)**: `7,9 W / (3,3 V × 0,88) ≈ 2,72 A` → coberta pela LiPo 2500 mAh 2C (5 A) e pelo **PTC 3,0 A (RXEF300)**.

### 4.3 Ações Práticas de Baixo Risco para Garantir > 5 h (Sem `power_save on` no Wi-Fi)
1. **Não ativar `wlan0 power_save on`**: manter `iw dev wlan0 set power_save off` em `S45wifi` para proteger o áudio Bluetooth no CYW43436.
2. **Desativar saída HDMI no boot (`board/pingente/config.txt`)**: usar `dtoverlay=vc4-kms-v3d,nohdmi` (ou desligar o barramento HDMI no boot) → economia de **~20–25 mA** (`+0,30 h` de autonomia intermitente).
3. **Desligar LED `ACT` onboard do Pi Zero 2 W (`board/pingente/config.txt`)**: adicionar `dtparam=act_led_trigger=none` e `dtparam=act_led_activelow=off` → economia de **~5–8 mA** (`+0,08 h`).
4. **Otimizar Modo Sono no ESP32-S3 (`firmware/orbe_screen_bridge/orbe_screen_bridge.ino`)**: manter `SLEEP_TIMEOUT_MS = 60000` (brilho `18`), reduzir clock da CPU para `80 MHz` durante `sleep` (retornando a `240 MHz` no `wakeUp()`) e opcionalmente zerar brilho (`0`) após 5 min sem interação → economia de **~20 mA** (`+0,25 h`).
5. **GPS GY-NEO6MV2 em *Power Save* (`UBX-CFG-RXM` / `PSMCT`)**: opcional se `TX` do Pi (`GPIO14`) também for ligado ao `RX` do GPS em bancada → economia de **~20 mA** (`+0,25 h`). *(Nota: mesmo sem o passo 5 — ou seja, apenas com HDMI off + LED ACT off + ESP32-S3 80 MHz em sleep — o standby cai para **~265 mA / ~1,33 W** e a autonomia já bate **~5,0 horas**.)*

---

## 5. Valores Numéricos de Componentes Passivos e Proteções

| Componente | Valor | Especificação | Motivo |
|---|---|---|---|
| Resistor LED status | **330 Ω** | 1/8 W ou 1/4 W, 5% | Limita corrente do GPIO27 (3,3 V) a ~3,9 mA. |
| Resistor série GPS TX | **1 kΩ** | 1/8 W, 5% | Protege GPIO15 contra corrente parasita. |
| Capacitor debounce PTT | **100 nF** | Cerâmico X7R, ≥ 16 V | Filtra repique mecânico em GPIO17. |
| Capacitor debounce Emergência | **100 nF** | Cerâmico X7R, ≥ 16 V | Filtra repique mecânico em GPIO18. |
| Capacitor bulk 5 V (Pi) | **470 µF** | Eletrolítico low-ESR, 10–16 V | Absorve transientes do Pi Zero 2 W evitando *undervoltage*. |
| Capacitores desacoplamento | **100 nF** (×3) | Cerâmico X7R, ≥ 16 V | Filtragem de ruído no Pi, ESP32-S3 e GPS. |
| Capacitor filtro GPS | **10 µF** | Cerâmico/eletrolítico, ≥ 10 V | Estabiliza alimentação RF do GY-NEO6MV2. |
| Fusível rearmável | **PTC 3,0 A** | RXEF300 (Hold 3,0 A / Trip 6,0 A) | Proteção contra curto sem disparo falso no pico de 2,72 A. |
| Diodo anti-back-powering (opcional) | **SS34** | Schottky 3 A, 40 V | Impede retorno de corrente com fonte externa. |

---

## 6. Verificação com Multímetro e Segurança de Lítio

1. **Antes de ligar a LiPo**: medir continuidade `5V ↔ GND` e `3V3 ↔ GND` (> 50 Ω); conferir polaridade do conector JST-PH da LiPo (`+` vermelho / `-` preto) no multímetro.
2. **Energização gradual em 4 etapas**:
   - **A**: Bateria + IP5306 + PTC + chave (sem placas) → medir `5,00–5,15 V`.
   - **B**: Ligar GPS GY-NEO6MV2 em 5 V → medir pino `TX` (confirmar `≤ 3,3 V`) antes de conectar ao GPIO15.
   - **C**: Ligar Pi Zero 2 W sem tela → confirmar `≥ 4,85 V` no pino 2 durante o boot.
   - **D**: Conectar ESP32-S3 e câmera → monitorar temperatura por 10 min (parar se LiPo > 45 °C).
3. **Segurança vestível**: célula obrigatória com PCM integrado; parede rígida + isolamento térmico entre LiPo e Pi Zero 2 W; nunca carregar sem supervisão na bancada.
