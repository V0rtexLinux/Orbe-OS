import math
import re
import requests

MAX_CIDADE_LEN = 100
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _clean_text(val, max_len=MAX_CIDADE_LEN):
    if not isinstance(val, str):
        return ""
    return re.sub(r"\s+", " ", _CTRL_RE.sub(" ", val)).strip()[:max_len]

import core
from cache import cache_get, cache_put, idade


def _finite_num(val):
    if isinstance(val, bool) or val is None:
        raise ValueError("invalid_number")
    f = float(val)
    if not math.isfinite(f):
        raise ValueError("non_finite_number")
    return f

CODES = {0: "céu limpo", 1: "quase sem nuvens", 2: "parcialmente nublado", 3: "nublado", 45: "neblina", 48: "neblina",
         51: "garoa fraca", 53: "garoa", 55: "garoa forte", 61: "chuva fraca", 63: "chuva", 65: "chuva forte",
         80: "pancadas fracas", 81: "pancadas de chuva", 82: "pancadas fortes", 95: "trovoadas", 96: "trovoadas com granizo", 99: "trovoadas com granizo"}


def register(ctx):
    def clima(cidade="", dia=0, **_):
        cidade_str = _clean_text(cidade, MAX_CIDADE_LEN)
        if isinstance(dia, bool):
            dia_idx = 0
        else:
            try:
                dia_idx = int(dia)
            except (ValueError, TypeError, OverflowError):
                dia_idx = 0
        chave = (core._norm(cidade_str).strip() if cidade_str else "") or "aqui"
        try:
            if core.want_offline(ctx.cfg):
                raise requests.exceptions.ConnectionError("modo offline")
            if cidade_str:
                with requests.get("https://geocoding-api.open-meteo.com/v1/search",
                                  params={"name": cidade_str, "count": 1, "language": "pt"}, timeout=8) as rg:
                    rg.raise_for_status()
                    gd = rg.json()
                g = gd.get("results") if isinstance(gd, dict) else None
                if not isinstance(g, list) or not g or not isinstance(g[0], dict):
                    return "cidade não encontrada"
                raw_nome = g[0].get("name")
                nome = _clean_text(str(raw_nome) if raw_nome is not None else "", MAX_CIDADE_LEN) or cidade_str
                lat, lon = _finite_num(g[0]["latitude"]), _finite_num(g[0]["longitude"])
            else:
                loc = ctx.location() or {}
                if not isinstance(loc, dict) or loc.get("lat") is None or loc.get("lon") is None:
                    return "localização indisponível no momento"
                lat, lon, nome = _finite_num(loc["lat"]), _finite_num(loc["lon"]), "aqui"
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                raise ValueError("coords_out_of_range")
            with requests.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 3,
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max"}, timeout=8) as rf:
                rf.raise_for_status()
                d = rf.json()
            if not isinstance(d, dict):
                return "não consegui ler a previsão do tempo agora"
            c, dl = d.get("current"), d.get("daily")
            if not isinstance(c, dict) or not isinstance(dl, dict):
                return "não consegui ler a previsão do tempo agora"
            mins = dl["temperature_2m_min"]
            maxs = dl["temperature_2m_max"]
            probs = dl["precipitation_probability_max"]
            if not (isinstance(mins, list) and isinstance(maxs, list) and isinstance(probs, list)):
                return "não consegui ler a previsão do tempo agora"
            n_days = min(len(mins), len(maxs), len(probs))
            if n_days == 0:
                return "não consegui ler a previsão do tempo agora"
            i = max(0, min(n_days - 1, dia_idx))
            temp_now = _finite_num(c["temperature_2m"])
            temp_app = _finite_num(c["apparent_temperature"])
            wind_now = _finite_num(c["wind_speed_10m"])
            temp_min = _finite_num(mins[i])
            temp_max = _finite_num(maxs[i])
            prob_rain = _finite_num(probs[i])
            wcode = c.get("weather_code")
            desc_clima = "tempo variável" if isinstance(wcode, bool) else CODES.get(wcode, "tempo variável")
            resposta = (f"{nome}: agora {temp_now:.0f} graus, sensação {temp_app:.0f}, "
                        f"{desc_clima}, vento {wind_now:.0f} km/h. "
                        f"Dia {i} (0=hoje): mínima {temp_min:.0f}, máxima {temp_max:.0f}, "
                        f"chance de chuva {prob_rain:.0f}%.")
            cache_put(ctx.cfg, "clima", chave, resposta, nome=nome)
            return resposta
        except requests.exceptions.RequestException:
            salvo = cache_get(ctx.cfg, "clima", chave)
            if isinstance(salvo, dict) and isinstance(salvo.get("v"), str) and salvo["v"].strip():
                return f"Sem internet. Previsão salva {idade(salvo.get('t'))}: {salvo['v'].strip()}"
            return "Sem internet e ainda não tenho uma previsão salva para esse lugar."
        except (KeyError, IndexError, ValueError, TypeError):
            return "não consegui ler a previsão do tempo agora"

    return [{"name": "clima", "description": "Clima atual e previsão (hoje, amanhã, depois). Sem cidade usa a localização atual. Sem internet usa a última previsão salva.",
             "parameters": {"type": "object", "properties": {"cidade": {"type": "string"},
                            "dia": {"type": "integer", "description": "0 hoje, 1 amanhã, 2 depois de amanhã"}}},
             "run": clima}]
