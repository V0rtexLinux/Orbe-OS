from PIL import Image, ImageDraw, ImageFont

W, H = 1400, 680
img = Image.new("RGB", (W, H), (18, 22, 28))
draw = ImageDraw.Draw(img)

try:
    font_title = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
    font_sub = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 15)
    font_txt = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 13)
except Exception:
    font_title = font_sub = font_txt = ImageFont.load_default()

# Colors
C_BG_BOX = (28, 34, 44)
C_CASE   = (90, 105, 125)
C_EDGE   = (180, 200, 225)
C_SCREEN = (20, 26, 36)
C_EYES   = (0, 215, 255)
C_PI     = (46, 160, 67)
C_LIPO   = (218, 120, 35)
C_WALL   = (230, 75, 75)
C_CAM    = (140, 100, 220)
C_GPS    = (60, 160, 210)
C_DIM    = (240, 210, 90)
C_TXT    = (235, 240, 245)

draw.text((30, 18), "Orbe-OS (Pingente IA) — Desenho Mecanico e Corte Esquemático (Unidades: mm)", fill=C_TXT, font=font_title)
draw.text((30, 48), "Carcaca 74 x 96 x 29 mm (PETG) | Folga DFM: 0.2 mm | 4x M3x16 | Massa total est.: ~158 g", fill=(160, 175, 195), font=font_txt)

scale = 3.8  # px per mm

# ================= 1. VISTA FRONTAL =================
fx, fy = 220, 370
draw.text((fx - 85, 90), "1. VISTA FRONTAL", fill=C_EYES, font=font_sub)

# Bail (Alca)
bw, bh = 18 * scale, 11 * scale
cw, ch = 74 * scale, 96 * scale
draw.rounded_rectangle([fx - bw/2, fy - ch/2 - bh + 8, fx + bw/2, fy - ch/2 + 10], radius=10, fill=C_CASE, outline=C_EDGE, width=2)
draw.rounded_rectangle([fx - 9*scale/2, fy - ch/2 - bh + 18, fx + 9*scale/2, fy - ch/2 - 2], radius=6, fill=(18,22,28), outline=C_EDGE, width=2)

# Case outline
draw.rounded_rectangle([fx - cw/2, fy - ch/2, fx + cw/2, fy + ch/2], radius=12*scale, fill=C_CASE, outline=C_EDGE, width=3)

# Screen 1.75" AMOLED (center Y = +14 mm -> up in screen coords)
sy = fy - 14 * scale
sr_out = (52/2) * scale
sr_in  = (45/2) * scale
draw.ellipse([fx - sr_out, sy - sr_out, fx + sr_out, sy + sr_out], outline=C_DIM, width=2)
draw.ellipse([fx - sr_in, sy - sr_in, fx + sr_in, sy + sr_in], fill=C_SCREEN, outline=C_EYES, width=3)
# RoboEyes preview
draw.rounded_rectangle([fx - 42, sy - 20, fx - 10, sy + 20], radius=10, fill=C_EYES)
draw.rounded_rectangle([fx + 10, sy - 20, fx + 42, sy + 20], radius=10, fill=C_EYES)
draw.text((fx - 48, sy + 32), "AMOLED 1.75\"", fill=C_TXT, font=font_txt)

# Camera OV5647 (X=-15, Y=-28)
cam_x = fx - 15 * scale
cam_y = fy + 28 * scale
draw.ellipse([cam_x - 18, cam_y - 18, cam_x + 18, cam_y + 18], fill=(30,30,40), outline=C_CAM, width=3)
draw.ellipse([cam_x - 8, cam_y - 8, cam_x + 8, cam_y + 8], fill=(10,10,15), outline=(190,170,255), width=2)
draw.text((cam_x - 36, cam_y + 22), "Cam OV5647", fill=C_TXT, font=font_txt)

