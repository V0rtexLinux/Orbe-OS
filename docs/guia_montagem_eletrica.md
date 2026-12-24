# Guia Prático de Montagem Elétrica e Solda — Orbe-OS

Versão: 1.0 (2026-12-23)  
Responsável: `@Volt`  
Alvo: Montagem na carcaça existente do usuário (Pi Zero 2 W + Waveshare ESP32-S3-Touch-AMOLED-1.75 SKU 31261 + GPS GY-NEO6MV2 + Câmera OV5647 + IP5306 + LiPo 2500 mAh 2C).

---

## 1. Ferramentas e Insumos Necessários

- Ferro de solda com controle de temperatura (`320–350 °C` para solda 60/40 ou `360–380 °C` para lead-free).
- Estanho `0,8 mm` com fluxo interno + pasta de fluxo (opcional, facilita solda em pads pequenos).
- Multímetro digital (escala de continuidade/bipe, resistência Ω e tensão DC 20 V).
- Fio silicone flexível **22 AWG** (vermelho e preto) para potência e **26–28 AWG** (cores variadas) para sinais.
- Espaguete termoretrátil (`2 mm`, `3 mm` e `5 mm`) + **fita Kapton** (poliamida) para isolamento térmico/elétrico.
- Alicate de corte rente, desencapador de fios e pinça antiestática.

---

## 2. Regras de Ouro Antes de Encostar o Ferro de Solda

1. **NUNCA solde com a bateria LiPo conectada** ao circuito ou ao módulo IP5306.
2. **Confira a polaridade do conector JST da LiPo com o multímetro** antes de plugar no IP5306 (algumas baterias vêm com vermelho/preto invertidos no conector).
3. **Solda limpa e sem pontes**: inspecione visualmente os pinos do header do Pi Zero 2 W (especialmente `P2 5V` ao lado de `P4 5V` e `P6 GND`).

---

## 3. Passo a Passo de Montagem do Chicote (Ordem Segura)

### Passo 1 — Bloco de Potência (IP5306 + PTC 3,0 A + Chave ≥ 3 A)
1. Solde o **fusível PTC 3,0 A (RXEF300)** em série com o fio positivo (**22 AWG vermelho**) que vai do terminal `BAT+` do IP5306 ao positivo da bateria (o mais próximo possível da bateria). Isole os terminais do PTC com termoretrátil.
2. Solde o fio **22 AWG vermelho** da saída `VOUT+ (5V)` do IP5306 até o Terminal 1 da **chave geral ≥ 3 A**.
3. Do Terminal 2 da chave geral, crie o **nó estrela `+5V`** (derivando 3 ramos: Pi Zero 2 W em 22 AWG, ESP32-S3 em 22 AWG e GPS GY-NEO6MV2 em 26 AWG).
4. Faça o mesmo para o **nó estrela `GND`** a partir do `GND` de saída do IP5306 (fios pretos).
5. Isole todas as emendas do nó estrela com termoretrátil.

### Passo 2 — Capacitores de Desacoplamento (Anti-Undervoltage)
1. **Junto aos pinos `5V` (P2) e `GND` (P6) do Pi Zero 2 W**: solde em paralelo o capacitor eletrolítico **470 µF (10–16 V)** (respeite a faixa branca/negativa no `GND`!) e o cerâmico **100 nF**.
2. **Junto ao `VCC` e `GND` do GPS GY-NEO6MV2**: solde **10 µF + 100 nF** em paralelo.
3. **Junto ao `5V` e `GND` do ESP32-S3**: solde **100 nF**.

### Passo 3 — Sinais, Botões e LED (28 AWG)
1. **LED de status (GPIO27, P13)**: solde o resistor **330 Ω** em série no fio verde entre `GPIO27` e o **ânodo (+, perna maior)** do LED; ligue o **cátodo (-, lado chanfrado)** ao `GND` (P20). Isole com termoretrátil.
2. **Botão PTT (GPIO17, P11)**: ligue entre `GPIO17` e `GND` (P14) com um capacitor **100 nF** soldado diretamente entre os dois terminais do botão.
3. **Botão de emergência (GPIO18 do ESP32-S3)**: ligue entre `GPIO18` e `GND` do ESP32-S3 com um capacitor **100 nF** em paralelo nos terminais do botão.
4. **GPS TX → Pi GPIO15 (P10)**: solde o resistor **1 kΩ** em série no fio amarelo entre `TX` do GY-NEO6MV2 e `GPIO15` do Pi (deixe desconectado do Pi até passar no teste do Passo 5B).

