# Arquitetura Elétrica das Variações Modulares — Orbe-OS

**Responsável:** Volt (Eletrônica)  
**Data:** 2026-12-24  
**Base de referência:** `docs/arquitetura_eletrica.md` (v2.1) e `mecanica/parecer_carcaca_usuario.md`

---

## Resumo Comparativo

| Variação | Arquitetura Elétrica | Bateria | Corrente de Carga | Proteções Obrigatórias |
|---|---|---|---|---|
| **Orbe Relógio (Pulso)** | **Somente Waveshare ESP32-S3-Touch-AMOLED-1.75 (SKU 31261)** — *sem Pi Zero 2 W e sem IP5306* | LiPo 1S 3,7 V `500–600 mAh` com PCM + NTC (`~30 × 25 × 5,5 mm` `(PROVISÓRIO)`) | **≤ 300 mA** via AXP2101 onboard (`≤ 0,6C`) | PCM interno + **PTC 1,1 A** em série + Kapton + parede traseira `≥ 1,5 mm` + folga `≥ 0,5 mm` |
| **Orbe Dock de Mesa** | **Passiva (recebe o Orbe Pingente completo)** — passagem USB-C `5 V / 3 A` | Nenhuma na base (usa a do Pingente) | Gerenciada pelo IP5306 do Pingente (`2,1 A` máx. ou `≤ 1,0 A` se LiPo menor) | Cabo/extensor USB-C `20–22 AWG` (queda `< 150 mV` a 2 A) + **fendas de ventilação** sob Pi/IP5306 |
| **Orbe Clip (Lapela/Mochila)** | **Idêntica ao Orbe Pingente** (Pi Zero 2 W + SKU 31261 + IP5306) | LiPo 1S fina `≤ 5,5 mm` (`1000–1500 mAh`, carga/descarga `≥ 2C` ou carregador `≤ 1,0 A`) | `≤ 1C` da célula escolhida | **PTC 3,0 A (`RXEF300`)** + **chave ≥ 3 A** + barreira PETG `1,0 mm` + Kapton |

---

## 1. Orbe Relógio (Pulso)
- **Decisão:** usar **apenas a Waveshare SKU 31261** (ESP32-S3, Wi-Fi/BLE, dual mic + speaker, IMU QMI8658, RTC e PMIC **AXP2101** com conector `MX1.25 2P`). O Raspberry Pi Zero 2 W (`65 × 30 mm`) não cabe em caixa de pulso e dissipa calor contínuo incompatível com contato prolongado na pele.
- **Consumo estimado:**
  - Standby / uso leve (tela apagada, BLE/wake): `45–70 mA` `(PROVISÓRIO)` → **7–10 h**.
  - Tela AMOLED acesa + Wi-Fi/voz: `180–260 mA` (pico `~350 mA` com speaker) → **2–3 h**.
- **Nível lógico:** `3,3 V` nativo.
- **Segurança LiPo no pulso:**
  - Conferir polaridade do conector `MX1.25 2P` no multímetro antes de plugar (há baterias com fio vermelho/preto invertido).
  - Limitar carga no AXP2101 a **≤ 300 mA** para manter a carcaça abaixo de **38 °C** em contato com a pele.
  - Nunca comprimir a célula: prever **folga livre ≥ 0,5 mm** no compartimento da bateria.
- **Restrições para o `@Scratch`:** envelope interno para SKU 31261 (`Ø 50–52 mm`) + LiPo (`30 × 25 × 6,0 mm` com folga), acesso USB-C lateral para carga, encaixe de pulseira `22 mm`, parede traseira `≥ 1,5 mm` e lábio de vedação contra suor.

## 2. Orbe Dock de Mesa
- **Decisão:** base passiva sem bateria extra, apenas passagem mecânica/elétrica para **USB-C 5 V / 3 A** alimentando o Orbe Pingente encaixado.
- **Atenção térmica:** em uso contínuo (estudo/reunião) carregando a LiPo simultaneamente, o IP5306 pode ultrapassar `55 °C`.
- **Restrições para o `@Scratch`:** fendas de convecção na região traseira do Pi Zero 2 W e do IP5306; alinhamento exato com o rasgo USB-C da `carcaca_parte1.stl` (`Y = -28,0 mm`, abertura para corpo do plugue `≥ 13 × 7 mm`) e inclinação de `20°–30°`.

