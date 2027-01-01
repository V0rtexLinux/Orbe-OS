"""
Gerador paramétrico de STLs das 3 variações orgânicas (squircle/seixo) do Orbe.
Saída em ~/robotica/Orbe-OS/mecanica/variacoes/:
  - orbe_relogio.stl
  - orbe_dock_mesa.stl
  - orbe_clip.stl

Unidades: mm | Folga padrão: 0.2 mm | Malhas 100% sólidas (watertight / manifold).
"""

import os
import math
import numpy as np
import trimesh
import manifold3d as m3d

OUT_DIR = os.path.expanduser("~/robotica/Orbe-OS/mecanica/variacoes")
os.makedirs(OUT_DIR, exist_ok=True)

# ==============================================================================
# PARÂMETROS PRINCIPAIS (mm)
# ==============================================================================
FOLGA = 0.2

# Corpo base compartilhado (Orbe Pebble - squircle arredondado)
CORE_W = 56.5
CORE_H = 56.5
CORE_Z = 18.0
CORE_FILLET = 5.5          # Boleado generoso superior/inferior
CORE_EXP = 3.2             # Expoente superelipse (squircle orgânico)

# Cavidade interna (Waveshare SKU 31261 Ø 51.0 mm + LiPo 1S 30x25x5.5 mm)
CAV_DIAM = 51.4            # 51.0 + 2*0.2 mm
PAREDE_TRASEIRA = 1.8      # >= 1.8 mm rígida
PAREDE_FRONTAL = 1.8
CAV_H = CORE_Z - PAREDE_TRASEIRA - PAREDE_FRONTAL  # 14.4 mm
TELA_DIAM = 45.0           # Abertura frontal rente AMOLED

# Botão lateral pílula e USB-C inferior
BTN_L = 6.0
BTN_H = 2.4
USBC_W = 11.0
USBC_H = 5.0

# 1) Orbe Relógio (pulseira 22 mm)
STRAP_W = 22.4             # 22.0 + 0.4 mm folga
LUG_WALL = 3.8
LUG_EXT = 9.5              # Extensão suave em +Y e -Y
PIN_DIAM = 2.0             # Furo pino de mola (spring bar)
SWEAT_LIP_H = 1.6

# 2) Orbe Dock de Mesa (estilo carregador vertical minimalista)
DOCK_BASE_W = 85.0
DOCK_BASE_D = 85.0
DOCK_BASE_H = 16.0
DOCK_BASE_R = 14.0
DOCK_LED_W = 8.0
DOCK_LED_H = 1.8
DOCK_BACK_W = 64.0
DOCK_BACK_H = 98.0
DOCK_BACK_T = 8.0
DOCK_BACK_R = 22.0
DOCK_TILT_DEG = 22.0
DOCK_USBC_W = 14.5
DOCK_USBC_D = 8.5

# 3) Orbe Clip Magnético (estilo MagSafe + blindagem 0.5 mm)
MAG_DISC_D = 50.0
MAG_DISC_H = 6.5
MAG_GROOVE_H = 1.0
SHIELD_W = 38.0
SHIELD_D = 18.0
SHIELD_H = 0.7             # Bolso para chapa aço carbono 0.5 mm
MAG_D = 12.25              # Ímã N52 Ø 12 x 3 mm + 0.25 mm folga
MAG_H = 3.2
MAG_PITCH_X = 20.0
BACKPLATE_H = 4.5


# ==============================================================================
# HELPERS GEOMÉTRICOS (MANIFOLD3D)
# ==============================================================================
def squircle_2d(w, h, exp=3.2, n=96):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    ca, sa = np.cos(t), np.sin(t)
    x = (w / 2.0) * np.sign(ca) * (np.abs(ca) ** (2.0 / exp))
    y = (h / 2.0) * np.sign(sa) * (np.abs(sa) ** (2.0 / exp))
    return np.column_stack([x, y]).tolist()

def rounded_rect_2d(w, h, r, n_corner=16):
    r = min(r, w / 2.0 - 0.01, h / 2.0 - 0.01)
    pts = []
    centers = [
        ( w/2 - r,  h/2 - r, 0,           np.pi/2),
        (-w/2 + r,  h/2 - r, np.pi/2,     np.pi),
        (-w/2 + r, -h/2 + r, np.pi,       3*np.pi/2),
        ( w/2 - r, -h/2 + r, 3*np.pi/2,   2*np.pi),
    ]
    for cx, cy, a0, a1 in centers:
        ang = np.linspace(a0, a1, n_corner, endpoint=False)
        for a in ang:
            pts.append([cx + r * math.cos(a), cy + r * math.sin(a)])
    return pts

