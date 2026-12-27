"""Orbe Vivo: Reações por IMU, Gestos Sem Voz e Lip-Sync / Micro-expressões.

Plataforma alvo:
- Raspberry Pi Zero 2 W + Waveshare ESP32-S3-Touch-AMOLED-1.75 (SKU 31261, 466x466)
- IMU 6 eixos QMI8658 (acelerômetro em g, giroscópio em dps)
- Olhos brancos (#FFFFFF) reativos à amplitude/cadência de voz (Grok TTS / Piper offline).

Segurança:
- Leituras NaN/infinitas ou fora da faixa física do QMI8658 (+/-16 g, +/-2048 dps) entram
  em modo seguro sem disparar gestos falsos.
- Debounce e cooldown obrigatórios entre gestos para evitar disparo em rajada.
"""

import math
import time

# Constantes de calibração e segurança (QMI8658 + AMOLED 466x466)
IMU_MAX_ACCEL_G = 16.0
IMU_MAX_GYRO_DPS = 2048.0
LIMIAR_TAP_G = 2.15               # pico de aceleração para detectar toque na carcaça
JANELA_DOUBLE_TAP_S = 0.45        # janela máxima entre 2 toques
LIMIAR_GIRO_PULSO_DPS = 240.0     # velocidade angular para giro rápido de pulso
COOLDOWN_GESTO_S = 0.80           # bloqueio mínimo entre gestos consecutivos
LIMIAR_REPOUSO_ACCEL_DIFF = 0.08  # desvio de 1g para considerar parado na mesa (dock)
LIMIAR_REPOUSO_GYRO_DPS = 8.0
OLHOS_COR_PADRAO = "#FFFFFF"
MODOS_VALIDOS = ("conversa", "foco", "descanso", "alerta")

ACOES_GESTO = {
    "double_tap": "silenciar_audio",
    "wrist_flick": "gravar_nota_rapida",
    "pick_up": "modo_conversa",
    "dock_rest": "modo_foco",
}


def _valido_num(v, limite):
    return isinstance(v, (int, float)) and math.isfinite(v) and abs(v) <= limite


class DetectorIMUGestos:
    """Detector stateful leve de gestos e postura (pulso vs. mesa) via QMI8658."""

    def __init__(self):
        self._ultimo_tap_ts = -10.0
        self._ultimo_gesto_ts = -10.0
        self._ticks_repouso = 0
        self.modo_atual = "conversa"

    def processar_amostra(self, ax, ay, az, gx, gy, gz, ts=None):
        """Processa uma amostra IMU e retorna dict com gesto/ação/modo ou erro seguro."""
        agora = float(ts) if ts is not None else time.monotonic()
        if not (
            _valido_num(ax, IMU_MAX_ACCEL_G)
            and _valido_num(ay, IMU_MAX_ACCEL_G)
            and _valido_num(az, IMU_MAX_ACCEL_G)
            and _valido_num(gx, IMU_MAX_GYRO_DPS)
            and _valido_num(gy, IMU_MAX_GYRO_DPS)
            and _valido_num(gz, IMU_MAX_GYRO_DPS)
        ):
            return {
                "ok": False,
                "erro": "imu_leitura_invalida",
                "gesto": None,
                "acao": None,
                "modo": self.modo_atual,
            }

        mag_g = math.sqrt(ax * ax + ay * ay + az * az)
        mag_gyro = math.sqrt(gx * gx + gy * gy + gz * gz)
        em_cooldown = (agora - self._ultimo_gesto_ts) < COOLDOWN_GESTO_S

        # 1) Double tap na carcaça
        if mag_g >= LIMIAR_TAP_G:
            if (agora - self._ultimo_tap_ts) <= JANELA_DOUBLE_TAP_S and not em_cooldown:
                self._ultimo_tap_ts = -10.0
                self._ultimo_gesto_ts = agora
                return {
                    "ok": True,
                    "gesto": "double_tap",
                    "acao": ACOES_GESTO["double_tap"],
                    "modo": self.modo_atual,
                }
            self._ultimo_tap_ts = agora

        # 2) Giro rápido de pulso (wrist flick)
        if mag_gyro >= LIMIAR_GIRO_PULSO_DPS and not em_cooldown:
            self._ultimo_gesto_ts = agora
            return {
                "ok": True,
                "gesto": "wrist_flick",
                "acao": ACOES_GESTO["wrist_flick"],
                "modo": self.modo_atual,
            }

        # 3) Transição de postura: parado na mesa (dock -> foco) vs levantado (conversa)
        parado = abs(mag_g - 1.0) <= LIMIAR_REPOUSO_ACCEL_DIFF and mag_gyro <= LIMIAR_REPOUSO_GYRO_DPS
        if parado:
            self._ticks_repouso += 1
            if self._ticks_repouso >= 3 and self.modo_atual != "foco":
                self.modo_atual = "foco"
                return {
                    "ok": True,
                    "gesto": "dock_rest",
                    "acao": ACOES_GESTO["dock_rest"],
                    "modo": self.modo_atual,
                }
        else:
            era_foco = self.modo_atual == "foco"
            self._ticks_repouso = 0
            if era_foco and mag_gyro >= 45.0:
                self.modo_atual = "conversa"
                return {
                    "ok": True,
                    "gesto": "pick_up",
                    "acao": ACOES_GESTO["pick_up"],
                    "modo": self.modo_atual,
                }

        return {
            "ok": True,
            "gesto": None,
            "acao": None,
            "modo": self.modo_atual,
        }


