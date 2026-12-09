import threading, requests
import core
from cache import cache_get, cache_put, idade

UA = {"User-Agent": "pingente-ia/1.0"}
ROTA = {"a_pe": "routed-foot", "bicicleta": "routed-bike", "carro": "routed-car"}
PERTO = {"a_pe": 30, "bicicleta": 50, "carro": 120}
MOD = {"left": "à esquerda", "right": "à direita", "slight left": "levemente à esquerda", "slight right": "levemente à direita",
       "sharp left": "fechando à esquerda", "sharp right": "fechando à direita", "uturn": "fazendo o retorno", "straight": "em frente"}


def frase(step):
    m, rua = step["maneuver"], step.get("name", "")
    t, mod = m["type"], MOD.get(m.get("modifier", ""), "")
    if t == "arrive": return "Você chegou ao destino"
    if t in ("roundabout", "rotary"): return f"Na rotatória, pegue a saída {m.get('exit', '')}"
    verbo = "Vire" if t in ("turn", "end of road") else "Mantenha-se" if t == "fork" else "Siga"
    return f"{verbo} {mod or 'em frente'}" + (f" na {rua}" if rua else "")


def register(ctx):
    stop = threading.Event()
    cfg = ctx.cfg

    def _chave(q):
        return core._norm(q or "").strip()

    def _locais():
        locais = {}
        for nome, p in (cfg.get("places") or {}).items():
            try:
                locais[_chave(nome)] = (float(p["lat"]), float(p["lon"]))
            except (KeyError, TypeError, ValueError):
                pass
        casa = cfg.get("home") or {}
        if "casa" not in locais and "lat" in casa and "lon" in casa:
            try:
                locais["casa"] = (float(casa["lat"]), float(casa["lon"]))
            except (TypeError, ValueError):
                pass
        return locais

    def geocode(q, loc, usar_rede=True):
        chave = _chave(q)
        salvo = cache_get(cfg, "geocode", chave)
        if not usar_rede:
            return tuple(salvo["v"]) if salvo else None
        try:
            v = f"{loc['lon']-0.6},{loc['lat']+0.6},{loc['lon']+0.6},{loc['lat']-0.6}"
            r = requests.get("https://nominatim.openstreetmap.org/search", headers=UA, timeout=8,
                             params={"q": q, "format": "json", "limit": 1, "viewbox": v}).json()
            if r:
                alvo = (float(r[0]["lat"]), float(r[0]["lon"]))
                cache_put(cfg, "geocode", chave, list(alvo))
                return alvo
        except (requests.exceptions.RequestException, KeyError, ValueError, TypeError):
            pass
        return tuple(salvo["v"]) if salvo else None

    def loop(steps, modo):
        perto, longe, k, avisou = PERTO[modo], PERTO[modo] * 3, 1, set()
        while not stop.is_set() and k < len(steps):
            loc = ctx.location()
            lon2, lat2 = steps[k]["maneuver"]["location"]
            d = core.haversine(loc["lat"], loc["lon"], lat2, lon2)
            if d <= perto:
                ctx.say("Agora, " + frase(steps[k]).lower()); k += 1
            elif d <= longe and k not in avisou:
                avisou.add(k); ctx.say(f"Em {int(round(d, -1))} metros, {frase(steps[k]).lower()}")
            stop.wait(2)

    def reta(alvo, nome):
        """Navegação offline simples: distância e direção em linha reta."""
        ultimo = None
        while not stop.is_set():
            loc = ctx.location()
            d = core.haversine(loc["lat"], loc["lon"], alvo[0], alvo[1])
            if d < 25:
                ctx.say(f"Você chegou perto de {nome}."); break
            b = core.compass(core.bearing(loc["lat"], loc["lon"], alvo[0], alvo[1]))
            if ultimo is None or d < ultimo * 0.8 or d - ultimo > 50:
                ctx.say(f"Faltam {int(round(d, -1))} metros, na direção {b}.")
                ultimo = d
            stop.wait(6)

    def navegar_offline(destino, modo, chave, loc):
        salvo = cache_get(cfg, "rotas", chave)
        if salvo:
            e = salvo.get("v") or {}
            steps = e.get("steps") or []
            if steps:
                threading.Thread(target=loop, args=(steps, modo), daemon=True).start()
                return (f"Sem internet. Usando a rota salva {idade(salvo['t'])}: "
                        f"{e.get('distance', 0)/1000:.1f} km, cerca de {e.get('duration', 0)/60:.0f} minutos. "
                        f"Primeira instrução: {frase(steps[0])}.")
        alvo = _locais().get(_chave(destino)) or geocode(destino, loc, usar_rede=False)
        if not alvo:
            return (f"Sem internet e não tenho rota nem local salvo para {destino}. "
                    "Conecte para traçar a rota ou salve o local em places no config.json.")
        d = core.haversine(loc["lat"], loc["lon"], alvo[0], alvo[1])
        b = core.compass(core.bearing(loc["lat"], loc["lon"], alvo[0], alvo[1]))
        threading.Thread(target=reta, args=(alvo, destino), daemon=True).start()
        aviso = "" if loc.get("fonte") == "gps" else " (sem GPS, usando a última posição conhecida)"
        return (f"Sem internet. Vou guiar em linha reta até {destino}: {d/1000:.1f} km, "
                f"direção {b}. As instruções são aproximadas, sem ruas{aviso}.")

    def navegar(destino, modo="a_pe", **_):
        stop.set(); stop.clear()
        modo = modo if modo in ROTA else "a_pe"
        chave = f"{modo}:{_chave(destino)}"
        loc = ctx.location()
        if loc["fonte"] != "gps":
            aviso = " (sem GPS: usando localização aproximada, as instruções por voz podem errar)"
        else:
            aviso = ""
        try:
            if core.want_offline(ctx.cfg):
                raise requests.exceptions.ConnectionError("modo offline")
            alvo = geocode(destino, loc)
            if not alvo: return "destino não encontrado"
            url = (f"https://routing.openstreetmap.de/{ROTA[modo]}/route/v1/driving/"
                   f"{loc['lon']},{loc['lat']};{alvo[1]},{alvo[0]}")
            r = requests.get(url, params={"steps": "true", "overview": "false"}, headers=UA, timeout=10).json()
            if r.get("code") != "Ok": return "não consegui traçar a rota"
            rota = r["routes"][0]; steps = rota["legs"][0]["steps"]
            cache_put(cfg, "rotas", chave, {"steps": steps, "distance": rota["distance"],
                                            "duration": rota["duration"], "destino": destino})
            threading.Thread(target=loop, args=(steps, modo), daemon=True).start()
            return (f"rota de {rota['distance']/1000:.1f} km, cerca de {rota['duration']/60:.0f} minutos. "
                    f"Primeira instrução: {frase(steps[0])}. Navegação iniciada{aviso}")
        except requests.exceptions.RequestException:
            return navegar_offline(destino, modo, chave, loc)
        except (KeyError, ValueError, TypeError):
            return navegar_offline(destino, modo, chave, loc)

    def parar(**_):
        stop.set(); return "navegação encerrada"

    def onde(**_):
        loc = ctx.location()
        chave = f"{loc['lat']:.3f},{loc['lon']:.3f}"
        salvo = cache_get(cfg, "rua", chave)
        try:
            if core.want_offline(ctx.cfg):
                raise requests.exceptions.ConnectionError("modo offline")
            r = requests.get("https://nominatim.openstreetmap.org/reverse", headers=UA, timeout=8,
                             params={"format": "json", "lat": loc["lat"], "lon": loc["lon"], "zoom": 17}).json()
            a = r.get("address", {})
            endereco = ", ".join(x for x in (a.get("road"), a.get("suburb"), a.get("city") or a.get("town")) if x) or "local desconhecido"
            cache_put(cfg, "rua", chave, endereco)
            return endereco
        except (requests.exceptions.RequestException, ValueError, TypeError):
            if salvo:
                return f"{salvo['v']} (informação salva {idade(salvo['t'])})"
            locais = _locais()
            if locais:
                nome = min(locais, key=lambda n: core.haversine(loc["lat"], loc["lon"], locais[n][0], locais[n][1]))
                return (f"Sem internet. Coordenadas {loc['lat']:.4f}, {loc['lon']:.4f}. "
                        f"Você está perto de {nome}.")
            return f"Sem internet. Coordenadas {loc['lat']:.4f}, {loc['lon']:.4f}."

    return [
        {"name": "navegar", "description": "Traça rota até um destino e dá instruções de voz curva a curva. Sem internet usa rota salva ou linha reta até um local salvo.",
         "parameters": {"type": "object", "properties": {"destino": {"type": "string"},
                        "modo": {"type": "string", "enum": ["a_pe", "carro", "bicicleta"]}}, "required": ["destino"]},
         "run": navegar},
        {"name": "parar_navegacao", "description": "Encerra a navegação em andamento.", "run": parar},
        {"name": "onde_estou", "description": "Diz a rua e o bairro onde o usuário está. Sem internet usa o último endereço salvo.", "run": onde},
    ]
