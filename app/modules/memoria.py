"""Ferramentas de memória persistente para o Orbe-OS."""
import re

MAX_KEY_LEN = 40
MAX_VAL_LEN = 200
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _has_control_chars(val):
    return bool(_CTRL_RE.search(val))


def register(ctx):
    def lembrar_preferencia(chave, valor, **_):
        mem = getattr(ctx, "memory", None)
        if not mem:
            return "Memória persistente não está ativa."
        if not isinstance(chave, str) or not isinstance(valor, str):
            return "Informe uma chave e um valor válidos para salvar na memória."
        if _has_control_chars(chave) or _has_control_chars(valor):
            return "Caracteres de controle não são permitidos na memória."
        k = chave.strip()
        v = valor.strip()
        if not k or not v:
            return "Informe uma chave e um valor válidos para salvar na memória."
        if len(k) > MAX_KEY_LEN or len(v) > MAX_VAL_LEN:
            return f"Texto muito longo (máximo {MAX_KEY_LEN} caracteres na chave e {MAX_VAL_LEN} no valor)."
        if not mem.set_pref(k, v):
            return "Não consegui salvar essa preferência na memória agora."
        return f"Anotei: {k} é {v}."

    def esquecer_preferencia(chave, **_):
        mem = getattr(ctx, "memory", None)
        if not mem:
            return "Memória persistente não está ativa."
        if not isinstance(chave, str):
            return "Informe uma chave válida para apagar da memória."
        if _has_control_chars(chave):
            return "Caracteres de controle não são permitidos na memória."
        k = chave.strip()
        if not k:
            return "Informe uma chave válida para apagar da memória."
        if len(k) > MAX_KEY_LEN:
            return f"Chave muito longa (máximo {MAX_KEY_LEN} caracteres)."
        if mem.delete_pref(k):
            return f"Esqueci a preferência {k}."
        return f"Não encontrei nenhuma preferência chamada {k}."

    def ver_memoria(**_):
        mem = getattr(ctx, "memory", None)
        if not mem:
            return "Memória persistente não está ativa."
        s = mem.summary()
        if isinstance(s, str) and s.strip():
            return s.strip()
        return "Ainda não tenho preferências salvas."

    return [
        {
            "name": "lembrar_preferencia",
            "description": "Salva uma preferência ou fato durável do usuário na memória local do pingente.",
            "parameters": {
                "type": "object",
                "properties": {
                    "chave": {"type": "string", "description": "Nome curto da preferência (ex.: nome, café, música)."},
                    "valor": {"type": "string", "description": "Valor a lembrar."},
                },
                "required": ["chave", "valor"],
            },
            "run": lembrar_preferencia,
        },
        {
            "name": "esquecer_preferencia",
            "description": "Remove uma preferência salva anteriormente na memória local do pingente.",
            "parameters": {
                "type": "object",
                "properties": {
                    "chave": {"type": "string", "description": "Nome da preferência a apagar (ex.: café, música)."},
                },
                "required": ["chave"],
            },
            "run": esquecer_preferencia,
        },
        {
            "name": "ver_memoria",
            "description": "Lista as preferências salvas do usuário na memória do pingente.",
            "parameters": {"type": "object", "properties": {}},
            "run": ver_memoria,
        },
    ]
