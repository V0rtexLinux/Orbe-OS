# Parecer Mecânico — Carcaça Real do Usuário (Orbe-OS)

**Arquivos inspecionados:**
- `~/robotica/Orbe-OS/mecanica/carcaca_usuario/carcaca_parte1.stl` (Tampa traseira / base, 5.044 triângulos, 14,54 cm³)
- `~/robotica/Orbe-OS/mecanica/carcaca_usuario/carcaca_parte2.stl` (Tampa frontal / tela + alça, 3.208 triângulos, 10,23 cm³)

## 1. Dimensões Reais (mm)

| Característica | `carcaca_parte1.stl` (Base) | `carcaca_parte2.stl` (Frontal) | Conjunto Fechado |
|---|---|---|---|
| Dimensão externa (X × Y × Z) | `73,0 × 56,0 × 14,0 mm` | `73,0 × 62,0 × 15,5 mm` (corpo `56,0` + alça `6,0 mm`) | `73,0 × 62,0 × 26,7 mm` |
| Cavidade interna útil (X × Y) | `68,0 × 51,0 mm` | `68,0 × 51,0 mm` | `68,0 × 51,0 mm` |
| Espessura de parede | Lateral `2,5 mm` / Fundo `2,4 mm` | Lateral `2,5 mm` / Frontal `1,6 mm` | — |
| Altura interna livre (Z) | `8,8 mm` até o degrau (`11,2 - 2,4`) | `13,9 mm` até a borda (`15,5 - 1,6`) | **`22,7 mm` úteis** |
| Encaixe macho/fêmea | Lábio macho `h = 2,8 mm`, parede `0,9 mm` | Lábio fêmea `h = 3,0 mm`, folga radial `0,20 mm` | Encaixe direto por pressão |

## 2. Recursos e Aberturas Identificados

- **Torres do Raspberry Pi Zero 2 W (`parte1`):** 4 torres integradas em `(±29,0; ±11,5 mm)` → entre-eixos **`58,0 × 23,0 mm`** (padrão exato do Pi Zero 2 W), `Øext = 5,5 mm` (parafuso M2.5), topo em `z = 8,6 mm` (`6,2 mm` livres abaixo da placa).
- **Abertura USB-C (`parte1`, borda `Y = -28,0 mm`):** `10,0 × 4,3 mm` (`X: -5..+5`, `Z: 2,7..7,0 mm`).
- **Abertura lateral (`parte1`, borda `X = +36,5 mm`):** rasgo em `Z = 3,5..7,5 mm` próximo a `Y = 0` (botão/chave lateral).
- **Janela da tela AMOLED (`parte2`, face frontal):** furo circular **`Ø 45,0 mm`** centralizado em `(0,0; +3,0 mm)` com anel/rebaixo interno de `4,0 mm` (`z = 1,6..5,6 mm`) — compatível com a área ativa da **Waveshare ESP32-S3-Touch-AMOLED-1.75 (SKU 31261)**.
- **Alça de cordão (`parte2`, borda `Y = -31,0..-25,0 mm`):** `14,0 × 6,0 × 5,0 mm`.
- **Câmera CSI OV5647:** **não há abertura** nos STLs atuais (se for instalada, requer furo `Ø 8,5 mm` na tampa escolhida).

## 3. Compatibilidade com `berco_interno_universal.scad` e Componentes

1. **`berco_interno_universal.scad` (`67,0 × 58,0 × 15,4 mm`):** **INCOMPATÍVEL (não usar).** Excede a cavidade interna em Y por `7,0 mm` (`58,0` vs `51,0 mm`), e a `parte1` já traz as 4 torres do Pi Zero 2 W integradas.
2. **LiPo 1S 2500 mAh (`54 × 50 × 9 mm`):**
   - **Em XY:** entra com apenas **`0,5 mm` de folga por lado em Y** (`51,0 - 50,0 = 1,0 mm`). Medir a bateria real com paquímetro; nunca forçar ou comprimir a célula.
   - **Em Z (ponto crítico):** o vão abaixo das torres do Pi é `6,2 mm` (insuficiente para `9,0 mm`). Além disso, o empilhamento total `Pi Zero 2 W (~5 mm sobre torres de 6,2 mm) + barreira térmica PETG/Kapton (1,0 mm) + LiPo (9,0 mm) + Waveshare (~10 mm)` exige `~27–30 mm`, acima dos **`22,7 mm` livres**.
   - **Correção mecânica recomendada:** usar LiPo mais fina (`5,0–5,5 mm` de espessura, ex. 1S 1000–1500 mAh) sob o Pi Zero 2 W com folha isolante PETG `1,0 mm` + fita Kapton, OU confirmar a espessura real da Waveshare SKU 31261 + rebaixar a montagem do Pi (sem usar as torres de `6,2 mm`, apoiado em isolante de `1,5 mm`).
3. **IP5306 / MH-CD42 (`25 × 16 × 5 mm`):** encaixa alinhado à abertura USB-C (`Y = -28,0 mm`, `10,0 × 4,3 mm`), fixado com fita dupla face VHB / cola quente em baixa temperatura longe da LiPo.

## 4. Sequência Física de Montagem (Ordem Recomendada)

1. **Inspeção a seco (dry-fit):** limpar suportes/rebarbas dos STLs impressos em PETG/PLA+, testar encaixe macho/fêmea (`parte1` + `parte2`) e conferir a LiPo na cavidade (`51,0 mm`) sem comprimir.
2. **Preparação térmica e elétrica na `parte1`:** posicionar o carregador IP5306/MH-CD42 alinhado à abertura USB-C (`Y = -28,0 mm`) e a chave/botão na abertura lateral (`X = +36,5 mm`).
3. **Instalação do Raspberry Pi Zero 2 W:** fixar nas 4 torres M2.5 (`58 × 23 mm`) da `parte1` (parafusos M2.5 × 5 mm, torque leve para não espanar o plástico).
4. **Barreira térmica + LiPo:** aplicar folha isolante rígida (PETG `1,0 mm` ou PVC/FR4 fino + fita Kapton) separando eletrônica/soldas da LiPo. Conectar a LiPo apenas após teste de bancada com alimentação externa (PTC 3,0 A + chave ≥ 3 A em série).
5. **Instalação da tela Waveshare SKU 31261 na `parte2`:** centralizar o vidro na janela `Ø 45,0 mm`, apoiar no anel interno (`z = 1,6..5,6 mm`) com espuma EVA `1,0 mm` nas bordas para absorção de impacto e passar o chicote de 8 pinos (mantendo `GPIO18` livre para o botão de emergência).
6. **Teste gradual em bancada (carcaça aberta):** validar tensão 5 V, corrente em repouso/pico, temperatura da LiPo e tela antes de fechar.
7. **Fechamento final:** acomodar os fios 22 AWG sem esmagar contra a LiPo ou torres e fechar `parte1` + `parte2` pelo encaixe de pressão (`0,20 mm` de folga).
