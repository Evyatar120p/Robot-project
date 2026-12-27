// Safety Cover for 5V/10A Metal PSU 230V AC Terminals + Electronics Tray
include <params.scad>

// Typical S-50-5 / 5V 10A metal switching PSU cross-section (verify with calipers before printing!)
psu_w = 98.0;
psu_h = 38.0;
psu_cover_depth = 34.0;
wall = 3.0;

module psu_terminal_safety_cover() {
    difference() {
        cube([psu_w + 2*wall, psu_cover_depth, psu_h + 2*wall]);
        // Hollow cavity slipping over terminal end of PSU
        translate([wall, -1, wall])
            cube([psu_w, psu_cover_depth - wall + 1, psu_h]);
        // 230V AC cord exit (left side) with cable-tie strain relief slots
        translate([18, psu_cover_depth - wall - 1, psu_h/2])
            rotate([-90, 0, 0])
                cylinder(d=9.5, h=wall + 3);
        // 5V 16-18 AWG DC output exit (right side)
        translate([psu_w - 18, psu_cover_depth - wall - 1, psu_h/2])
            rotate([-90, 0, 0])
                cylinder(d=8.0, h=wall + 3);
        // Side M3 mounting screw slots to match PSU case holes
        for (sx = [0, psu_w + wall]) {
            translate([sx - 1, 12, psu_h/2])
                rotate([0, 90, 0])
                    cylinder(d=m3_clearance_d, h=wall + 2);
        }
    }
}

module electronics_tray() {
    // Holds NodeMCU (58x31mm) + PCA9685 (62x25mm) side-by-side with M3 standoffs
    tray_l = 92;
    tray_w = 78;
    difference() {
        union() {
            cube([tray_l, tray_w, 3]);
            // PCA9685 mounting standoffs (56 x 19 mm hole pattern)
            for (x = [14, 70], y = [12, 31]) {
                translate([x, y, 3]) cylinder(d=7, h=5);
            }
            // NodeMCU mounting standoffs (52 x 25 mm hole pattern)
            for (x = [16, 68], y = [44, 69]) {
                translate([x, y, 3]) cylinder(d=7, h=5);
            }
        }
        // Standoff M3 heat-set insert holes
        for (x = [14, 70], y = [12, 31]) {
            translate([x, y, 2]) cylinder(d=m3_insert_d, h=7);
        }
        for (x = [16, 68], y = [44, 69]) {
            translate([x, y, 2]) cylinder(d=m3_insert_d, h=7);
        }
    }
}

// Select part via CLI: -D part_id=1 (psu_terminal_safety_cover) | 2 (electronics_tray) | 0 (all)
part_id = 0;

if (part_id == 1) {
    psu_terminal_safety_cover();
} else if (part_id == 2) {
    electronics_tray();
} else {
    psu_terminal_safety_cover();
    translate([120, 0, 0]) electronics_tray();
}
