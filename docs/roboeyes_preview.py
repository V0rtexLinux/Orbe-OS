# -*- coding: utf-8 -*-
"""
Simulacao (QA) do RoboEyes no Orbe-OS, tela 466x466.
Reproduz o desenho do header FluxGarage_RoboEyes.h (v1.1.1):
  - olho = fillRoundRect(130x150, raio 48) branco em fundo preto, espaco 56
  - TIRED  = triangulo preto no topo esquerdo (corte desce para a direita)
  - ANGRY  = triangulo preto no topo direito do olho esquerdo (espelhado no direito)
  - HAPPY  = fillRoundRect preto cobrindo a metade de baixo (arco)
  - blink  = altura tende a 1 e reabre, mantendo o centro vertical
  - laugh  = vFlicker de +-5 px alternando por 500 ms
Gera:
  roboeyes_estados.png  (folha de estados)
  roboeyes_demo.gif     (boot -> blink -> happy/laugh -> text -> volta limpa)
Nao e render da placa; e simulacao pelas regras da lib.
"""
from PIL import Image, ImageDraw, ImageFont
import os, math

HERE = os.path.dirname(os.path.abspath(__file__))
W = H = 466
EYE_W, EYE_H, RADIUS, SPACE = 130, 150, 48, 56
LX = (W - EYE_W * 2 - SPACE) // 2   # 75
LY = (H - EYE_H) // 2               # 158

FONT_B = r"C:\Windows\Fonts\segoeuib.ttf"
FONT_R = r"C:\Windows\Fonts\segoeui.ttf"

def font(path, size):
    return ImageFont.truetype(path, size)

def draw_state(mood="default", heights=(150.0, 150.0), happy=0.0, tired=0.0, angry=0.0,
               vflicker=0, screen_text=None, size=(W, H)):
    """Desenha um frame da tela. heights/happy/etc em px do dominio 466."""
    img = Image.new("RGB", size, (0, 0, 0))
    if screen_text is not None:
        d = ImageDraw.Draw(img)
        f = font(FONT_B, int(size[1] * 0.28))
        bbox = d.textbbox((0, 0), screen_text, font=f)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        d.text(((size[0] - tw) / 2 - bbox[0], (size[1] - th) / 2 - bbox[1]),
               screen_text, font=f, fill=(255, 255, 255))
        return img

    # desenha em 466x466 e reduz depois se preciso
    base = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(base)
    # geometria dos olhos na altura atual (centralizacao vertical da lib)
    hL, hR = heights
    wL = wR = EYE_W
    xL = LX
    yL = LY + (EYE_H - hL) / 2 + vflicker
    xR = LX + EYE_W + SPACE
    yR = LY + (EYE_H - hR) / 2 + vflicker

    for (x, y, w, h) in ((xL, yL, wL, hL), (xR, yR, wR, hR)):
        x0, y0, x1, y1 = int(round(x)), int(round(y)), int(round(x + w)), int(round(y + h))
        if y1 - y0 < 1:
            y1 = y0 + 1
        r = min(RADIUS, (y1 - y0) // 2, (x1 - x0) // 2)
        d.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=(255, 255, 255))

    # palpebras (coords de piso como a lib, inteiros)
    if mood == "tired" or tired > 0:
        cut = tired if tired > 0 else hL / 2
        for (x, y, w) in ((xL, yL, wL), (xR, yR, wR)):
            xi, yi, wi = int(x), int(y), int(w)
            d.polygon([(xi, yi - 1), (xi + wi, yi - 1), (xi, yi + int(cut) - 1)], fill=(0, 0, 0))
    if mood == "angry" or angry > 0:
        cut = angry if angry > 0 else hL / 2
        xiL, xiR = int(xL), int(xR)
        yi, wi = int(yL), int(wL)
        d.polygon([(xiL, yi - 1), (xiL + wi, yi - 1), (xiL + wi, yi + int(cut) - 1)], fill=(0, 0, 0))
        d.polygon([(xiR, yi - 1), (xiR + wi, yi - 1), (xiR, yi + int(cut) - 1)], fill=(0, 0, 0))
    if mood == "happy" or happy > 0:
        off = happy if happy > 0 else hL / 2
        for (x, y, w, h) in ((xL, yL, wL, hL), (xR, yR, wR, hR)):
            x0 = int(x) - 1
            y0 = int(y + h - off + 1)
            d.rounded_rectangle([x0, y0, x0 + int(w) + 2, y0 + EYE_H],
                                radius=RADIUS, fill=(0, 0, 0))
    if (W, H) != size:
        base = base.resize(size, Image.LANCZOS)
    return base

def device_screen(screen_img, bezel_pad=12, radius=34, ring=(60, 64, 74), body=(24, 26, 32)):
    """Coloca uma imagem de tela dentro de uma moldura simples de aparelho."""
    sw, sh = screen_img.size
    out = Image.new("RGBA", (sw + bezel_pad * 2, sh + bezel_pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(out)
    d.rounded_rectangle([0, 0, out.width - 1, out.height - 1], radius=radius, fill=ring)
    d.rounded_rectangle([4, 4, out.width - 5, out.height - 5], radius=radius - 3, fill=body)
    mask = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, sw - 1, sh - 1], radius=radius - 10, fill=255)
    out.paste(screen_img, (bezel_pad, bezel_pad), mask)
    return out

