#pragma once
// Modo montagem: detectores puros (sem Arduino), iguais na placa e nos testes do computador.
// Todos os limiares ficam aqui. Como calibrar: veja o README, seção "Modo montagem".
#include <math.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>

namespace sense {

// ---------- Calor: detecta a VELOCIDADE de subida, não o valor absoluto ----------
constexpr uint32_t HEAT_SAMPLE_MS = 500;        // Intervalo entre leituras de temperatura
constexpr uint32_t HEAT_WINDOW_MS = 4000;       // Janela usada para medir a subida
constexpr float HEAT_NEAR_RISE_C = 1.2f;        // Subida na janela que indica calor perto (cosquinha)
constexpr float HEAT_NEAR_CLEAR_C = 0.4f;       // Subida abaixo disso libera um novo heat_near
constexpr float HEAT_TOO_HOT_RISE_C = 6.0f;     // Subida na janela considerada perigosa
constexpr float HEAT_TOO_HOT_ABS_C = 60.0f;     // Temperatura absoluta de qualquer sensor
constexpr uint32_t HEAT_SUSTAINED_MS = 20000;   // heat_near contínuo por este tempo vira too_hot
constexpr uint32_t HEAT_TOO_HOT_HOLD_MS = 10000;// too_hot só termina depois deste tempo sem condição
constexpr float HEAT_BASELINE_ALPHA = 0.02f;    // Acompanhamento lento da linha de base
constexpr float HEAT_MIN_VALID_C = -20.0f, HEAT_MAX_VALID_C = 125.0f;
constexpr int HEAT_SENSORS = 3;                 // 0 QMI8658, 1 AXP2101, 2 ESP32-S3 interno

// ---------- I2C: varredura periódica ----------
constexpr uint32_t I2C_SCAN_MS = 1500;
constexpr int I2C_STABLE_SCANS = 2;             // Leituras iguais seguidas para aceitar mudança

// ---------- Energia (AXP2101) ----------
constexpr uint32_t POWER_POLL_MS = 500;
constexpr int POWER_STABLE_READS = 2;
constexpr uint16_t BATT_LOW_MV = 3450, BATT_LOW_CLEAR_MV = 3600;

// ---------- IMU ----------
constexpr float IMU_TAP_G = 0.35f;              // Pico de |a|-1 de uma batidinha
constexpr uint32_t IMU_TAP_REFRACT_MS = 350;
constexpr float IMU_SHAKE_G = 0.45f;            // Desvio médio para considerar chacoalhada
constexpr uint32_t IMU_SHAKE_MS = 600;
constexpr float VIB_HP_ALPHA = 0.55f;           // Passa-alta: separa vibração rápida
constexpr float VIB_MIN_G = 0.025f, VIB_MAX_G = 0.30f;  // Amplitude baixa da parafusadeira
constexpr uint32_t VIB_MS = 700;
constexpr float STILL_G = 0.06f;
constexpr float PICKUP_DELTA_G = 0.25f;         // Mudança da direção da gravidade
constexpr float FLIP_DOT = -0.5f;               // Produto escalar: virou de cabeça para baixo
constexpr uint32_t ORIENT_SETTLE_MS = 400;

// ---------- Toque ----------
constexpr uint32_t TOUCH_HOLD_EVENT_MS = 1500;

// ---------- Limite de envio (antirrepetição) ----------
constexpr uint32_t EVENT_SAME_GAP_MS = 4000;    // Mesmo evento não repete antes disso
constexpr uint32_t EVENT_GLOBAL_GAP_MS = 700;   // Intervalo mínimo entre eventos quaisquer
constexpr int EVENT_QUEUE = 12;

enum Event : uint8_t {
  EV_NONE, EV_HEAT_NEAR, EV_HEAT_CLEAR, EV_TOO_HOT, EV_TOO_HOT_CLEAR,
  EV_PART_ADDED, EV_PART_REMOVED, EV_BOOT_DIFF,
  EV_VBUS_IN, EV_VBUS_OUT, EV_BATTERY_IN, EV_BATTERY_OUT,
  EV_CHARGE_START, EV_CHARGE_STOP, EV_BATTERY_LOW,
  EV_SHAKE, EV_TAP, EV_VIBRATION, EV_FLIP, EV_PICKUP,
  EV_TOUCH_POKE, EV_TOUCH_HOLD, EV_COUNT
};

inline const char *eventName(Event e) {
  static const char *const names[EV_COUNT] = {
    "none", "heat_near", "heat_clear", "too_hot", "too_hot_clear",
    "part_added", "part_removed", "boot_diff",
    "power_vbus_in", "power_vbus_out", "power_battery_in", "power_battery_out",
    "power_charge_start", "power_charge_stop", "power_battery_low",
    "imu_shake", "imu_tap", "imu_vibration", "imu_flip", "imu_pickup",
    "touch_poke", "touch_hold"};
  return e < EV_COUNT ? names[e] : "none";
}

// Eventos críticos de segurança sempre chegam ao bot, mesmo fora do modo montagem.
inline bool critical(Event e) { return e == EV_TOO_HOT; }

// Rosto local imediato. "tickle" é a pose squeeze com sorriso.
inline const char *eventFace(Event e) {
  switch (e) {
    case EV_HEAT_NEAR: return "tickle";
    case EV_TOO_HOT: return "emergency";
    case EV_PART_ADDED: case EV_BOOT_DIFF: return "happy";
    case EV_PART_REMOVED: return "confused";
    case EV_VBUS_IN: case EV_BATTERY_IN: case EV_CHARGE_START: return "curious";
    case EV_VBUS_OUT: case EV_BATTERY_OUT: case EV_CHARGE_STOP: return "idle";
    case EV_BATTERY_LOW: return "sleepy";
    case EV_SHAKE: return "dizzy";
    case EV_TAP: case EV_FLIP: return "surprised";
    case EV_VIBRATION: return "shifty";
    case EV_PICKUP: return "curious";
    case EV_TOUCH_POKE: return "happy";
    case EV_TOUCH_HOLD: return "love";
    default: return nullptr;
  }
}

struct Out {
  Event type = EV_NONE;
  uint8_t addr = 0;
  float value = 0;     // subida em °C, tensão em mV ou intensidade
  int8_t sensor = -1;
  uint8_t count = 0;
};

// ---------------- Calor ----------------
struct Heat {
  static const int N = (int)(HEAT_WINDOW_MS / HEAT_SAMPLE_MS) + 1;
  float hist[HEAT_SENSORS][N];
  int len[HEAT_SENSORS] = {0, 0, 0};
  int pos[HEAT_SENSORS] = {0, 0, 0};
  float base[HEAT_SENSORS] = {0, 0, 0};
  bool near = false, hot = false;
  uint32_t nearSince = 0, hotSince = 0, lastHotCond = 0;
  float lastRise = 0;
  int8_t lastSensor = -1;