def filleted_squircle_solid(w, h, z, fillet, exp=3.2, steps=10):
    """Cria um corpo squircle com bordas superior e inferior amplamente boleadas."""
    slices = []
    # Base boleada (z = 0 .. fillet)
    for i in range(steps):
        ang = (np.pi / 2.0) * (i / steps)
        zi = fillet * (1.0 - math.cos(ang))
        inset = fillet * (1.0 - math.sin(ang))
        cs = m3d.CrossSection([squircle_2d(w - 2*inset, h - 2*inset, exp)])
        slices.append((zi, cs))
    # Meio reto
    cs_mid = m3d.CrossSection([squircle_2d(w, h, exp)])
    slices.append((fillet, cs_mid))
    slices.append((z - fillet, cs_mid))
    # Topo boleado (z - fillet .. z)
    for i in range(1, steps + 1):
        ang = (np.pi / 2.0) * (i / steps)
        zi = (z - fillet) + fillet * math.sin(ang)
        inset = fillet * (1.0 - math.cos(ang))
        cs = m3d.CrossSection([squircle_2d(w - 2*inset, h - 2*inset, exp)])
        slices.append((zi, cs))

    # Hull entre fatias adjacentes para transição perfeitamente lisa
    parts = []
    for k in range(len(slices) - 1):
        z0, c0 = slices[k]
        z1, c1 = slices[k + 1]
        if z1 - z0 < 1e-4:
            continue
        m0 = m3d.Manifold.extrude(c0, 0.05).translate([0, 0, z0])
        m1 = m3d.Manifold.extrude(c1, 0.05).translate([0, 0, z1 - 0.05])
        parts.append(m3d.Manifold.batch_hull([m0, m1]))
    return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)

def filleted_rounded_box(w, h, z, r, fillet=2.0, steps=6):
    slices = []
    for i in range(steps):
        ang = (np.pi / 2.0) * (i / steps)
        zi = fillet * (1.0 - math.cos(ang))
        inset = fillet * (1.0 - math.sin(ang))
        cs = m3d.CrossSection([rounded_rect_2d(w - 2*inset, h - 2*inset, max(1.0, r - inset))])
        slices.append((zi, cs))
    cs_mid = m3d.CrossSection([rounded_rect_2d(w, h, r)])
    slices.append((fillet, cs_mid))
    slices.append((z - fillet, cs_mid))
    for i in range(1, steps + 1):
        ang = (np.pi / 2.0) * (i / steps)
        zi = (z - fillet) + fillet * math.sin(ang)
        inset = fillet * (1.0 - math.cos(ang))
        cs = m3d.CrossSection([rounded_rect_2d(w - 2*inset, h - 2*inset, max(1.0, r - inset))])
        slices.append((zi, cs))
    parts = []
    for k in range(len(slices) - 1):
        z0, c0 = slices[k]
        z1, c1 = slices[k + 1]
        if z1 - z0 < 1e-4:
            continue
        m0 = m3d.Manifold.extrude(c0, 0.05).translate([0, 0, z0])
        m1 = m3d.Manifold.extrude(c1, 0.05).translate([0, 0, z1 - 0.05])
        parts.append(m3d.Manifold.batch_hull([m0, m1]))
    return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)

def make_orbe_core():
    body = filleted_squircle_solid(CORE_W, CORE_H, CORE_Z, CORE_FILLET, CORE_EXP)
    # Botão lateral em pílula na esquerda superior (-X, +Y)
    btn = m3d.Manifold.cylinder(BTN_L, BTN_H/2.0, BTN_H/2.0, 24)
    btn = btn.rotate([90, 0, 0]).translate([-CORE_W/2.0 + 0.3, 8.0, CORE_Z/2.0])
    body = body + btn

    # Cavidade interna Ø 51.4 x 14.4 mm
    cav = m3d.Manifold.cylinder(CAV_H + 0.2, CAV_DIAM/2.0, CAV_DIAM/2.0, 72).translate([0, 0, PAREDE_TRASEIRA])
    # Abertura frontal rente Ø 45.0 mm
    front_cut = m3d.Manifold.cylinder(PAREDE_FRONTAL + 2.0, TELA_DIAM/2.0, TELA_DIAM/2.0, 72).translate([0, 0, CORE_Z - PAREDE_FRONTAL - 0.5])
    # Recorte USB-C inferior (-Y)
    usbc = m3d.Manifold.cube([USBC_W, 10.0, USBC_H], center=True).translate([0, -CORE_H/2.0 + 1.0, CORE_Z/2.0 - 1.0])

    return body - cav - front_cut - usbc

def export_and_validate(manifold_obj, filename):
    mesh_data = manifold_obj.to_mesh()
    verts = np.array(mesh_data.vert_properties)[:, :3]
    faces = np.array(mesh_data.tri_verts)
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=True)
    path = os.path.join(OUT_DIR, filename)
    tm.export(path)
    ext = tm.extents
    print(f"{filename}: watertight={tm.is_watertight}, tris={len(tm.faces)}, "
          f"dim={ext[0]:.2f}x{ext[1]:.2f}x{ext[2]:.2f} mm, vol={tm.volume/1000:.2f} cm3")
    assert tm.is_watertight, f"{filename} is NOT watertight!"
    return path


