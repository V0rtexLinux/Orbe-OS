# Guia Passo a Passo de Montagem — Orbe-OS na Carcaça Real do Usuário

**Versão:** 1.1 (2026-12-24 — Blueprint 2D + Alerta Elétrico IP5306/LiPo)  
**Responsáveis:** `@Probe` (redação, segurança e critérios de validação), `@Scratch` (inspeção mecânica dos STLs), `@Volt` (arquitetura elétrica v2.1)  
**Arquivos de referência:**
- `mecanica/carcaca_usuario/carcaca_parte1.stl` (Base / tampa traseira)
- `mecanica/carcaca_usuario/carcaca_parte2.stl` (Frontal / janela da tela + alça)
- `mecanica/parecer_carcaca_usuario.md`
- `mecanica/carcaca_usuario/blueprint_2d_carcaca.png` (Blueprint 2D ortogonal em alta resolução)
- `mecanica/carcaca_usuario/blueprint_2d_carcaca.svg` (Blueprint 2D vetorial escalável)
- `docs/arquitetura_eletrica.md` (v2.1)
- `docs/plano_testes_seguranca.md` (v2.71)

---

## 1. Medidas Reais da Carcaça e Alertas de Compatibilidade

### Blueprint 2D Ortogonal — Estilo Fusion 360 / ISO (Parte 1 e Parte 2: Vistas Superior XY, Frontal XZ e Lateral YZ)
![Blueprint 2D da Carcaça do Usuário](../mecanica/carcaca_usuario/blueprint_2d_carcaca.png)
*Versão vetorial escalável: [`blueprint_2d_carcaca.svg`](../mecanica/carcaca_usuario/blueprint_2d_carcaca.svg)*

| Característica | `carcaca_parte1.stl` (Base) | `carcaca_parte2.stl` (Frontal) | Conjunto Fechado |
|---|---|---|---|
| Dimensão externa (X × Y × Z) | `73,0 × 56,0 × 14,0 mm` | `73,0 × 62,0 × 15,5 mm` (corpo `56,0` + alça `6,0 mm`) | `73,0 × 62,0 × 26,7 mm` |
| Cavidade interna útil (X × Y) | `68,0 × 51,0 mm` | `68,0 × 51,0 mm` | `68,0 × 51,0 mm` |
| Altura interna livre (Z) | `8,8 mm` até o degrau (`11,2 - 2,4`) | `13,9 mm` até a borda (`15,5 - 1,6`) | **`22,7 mm` úteis** |
| Recursos integrados | 4 torres M2.5 (`58,0 × 23,0 mm`, vão `6,2 mm` sob a placa), rasgo USB-C `10,0 × 4,3 mm` (`Y = -28,0 mm`), rasgo lateral (`X = +36,5 mm`) | Janela circular `Ø 45,0 mm` com anel interno `4,0 mm` (`z = 1,6..5,6 mm`), alça `14,0 × 6,0 × 5,0 mm` | Encaixe macho/fêmea por pressão (folga radial `0,20 mm`) |

