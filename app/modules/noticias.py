from collections.abc import Mapping
import re
import requests
import xml.etree.ElementTree as ET

import core
from cache import cache_get, cache_put, idade

MIN_QUANTIDADE = 1
MAX_QUANTIDADE = 10
MAX_ASSUNTO_LEN = 120
MAX_RSS_BYTES = 512 * 1024  # 512 KB: protege RAM do Pi Zero 2 W
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _clean_text(val, max_len=None):
    if not isinstance(val, str):
        return ""
    s = re.sub(r"\s+", " ", _CTRL_RE.sub(" ", val)).strip()
    return s[:max_len] if max_len is not None else s


def register(ctx):
    def noticias(assunto="", quantidade=4, **_):
        assunto_str = _clean_text(assunto, MAX_ASSUNTO_LEN)
        chave = (core._norm(assunto_str).strip() if assunto_str else "") or "geral"
        if isinstance(quantidade, bool):
            qtd = 4
        else:
            try:
                qtd = max(MIN_QUANTIDADE, min(MAX_QUANTIDADE, int(quantidade)))
            except (ValueError, TypeError, OverflowError):
                qtd = 4
        try:
            if core.want_offline(ctx.cfg):
                raise requests.exceptions.ConnectionError("modo offline")
            url = "https://news.google.com/rss/search" if assunto_str else "https://news.google.com/rss"
            p = {"hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419"}
            if assunto_str:
                p["q"] = assunto_str
            with requests.get(url, params=p, timeout=8, stream=True,
                              headers={"User-Agent": "pingente-ia/1.0"}) as r:
                r.raise_for_status()
                headers = getattr(r, "headers", None)
                cl = headers.get("Content-Length") if isinstance(headers, Mapping) else None
                if cl is not None and not isinstance(cl, bool):
                    try:
                        if int(cl) > MAX_RSS_BYTES:
                            return "feed de notícias grande demais para processar agora"
                    except (ValueError, TypeError):
                        pass
                buf = bytearray()
                for chunk in r.iter_content(chunk_size=16384):
                    if not chunk:
                        continue
                    buf.extend(chunk)
                    if len(buf) > MAX_RSS_BYTES:
                        return "feed de notícias grande demais para processar agora"
                raw = bytes(buf)
            raw_low = raw.lower()
            if b"<!doctype" in raw_low or b"<!entity" in raw_low:
                return "não consegui ler as notícias agora"
            itens = [
                t for t in (_clean_text(i.findtext("title", "").rsplit(" - ", 1)[0])
                            for i in ET.fromstring(raw).iter("item"))
                if t
            ]
            selecionados = itens[:qtd]
            if not selecionados:
                return "sem notícias"
            resposta = " | ".join(selecionados)
            cache_put(ctx.cfg, "noticias", chave, resposta)
            return resposta
        except requests.exceptions.RequestException:
            salvo = cache_get(ctx.cfg, "noticias", chave)
            if isinstance(salvo, dict) and isinstance(salvo.get("v"), str) and salvo["v"].strip():
                return f"Sem internet. Manchetes salvas {idade(salvo.get('t'))}: {salvo['v'].strip()}"
            return "Sem internet e ainda não tenho manchetes salvas."
        except (ET.ParseError, ValueError, TypeError):
            return "não consegui ler as notícias agora"

    return [{"name": "noticias", "description": "Principais manchetes do Brasil ou sobre um assunto. Sem internet usa as manchetes salvas.",
             "parameters": {"type": "object", "properties": {"assunto": {"type": "string"}, "quantidade": {"type": "integer"}}},
             "run": noticias}]