  bool valid(float c) const { return isfinite(c) && c >= HEAT_MIN_VALID_C && c <= HEAT_MAX_VALID_C; }

  // t: temperaturas dos 3 sensores; NAN se indisponível. Chamar a cada HEAT_SAMPLE_MS.
  int update(uint32_t now, const float t[HEAT_SENSORS], Out out[2]) {
    int n = 0;
    float bestRise = -100, bestAbs = -100;
    int8_t bestSensor = -1;
    for (int s = 0; s < HEAT_SENSORS; ++s) {
      if (!valid(t[s])) continue;
      if (t[s] > bestAbs) bestAbs = t[s];
      if (len[s] == 0) base[s] = t[s];
      float oldest = len[s] < N ? hist[s][0] : hist[s][pos[s]];
      float rise = len[s] >= N - 1 ? t[s] - oldest : 0;
      hist[s][pos[s]] = t[s];
      pos[s] = (pos[s] + 1) % N;
      if (len[s] < N) ++len[s];
      if (rise > bestRise) { bestRise = rise; bestSensor = (int8_t)s; }
      // Linha de base só acompanha quando não há subida rápida.
      if (rise < HEAT_NEAR_RISE_C) base[s] += (t[s] - base[s]) * HEAT_BASELINE_ALPHA;
    }
    lastRise = bestRise;
    lastSensor = bestSensor;

    bool hotCond = bestAbs >= HEAT_TOO_HOT_ABS_C || bestRise >= HEAT_TOO_HOT_RISE_C ||
                   (near && now - nearSince >= HEAT_SUSTAINED_MS);
    if (hotCond) lastHotCond = now;
    if (!hot && hotCond) {
      hot = true;
      hotSince = now;
      out[n++] = Out{EV_TOO_HOT, 0, bestRise, bestSensor, 0};
    } else if (hot && !hotCond && now - lastHotCond >= HEAT_TOO_HOT_HOLD_MS) {
      hot = false;
      out[n++] = Out{EV_TOO_HOT_CLEAR, 0, bestRise, bestSensor, 0};
    }

    if (!near && bestRise >= HEAT_NEAR_RISE_C) {
      near = true;
      nearSince = now;
      if (!hot) out[n++] = Out{EV_HEAT_NEAR, 0, bestRise, bestSensor, 0};
    } else if (near && bestRise <= HEAT_NEAR_CLEAR_C) {
      near = false;
      if (!hot && n < 2) out[n++] = Out{EV_HEAT_CLEAR, 0, bestRise, bestSensor, 0};
    }
    return n;
  }
};

// ---------------- I2C ----------------
inline const char *partName(uint8_t a) {
  switch (a) {
    case 0x18: return "ES8311 (alto-falante)";
    case 0x20: return "TCA9554 (expansor)";
    case 0x34: return "AXP2101 (energia)";
    case 0x40: return "ES7210 (microfones)";
    case 0x41: case 0x42: case 0x43: case 0x44:
    case 0x45: case 0x46: case 0x47: return "PCA9685 (servos)";
    case 0x51: return "PCF85063 (relogio)";
    case 0x5A: return "CST9217 (toque)";
    case 0x6A: case 0x6B: return "QMI8658 (IMU)";
    case 0x50: case 0x54: return "LC76G (GNSS)";
    case 0x68: case 0x69: return "IMU MPU6050/ICM";
    case 0x76: case 0x77: return "BME280/BMP280";
    case 0x3C: case 0x3D: return "tela OLED SSD1306";
    case 0x23: case 0x5C: return "BH1750 (luz)";
    case 0x29: return "VL53L0X (distancia)";
    case 0x48: case 0x49: case 0x4A: case 0x4B: return "ADS1115";
    case 0x1E: case 0x0D: return "magnetometro";
    case 0x53: return "ADXL345";
    case 0x39: return "APDS9960";
    case 0x38: return "AHT20/FT6206";
    default: return "peca desconhecida";
  }
}
inline bool onboard(uint8_t a) {
  return a == 0x18 || a == 0x20 || a == 0x34 || a == 0x40 || a == 0x51 ||
         a == 0x5A || a == 0x6A || a == 0x6B || a == 0x50 || a == 0x54;
}

struct I2CScan {
  bool stable[128] = {};
  bool cand[128] = {};
  uint8_t same[128] = {};
  bool ready = false;

