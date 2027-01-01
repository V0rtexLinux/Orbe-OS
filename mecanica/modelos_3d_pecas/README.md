# Modelos 3D e Dimensões das Peças Internas — Orbe-OS

Atualizado em: 2026-12-24 (`@Proxy`)

## 1. Arquivos 3D baixados nesta pasta
- **`MH-CD42_IP5306.step`** (`4,7 MB`, ISO-10303-21 STEP)
  - Peça: Módulo carregador/boost 5V **MH-CD42 (IP5306)**
  - Dimensões nominais: `25,0 × 16,0 × 4,0–5,0 mm` (~3 g)
  - Fonte: [johnnycubides/kicad-cd42-lib (GitHub / GrabCAD)](https://github.com/johnnycubides/kicad-cd42-lib/tree/main/grabcad)
  - Confiança: `em 2 fontes` (STEP comunitário + datasheet/lojas)

## 2. Peças sem download direto via CLI (links públicos + medidas reais para geometria fiel)

| Peça | Status 3D | Dimensões (mm) | Confiança | Fonte / Link |
|---|---|---|---|---|
| **Raspberry Pi Zero 2 W** | STEP/STL públicos no Printables (requer clique no navegador) | `65,0 × 30,0 × 5,2 mm` (PCB `1,4 mm`, raios `R 3,0 mm`, 4 furos `Ø 2,75 mm` em `58,0 × 23,0 mm`, offset `3,5 mm` das bordas) | `confirmado em datasheet` | [Product Information Portal (Raspberry Pi)](https://pip.raspberrypi.com/categories/584-raspberry-pi-zero-2-w) / [Printables STEP+STL (Narvath)](https://www.printables.com/model/1250589-3d-model-of-raspberry-pi-zero-2-w/files) |
| **Waveshare ESP32-S3-Touch-AMOLED-1.75 (SKU 31261)** | Sem `.step`/`.stl` oficial público na wiki Waveshare | Tela circular `1,75"` (`466×466`, área ativa `~Ø 44,5 mm`); envelope externo `Ø 50–52 × 10–12 mm (PROVISÓRIO)`; assenta na janela `Ø 45,0 mm` da `carcaca_parte2.stl` | `estimativa` (envelope externo `(PROVISÓRIO)`) / `confirmado em datasheet` (painel 1,75" 466×466) | [Waveshare Docs](https://docs.waveshare.com/ESP32-S3-Touch-AMOLED-1.75) / [Produto Waveshare](https://www.waveshare.com/esp32-s3-touch-amoled-1.75.htm) |
| **Bateria LiPo 1S (pouch)** | Sem 3D específico (bloco prismático padrão) | Padrão 2500 mAh: `54,0 × 50,0 × 9,0 mm` (~50 g); alternativa fina p/ caber nos `22,7 mm` em Z: `~50 × 34 × 5,0–5,5 mm` (1000–1500 mAh) `(PROVISÓRIO)` | `em 2 fontes` (2500 mAh) / `estimativa` (fina) | Referência BOM `docs/bom_orcamento.md` |
| **Microfone + Alto-falante** | Integrados na Waveshare SKU 31261 | Dual microphone array + codec/speaker onboard na própria placa da tela (não exige cápsulas separadas na animação) | `confirmado em datasheet` | [Waveshare Docs](https://docs.waveshare.com/ESP32-S3-Touch-AMOLED-1.75) |

## 3. Aviso de segurança (LiPo)
- Nunca comprimir a célula LiPo contra a carcaça ou contra os pinos do Raspberry Pi Zero 2 W; manter barreira térmica rígida (`≥ 1,0 mm` PETG + Kapton) e folga livre.
