"""Ferramenta para acionar rotinas/tarefas no Grok Bot via webhook HTTP."""
import math
import urllib.parse
import requests

WEBHOOK_TIMEOUT_S = 15.0
MAX_WEBHOOK_TIMEOUT_S = 30.0
MAX_TASK_LEN = 2000
MAX_CONTEXT_LEN = 4000


def _sanitize_timeout(val):
    """Sanitiza timeout do webhook: rejeita bool/NaN/Inf/<=0 e aplica teto de 30 s."""
    if isinstance(val, bool):
        return WEBHOOK_TIMEOUT_S
    try:
        t = float(val)
    except (TypeError, ValueError):
        return WEBHOOK_TIMEOUT_S
    if math.isnan(t) or math.isinf(t) or t <= 0.0:
        return WEBHOOK_TIMEOUT_S
    return min(t, MAX_WEBHOOK_TIMEOUT_S)


def register(ctx):
    def enviar_grok_bot(tarefa, contexto="", **_):
        if not isinstance(tarefa, str) or not tarefa.strip():
            return "Informe uma tarefa válida para enviar ao Grok Bot."
        cfg = getattr(ctx, "cfg", None)
        gb = cfg.get("grok_bot") if isinstance(cfg, dict) else None
        if not isinstance(gb, dict):
            gb = {}
        raw_url = gb.get("webhook_url")
        url = raw_url.strip() if isinstance(raw_url, str) else ""
        if not url:
            return "Webhook do Grok Bot não configurado em config.json (grok_bot.webhook_url)."
        if any(c in url for c in ("\r", "\n", "\x00")) or any(c.isspace() for c in url):
            return "Webhook do Grok Bot inválido: use uma URL http:// ou https:// válida."
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return "Webhook do Grok Bot inválido: use uma URL http:// ou https:// válida."
        headers = {"Content-Type": "application/json"}
        raw_secret = gb.get("webhook_secret")
        if isinstance(raw_secret, str) and any(c in raw_secret for c in ("\r", "\n", "\x00")):
            return "Segredo do webhook do Grok Bot inválido em config.json."
        secret = raw_secret.strip() if isinstance(raw_secret, str) else ""
        if secret:
            headers["X-Webhook-Secret"] = secret
            headers["Authorization"] = f"Bearer {secret}"
        ctx_str = contexto.strip()[:MAX_CONTEXT_LEN] if isinstance(contexto, str) else ""
        payload = {
            "source": "orbe-os",
            "task": tarefa.strip()[:MAX_TASK_LEN],
            "context": ctx_str,
        }
        timeout_s = _sanitize_timeout(gb.get("timeout", WEBHOOK_TIMEOUT_S))
        try:
            with requests.post(
                url,
                json=payload,
                headers=headers,
                timeout=timeout_s,
                stream=True,
                allow_redirects=False,
            ) as r:
                if 300 <= int(getattr(r, "status_code", 0) or 0) < 400:
                    return f"Não consegui falar com o Grok Bot agora: redirecionamento HTTP {r.status_code} bloqueado."
                r.raise_for_status()
            return "Tarefa enviada para o Grok Bot com sucesso."
        except requests.exceptions.Timeout:
            return "Não consegui falar com o Grok Bot agora: tempo esgotado."
        except requests.exceptions.HTTPError as e:
            code = getattr(getattr(e, "response", None), "status_code", None)
            if code:
                return f"Não consegui falar com o Grok Bot agora: erro HTTP {code}."
            return "Não consegui falar com o Grok Bot agora: erro HTTP."
        except requests.exceptions.RequestException:
            return "Não consegui falar com o Grok Bot agora: falha de conexão."

    return [{
        "name": "enviar_grok_bot",
        "description": "Envia uma tarefa em segundo plano para o Grok Bot do usuário via webhook (pesquisas longas, rotinas, automações, lembretes avançados).",
        "parameters": {
            "type": "object",
            "properties": {
                "tarefa": {"type": "string", "description": "O que o Grok Bot deve fazer."},
                "contexto": {"type": "string", "description": "Detalhes opcionais do pedido."},
            },
            "required": ["tarefa"],
        },
        "run": enviar_grok_bot,
    }]
