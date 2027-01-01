#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
ARDUINOJSON="${ARDUINOJSON:-$HOME/Arduino/libraries/ArduinoJson}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "Testes com AddressSanitizer e UndefinedBehaviorSanitizer"
g++ -std=c++17 -O1 -g -Wall -Wextra -Wno-misleading-indentation \
  -fsanitize=address,undefined -isystem "$ARDUINOJSON/src" \
  tests/host.cpp -o "$TMP/host-san"
"$TMP/host-san"

g++ -std=c++17 -O2 -Wall -Wextra -Wno-misleading-indentation -isystem "$ARDUINOJSON/src" \
  tests/host.cpp -o "$TMP/host"
"$TMP/host" "$TMP"
python3 tests/preview.py "$TMP"
