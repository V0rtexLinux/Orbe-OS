import base64, os, shutil, subprocess, requests
import core


def _capturar():
    path = "/tmp/pingente_foto.jpg"
    try:
        os.remove(path)
    except OSError:
        pass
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
    return None


def _online(ctx, path, pergunta):
    b64 = base64.b64encode(open(path, "rb").read()).decode()
    c = ctx.cfg["vision"]
    r = requests.post(c["base_url"].rstrip("/") + "/chat/completions", timeout=40,
                      headers={"Authorization": "Bearer " + c["api_key"]},
                      json={"model": c["model"], "max_tokens": 300, "messages": [{"role": "user", "content": [
                          {"type": "text", "text": pergunta + " Responda em português."},
                          {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]}]})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def _offline(ctx, path, pergunta):
    """Sem visão na nuvem: OCR local (Tesseract) + modelo local.

    Funciona bem para foto de texto (prova, placa, receita, página de livro).
    Não descreve cenas sem texto.
    """
    off = ctx.cfg.get("offline") or {}
    idiomas = off.get("camera_ocr_lang", "por+eng")
    texto = ""
    if shutil.which("tesseract"):
        for lang in (idiomas, "eng"):
            try:
                r = subprocess.run(["tesseract", path, "stdout", "-l", lang, "--psm", "6"],
                                   capture_output=True, text=True, timeout=150)
                if r.returncode == 0 and (r.stdout or "").strip():
                    texto = r.stdout.strip()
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
    def olhar_camera(pergunta="O que é isso? Descreva em até duas frases.", **_):
        path = _capturar()
        if not path:
            return "câmera não encontrada ou não conectada"
        if ctx.state.get("modo") == "estudo":
            pergunta += " Se for uma questão escolar, explique o raciocínio passo a passo antes da resposta."
        if not core.want_offline(ctx.cfg):
            try:
                return _online(ctx, path, pergunta)
            except requests.exceptions.RequestException as e:
                print("visão online falhou, tentando OCR local:", e)
        return _offline(ctx, path, pergunta)
    return [{"name": "olhar_camera", "description": "Tira uma foto e responde sobre o que a câmera vê (objetos, texto, questões de prova/estudo). Sem internet lê o texto da foto com OCR local.",
             "parameters": {"type": "object", "properties": {"pergunta": {"type": "string"}}}, "run": olhar_camera}]