### Pontos Críticos (Ler Antes de Começar)
1. **NÃO usar `mecanica/berco_interno_universal.scad`:** o berço (`67,0 × 58,0 × 15,4 mm`) excede a cavidade em Y por `7,0 mm` e é dispensável porque `carcaca_parte1.stl` já possui as 4 torres M2.5 exatas do Raspberry Pi Zero 2 W (`58,0 × 23,0 mm`).
2. **Atenção máxima à bateria LiPo 1S 2500 mAh (`54 × 50 × 9 mm`):**
   - **Em Y:** sobram apenas `0,5 mm` por lado (`51,0 - 50,0 = 1,0 mm`). Meça a célula real com paquímetro; **nunca force, dobre ou comprima a LiPo**.
   - **Em Z (bloqueador de empilhamento):** o empilhamento completo (`Pi Zero 2 W sobre torres de 6,2 mm` + `barreira térmica 1,0 mm` + `LiPo 9,0 mm` + `Waveshare ~10 mm`) soma `~27–30 mm` contra **`22,7 mm` livres**.
   - **Opções aprovadas antes de fechar:**
     - **Opção A (recomendada com restrição elétrica do `@Volt`):** usar LiPo 1S mais fina (`≤ 5,5 mm`, ex. 1000–1500 mAh com PCM) sob o Pi com barreira térmica PETG `1,0 mm` + fita Kapton.
       - **ALERTA CRÍTICO DE CARGA (`IP5306 = 2,1 A`):** `2,1 A` ultrapassa `1C` em células de `1000–1500 mAh` (risco real de aquecimento/inchamento). **Só use célula `1000–1500 mAh` se o datasheet confirmar carga ≥ `2C` e descarga ≥ `2C` (com PCM interno)**, ou substitua o carregador por um limitado a **≤ `1C` (`1,0 A`)**.
       - **Impacto na autonomia** (`wlan0 power_save off`, `~265 mA` médio em 5 V): cai de `~5,0 h` (`2500 mAh`) para **`~2,0 h` (`1000 mAh`)** ou **`~3,0 h` (`1500 mAh`)**.
       - **Proteções inegociáveis:** manter **PTC 3,0 A (`RXEF300`)** + **chave geral ≥ 3 A** em série no positivo da bateria e nunca comprimir a célula; ou
     - **Opção B:** confirmar no paquímetro a espessura real da Waveshare SKU 31261 `(AGUARDA: medição física da tela em mãos)` e rebaixar a montagem do Pi (sem as torres de `6,2 mm`, apoiado em isolante rígido `1,5 mm`).
3. **Câmera CSI OV5647:** os STLs não possuem abertura para a lente. Se for instalar a câmera, abrir furo `Ø 8,5 mm` na tampa escolhida antes da montagem elétrica `(PENDENTE: decisão do usuário sobre furar a tampa ou manter sem câmera)`.

---

## 2. Ferramentas e Materiais Necessários

- **Ferramentas:** multímetro digital (continuidade e tensão DC), paquímetro, ferro de solda com temperatura controlada, alicate de corte/descascador, chave Phillips/Allen M2.5, termo-retrátil.
- **Fixação e isolamento:** 4× parafusos `M2.5 × 5 mm`, folha isolante rígida (`PETG 1,0 mm`, PVC ou FR4 fino), fita **Kapton**, espuma **EVA `1,0 mm`** (borda da tela), fita dupla face VHB.
- **Proteção elétrica obrigatória (`@Volt`):**
  - Fusível rearmável **PTC 3,0 A (`RXEF300`)** próximo ao polo `+` da LiPo.
  - **Chave geral ≥ 3 A** em série na saída `+5 V` do IP5306/MH-CD42.
  - Capacitores de desacoplamento: **470 µF (10–16 V) low-ESR + 100 nF** junto ao Pi Zero 2 W; **100 nF** junto ao ESP32-S3; **10 µF + 100 nF** junto ao GPS; **100 nF** em paralelo nos botões PTT e Emergência.
  - Resistores: **1 kΩ** em série no `TX` do GPS → `GPIO15`; **330 Ω** no LED de status (`GPIO27`).
- **Fiação:** **22 AWG** (alimentação LiPo, IP5306, barramento 5 V / GND em estrela), **26 AWG** (alimentação GPS), **28 AWG** (sinais GPIO, botões e LED).

---

## 3. Checklist de Segurança (Obrigatório Antes da 1ª Energização)

> **Regra de ouro:** não conecte a bateria LiPo até concluir todos os testes de bancada com fonte externa 5 V limitada em corrente.

- [ ] **Inspeção visual da LiPo:** célula sem amassados, perfurações, inchamento ou fios desencapados; tensão em aberto entre `3,6 V` e `4,2 V`.
- [ ] **PTC 3,0 A (`RXEF300`)** instalado o mais próximo possível do terminal `+` da bateria, isolado com termo-retrátil.
- [ ] **Chave geral ≥ 3 A** instalada na posição **DESLIGADA (OFF)** antes de qualquer conexão.
- [ ] **Teste de continuidade (multímetro em modo bip, SEM energia):**
  - `BAT+` ↔ `BAT-`: **sem curto** (circuito aberto / alta impedância).
  - `+5V estrela` ↔ `GND estrela`: **sem curto** (resistência > `100 Ω` após carregar capacitores).
  - `3,3 V` do Pi ↔ `GND`: **sem curto**.
