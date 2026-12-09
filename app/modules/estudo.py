def register(ctx):
    def modo_estudo(ativo, materia="", **_):
        ctx.state["modo"] = "estudo" if ativo else "normal"
        ctx.state["materia"] = materia if ativo else ""
        return "modo estudo ligado" if ativo else "modo estudo desligado"

    def modo_traducao(ativo, idioma="inglês", **_):
        ctx.state["traducao"] = idioma if ativo else ""
        return f"tradutor ligado para {idioma}" if ativo else "tradutor desligado"

    return [
        {"name": "modo_estudo", "description": "Liga/desliga o modo estudo (explicações passo a passo).",
         "parameters": {"type": "object", "properties": {"ativo": {"type": "boolean"}, "materia": {"type": "string"}},
                        "required": ["ativo"]}, "run": modo_estudo},
        {"name": "modo_traducao", "description": "Liga/desliga o modo tradutor para um idioma.",
         "parameters": {"type": "object", "properties": {"ativo": {"type": "boolean"}, "idioma": {"type": "string"}},
                        "required": ["ativo"]}, "run": modo_traducao},
    ]
