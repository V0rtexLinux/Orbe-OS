// ============================================================================
// Orbe-OS (Pingente IA) - Projeto Mecanico Parametrico (DFM / Impressao 3D)
// Responsavel: @Scratch | Unidades: mm | Folga padrao: 0.2 mm
// Material recomendado: PETG (ou ABS/ASA) - NAO usar PLA por calor do Pi/Boost
// ============================================================================

// Selecao de peca para exportacao STL:
// "assembly" | "front_shell" | "mid_frame" | "back_cover"
part = "assembly";

// Qualidade de curvas
$fn = 64;

// --- Dimensoes externas da carcaca ---
case_w      = 74.0;   // Largura total (X)
case_h      = 96.0;   // Altura total (Y)
case_d      = 29.0;   // Espessura total (Z)
corner_r    = 12.0;   // Raio dos cantos externos
wall_t      = 2.4;    // Parede minima estrutural (6 perimetros com bico 0.4)
tol         = 0.2;    // Folga padrao DFM

// Divisao em Z
front_z     = 14.5;   // Profundidade da concha frontal
back_z      = case_d - front_z; // 14.5 mm tampa traseira
mid_t       = 3.0;    // Espessura da parede rigida de isolamento termico

// --- Componentes internos (ref. BOM @Proxy / Eletrica @Volt) ---
// Tela Waveshare ESP32-S3-Touch-AMOLED-1.75 (PROVISORIO - conferir paquimetro)
screen_od       = 52.0;   // Diametro externo PCB/moldura (PROVISORIO)
screen_view_d   = 45.0;   // Janela util AMOLED 1.75" (~44.5 mm + folga)
screen_y        = 14.0;   // Centro Y da tela

// Camera CSI OV5647 (25 x 24 x 9 mm)
cam_w           = 25.0;
cam_h           = 24.0;
cam_lens_d      = 9.0;
cam_x           = -15.0;
cam_y           = -28.0;

// LED de status (GPIO27)
led_d           = 3.2;    // LED 3 mm + 0.2 mm folga
led_x           = 15.0;
led_y           = -22.0;

// Raspberry Pi Zero 2 W (65 x 30 x 5 mm, furos M2.5 em 58 x 23 mm)
pi_w            = 65.0;
pi_h            = 30.0;
pi_y            = 27.0;   // Zona superior traseira (zona quente)
pi_hole_dx      = 58.0;
pi_hole_dy      = 23.0;

// Bateria LiPo 1S 2500 mAh 2C Rontek (54 x 50 x 9 mm)
lipo_w          = 54.0;
lipo_h          = 50.0;
lipo_d          = 9.0;
lipo_y          = -17.0;  // Zona inferior traseira (isolada da zona quente)

// Modulo IP5306 USB-C (~25 x 17 x 5 mm PROVISORIO)
usbc_w          = 10.5;
usbc_h          = 4.5;
usbc_x          = 16.0;

// Chave geral >= 3 A (corte deslizante/gangorra)
sw_w            = 13.0;
sw_h            = 7.0;
sw_x            = -14.0;

// Botoes tateis (PTT direita, Emergencia esquerda rebaixado)
btn_d           = 6.4;
ptt_y           = 0.0;
emg_y           = -18.0;

// Fixacao M3 (4 cantos)
m3_hole_d       = 3.3;    // Furo passante M3
m3_head_d       = 5.8;    // Cabeca parafuso M3
m3_nut_af       = 5.7;    // Sextavado porca M3 (5.5 + 0.2 folga)
m3_nut_h        = 2.6;    // Profundidade rasgo porca M3
screw_dx        = case_w/2 - 6.5; // 30.5 mm
screw_dy        = case_h/2 - 6.5; // 41.5 mm

// Alca do pingente (topo, centrada em X=0 para CG balanceado)
bail_w          = 18.0;
bail_h          = 11.0;
bail_t          = 6.0;
bail_slot_w     = 9.0;
bail_slot_h     = 5.0;

