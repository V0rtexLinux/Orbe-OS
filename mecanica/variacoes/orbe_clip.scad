// Orbe Clip Magnético (Lapela/Camiseta) - Parte 1 (base) + Contraplaca magnética destacável
// Mantém 100% da cavidade (68.0 x 51.0 mm) e 4 torres M2.5 (58.0 x 23.0 mm) da carcaca_parte1.stl
// Blindagem magnética (Volt): chapa de aço 0.5 mm + afastamento >= 9.0 mm da LiPo/IMU/speaker
// Unidades: mm | Folga: 0.2 mm | Material: PETG branco fosco, 3 perímetros, 25% infill

$fn = 48;

// === PARÂMETROS PRINCIPAIS (mm) ===
ext_x = 73.0;
ext_y = 56.0;
ext_z = 14.0;
parede = 2.5;
fundo = 2.4;
raio = 8.0;
lip_h = 2.8;
lip_t = 1.2;

// 4 torres M2.5 para Pi Zero 2 W
pitch_x = 58.0;
pitch_y = 23.0;
torre_z = 8.6;            // 6.2 mm livre sob o Pi Zero 2 W
torre_d = 5.0;
furo_m25 = 2.3;

// USB-C em Y = -28.0 mm
usbc_w = 10.0;
usbc_h = 4.3;
usbc_z0 = 2.7;

// Módulo magnético traseiro blindado (2x Neodímio Ø 12 x 3 mm + chapa aço 0.5 mm)
ima_d = 12.0 + 0.25;      // folga 0.25 mm para colagem com cianoacrilato/epóxi
ima_h = 3.0;
ima_pitch_x = 20.0;       // 2 ímãs lado a lado para evitar rotação na roupa
chapa_x = 38.0;
chapa_y = 18.0;
chapa_h = 0.7;            // bolso para chapa de aço carbono 0.5 mm (shunt magnético)
espacador_h = 6.6;        // fundo 2.4 + 6.6 = 9.0 mm da LiPo (>= 8-10 mm exigido)
bloco_x = 44.0;
bloco_y = 24.0;

module rounded_rect(w, h, r, z) {
    linear_extrude(height=z)
        offset(r=r) offset(delta=-r)
            square([w, h], center=true);
}

module orbe_clip_magnetico() {
    difference() {
        union() {
            // Base 1:1 com carcaca_parte1.stl
            rounded_rect(ext_x, ext_y, raio, ext_z - lip_h);
            // Lábio macho de encaixe com carcaca_parte2.stl
            translate([0, 0, ext_z - lip_h])
                rounded_rect(ext_x - 2*lip_t, ext_y - 2*lip_t, raio - lip_t, lip_h);
            // Bloco traseiro espaçador (afasta ímãs >= 9.0 mm da LiPo/IMU)
            translate([0, 0, -(espacador_h + ima_h + 0.6)])
                rounded_rect(bloco_x, bloco_y, 5.0, espacador_h + ima_h + 0.8);
        }
        // Cavidade interna 68.0 x 51.0 mm
        translate([0, 0, fundo])
            rounded_rect(ext_x - 2*parede, ext_y - 2*parede, raio - parede, ext_z);
        // Recorte USB-C em Y = -28.0 mm
        translate([-usbc_w/2, -ext_y/2 - 1, usbc_z0])
            cube([usbc_w, parede + 3, usbc_h]);
        // Bolso para chapa de aço 0.5 mm (blindagem entre ímãs e eletrônica)
        translate([-chapa_x/2, -chapa_y/2, -(espacador_h + 0.2)])
            cube([chapa_x, chapa_y, chapa_h]);
        // 2 alojamentos para ímãs de neodímio Ø 12 x 3 mm
        for (sx = [-1, 1]) {
            translate([sx * ima_pitch_x/2, 0, -(espacador_h + ima_h + 0.7)])
                cylinder(d=ima_d, h=ima_h + 0.3);
        }
    }
    // 4 torres M2.5 integradas
    for (sx = [-1, 1], sy = [-1, 1]) {
        translate([sx*pitch_x/2, sy*pitch_y/2, fundo])
            difference() {
                cylinder(d=torre_d, h=torre_z - fundo);
                translate([0, 0, -0.1])
                    cylinder(d=furo_m25, h=torre_z);
            }
    }
}

// Contraplaca magnética (vai por dentro da roupa, com 2x ímãs Ø 12 x 3 mm)
module contraplaca_roupa() {
    translate([0, -52, 0])
        difference() {
            rounded_rect(bloco_x, bloco_y, 5.0, ima_h + 1.6);
            for (sx = [-1, 1]) {
                translate([sx * ima_pitch_x/2, 0, 1.6])
                    cylinder(d=ima_d, h=ima_h + 0.3);
            }
        }
}

orbe_clip_magnetico();
contraplaca_roupa();