def calcular_expressao_audio(rms_normalizado, direcao_som_graus=0.0, estado="calmo", t_s=0.0):
    """Calcula frame de micro-expressão/lip-sync para os olhos brancos (#FFFFFF) 466x466.

    rms_normalizado: 0.0 (silêncio) a 1.0 (pico de voz).
    direcao_som_graus: -90 (esquerda) a +90 (direita) para deslocamento de pupila.
    """
    if not isinstance(rms_normalizado, (int, float)) or not math.isfinite(rms_normalizado):
        rms = 0.0
    else:
        rms = max(0.0, min(1.0, float(rms_normalizado)))

    if not isinstance(direcao_som_graus, (int, float)) or not math.isfinite(direcao_som_graus):
        ang = 0.0
    else:
        ang = max(-90.0, min(90.0, float(direcao_som_graus)))

    # Ciclo de piscada natural (~3.8 s, duração 0.15 s)
    fase_piscada = (float(t_s) % 3.8) if isinstance(t_s, (int, float)) and math.isfinite(t_s) else 0.0
    piscando = fase_piscada >= 3.65

    # Abertura ocular reativa à voz (lip-sync visual nos olhos)
    if piscando:
        abertura = 0.08
    elif estado == "descanso":
        abertura = 0.35
    elif estado == "foco":
        abertura = 0.72
    else:
        abertura = round(min(1.0, 0.78 + rms * 0.22), 3)

    # Deslocamento horizontal da pupila em pixels (-18 a +18 px na tela 466x466)
    olhar_x = round((ang / 90.0) * 18.0, 2)
    olhar_y = -6.0 if estado == "pensando" else (4.0 if estado == "descanso" else 0.0)
    expressao = "falando" if rms >= 0.12 else (estado if estado in ("calmo", "pensando", "alerta", "foco", "descanso") else "calmo")

    return {
        "cor": OLHOS_COR_PADRAO,
        "expressao": expressao,
        "abertura": abertura,
        "piscando": piscando,
        "olhar_x_px": olhar_x,
        "olhar_y_px": olhar_y,
        "pulso_voz": round(rms, 3),
    }


def register(ctx):
    """Registra ferramentas do motor Orbe Vivo (IMU/gestos + lip-sync ocular)."""
    detector = DetectorIMUGestos()

    def processar_gesto_imu(ax, ay, az, gx, gy, gz):
        res = detector.processar_amostra(ax, ay, az, gx, gy, gz)
        if not res["ok"]:
            return f"Sensor IMU em modo seguro ({res['erro']}); modo mantido: {res['modo']}."
        state = getattr(ctx, "state", None)
        if isinstance(state, dict):
            state["modo_operacional"] = res["modo"]
        if res["gesto"]:
            return f"Gesto '{res['gesto']}' detectado -> ação '{res['acao']}' (modo={res['modo']})."
        return f"Sem gesto novo (modo={res['modo']})."

    def expressao_olhos_audio(rms_normalizado, direcao_som_graus=0.0, estado="calmo", t_s=0.0):
        frame = calcular_expressao_audio(rms_normalizado, direcao_som_graus, estado, t_s)
        return (
            f"Olhos {frame['cor']} [{frame['expressao']}]: abertura={frame['abertura']}, "
            f"olhar=({frame['olhar_x_px']}, {frame['olhar_y_px']}) px, pulso={frame['pulso_voz']}."
        )

    return [
        {
            "name": "processar_gesto_imu",
            "description": "Processa leitura do IMU QMI8658 (double_tap, wrist_flick, dock_rest, pick_up) e atualiza o modo do Orbe.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ax": {"type": "number"},
                    "ay": {"type": "number"},
                    "az": {"type": "number"},
                    "gx": {"type": "number"},
                    "gy": {"type": "number"},
                    "gz": {"type": "number"},
                },
                "required": ["ax", "ay", "az", "gx", "gy", "gz"],
            },
            "run": processar_gesto_imu,
        },
        {
            "name": "expressao_olhos_audio",
            "description": "Calcula micro-expressão e lip-sync dos olhos brancos (#FFFFFF) a partir da amplitude de voz e direção do som.",
            "parameters": {
                "type": "object",
                "properties": {
                    "rms_normalizado": {"type": "number"},
                    "direcao_som_graus": {"type": "number"},
                    "estado": {"type": "string"},
                    "t_s": {"type": "number"},
                },
                "required": ["rms_normalizado"],
            },
            "run": expressao_olhos_audio,
        },
    ]
