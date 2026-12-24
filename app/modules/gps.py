import math
import re
import threading
import requests

import core
from cache import cache_get, cache_put, idade

UA = {"User-Agent": "pingente-ia/1.0"}
MAX_DESTINO_LEN = 160
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _clean_text(s, max_len=None):
    if not isinstance(s, str):
        return ""
    out = re.sub(r"\s+", " ", _CTRL_RE.sub(" ", s)).strip()
    return out[:max_len] if max_len is not None else out
ROTA = {"a_pe": "routed-foot", "bicicleta": "routed-bike", "carro": "routed-car"}
PERTO = {"a_pe": 30, "bicicleta": 50, "carro": 120}
MOD = {"left": "à esquerda", "right": "à direita", "slight left": "levemente à esquerda", "slight right": "levemente à direita",
       "sharp left": "fechando à esquerda", "sharp right": "fechando à direita", "uturn": "fazendo o retorno", "straight": "em frente"}


def _valid_coords(lat, lon):
    if lat is None or lon is None or isinstance(lat, bool) or isinstance(lon, bool):
        return False
    try:
        la, lo = float(lat), float(lon)
    except (ValueError, TypeError):
        return False
    return math.isfinite(la) and math.isfinite(lo) and (-90.0 <= la <= 90.0) and (-180.0 <= lo <= 180.0)


def _valid_loc(loc):
    if not isinstance(loc, dict):
        return False
    return _valid_coords(loc.get("lat"), loc.get("lon"))


def _sanitize_non_negative(val, default=0.0):
    if isinstance(val, bool) or val is None:
        return default
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(f) or f < 0.0:
        return default
    return f


def _cached_coords(salvo):
    """Extrai (lat, lon) válidos de uma entrada de cache de geocode, ou None se corrompida."""
    if not isinstance(salvo, dict):
        return None
    v = salvo.get("v")
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        return None
    if not _valid_coords(v[0], v[1]):
        return None
    return (float(v[0]), float(v[1]))


def frase(step):
    if not isinstance(step, dict):
        return "Siga em frente"
    m = step.get("maneuver")
    if not isinstance(m, dict):
        return "Siga em frente"
    rua = _clean_text(step.get("name", ""), MAX_DESTINO_LEN)
    t = m.get("type", "")
    mod_raw = m.get("modifier", "")
    mod = MOD.get(mod_raw, "") if isinstance(mod_raw, str) else ""
    if t == "arrive":
        return "Você chegou ao destino"
    if t in ("roundabout", "rotary"):
        ex = m.get("exit")
        if isinstance(ex, int) and not isinstance(ex, bool) and ex > 0:
            return f"Na rotatória, pegue a saída {ex}"
        return "Entre na rotatória"
    verbo = "Vire" if t in ("turn", "end of road") else "Mantenha-se" if t == "fork" else "Siga"
    return f"{verbo} {mod or 'em frente'}" + (f" na {rua}" if rua else "")


