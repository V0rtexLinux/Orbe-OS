#!/bin/sh
# Liga o Bluetooth e conecta ao fone com reconexao resiliente.
# Uso: ./bt.sh           (tenta ate 3 vezes)
#      ./bt.sh --watch   (monitora em segundo plano com backoff 15s -> 30s -> 60s)
CFG="${PINGENTE_CONFIG:-/opt/pingente/config.json}"
LOCK="${PINGENTE_BT_LOCK:-/tmp/orbe_bt_watch.lock}"

read_mac() {
  [ -s "$CFG" ] || return 0
  python3 -c "import json,sys
try:
    with open(sys.argv[1]) as f:
        d = json.load(f)
    if isinstance(d, dict):
        m = d.get('bt_mac')
        if isinstance(m, str):
            print(m.strip())
except Exception:
    pass" "$CFG"
}

valid_mac() {
  echo "$1" | grep -Eq '^[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}$'
}

ensure_profile() {
  command -v pactl >/dev/null 2>&1 || return 0
  CARD=$(PULSE_SERVER=unix:/var/run/pulse/native pactl list cards short 2>/dev/null | awk '/bluez/{print $2; exit}')
  if [ -n "$CARD" ]; then
    PULSE_SERVER=unix:/var/run/pulse/native pactl set-card-profile "$CARD" headset-head-unit 2>/dev/null || \
    PULSE_SERVER=unix:/var/run/pulse/native pactl set-card-profile "$CARD" headset-head-unit-msbc 2>/dev/null || true
  fi
  SINK=$(PULSE_SERVER=unix:/var/run/pulse/native pactl list short sinks 2>/dev/null | awk '/bluez/{print $2; exit}')
  if [ -n "$SINK" ]; then
    PULSE_SERVER=unix:/var/run/pulse/native pactl set-default-sink "$SINK" 2>/dev/null || true
  fi
  SRC=$(PULSE_SERVER=unix:/var/run/pulse/native pactl list short sources 2>/dev/null | awk '/bluez/ && !/\.monitor$/{print $2; exit}')
  if [ -n "$SRC" ]; then
    PULSE_SERVER=unix:/var/run/pulse/native pactl set-default-source "$SRC" 2>/dev/null || true
  fi
}

WAIT_PID=""
TMP_INFO=""

run_interruptible() {
  "$@" &
  WAIT_PID=$!
  wait "$WAIT_PID" 2>/dev/null
  RC=$?
  WAIT_PID=""
  return "$RC"
}

bt_info_interruptible() {
  TMP_INFO="/tmp/orbe_bt_info.$$"
  bluetoothctl --timeout 10 info "$1" >"$TMP_INFO" 2>/dev/null &
  WAIT_PID=$!
  wait "$WAIT_PID" 2>/dev/null || true
  WAIT_PID=""
  INFO=$(cat "$TMP_INFO" 2>/dev/null || true)
  rm -f "$TMP_INFO"
  TMP_INFO=""
}

connect_once() {
  MAC="$1"
  valid_mac "$MAC" || return 1
  command -v bluetoothctl >/dev/null 2>&1 || return 1
  run_interruptible bluetoothctl --timeout 10 power on >/dev/null 2>&1 || true
  bt_info_interruptible "$MAC"
  if echo "$INFO" | grep -q "Connected: yes"; then
    ensure_profile
    return 0
  fi
  if ! echo "$INFO" | grep -q "Paired: yes"; then
    run_interruptible bluetoothctl --timeout 15 pair "$MAC" >/dev/null 2>&1 || true
  fi
  if ! echo "$INFO" | grep -q "Trusted: yes"; then
    run_interruptible bluetoothctl --timeout 10 trust "$MAC" >/dev/null 2>&1 || true
  fi
  run_interruptible bluetoothctl --timeout 15 connect "$MAC" >/dev/null 2>&1 || return 1
  run_interruptible sleep 2 || return 1
  bt_info_interruptible "$MAC"
  if ! echo "$INFO" | grep -q "Connected: yes"; then
    return 1
  fi
  ensure_profile
  return 0
}

if [ "$1" = "--watch" ]; then
  if [ -f "$LOCK" ]; then
    OLD_PID=$(cat "$LOCK" 2>/dev/null | tr -d '[:space:]' || true)
    case "$OLD_PID" in
      ''|*[!0-9]*) OLD_PID="" ;;
    esac
    if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
      if [ ! -r "/proc/$OLD_PID/cmdline" ] || tr '\0' ' ' < "/proc/$OLD_PID/cmdline" 2>/dev/null | grep -q "bt.sh"; then
        exit 0
      fi
    fi
    rm -f "$LOCK"
  fi
  if ! (set -C; echo $$ > "$LOCK") 2>/dev/null; then
    exit 0
  fi
  WAIT_PID=""
  cleanup() {
    trap - EXIT INT TERM
    if [ -n "$WAIT_PID" ]; then
      kill "$WAIT_PID" 2>/dev/null || true
      wait "$WAIT_PID" 2>/dev/null || true
    fi
    [ -n "$TMP_INFO" ] && rm -f "$TMP_INFO"
    CUR_PID=$(cat "$LOCK" 2>/dev/null | tr -d '[:space:]' || true)
    if [ "$CUR_PID" = "$$" ]; then
      rm -f "$LOCK"
    fi
    exit 0
  }
  trap cleanup EXIT INT TERM
  BACKOFF=15
  while true; do
    MAC=$(read_mac)
    if [ -n "$MAC" ] && connect_once "$MAC"; then
      BACKOFF=15
    else
      if [ "$BACKOFF" -lt 60 ]; then
        BACKOFF=$((BACKOFF * 2))
        [ "$BACKOFF" -gt 60 ] && BACKOFF=60
      fi
    fi
    sleep "$BACKOFF" &
    WAIT_PID=$!
    wait "$WAIT_PID" 2>/dev/null || true
    WAIT_PID=""
  done
  exit 0
fi

MAC=$(read_mac)
[ -z "$MAC" ] && exit 0
for i in 1 2 3; do
  if connect_once "$MAC"; then
    exit 0
  fi
  sleep $((i * 2))
done
exit 0
