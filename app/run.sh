#!/bin/sh
# Supervisor do Pingente: espera hora correta (TLS), conecta o fone e roda o app; reinicia se cair.
export PULSE_SERVER=unix:/var/run/pulse/native HOME=/root PINGENTE_CONFIG=/opt/pingente/config.json
for i in $(seq 1 60); do [ "$(date +%Y)" -ge 2026 ] && break; sleep 1; done
while true; do
  /opt/pingente/bt.sh
  python3 /opt/pingente/main.py >>/var/log/pingente.log 2>&1
  sleep 3
done