  // seen[a] = endereço respondeu nesta varredura. Retorna eventos gravados.
  int update(const bool seen[128], Out *out, int cap) {
    int n = 0;
    if (!ready) {
      for (int a = 0; a < 128; ++a) { stable[a] = seen[a]; cand[a] = seen[a]; same[a] = 0; }
      ready = true;
      return 0;
    }
    for (int a = 0; a < 128; ++a) {
      if (seen[a] == stable[a]) { cand[a] = seen[a]; same[a] = 0; continue; }
      if (seen[a] != cand[a]) { cand[a] = seen[a]; same[a] = 1; }
      else if (same[a] < 255) ++same[a];
      if (same[a] >= I2C_STABLE_SCANS) {
        stable[a] = seen[a];
        same[a] = 0;
        // Peças internas que somem indicam falha; internas que aparecem tarde são ignoradas.
        if (!seen[a] || !onboard((uint8_t)a)) {
          if (n < cap) out[n++] = Out{seen[a] ? EV_PART_ADDED : EV_PART_REMOVED, (uint8_t)a, 0, -1, 0};
        }
      }
    }
    return n;
  }
};

// ---------------- Energia ----------------
struct Power {
  bool init = false;
  bool vbus = false, batt = false, chg = false, low = false;
  bool cvbus = false, cbatt = false, cchg = false;
  uint8_t sv = 0, sb = 0, sc = 0;
  uint16_t mv = 0;

