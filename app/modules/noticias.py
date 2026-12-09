import requests, xml.etree.ElementTree as ET


def register(ctx):
    def noticias(assunto="", quantidade=4, **_):
        url = "https://news.google.com/rss/search" if assunto else "https://news.google.com/rss"
        p = {"hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419"}
        if assunto: p["q"] = assunto
        r = requests.get(url, params=p, timeout=8, headers={"User-Agent": "pingente-ia/1.0"})
        itens = [i.findtext("title", "").rsplit(" - ", 1)[0] for i in ET.fromstring(r.content).iter("item")]
        return " | ".join(itens[:int(quantidade)]) or "sem notícias"
    return [{"name": "noticias", "description": "Principais manchetes do Brasil ou sobre um assunto.",
             "parameters": {"type": "object", "properties": {"assunto": {"type": "string"}, "quantidade": {"type": "integer"}}},
             "run": noticias}]
