import threading, requests
import core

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

    def geocode(q, loc):
        v = f"{loc['lon']-0.6},{loc['lat']+0.6},{loc['lon']+0.6},{loc['lat']-0.6}"
        r = requests.get("https://nominatim.openstreetmap.org/search", headers=UA, timeout=8,
                         params={"q": q, "format": "json", "limit": 1, "viewbox": v}).json()
        return (float(r[0]["lat"]), float(r[0]["lon"])) if r else None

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

    def navegar(destino, modo="a_pe", **_):
        stop.set(); stop.clear()
        loc = ctx.location()
        if loc["fonte"] != "gps":
            aviso = " (sem GPS: usando localização aproximada, as instruções por voz podem errar)"
        else:
            aviso = ""
        alvo = geocode(destino, loc)
        if not alvo: return "destino não encontrado"
        modo = modo if modo in ROTA else "a_pe"
        url = (f"https://routing.openstreetmap.de/{ROTA[modo]}/route/v1/driving/"
               f"{loc['lon']},{loc['lat']};{alvo[1]},{alvo[0]}")
        r = requests.get(url, params={"steps": "true", "overview": "false"}, headers=UA, timeout=10).json()
        if r.get("code") != "Ok": return "não consegui traçar a rota"
        rota = r["routes"][0]; steps = rota["legs"][0]["steps"]
        threading.Thread(target=loop, args=(steps, modo), daemon=True).start()
        return (f"rota de {rota['distance']/1000:.1f} km, cerca de {rota['duration']/60:.0f} minutos. "
                f"Primeira instrução: {frase(steps[0])}. Navegação iniciada{aviso}")

    def parar(**_):
        stop.set(); return "navegação encerrada"

    def onde(**_):
        loc = ctx.location()
        r = requests.get("https://nominatim.openstreetmap.org/reverse", headers=UA, timeout=8,
                         params={"format": "json", "lat": loc["lat"], "lon": loc["lon"], "zoom": 17}).json()
        a = r.get("address", {})
        return ", ".join(x for x in (a.get("road"), a.get("suburb"), a.get("city") or a.get("town")) if x) or "local desconhecido"

    return [
        {"name": "navegar", "description": "Traça rota até um destino e dá instruções de voz curva a curva.",
         "parameters": {"type": "object", "properties": {"destino": {"type": "string"},
                        "modo": {"type": "string", "enum": ["a_pe", "carro", "bicicleta"]}}, "required": ["destino"]},
         "run": navegar},
        {"name": "parar_navegacao", "description": "Encerra a navegação em andamento.", "run": parar},
        {"name": "onde_estou", "description": "Diz a rua e o bairro onde o usuário está.", "run": onde},
    ]