  int update(bool vbusNow, bool battNow, bool chgNow, uint16_t battMv, Out *out, int cap) {
    int n = 0;
    if (!init) {
      init = true;
      vbus = cvbus = vbusNow; batt = cbatt = battNow; chg = cchg = chgNow;
      mv = battMv;
      low = battNow && battMv > 0 && battMv < BATT_LOW_MV;
      return 0;
    }
    struct Ch { bool now, *st, *cd; uint8_t *cnt; Event on, off; } chs[3] = {
      {vbusNow, &vbus, &cvbus, &sv, EV_VBUS_IN, EV_VBUS_OUT},
      {battNow, &batt, &cbatt, &sb, EV_BATTERY_IN, EV_BATTERY_OUT},
      {chgNow, &chg, &cchg, &sc, EV_CHARGE_START, EV_CHARGE_STOP},
    };
    for (auto &c : chs) {
      if (c.now == *c.st) { *c.cnt = 0; *c.cd = c.now; continue; }
      if (c.now != *c.cd) { *c.cd = c.now; *c.cnt = 1; }
      else if (*c.cnt < 255) ++*c.cnt;
      if (*c.cnt >= POWER_STABLE_READS) {
        *c.st = c.now;
        *c.cnt = 0;
        if (n < cap) out[n++] = Out{c.now ? c.on : c.off, 0, (float)battMv, -1, 0};
      }
    }
    mv = battMv;
    if (batt && battMv > 0) {
      if (!low && battMv < BATT_LOW_MV) {
        low = true;
        if (n < cap) out[n++] = Out{EV_BATTERY_LOW, 0, (float)battMv, -1, 0};
      } else if (low && battMv > BATT_LOW_CLEAR_MV) low = false;
    }
    return n;
  }
};

// ---------------- IMU ----------------
struct Imu {
  float lp = 1, hp = 0, prevHp = 0;
  float vib = 0, shake = 0;
  float gx = 0, gy = 0, gz = 1;       // gravidade filtrada
  float rx = 0, ry = 0, rz = 1;       // referência em repouso
  bool haveRef = false;
  uint32_t lastTap = 0, shakeSince = 0, vibSince = 0, stillSince = 0, movedAt = 0;
  bool shaking = false, vibrating = false, picked = false;

