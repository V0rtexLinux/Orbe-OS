#!/bin/sh
# Roda depois de montar o rootfs. Segredos vem de variaveis de ambiente (GitHub Secrets).
set -e
TARGET_DIR="$1"
EXT="$BR2_EXTERNAL_PINGENTE_PATH"

install -d "$TARGET_DIR/opt/pingente"
cp -r "$EXT/app/." "$TARGET_DIR/opt/pingente/"
chmod +x "$TARGET_DIR/opt/pingente/main.py" "$TARGET_DIR"/opt/pingente/*.sh "$TARGET_DIR"/etc/init.d/S60pingente "$TARGET_DIR"/etc/init.d/S45wifi "$TARGET_DIR"/etc/init.d/S70llama 2>/dev/null || true

# config.json do app (chave da IA e MAC do fone)
python3 - "$TARGET_DIR/opt/pingente/config.json" "$EXT/app/config.example.json" <<'PY'
import json, os, sys
out, src = sys.argv[1], sys.argv[2]
cfg = json.load(open(src))
key = os.environ.get("GROQ_API_KEY", "")
for sec in ("stt", "llm", "vision"):
    cfg[sec]["api_key"] = key
cfg["bt_mac"] = os.environ.get("BT_MAC", "")
json.dump(cfg, open(out, "w"), indent=2, ensure_ascii=False)
os.chmod(out, 0o600)
PY

# Modelos offline (baixados pelo workflow) e hora inicial (sem RTC, sem internet)
if [ -n "${PINGENTE_MODELS_DIR:-}" ] && [ -d "$PINGENTE_MODELS_DIR" ]; then
  install -d "$TARGET_DIR/opt/pingente/models"
  cp "$PINGENTE_MODELS_DIR/llm.gguf" "$TARGET_DIR/opt/pingente/models/llm.gguf"
  cp "$PINGENTE_MODELS_DIR/whisper.bin" "$TARGET_DIR/opt/pingente/models/whisper.bin"
fi
date +%s > "$TARGET_DIR/opt/pingente/last_time"

# Wi-Fi (hotspot do celular)
SSID="${WIFI_SSID:-}"; PSK="${WIFI_PSK:-}"
{
  echo 'ctrl_interface=/var/run/wpa_supplicant'
  echo 'country=BR'
  if [ -n "$SSID" ]; then
    printf 'network={\n\tssid="%s"\n\tpsk="%s"\n\tkey_mgmt=WPA-PSK\n}\n' "$SSID" "$PSK"
  fi
} > "$TARGET_DIR/etc/wpa_supplicant.conf"
chmod 600 "$TARGET_DIR/etc/wpa_supplicant.conf"
