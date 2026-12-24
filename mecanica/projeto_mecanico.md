# Projeto Mecânico e Modelagem 3D — Orbe-OS (Pingente IA)

Versão: 2.0 (2026-12-23 — Ciclo 17, medidas confirmadas `@Proxy`)  
Responsável: `@Scratch`  
Unidades: **mm** | Folga padrão DFM: **0,2 mm**

## Arquivos em `~/robotica/Orbe-OS/mecanica/`
- **Peça principal (para carcaça existente do usuário)**: `berco_interno_universal.scad` (`67,0 × 58,0 × 15,4 mm`, PETG)
- **Carcaça completa (backup parametrizado)**: `orbe_pendant.scad` (`74,0 × 96,0 × 29,0 mm`, `screen_od = 52,0 mm (PROVISÓRIO)` — conferir no paquímetro antes de imprimir)
- **Pré-visualização técnica (backup)**: `preview_orbe_pendant.png`

---

## 1. Berço Interno Universal (`berco_interno_universal.scad` — Peça Principal)

Como o usuário já possui a carcaça externa, o projeto mecânico principal é o **berço interno modular com barreira térmica** para acomodar a eletrônica com segurança dentro da carcaça existente:

- **Envelope do berço**: **`67,0 × 58,0 × 15,4 mm`** (base PETG `2,4 mm` + torres M2.5 `4,0 mm` (furos cegos a partir de `z = 1,0 mm`, sem varar para `-Z`) / berço IP5306 `4,0 mm` em `+Z` + aba de contenção da LiPo `6,5 mm` em `-Z`).
- **Face `+Z` (zona eletrônica / ventilada)**:
  - **Raspberry Pi Zero 2 W** (`65 × 30 × 5 mm`): 4 torres M2.5 (`58 × 23 mm`, altura `3,5 mm` para colchão de ar sob a placa), ocupando `Y = -2,5` a `+27,5 mm`.
  - **Módulo IP5306 / MH-CD42 confirmado** (`25 × 16 × 5 mm`, `3 g`): berço dedicado com folga `0,2 mm` (`25,4 × 16,4 mm`) em `X = +14,0 mm, Y = -15,5 mm` (**folga de `4,8 mm`** até o Pi Zero 2 W) e recorte inferior de `12 mm` para o conector USB-C.
  - **Passagem do header Waveshare (8 pinos, pino 7 = `GPIO18`)**: recorte lateral passante de `3 × 16 mm` na borda esquerda (`X = -33,5..-30,5 mm`, 100% fora da projeção da LiPo).
- **Face `-Z` (compartimento isolado da bateria)**:
  - **Parede térmica rígida de `2,4 mm` em PETG** (sólida sobre a célula) separando o Pi Zero 2 W e o IP5306 da bateria.
  - **LiPo 1S 2500 mAh 2C Rontek confirmada** (`54 × 50 × 9 mm`, `50 g`): berço `54,8 × 50,8 mm` (folga para EVA `0,4 mm`, sem compressão), com alívio superior de `18 × 5 mm` para os fios **22 AWG + PTC 3,0 A** e 4 rasgos laterais (`2,4 × 8 mm`) para abraçadeiras.

---

## 2. Tabela de Massas Atualizada (Pós-Ciclo 15)

| Item | Massa | Fonte / Status |
|---|---:|---|
| Raspberry Pi Zero 2 W | `11 g` | Confirmado (`@Proxy`) |
| Waveshare ESP32-S3-Touch-AMOLED-1.75 (SKU 31261) | `~25 g` | Estimativa `(PROVISÓRIO)` |
| Bateria LiPo 1S 2500 mAh 2C (Rontek) | `50 g` | Confirmado (`@Proxy`) |
| GPS GY-NEO6MV2 + antena cerâmica | `22 g` | Confirmado (`@Proxy`, margem conservadora) |
| Câmera CSI OV5647 | `4 g` | Confirmado (`@Proxy`) |
| Módulo Carregador/Boost IP5306 / MH-CD42 | `3 g` | Confirmado (`@Proxy`) |
| **Subtotal Eletrônica** | **`~115 g`** | — |
| Berço Interno Universal (`berco_interno_universal.scad`, PETG ~11 cm³) | `~14 g` | Peça principal |
| Ferragens internas (4× M2.5×6 + EVA 1 mm + abraçadeiras) | `~3 g` | — |
| **Total Conjunto Interno (para carcaça existente)** | **`~132 g`** | **+ massa da carcaça do usuário** |
| *Backup completo (`orbe_pendant.scad` PETG ~42 g + 4× M3×16 ~6 g)* | *`~163 g`* | *Somente se optar por imprimir carcaça nova* |

---

## 3. Fabricação (Impressão 3D / DFM) e Montagem

- **Material obrigatório**: **PETG** (Tg ~80 °C) ou **ABS/ASA**. **Não usar PLA** (amolece perto da temperatura de carga do Pi Zero 2 W + IP5306).
- **Parâmetros**: bico `0,4 mm`, camada `0,2 mm`, 4–6 perímetros (paredes ≥ `2,4 mm`), preenchimento `25%` giroide, impressão plana sem suportes.
- **Montagem resumida**:
  1. Colar fita/EVA `0,4–1 mm` no fundo do berço `-Z` e acomodar a LiPo `54 × 50 × 9 mm` sem dobrar ou comprimir; passar os fios `22 AWG` + **PTC 3,0 A** pelo alívio superior de `18 mm`.
  2. Parafusar o Pi Zero 2 W nas 4 torres M2.5 (`+Z`) e encaixar o módulo IP5306 (`25 × 16 × 5 mm`) no berço inferior direito.
  3. Passar o chicote do header de 8 pinos da Waveshare (`GPIO18` no pino 7) pelo rasgo de `16 × 6 mm` e prender os fios nos rasgos laterais com abraçadeiras.
  4. Alojar o conjunto dentro da carcaça existente garantindo ventilação sobre o Pi Zero 2 W e face livre para a antena cerâmica do GPS.
