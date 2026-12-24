import math
import re

MAX_MATERIA_LEN = 60
MAX_IDIOMA_LEN = 40
_FALSE_STRINGS = {"false", "0", "nao", "não", "off", "no", "desligar", "desligado", ""}
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _clean_text(val, max_len):
    """Remove caracteres de controle ASCII (incl. \r, \n, \x00) e limita tamanho."""
    if not isinstance(val, str):
        return ""
    return _CTRL_RE.sub(" ", val).strip()[:max_len]


def _parse_bool(val):
    """Interpreta booleanos vindos de tool calls (inclusive strings 'false', '0', 'não', 'off')."""
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        if isinstance(val, float) and not math.isfinite(val):
            return False
        return val != 0
    if isinstance(val, str):
        return val.strip().lower() not in _FALSE_STRINGS
    return bool(val)


def register(ctx):
    def modo_estudo(ativo, materia="", **_):
        state = getattr(ctx, "state", None)
        if not isinstance(state, dict):
            return "Estado do sistema indisponível."
        on = _parse_bool(ativo)
        mat = _clean_text(materia, MAX_MATERIA_LEN)
        state["modo"] = "estudo" if on else "normal"
        state["materia"] = mat if on else ""
        return "modo estudo ligado" if on else "modo estudo desligado"

    def modo_traducao(ativo, idioma="inglês", **_):
        state = getattr(ctx, "state", None)
        if not isinstance(state, dict):
            return "Estado do sistema indisponível."
        on = _parse_bool(ativo)
        lang = _clean_text(idioma, MAX_IDIOMA_LEN) or "inglês"
        state["traducao"] = lang if on else ""
        return f"tradutor ligado para {lang}" if on else "tradutor desligado"

    return [
        {"name": "modo_estudo", "description": "Liga/desliga o modo estudo (explicações passo a passo).",
         "parameters": {"type": "object", "properties": {"ativo": {"type": "boolean"}, "materia": {"type": "string"}},
                        "required": ["ativo"]}, "run": modo_estudo},
        {"name": "modo_traducao", "description": "Liga/desliga o modo tradutor para um idioma.",
         "parameters": {"type": "object", "properties": {"ativo": {"type": "boolean"}, "idioma": {"type": "string"}},
                        "required": ["ativo"]}, "run": modo_traducao},
    ]