### Passo 4 — Conexões de Dados (USB OTG e Câmera CSI)
1. **Ponte Serial Pi ↔ ESP32-S3**: conecte a porta **micro-USB `USB` (OTG)** do Pi Zero 2 W à porta **USB-C** da Waveshare usando um cabo OTG curto e flexível (ou fios D+/D- curtos e trançados).
2. **Câmera CSI OV5647**: levante a trava preta do conector CSI de 22 pinos do Pi Zero 2 W, insira o cabo flat com os contatos metálicos voltados para a placa do Pi e feche a trava com firmeza.

---

## 4. Acomodação Segura na Carcaça Existente

1. **Barreira térmica obrigatória**: a LiPo 2500 mAh **não pode encostar** na traseira do Pi Zero 2 W nem no chip do IP5306. Use uma divisória rígida (plástico/fibra) + calço fino de EVA ou fita Kapton para evitar atrito e transferência de calor.
2. **Proteção contra curto**: cubra qualquer solda exposta na traseira das placas com **fita Kapton** (especialmente pinos do header do Pi e terminais do IP5306).
3. **Antena do GPS**: posicione a antena cerâmica `25×25 mm` com a face ativa voltada para fora/cima, longe da bateria LiPo e do plano de terra do Pi para não perder sinal de satélite.
4. **Alívio de tensão**: prenda os fios 22 AWG com um pingo de cola quente (longe da LiPo!) ou abraçadeira para que a movimentação da chave/USB-C não force as soldas.
5. **Ventilação**: confirme que a carcaça tem aberturas próximas ao Pi Zero 2 W e ao IP5306 para evitar acúmulo de calor em uso contínuo.

---

## 5. Sequência de Primeira Energização (Bancada)

Execute exatamente nesta ordem, com o multímetro em mãos:

1. **Teste a frio (bateria desconectada)**: medir `5V ↔ GND` e `3V3 ↔ GND` — não pode apitar curto (`> 50 Ω`).
2. **Etapa A (só bateria + IP5306 + PTC + chave)**: plugar a LiPo (polaridade conferida), ligar a chave e medir o nó `+5V`: deve dar **5,00 V a 5,15 V**.
3. **Etapa B (GPS isolado)**: com o GPS alimentado em 5 V, medir o pino `TX` do GPS em relação ao `GND`: deve estar em **≤ 3,3 V**. Só depois disso conectar o fio com resistor de 1 kΩ ao `GPIO15` do Pi.
4. **Etapa C (Pi Zero 2 W sem tela)**: desligar a chave, conectar o Pi, religar e medir `5V` no P2 durante o boot: não pode cair abaixo de **4,85 V**.
5. **Etapa D (sistema completo)**: desligar a chave, conectar o ESP32-S3 e a câmera, religar e acompanhar temperatura da LiPo, do IP5306 e do Pi por **10 minutos**. Se a LiPo passar de **45 °C** ou houver cheiro/aquecimento anormal, desligar a chave geral imediatamente.


---

## Notas de Sincronização (Ciclos 15–18)
- **Conector da LiPo 2500 mAh (Rontek):** vem com conector `MN51021-3P` (Molex PicoBlade 1,25 mm, 3 pinos); soldar fios **22 AWG silicone** diretamente/com adaptador conferindo polaridade (`+`/`-`) no multímetro antes de plugar no IP5306.
- **Header da Waveshare SKU 31261:** ligar o botão de emergência no **Pino 7 (`GPIO18`)** do header de 8 pinos (2,54 mm) com capacitor 100 nF para `GND`.
- **Berço interno PETG:** envelope final validado em **`67,0 × 58,0 × 15,4 mm`** (`mecanica/berco_interno_universal.scad`), com barreira térmica sólida de 2,4 mm sobre a LiPo e furos M2.5 cegos nas torres do Pi.