# ==============================================================================
# 1) ORBE RELÓGIO (PULSO)
# ==============================================================================
def build_orbe_relogio():
    core = make_orbe_core()
    # Ombros orgânicos curvados para baixo em +Y e -Y (estilo Apple Watch Sport)
    shoulders = []
    for sy in (-1, 1):
        # Hull entre seção do corpo e seção menor inclinada para o pulso
        p_in = m3d.Manifold.cube([STRAP_W + 2*LUG_WALL, 2.0, 11.0], center=True).translate([0, sy*(CORE_H/2.0 - 3.5), 7.0])
        p_out = m3d.Manifold.cube([STRAP_W + 2*LUG_WALL, 2.0, 6.2], center=True).translate([0, sy*(CORE_H/2.0 + LUG_EXT), 3.6])
        sh = m3d.Manifold.batch_hull([p_in, p_out])
        shoulders.append(sh)
    watch = core + shoulders[0] + shoulders[1]

    # Recortes para pulseira 22 mm e furos dos pinos de mola Ø 2.0 mm
    for sy in (-1, 1):
        slot = m3d.Manifold.cube([STRAP_W, LUG_EXT + 5.0, 14.0], center=True).translate([0, sy*(CORE_H/2.0 + LUG_EXT/2.0 + 1.5), 5.0])
        pin = m3d.Manifold.cylinder(STRAP_W + 2*LUG_WALL + 4.0, PIN_DIAM/2.0, PIN_DIAM/2.0, 24)
        pin = pin.rotate([0, 90, 0]).translate([-(STRAP_W + 2*LUG_WALL + 4.0)/2.0, sy*(CORE_H/2.0 + LUG_EXT - 3.0), 3.6])
        watch = watch - slot - pin

    # Rebaixo perimetral traseiro (lábio contra suor)
    lip = m3d.Manifold.cylinder(SWEAT_LIP_H + 0.1, (CAV_DIAM + 1.2)/2.0, (CAV_DIAM + 1.2)/2.0, 72).translate([0, 0, -0.1])
    lip_inner = m3d.Manifold.cylinder(SWEAT_LIP_H + 0.2, (CAV_DIAM - 2.0)/2.0, (CAV_DIAM - 2.0)/2.0, 72).translate([0, 0, -0.15])
    watch = watch - (lip - lip_inner)

    return watch


# ==============================================================================
# 2) ORBE DOCK DE MESA (ESTILO CARREGADOR VERTICAL MINIMALISTA)
# ==============================================================================
def build_orbe_dock_mesa():
    # Base quadrada arredondada 85 x 85 x 16 mm
    base = filleted_rounded_box(DOCK_BASE_W, DOCK_BASE_D, DOCK_BASE_H, DOCK_BASE_R, fillet=2.2)

    # Fenda horizontal frontal para LED de status
    led_slot = m3d.Manifold.cube([DOCK_LED_W, 4.0, DOCK_LED_H], center=True).translate([0, -DOCK_BASE_D/2.0 + 1.0, DOCK_BASE_H/2.0])

    # Encosto vertical fino e alto (64 x 98 x 8 mm, topo arredondado R 22 mm), inclinado 22°
    cs_back = m3d.CrossSection([rounded_rect_2d(DOCK_BACK_W, DOCK_BACK_H, DOCK_BACK_R)])
    back = m3d.Manifold.extrude(cs_back, DOCK_BACK_T)
    back = back.translate([0, DOCK_BACK_H/2.0 - 10.0, -DOCK_BACK_T/2.0])
    back = back.rotate([90 - DOCK_TILT_DEG, 0, 0]).translate([0, 14.0, DOCK_BASE_H - 3.0])

    # Berço/pedestal central na junção entre a base e o encosto
    ped = filleted_rounded_box(36.0, 22.0, 10.0, 6.0, fillet=1.5).translate([0, -4.0, DOCK_BASE_H - 2.0])

    dock = base + back + ped - led_slot

    # Passagem vertical para plugue USB-C (14.5 x 8.5 mm) + canaleta traseira na base
    usbc_pass = m3d.Manifold.cube([DOCK_USBC_W, DOCK_USBC_D, 28.0], center=True).translate([0, -4.0, DOCK_BASE_H])
    cable_ch = m3d.Manifold.cube([10.0, DOCK_BASE_D/2.0 + 10.0, 6.0], center=True).translate([0, DOCK_BASE_D/4.0 + 2.0, 2.5])
    dock = dock - usbc_pass - cable_ch

    # Fendas discretas de ventilação atrás da área do dispositivo
    for ix in (-18.0, -9.0, 0.0, 9.0, 18.0):
        vent = m3d.Manifold.cube([3.2, 24.0, 32.0], center=True)
        vent = vent.rotate([90 - DOCK_TILT_DEG, 0, 0]).translate([ix, 20.0, DOCK_BASE_H + 34.0])
        dock = dock - vent

    return dock


