# Orbe-OS (Pingente IA)

Dispositivo vestível de inteligência artificial baseado em **Raspberry Pi Zero 2 W** (Linux Buildroot 2026.02 LTS + Python 3) e tela circular **Waveshare ESP32-S3-Touch-AMOLED-1.75 (SKU 31261)** com motor nativo **SmoothEyes v2 (60 FPS)**.

Opera automaticamente em **modo online** (API xAI Grok + Groq STT + webhook para Grok Bot) e **modo offline** (`whisper.cpp`, `llama.cpp`, Piper TTS pt-BR, Tesseract OCR), com áudio via fone Bluetooth, câmera CSI OV5647, GPS NEO-6M, botão PTT, toque capacitivo CST9217 e botão de emergência dedicado.

---

## Principais Recursos

- **Cérebro Online + Offline (`app/core.py`):**
  - Online: **xAI Grok API** (`https://api.x.ai/v1` com `XAI_API_KEY` para `grok-3-mini` e `grok-2-vision-1212`), STT via Groq (`GROQ_API_KEY`) e integração assíncrona com o **Grok Bot** via webhook (`app/modules/grok_bot.py`).
  - Offline: fallback automático para `whisper.cpp`, `llama.cpp`, Piper TTS (pt-BR) e Tesseract OCR.
- **Tela Circular SmoothEyes v2 (`firmware/orbe_screen_bridge/`):**
  - Motor nativo **60 FPS** em PSRAM (`Arduino_Canvas`, zero flicker), micro-expressões (`idle`, `listening`, `thinking`, `speaking`, `happy`, `curious`, `yawn`, `sleep`, `error`, `emergency`), indicador discreto online/offline, Modo Sono + anti-burn-in (após 60 s), Touch CST9217 (`tap` e `long_press`) e botão de emergência no **GPIO18** (pino 7 do header de 8 pinos).
- **Painel Web Local (`app/web_setup.py`, porta `8081`):**
  - Interface em português (`_OrbeHTTPServer` com `allow_reuse_address`/`daemon_threads`) para configurar chaves (`XAI_API_KEY`, `GROQ_API_KEY`, webhook Grok Bot), modo de operação (`auto`/`online`/`offline` validado), gerenciar preferências (`POST /api/prefs`), acompanhar temperatura da CPU, RAM livre, *undervoltage* e `screen_connected` (`GET /api/status`), e testar estados dos olhos ao vivo (gravação atômica RAM↔disco `0o600` após `os.replace()` e limite de payload de 64 KB).
- **Resiliência no Pi Zero 2 W (512 MB RAM):**
  - Swap híbrido em `S20swap` (**`zram` 192 MB LZ4** prioridade 100 + `swapfile` 256 MB prioridade 10), serviço único `S60pingente`, `S55llama` com `oom_score_adj = 500` (bypass automático no modo `online`), `S45wifi` com `power_save off` para estabilidade do áudio BT, `vc4-kms-v3d,nohdmi` + LED `ACT` desligado no `config.txt`, e ESP32-S3 a `80 MHz` em sono com brilho `0` após 5 min (orçamento energético v2.1: standby `~265 mA`, autonomia `~5,0 h`) com watchdog (`app/run.sh`) e rotação de log (1 MB), reconexão automática de Bluetooth (`app/bt.sh --watch`) e serial `/dev/ttyACM0` sem perda de eventos (`close()` com `_stop_event`, `tcflush`, anti-polling em `poll_event()` e validação JSON prévia em `send()`), monitor térmico/RAM (`app/health.py`), memória persistente atômica (`app/memory.py`) e cache offline atômico (`app/cache.py`).

---

## Como Rodar os Testes Automatizados

```bash
python3 -W error::ResourceWarning -m unittest discover -s tests -v
```

Status atual: **208/208 testes passando, zero warnings**.

---

## Índice de Documentação e Mecânica

- **Guia Rápido do Usuário:** [`docs/guia_rapido_usuario.md`](docs/guia_rapido_usuario.md)
- **Arquitetura Elétrica e Energia (v2):** [`docs/arquitetura_eletrica.md`](docs/arquitetura_eletrica.md)
- **Guia Prático de Montagem Elétrica:** [`docs/guia_montagem_eletrica.md`](docs/guia_montagem_eletrica.md)
- **Pinagem da Waveshare AMOLED 1.75" (SKU 31261):** [`docs/pinagem_waveshare_amoled_175.md`](docs/pinagem_waveshare_amoled_175.md)
- **BOM, Datasheets e Orçamento:** [`docs/bom_orcamento.md`](docs/bom_orcamento.md)
- **Relatório de Firmware, Software e Buildroot:** [`docs/relatorio_firmware_software.md`](docs/relatorio_firmware_software.md)
- **Plano de Testes e Checklist de Segurança:** [`docs/plano_testes_seguranca.md`](docs/plano_testes_seguranca.md)
- **Mecânica / Berço Interno PETG (`67,0 × 58,0 × 15,4 mm`):** [`mecanica/projeto_mecanico.md`](mecanica/projeto_mecanico.md) e [`mecanica/berco_interno_universal.scad`](mecanica/berco_interno_universal.scad)
