// Orbe Dock de Mesa - Base passiva inclinada 25° para o Orbe Pingente completo
// Unidades: mm | Material recomendado: PLA ou PETG branco fosco | Folga: 0.3 mm
// Fabricação: Impressão 3D FDM, imprimir deitado na base (sem suportes), 25% infill

$fn = 48;

// === PARÂMETROS PRINCIPAIS (mm) ===
folga_encaixe = 0.3;
orbe_x = 73.0 + 2*folga_encaixe; // 73.6 mm
orbe_y = 62.0;                   // altura do corpo + alça
orbe_z = 26.7 + 2*folga_encaixe; // 27.3 mm

angulo = 25;                     // Inclinação ergonômica (20°-30°)
base_x = 84.0;
base_y = 74.0;
base_h = 10.0;
parede = 3.2;

// Passagem USB-C alinhada a Y = -28 mm (folga >= 13 x 7 mm para corpo do plugue)
usbc_slot_x = 14.5;
usbc_slot_z = 8.5;

module dock_mesa() {
    difference() {
        union() {
            // Base estável com centro de massa recuado
            translate([-base_x/2, -base_y/2, 0])
                cube([base_x, base_y, base_h]);
            // Berço inclinado a 25°
            translate([0, -6, base_h - 1])
                rotate([angulo, 0, 0]) {
                    // Encosto traseiro ventilado + laterais
                    translate([-(orbe_x/2 + parede), 0, 0])
                        cube([orbe_x + 2*parede, parede + 2.0, 52.0]);
                    // Apoio inferior
                    translate([-(orbe_x/2 + parede), -orbe_z, 0])
                        cube([orbe_x + 2*parede, orbe_z + parede + 2.0, 6.0]);
                    // Abas laterais de retenção
                    for (sx = [-1, 1]) {
                        translate([sx*(orbe_x/2 + parede/2) - parede/2, -orbe_z*0.65, 0])
                            cube([parede, orbe_z*0.65 + parede + 2.0, 34.0]);
                    }
                }
        }
        // Passagem generosa USB-C (14.5 x 8.5 mm) alinhada ao centro inferior do Orbe
        translate([0, -6, base_h - 1])
            rotate([angulo, 0, 0])
                translate([-usbc_slot_x/2, -orbe_z + 2.0, -4.0])
                    cube([usbc_slot_x, usbc_slot_z + 4.0, 14.0]);

        // Canaleta traseira na base para saída limpa do cabo USB-C 20-22 AWG
        translate([-5.0, -18.0, -0.1])
            cube([10.0, base_y/2 + 20.0, 5.5]);

        // 6 fendas de ventilação atrás do Pi Zero 2 W / IP5306
        translate([0, -6, base_h - 1])
            rotate([angulo, 0, 0])
                for (i = [-2.5 : 1 : 2.5]) {
                    translate([i * 10.5 - 1.75, -1.0, 14.0])
                        cube([3.5, parede + 5.0, 28.0]);
                }
    }
}

dock_mesa();
