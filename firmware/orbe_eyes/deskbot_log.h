#pragma once
// A serial fica reservada ao protocolo JSON do Orbe. Logs de depuração do deskbot
// são descartados, inclusive transcrições e dados de áudio.
#include <Arduino.h>
struct DeskbotSilentLog {
  template <typename... A> size_t printf(const char *, A...) const { return 0; }
  template <typename T> size_t print(const T &) const { return 0; }
  size_t println() const { return 0; }
  template <typename T> size_t println(const T &) const { return 0; }
};
static constexpr DeskbotSilentLog DESKBOT_LOG{};