// --- Modulos auxiliares ---
module rounded_rect(w, h, r, z) {
    linear_extrude(height = z)
        offset(r = r)
            square([w - 2*r, h - 2*r], center = true);
}

module hex_nut(af, h) {
    // Diametro circunscrito a partir da medida entre faces (AF)
    d = af / cos(30);
    cylinder(d = d, h = h, $fn = 6);
}

module screw_positions() {
    for (sx = [-1, 1], sy = [-1, 1]) {
        translate([sx * screw_dx, sy * screw_dy, 0])
            children();
    }
}

// --- PECA 1: CONCHA FRONTAL (imprimir face frontal para baixo) ---
module front_shell() {
    difference() {
        union() {
            // Corpo externo
            rounded_rect(case_w, case_h, corner_r, front_z);

            // Alca de pingente no topo (centrada no CG)
            translate([0, case_h/2 + bail_h/2 - 2.0, front_z - bail_t])
                difference() {
                    rounded_rect(bail_w, bail_h + 4.0, 3.0, bail_t);
                    translate([0, 1.5, -0.5])
                        rounded_rect(bail_slot_w, bail_slot_h, 2.0, bail_t + 1.0);
                }
        }

        // Cavidade interna
        translate([0, 0, wall_t])
            rounded_rect(case_w - 2*wall_t, case_h - 2*wall_t, corner_r - wall_t, front_z);

        // Janela circular da tela AMOLED 1.75"
        translate([0, screen_y, -0.5])
            cylinder(d = screen_view_d, h = wall_t + 1.0);

        // Rebaixo interno para encaixe da placa Waveshare (PROVISORIO)
        translate([0, screen_y, wall_t - 0.8])
            cylinder(d = screen_od + 2*tol, h = 2.0);

        // Abertura da lente da camera OV5647
        translate([cam_x, cam_y, -0.5])
            cylinder(d = cam_lens_d + 2*tol, h = wall_t + 1.0);

        // Furo do LED de status (GPIO27)
        translate([led_x, led_y, -0.5])
            cylinder(d = led_d, h = wall_t + 1.0);

        // Furos M3 e rasgos hexagonais para porcas M3
        screw_positions() {
            translate([0, 0, wall_t])
                cylinder(d = m3_hole_d, h = front_z);
            translate([0, 0, front_z - m3_nut_h - 2.0])
                hex_nut(m3_nut_af, m3_nut_h);
        }
    }

    // Torres dos parafusos M3 (internas)
    screw_positions() {
        difference() {
            translate([0, 0, wall_t])
                cylinder(d = 8.4, h = front_z - wall_t);
            translate([0, 0, wall_t - 0.1])
                cylinder(d = m3_hole_d, h = front_z);
            translate([0, 0, front_z - m3_nut_h - 2.0])
                hex_nut(m3_nut_af, m3_nut_h);
        }
    }

    // Moldura guia da camera OV5647
    translate([cam_x, cam_y, wall_t])
        difference() {
            cube([cam_w + 3.2, cam_h + 3.2, 4.0], center = true);
            cube([cam_w + 2*tol, cam_h + 2*tol, 5.0], center = true);
        }
}

// --- PECA 2: ESTRUTURA INTERNA + BARREIRA TERMICA (imprimir plana) ---
module mid_frame() {
    inner_w = case_w - 2*wall_t - 2*tol;
    inner_h = case_h - 2*wall_t - 2*tol;

