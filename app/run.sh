#!/bin/sh
# Supervisor unico do Pingente (watchdog + rotacao de log + bt.sh --watch).
export PULSE_SERVER=unix:/var/run/pulse/native HOME=/root
export PINGENTE_CONFIG="${PINGENTE_CONFIG:-/opt/pingente/config.json}"
export PYTHONUNBUFFERED=1 TMPDIR=/tmp
LOGFILE="${PINGENTE_LOGFILE:-/var/log/pingente.log}"
MAX_LOG_BYTES="${PINGENTE_MAX_LOG_BYTES:-1048576}"
case "$MAX_LOG_BYTES" in ''|*[!0-9]*) MAX_LOG_BYTES=1048576 ;; esac
LAST_TIME="${PINGENTE_LAST_TIME:-/opt/pingente/last_time}"
MAIN_PY="${PINGENTE_MAIN_PY:-/opt/pingente/main.py}"
BT_SCRIPT="${PINGENTE_BT_SCRIPT:-/opt/pingente/bt.sh}"
mkdir -p "$(dirname "$LOGFILE")" "$(dirname "$LAST_TIME")" 2>/dev/null || true

rotate_log() {
  if [ -f "$LOGFILE" ]; then
    SIZE=$(wc -c < "$LOGFILE" 2>/dev/null | tr -d '[:space:]' || echo 0)
    case "$SIZE" in ''|*[!0-9]*) SIZE=0 ;; esac
    if [ "$SIZE" -ge "$MAX_LOG_BYTES" ]; then
      mv -f "$LOGFILE" "${LOGFILE}.1"
    fi
  fi
}

# Sem RTC: restaura a ultima hora salva (com guarda numerica) e atualiza de forma atomica
LT=$(cat "$LAST_TIME" 2>/dev/null || echo 0)
case "$LT" in ''|*[!0-9]*) LT=0 ;; esac
NOW=$(date +%s 2>/dev/null || echo 0)
case "$NOW" in ''|*[!0-9]*) NOW=0 ;; esac
[ "$LT" -gt "$NOW" ] && date -s "@$LT" >/dev/null 2>&1
(
  SLEEP_PID=""
  trap 'kill "$SLEEP_PID" 2>/dev/null || true; exit 0' INT TERM
  while true; do
    sleep 300 &
    SLEEP_PID=$!
    wait "$SLEEP_PID" 2>/dev/null || break
    date +%s > "${LAST_TIME}.tmp" && mv -f "${LAST_TIME}.tmp" "$LAST_TIME"
  done
) &
TIME_PID=$!

"$BT_SCRIPT" --watch >>"$LOGFILE" 2>&1 &
BT_PID=$!
MAIN_PID=""
BACKOFF_PID=""

cleanup() {
  trap - INT TERM EXIT
  if [ -n "$BACKOFF_PID" ]; then
    kill "$BACKOFF_PID" 2>/dev/null || true
    wait "$BACKOFF_PID" 2>/dev/null || true
  fi
  if [ -n "$MAIN_PID" ]; then
    kill -TERM "$MAIN_PID" 2>/dev/null || true
    for _ in 1 2 3; do
      kill -0 "$MAIN_PID" 2>/dev/null || break
      sleep 1
    done
    if kill -0 "$MAIN_PID" 2>/dev/null; then
      kill -9 "$MAIN_PID" 2>/dev/null || true
    fi
    wait "$MAIN_PID" 2>/dev/null || true
  fi
  kill -TERM "$BT_PID" "$TIME_PID" 2>/dev/null || true
  for _ in 1 2; do
    if ! kill -0 "$BT_PID" 2>/dev/null && ! kill -0 "$TIME_PID" 2>/dev/null; then
      break
    fi
    sleep 1
  done
  kill -0 "$BT_PID" 2>/dev/null && kill -9 "$BT_PID" 2>/dev/null || true
  kill -0 "$TIME_PID" 2>/dev/null && kill -9 "$TIME_PID" 2>/dev/null || true
  wait "$BT_PID" "$TIME_PID" 2>/dev/null || true
  date +%s > "${LAST_TIME}.tmp" 2>/dev/null && mv -f "${LAST_TIME}.tmp" "$LAST_TIME" 2>/dev/null || true
  exit 0
}
trap cleanup INT TERM EXIT

BACKOFF=2
while true; do
  rotate_log
  START_TS=$(date +%s)
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Iniciando $MAIN_PY" >>"$LOGFILE"
  python3 "$MAIN_PY" >>"$LOGFILE" 2>&1 &
  MAIN_PID=$!
  wait "$MAIN_PID"
  CODE=$?
  MAIN_PID=""
  UPTIME=$(( $(date +%s) - START_TS ))
  if [ "$UPTIME" -ge 60 ]; then
    BACKOFF=2
  fi
  rotate_log
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] main.py encerrou (codigo=$CODE, uptime=${UPTIME}s). Reiniciando em ${BACKOFF}s..." >>"$LOGFILE"
  sleep "$BACKOFF" &
  BACKOFF_PID=$!
  wait "$BACKOFF_PID" 2>/dev/null || true
  BACKOFF_PID=""
  [ "$BACKOFF" -lt 10 ] && BACKOFF=$((BACKOFF + 2))
done