- [ ] **Polaridade conferida duas vezes:** vermelho = `+`, preto = `GND`, especialmente em `BAT+`/`BAT-` do IP5306 e nos pinos `5V` (P2) e `GND` (P6) do Pi Zero 2 W.
- [ ] **Anti-back-powering:** ao ligar o Pi ou o ESP32-S3 no PC via USB para gravação/debug, manter a **chave geral em OFF** (ou usar cabo USB sem linha `+5V` / diodo Schottky `SS34`).

---

## 4. Tabela de Ligações (Ponto a Ponto)

| Origem | Destino | Sinal / Função | Tensão | Fio | Proteção / Componente |
|---|---|---|---|---|---|
| LiPo 1S (`+`) | IP5306 (`BAT+`) | Alimentação bateria | `3,0–4,2 V` | Vermelho `22 AWG` | PCM da célula + **PTC 3,0 A (`RXEF300`)** |
| LiPo 1S (`-`) | IP5306 (`BAT-`) | Retorno bateria | `0 V` | Preto `22 AWG` | — |
| IP5306 (`VOUT+ 5V`) | Chave Geral (T1) | Corte barramento 5 V | `5,0–5,1 V` | Vermelho `22 AWG` | Chave **≥ 3 A** |
| Chave Geral (T2) | Nó Estrela `+5V` | Distribuição 5 V | `5,0–5,1 V` | Vermelho `22 AWG` | — |
| IP5306 (`GND`) | Nó Estrela `GND` | Retorno comum | `0 V` | Preto `22 AWG` | — |
| Nó Estrela `+5V` / `GND` | Pi Zero 2 W (`5V` P2 / `GND` P6) | Alimentação Pi | `5,0–5,1 V` | Vermelho/Preto `22 AWG` | **470 µF (10–16 V) + 100 nF** junto ao Pi |
| Nó Estrela `+5V` / `GND` | Waveshare ESP32-S3 (`5V` / `GND`) | Alimentação tela | `5,0–5,1 V` | Vermelho/Preto `22 AWG` | **100 nF** local |
| Pi Zero 2 W (`USB` OTG D+/D-) | ESP32-S3 (`USB-C` D+/D-) | Serial `/dev/ttyACM0` (115200 bps) | `3,3 V diff` | Cabo USB curto | Sem 5 V paralelo ao PC |
| Nó Estrela `+5V` / `GND` | GPS GY-NEO6MV2 (`VCC` / `GND`) | Alimentação GPS (LDO 3,3 V) | `5,0 V` | Laranja/Preto `26 AWG` | **10 µF + 100 nF** junto ao GPS |
| GPS GY-NEO6MV2 (`TX`) | Pi Zero 2 W (`GPIO15`, P10) | NMEA `/dev/ttyS0` | `3,3 V` | Amarelo `28 AWG` | **Resistor série 1 kΩ** (confirmar `TX ≤ 3,3 V` antes de ligar) |
| Pi Zero 2 W (`GPIO17`, P11) | Botão PTT → `GND` (P14) | Push-to-talk (`active_low`) | `3,3 V` | Azul/Preto `28 AWG` | **100 nF** em paralelo ao botão |
| Pi Zero 2 W (`GPIO27`, P13) | Resistor **330 Ω** → LED → `GND` (P20) | LED de status (~3,9 mA) | `3,3 V` | Verde/Preto `28 AWG` | Resistor **330 Ω** |
| ESP32-S3 (`GPIO18`, Pino 7 header 8p) | Botão Emergência → `GND` | Emergência (`INPUT_PULLUP`) | `3,3 V` | Roxo/Preto `28 AWG` | **100 nF** em paralelo ao botão |
| Pi Zero 2 W (`CSI` 22p) | Câmera OV5647 *(opcional)* | Vídeo/foto | `3,3 V` | Cabo flat FFC 22p | Afastar da antena Wi-Fi/GPS |

---

## 5. Passo a Passo de Montagem Física

### Etapa 1 — Dry-fit (Montagem a Seco, Sem Eletrônica Ligada)
1. Remova suportes e rebarbas das peças impressas (`carcaca_parte1.stl` e `carcaca_parte2.stl`).
2. Teste o encaixe macho/fêmea das duas tampas (deve fechar firme sem rachar o lábio de `0,9 mm`).
3. Teste o encaixe físico da bateria LiPo na cavidade (`51,0 mm`) e meça a altura real do conjunto empilhado antes de soldar qualquer fio. **Se houver interferência em Z (> `22,7 mm`), resolva primeiro com LiPo `≤ 5,5 mm` ou rebaixo do Pi.**