  // ax, ay, az em g; gyro em graus/s. dt em segundos.
  int update(uint32_t now, float ax, float ay, float az, float gyro, float dt, Out *out, int cap) {
    int n = 0;
    if (!isfinite(ax) || !isfinite(ay) || !isfinite(az) || dt <= 0 || dt > 0.2f) return 0;
    float mag = sqrtf(ax * ax + ay * ay + az * az);
    lp += (mag - lp) * 0.05f;
    float h = mag - lp;
    hp = VIB_HP_ALPHA * (hp + h - prevHp);
    prevHp = h;
    float dev = fabsf(mag - 1.0f);
    shake += (dev - shake) * 0.08f;
    vib += (fabsf(hp) - vib) * 0.05f;

    float ga = dt / (dt + 0.25f);
    gx += (ax - gx) * ga; gy += (ay - gy) * ga; gz += (az - gz) * ga;

    // Batidinha: pico curto isolado.
    if (dev >= IMU_TAP_G && now - lastTap >= IMU_TAP_REFRACT_MS && dev < 2.5f) {
      lastTap = now;
      if (n < cap) out[n++] = Out{EV_TAP, 0, dev, -1, 0};
    }
    // Chacoalhada: desvio alto por um tempo.
    if (shake >= IMU_SHAKE_G) {
      if (!shakeSince) shakeSince = now;
      if (!shaking && now - shakeSince >= IMU_SHAKE_MS) {
        shaking = true;
        if (n < cap) out[n++] = Out{EV_SHAKE, 0, shake, -1, 0};
      }
    } else { shakeSince = 0; if (shake < IMU_SHAKE_G * 0.5f) shaking = false; }

    // Parafusadeira: vibração rápida e fraca, sem chacoalhada.
    if (vib >= VIB_MIN_G && vib <= VIB_MAX_G && shake < IMU_SHAKE_G) {
      if (!vibSince) vibSince = now;
      if (!vibrating && now - vibSince >= VIB_MS) {
        vibrating = true;
        if (n < cap) out[n++] = Out{EV_VIBRATION, 0, vib, -1, 0};
      }
    } else { vibSince = 0; if (vib < VIB_MIN_G * 0.6f) vibrating = false; }

    // Orientação: pega, vira.
    bool still = dev < STILL_G && gyro < 20.0f && shake < STILL_G;
    if (!still) { stillSince = 0; if (!movedAt) movedAt = now; picked = picked || movedAt != 0; }
    else {
      if (!stillSince) stillSince = now;
      if (now - stillSince >= ORIENT_SETTLE_MS) {
        float gn = sqrtf(gx * gx + gy * gy + gz * gz);
        if (gn > 0.5f) {
          float ux = gx / gn, uy = gy / gn, uz = gz / gn;
          if (!haveRef) { rx = ux; ry = uy; rz = uz; haveRef = true; }
          else {
            float dot = ux * rx + uy * ry + uz * rz;
            float dx = ux - rx, dy = uy - ry, dz = uz - rz;
            float delta = sqrtf(dx * dx + dy * dy + dz * dz);
            if (movedAt && dot <= FLIP_DOT) {
              if (n < cap) out[n++] = Out{EV_FLIP, 0, dot, -1, 0};
              rx = ux; ry = uy; rz = uz;
            } else if (movedAt && delta >= PICKUP_DELTA_G) {
              if (n < cap) out[n++] = Out{EV_PICKUP, 0, delta, -1, 0};
              rx = ux; ry = uy; rz = uz;
            } else if (movedAt && picked && delta < PICKUP_DELTA_G) {
              if (n < cap) out[n++] = Out{EV_PICKUP, 0, delta, -1, 0};
            }
            if (movedAt) { rx = ux; ry = uy; rz = uz; }
          }
        }
        movedAt = 0;
        picked = false;
      }
    }
    return n;
  }
};

// ---------------- Toque ----------------
struct Touch {
  bool down = false, holdSent = false;
  uint32_t since = 0;
  int update(uint32_t now, bool pressed, Out *out, int cap) {
    int n = 0;
    if (pressed && !down) { down = true; holdSent = false; since = now; }
    else if (pressed && down && !holdSent && now - since >= TOUCH_HOLD_EVENT_MS) {
      holdSent = true;
      if (n < cap) out[n++] = Out{EV_TOUCH_HOLD, 0, (float)(now - since), -1, 0};
    } else if (!pressed && down) {
      down = false;
      if (!holdSent && now - since >= 40 && now - since < TOUCH_HOLD_EVENT_MS) {
        if (n < cap) out[n++] = Out{EV_TOUCH_POKE, 0, (float)(now - since), -1, 0};
      }
    }
    return n;
  }
};

// ---------------- Diário do corpo ----------------
struct Inventory {
  uint8_t i2c[16] = {};
  bool battery = false, display = false, mic = false, speaker = false;
  bool operator==(const Inventory &o) const {
    return !memcmp(i2c, o.i2c, sizeof(i2c)) && battery == o.battery && display == o.display &&
           mic == o.mic && speaker == o.speaker;
  }
  bool has(uint8_t a) const { return (i2c[a >> 3] >> (a & 7)) & 1; }
  void set(uint8_t a) { i2c[a >> 3] |= (uint8_t)(1 << (a & 7)); }
};

// Escreve em buf a descrição das diferenças. Retorna quantidade de mudanças.
inline int diffInventory(const Inventory &before, const Inventory &after, char *buf, size_t size) {
  int changes = 0;
  size_t used = 0;
  if (size) buf[0] = 0;
  auto add = [&](const char *verb, const char *what) {
    ++changes;
    if (used + 1 >= size) return;
    int w = snprintf(buf + used, size - used, "%s%s %s", used ? "; " : "", verb, what);
    if (w > 0) used += (size_t)w < size - used ? (size_t)w : size - used - 1;
  };
  for (int a = 1; a < 128; ++a) {
    bool b = before.has((uint8_t)a), c = after.has((uint8_t)a);
    if (b == c) continue;
    if (!b && onboard((uint8_t)a) && a != 0x18 && a != 0x40) { add("voltou", partName((uint8_t)a)); continue; }
    add(c ? "ganhei" : "perdi", partName((uint8_t)a));
  }
  struct F { bool b, a; const char *name; } fs[4] = {
    {before.battery, after.battery, "a bateria"},
    {before.display, after.display, "a tela"},
    {before.mic, after.mic, "os microfones"},
    {before.speaker, after.speaker, "o alto-falante"},
  };
  for (auto &f : fs) if (f.b != f.a) add(f.a ? "ganhei" : "perdi", f.name);
  return changes;
}

// ---------------- Antirrepetição ----------------
struct Limiter {
  uint32_t lastSame[EV_COUNT] = {};
  bool seen[EV_COUNT] = {};
  uint32_t lastAny = 0;
  bool anySeen = false;
  Out q[EVENT_QUEUE];
  int qn = 0;