# LED (X=+15, Y=-22)
led_x = fx + 15 * scale
led_y = fy + 22 * scale
draw.ellipse([led_x - 6, led_y - 6, led_x + 6, led_y + 6], fill=(80, 255, 120), outline=C_TXT, width=1)
draw.text((led_x + 10, led_y - 7), "LED GPIO27", fill=C_TXT, font=font_txt)

# Side buttons
draw.rectangle([fx + cw/2, fy - 12, fx + cw/2 + 8, fy + 12], fill=C_EYES)
draw.text((fx + cw/2 + 12, fy - 8), "PTT (GPIO17)", fill=C_TXT, font=font_txt)
draw.rectangle([fx - cw/2 - 8, fy + 18*scale - 12, fx - cw/2, fy + 18*scale + 12], fill=C_WALL)
draw.text((fx - cw/2 - 118, fy + 18*scale - 8), "EMG (GPIO18)", fill=C_WALL, font=font_txt)

# Dimensions Front
draw.line([fx - cw/2, fy + ch/2 + 25, fx + cw/2, fy + ch/2 + 25], fill=C_DIM, width=2)
draw.text((fx - 26, fy + ch/2 + 32), "74.0 mm", fill=C_DIM, font=font_sub)

# ================= 2. CORTE LATERAL (Z-STACK) =================
sx, sy0 = 660, 370
cd = 29 * scale
draw.text((sx - 105, 90), "2. CORTE LATERAL (Z = 29 mm)", fill=C_EYES, font=font_sub)

# Case side outline
draw.rounded_rectangle([sx - cd/2, sy0 - ch/2, sx + cd/2, sy0 + ch/2], radius=14, fill=C_BG_BOX, outline=C_EDGE, width=3)

# Front layer (left side of cross section)
front_w = 13.5 * scale
mid_x = sx - cd/2 + front_w
# Screen block
draw.rectangle([sx - cd/2 + 8, sy0 - 40*scale, mid_x - 4, sy0 + 12*scale], fill=(35, 65, 95), outline=C_EYES, width=2)
draw.text((sx - cd/2 + 12, sy0 - 20*scale), "Tela", fill=C_TXT, font=font_txt)
# Camera block
draw.rectangle([sx - cd/2 + 8, sy0 + 16*scale, mid_x - 6, sy0 + 40*scale], fill=(60, 45, 95), outline=C_CAM, width=2)
draw.text((sx - cd/2 + 10, sy0 + 25*scale), "Cam", fill=C_TXT, font=font_txt)

# Rigid Thermal Barrier (Mid-frame vertical + horizontal bulkhead)
draw.rectangle([mid_x, sy0 - ch/2 + 8, mid_x + 3.0*scale, sy0 + ch/2 - 8], fill=C_WALL)
# Horizontal thermal bulkhead between Pi (top) and LiPo (bottom)
bulk_y = sy0 - 10 * scale
draw.rectangle([mid_x, bulk_y - 6, sx + cd/2 - 8, bulk_y + 6], fill=C_WALL)

# Pi Zero 2 W (Rear-Upper)
draw.rectangle([mid_x + 16, sy0 - 42*scale, sx + cd/2 - 12, bulk_y - 10], fill=(30, 85, 45), outline=C_PI, width=2)
draw.text((mid_x + 20, sy0 - 30*scale), "Pi Zero", fill=C_TXT, font=font_txt)
draw.text((mid_x + 20, sy0 - 24*scale), "2 W", fill=C_TXT, font=font_txt)

# LiPo 2500 mAh (Rear-Lower, isolated)
draw.rectangle([mid_x + 14, bulk_y + 12, sx + cd/2 - 10, sy0 + 42*scale], fill=(120, 65, 20), outline=C_LIPO, width=2)
draw.text((mid_x + 18, sy0 + 14*scale), "LiPo", fill=C_TXT, font=font_txt)
draw.text((mid_x + 18, sy0 + 20*scale), "2500", fill=C_TXT, font=font_txt)