### Etapa 2 — Fixação do Módulo IP5306/MH-CD42 e Chave Lateral na `parte1`
1. Alinhe a porta USB-C do módulo IP5306/MH-CD42 ao rasgo `10,0 × 4,3 mm` em `Y = -28,0 mm` da `parte1`.
2. Teste a inserção de um cabo USB-C externo; só depois fixe o módulo com fita VHB (nunca use cola quente próxima à região da LiPo).
3. Posicione a chave geral (≥ 3 A) ou botão na abertura lateral (`X = +36,5 mm`, `Z = 3,5..7,5 mm`) e confirme acionamento livre.

### Etapa 3 — Instalação do Raspberry Pi Zero 2 W
1. Apoie o Pi Zero 2 W sobre as 4 torres M2.5 (`58,0 × 23,0 mm`) da `parte1`.
2. Fixe com 4 parafusos `M2.5 × 5 mm` com torque leve (apenas encostar para não espanar o plástico).
3. Solde os fios de alimentação `22 AWG` (`5V` P2 / `GND` P6) com o par `470 µF + 100 nF` próximo à placa e os sinais de GPS (`GPIO15` + resistor `1 kΩ`), PTT (`GPIO17` + `100 nF`) e LED (`GPIO27` + `330 Ω`).

### Etapa 4 — Barreira Térmica e Acomodação da LiPo
1. Recorte uma folha isolante rígida (`PETG 1,0 mm` ou FR4/PVC fino) do tamanho da projeção da bateria e revista com **fita Kapton** no lado voltado para as soldas do Pi/IP5306.
2. Garanta que **nenhuma ponta de terminal ou solda** possa perfurar o invólucro da LiPo.
3. Mantenha a LiPo **desconectada** até passar pela Etapa 6 (Teste Gradual em Bancada).

### Etapa 5 — Instalação da Tela Waveshare SKU 31261 na `parte2`
1. Cole tiras finas de espuma **EVA `1,0 mm`** no anel interno (`z = 1,6..5,6 mm`) ao redor da janela circular `Ø 45,0 mm` da `parte2`.
2. Centralize a tela Waveshare ESP32-S3-Touch-AMOLED-1.75 (SKU 31261) na janela, garantindo que o toque capacitivo CST9217 não fique pressionado pela borda.
3. Conecte o cabo USB OTG curto (`D+`/`D-`) ao Pi Zero 2 W e o botão de emergência ao **Pino 7 (`GPIO18`)** + `GND` com capacitor `100 nF`.

### Etapa 6 — Teste Gradual em Bancada (Carcaça Aberta)
Execute **exatamente nesta ordem** e só avance se o critério for **APROVADO**:

| Camada | O que testar | Como testar | Critério de Aprovado | Critério de Reprovado (Ação) |
|---|---|---|---|---|
| **1. Fonte 5 V (sem placas)** | Tensão de saída do IP5306 + chave geral | Alimentar USB-C no IP5306, ligar chave geral e medir nó `+5V`/`GND` | `4,95 V` a `5,15 V` estáveis; sem aquecimento | Tensão fora da faixa ou componente aquecendo → desligar e revisar solda/curto (`@Volt`) |
| **2. Pi Zero 2 W isolado** | Boot Buildroot + tensão sob carga | Conectar Pi ao nó 5 V, ligar chave geral e acompanhar boot/LED status | Boot estável, `5 V ≥ 4,85 V`, sem undervoltage (`health.py`) | Queda `< 4,75 V` ou loop de boot → revisar bitola `22 AWG` e capacitor `470 µF` (`@Volt`) |
| **3. Tela + Serial + Emergência** | SmoothEyes v2 + `/dev/ttyACM0` + `GPIO18` | Conectar Waveshare; testar toque (`tap`/`long_press`) e pressionar botão de emergência | Olhos 60 FPS, eventos chegam no Pi, emergência trava alerta visual contra toque/sono | Sem serial ou toque travado → checar cabo OTG e `pin_config.h` (`@Japa` / `@Volt`) |
| **4. Periféricos (GPS / PTT / LED)** | NMEA `/dev/ttyS0` + PTT `GPIO17` | Medir `TX` do GPS antes de ligar (`≤ 3,3 V`); acionar PTT | `TX ≤ 3,3 V`, PTT dispara captura, LED responde | `TX > 3,6 V` → **não conectar ao Pi**; revisar módulo GPS (`@Volt`) |
| **5. Bateria LiPo + Carga** | Autonomia, corrente e temperatura | Desligar tudo, conectar LiPo (com PTC 3,0 A), ligar chave geral e monitorar 10 min em uso + 10 min carregando via USB-C | Standby `~245–315 mA`, pico `< 1,6 A`, temperatura da LiPo `< 40 °C` (morno leve) | LiPo > `45 °C`, cheiro ou estufamento → **desligar imediatamente** e isolar em local seguro |

