import base64, math, os, re, shutil, subprocess, tempfile, requests
import core

DEFAULT_OCR_TIMEOUT_S = 45.0
MIN_OCR_TIMEOUT_S = 5.0
MAX_OCR_TIMEOUT_S = 120.0
DEFAULT_PERGUNTA = "O que é isso? Descreva em até duas frases."
MAX_PERGUNTA_LEN = 500
MAX_OCR_LANG_LEN = 40
MAX_IMAGE_BYTES = 4 * 1024 * 1024  # 4 MB: protege RAM do Pi Zero 2 W antes de base64
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")
_OCR_LANG_RE = re.compile(r"^[A-Za-z0-9_]+(\+[A-Za-z0-9_]+)*$")


def _clean_text(val, max_len=None):
    if not isinstance(val, str):
        return ""
    s = re.sub(r"\s+", " ", _CTRL_RE.sub(" ", val)).strip()
    return s[:max_len] if max_len is not None else s


def _sanitize_ocr_lang(val):
    if not isinstance(val, str):
        return "por+eng"
    s = val.strip()
    if not s or len(s) > MAX_OCR_LANG_LEN or not _OCR_LANG_RE.match(s):
        return "por+eng"
    return s


def _sanitize_ocr_timeout(val):
    if isinstance(val, bool):
        return DEFAULT_OCR_TIMEOUT_S
    try:
        t = float(val)
    except (TypeError, ValueError):
        return DEFAULT_OCR_TIMEOUT_S
    if not math.isfinite(t) or t <= 0:
        return DEFAULT_OCR_TIMEOUT_S
    return max(MIN_OCR_TIMEOUT_S, min(MAX_OCR_TIMEOUT_S, t))


def _capturar():
    fd, path = tempfile.mkstemp(prefix="pingente_foto_", suffix=".jpg", dir="/tmp")
    os.close(fd)
    os.chmod(path, 0o600)
    tentativas = [
        ["rpicam-still", "-n", "-t", "800", "--width", "1280", "--height", "960", "-o", path],
        ["libcamera-still", "-n", "-t", "800", "--width", "1280", "--height", "960", "-o", path],
        ["fswebcam", "-d", "/dev/video0", "-r", "1280x960", "--no-banner", path],
    ]
    for cmd in tentativas:
        if not shutil.which(cmd[0]):
            continue
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=30)
            if r.returncode == 0 and os.path.exists(path) and os.path.getsize(path) > 0:
                return path
        except Exception:
            pass
    try:
        os.remove(path)
    except OSError:
        pass
    return None


def _online(ctx, path, pergunta):
    c = ctx.cfg.get("vision")
    if not isinstance(c, dict):
        raise ValueError("invalid_vision_config")
    raw_api_key = c.get("api_key")
    api_key = raw_api_key.strip() if isinstance(raw_api_key, str) else ""
    if not api_key:
        raise ValueError("missing_vision_api_key")
    raw_base_url = c.get("base_url")
    raw_model = c.get("model")
    base_url = raw_base_url.strip() if isinstance(raw_base_url, str) else ""
    model = raw_model.strip() if isinstance(raw_model, str) else ""
    if not base_url or not model:
        raise ValueError("missing_vision_config")
    if not (base_url.startswith("http://") or base_url.startswith("https://")):
        raise ValueError("invalid_vision_base_url")
    if os.path.getsize(path) > MAX_IMAGE_BYTES:
        raise ValueError("image_too_large")
    with open(path, "rb") as f:
        raw_img = f.read(MAX_IMAGE_BYTES + 1)
    if len(raw_img) > MAX_IMAGE_BYTES:
        raise ValueError("image_too_large")
    b64 = base64.b64encode(raw_img).decode()
    with requests.post(base_url.rstrip("/") + "/chat/completions", timeout=40,
                       headers={"Authorization": "Bearer " + api_key},
                       json={"model": model, "max_tokens": 300, "messages": [{"role": "user", "content": [
                           {"type": "text", "text": pergunta + " Responda em português."},
                           {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]}]}) as r:
        r.raise_for_status()
        data = r.json()
    choices = data.get("choices") if isinstance(data, dict) else None
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ValueError("empty_vision_choices")
    msg = choices[0].get("message")
    if not isinstance(msg, dict):
        raise ValueError("invalid_vision_message")
    content = msg.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("empty_vision_content")
    cleaned = _clean_text(content)
    if not cleaned:
        raise ValueError("empty_vision_content")
    return cleaned


def _offline(ctx, path, pergunta):
    """Sem visão na nuvem: OCR local (Tesseract) + modelo local.

    Funciona bem para foto de texto (prova, placa, receita, página de livro).
    Não descreve cenas sem texto.
    """
    raw_off = ctx.cfg.get("offline")
    off = raw_off if isinstance(raw_off, dict) else {}
    idiomas = _sanitize_ocr_lang(off.get("camera_ocr_lang"))
    ocr_timeout = _sanitize_ocr_timeout(off.get("camera_ocr_timeout_s", DEFAULT_OCR_TIMEOUT_S))
    texto = ""
    if shutil.which("tesseract"):
        langs = (idiomas,) if idiomas == "eng" else (idiomas, "eng")
        for lang in langs:
            try:
                r = subprocess.run(["tesseract", path, "stdout", "-l", lang, "--psm", "6"],
                                   capture_output=True, text=True, timeout=ocr_timeout)
                if r.returncode == 0 and _clean_text(r.stdout):
                    texto = _clean_text(r.stdout)
                    break
            except Exception:
                pass
    if not texto:
        return ("Estou sem internet e não encontrei texto na foto. "
                "Para descrever imagens eu preciso de conexão; para texto eu consigo ler offline.")
    prompt = ("Você é o Pingente, um assistente de voz. Responda em português do Brasil, em no máximo 3 frases curtas, "
              "sem markdown, listas ou emojis. Use o texto reconhecido da foto para responder.\n\n"
              "Texto reconhecido na foto:\n" + texto[:3000] + "\n\nPergunta: " + pergunta)
    try:
        return core.llm_local(ctx.cfg, [{"role": "user", "content": prompt}])
    except Exception as e:
        print("visão offline falhou:", e)
        return "Li o texto da foto, mas o modelo local não respondeu. Texto: " + texto[:300]


def register(ctx):
    def olhar_camera(pergunta=DEFAULT_PERGUNTA, **_):
        q = _clean_text(pergunta, MAX_PERGUNTA_LEN) or DEFAULT_PERGUNTA
        path = _capturar()
        if not path:
            return "câmera não encontrada ou não conectada"
        try:
            if isinstance(ctx.state, dict) and ctx.state.get("modo") == "estudo":
                q += " Se for uma questão escolar, explique o raciocínio passo a passo antes da resposta."
            if not core.want_offline(ctx.cfg):
                try:
                    return _online(ctx, path, q)
                except (requests.exceptions.RequestException, ValueError, KeyError, TypeError) as e:
                    print("visão online falhou, tentando OCR local:", e)
            return _offline(ctx, path, q)
        finally:
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass

    return [{"name": "olhar_camera", "description": "Tira uma foto e responde sobre o que a câmera vê (objetos, texto, questões de prova/estudo). Sem internet lê o texto da foto com OCR local.",
             "parameters": {"type": "object", "properties": {"pergunta": {"type": "string"}}}, "run": olhar_camera}]
