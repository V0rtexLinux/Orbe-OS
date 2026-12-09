# Pingente OS

Sistema Linux mínimo (Buildroot 2026.02 LTS) para o **Pingente IA**: Raspberry Pi Zero 2 W + fone Bluetooth + botão push-to-talk. Boot direto no app (Python), com Wi-Fi opcional, Bluetooth (PulseAudio), GPS (gpsd) e todos os módulos: clima, rotas/GPS, notícias, lembretes, calculadora, hora, modo estudo, tradutor e câmera.

## Funciona sem internet — e com voz natural

O pingente escolhe sozinho a cada pergunta (`"modo": "auto"` no `config.json`):

| | Com internet | Sem internet |
|---|---|---|
| Voz → texto | Whisper (Groq) | **whisper.cpp** (tiny, local) |
| Cérebro | Llama 70B (Groq) + ferramentas | **llama.cpp** com Gemma 3 270M (ou Qwen2.5 0.5B) local |
| Texto → voz | Edge TTS (voz natural) | **Piper neural pt-BR (voz natural)**; espeak só como reserva |
| Clima | Open-Meteo | última previsão salva, com a idade do dado |
| Notícias | Google News RSS | últimas manchetes salvas |
| Rotas | OSRM + Nominatim | rota salva curva a curva, ou linha reta até um local salvo |
| Câmera | Llama 4 Scout (visão) | **OCR local (Tesseract pt+en) + LLM local** para texto, prova, placa, receita |
| Tradutor | LLM na nuvem | LLM local |
| Hora, contas, lembretes, modo estudo, GPS | local | local |
| Coordenadas | gpsd / IP | gpsd (sem GPS, usa a última posição salva) |

Se a internet cair no meio de uma resposta, ele refaz a pergunta no modo offline. Para forçar: `"modo": "offline"` ou `"online"`.

**Voz natural offline:** o Piper usa uma rede neural (modelo `pt_BR-faber-medium`) e roda no próprio Pi. O espeak só entra se o Piper falhar. Para trocar a voz, mude a URL no workflow (`.github/workflows/build.yml`) e o caminho em `offline.piper_model`; há vozes `pt_BR` `faber`, `cadu`, `jeff` (medium) e `edresson` (low, mais rápido).

**Cache offline:** clima, notícias, geocodificação e rotas ficam em `/opt/pingente/cache`. A resposta sempre avisa quando o dado é antigo. Rotas novas e dados ao vivo precisam de internet; com o cache e os locais salvos, o uso diário continua funcionando.

**Locais salvos:** coloque em `places` no `config.json` (ex.: `{"casa": {...}, "trabalho": {...}}`). Sem internet, "navegar para o trabalho" usa a rota salva ou guia em linha reta com distância e direção.

O modelo local roda com `llama-server` (API compatível com OpenAI, igual à do Ollama) em `127.0.0.1:8080`. O Ollama em si não roda aqui (não existe para ARM 32-bit e o Pi Zero 2 W tem só 512 MB de RAM). Para não faltar memória, a imagem cria automaticamente um swap de 256 MB no cartão SD.

Limites reais do offline: o modelo é minúsculo (respostas simples e às vezes erradas) e cada resposta leva de 10 a 40 segundos. Sem RTC e sem internet, a hora é a última salva (pode atrasar). A câmera offline lê texto (OCR), mas não descreve cenas sem texto. Previsão do tempo e manchetes offline são as últimas salvas, não ao vivo.

## Módulos

Todos são carregados de `app/modules/`:

- **clima** — agora e previsão de 3 dias; cache offline.
- **navegar / parar_navegacao / onde_estou** — rota curva a curva, navegação offline e último endereço salvo.
- **noticias** — manchetes do Brasil ou de um assunto; cache offline.
- **lembrete / listar_lembretes / cancelar_lembretes** — timers que falam.
- **calcular** — contas, raiz, trigonometria.
- **hora_data** — hora e data (funciona sem RTC usando a última hora salva).
- **modo_estudo / modo_traducao** — explicação passo a passo e tradução (funcionam offline com o LLM local).
- **olhar_camera** — foto pela CSI (libcamera) ou USB; visão na nuvem online e OCR + LLM local offline.

## Como gerar a imagem

1. No GitHub: **Settings → Secrets and variables → Actions** e crie:
   - `GROQ_API_KEY` — chave da IA (STT + LLM + visão). Sem ela o pingente funciona só offline.
   - `WIFI_SSID` e `WIFI_PSK` — hotspot do celular (opcional).
   - `BT_MAC` — endereço Bluetooth do fone (AA:BB:CC:DD:EE:FF).
   - `ROOT_PASSWORD` (opcional) — senha do root (padrão: `pingente`; use só letras e números).
2. **Actions → Build Pingente OS → Run workflow** (leva de 1 a 2 horas).
3. Baixe o artefato `pingente-sdcard`, descompacte o `.xz` e grave no cartão SD (Raspberry Pi Imager → "Usar personalizado", ou balenaEtcher). Use cartão de 8 GB ou mais.

As chaves e a senha do Wi-Fi ficam **dentro da imagem**: não publique o `.img`.

## Primeiro uso

- Coloque o fone em **modo de pareamento** e ligue o Pi (ele pareia sozinho usando `BT_MAC`).
- Segure o botão (GPIO17 ↔ GND), fale, solte.
- Log do app: `/var/log/pingente.log` (SSH como root na rede do hotspot).
- Para testar no PC: `python3 main.py --teclado` (precisa de `parecord`/`paplay` ou adapte).

## Câmera

A imagem já traz `libcamera`, `libcamera-apps` (comandos `rpicam-still` e `libcamera-still`) e Tesseract com português. O `config.txt` usa `camera_auto_detect=1` e `dtoverlay=vc4-kms-v3d`; se usar um sensor exótico, adicione o `dtoverlay` específico (ex.: `dtoverlay=imx219`). A câmera consome CMA (64 MB) e GPU (64 MB); se você não usa câmera, pode reduzir `gpu_mem` e `CONFIG_CMA_SIZE_MBYTES` para liberar RAM.

## Hardware

| Função | Pino |
|---|---|
| Botão push-to-talk | GPIO17 → GND |
| LED de status | GPIO27 (com resistor) |
| GPS NEO-6M (TX do GPS) | GPIO15 (RXD, `/dev/ttyS0`) |

## Estrutura

- `configs/pingente_defconfig` — configuração do Buildroot
- `board/pingente/` — config.txt, kernel, overlay do rootfs e post-build
- `package/` — pacotes extras (piper-tts, edge-tts, tabulate, whisper.cpp)
- `app/` — o código do Pingente (copiado para `/opt/pingente`)
- `app/cache.py` — cache em disco usado pelo modo offline

## Estado

Configuração validada com `make pingente_defconfig`; a compilação completa e o boot em hardware real ainda dependem de teste. A câmera depende do modelo do sensor e do `dtoverlay` correto.
