// Orbe Relógio (Pulso) - Caixa paramétrica para Waveshare SKU 31261 (ESP32-S3)
// Unidades: mm | Material recomendado: PETG ou ASA branco fosco | Folga: 0.2 mm
// Fabricação: Impressão 3D FDM, bico 0.4 mm, camada 0.16 mm, 3 perímetros, 25% infill

$fn = 72;

// === PARÂMETROS PRINCIPAIS (mm) ===
folga = 0.2;
sku_diam = 51.0;          // Waveshare 1.75" AMOLED SKU 31261 (PROVISÓRIO 50-52 mm)
tela_diam = 45.0;         // Abertura frontal da tela AMOLED
parede = 2.5;             // Espessura da parede lateral
parede_traseira = 1.8;    // >= 1.5 mm rígida (proteção térmica/mecânica pele)
parede_frontal = 1.6;
altura_lipo = 6.0;        // LiPo 500-600 mAh (5.5 mm + 0.5 mm folga livre)
altura_pcb = 8.4;         // Espaço interno para módulo SKU 31261
altura_total = parede_traseira + altura_lipo + altura_pcb + parede_frontal; // 17.8 mm

diam_int = sku_diam + 2*folga;
diam_ext = diam_int + 2*parede; // 56.4 mm

// Pulseira padrão 22 mm
largura_pulseira = 22.0 + 0.4; // folga 0.2 mm por lado
espessura_lug = 3.6;
comprimento_lug = 9.0;
altura_lug = 7.5;
furo_pino = 2.0;          // Pino de mola (spring bar 1.8 mm)

// USB-C lateral
usbc_w = 11.0;
usbc_h = 5.0;
usbc_z = parede_traseira + altura_lipo + 2.5;

// === CORPO PRINCIPAL ===
module corpo_relogio() {
    difference() {
        union() {
            // Caixa cilíndrica com chanfro suave
            cylinder(d=diam_ext, h=altura_total);
            // Alças de pulseira 22 mm (+Y e -Y)
            for (sy = [-1, 1]) {
                for (sx = [-1, 1]) {
                    translate([sx * (largura_pulseira/2 + espessura_lug/2) - espessura_lug/2,
                               sy * (diam_ext/2 - 3.0) - (sy < 0 ? comprimento_lug : 0),
                               1.5])
                        cube([espessura_lug, comprimento_lug, altura_lug]);
                }
            }
        }
        // Cavidade interna (LiPo + SKU 31261)
        translate([0, 0, parede_traseira])
            cylinder(d=diam_int, h=altura_lipo + altura_pcb + 0.5);
        // Janela frontal AMOLED Ø 45 mm
        translate([0, 0, altura_total - parede_frontal - 1])
            cylinder(d=tela_diam, h=parede_frontal + 2);
        // Lábio de encaixe contra suor (rebaixo perimetral 1.6 mm)
        translate([0, 0, parede_traseira - 0.1])
            cylinder(d=diam_int + 1.4, h=1.6);
        // Recorte lateral USB-C (+X)
        translate([diam_int/2 - 2, -usbc_w/2, usbc_z - usbc_h/2])
            cube([parede + 5, usbc_w, usbc_h]);
        // Furos para pinos de mola 22 mm
        for (sy = [-1, 1]) {
            translate([-largura_pulseira/2 - espessura_lug - 1,
                       sy * (diam_ext/2 + comprimento_lug - 6.0),
                       1.5 + altura_lug/2])
                rotate([0, 90, 0])
                    cylinder(d=furo_pino, h=largura_pulseira + 2*espessura_lug + 2);
        }
    }
    // 4 nervuras de apoio da SKU 31261 acima da LiPo (mantém folga livre >= 0.5 mm)
    for (ang = [45, 135, 225, 315]) {
        rotate([0, 0, ang])
            translate([diam_int/2 - 2.2, -1.5, parede_traseira])
                cube([2.2, 3.0, altura_lipo]);
    }
}

corpo_relogio();
