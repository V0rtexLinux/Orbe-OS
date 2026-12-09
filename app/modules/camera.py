import base64, os, subprocess, requests


def register(ctx):
    def olhar_camera(pergunta="O que é isso? Descreva em até duas frases.", **_):
        path = "/tmp/pingente_foto.jpg"
        ok = False
        for cmd in ("rpicam-still", "libcamera-still"):
            try:
                r = subprocess.run([cmd, "-n", "-t", "800", "--width", "1280", "--height", "960", "-o", path],
                                   capture_output=True, timeout=25)
                if r.returncode == 0 and os.path.exists(path): ok = True; break
            except FileNotFoundError:
                continue
        if not ok: return "câmera não encontrada ou não conectada"
        if ctx.state.get("modo") == "estudo":
            pergunta += " Se for uma questão escolar, explique o raciocínio passo a passo antes da resposta."
        b64 = base64.b64encode(open(path, "rb").read()).decode()
        c = ctx.cfg["vision"]
        r = requests.post(c["base_url"].rstrip("/") + "/chat/completions", timeout=40,
                          headers={"Authorization": "Bearer " + c["api_key"]},
                          json={"model": c["model"], "max_tokens": 300, "messages": [{"role": "user", "content": [
                              {"type": "text", "text": pergunta + " Responda em português."},
                              {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]}]})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]
    return [{"name": "olhar_camera", "description": "Tira uma foto e responde sobre o que a câmera vê (objetos, texto, questões de prova/estudo).",
             "parameters": {"type": "object", "properties": {"pergunta": {"type": "string"}}}, "run": olhar_camera}]