  bool due(uint32_t now, Event e) const {
    if (critical(e)) return !seen[e] || now - lastSame[e] >= EVENT_SAME_GAP_MS;
    if (seen[e] && now - lastSame[e] < EVENT_SAME_GAP_MS) return false;
    if (anySeen && now - lastAny < EVENT_GLOBAL_GAP_MS) return false;
    return true;
  }
  void mark(uint32_t now, Event e) {
    lastSame[e] = now; seen[e] = true;
    if (!critical(e)) { lastAny = now; anySeen = true; }
  }
  // Tenta liberar; se ainda não pode, guarda para depois (rajadas são juntadas pelo tempo).
  bool offer(uint32_t now, const Out &o) {
    if (due(now, o.type) && qn == 0) { mark(now, o.type); return true; }
    if (critical(o.type) && due(now, o.type)) { mark(now, o.type); return true; }
    for (int i = 0; i < qn; ++i) if (q[i].type == o.type && q[i].addr == o.addr) { q[i] = o; return false; }
    if (qn < EVENT_QUEUE) q[qn++] = o;
    else if (critical(o.type)) q[qn - 1] = o;
    return false;
  }
  bool pop(uint32_t now, Out &o) {
    for (int i = 0; i < qn; ++i) {
      if (!due(now, q[i].type)) continue;
      o = q[i];
      mark(now, o.type);
      memmove(&q[i], &q[i + 1], sizeof(Out) * (size_t)(qn - i - 1));
      --qn;
      return true;
    }
    return false;
  }
};

}  // namespace sense
