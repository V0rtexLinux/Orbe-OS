#!/usr/bin/env python3
"""Converte os quadros do renderizador C++ em PNG e monta a folha de contato."""
import shutil
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

src = Path(sys.argv[1])
dst = Path(__file__).resolve().parents[1] / "preview"
dst.mkdir(parents=True, exist_ok=True)

def circular(im):
    im = im.convert("RGB")
    scale = 2
    mask = Image.new("L", (im.width * scale, im.height * scale), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, mask.width - 1, mask.height - 1), fill=255)
    mask = mask.resize(im.size, Image.Resampling.LANCZOS)
    out = Image.new("RGB", im.size, (28, 28, 32))
    out.paste(im, mask=mask)
    return out

images = {}
for p in sorted(src.glob("*.ppm")):
    with Image.open(p) as im:
        images[p.stem] = circular(im)
    images[p.stem].save(dst / (p.stem + ".png"))

order = [
    "neutral", "idle", "happy", "sad", "angry", "surprised",
    "sleepy", "sleep", "thinking", "looking_esquerda", "looking_direita",
    "emergency", "offline", "listening", "speaking", "curious",
    "yawn", "error", "dizzy", "waiting", "squeeze", "unimpressed",
    "shifty", "judgy", "confused", "love", "status", "blink_fechado", "blink_abrindo", "selftest",
]
order = [n for n in order if n in images]
cols, size, label, pad = 5, 280, 34, 10
rows = (len(order) + cols - 1) // cols
sheet = Image.new("RGB", (pad + cols * (size + pad), pad + rows * (size + label + pad)), (28, 28, 32))
draw = ImageDraw.Draw(sheet)
try:
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 20)
except OSError:
    font = ImageFont.load_default()
for i, name in enumerate(order):
    x = pad + (i % cols) * (size + pad)
    y = pad + (i // cols) * (size + label + pad)
    sheet.paste(images[name].resize((size, size), Image.Resampling.LANCZOS), (x, y))
    draw.text((x + size // 2, y + size + 5), name, fill=(235, 235, 235), font=font, anchor="mt")
sheet.save(dst / "todos.png")
frames = []
duration = []
for p in sorted((src / "gif").glob("*.ppm")):
    with Image.open(p) as im:
        frame = circular(im).resize((320, 320), Image.Resampling.LANCZOS)
    frames.append(frame.convert("P", palette=Image.Palette.ADAPTIVE, colors=64))
    duration.append(50)
if frames:
    frames[0].save(dst / "morph.gif", save_all=True, append_images=frames[1:],
                   duration=duration, loop=0, optimize=True)

shutil.copyfile(src / "benchmark.json", dst / "benchmark.json")
