# BOM, Datasheets e Orçamento — Orbe-OS (Pingente IA)

Data da pesquisa: **2026-12-23**  
Responsável: `@Proxy`  
Premissa de orçamento: **menor custo em lojas nacionais** (orçamento do usuário ainda não informado — confirmar ao final).  
> **Nenhuma compra foi realizada.** Apresentar esta lista para confirmação do usuário antes de qualquer pedido.

---

## 1. Confirmação de Datasheets e Variantes

### 1.1 Tela Waveshare ESP32-S3-Touch-AMOLED-1.75 (Padrão vs `-G`)
- **Confiança**: **Confirmado em 2 fontes** ([HARDWARE_REFERENCE.md oficial no GitHub](https://github.com/waveshareteam/ESP32-S3-Touch-AMOLED-1.75/blob/main/HARDWARE_REFERENCE.md) e [LCDUltraPro](https://lcdultrapro.com/boards/waveshare-esp32s3-touch-amoled-1-75)).
- **Variantes oficiais**:
  - **SKU 31261 (`ESP32-S3-Touch-AMOLED-1.75`, padrão)**: ESP32-S3R8 (240 MHz, 8 MB PSRAM, 16 MB Flash), AMOLED 1,75" 466×466 (CO5300 QSPI), Touch CST9217 (I²C), IMU 6 eixos, RTC, áudio, AXP2101. Header de 8 pinos (2,54 mm) com **GPIO16, GPIO17 e GPIO18 livres**.
  - **SKU 31262 (`-B`)**: mesma placa padrão com case protetor.
  - **SKU 31264 (`-G`)**: inclui módulo GNSS LC76G + antena cerâmica; **GPIO17 e GPIO18 podem estar roteados à UART do LC76G**.
- **Recomendação**: usar a **variante padrão (SKU 31261)**, que preserva **GPIO18 livre para o botão de emergência** e evita conflito com o GPS NEO-6M já ligado ao Pi Zero 2 W.
- **Header de 8 pinos (2,54 mm)** *(confirmado em `HARDWARE_REFERENCE.md`)*: Pino 5 = `GPIO43/U0TXD`, Pino 6 = `GPIO17`, **Pino 7 = `GPIO18` (botão de emergência na padrão)**, Pino 8 = `GPIO16`.
- **Dimensões**: display circular 1,75" (~44,5 mm área útil); a Waveshare publica o contorno apenas em imagem/CAD sem tabela textual, então mantemos `Ø ~50–52 × ~10–12 mm (PROVISÓRIO)` — conferir no paquímetro físico antes da fixação final.

### 1.2 GPS NEO-6M (Módulo GY-NEO6MV2) — Resposta sobre `VCC` 3,3 V vs 5 V
- **Confiança**: **Confirmado em datasheet + 2 fontes** (u-blox `GPS.G6-HW-09005-E`, [Tinkered](https://www.tinkered.ai/components/gps-neo6m) e [Informaticait](https://www.informaticait.it/en/53-gps-module-6mv2-gy-neo6mv2-gps6mv2-with-antenna.html)).
- **Elétrica**:
  - Chip u-blox NEO-6M: `2,7–3,6 V` (típico `3,0 V`, máximo absoluto `3,6 V`); corrente **`47 mA` (aquisição)**, **`39 mA` (tracking)**, **`67 mA` (pico)**.
  - **Alimentação `VCC` no GY-NEO6MV2**: a placa possui regulador LDO 3,3 V embarcado (típico MIC5205). **Recomenda-se alimentar `VCC` no barramento de 5 V** para evitar queda por *dropout* no LDO (que pode prejudicar o front-end RF se alimentado em 3,3 V). O pino **`TX` permanece em nível lógico 3,3 V** — ainda assim, **confirmar com multímetro (≤ 3,3 V)** antes de ligar ao GPIO15 e manter o resistor série de **1 kΩ**.
- **Dimensões e peso**: placa **`26 × 35–36 mm`**, antena cerâmica **`25 × 25 mm`**; peso com **divergência entre fontes**: `12 g` (Tinkered) vs `22 g` (DatasheetHub) — usar `22 g` como margem conservadora no projeto mecânico.

### 1.3 Câmera CSI para Raspberry Pi Zero 2 W (OV5647 5 MP)
- **Confiança**: **Confirmado em 2 fontes** ([Usinainfo](https://www.usinainfo.com.br/acessorios-raspberry-pi/camera-para-raspberry-pi-5mp-ov5647-com-cabo-flat-csi-9291.html) e [Smart Projects Brasil](https://www.smartprojectsbrasil.com.br/modulo-de-camera-5mp-raspberry-pi-zero)).
- **Especificações**: sensor OmniVision OV5647, 5 MP (2592×1944), vídeo 1080p@30fps, interface CSI.
- **Atenção crítica**: o Pi Zero 2 W usa conector CSI estreito (22 pinos, 0,5 mm). Comprar o módulo **já com flat para Pi Zero** ou incluir o **cabo adaptador CSI para Pi Zero** (listado na BOM).
- **Dimensões e peso**: **`25 × 24 × 9 mm`**, **`4 g`**.

### 1.4 Módulo Carregador USB-C + Power-Path + Boost 5 V (IP5306 / MH-CD42)
- **Confiança**: **Confirmado em datasheet** ([Injoinic IP5306 Datasheet v1.31](https://cdn.shopify.com/s/files/1/0331/9994/7908/files/IP5306_Datasheet.pdf?v=1699572417) e [Usinainfo MH-CD42](https://www.usinainfo.com.br/carregador-de-bateria/modulo-carregador-e-boost-para-bateria-litio-18650-com-saida-5v-2a-versao-aprimorada-mh-cd42-9226.html)).
- **Especificações**: carga síncrona **`2,1 A`**, boost síncrono **`5 V / 2,4 A` contínuos** (eficiência até 92–96%), **power-path integrado (carga e descarga simultâneas)**.
- **Dimensões e peso** *(confirmado em 3 fontes: [Usinainfo](https://www.usinainfo.com.br/carregador-de-bateria/modulo-carregador-e-boost-para-bateria-litio-18650-com-saida-5v-2a-versao-aprimorada-mh-cd42-9226.html), [SmartKits Brasil](https://www.smartkits.com.br/modulo-carga-e-descarga-de-bateria-1s-mh-cd42) e [Done.land](https://done.land/components/power/powersupplies/battery/chargers/charge-discharge/ip5306/mh-cd42/))*: **`25 × 16 × 4–5 mm`**, **`3 g`**.
- **Nota de engenharia (`@Volt`)**: `2,4 A` cobre o pico de `1,58 A` do Orbe-OS com **~52% de margem**. Fica ligeiramente abaixo da meta "ideal 3 A", mas é a opção compacta mais acessível com power-path no Brasil. Atenção: placas IP5306 desligam a saída em cargas < ~45 mA (não afeta o Pi em operação normal, que consome ~400 mA).

### 1.5 Bateria LiPo 1S 3,7 V 2500 mAh 2C com PCM
- **Confiança**: **Só 1 fonte** ([Mercado Livre — Rontek 2500 mAh 2C](https://www.mercadolivre.com.br/bateria-recarregavel-lipo-37v-2500mah-2c-conector-mn51021/up/MLBU733796342)).
- **Especificações**: `3,7 V`, `2500 mAh`, **`2C` (descarga até 5 A — cobre o pico de 2,72 A com folga)**, **PCB/PCM de proteção integrado**.
- **Dimensões, peso e conector**: **`54 × 50 × 9 mm`** (Rontek 2C); peso de referência **`50 g`** *(confirmado em 2 fontes + datasheet: [LiPol LP615064 2500 mAh](https://www.lipobattery.us/wp-content/uploads/2021/04/LP615064-2500mAhMolex-51021-0300.pdf) e [BricoGeek 606066 2500 mAh](https://tienda.bricogeek.com/baterias-lipo/1458-bateria-lipo-2500mah-606066-3-7v.html))*. Conector `MN51021-3P` (padrão Molex PicoBlade 1,25 mm, 3 pinos) — soldar fios 22 AWG conferindo polaridade no multímetro.
- **Alerta**: **NÃO usar** a MakerFocus 3000 mAh (MF-3100-LP), pois seu PCM corta em `1,8–2,1 A` e desarmaria no pico de `2,72 A` do Orbe-OS.

---

## 2. Tabela de Dimensões e Peso (para `@Scratch`)

| Componente | Dimensões (mm) | Peso aprox. | Confiança |
|---|---|---|---|
| Raspberry Pi Zero 2 W | `65 × 30 × 5` | `~11 g` | Confirmado em 2 fontes |
| Waveshare ESP32-S3-Touch-AMOLED-1.75 | Ø `~50–52 × ~10–12` `(PROVISÓRIO)` | `~25 g` `(estimativa)` | Estimativa (confirmar no paquímetro) |
| Bateria LiPo 1S 2500 mAh 2C (Rontek) | `54 × 50 × 9` | `50 g` | Dimensões 1 fonte / peso confirmado em datasheet (2 fontes) |
| GPS GY-NEO6MV2 + antena cerâmica | Placa `36 × 26` + antena `25 × 25` | `12–22 g` | Confirmado em 2 fontes (usar 22 g) |
| Câmera CSI OV5647 | `25 × 24 × 9` | `4 g` | Confirmado em 2 fontes |
| Módulo Carregador/Boost IP5306 / MH-CD42 | `25 × 16 × 4–5` | `3 g` | Confirmado em 3 fontes (Usinainfo, SmartKits, Done.land) |
| **Peso estimado da eletrônica (sem carcaça)** | — | **~115 g** | Estimativa (único peso pendente: Waveshare) |

---

## 3. BOM Completa e Orçamento (BRL — Pesquisa 2026-12-23)

### 3.1 Essencial

| Item (Nome Exato) | Especificação-Chave | Qtd | Preço Unit. (R$) | Subtotal (R$) | Fonte / Link (2026-12-23) | Alternativa |
|---|---|---:|---:|---:|---|---|
| Raspberry Pi Zero 2 W | RP3A0 Quad-Core, 512 MB RAM, Wi-Fi/BT | 1 | 431,00 | 431,00 | [Lowpi / Mercado Livre](https://www.mercadolivre.com.br/placa-raspberry-pi-zero-2-w/p/MLB2043929449) *(RoboCore R$ 189,90 esgotado)* | Aguardar reposição na [RoboCore](https://www.robocore.net/raspberry-pi) (~R$ 190) |
| Waveshare ESP32-S3-Touch-AMOLED-1.75 (padrão, SKU 31261) | 1,75" 466×466 AMOLED, CO5300, CST9217, GPIO18 livre | 1 | 220,00 *(est. US$ 29,99 + imp.)* | 220,00 | [Waveshare Oficial](https://www.waveshare.com/esp32-s3-touch-amoled-1.75.htm) *(importação)* | Variante `-B` com case (SKU 31262) |
| Módulo de Câmera 5MP Raspberry Pi Zero (OV5647) | 5 MP CSI, já inclui cabo flat para Pi Zero | 1 | 49,78 *(Pix)* | 49,78 | [Smart Projects Brasil](https://www.smartprojectsbrasil.com.br/modulo-de-camera-5mp-raspberry-pi-zero) | [Usinainfo OV5647](https://www.usinainfo.com.br/acessorios-raspberry-pi/camera-para-raspberry-pi-5mp-ov5647-com-cabo-flat-csi-9291.html) (R$ 37,62) + [Cabo adaptador RoboCore](https://www.robocore.net/raspberry-pi-accessories/cabo-adaptador-para-camera-raspberry-pi?newlang=english) (R$ 14,25) |
| Módulo GPS GY-NEO6MV2 com Antena | u-blox NEO-6M, LDO 3,3 V, UART 9600 bps | 1 | 41,65 *(Pix)* | 41,65 | [Usinainfo](https://www.usinainfo.com.br/gps-arduino/modulo-gps-gy-neo6mv2-para-arduino-antena-2531.html) | [AutoCore Robótica](https://www.autocorerobotica.com.br/modulo-gps-gy-neo6mv2-com-antena) (R$ 42,66 Pix) |
| Bateria LiPo 3,7 V 2500 mAh 2C com PCB (Rontek) | 1S 2500 mAh, 2C (5 A), PCM integrado, 9×50×54 mm | 1 | 65,00 *(estimativa ML)* | 65,00 | [Mercado Livre (Rontek)](https://www.mercadolivre.com.br/bateria-recarregavel-lipo-37v-2500mah-2c-conector-mn51021/up/MLBU733796342) | Célula 18650 3000 mAh com BMS 3 A ([ML](https://www.mercadolivre.com.br/bateria-18650-37v-3000-mah-conector-smp02/up/MLBU1148960866)) — mais grossa (Ø 18 mm) |
| Módulo Carregador + Boost 5 V IP5306 USB-C | 2,1 A carga / 2,4 A boost 5 V, power-path | 1 | 25,00 *(estimativa ML)* | 25,00 | [Mercado Livre (IP5306 USB-C)](https://www.mercadolivre.com.br/modulo-carga-y-descarga-bateria-18650-ip5306-2a-5v-usb-c/p/MLB2064132227) | [Usinainfo MH-CD42](https://www.usinainfo.com.br/carregador-de-bateria/modulo-carregador-e-boost-para-bateria-litio-18650-com-saida-5v-2a-versao-aprimorada-mh-cd42-9226.html) (R$ 47,12 Pix) |
| Fusível Rearmável PPTC 3,0 A (RXEF300 ou equiv.) | Hold 3,0 A / Trip 6 A, ≥ 6 V (conforme ajuste `@Kinger`) | 1 | 15,00 *(estimativa)* | 15,00 | [MF Rural (5× RXEF300)](https://www.mfrural.com.br/detalhe/920547/5x-rxef300-pptc-resettable-fuse-3a-72v) | [Mouser Brasil PPTC](https://br.mouser.com/c/circuit-protection/resettable-fuses-pptc/) |
| Chave Deslizante / Gangorra Liga-Desliga ≥ 3 A | Corte geral DC ≥ 3 A | 1 | 5,00 *(estimativa)* | 5,00 | Lojas nacionais (Usinainfo / Eletrogate / Baú) | Mini chave gangorra 6 A |
| Kit Passivos + Botões + LED + Fios | R 330 Ω, R 1 kΩ, C 470 µF/16 V low-ESR, C 10 µF, 5× C 100 nF X7R, 2× chave tátil (PTT + emergência), 1× LED 3 mm/5 mm, fio silicone 22 AWG + 26/28 AWG | 1 kit | 35,00 *(estimativa)* | 35,00 | Lojas nacionais (Usinainfo / Eletrogate / Baú) | Comprar avulso em loja local de eletrônica |
| **SUBTOTAL ESSENCIAL** | — | — | — | **R$ 887,43** | *(sem frete; cai ~R$ 240 se Pi Zero 2 W for comprado na RoboCore a R$ 190)* | — |

### 3.2 Recomendado

| Item | Especificação-Chave | Qtd | Preço (R$) | Fonte / Observação | Alternativa |
|---|---|---:|---:|---|---|
| Cartão microSD 32 GB ou 64 GB Classe 10 / A1 | Para Buildroot + modelos offline (`whisper.cpp`/`llama.cpp`) | 1 | 45,00 *(estimativa)* | Lojas nacionais (SanDisk/Kingston original) | 32 GB A1 (~R$ 35) |
| Cabo micro-USB OTG curto (dados) | Liga Pi Zero 2 W ↔ ESP32-S3 USB-C (com adaptador) | 1 | 20,00 *(estimativa)* | Lojas nacionais | Soldar fios D+/D- curtos diretamente |
| Diodo Schottky SS34 (3 A, 40 V) | Anti-back-powering na linha 5 V durante debug | 2 | 4,00 *(estimativa)* | Lojas nacionais | Isolar pino 5 V do cabo USB |
| **SUBTOTAL RECOMENDADO** | — | — | **R$ 69,00** | — | — |

### 3.3 Opcional

| Item | Especificação-Chave | Qtd | Preço (R$) | Fonte / Observação | Alternativa |
|---|---|---:|---:|---|---|
| Dissipador alumínio baixo perfil para Pi Zero 2 W | Reduz pico térmico em inferência local | 1 | 12,00 *(estimativa)* | Lojas nacionais | Thermal pad fino encostado em janela ventilada |
| **SUBTOTAL OPCIONAL** | — | — | **R$ 12,00** | — | — |

### 3.4 Resumo de Totais (sem frete)
- **Essencial**: **R$ 887,43** *(ou ~R$ 647 com Pi Zero 2 W em preço oficial RoboCore)*
- **Essencial + Recomendado**: **R$ 956,43**
- **Completo (Essencial + Recomendado + Opcional)**: **R$ 968,43**

---

## 4. Avisos de Segurança, Frete, Prazo e Falsificações

- **Segurança (LiPo, alta corrente e solda)**:
  - Nunca perfurar, dobrar ou aquecer a célula LiPo (> 45 °C). Usar **somente** célula com PCM integrado + **PTC 3,0 A** junto ao terminal `+`.
  - Conferir polaridade do conector da bateria com multímetro antes de plugar no módulo IP5306.
  - Soldar fios de potência **22 AWG** com ferro bem regulado e termorretrátil em todas as emendas; testar a saída do boost (5,00–5,15 V) a vazio antes de ligar o Pi e a tela.
- **Falsificações**:
  - **GPS NEO-6M** e **cartões microSD** têm alto índice de falsificação no mercado paralelo (chips remarcados sem memória de configuração ou baixa sensibilidade). Preferir lojas nacionais reconhecidas (Usinainfo, MakerHero, RoboCore, AutoCore, Eletrogate).
  - **Baterias LiPo** de anúncios genéricos costumam superestimar a capacidade (mAh) e omitir taxa C; confirmar presença física da plaquinha PCB/PCM antes de usar.
- **Frete e Prazo**:
  - Lojas nacionais: 3 a 10 dias úteis (consolidar compras em 2–3 lojas reduz frete).
  - **Waveshare ESP32-S3-Touch-AMOLED-1.75**: normalmente importada (15 a 30 dias úteis + tributos Remessa Conforme/ICMS já estimados no valor acima).

---

## 5. Cotação de 24/12/2026 — RoboCore, Eletrogate e plano B

Consulta feita em **24/12/2026, por volta das 9h (horário de Brasília)**. **Nenhuma compra foi feita.**

**As ligações não foram feitas.** Esta execução não tem como telefonar. Os números abaixo vêm das páginas públicas das lojas, não de uma cotação falada com um vendedor. Por isso o **prazo de entrega por telefone não foi confirmado**.

### 5.1 Recesso de Natal (24/12)

- Não há aviso público de recesso de Natal nas páginas consultadas da RoboCore e da Eletrogate.
- Horário publicado: as duas atendem **de segunda a sexta, das 8h às 17h**. 24/12/2026 é quinta-feira, então o horário publicado inclui o dia. Isso **não confirma** se o telefone atendeu hoje.
- Fontes: [Contato RoboCore](https://www.robocore.net/contato) e [Dúvidas frequentes Eletrogate](https://www.eletrogate.com/pagina/duvidas-frequentes.html).

### 5.2 RoboCore — páginas da loja

| Item | Preço à vista (PIX) | Preço no cartão | Estoque no site | Prazo | Link |
|---|---:|---:|---|---|---|
| Raspberry Pi Zero 2W | R$ 189,90 | R$ 199,90 | **Esgotado** | Sem prazo de entrega. Em 14/12/2026 a loja respondeu no próprio anúncio que a reposição está prevista entre o fim de dezembro e o início de janeiro. | [RoboCore Zero 2W](https://www.robocore.net/placa-raspberry-pi/raspberry-pi-zero-2w) |
| Câmera para Raspberry Pi Rev 1.3 (OV5647, CSI) | R$ 47,40 | não conferido nesta consulta | **Em estoque** | Não confirmado por telefone | [RoboCore câmera Rev 1.3](https://www.robocore.net/acessorios-raspberry-pi/camera-para-raspberry-pi-rev-1-3) |
| Cabo adaptador CSI para Pi Zero / Zero 2 W (22 pinos, 200 mm) | R$ 14,25 | não conferido nesta consulta | **Em estoque** | Não confirmado por telefone | [RoboCore cabo adaptador](https://www.robocore.net/acessorios-raspberry-pi/cabo-adaptador-para-camera-raspberry-pi) |
| Módulo GPS GY-NEO6MV2 com antena | R$ 37,90 | R$ 39,90 | **Em estoque** | Não confirmado por telefone | [RoboCore GPS](https://www.robocore.net/sensor-robo/modulo-gps-gy-neo6mv2-com-antena) |
| Bateria LiPo 1S 3,7 V 2500 mAh 2C com PCM | — | — | **Não vende** essa célula. No catálogo de baterias não há LiPo 1S 2500 mAh. | — | [RoboCore baterias](https://www.robocore.net/baterias-fontes) |
| Carregador de LiPo USB-C (DFRobot, TP4056X) | R$ 66,40 (preço publicado) | não conferido | **Esgotado**. É só carregador, **não** é o módulo IP5306 com boost 5 V e power-path. | — | [RoboCore carregador LiPo USB-C](https://www.robocore.net/baterias-fontes/carregador-de-lipo-usb-c) |

A câmera Rev 1.3 da RoboCore precisa do cabo adaptador para ligar no Pi Zero 2 W. A própria página diz isso.

Política de envio da RoboCore: pedido com pagamento confirmado até 14h30 é enviado no mesmo dia útil. O prazo até o endereço depende do CEP e não foi calculado. [Política de frete](https://www.robocore.net/frete).

### 5.3 Eletrogate — páginas da loja

A loja anuncia **5% de desconto no PIX**.

| Item | Preço publicado | PIX (5%) | Estoque no site | Observação |
|---|---:|---:|---|---|
| Módulo GPS NEO-6M com antena | R$ 51,50 | **R$ 48,92** | **Disponível** | [Eletrogate GPS NEO-6M](https://www.eletrogate.com/modulo-gps-neo-6m-com-antena) |
| Módulo GPS NEO-6M V2 com antena | R$ 42,90 | cerca de R$ 40,76 se o desconto valer | **Indisponível** | [Eletrogate GPS V2](https://www.eletrogate.com/modulo-gps-neo-6m-v2-com-antena) |
| Raspberry Pi Zero 2 W | — | — | **Não aparece** no mapa de produtos da loja | [sitemap de produtos](https://www.eletrogate.com/sitemap.xml) |
| Câmera CSI OV5647 para Pi Zero | — | — | **Não aparece**. Há só [Câmera USB 5MP](https://www.eletrogate.com/camera-usb-5mp-para-raspberry-pi), que é USB, está indisponível (R$ 79,90) e **não serve** como câmera CSI. | |
| Bateria LiPo 1S 2500 mAh 2C com PCM | — | — | **Não aparece** no mapa de produtos | |
| Módulo carregador USB-C + boost 5 V IP5306 | — | — | **Não aparece**. O [TP4056 USB-C com proteção](https://www.eletrogate.com/modulo-carregador-de-baterias-de-litio-tp4056-com-protecao-usb-c) custa R$ 4,90, está indisponível e **não tem boost 5 V**. | |

Prazo de entrega da Eletrogate não foi confirmado por telefone.

### 5.4 Plano B — pronta-entrega em lojas nacionais (web, 24/12/2026)

Usado porque a ligação não pôde ser feita e porque o Pi Zero 2 W está esgotado na RoboCore. Estoque “no site” não é reserva.

| Item | Loja | Preço | Estoque visto | Prazo visto | Link | Alternativa |
|---|---|---:|---|---|---|---|
| Raspberry Pi Zero 2 W | Mercado Livre | R$ 849,00 | Últimas 3 unidades | A página mostrou chegada entre 2 e 3/jan, para o CEP padrão dela. Não é o CEP do projeto. | [Mercado Livre Zero 2 W](https://www.mercadolivre.com.br/raspberry-pi-zero-2-w/p/MLB35340704) | Esperar a reposição da RoboCore (R$ 189,90 no PIX, esgotado). Outro anúncio no ML: [R$ 987,97](https://www.mercadolivre.com.br/placa-raspberry-pi-zero-2-w/up/MLBU1376288102). |
| Câmera OV5647 já com flat para Pi Zero | Smart Projects Brasil | R$ 49,78 no PIX (R$ 52,40) | Disponível | Prazo depende do CEP; não calculado | [Smart Projects](https://www.smartprojectsbrasil.com.br/modulo-de-camera-5mp-raspberry-pi-zero) | RoboCore: câmera R$ 47,40 + cabo R$ 14,25, ambos em estoque |
| Câmera OV5647 CSI | DR. ELETRÔNICO | R$ 45,00 no PIX (R$ 50,00) | 29 em estoque | Não calculado | [DR. ELETRÔNICO](https://www.dreletronico.com.br/produto/camera-para-raspberry-pi-5mp-1080p/) | A página diz que no Pi Zero precisa de cabo adequado |
| GPS GY-NEO6MV2 | RoboCore | R$ 37,90 no PIX | Em estoque | Não confirmado | [RoboCore GPS](https://www.robocore.net/sensor-robo/modulo-gps-gy-neo6mv2-com-antena) | [Usinainfo](https://www.usinainfo.com.br/gps-arduino/modulo-gps-gy-neo6mv2-para-arduino-antena-2531.html): R$ 47,39 PIX / R$ 49,88 cartão, em estoque, “últimas unidades”. [AutoCore](https://www.autocorerobotica.com.br/modulo-gps-gy-neo6mv2-com-antena): R$ 47,40 PIX, disponível. [Eletrogate](https://www.eletrogate.com/modulo-gps-neo-6m-com-antena): R$ 48,92 PIX, disponível. |
| Bateria LiPo 1S 3,7 V 2500 mAh 2C com PCB (Rontek) | Mercado Livre | R$ 72,90 | Anúncio ativo, +50 vendidos; o índice de compras marcou em estoque | A página mostrou chegada entre 2 e 4/jan, para o CEP padrão dela | [Rontek no Mercado Livre](https://www.mercadolivre.com.br/bateria-recarregavel-lipo-37v-2500mah-2c-conector-mn51021/up/MLBU733796342) | RoboCore e Eletrogate não têm essa célula |
| Módulo carga + boost 5 V MH-CD42 (chip FM5324GA, compatível com IP5306, power-path) | MakerHero | R$ 8,45 no PIX (R$ 8,90) | Em estoque | Não calculado | [MakerHero MH-CD42](https://www.makerhero.com/produto/modulo-de-carga-e-protecao-para-bateria-de-litio-mh-cd42/) | [Smart Kits MH-CD42](https://www.smartkits.com.br/modulo-carga-e-descarga-de-bateria-1s-mh-cd42) R$ 8,90; o índice de compras marcou em estoque. [Usinainfo MH-CD42](https://www.usinainfo.com.br/carregador-de-bateria/modulo-carregador-e-boost-para-bateria-litio-18650-com-saida-5v-2a-versao-aprimorada-mh-cd42-9226.html) R$ 21,20 PIX / R$ 22,32 cartão, em estoque, últimas 2 unidades. |

A câmera da Usinainfo OV5647 está **fora de estoque** nesta data ([página](https://www.usinainfo.com.br/acessorios-raspberry-pi/camera-para-raspberry-pi-5mp-ov5647-com-cabo-flat-csi-9291.html)).

**Segurança da bateria:** continuar só com célula com PCM e descarga de pelo menos 2C. Não trocar por anúncio genérico sem PCM. Conferir polaridade antes de ligar.

**Frete:** nenhum frete foi calculado para o endereço do projeto. Os prazos do Mercado Livre acima são os que a página mostrou para o CEP padrão dela.
