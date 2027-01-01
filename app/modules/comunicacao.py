"""Habilidades de comunicação do Orbe-OS: telefonar (voz Piper/Grok), chamada de vídeo e ações Grok Bot.

Projetado para respeitar os 512 MB de RAM do Raspberry Pi Zero 2 W (ponte leve via webhook
autenticado do Grok Bot) e funcionar no modo simulador Windows/Linux sem dependências extras.
Nenhuma ligação ou entrada em reunião é disparada sem confirmado=True explícito.
"""
import base64
import math
import os
import re
import subprocess
import tempfile
import urllib.parse
import requests

# ---------------- Constantes ----------------
WEBHOOK_TIMEOUT_S = 15.0
MAX_WEBHOOK_TIMEOUT_S = 30.0
MAX_SCRIPT_LEN = 1500
MAX_URL_LEN = 500
MAX_DETAIL_LEN = 2000
MAX_PIPER_WAV_BYTES = 512 * 1024  # limite de segurança para anexo WAV em memória (Pi Zero 2 W)
E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")
ALLOWED_MEETING_HOSTS = (
    "meet.google.com",
    "zoom.us",
    "teams.microsoft.com",
    "teams.live.com",
)
VALID_ACTIONS = ("rotina", "agenda", "email", "pesquisa", "lembrete")


def _has_ctrl(s):
    return any(ord(c) < 32 or ord(c) == 127 for c in s)


def _sanitize_timeout(val):
    if isinstance(val, bool):
        return WEBHOOK_TIMEOUT_S
    try:
        t = float(val)
    except (TypeError, ValueError):
        return WEBHOOK_TIMEOUT_S
    if math.isnan(t) or math.isinf(t) or t <= 0.0:
        return WEBHOOK_TIMEOUT_S
    return min(t, MAX_WEBHOOK_TIMEOUT_S)


def _valid_meeting_url(raw_url):
    if not isinstance(raw_url, str):
        return None
    url = raw_url.strip()
    if not url or len(url) > MAX_URL_LEN or _has_ctrl(url) or any(c.isspace() for c in url):
        return None
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host:
        return None
    if not any(host == h or host.endswith("." + h) for h in ALLOWED_MEETING_HOSTS):
        return None
    return url


def _synthesize_piper_wav_b64(cfg, text):
    """Gera WAV curto via Piper local (quando instalado) e retorna base64, ou None."""
    off = (cfg.get("offline") or {}) if isinstance(cfg, dict) else {}
    exe = off.get("piper_exe") or ""
    model = off.get("piper_model") or ""
    if not (exe and model and os.path.exists(exe) and os.path.exists(model)):
        return None
    exe_dir = os.path.dirname(os.path.abspath(exe))
    fd, path = tempfile.mkstemp(suffix=".wav", prefix="orbe_call_piper_")
    os.close(fd)
    cmd = [exe, "--model", model, "--output_file", path]
    cfg_json = off.get("piper_config") or (model + ".json")
    if cfg_json and os.path.exists(cfg_json):
        cmd += ["--config", cfg_json]
    try:
        r = subprocess.run(
            cmd,
            input=(text + "\n").encode("utf-8"),
            cwd=exe_dir or None,
            capture_output=True,
            timeout=30,
        )
        if r.returncode == 0 and os.path.exists(path):
            size = os.path.getsize(path)
            if 44 < size <= MAX_PIPER_WAV_BYTES:
                with open(path, "rb") as f:
                    return base64.b64encode(f.read()).decode("ascii")
    except Exception:
        pass
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    return None


def _dispatch_webhook(ctx, payload):
    cfg = getattr(ctx, "cfg", None)
    gb = cfg.get("grok_bot") if isinstance(cfg, dict) else None
    if not isinstance(gb, dict):
        gb = {}
    raw_url = gb.get("webhook_url")
    url = raw_url.strip() if isinstance(raw_url, str) else ""
    if not url:
        return False, "Webhook do Grok Bot não configurado em config.json (grok_bot.webhook_url)."
    if _has_ctrl(url) or any(c.isspace() for c in url):
        return False, "Webhook do Grok Bot inválido: use uma URL http:// ou https:// válida."
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False, "Webhook do Grok Bot inválido: use uma URL http:// ou https:// válida."
    raw_secret = gb.get("webhook_secret")
    if isinstance(raw_secret, str) and _has_ctrl(raw_secret):
        return False, "Segredo do webhook do Grok Bot inválido em config.json."
    headers = {"Content-Type": "application/json", "User-Agent": "Orbe-OS/1.0"}
    secret = raw_secret.strip() if isinstance(raw_secret, str) else ""
    if secret:
        headers["X-Webhook-Secret"] = secret
        headers["Authorization"] = f"Bearer {secret}"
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
                return False, f"Redirecionamento HTTP {r.status_code} bloqueado."
            r.raise_for_status()
        return True, "ok"
    except requests.exceptions.Timeout:
        return False, "tempo esgotado ao falar com o Grok Bot."
    except requests.exceptions.HTTPError as e:
        code = getattr(getattr(e, "response", None), "status_code", None)
        return False, f"erro HTTP {code}." if code else "erro HTTP."
    except requests.exceptions.RequestException:
        return False, "falha de conexão com o Grok Bot."