### Etapa 7 — Fechamento Final da Carcaça
1. Desligue a chave geral.
2. Acomode os fios `22 AWG` ao longo das bordas internas, verificando que nenhum cabo fique esmagado entre as torres M2.5, a barreira térmica ou a LiPo.
3. Alinhe `carcaca_parte1` e `carcaca_parte2` e pressione suavemente pelas bordas até o encaixe completo do lábio de pressão (`0,20 mm` de folga).
4. Ligue a chave geral e repita uma validação rápida (boot, tela, toque, botão de emergência e carregamento USB-C pela abertura externa).

---

### Etapa 8 — Soldagem das Proteções, Pinos Pogo e Montagem do Orbe Core Modular (Relógio ↔ Dock de Mesa)

![Passo de soldagem dos componentes de proteção e fios pogo](img_soldagem.jpg)

1. **Soldagem da proteção no Orbe Core (ferro a `320–350 °C`, fluxo sem resíduo, ambiente ventilado):**
   - Solde em série no fio `+5 V` (`24 AWG` vermelho) antes do `VBUS` da Waveshare SKU 31261: **diodo Schottky `SS14` (`40 V / 1 A`)** (faixa do cátodo voltada para o `VBUS`) + **fusível rearmável `PTC 1,0 A`**.
   - Solde o fio `GND` (`24 AWG` preto) direto ao pad negativo.
   - **Acomodação em Z:** posicione o `SS14`, o `PTC 1,0 A` e os fios na meia-lua lateral ao lado da LiPo (`≤ 2,5 mm`), nunca empilhados sobre a bateria.
2. **Soldagem da proteção no Dock de Mesa (`orbe_dock_mesa.stl`):**
   - Solde **`PTC 1,0 A` + `TVS SMBJ5.0A` (`5 V`)** + capacitores **`10 µF (16 V)` e `100 nF`** no barramento `VBUS` antes dos 2 pogo pins com mola (`passo 6,0 mm`, pino `GND` `+0,5 mm` mais longo para contato prévio).
3. **Instalação dos pinos pogo, ímãs e blindagem:**
   - Cole os 2 pads planos `Ø 2,5 mm` (passo `6,0 mm`) na traseira do `orbe_relogio_insert_rigido.stl` com epóxi vedante.
   - Fixe os ímãs N52 em **polaridade assimétrica (`N-S` / `S-N`)** (anti-inversão) com **chapa de aço carbono `0,5 mm`** atrás dos ímãs e distância **≥ 8 mm** do speaker e do IMU (`QMI8658`).

![Referência de conectores pogo pin com mola](img_montagem/pogo_pins.jpg)

4. **Vedação contra água (IP65–IP67) e teste obrigatório vazio:**
   - Cole as 2 membranas acústicas hidrofóbicas **ePTFE IP67 (`Ø 8 mm`)** nos assentos internos dos furos de mic (`Ø 2,0 mm`) e speaker (`Ø 3,0 mm`).
   - Encaixe o **O-ring de silicone `Ø 1,5 mm`** no canal (`2,0 × 1,15 mm`) do insert rígido, sele o vidro no aro frontal (`orbe_relogio_aro_frontal.stl`) com **silicone neutro** (nunca acético) e trave o conjunto na boca frontal (`Ø 51,4 mm`) do `orbe_relogio.stl`.
   - **TESTE OBRIGATÓRIO SEM ELETRÔNICA E SEM LiPo:** coloque papel absorvente seco dentro da carcaça fechada, teste 3 min sob respingos/jato leve (IP65) e, se passar, 15 min submerso a `15 cm` (IP67). **Só instale a placa e a LiPo se o papel sair 100% seco.**
   - **Teste no multímetro antes de acoplar no Dock:** confirme **`0,00 V`** nos pads externos do Core com a LiPo ligada (prova que o `SS14` bloqueia retorno) e **`5,0 V`** com polaridade correta nos pogo pins do Dock.

