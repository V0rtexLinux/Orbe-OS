import requests

import core
from cache import cache_get, cache_put, idade

CODES = {0: "céu limpo", 1: "quase sem nuvens", 2: "parcialmente nublado", 3: "nublado", 45: "neblina", 48: "neblina",
         51: "garoa fraca", 53: "garoa", 55: "garoa forte", 61: "chuva fraca", 63: "chuva", 65: "chuva forte",
         80: "pancadas fracas", 81: "pancadas de chuva", 82: "pancadas fortes", 95: "trovoadas", 96: "trovoadas com granizo", 99: "trovoadas com granizo"}


def register(ctx):
    def clima(cidade="", dia=0, **_):
        chave = core._norm(cidade).strip() if cidade else "aqui"
        try:
            if core.want_offline(ctx.cfg):
                raise requests.exceptions.ConnectionError("modo offline")
            if cidade:
                g = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                                 params={"name": cidade, "count": 1, "language": "pt"}, timeout=8).json().get("results")
                if not g:
                    return "cidade não encontrada"
                lat, lon, nome = g[0]["latitude"], g[0]["longitude"], g[0]["name"]
            else:
                loc = ctx.location(); lat, lon, nome = loc["lat"], loc["lon"], "aqui"
            d = requests.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 3,
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max"}, timeout=8).json()
            c, dl, i = d["current"], d["daily"], max(0, min(2, int(dia)))
            resposta = (f"{nome}: agora {c['temperature_2m']:.0f} graus, sensação {c['apparent_temperature']:.0f}, "
                        f"{CODES.get(c['weather_code'], 'tempo variável')}, vento {c['wind_speed_10m']:.0f} km/h. "
                        f"Dia {i} (0=hoje): mínima {dl['temperature_2m_min'][i]:.0f}, máxima {dl['temperature_2m_max'][i]:.0f}, "
                        f"chance de chuva {dl['precipitation_probability_max'][i]}%.")
            cache_put(ctx.cfg, "clima", chave, resposta, nome=nome)
            return resposta
        except requests.exceptions.RequestException:
            salvo = cache_get(ctx.cfg, "clima", chave)
            if salvo:
                return f"Sem internet. Previsão salva {idade(salvo['t'])}: {salvo['v']}"
            return "Sem internet e ainda não tenho uma previsão salva para esse lugar."
        except (KeyError, ValueError, TypeError):
            return "não consegui ler a previsão do tempo agora"
    return [{"name": "clima", "description": "Clima atual e previsão (hoje, amanhã, depois). Sem cidade usa a localização atual. Sem internet usa a última previsão salva.",
             "parameters": {"type": "object", "properties": {"cidade": {"type": "string"},
                            "dia": {"type": "integer", "description": "0 hoje, 1 amanhã, 2 depois de amanhã"}}},
             "run": clima}]
