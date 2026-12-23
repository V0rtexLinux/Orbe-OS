from PIL import Image, ImageDraw, ImageFont
import math

W, H = 1180, 800
img = Image.new("RGB", (W, H), "#111113")
d = ImageDraw.Draw(img)

def font(size, bold=False):
    for name in (("segoeuib.ttf" if bold else "segoeui.ttf"), "arialbd.ttf" if bold else "arial.ttf"):
        try:
            return ImageFont.truetype("C:/Windows/Fonts/" + name, size)
        except Exception:
            pass
    return ImageFont.load_default()

F_TITLE = font(22, True)
F_SUB = font(14)
F_HEAD = font(15, True)
F_DIM = font(13)

def text(xy, s, f=F_DIM, fill="#f4f4f5", anchor="la"):
    d.text(xy, s, font=f, fill=fill, anchor=anchor)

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
    segs.append(("l", x1 - r, y1, x0 + r, y1))
    segs.append(("a", x0 + r, y1 - r, r, 90, 180))
    segs.append(("l", x0, y1 - r, x0, y0 + r))
    segs.append(("a", x0 + r, y0 + r, r, 180, 270))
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

def eye(ox, oy, ex, ey, fill=None, outline=None, dashed=False):
    if dashed:
        dashed_roundrect(ox + ex, oy + ey, ox + ex + 130, oy + ey + 150, 48, outline)
    else:
        d.rounded_rectangle([ox + ex, oy + ey, ox + ex + 130, oy + ey + 150], radius=48, fill=fill)

text((40, 30), "Orbe-OS · olhos RoboEyes na tela AMOLED 466x466", F_TITLE)
text((40, 62), "Geometria do firmware (setupEyes): olho 130x150 px, raio 48, vão 56, centro em (75,158). Mood DEFAULT. Desenho ilustrativo, não é render da placa.", F_SUB, "#a1a1aa")

# ---------- Painel A ----------
ox, oy = 40, 124
text((ox, oy - 30), "A. Centralizado (boot e volta de text → eyes)", F_HEAD)
screen(ox, oy)
for ex in (75, 261):
    eye(ox, oy, ex, 158, fill="#ffffff")
B = "#60a5fa"
for ex in (75, 205, 261, 391):
    d.line([ox + ex, oy + 148, ox + ex, oy + 338], fill=B, width=1)
d.line([ox + 75, oy + 328, ox + 391, oy + 328], fill=B, width=1)
d.line([ox + 420, oy + 158, ox + 420, oy + 308], fill=B, width=1)
text((ox + 140, oy + 322), "130", F_DIM, "#93c5fd", "ma")
text((ox + 320, oy + 322), "130", F_DIM, "#93c5fd", "ma")
text((ox + 233, oy + 322), "56", F_DIM, "#93c5fd", "ma")
text((ox + 426, oy + 226), "150", F_DIM, "#93c5fd", "la")
d.line([ox + 0, oy + 422, ox + 391, oy + 422], fill=B, width=1)
text((ox + 195, oy + 428), "316 = 130 + 56 + 130", F_DIM, "#93c5fd", "ma")
text((ox + 37, oy + 428), "75", F_DIM, "#a1a1aa", "ma")
text((ox + 233, oy + 448), "margem lateral 75 · topo/base 158", F_DIM, "#a1a1aa", "ma")

# ---------- Painel B ----------
ox2, oy2 = 600, 124
text((ox2, oy2 - 30), "B. Olhar: pos", F_HEAD)
screen(ox2, oy2)
for ex in (75, 261):
    eye(ox2, oy2, ex, 158, outline="#52525b", dashed=True)
for ex in (115, 301):
    eye(ox2, oy2, ex, 158, fill="#ffffff")
d.rounded_rectangle([ox2 + 62, oy2 + 330, ox2 + 404, oy2 + 404], radius=10, fill="#18181b", outline="#3f3f46", width=1)
text((ox2 + 233, oy2 + 346), "Posições: DEFAULT, N, NE, E, SE, S, SW, W, NW", F_DIM, "#a1a1aa", "ma")
text((ox2 + 233, oy2 + 367), "Moods: default · happy · tired · angry", F_DIM, "#a1a1aa", "ma")
text((ox2 + 233, oy2 + 388), "Animações: blink · confused · laugh", F_DIM, "#a1a1aa", "ma")

# legenda sob o painel B
by = oy2 + 480 + 22
text((ox2, by), "Tracejado = posição central · sólido = olhar E (offset ilustrativo da lib)", F_DIM, "#a1a1aa")
text((ox2, by + 22), "• Tela preta, olhos brancos (EYE_COLOR = RGB565_WHITE); RGB565_CYAN deixa azul.", F_DIM, "#a1a1aa")
text((ox2, by + 42), "• Piscada automática a cada 3 a 6 s, alvo de 30 fps; se engasgar, baixar para 20 fps.", F_DIM, "#a1a1aa")
text((ox2, by + 62), '• Comando: {"screen":"eyes","data":{"mood":"happy","anim":"laugh","pos":"E","blink":1,"look":1}}', F_DIM, "#a1a1aa")

# legenda sob o painel A
ay = oy + 480 + 22
text((ox, ay), "Olho = retângulo arredondado 130x150 px, raio 48, cor única (branco por padrão).", F_DIM, "#a1a1aa")
text((ox, ay + 20), "No boot e ao voltar de text, os olhos abrem já centralizados e sem look ativo.", F_DIM, "#a1a1aa")

img.save(r"C:\Users\Usuário\Documents\projetos de robotica\Orbe-OS\docs\mockup_olhos_466x466.png")
print("ok")