![Referência de canal retangular para vedação com O-ring](img_montagem/oring_groove.png)

### Etapa 8.5 — Integração do Fio Amarelo da LiPo `602535` (Termistor NTC `10 kΩ`) e Checklist Térmico

1. **Conferência obrigatória no multímetro antes de soldar:** meça a resistência entre **Fio Amarelo ↔ Fio Preto (`GND`)** a `~25 °C`. Esperado: **`~10 kΩ`**, caindo ao aquecer a célula com o dedo (`B = 3950 K` `(PROVISÓRIO: calibrar em bancada)`).
2. **Circuito do divisor de tensão (`3,3 V`):**
   - **`3,3 V` (SKU 31261)** → **Resistor `10 kΩ` (`1%`)** → **`GPIO16` (Header 8P, Pino 8 — `ADC2_CH5`)** → **Fio Amarelo (NTC)** → **`GND` (Fio Preto)**.
   - Solde um **capacitor `100 nF`** entre `GPIO16` e `GND` para filtragem de ruído e isole os terminais com **fita Kapton** na meia-lua lateral.
3. **Checklist de validação térmica (`pin_config.h` + `app/modules/termico_ntc.py` + `AXP2101` I2C `0x34`):**
   - [ ] **Normal (`5–37 °C`, `2,34–1,25 V`):** carga liberada (`≤ 300 mA`), mediana de 3 amostras a cada `5 s`.
   - [ ] **Alerta (`≥ 38 °C`, `≤ 1,22 V`):** reduz brilho e exibe alerta (meta de pele no pulso `< 38 °C`).
   - [ ] **Corte (`≥ 42 °C` ou `≤ 0 °C`):** corta carga imediatamente no `AXP2101` (`0x34`); só religa entre **`5 °C` e `36 °C`**.
   - [ ] **Fail-safe (`< 0,15 V` curto ou `> 3,15 V` fio aberto):** bloqueia carga na hora e sinaliza falha de NTC.
   - [ ] `(AGUARDA: teste físico em bancada)` — confirmar leitura real no `GPIO16` e corte no `AXP2101` com a LiPo `602535` em mãos.

### Etapa 9 — Conferência Física para os Novos Módulos de Software (`orbe_vivo.py`, `memoria_episodica.py`, `plugins_hotswap.py`)

![Referência visual dos olhos brancos #FFFFFF na AMOLED 466×466](mockup_olhos_466x466.png)

1. **Alinhamento do IMU `QMI8658` (`app/modules/orbe_vivo.py`):** fixe a Waveshare SKU 31261 firme no insert rígido (sem folga mecânica) para evitar falsos positivos em `double_tap` (silenciar), `wrist_flick` (nota rápida), `dock_rest` (modo foco) e `pick_up` (modo conversa).
2. **Áudio e Lip-Sync (`calcular_expressao_audio`):** após colar as membranas ePTFE, teste gravação no microfone e reprodução no speaker confirmando que os olhos brancos (`#FFFFFF`) pulsam em sincronia sem abafamento.
3. **Verificação pós-boot:** confirme a criação do banco SQLite local da memória episódica (`memoria_episodica.py`) e que plugins em `plugins/` respeitam a auditoria AST e exigem confirmação explícita para permissões sensíveis (`plugins_hotswap.py`).

## 6. Pendências Registradas

- `(AGUARDA: medição física no paquímetro)` — Espessura exata da Waveshare SKU 31261 + bateria LiPo escolhida para confirmar folga real dentro dos `22,7 mm` internos em Z.
- `(PENDENTE: decisão do usuário)` — Confirmar se a câmera CSI OV5647 será instalada (exigindo furo `Ø 8,5 mm` na tampa) ou mantida fora desta carcaça.

## Créditos

Projeto desenvolvido com o apoio do **Grok Bot**.
