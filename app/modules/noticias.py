import requests
import xml.etree.ElementTree as ET

import core
from cache import cache_get, cache_put, idade


def register(ctx):
    def noticias(assunto="", quantidade=4, **_):
        chave = core._norm(assunto).strip() if assunto else "geral"
        try:
            if core.want_offline(ctx.cfg):
                raise requests.exceptions.ConnectionError("modo offline")
            url = "https://news.google.com/rss/search" if assunto else "https://news.google.com/rss"
            p = {"hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419"}
            if assunto:
                p["q"] = assunto
            r = requests.get(url, params=p, timeout=8, headers={"User-Agent": "pingente-ia/1.0"})
            r.raise_for_status()
            itens = [i.findtext("title", "").rsplit(" - ", 1)[0] for i in ET.fromstring(r.content).iter("item")]
            resposta = " | ".join(itens[:int(quantidade)]) or "sem notícias"
            cache_put(ctx.cfg, "noticias", chave, resposta)
            return resposta
        except requests.exceptions.RequestException:
            salvo = cache_get(ctx.cfg, "noticias", chave)
            if salvo:
                return f"Sem internet. Manchetes salvas {idade(salvo['t'])}: {salvo['v']}"
            return "Sem internet e ainda não tenho manchetes salvas."
        except (ET.ParseError, ValueError, TypeError):
            return "não consegui ler as notícias agora"
    return [{"name": "noticias", "description": "Principais manchetes do Brasil ou sobre um assunto. Sem internet usa as manchetes salvas.",
             "parameters": {"type": "object", "properties": {"assunto": {"type": "string"}, "quantidade": {"type": "integer"}}},
             "run": noticias}]
