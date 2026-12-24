#!/bin/sh
# Roda depois de montar o rootfs. Segredos vem de variaveis de ambiente (GitHub Secrets).
set -e
TARGET_DIR="$1"
EXT="$BR2_EXTERNAL_PINGENTE_PATH"

if [ -z "$TARGET_DIR" ] || [ ! -d "$TARGET_DIR" ]; then
  echo "post-build: TARGET_DIR inválido: '$TARGET_DIR'" >&2
  exit 1
fi
if [ -z "$EXT" ] || [ ! -d "$EXT" ]; then
  echo "post-build: BR2_EXTERNAL_PINGENTE_PATH inválido: '$EXT'" >&2
  exit 1
fi

install -d "$TARGET_DIR/opt/pingente"
cp -r "$EXT/app/." "$TARGET_DIR/opt/pingente/"
find "$TARGET_DIR/opt/pingente" -type d \( -name "__pycache__" -o -name ".pytest_cache" \) -exec rm -rf {} +
find "$TARGET_DIR/opt/pingente" -type f -name "*.pyc" -delete
rm -f "$TARGET_DIR/opt/pingente/memory.json" "$TARGET_DIR/opt/pingente/last_time"
rm -rf "$TARGET_DIR/opt/pingente/cache"/*
chmod +x "$TARGET_DIR"/opt/pingente/*.py "$TARGET_DIR"/opt/pingente/*.sh 2>/dev/null || true
chmod 755 "$TARGET_DIR"/etc/init.d/S* 2>/dev/null || true
install -d "$TARGET_DIR/opt/pingente/cache"

# config.json do app (chave da IA e MAC do fone)
python3 - "$TARGET_DIR/opt/pingente/config.json" "$EXT/app/config.example.json" <<'PY'
import json, os, re, sys
out, src = sys.argv[1], sys.argv[2]
with open(src, "r", encoding="utf-8") as f:
    cfg = json.load(f)
def clean_secret(name):
    return os.environ.get(name, "").replace("\r", "").replace("\n", "").strip()

groq_key = clean_secret("GROQ_API_KEY")
xai_key = clean_secret("XAI_API_KEY")
cfg["stt"]["api_key"] = groq_key
for sec in ("llm", "vision"):
    base = (cfg[sec].get("base_url") or "").lower()
    cfg[sec]["api_key"] = xai_key if "api.x.ai" in base else groq_key
gb = cfg.setdefault("grok_bot", {})
gb_url = clean_secret("GROK_BOT_WEBHOOK_URL")
gb_sec = clean_secret("GROK_BOT_WEBHOOK_SECRET")
if gb_url:
    from urllib.parse import urlparse
    parsed = urlparse(gb_url)
    has_bad_chars = any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in gb_url)
    if parsed.scheme.lower() in ("http", "https") and parsed.netloc and not has_bad_chars:
        gb["webhook_url"] = gb_url
    else:
        print(f"post-build: aviso: GROK_BOT_WEBHOOK_URL inválido ignorado (use http:// ou https:// com host): {gb_url!r}", file=sys.stderr)
if gb_sec:
    gb["webhook_secret"] = gb_sec
raw_mac = os.environ.get("BT_MAC", "").strip()
if not raw_mac:
    cfg["bt_mac"] = ""
elif re.fullmatch(r"[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}", raw_mac):
    cfg["bt_mac"] = raw_mac.upper()
else:
    print(f"post-build: aviso: BT_MAC inválido ignorado: {raw_mac!r}", file=sys.stderr)
    cfg["bt_mac"] = ""
fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as f:
    json.dump(cfg, f, indent=2, ensure_ascii=False)
os.chmod(out, 0o600)
PY

# Modelos offline (baixados pelo workflow) e hora inicial (sem RTC, sem internet)
if [ -n "${PINGENTE_MODELS_DIR:-}" ] && [ -d "$PINGENTE_MODELS_DIR" ]; then
  install -d "$TARGET_DIR/opt/pingente/models"
  for f in llm.gguf whisper.bin piper.onnx piper.onnx.json; do
    if [ -f "$PINGENTE_MODELS_DIR/$f" ]; then
      cp "$PINGENTE_MODELS_DIR/$f" "$TARGET_DIR/opt/pingente/models/$f"
    fi
  done
  # OCR em português (o Buildroot só empacota inglês/francês/alemão/espanhol)
  if [ -f "$PINGENTE_MODELS_DIR/por.traineddata" ]; then
    install -D -m 0644 "$PINGENTE_MODELS_DIR/por.traineddata" \
      "$TARGET_DIR/usr/share/tessdata/por.traineddata"
  fi
fi
date +%s > "$TARGET_DIR/opt/pingente/last_time"

# Wi-Fi (hotspot do celular) — escapa \ e " em SSID/PSK com segurança
python3 - "$TARGET_DIR/etc/wpa_supplicant.conf" <<'PY'
import os, re, sys

out = sys.argv[1]
def esc(val):
    return val.replace("\r", "").replace("\n", "").replace("\\", "\\\\").replace('"', '\\"')

ssid = os.environ.get("WIFI_SSID", "").replace("\r", "").replace("\n", "")
psk = os.environ.get("WIFI_PSK", "").replace("\r", "").replace("\n", "")
lines = [
    "ctrl_interface=/var/run/wpa_supplicant",
    "country=BR",
]
if ssid:
    if len(ssid.encode("utf-8")) > 32:
        print("post-build: aviso: WIFI_SSID excede 32 bytes UTF-8; ignorando bloco network", file=sys.stderr)
    elif not psk:
        lines.append("network={")
        lines.append(f'\tssid="{esc(ssid)}"')
        lines.append("\tkey_mgmt=NONE")
        lines.append("}")
    elif re.fullmatch(r"[0-9A-Fa-f]{64}", psk):
        lines.append("network={")
        lines.append(f'\tssid="{esc(ssid)}"')
        lines.append(f"\tpsk={psk}")
        lines.append("\tkey_mgmt=WPA-PSK")
        lines.append("}")
    elif 8 <= len(psk) <= 63:
        lines.append("network={")
        lines.append(f'\tssid="{esc(ssid)}"')
        lines.append(f'\tpsk="{esc(psk)}"')
        lines.append("\tkey_mgmt=WPA-PSK")
        lines.append("}")
    else:
        print("post-build: aviso: WIFI_PSK inválido (use 8-63 chars ou 64 hex); ignorando bloco network", file=sys.stderr)
os.makedirs(os.path.dirname(out), exist_ok=True)
fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
os.chmod(out, 0o600)
PY