    difference() {
        union() {
            // Placa divisoria rigida (separa frente/eletronica da LiPo)
            rounded_rect(inner_w, inner_h, corner_r - wall_t, mid_t);

            // Parede transversal rigida entre Pi Zero 2 W (topo) e LiPo (baixo)
            // Garante isolamento termico e mecanico da bateria
            translate([0, 10.0, mid_t])
                cube([inner_w - 4.0, 3.2, 9.5], center = true);

            // Berco rigido da LiPo 2500 mAh (54 x 50 mm + folga EVA 0.6 mm)
            translate([0, lipo_y, mid_t + 4.5])
                difference() {
                    cube([lipo_w + 4.0, lipo_h + 4.0, 9.0], center = true);
                    cube([lipo_w + 0.8, lipo_h + 0.8, 10.0], center = true);
                }

            // 4 Torres M2.5 para o Raspberry Pi Zero 2 W (58 x 23 mm)
            for (px = [-1, 1], py = [-1, 1]) {
                translate([px * pi_hole_dx/2, pi_y + py * pi_hole_dy/2, mid_t])
                    difference() {
                        cylinder(d = 5.4, h = 3.0);
                        cylinder(d = 2.7, h = 3.5);
                    }
            }
        }

        // Passagem para cabo flat CSI e chicote entre frente e verso
        translate([-15.0, -5.0, -0.5])
            cube([20.0, 6.0, mid_t + 1.0], center = true);

        // Passagem de ventilacao na zona do Pi (sem abrir para a LiPo)
        for (vx = [-20, -10, 0, 10, 20]) {
            translate([vx, pi_y, -0.5])
                cube([5.0, 16.0, mid_t + 1.0], center = true);
        }

        // Furos passantes M3 dos 4 cantos
        screw_positions()
            translate([0, 0, -0.5])
                cylinder(d = m3_hole_d, h = mid_t + 1.0);
    }
}

// --- PECA 3: TAMPA TRASEIRA (imprimir face traseira para baixo) ---
module back_cover() {
    difference() {
        rounded_rect(case_w, case_h, corner_r, back_z);

        // Cavidade interna
        translate([0, 0, wall_t])
            rounded_rect(case_w - 2*wall_t, case_h - 2*wall_t, corner_r - wall_t, back_z);

        // Aletas de ventilacao sobre o Pi Zero 2 W + IP5306 (zona superior)
        for (i = [0:5]) {
            translate([0, 16.0 + i * 4.5, -0.5])
                cube([44.0, 2.0, wall_t + 1.0], center = true);
        }

        // Saida de ar no topo (efeito chamine)
        for (tx = [-16, 0, 16]) {
            translate([tx, case_h/2 - wall_t/2, back_z/2])
                cube([10.0, wall_t + 2.0, 3.0], center = true);
        }

        // Recorte USB-C de recarga (IP5306) na base
        translate([usbc_x, -case_h/2 + wall_t/2, 6.0])
            cube([usbc_w + 2*tol, wall_t + 2.0, usbc_h + 2*tol], center = true);

        // Recorte Chave Geral >= 3 A na base
        translate([sw_x, -case_h/2 + wall_t/2, 6.5])
            cube([sw_w + 2*tol, wall_t + 2.0, sw_h + 2*tol], center = true);

        // Botao PTT (GPIO17) na lateral direita
        translate([case_w/2 - wall_t/2, ptt_y, 7.0])
            rotate([0, 90, 0])
                cylinder(d = btn_d, h = wall_t + 2.0, center = true);

        // Botao Emergencia (GPIO18) na lateral esquerda (rebaixado)
        translate([-case_w/2 + wall_t/2, emg_y, 7.0])
            rotate([0, 90, 0])
                cylinder(d = btn_d, h = wall_t + 2.0, center = true);

        // Furos M3 escareados nos 4 cantos
        screw_positions() {
            translate([0, 0, -0.5])
                cylinder(d = m3_hole_d, h = back_z + 1.0);
            translate([0, 0, -0.1])
                cylinder(d = m3_head_d, h = 3.2);
        }
    }
}

// --- Renderizacao conforme selecao ---
if (part == "front_shell") {
    front_shell();
} else if (part == "mid_frame") {
    mid_frame();
} else if (part == "back_cover") {
    back_cover();
} else {
    // Vista explodida/montada para inspecao
    color("SlateGray")  front_shell();
    color("Orange")     translate([0, 0, front_z + 4.0]) mid_frame();
    color("DimGray")    translate([0, 0, front_z + 18.0 + back_z]) rotate([0, 180, 0]) back_cover();
}
