"""Perfis de tela, energia e modos operacionais para as variações do Orbe-OS.

Plataforma alvo:
- Pingente / Dock de Mesa / Clip: Raspberry Pi Zero 2 W (Python 3) + Waveshare SKU 31261.
- Relógio (pulso): perfil de operação enxuto para ESP32-S3 nativo da Waveshare SKU 31261
  (PMIC AXP2101 com carga <= 300 mA e teto térmico de pele < 38 °C).
"""

import re

# Constantes de segurança e limites por variação (alinhados com docs/eletrica_variacoes.md)
MAX_MATERIA_LEN = 60
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")

PERFIL_PADRAO = "pingente"

PERFIS_ORBE = {
    "pingente": {
        "nome": "Orbe Pingente",
        "plataforma": "pi_zero_2w_sku31261",
        "brilho_pct": 85,
        "timeout_tela_s": 20,
        "temp_max_c": 70.0,
        "carga_max_ma": 2100,
        "orientacao_graus": 0,
        "olhos_cor": "#FFFFFF",
        "modo_padrao": "normal",
        "wake_por_gesto": False,
    },
    "relogio": {
        "nome": "Orbe Relógio (Pulso)",
        "plataforma": "esp32_s3_sku31261",
        "brilho_pct": 55,
        "timeout_tela_s": 12,
        "temp_max_c": 38.0,
        "carga_max_ma": 300,
        "orientacao_graus": 0,
        "olhos_cor": "#FFFFFF",
        "modo_padrao": "relogio",
        "wake_por_gesto": True,
    },
    "dock": {
        "nome": "Orbe Dock de Mesa (25°)",
        "plataforma": "pi_zero_2w_sku31261",
        "brilho_pct": 95,
        "timeout_tela_s": 0,
        "temp_max_c": 65.0,
        "carga_max_ma": 2100,
        "orientacao_graus": 0,
        "olhos_cor": "#FFFFFF",
        "modo_padrao": "estudo",
        "wake_por_gesto": False,
    },
    "clip": {
        "nome": "Orbe Clip",
        "plataforma": "pi_zero_2w_sku31261",
        "brilho_pct": 75,
        "timeout_tela_s": 15,
        "temp_max_c": 68.0,
        "carga_max_ma": 1000,
        "orientacao_graus": 0,
        "olhos_cor": "#FFFFFF",
        "modo_padrao": "normal",
        "wake_por_gesto": False,
    },
}

_ALIASES = {
    "pingente": "pingente",
    "pendant": "pingente",
    "padrao": "pingente",
    "padrão": "pingente",
    "relogio": "relogio",
    "relógio": "relogio",
    "pulso": "relogio",
    "watch": "relogio",
    "dock": "dock",
    "mesa": "dock",
    "dock_mesa": "dock",
    "estudo": "dock",
    "clip": "clip",
    "clipe": "clip",
    "lapela": "clip",
    "mochila": "clip",
}


def _clean_text(val, max_len):
    if not isinstance(val, str):
        return ""
    return _CTRL_RE.sub(" ", val).strip()[:max_len]


def _normalizar_perfil(nome):
    if not isinstance(nome, str):
        return None
    chave = _clean_text(nome, 32).lower().replace("-", "_").replace(" ", "_")
    return _ALIASES.get(chave)


def obter_config_perfil(nome):
    """Retorna cópia da configuração do perfil ou None se inválido."""
    chave = _normalizar_perfil(nome)
    if not chave:
        return None
    return dict(PERFIS_ORBE[chave])


def register(ctx):
    def definir_perfil_orbe(perfil, materia="", **_):
        state = getattr(ctx, "state", None)
        if not isinstance(state, dict):
            return "Estado do sistema indisponível."
        chave = _normalizar_perfil(perfil)
        if not chave:
            validos = ", ".join(PERFIS_ORBE.keys())
            return f"Perfil inválido. Use um de: {validos}."

        cfg_perfil = dict(PERFIS_ORBE[chave])
        mat = _clean_text(materia, MAX_MATERIA_LEN)
        state["perfil_hardware"] = chave
        state["perfil_config"] = cfg_perfil
        state["modo"] = cfg_perfil["modo_padrao"]
        state["materia"] = mat if chave == "dock" else ""

        tela_txt = (
            "sempre ligada"
            if cfg_perfil["timeout_tela_s"] == 0
            else f"timeout {cfg_perfil['timeout_tela_s']} s"
        )
        return (
            f"Perfil ativado: {cfg_perfil['nome']} "
            f"(modo {cfg_perfil['modo_padrao']}, brilho {cfg_perfil['brilho_pct']}%, "
            f"tela {tela_txt}, limite térmico {cfg_perfil['temp_max_c']:.0f} °C, "
            f"carga máx. {cfg_perfil['carga_max_ma']} mA)."
        )

    def obter_perfil_orbe(**_):
        state = getattr(ctx, "state", None)
        cfg = getattr(ctx, "cfg", None) or {}
        atual = None
        if isinstance(state, dict):
            atual = _normalizar_perfil(state.get("perfil_hardware", ""))
        if not atual:
            atual = _normalizar_perfil(cfg.get("perfil_hardware", PERFIL_PADRAO)) or PERFIL_PADRAO
        p = PERFIS_ORBE[atual]
        tela_txt = (
            "sempre ligada"
            if p["timeout_tela_s"] == 0
            else f"timeout {p['timeout_tela_s']} s"
        )
        return (
            f"Perfil atual: {p['nome']} ({atual}) — "
            f"modo {p['modo_padrao']}, brilho {p['brilho_pct']}%, tela {tela_txt}, "
            f"teto térmico {p['temp_max_c']:.0f} °C, carga máx. {p['carga_max_ma']} mA."
        )

    return [
        {
            "name": "definir_perfil_orbe",
            "description": (
                "Alterna o perfil de tela, energia e modo do Orbe-OS "
                "(pingente, relogio, dock ou clip)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "perfil": {
                        "type": "string",
                        "enum": ["pingente", "relogio", "dock", "clip"],
                    },
                    "materia": {"type": "string"},
                },
                "required": ["perfil"],
            },
            "run": definir_perfil_orbe,
        },
        {
            "name": "obter_perfil_orbe",
            "description": "Mostra o perfil de hardware/tela ativo e seus limites térmicos e de energia.",
            "parameters": {"type": "object", "properties": {}},
            "run": obter_perfil_orbe,
        },
    ]
