from PIL import Image, ImageDraw, ImageFont
import math

W, H = 1300, 800
OUT = r"C:\Users\Usuário\Documents\projetos de robotica\Orbe-OS\docs\mockup_interface_466x466.png"

img = Image.new("RGB", (W, H), "#111113")
d = ImageDraw.Draw(img)

def load_font(name, size):
    for base in (r"C:/Windows/Fonts/", "."):
        try:
            return ImageFont.truetype(base + name, size)
        except Exception:
            pass
    return ImageFont.load_default()

def font(size, bold=False):
    return load_font("segoeuib.ttf" if bold else "segoeui.ttf", size)

F_TITLE = font(22, True)
F_HEAD = font(15, True)
F_SUB = font(14)
F_DIM = font(13)
F_MONO = load_font("consola.ttf", 9)

def text(xy, s, f=F_DIM, fill="#f4f4f5", anchor="la"):
    d.text(xy, s, font=f, fill=fill, anchor=anchor)

def rr(x0, y0, x1, y1, r, fill=None, outline=None, width=1):
    d.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=fill, outline=outline, width=width)

# ---------- utilitários copiados do mockup_olhos_466x466.py ----------
def screen(ox, oy):
    d.rounded_rectangle([ox - 14, oy - 14, ox + 466 + 14, oy + 466 + 14], radius=54, fill="#1c1c1f", outline="#3f3f46", width=2)
    d.rounded_rectangle([ox, oy, ox + 466, oy + 466], radius=42, fill="#000000")

def dashed_roundrect(x0, y0, x1, y1, r, color, on=8, off=7, width=2):
    # caminho percorrido com passo fixo, alternando traço e vão
    segs = []
    segs.append(("l", x0 + r, y0, x1 - r, y0))
    segs.append(("a", x1 - r, y0 + r, r, -90, 0))
    segs.append(("l", x1, y0 + r, x1, y1 - r))
    segs.append(("a", x1 - r, y1 - r, r, 0, 90))
    segs.append(("l", x1 - r, y1 - r, x0 + r, y1 - r))
    segs.append(("a", x0 + r, y1 - r, r, 90, 180))
    segs.append(("l", x0 + r, y1, x0 + r, y1 - r))
    segs.append(("a", x0 + r, y1 - r, r, 180, 270))
    pos = 0.0
    for seg in segs:
        if seg[0] == "l":
            _, ax, ay, bx, by = seg
            length = math.hypot(bx - ax, by - ay)
            steps = max(1, int(length))
            pts = [(ax + (bx - ax) * i / steps, ay + (by - ay) * i / steps) for i in range(steps + 1)]
        else:
            _, cx, cy, rr, a0, a1 = seg
            steps = max(1, int(abs(a1 - a0) / 180 * math.pi * rr))
            pts = [(cx + rr * math.cos(math.radians(a0 + (a1 - a0) * i / steps)),
                    cy + rr * math.sin(math.radians(a0 + (a1 - a0) * i / steps))) for i in range(steps + 1)]
        for i in range(1, len(pts)):
            p, q = pts[i - 1], pts[i]
            pos += math.hypot(q[0] - p[0], q[1] - p[1])
            phase = pos % (on + off)
            if phase < on:
                d.line([p, q], fill=color, width=width)

F12 = font(12)
F11 = font(11)

# ---------- título ----------
text((40, 36), "Orbe-OS · Tela Waveshare ESP32-S3 AMOLED 1,75", F_TITLE)
text((40, 74), "Interface proposta: chat, status dos sensores, LED/áudio, servo com limites, logs e botão físico/visual de emergência", F_SUB, "#a1a1aa")

# ---------- moldura da tela ----------
ox, oy = 40, 110
screen(ox, oy)

# ---------- círculo do botão físico (fora da tela) ----------
bx, by = 570, 350
d.ellipse([bx - 10, by - 10, bx + 10, by + 2], fill=(200, 60, 60))
rr(bx - 3, by + 2, bx + 3, by + 12, 1, fill=(200, 60, 60))
text((bx, by + 26), "Botão emergência 22 mm", F_DIM, "#a1a1aa")
dashed_roundrect(bx - 16, by - 16, bx + 16, by + 20, 6, "#52525b")