## 3. Orbe Clip (Lapela / Mochila)
- **Decisão:** mesma eletrônica e proteções do Orbe Pingente (`PTC 3,0 A RXEF300`, `chave ≥ 3 A`, barreira térmica `1,0 mm` + Kapton).
- **Clipe mecânico vs magnético:** preferir **clipe mecânico reforçado**. Ímãs de neodímio colados na traseira interferem no speaker da SKU 31261, no IMU e na antena do GPS NEO-6M. Se usar ímã, manter chapa de aço `0,5 mm` como blindagem externa e distância `≥ 8–10 mm` da LiPo/antena GPS.
- **Restrições para o `@Scratch`:** adaptar apenas a traseira da `carcaca_parte1.stl`, preservando cavidade `68,0 × 51,0 mm`, 4 torres M2.5, rasgo USB-C e peso total alvo `< 90 g`.

---

## 4. Orbe Relógio — Arquitetura Elétrica Vedada (Alvo IP65–IP67)

- **Carregamento sem rasgo USB-C exposto (recomendado):** substituir o acesso USB-C externo por **2 contatos metálicos/pogo vedados (`+5 V` e `GND`, espaçamento `6,0 mm`)** selados com epóxi na parede da caixa, ligados ao `VBUS/GND` do AXP2101 da SKU 31261 através de:
  - **Diodo Schottky `SS14` (`40 V / 1 A`, `Vf ≈ 0,35 V`)** em série no `+5 V` de entrada → impede retorno de corrente da bateria caso água ou suor fechem curto nos contatos externos (evita eletrólise na pele e descarga).
  - **PTC `1,0 A`** em série na entrada `VBUS` + **PTC `1,1 A`** em série no positivo da LiPo (`500–600 mAh`, carga limitada a `≤ 300 mA`).
  - *(Motivo de não usar indução Qi aqui: bobina + RX adicionam ~2,5–3,5 mm de espessura e 1–1,5 W de calor direto sobre a LiPo no pulso.)*
- **Proteção da PCB e LiPo:** aplicar **conformal coating acrílico** na SKU 31261 (mascarando tela, conector `MX1.25`, furo do mic e speaker); selar terminais do PCM da LiPo com **silicone neutro** (nunca acético).
- **Áudio à prova d'água:** furos acústicos pequenos (`Ø 2,0 mm` mic, `Ø 3,0 mm` speaker) com **membrana hidrofóbica ePTFE IP67 adesiva (`Ø 6–8 mm`)** colada por dentro.
- **Vedação mecânica (para o `@Scratch`):**
  - Remover o rasgo aberto do USB-C na parede externa e trocar por 2 furos seláveis `Ø 2,5 mm` (passo `6,0 mm`) para os contatos pogo + rebaixo interno para o diodo `SS14`.
  - Adicionar **canal de O-ring de silicone (seção `Ø 1,5 mm`)**: canal de `2,0 mm` de largura × `1,15 mm` de profundidade (`~23%` de compressão) no encaixe do `orbe_relogio_insert_rigido.stl` + rebaixo de `0,6 mm` para silicone neutro no vidro `Ø 45,0 mm`.
  - **Selagem FDM:** aplicar resina/epóxi fino por dentro da parede da caixa para fechar microporos entre camadas antes do teste de imersão sem eletrônica.

---

## 5. Orbe Core Modular — Encaixe Magnético (Core ↔ Dock de Mesa / Relógio)

### 5.1 Pinagem dos Contatos Magnéticos (2 Pinos — Energia 5 V)
| Pino | Função | Origem (Dock de Mesa) | Destino (Orbe Core / SKU 31261) | Fio / Cor | Proteção Obrigatória |
|---|---|---|---|---|---|
| **P1** | `+5 V` (`VBUS`) | Conector USB-C da base (`5 V / 1 A` mín.) | Pad `VBUS` do AXP2101 (SKU 31261) | `24 AWG` Vermelho | Dock: `PTC 1,0 A` + `TVS SMBJ5.0A` (5 V); Core: **Diodo Schottky `SS14` (`40 V / 1 A`, `Vf ≈ 0,35 V`)** + `PTC 1,0 A` em série |
| **P2** | `GND` | `GND` USB-C da base (pino **+0,5 mm** mais longo para *first-make/last-break*) | `GND` da SKU 31261 | `24 AWG` Preto | Referência comum; capacitor `10 µF (16 V) + 100 nF` no `VBUS` do Dock para amortecer *hot-plug* |

