#!/bin/sh
# Supervisor do Pingente. Nao depende de internet para iniciar.
export PULSE_SERVER=unix:/var/run/pulse/native HOME=/root PINGENTE_CONFIG=/opt/pingente/config.json
export PYTHONUNBUFFERED=1 TMPDIR=/tmp
# Sem RTC: restaura a ultima hora salva (se for mais nova que a atual) e continua salvando
LT=$(cat /opt/pingente/last_time 2>/dev/null || echo 0); NOW=$(date +%s)
[ "$LT" -gt "$NOW" ] && date -s "@$LT" >/dev/null 2>&1
( while true; do sleep 300; date +%s > /opt/pingente/last_time; done ) &
while true; do
  /opt/pingente/bt.sh
  python3 /opt/pingente/main.py >>/var/log/pingente.log 2>&1
  sleep 3
done