def register(ctx):
    def telefonar_com_piper(numero, roteiro, usar_piper=True, confirmado=False, **_):
        if not isinstance(numero, str) or not E164_RE.match(numero.strip()):
            return "Informe um número válido no formato internacional E.164 (ex.: +5511999999999)."
        if not isinstance(roteiro, str) or not roteiro.strip() or _has_ctrl(roteiro):
            return "Informe um roteiro válido para a ligação."
        num = numero.strip()
        script = roteiro.strip()[:MAX_SCRIPT_LEN]
        voice_engine = "piper" if bool(usar_piper) else "grok"
        if confirmado is not True:
            return (
                f"Confirmação necessária antes de ligar para {num} (voz {voice_engine}). "
                f"Roteiro: \"{script[:120]}\". Confirme para disparar com confirmado=true."
            )
        payload = {
            "source": "orbe-os",
            "action": "phone_call",
            "to": num,
            "script": script,
            "voice_engine": voice_engine,
        }
        if voice_engine == "piper":
            wav_b64 = _synthesize_piper_wav_b64(getattr(ctx, "cfg", None), script)
            if wav_b64:
                payload["piper_wav_b64"] = wav_b64
        ok, msg = _dispatch_webhook(ctx, payload)
        if not ok:
            return f"Não foi possível iniciar a ligação para {num}: {msg}"
        screen_fn = getattr(ctx, "screen", None)
        if callable(screen_fn):
            try:
                screen_fn("status", {"texto": f"Ligando {num}"})
            except Exception:
                pass
        return f"Solicitação de ligação para {num} (voz {voice_engine}) enviada ao Grok Bot."

    def entrar_chamada_video(url, instrucoes="", usar_camera=False, usar_audio=True, confirmado=False, **_):
        clean_url = _valid_meeting_url(url)
        if not clean_url:
            return "URL de reunião inválida. Use um link https:// do Google Meet, Zoom ou Microsoft Teams."
        instr = instrucoes.strip()[:MAX_SCRIPT_LEN] if isinstance(instrucoes, str) and not _has_ctrl(instrucoes) else ""
        cam = bool(usar_camera)
        aud = bool(usar_audio)
        if confirmado is not True:
            return (
                f"Confirmação necessária antes de entrar na chamada {clean_url} "
                f"(câmera={'sim' if cam else 'não'}, áudio={'sim' if aud else 'não'}). "
                f"Confirme para entrar com confirmado=true."
            )
        payload = {
            "source": "orbe-os",
            "action": "join_meeting",
            "url": clean_url,
            "instructions": instr,
            "camera": cam,
            "audio": aud,
        }
        ok, msg = _dispatch_webhook(ctx, payload)
        if not ok:
            return f"Não foi possível entrar na chamada de vídeo: {msg}"
        screen_fn = getattr(ctx, "screen", None)
        if callable(screen_fn):
            try:
                screen_fn("status", {"texto": "Em chamada de vídeo"})
            except Exception:
                pass
        return f"Entrada na chamada de vídeo ({clean_url}) solicitada via Grok Bot."

    def acao_grok_bot(acao, detalhes="", confirmado=False, **_):
        act = acao.strip().lower() if isinstance(acao, str) else ""
        if act not in VALID_ACTIONS:
            return f"Ação inválida. Use uma de: {', '.join(VALID_ACTIONS)}."
        det = detalhes.strip()[:MAX_DETAIL_LEN] if isinstance(detalhes, str) and not _has_ctrl(detalhes) else ""
        if not det:
            return "Informe os detalhes da ação para o Grok Bot."
        if act == "email" and confirmado is not True:
            return f"Confirmação necessária antes de enviar/agir em e-mail: \"{det[:120]}\". Confirme com confirmado=true."
        payload = {
            "source": "orbe-os",
            "action": f"grok_bot_{act}",
            "details": det,
        }
        ok, msg = _dispatch_webhook(ctx, payload)
        if not ok:
            return f"Não foi possível executar '{act}' no Grok Bot: {msg}"
        return f"Ação '{act}' enviada ao Grok Bot com sucesso."

    return [
        {
            "name": "telefonar_com_piper",
            "description": "Inicia uma ligação telefônica via ponte Grok Bot usando voz Piper (ou Grok). Exige confirmado=true após aprovação do usuário.",
            "parameters": {
                "type": "object",
                "properties": {
                    "numero": {"type": "string", "description": "Telefone destino em formato E.164 (ex.: +5511999999999)."},
                    "roteiro": {"type": "string", "description": "O que falar na ligação."},
                    "usar_piper": {"type": "boolean", "description": "Se true (padrão), sintetiza/prioriza voz Piper."},
                    "confirmado": {"type": "boolean", "description": "Deve ser true apenas após aprovação explícita do usuário."},
                },
                "required": ["numero", "roteiro"],
            },
            "run": telefonar_com_piper,
        },
        {
            "name": "entrar_chamada_video",
            "description": "Entra em uma chamada de vídeo (Google Meet, Zoom ou Teams) via ponte Grok Bot. Exige confirmado=true após aprovação do usuário.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Link https:// da reunião (Meet, Zoom ou Teams)."},
                    "instrucoes": {"type": "string", "description": "Instruções opcionais para o assistente na reunião."},
                    "usar_camera": {"type": "boolean", "description": "Habilitar vídeo/câmera (padrão false)."},
                    "usar_audio": {"type": "boolean", "description": "Habilitar áudio (padrão true)."},
                    "confirmado": {"type": "boolean", "description": "Deve ser true apenas após aprovação explícita do usuário."},
                },
                "required": ["url"],
            },
            "run": entrar_chamada_video,
        },
        {
            "name": "acao_grok_bot",
            "description": "Aciona habilidades do Grok Bot (rotina, agenda, email, pesquisa, lembrete) a partir do pingente.",
            "parameters": {
                "type": "object",
                "properties": {
                    "acao": {"type": "string", "description": "Tipo: rotina, agenda, email, pesquisa ou lembrete."},
                    "detalhes": {"type": "string", "description": "Descrição clara do pedido."},
                    "confirmado": {"type": "boolean", "description": "Obrigatório true para ações externas como email."},
                },
                "required": ["acao", "detalhes"],
            },
            "run": acao_grok_bot,
        },
    ]
