import datetime
import re

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None

DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
MAX_TZ_LEN = 64
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _resolve_tz(tz_name):
    if ZoneInfo is None or not isinstance(tz_name, str):
        return None
    s = tz_name.strip()
    if not s or len(s) > MAX_TZ_LEN or ".." in s or _CTRL_RE.search(s):
        return None
    try:
        return ZoneInfo(s)
    except Exception:
        return None


def register(ctx):
    def hora_data(fuso=None, **_):
        cfg = ctx.get("cfg") if isinstance(ctx, dict) else getattr(ctx, "cfg", None)
        cfg_tz = cfg.get("timezone") if isinstance(cfg, dict) else None
        tz = _resolve_tz(fuso) if fuso is not None else None
        if tz is None and cfg_tz is not None:
            tz = _resolve_tz(cfg_tz)
        n = datetime.datetime.now(tz) if tz is not None else datetime.datetime.now()
        base = f"{DIAS[n.weekday()]}, {n.day} de {MESES[n.month - 1]} de {n.year}, {n:%H:%M}"
        if n.year < 2025:
            return base + " (aviso: relógio sem sincronização NTP)"
        return base

    return [{
        "name": "hora_data",
        "description": "Hora e data atuais.",
        "parameters": {"type": "object", "properties": {"fuso": {"type": "string", "description": "Fuso horário IANA opcional (ex.: America/Sao_Paulo, UTC)."}}},
        "run": hora_data,
    }]
