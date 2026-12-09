#!/bin/sh
# Liga o Bluetooth e conecta ao fone (na 1a vez, deixe o fone em modo de pareamento).
MAC=$(python3 -c "import json;print(json.load(open('/opt/pingente/config.json')).get('bt_mac',''))")
[ -z "$MAC" ] && exit 0
bluetoothctl power on
bluetoothctl --timeout 20 pair "$MAC"
bluetoothctl trust "$MAC"
bluetoothctl --timeout 15 connect "$MAC"
sleep 2
CARD=$(PULSE_SERVER=unix:/var/run/pulse/native pactl list cards short | awk '/bluez/{print $2; exit}')
[ -n "$CARD" ] && PULSE_SERVER=unix:/var/run/pulse/native pactl set-card-profile "$CARD" headset-head-unit
exit 0