# ==============================================================================
# 3) ORBE CLIP MAGNÉTICO (ESTILO MAGSAFE + CONTRAPLACA)
# ==============================================================================
def build_orbe_clip():
    core = make_orbe_core()

    # Disco traseiro estilo MagSafe (Ø 50 x 6.5 mm) com sulco visual fino de separação
    disc = m3d.Manifold.cylinder(MAG_DISC_H, MAG_DISC_D/2.0, (MAG_DISC_D - 2.0)/2.0, 72).translate([0, 0, -MAG_DISC_H + 0.2])
    groove_out = m3d.Manifold.cylinder(MAG_GROOVE_H, MAG_DISC_D/2.0 + 1.0, MAG_DISC_D/2.0 + 1.0, 72).translate([0, 0, -MAG_GROOVE_H])
    groove_in = m3d.Manifold.cylinder(MAG_GROOVE_H + 0.2, (MAG_DISC_D - 2.4)/2.0, (MAG_DISC_D - 2.4)/2.0, 72).translate([0, 0, -MAG_GROOVE_H - 0.1])
    clip_body = (core + disc) - (groove_out - groove_in)

    # Bolso interno para chapa de aço carbono 0.5 mm (38 x 18 x 0.7 mm)
    shield_pocket = m3d.Manifold.cube([SHIELD_W, SHIELD_D, SHIELD_H], center=True).translate([0, 0, -MAG_DISC_H + MAG_H + SHIELD_H/2.0 + 0.4])
    clip_body = clip_body - shield_pocket

    # 2 alojamentos traseiros para ímãs N52 Ø 12 x 3 mm (passo 20 mm)
    for sx in (-1, 1):
        m_cut = m3d.Manifold.cylinder(MAG_H + 0.2, MAG_D/2.0, MAG_D/2.0, 48).translate([sx * MAG_PITCH_X/2.0, 0, -MAG_DISC_H - 0.1])
        clip_body = clip_body - m_cut

    # Contraplaca magnética fina (Ø 50 x 4.5 mm) ao lado no mesmo STL
    bp = m3d.Manifold.cylinder(BACKPLATE_H, MAG_DISC_D/2.0, (MAG_DISC_D - 1.6)/2.0, 72)
    for sx in (-1, 1):
        m_cut = m3d.Manifold.cylinder(MAG_H + 0.2, MAG_D/2.0, MAG_D/2.0, 48).translate([sx * MAG_PITCH_X/2.0, 0, BACKPLATE_H - MAG_H])
        bp = bp - m_cut
    bp = bp.translate([CORE_W + 10.0, 0, 0])

    return clip_body + bp


if __name__ == "__main__":
    export_and_validate(build_orbe_relogio(), "orbe_relogio.stl")
    export_and_validate(build_orbe_dock_mesa(), "orbe_dock_mesa.stl")
    export_and_validate(build_orbe_clip(), "orbe_clip.stl")

def build_orbe_relogio_insert_rigido():
    """Inserto interno rígido em PETG/ABS (>= 1.4 mm) para blindar a LiPo dentro da caixa TPU."""
    od = CAV_DIAM - 0.5         # 50.9 mm (folga 0.25 mm radial dentro da caixa TPU)
    wall = 1.4                  # >= 1.2 mm rígido exigido pelo Volt
    floor_h = 1.5
    total_h = CAV_H - 0.4       # 14.0 mm
    outer = m3d.Manifold.cylinder(total_h, od/2.0, od/2.0, 72)
    inner = m3d.Manifold.cylinder(total_h, (od - 2*wall)/2.0, (od - 2*wall)/2.0, 72).translate([0, 0, floor_h])
    # Passagem lateral USB-C alinhada com a caixa externa
    usbc = m3d.Manifold.cube([USBC_W + 0.5, 10.0, USBC_H + 0.5], center=True).translate([0, -od/2.0, total_h/2.0])
    # 4 nervuras de apoio para a SKU 31261 acima da LiPo (6.0 mm livres sem compressão)
    shell = outer - inner - usbc
    for ang in (45, 135, 225, 315):
        rib = m3d.Manifold.cube([2.4, 3.0, 6.0], center=True).translate([od/2.0 - wall - 1.0, 0, floor_h + 3.0]).rotate([0, 0, ang])
        shell = shell + rib
    return shell

if __name__ == "__main__":
    export_and_validate(build_orbe_relogio_insert_rigido(), "orbe_relogio_insert_rigido.stl")
