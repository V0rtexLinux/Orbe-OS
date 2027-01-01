"""Monitoramento termico da LiPo 602535 via termistor NTC 10k (fio amarelo).

Plataforma: Orbe-OS (Python 3 stdlib no host / ESP32-S3 SKU 31261 no hardware).
Circuito (Volt, Secao 5.3): 3,3 V -> R_pullup (10 kOhm 1%) -> GPIO16 (Header 8P Pino 8, ADC2_CH5) -> NTC (amarelo) -> GND + 100 nF.
Seguranca:
- Mediana de 3 amostras (imune a ruido/pico de ADC2)
- Alerta >= 38,0 C (meta de pele no pulso < 38 C)
- Corte de carga no AXP2101 (I2C 0x34): >= 42,0 C ou <= 0,0 C
- Histerese de retorno: 5,0 C < T < 36,0 C
- Fail-safe: sensor aberto (> 3,15 V) ou em curto (< 0,15 V) corta carga imediatamente.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import median

# Constantes de hardware e limites termicos (SKU 31261)
NTC_ADC_GPIO = 16  # Header 8P Pino 8 (ADC2_CH5)
VREF_V = 3.3
ADC_MAX = 4095
R_PULLUP_OHM = 10000.0
NTC_R0_OHM = 10000.0
NTC_T0_K = 298.15  # 25,0 C
NTC_BETA = 3950.0  # (PROVISORIO: calibrar em bancada)

V_MIN_VALIDO = 0.15  # Abaixo disso: curto-circuito no NTC
V_MAX_VALIDO = 3.15  # Acima disso: fio amarelo desconectado / circuito aberto

TEMP_MIN_CORTE_C = 0.0
TEMP_MIN_RETORNO_C = 5.0
TEMP_ALERTA_C = 38.0
TEMP_CORTE_C = 42.0
TEMP_RETORNO_C = 36.0


@dataclass
class LeituraTermica:
    estado: str  # "ok" | "alerta" | "corte" | "falha_sensor"
    temperatura_c: float | None
    tensao_v: float
    cortar_carga: bool
    mensagem: str


def tensao_para_temperatura_c(tensao_v: float) -> float | None:
    """Converte tensao no divisor (0..3,3 V) em temperatura (C) pela equacao Beta."""
    if not isinstance(tensao_v, (int, float)) or math.isnan(tensao_v) or math.isinf(tensao_v):
        return None
    if tensao_v < V_MIN_VALIDO or tensao_v > V_MAX_VALIDO:
        return None
    r_ntc = R_PULLUP_OHM * (tensao_v / (VREF_V - tensao_v))
    if r_ntc <= 0:
        return None
    inv_t = (1.0 / NTC_T0_K) + (1.0 / NTC_BETA) * math.log(r_ntc / NTC_R0_OHM)
    return round((1.0 / inv_t) - 273.15, 2)


def adc_para_tensao_v(adc_raw: int) -> float:
    """Converte leitura ADC 12-bit (0..4095) para tensao (V)."""
    clamped = max(0, min(ADC_MAX, int(adc_raw)))
    return round((clamped / ADC_MAX) * VREF_V, 4)


class MonitorTermicoNTC:
    """Controlador de seguranca termica com mediana de 3 amostras, histerese e fail-safe."""

    def __init__(self) -> None:
        self.carga_cortada = False
        self.ultima_leitura: LeituraTermica | None = None

    def avaliar_amostras_tensao(self, amostras: list[float]) -> LeituraTermica:
        """Aplica mediana nas amostras (padrao 3) antes de avaliar."""
        if not amostras:
            return self.avaliar_tensao(-1.0)
        return self.avaliar_tensao(float(median(amostras)))

    def avaliar_tensao(self, tensao_v: float) -> LeituraTermica:
        temp_c = tensao_para_temperatura_c(tensao_v)
        if temp_c is None:
            self.carga_cortada = True
            res = LeituraTermica(
                estado="falha_sensor",
                temperatura_c=None,
                tensao_v=float(tensao_v) if isinstance(tensao_v, (int, float)) else -1.0,
                cortar_carga=True,
                mensagem="Falha no NTC da bateria (fio aberto ou curto): carga cortada no AXP2101.",
            )
            self.ultima_leitura = res
            return res

        if temp_c >= TEMP_CORTE_C or temp_c <= TEMP_MIN_CORTE_C:
            self.carga_cortada = True
            estado = "corte"
            msg = f"Bateria em {temp_c:.1f} C (fora de 0..42 C): carga cortada no AXP2101."
        elif self.carga_cortada and (temp_c >= TEMP_RETORNO_C or temp_c <= TEMP_MIN_RETORNO_C):
            estado = "corte"
            msg = f"Bateria em {temp_c:.1f} C: mantendo carga cortada (retorno entre 5 C e 36 C)."
        elif temp_c >= TEMP_ALERTA_C:
            self.carga_cortada = False
            estado = "alerta"
            msg = f"Atencao: bateria em {temp_c:.1f} C (reduzir brilho; limite 38 C)."
        else:
            self.carga_cortada = False
            estado = "ok"
            msg = f"Bateria em {temp_c:.1f} C (normal)."

        res = LeituraTermica(
            estado=estado,
            temperatura_c=temp_c,
            tensao_v=round(float(tensao_v), 4),
            cortar_carga=self.carga_cortada,
            mensagem=msg,
        )
        self.ultima_leitura = res
        return res

    def avaliar_adc(self, adc_raw: int) -> LeituraTermica:
        return self.avaliar_tensao(adc_para_tensao_v(adc_raw))


def register(ctx):
    monitor = MonitorTermicoNTC()

    def _avaliar(tensao_v: float | None = None, adc_raw: int | None = None, amostras_v: list[float] | None = None) -> dict:
        if amostras_v is not None:
            leitura = monitor.avaliar_amostras_tensao(amostras_v)
        elif adc_raw is not None:
            leitura = monitor.avaliar_adc(adc_raw)
        elif tensao_v is not None:
            leitura = monitor.avaliar_tensao(tensao_v)
        else:
            return {"ok": False, "erro": "Informe tensao_v, adc_raw ou amostras_v."}
        return {
            "ok": True,
            "estado": leitura.estado,
            "temperatura_c": leitura.temperatura_c,
            "tensao_v": leitura.tensao_v,
            "cortar_carga": leitura.cortar_carga,
            "mensagem": leitura.mensagem,
        }

    def _status() -> dict:
        if monitor.ultima_leitura is None:
            return {"ok": True, "estado": "sem_leitura", "cortar_carga": monitor.carga_cortada}
        l = monitor.ultima_leitura
        return {
            "ok": True,
            "estado": l.estado,
            "temperatura_c": l.temperatura_c,
            "tensao_v": l.tensao_v,
            "cortar_carga": l.cortar_carga,
            "mensagem": l.mensagem,
        }

    return [
        {"name": "avaliar_leitura_ntc", "description": "Avalia leitura do NTC (GPIO16) e decide corte no AXP2101.", "run": _avaliar},
        {"name": "status_temperatura_bateria", "description": "Retorna ultimo estado termico da LiPo.", "run": _status},
    ]
