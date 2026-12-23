// Base Housing + Dual 6806-2RS Bearing Seat + Rotating Turret Hub
include <params.scad>

module mg996r_cutout() {
    cube([servo_body_l + 2*pla_clearance, servo_body_w + 2*pla_clearance, 60], center=true);
    for (sx = [-1, 1], sy = [-1, 1]) {
        translate([sx * servo_hole_dx / 2, sy * servo_hole_dy / 2, 0])
            cylinder(d=m3_insert_d, h=30, center=true);
    }
}

module base_housing() {
    difference() {
        union() {
            // Wide mounting foot
            cylinder(d=base_outer_d, h=6);
            // Main bearing column
            cylinder(d=bearing_od + 2*8, h=base_height);
        }
        // Hollow interior for Base MG996R servo + wiring
        translate([0, 0, -1])
            cylinder(d=bearing_od - 4, h=base_height - 2*bearing_w - 4);

        // Upper 6806-2RS bearing seat
        translate([0, 0, base_height - bearing_w])
            cylinder(d=bearing_od + press_fit_tol, h=bearing_w + 1);

        // Lower 6806-2RS bearing seat (spaced 14mm below upper for axial stiffness)
        translate([0, 0, base_height - 2*bearing_w - 6])
            cylinder(d=bearing_od + press_fit_tol, h=bearing_w + 0.5);

        // Rear cable exit slot
        translate([bearing_od/2, 0, 12])
            cube([30, 16, 14], center=true);

        // 4x M3 base mounting holes (table/board mount)
        for (a = [0:90:270]) {
            rotate([0, 0, a + 45])
                translate([base_outer_d/2 - 10, 0, -1])
                    cylinder(d=m3_clearance_d, h=10);
        }
    }
}

module turret_hub() {
    shaft_d = bearing_id - press_fit_tol;
    shaft_h = 2*bearing_w + 8;
    difference() {
        union() {
            // Central shaft passing through both 6806-2RS bearings
            cylinder(d=shaft_d, h=shaft_h);
            // Turret top plate carrying Shoulder MG996R servo
            translate([0, 0, shaft_h])
                cylinder(d=72, h=6);
            // Shoulder servo U-bracket uprights
            for (sy = [-1, 1]) {
                translate([0, sy * (servo_body_w/2 + link_wall), shaft_h + 22])
                    cube([servo_flange_l + 8, link_wall*2, 40], center=true);
            }
        }
        // Center cable pass-through hole
        translate([0, 0, -1])
            cylinder(d=14, h=shaft_h + 10);
        // Round servo horn pocket on bottom of shaft
        translate([0, 0, -0.5])
            cylinder(d=servo_horn_d + 2*pla_clearance, h=3.5);
        // Shoulder MG996R servo cutout
        translate([0, 0, shaft_h + 26])
            rotate([90, 0, 0])
                mg996r_cutout();
    }
}

// Render preview side by side (comment one out to export individual STL)
base_housing();
translate([135, 0, 0]) turret_hub();