def register(ctx):
    nav_lock = threading.Lock()
    active_stop = [None]
    cfg = ctx.cfg

    def _new_session():
        ev = threading.Event()
        with nav_lock:
            if active_stop[0] is not None:
                active_stop[0].set()
            active_stop[0] = ev
        return ev

    def _stop_session():
        with nav_lock:
            if active_stop[0] is not None:
                active_stop[0].set()
                active_stop[0] = None

    def _chave(q):
        return core._norm(q or "").strip()

    def _locais():
        locais = {}
        raw_places = cfg.get("places") if isinstance(cfg, dict) else None
        if isinstance(raw_places, dict):
            for nome, p in raw_places.items():
                if isinstance(nome, str) and isinstance(p, dict) and _valid_coords(p.get("lat"), p.get("lon")):
                    locais[_chave(nome)] = (float(p["lat"]), float(p["lon"]))
        casa = cfg.get("home") or {}
        if "casa" not in locais and isinstance(casa, dict) and _valid_coords(casa.get("lat"), casa.get("lon")):
            locais["casa"] = (float(casa["lat"]), float(casa["lon"]))
        return locais

    def geocode(q, loc, usar_rede=True):
        chave = _chave(q)
        salvo = cache_get(cfg, "geocode", chave) if chave else None
        if not usar_rede:
            return _cached_coords(salvo)
        try:
            lat, lon = float(loc["lat"]), float(loc["lon"])
            left = max(-180.0, lon - 0.6)
            right = min(180.0, lon + 0.6)
            top = min(90.0, lat + 0.6)
            bottom = max(-90.0, lat - 0.6)
            v = f"{left},{top},{right},{bottom}"
            with requests.get("https://nominatim.openstreetmap.org/search", headers=UA, timeout=8,
                              params={"q": q, "format": "json", "limit": 1, "viewbox": v}) as resp:
                resp.raise_for_status()
                r = resp.json()
            if isinstance(r, list) and r and isinstance(r[0], dict) and _valid_coords(r[0].get("lat"), r[0].get("lon")):
                alvo = (float(r[0]["lat"]), float(r[0]["lon"]))
                if chave:
                    cache_put(cfg, "geocode", chave, list(alvo))
                return alvo
        except (requests.exceptions.RequestException, KeyError, ValueError, TypeError):
            pass
        return _cached_coords(salvo)

    def loop(steps, modo, stop_ev):
        perto, longe, k, avisou = PERTO[modo], PERTO[modo] * 3, 1, set()
        while not stop_ev.is_set() and k < len(steps):
            try:
                loc = ctx.location()
                if _valid_loc(loc):
                    step = steps[k]
                    man = step.get("maneuver") if isinstance(step, dict) else None
                    coords = man.get("location") if isinstance(man, dict) else None
                    if not isinstance(coords, (list, tuple)) or len(coords) < 2 or not _valid_coords(coords[1], coords[0]):
                        k += 1
                        continue
                    lon2, lat2 = float(coords[0]), float(coords[1])
                    d = core.haversine(float(loc["lat"]), float(loc["lon"]), lat2, lon2)
                    if d <= perto:
                        ctx.say("Agora, " + frase(step).lower())
                        k += 1
                    elif d <= longe and k not in avisou:
                        avisou.add(k)
                        ctx.say(f"Em {int(round(d, -1))} metros, {frase(step).lower()}")
            except Exception:
                pass
            stop_ev.wait(2)

    def reta(alvo, nome, stop_ev):
        """Navegação offline simples: distância e direção em linha reta."""
        if not isinstance(alvo, (list, tuple)) or len(alvo) < 2 or not _valid_coords(alvo[0], alvo[1]):
            return
        ultimo = None
        while not stop_ev.is_set():
            try:
                loc = ctx.location()
                if _valid_loc(loc):
                    lat_cur, lon_cur = float(loc["lat"]), float(loc["lon"])
                    d = core.haversine(lat_cur, lon_cur, alvo[0], alvo[1])
                    if d < 25:
                        ctx.say(f"Você chegou perto de {nome}.")
                        break
                    b = core.compass(core.bearing(lat_cur, lon_cur, alvo[0], alvo[1]))
                    if ultimo is None or d < ultimo * 0.8 or d - ultimo > 50:
                        ctx.say(f"Faltam {int(round(d, -1))} metros, na direção {b}.")
                        ultimo = d
            except Exception:
                pass
            stop_ev.wait(6)

    def navegar_offline(destino, modo, chave, loc, stop_ev):
        salvo = cache_get(cfg, "rotas", chave)
        if isinstance(salvo, dict):
            e = salvo.get("v")
            if isinstance(e, dict):
                steps = e.get("steps")
                if isinstance(steps, list) and steps:
                    dist_km = _sanitize_non_negative(e.get("distance", 0.0)) / 1000.0
                    dur_min = _sanitize_non_negative(e.get("duration", 0.0)) / 60.0
                    threading.Thread(target=loop, args=(steps, modo, stop_ev), daemon=True).start()
                    return (f"Sem internet. Usando a rota salva {idade(salvo.get('t'))}: "
                            f"{dist_km:.1f} km, cerca de {dur_min:.0f} minutos. "
                            f"Primeira instrução: {frase(steps[0])}.")
        alvo = _locais().get(_chave(destino)) or geocode(destino, loc, usar_rede=False)
        if not alvo:
            return (f"Sem internet e não tenho rota nem local salvo para {destino}. "
                    "Conecte para traçar a rota ou salve o local em places no config.json.")
        lat, lon = float(loc["lat"]), float(loc["lon"])
        d = core.haversine(lat, lon, alvo[0], alvo[1])
        b = core.compass(core.bearing(lat, lon, alvo[0], alvo[1]))
        threading.Thread(target=reta, args=(alvo, destino, stop_ev), daemon=True).start()
        aviso = "" if loc.get("fonte") == "gps" else " (sem GPS, usando a última posição conhecida)"
        return (f"Sem internet. Vou guiar em linha reta até {destino}: {d/1000:.1f} km, "
                f"direção {b}. As instruções são aproximadas, sem ruas{aviso}.")

    def navegar(destino, modo="a_pe", **_):
        destino = _clean_text(destino, MAX_DESTINO_LEN)
        if not destino:
            return "informe um destino para navegar"
        loc = ctx.location()
        if not _valid_loc(loc):
            return "localização indisponível no momento"
        stop_ev = _new_session()
        modo = modo if (isinstance(modo, str) and modo in ROTA) else "a_pe"
        chave = f"{modo}:{_chave(destino)}"
        if loc.get("fonte") != "gps":
            aviso = " (sem GPS: usando localização aproximada, as instruções por voz podem errar)"
        else:
            aviso = ""
        try:
            if core.want_offline(ctx.cfg):
                raise requests.exceptions.ConnectionError("modo offline")
            alvo = _locais().get(_chave(destino)) or geocode(destino, loc)
            if not alvo:
                return "destino não encontrado"
            lat, lon = float(loc["lat"]), float(loc["lon"])
            url = (f"https://routing.openstreetmap.de/{ROTA[modo]}/route/v1/driving/"
                   f"{lon},{lat};{alvo[1]},{alvo[0]}")
            with requests.get(url, params={"steps": "true", "overview": "false"}, headers=UA, timeout=10) as resp:
                resp.raise_for_status()
                r = resp.json()
            if not isinstance(r, dict) or r.get("code") != "Ok":
                return "não consegui traçar a rota"
            rota = r["routes"][0]
            steps = rota["legs"][0]["steps"]
            if not isinstance(steps, list) or not steps:
                return "não consegui traçar a rota"
            dist_m = _sanitize_non_negative(rota.get("distance", 0.0))
            dur_s = _sanitize_non_negative(rota.get("duration", 0.0))
            cache_put(cfg, "rotas", chave, {"steps": steps, "distance": dist_m,
                                            "duration": dur_s, "destino": destino})
            threading.Thread(target=loop, args=(steps, modo, stop_ev), daemon=True).start()
            return (f"rota de {dist_m/1000:.1f} km, cerca de {dur_s/60:.0f} minutos. "
                    f"Primeira instrução: {frase(steps[0])}. Navegação iniciada{aviso}")
        except (requests.exceptions.RequestException, KeyError, IndexError, ValueError, TypeError):
            return navegar_offline(destino, modo, chave, loc, stop_ev)

    def parar(**_):
        _stop_session()
        return "navegação encerrada"

    def onde(**_):
        loc = ctx.location()
        if not _valid_loc(loc):
            return "localização indisponível no momento"
        lat, lon = float(loc["lat"]), float(loc["lon"])
        chave = f"{lat:.3f},{lon:.3f}"
        salvo = cache_get(cfg, "rua", chave)
        try:
            if core.want_offline(ctx.cfg):
                raise requests.exceptions.ConnectionError("modo offline")
            with requests.get("https://nominatim.openstreetmap.org/reverse", headers=UA, timeout=8,
                              params={"format": "json", "lat": lat, "lon": lon, "zoom": 17}) as resp:
                resp.raise_for_status()
                r = resp.json()
            raw_addr = r.get("address") if isinstance(r, dict) else None
            a = raw_addr if isinstance(raw_addr, dict) else {}
            cidade = next((_clean_text(a.get(k), MAX_DESTINO_LEN) for k in ("city", "town", "village", "municipality")
                           if _clean_text(a.get(k), MAX_DESTINO_LEN)), "")
            parts = [_clean_text(x, MAX_DESTINO_LEN) for x in (a.get("road"), a.get("suburb"), cidade)
                     if _clean_text(x, MAX_DESTINO_LEN)]
            endereco = ", ".join(parts) or "local desconhecido"
            cache_put(cfg, "rua", chave, endereco)
            return endereco
        except (requests.exceptions.RequestException, ValueError, TypeError):
            if isinstance(salvo, dict) and isinstance(salvo.get("v"), str) and salvo["v"].strip():
                return f"{salvo['v'].strip()} (informação salva {idade(salvo.get('t'))})"
            locais = _locais()
            if locais:
                nome = min(locais, key=lambda n: core.haversine(lat, lon, locais[n][0], locais[n][1]))
                return (f"Sem internet. Coordenadas {lat:.4f}, {lon:.4f}. "
                        f"Você está perto de {nome}.")
            return f"Sem internet. Coordenadas {lat:.4f}, {lon:.4f}."

    return [
        {"name": "navegar", "description": "Traça rota até um destino e dá instruções de voz curva a curva. Sem internet usa rota salva ou linha reta até um local salvo.",
         "parameters": {"type": "object", "properties": {"destino": {"type": "string"},
                        "modo": {"type": "string", "enum": ["a_pe", "carro", "bicicleta"]}}, "required": ["destino"]},
         "run": navegar},
        {"name": "parar_navegacao", "description": "Encerra a navegação em andamento.", "run": parar},
        {"name": "onde_estou", "description": "Diz a rua e o bairro onde o usuário está. Sem internet usa o último endereço salvo.", "run": onde},
    ]