### 5.2 Geometria Elétrica e Blindagem Magnética (para o `@Scratch`)
- **Contatos pogo:** 2 pinos mola (Dock) acoplando em 2 pads planos banhados a ouro `Ø 2,5 mm` (traseira do Core), **passo `6,0 mm`**, rebaixados `0,3 mm` no Core para evitar curto acidental em superfícies metálicas.
- **Polaridade à prova de inversão:** 2 ímãs N52 (`Ø 6 × 2 mm` ou `Ø 8 × 2 mm`) dispostos em **polaridade assimétrica (`N-S` / `S-N`)** ao lado dos pinos — impede fisicamente encaixar invertido.
- **Blindagem da LiPo e IMU:** chapa de **aço carbono `0,5 mm`** atrás dos ímãs (lado interno do Core) e distância **≥ 8 mm** entre os ímãs e o speaker/IMU (`QMI8658`).
- **Corrente e temperatura:** carga via AXP2101 mantida em **≤ 300 mA** (`≤ 0,6C` para LiPo `500–600 mAh`), queda no `SS14` (`~0,35 V`) deixa `~4,65 V` no `VBUS` (dentro da faixa operacional de `4,5–5,5 V` do AXP2101) e dissipação `< 0,11 W`.
- **Verificação com multímetro antes de energizar:**
  1. Continuidade entre `P1` e `P2` no Core e no Dock: **circuito aberto (`> 100 kΩ`)**.
  2. Tensão nos pinos expostos do Core com LiPo ligada: **`0,00 V`** (confirma bloqueio de retorno pelo `SS14`).
  3. Tensão no Dock ligado ao USB-C: **`5,0 V ± 0,25 V`** com polaridade exata em `P1 (+)` e `P2 (-)`.

### 5.3 Integração do Fio Amarelo (NTC 10 kΩ da LiPo 602535) — Proteção Térmica
- **Pino escolhido na SKU 31261:** **`GPIO16` (Header 8 pinos, Pino 8 — `ADC2_CH5`)** — livre na revisão padrão (`I2S MCLK` real é `GPIO42`; `GPIO18` segue reservado para botão de emergência; `ADC1` (`GPIO1–10`) está 100% ocupado por SDMMC, QSPI AMOLED e I2S).
  - *Nota ESP32-S3:* `ADC2` funciona com Wi-Fi ativo via `adc_oneshot_read` com *retry* curto (mediana de 3 leituras a cada 5 s).
- **Circuito (divisor resistivo `3,3 V`):**
  - `3,3 V` (SKU 31261) → **Resistor `10 kΩ` (`1%`, `1/8 W` ou SMD `0805`)** → **`GPIO16`** → **Fio Amarelo (NTC `10 kΩ @ 25 °C`, `B ≈ 3950 K` `(PROVISÓRIO)`)** → **`GND` (Fio Preto)**.
  - **Filtro:** capacitor **`100 nF`** entre `GPIO16` e `GND`.
- **Limiares térmicos (meta de pele `< 38 °C`):**
  - **Normal:** `5 °C` a `37 °C` (`V_ADC ≈ 2,34 V` a `1,25 V`) → carga normal (`≤ 300 mA`).
  - **Alerta suave:** `≥ 38 °C` (`V_ADC ≤ 1,22 V`) → reduzir brilho/carga e avisar o usuário.
  - **Corte obrigatório de carga:** **`≥ 42 °C`** (`V_ADC ≤ 1,09 V`) ou **`≤ 0 °C`** (`V_ADC ≥ 2,53 V`) → desligar carga no **AXP2101 via I2C (`0x34`)** e exibir alerta térmico; só religar com histerese abaixo de **`36 °C`**.
  - **Falha de sensor (fio rompido ou curto):** `V_ADC > 3,15 V` ou `V_ADC < 0,15 V` → bloquear carga e sinalizar erro de NTC.
