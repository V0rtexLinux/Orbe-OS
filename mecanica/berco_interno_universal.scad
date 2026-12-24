// ============================================================================
// Orbe-OS - Berco Interno Universal + Barreira Termica (Peca Principal)
// Responsavel: @Scratch | Ciclo 17 | Unidades: mm | Folga DFM: 0.2 mm
// Material obrigatorio: PETG (ou ABS/ASA) - NAO usar PLA (calor Pi/IP5306)
// ============================================================================

$fn = 48;

// --- Dimensoes gerais do berco (encaixe na carcaca existente do usuario) ---
plate_w     = 67.0;   // Largura (X): -33.5 .. +33.5 mm
plate_h     = 58.0;   // Altura (Y):  -29.0 .. +29.0 mm
wall_t      = 2.4;    // Parede rigida de isolamento termico (100% solida sobre a LiPo)
tol         = 0.2;    // Folga padrao DFM

// --- Raspberry Pi Zero 2 W (65 x 30 x 5 mm, face superior +Z) ---
pi_w        = 65.0;
pi_h        = 30.0;
pi_hole_dx  = 58.0;   // X = +/-29.0 mm
pi_hole_dy  = 23.0;
pi_y_off    = 12.5;   // Y = -2.5 .. +27.5 mm (zona superior)
pi_stand_h  = 4.0;    // Folga de ar de 4.0 mm sob o Pi + 5.4 mm profundidade util M2.5

// --- Modulo IP5306 / MH-CD42 confirmado (25 x 16 x 5 mm, 3 g, face +Z) ---
ip_w        = 25.0;
ip_h        = 16.0;
ip_x_off    = 14.0;   // X = +1.3 .. +26.7 mm
ip_y_off    = -15.5;  // Y = -23.7 .. -7.3 mm (folga de 4.8 mm ate o Pi)
ip_wall_h   = 4.0;

// --- Bateria LiPo 1S 2500 mAh 2C Rontek confirmada (54 x 50 x 9 mm, 50 g, face -Z) ---
lipo_w      = 54.0 + 0.8; // 54.8 mm (X = -27.4 .. +27.4; parede externa ate +/-29.2)
lipo_h      = 50.0 + 0.8; // 50.8 mm (Y = -25.4 .. +25.4; parede externa ate +/-27.2)
lipo_lip_h  = 6.5;        // Aba de contencao lateral (-Z)

// --- Passagens de cabos (100% fora da projecao da LiPo) ---
lipo_cable_w = 18.0;  // Alivio superior para fios 22 AWG + PTC 3.0 A
hdr_notch_d  = 3.0;   // Profundidade do recorte na borda esquerda (X = -33.5 .. -30.5)
hdr_notch_h  = 16.0;  // Altura do recorte para chicote 8 pinos Waveshare (GPIO18)
hdr_notch_y  = -15.5;

module universal_sled() {
    difference() {
        union() {
            // 1. Placa barreira termica central (PETG 2.4 mm, 100% solida sobre a LiPo)
            linear_extrude(height = wall_t)
                offset(r = 3.0)
                    square([plate_w - 6.0, plate_h - 6.0], center = true);

            // 2. 4 Torres M2.5 para o Raspberry Pi Zero 2 W (+Z)
            for (sx = [-1, 1], sy = [-1, 1]) {
                translate([sx * pi_hole_dx/2, pi_y_off + sy * pi_hole_dy/2, wall_t])
                    cylinder(d = 5.6, h = pi_stand_h);
            }

            // 3. Berco dedicado para o modulo IP5306 / MH-CD42 (25 x 16 x 5 mm, +Z)
            translate([ip_x_off, ip_y_off, wall_t + ip_wall_h/2])
                difference() {
                    cube([ip_w + 2*tol + 3.2, ip_h + 2*tol + 3.2, ip_wall_h], center = true);
                    cube([ip_w + 2*tol, ip_h + 2*tol, ip_wall_h + 1.0], center = true);
                    // Abertura inferior para acesso ao conector USB-C
                    translate([0, -(ip_h/2 + 1.6), 0])
                        cube([12.0, 4.0, ip_wall_h + 1.0], center = true);
                }

            // 4. Berco rigido de contencao da LiPo 2500 mAh (-Z, isolada do Pi/IP5306)
            translate([0, 0, -lipo_lip_h/2])
                difference() {
                    cube([lipo_w + 3.6, lipo_h + 3.6, lipo_lip_h], center = true);
                    cube([lipo_w, lipo_h, lipo_lip_h + 1.0], center = true);
                    // Alivio/passagem superior para fios 22 AWG da LiPo + PTC 3.0 A
                    translate([0, lipo_h/2 + 0.9, 0])
                        cube([lipo_cable_w, 5.0, lipo_lip_h + 1.0], center = true);
                }
        }

        // Furos M2.5 cegos nas torres (+Z): comecam em z = 1.0 mm (nao varam para -Z)
        for (sx = [-1, 1], sy = [-1, 1]) {
            translate([sx * pi_hole_dx/2, pi_y_off + sy * pi_hole_dy/2, 1.0])
                cylinder(d = 2.4, h = wall_t + pi_stand_h); // d=2.4 mm p/ rosca direta M2.5 em PETG
        }

        // Recorte lateral passante (borda esquerda, fora da LiPo) para header 8 pinos (GPIO18)
        translate([-plate_w/2 + hdr_notch_d/2 - 0.5, hdr_notch_y, wall_t/2])
            cube([hdr_notch_d + 1.0, hdr_notch_h, wall_t + 1.0], center = true);

        // 4 Rasgos laterais passantes (X = +/-31.0, fora da parede da LiPo em +/-29.2)
        for (tx = [-31.0, 31.0], ty = [-12.0, 12.0]) {
            translate([tx, ty, wall_t/2])
                cube([2.2, 8.0, wall_t + 1.0], center = true);
        }
    }
}

universal_sled();
