#pragma once
// secrets.h é opcional: sem ele, a placa inicia no modo offline.
#if __has_include("secrets.h")
#include "secrets.h"
#endif

#ifndef BRIDGE_HOST_S
#define BRIDGE_HOST_S ""
#endif
#ifndef BRIDGE_PORT_S
#define BRIDGE_PORT_S 443
#endif
#ifndef DEVICE_ID_S
#define DEVICE_ID_S "orbe"
#endif
#ifndef DEVICE_TOKEN_S
#define DEVICE_TOKEN_S ""
#endif
#ifndef WIFI_SSID_S
#define WIFI_SSID_S ""
#endif
#ifndef WIFI_PASS_S
#define WIFI_PASS_S ""
#endif
#ifndef WIFI_SETUP_PASSWORD_S
#define WIFI_SETUP_PASSWORD_S ""
#endif
#ifndef OTA_PASSWORD_S
#define OTA_PASSWORD_S ""
#endif
#define OTA_HOSTNAME "orbe"

#include <string.h>

namespace linkcfg {
inline bool configured() {
  const char *h = BRIDGE_HOST_S;
  if (!*h || strlen(DEVICE_TOKEN_S) < 32) return false;
  if (!strcmp(h, "orbe.seu-dominio.com") || !strcmp(h, "your-bridge-host")) return false;
  for (const char *p = DEVICE_TOKEN_S; *p; ++p)
    if ((unsigned char)*p <= 32 || (unsigned char)*p >= 127) return false;
  for (const char *p = h; *p; ++p) {
    char c = *p;
    bool ok = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
              (c >= '0' && c <= '9') || c == '-' || c == '.';
    if (!ok) return false;
  }
  for (const char *p = DEVICE_ID_S; *p; ++p) {
    char c = *p;
    bool ok = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
              (c >= '0' && c <= '9') || c == '-' || c == '_';
    if (!ok) return false;
  }
  return DEVICE_ID_S[0] != 0;
}

// Limites dos servos, comuns ao firmware e aos testes no computador.
constexpr int SERVO_LIMIT_DEG = 30;
inline int clampServo(int deg) {
  return deg > SERVO_LIMIT_DEG ? SERVO_LIMIT_DEG : deg < -SERVO_LIMIT_DEG ? -SERVO_LIMIT_DEG : deg;
}
}