def sheet():
    bg = (17, 19, 24)
    ink = (236, 238, 242)
    sub = (150, 156, 168)
    panel = 300
    scale = panel / W
    states = [
        ("default", "Padrão (boot)", "olhos abertos, 75 px de margem\nlateral e 158 px em cima/baixo", dict()),
        ("happy", "Feliz (happy)", "pálpebra inferior sobe\naté metade da altura", dict(mood="happy")),
        ("happy_laugh", "Feliz rindo", "tremor vertical de ±5 px\npor 500 ms, depois para", dict(mood="happy", vflicker=5)),
        ("angry", "Bravo (angry)", "pálpebra corta o topo\ninclinada para dentro", dict(mood="angry")),
        ("tired", "Cansado (tired)", "pálpebra corta o topo\ninclinada para fora", dict(mood="tired")),
        ("blink", "Piscada (blink)", "altura fecha até 1 px\ne reabre, centro fixo", dict(heights=(26.0, 26.0))),
    ]
    pad_x = 48
    gap = 26
    total_w = pad_x * 2 + panel * 3 + gap * 2
    row_h = panel + 92
    top = 118
    img = Image.new("RGB", (total_w, top + row_h * 2 + 56), bg)
    d = ImageDraw.Draw(img)
    d.text((pad_x, 34), "Orbe-OS · RoboEyes na tela 466×466: os estados que vou testar",
           font=font(FONT_B, 30), fill=ink)
    d.text((pad_x, 78), "Simulação pelas regras do header FluxGarage_RoboEyes 1.1.1 (olho 130×150, raio 48, espaço 56). Não é render da placa.",
           font=font(FONT_R, 16), fill=sub)
    for idx, (key, title, note, kw) in enumerate(states):
        col = idx % 3
        row = idx // 3
        cx = pad_x + col * (panel + gap)
        cy = top + row * row_h
        if key == "happy_laugh":
            scr = draw_state(mood="happy", vflicker=5, size=(panel, panel))
        elif key == "blink":
            scr = draw_state(mood="default", heights=(26.0, 26.0), size=(panel, panel))
        else:
            scr = draw_state(size=(panel, panel), **kw)
        dev = device_screen(scr)
        img.paste(dev, (cx - 12, cy - 12), dev)
        d = ImageDraw.Draw(img)
        d.text((cx, cy + panel + 14), title, font=font(FONT_B, 18), fill=ink)
        d.text((cx, cy + panel + 40), note, font=font(FONT_R, 14), fill=sub, spacing=2)
    d = ImageDraw.Draw(img)
    d.text((pad_x, img.height - 34),
           "Coordenadas: olho esquerdo em (75,158), direito em (261,158). Cor única branca (RGB565_WHITE) sobre preto.",
           font=font(FONT_R, 14), fill=sub)
    path = os.path.join(HERE, "roboeyes_estados.png")
    img.save(path)
    return path

def lerp_tween(cur, target):
    return (cur + target) / 2.0

def gif():
    fps = 30
    dt = 1.0 / fps
    # timeline em segundos
    t_blink1 = 0.45
    t_happy = 1.40
    t_laugh = 1.90
    t_laugh_end = t_laugh + 0.5
    t_text = 2.60
    t_back = 3.10
    t_blink2 = 3.75
    t_end = 4.50

    mood = "default"
    hL = hR = float(EYE_H)
    hNextL = hNextR = float(EYE_H)
    happy_off = 0.0
    laugh = False
    vf = 0
    vf_alt = True
    screen_text = None
    frames = []
    durations = []

    n = int(round(t_end * fps))
    for i in range(n):
        t = i * dt
        # eventos
        if abs(t - t_blink1) < dt / 2 or abs(t - t_blink2) < dt / 2:
            if screen_text is None:
                hNextL = hNextR = 1.0
        if abs(t - t_happy) < dt / 2:
            mood = "happy"
        if abs(t - t_laugh) < dt / 2:
            laugh = True
            vf_alt = True
        if laugh and t >= t_laugh_end + dt / 2:
            laugh = False
            vf = 0
        if abs(t - t_text) < dt / 2:
            screen_text = "oi"
        if abs(t - t_back) < dt / 2:
            # setupEyes(): zera estado, volta default centralizado
            screen_text = None
            mood = "default"
            happy_off = 0.0
            laugh = False
            vf = 0
            hL = hR = float(EYE_H)
            hNextL = hNextR = float(EYE_H)

        # atualizacao tipo lib
        hL = lerp_tween(hL, hNextL)
        hR = lerp_tween(hR, hNextR)
        if hL <= 1.05 and hNextL <= 1.0:
            hNextL = float(EYE_H)
        if hR <= 1.05 and hNextR <= 1.0:
            hNextR = float(EYE_H)
        target_off = EYE_H / 2 if mood == "happy" else 0.0
        happy_off = lerp_tween(happy_off, target_off)
        if laugh:
            vf = 5 if vf_alt else -5
            vf_alt = not vf_alt
        else:
            vf = 0

        if screen_text is not None:
            fr = draw_state(screen_text=screen_text, size=(300, 300))
        else:
            fr = draw_state(mood=mood, heights=(hL, hR), happy=happy_off, vflicker=vf, size=(300, 300))
        frames.append(fr)

    path = os.path.join(HERE, "roboeyes_demo.gif")
    frames[0].save(path, save_all=True, append_images=frames[1:],
                   duration=int(1000 / fps), loop=0, optimize=True)
    return path, len(frames)

if __name__ == "__main__":
    p1 = sheet()
    p2, nf = gif()
    print(p1)
    print(p2, nf, "frames")
