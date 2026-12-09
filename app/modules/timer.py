import threading, time


def register(ctx):
    ativos, n = {}, [0]

    def lembrete(minutos, texto="Seu tempo acabou", **_):
        n[0] += 1; k = n[0]; seg = float(minutos) * 60

        def disparar():
            ativos.pop(k, None); ctx.beep(1200, 0.2); ctx.say(f"Lembrete: {texto}")
        t = threading.Timer(seg, disparar); t.daemon = True; t.start()
        ativos[k] = (t, texto, time.time() + seg)
        return f"lembrete em {float(minutos):g} minutos: {texto}"

    def listar(**_):
        if not ativos: return "nenhum lembrete ativo"
        return "; ".join(f"{tx} em {max(0, int((f - time.time()) / 60))} min" for _, tx, f in ativos.values())

    def cancelar(**_):
        for t, _, _ in ativos.values(): t.cancel()
        c = len(ativos); ativos.clear(); return f"{c} lembretes cancelados"

    return [
        {"name": "lembrete", "description": "Cria timer/lembrete que fala depois de N minutos.",
         "parameters": {"type": "object", "properties": {"minutos": {"type": "number"}, "texto": {"type": "string"}},
                        "required": ["minutos"]}, "run": lembrete},
        {"name": "listar_lembretes", "description": "Lista lembretes ativos.", "run": listar},
        {"name": "cancelar_lembretes", "description": "Cancela todos os lembretes.", "run": cancelar},
    ]