# Labels for thermal barrier & vents
draw.text((sx + cd/2 + 14, sy0 - 34*scale), "<- Aletas ventilacao (Pi)", fill=C_PI, font=font_txt)
draw.text((sx + cd/2 + 14, bulk_y - 8), "<- Barreira termica 3 mm", fill=C_WALL, font=font_txt)
draw.text((sx + cd/2 + 14, sy0 + 20*scale), "<- Berco rigido LiPo", fill=C_LIPO, font=font_txt)
draw.line([sx - cd/2, sy0 + ch/2 + 25, sx + cd/2, sy0 + ch/2 + 25], fill=C_DIM, width=2)
draw.text((sx - 28, sy0 + ch/2 + 32), "29.0 mm", fill=C_DIM, font=font_sub)

# ================= 3. VISTA INTERNA TRASEIRA =================
rx, ry = 1130, 370
draw.text((rx - 105, 90), "3. LAYOUT INTERNO TRASEIRO", fill=C_EYES, font=font_sub)
draw.rounded_rectangle([rx - cw/2, ry - ch/2, rx + cw/2, ry + ch/2], radius=12*scale, fill=C_BG_BOX, outline=C_EDGE, width=3)

# Pi Zero 2 W (65 x 30 mm) at Y = +27 mm
pw, ph = 65 * scale, 30 * scale
py = ry - 27 * scale
draw.rectangle([rx - pw/2, py - ph/2, rx + pw/2, py + ph/2], fill=(30, 85, 45), outline=C_PI, width=2)
draw.text((rx - 80, py - 8), "Raspberry Pi Zero 2 W (65x30)", fill=C_TXT, font=font_txt)

# Thermal bulkhead line
draw.rectangle([rx - cw/2 + 12, ry - 10*scale - 5, rx + cw/2 - 12, ry - 10*scale + 5], fill=C_WALL)
draw.text((rx - 82, ry - 10*scale - 22), "BARREIRA TERMICA RIGIDA", fill=C_WALL, font=font_txt)

# LiPo (54 x 50 mm) at Y = -17 mm
lw, lh = 54 * scale, 50 * scale
ly = ry + 17 * scale
draw.rectangle([rx - lw/2, ly - lh/2, rx + lw/2, ly + lh/2], fill=(120, 65, 20), outline=C_LIPO, width=2)
draw.text((rx - 75, ly - 10), "LiPo 1S 2500 mAh (54x50x9)", fill=C_TXT, font=font_txt)
draw.text((rx - 55, ly + 8), "PCM + PTC 3.0 A", fill=(255, 220, 160), font=font_txt)

# Bottom cutouts (USB-C + Switch)
draw.rectangle([rx + 16*scale - 20, ry + ch/2 - 8, rx + 16*scale + 20, ry + ch/2 + 6], fill=C_EYES)
draw.text((rx + 16*scale - 22, ry + ch/2 + 12), "USB-C", fill=C_EYES, font=font_txt)
draw.rectangle([rx - 14*scale - 24, ry + ch/2 - 8, rx - 14*scale + 24, ry + ch/2 + 6], fill=C_DIM)
draw.text((rx - 14*scale - 32, ry + ch/2 + 12), "Chave >=3A", fill=C_DIM, font=font_txt)

# 4x M3 screws
for sx_i in (-1, 1):
    for sy_i in (-1, 1):
        mx = rx + sx_i * 30.5 * scale
        my = ry + sy_i * 41.5 * scale
        draw.ellipse([mx - 7, my - 7, mx + 7, my + 7], fill=(200, 205, 215), outline=(40,40,50), width=2)

# Height dim on far right
draw.line([rx + cw/2 + 20, ry - ch/2, rx + cw/2 + 20, ry + ch/2], fill=C_DIM, width=2)
draw.text((rx + cw/2 + 26, ry - 8), "96.0", fill=C_DIM, font=font_sub)
draw.text((rx + cw/2 + 26, ry + 10), "mm", fill=C_DIM, font=font_sub)

img.save("/home/box/robotica/Orbe-OS/mecanica/preview_orbe_pendant.png")
print("Preview saved successfully.")