# ---------- UI da tela 466x466 (coordenadas relativas à tela) ----------
# header
rr(ox, oy, ox + 466, oy + 26, 2, fill=(22, 29, 39))
text((ox + 8, oy + 7), "Orbe-OS", F12)
text((ox + 330, oy + 7), "LED: verde", F_DIM, "#93a1b4")
d.ellipse([ox + 402, oy + 14, ox + 407, oy + 19], fill=(63, 185, 80))
text((ox + 414, oy + 7), "Online", F_DIM, "#93a1b4")

# status dos sensores
xs = [8, 122, 236, 350]
labels = ["GPS NEO-6M", "Bateria", "Wi-Fi", "Toque"]
icon_colors = [(63, 185, 80), (210, 153, 34), (42, 111, 189), (160, 106, 214)]
for i in range(4):
    x = xs[i]
    rr(ox + x, oy + 34, ox + x + 108, oy + 96, 8, fill=(26, 34, 46), outline=(44, 68, 90), width=1)
    d.ellipse([ox + x + 10, oy + 50, ox + x + 15, oy + 55], fill=icon_colors[i])
    text((ox + x + 22, oy + 66), labels[i], F_DIM, "#dbe5f2")
    text((ox + x + 22, oy + 82), "ok", F_DIM, "#7ee787")

# chat
rr(ox + 8, oy + 104, ox + 240, oy + 330, 10, fill=(18, 24, 33), outline=(44, 68, 90), width=1)
text((ox + 16, oy + 114), "Chat", F12)
rr(ox + 16, oy + 124, ox + 166, oy + 168, 8, fill=(42, 111, 189))
text((ox + 24, oy + 136), "Iniciar o modo?", F11, "#ffffff")
rr(ox + 176, oy + 124, ox + 236, oy + 168, 8, fill=(39, 44, 56))
text((ox + 184, oy + 136), "Olhos", F11, "#dbe5f2")
rr(ox + 16, oy + 296, ox + 236, oy + 318, 8, fill=(44, 68, 90))
text((ox + 24, oy + 306), "Mensagem...", F_DIM, "#aeb8c7")

# servo com limites
rr(ox + 248, oy + 104, ox + 458, oy + 330, 10, fill=(18, 24, 33), outline=(44, 68, 90), width=1)
text((ox + 256, oy + 114), "Servo", F12)
for i in range(3):
    yl = 126 + i * 30
    text((ox + 256, oy + yl), "Servo %d" % (i + 1), F_DIM, "#dbe5f2")
    rr(ox + 256, oy + yl + 6, ox + 446, oy + yl + 14, 4, fill=(60, 72, 92))
    d.rectangle([ox + 256, oy + yl + 7, ox + 399, oy + yl + 13], fill=(42, 111, 189))
    text((ox + 256, oy + yl + 20), "0 .. 180", F_DIM, "#9aa7b8")
rr(ox + 256, oy + 296, ox + 316, oy + 322, 6, fill=(248, 81, 73))
text((ox + 262, oy + 306), "PARAR", F_DIM, "#ffffff")

# logs
rr(ox + 8, oy + 336, ox + 458, oy + 466, 10, fill=(18, 24, 33), outline=(44, 68, 90), width=1)
text((ox + 16, oy + 346), "Logs", F12)
for i, s in enumerate(["[boot] tela home", "[sens] GPS ok", "[sens] Wi-Fi ok", "[servo] Servo 1 = 90"]):
    text((ox + 16, oy + 360 + i * 14), s, F_MONO, "#9aa7b8")

# ---------- legendas ----------
text((40, 620), "Tela Waveshare ESP32-S3 AMOLED 1,75 (466x466), CO5300 QSPI + CST9217 I2C.", F_SUB, "#a1a1aa")
text((40, 656), "Interface (screen home): header, status dos sensores (GPS, bateria, Wi-Fi, toque), chat, servo com limites 0..180, logs, LED e áudio.", F_SUB, "#a1a1aa")
text((40, 692), 'Estado atual do firmware: screen "eyes" (RoboEyes). Comando {"screen":"home"} troca a tela.', F_SUB, "#a1a1aa")
text((40, 728), "Botão físico de emergência: 22 mm, 1NF, contato normalmente fechado, acesso externo.", F_SUB, "#a1a1aa")

img.save(OUT)
print("ok")
