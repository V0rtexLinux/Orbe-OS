# Passo a Passo de Posicionamento, Soldagem e Segurança — Orbe Core + Dock de Mesa

**Responsável:** Volt (Eletrônica)  
**Para integração no guia:** `docs/guia_montagem_carcaca.docx` (`@Probe`)  
**Imagem do passo de soldagem:** `/home/box/agent-data/agents/5cbd32d6-57ed-48f3-b15d-c84c6d38da66/attachments/20677072c0cf56fb0d48adee8fc9db41b60361a9c387a80a3f2865e3a6cf1841.jpg`

---

## 1. O que JÁ vem soldado na placa (NÃO mexer com ferro de solda)
Os novos módulos de software (`memoria_episodica.py`, `orbe_vivo.py` e `plugins_hotswap.py`) usam hardware **já integrado de fábrica** na **Waveshare ESP32-S3-Touch-AMOLED-1.75 (SKU 31261)**:
- **IMU 6 eixos `QMI8658`** (gestos `double_tap`, `wrist_flick`, `dock_rest`, `pick_up`).
- **Tela AMOLED circular `466×466` + Touch `CST9217`** (olhos `#FFFFFF` e micro-expressões).
- **Áudio onboard** (microfones duplos `ES7210` + codec/amp `ES8311`).
- **PMIC carregador `AXP2101`**, **RTC `PCF85063`**, **Wi-Fi/BLE**, Flash/PSRAM e conector **`MX1.25 2P`**.

> **Resumo:** não é necessário soldar nenhum sensor novo na placa SKU 31261. A soldagem manual é exclusiva para o **sistema de carga magnética (pogo pins + proteções)** do Orbe Core e do Dock de Mesa.

---

## 2. Alertas de Segurança Obrigatórios (Antes de Ligar o Ferro)
1. **LiPo 100% DESCONECTADA:** nunca solde, corte fios ou aqueça qualquer componente com a bateria LiPo plugada ou próxima ao ferro de solda.
2. **Ferro de solda (`320–350 °C`):** use em ambiente ventilado (não inale fumaça de fluxo/estanho), mantenha o ferro no suporte quando não estiver em uso e não encoste na carcaça TPU/PETG.
3. **Isolamento obrigatório:** cubra todas as soldas do `SS14`, `PTC` e emendas com **fita Kapton** ou termo-retrátil antes de fechar o `orbe_relogio_insert_rigido.stl`.
4. **Teste de vedação antes da eletrônica:** faça o teste de água (papel absorvente seco) na cápsula **vazia**, sem placa e sem LiPo.

---

## 3. Passo a Passo de Posicionamento e Soldagem

### Passo A — Soldagem das Proteções no Orbe Core (`orbe_relogio_insert_rigido.stl`)
1. **Posicionamento dos pads pogo:** encaixe os **2 pads planos `Ø 2,5 mm` (passo `6,0 mm`)** na traseira do insert rígido, rebaixados `0,3 mm`, e fixe/sele por trás com epóxi fino.
2. **Linha `+5 V` (`P1`, fio `24 AWG` Vermelho):** solde o fio do pad `P1` em série com o **`PTC 1,0 A` SMD** e depois no **ânodo do diodo Schottky `SS14` (`40 V / 1 A`)**. Solde o **cátodo (lado da faixa)** do `SS14` ao pad **`VBUS`** da SKU 31261.
3. **Linha `GND` (`P2`, fio `24 AWG` Preto):** solde o fio do pad `P2` direto ao pad **`GND`** da SKU 31261.
4. **Acomodação sem somar altura:** posicione `SS14` + `PTC 1,0 A` + fios na **meia-lua lateral ao lado da LiPo** (`≤ 2,5 mm` de altura), nunca empilhados sobre a bateria.
5. **Proteção da LiPo:** solde o **`PTC 1,1 A`** em série no fio positivo da LiPo (`500–600 mAh`), isole com Kapton e deixe **≥ 0,5 mm** de folga livre ao redor da célula.
6. **Blindagem magnética:** fixe a **chapa de aço carbono `0,5 mm`** atrás dos 2 ímãs N52 assimétricos (`N-S` / `S-N`), mantendo **≥ 8 mm** de distância do speaker e do `QMI8658`.

### Passo B — Soldagem do Circuito do Dock de Mesa (`orbe_dock_mesa.stl`)
1. **Posicionamento dos pogo pins:** instale os **2 pogo pins com mola (passo `6,0 mm`)**, deixando o pino **`P2 (GND)` `+0,5 mm` mais longo** (*first-make/last-break* para *hot-plug* seguro).
2. **Proteção de entrada `5 V`:** entre o conector USB-C (`5 V / 1 A` mín.) e os pogo pins, solde:
   - **`PTC 1,0 A`** em série no fio `+5 V` (`24 AWG` Vermelho) até `P1`.
   - **Diodo `TVS SMBJ5.0A` (5 V)** em paralelo entre `+5 V` e `GND` (faixa/cátodo no `+5 V`).
   - **Capacitores `10 µF (16 V)` + `100 nF`** em paralelo entre `+5 V` e `GND` próximos aos pogo pins.
3. **Ímãs de alinhamento:** fixe os 2 ímãs N52 em polaridade oposta/casada com o Core para bloquear encaixe invertido.

---

## 4. Conferência Obrigatória no Multímetro (ANTES de Ligar ou Acoplar)
| # | Medição no Multímetro | Valor Esperado | Ação se Falhar |
|---|---|---|---|
| **1** | Continuidade `P1 ↔ P2` (Core e Dock desligados) | **Circuito aberto (`> 100 kΩ`)** | Revisar soldas; há curto-circuito |
| **2** | Polaridade do conector `MX1.25 2P` da LiPo | **`+3,7 V` no vermelho / `GND` no preto** | Inverter pinos no conector antes de plugar na SKU 31261 |
| **3** | Tensão nos pads externos `P1/P2` do Core (LiPo plugada) | **`0,00 V`** | Conferir sentido do `SS14` (faixa deve apontar para o `VBUS`) |
| **4** | Tensão nos pogo pins do Dock (USB-C ligado) | **`5,0 V ± 0,25 V`** (`P1 +`, `P2 -`) | Desligar USB-C e corrigir polaridade antes de acoplar o Core |
