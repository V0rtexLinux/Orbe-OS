import math
import re
import threading
import time

MAX_MINUTES = 1440.0  # 24 horas
MAX_ACTIVE_TIMERS = 20
MAX_TEXT_LEN = 200
DEFAULT_TEXT = "Seu tempo acabou"
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _sanitize_text(texto):
    if not isinstance(texto, str):
        return DEFAULT_TEXT
    t = re.sub(r"\s+", " ", _CTRL_RE.sub(" ", texto)).strip()[:MAX_TEXT_LEN]
    return t or DEFAULT_TEXT


def register(ctx):
    ativos, n = {}, [0]
    lock = threading.Lock()

    def lembrete(minutos, texto=DEFAULT_TEXT, **_):
        if isinstance(minutos, bool):
            return "tempo inválido: informe minutos positivos"
        try:
            m = float(minutos)
        except (ValueError, TypeError):
            return "tempo inválido: informe um número de minutos"
        if not math.isfinite(m) or m <= 0:
            return "tempo inválido: informe minutos maiores que zero"
        if m > MAX_MINUTES:
            return f"tempo muito longo: máximo de {int(MAX_MINUTES)} minutos"

        msg = _sanitize_text(texto)
        seg = m * 60.0
        with lock:
            if len(ativos) >= MAX_ACTIVE_TIMERS:
                return f"limite de {MAX_ACTIVE_TIMERS} lembretes ativos atingido"
            n[0] += 1
            k = n[0]

            def disparar():
                with lock:
                    ativos.pop(k, None)
                try:
                    ctx.beep(1200, 0.2)
                except Exception:
                    pass
                try:
                    ctx.say(f"Lembrete: {msg}")
                except Exception:
                    pass

            t = threading.Timer(seg, disparar)
            t.daemon = True
            ativos[k] = (t, msg, time.monotonic() + seg)
            t.start()
        return f"lembrete em {m:g} minutos: {msg}"

    def listar(**_):
        with lock:
            if not ativos:
                return "nenhum lembrete ativo"
            itens = list(ativos.values())
        now = time.monotonic()
        parts = []
        for _, tx, f in itens:
            rem = max(0.0, f - now)
            if rem < 59.5:
                parts.append(f"{tx} em {int(round(rem))} s")
            else:
                parts.append(f"{tx} em {max(1, int(round(rem / 60)))} min")
        return "; ".join(parts)

    def cancelar(**_):
        with lock:
            itens = list(ativos.values())
            c = len(itens)
            ativos.clear()
        for t, _, _ in itens:
            t.cancel()
        return f"{c} lembretes cancelados"

    return [
        {"name": "lembrete", "description": "Cria timer/lembrete que fala depois de N minutos.",
         "parameters": {"type": "object", "properties": {"minutos": {"type": "number"}, "texto": {"type": "string"}},
                        "required": ["minutos"]}, "run": lembrete},
        {"name": "listar_lembretes", "description": "Lista lembretes ativos.", "run": listar},
        {"name": "cancelar_lembretes", "description": "Cancela todos os lembretes.", "run": cancelar},
    ]
