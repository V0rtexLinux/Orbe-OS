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

echo "Testes de montagem, fiação e proteção térmica"
g++ -std=c++17 -O1 -g -Wall -Wextra -fsanitize=address,undefined \
  tests/assembly_test.cpp -o "$TMP/assembly-san"
"$TMP/assembly-san"
g++ -std=c++17 -O2 -Wall -Wextra tests/assembly_test.cpp -o "$TMP/assembly"
"$TMP/assembly"
g++ -std=c++17 -O1 -g -Wall -Wextra -fsanitize=address,undefined \
  tests/termico_test.cpp -o "$TMP/termico-san"
"$TMP/termico-san"
g++ -std=c++17 -O2 -Wall -Wextra tests/termico_test.cpp -o "$TMP/termico"
"$TMP/termico"
