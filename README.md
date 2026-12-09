# Pingente OS

Sistema Linux mínimo (Buildroot 2026.02 LTS) para o **Pingente IA**: Raspberry Pi Zero 2 W + fone Bluetooth + botão push-to-talk.
Boot direto no app (Python), com Wi-Fi, Bluetooth (PulseAudio), GPS (gpsd), hora por NTP e os módulos: clima, rotas/GPS, notícias, lembretes, calculadora, hora, modo estudo, tradutor e câmera.

## Como gerar a imagem
1. No GitHub: **Settings → Secrets and variables → Actions** e crie:
   - `GROQ_API_KEY` — chave da IA (STT + LLM + visão)
   - `WIFI_SSID` e `WIFI_PSK` — hotspot do celular
   - `BT_MAC` — endereço Bluetooth do fone (AA:BB:CC:DD:EE:FF)
   - `ROOT_PASSWORD` (opcional) — senha do root (padrão: `pingente`; use só letras e números)
2. **Actions → Build Pingente OS → Run workflow** (leva de 1 a 2 horas).
3. Baixe o artefato `pingente-sdcard`, descompacte o `.xz` e grave no cartão SD (Raspberry Pi Imager → "Usar personalizado", ou balenaEtcher).

As chaves e a senha do Wi-Fi ficam **dentro da imagem**: não publique o `.img`.

## Primeiro uso
- Coloque o fone em **modo de pareamento** e ligue o Pi (ele pareia sozinho usando `BT_MAC`).
- Segure o botão (GPIO17 ↔ GND), fale, solte.
- Log do app: `/var/log/pingente.log` (SSH como root na rede do hotspot).

## Hardware
| Função | Pino |
|---|---|
| Botão push-to-talk | GPIO17 → GND |
| LED de status | GPIO27 (com resistor) |
| GPS NEO-6M (TX do GPS) | GPIO15 (RXD, `/dev/ttyS0`) |

## Estrutura
- `configs/pingente_defconfig` — configuração do Buildroot
- `board/pingente/` — config.txt, kernel, overlay do rootfs e post-build
- `package/` — pacotes extras (edge-tts, tabulate)
- `app/` — o código do Pingente (copiado para `/opt/pingente`)

## Estado
Configuração validada com `make pingente_defconfig`; a compilação completa e o boot em hardware real ainda dependem de teste.
Câmera (rpicam) não está incluída nesta primeira versão.
