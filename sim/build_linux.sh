#!/bin/sh
set -eu
cd "$(dirname "$0")"
g++ -O2 -shared -fPIC -std=c++17 -DORBE_HOST_SIM -I. -I../firmware/orbe_screen_bridge orbe_eyes_native.cpp -o orbe_eyes_native.so
echo "OK: sim/orbe_eyes_native.so gerado com a engine C++ real do ESP32-S3!"
