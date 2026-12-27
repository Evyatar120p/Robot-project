// Parametric Arm Links: Shoulder Link (120mm), Elbow Link (110mm), Wrist & Gripper
include <params.scad>

module lightened_link(length_mm) {
    difference() {
        hull() {
            cylinder(d=link_width, h=link_wall*2);
            translate([length_mm, 0, 0])
                cylinder(d=link_width, h=link_wall*2);
        }
        // Weight-reduction truss cutouts (keeps PLA light for MG996R torque)
        for (x = [28 : 24 : length_mm - 28]) {
            translate([x, 0, -1])
                cylinder(d=14, h=link_wall*2 + 2);
        }
        // Pivot A: Servo horn mount
        translate([0, 0, -1]) cylinder(d=m3_clearance_d, h=link_wall*2 + 2);
        for (a = [0:90:270]) {
            rotate([0, 0, a])
                translate([7.5, 0, -1])
                    cylinder(d=2.2, h=link_wall*2 + 2);
        }
        // Pivot B: M3 brass heat-set insert boss
        translate([length_mm, 0, -1])
            cylinder(d=m3_insert_d, h=link_wall*2 + 2);
    }
}

module servo_clevis_bracket() {
    // Compact U-bracket for Elbow / Wrist Pitch / Wrist Roll MG996R
    difference() {
        cube([servo_flange_l + 6, servo_body_w + 2*link_wall, 28], center=true);
        cube([servo_body_l + 2*pla_clearance, servo_body_w + 2*pla_clearance, 32], center=true);
        for (sx = [-1, 1], sy = [-1, 1]) {
            translate([sx * servo_hole_dx/2, sy * servo_hole_dy/2, 0])
                cylinder(d=m3_insert_d, h=32, center=true);
        }
    }
}

module gripper_finger() {
    // Print x2 for parallel/scissor gripper driven by Channel 5 MG996R
    difference() {
        linear_extrude(height=6)
            polygon(points=[
                [0, -8], [16, -8], [52, -4], [58, 2],
                [52, 8], [16, 6], [0, 8]
            ]);
        // Pivot hole
        translate([6, 0, -1]) cylinder(d=m3_clearance_d, h=8);
        // Linkage hole
        translate([16, 0, -1]) cylinder(d=m3_clearance_d, h=8);
    }
}

// Select part via CLI: -D part_id=1 (shoulder_link) | 2 (elbow_link) | 3 (servo_clevis_bracket) | 4 (gripper_finger_left) | 5 (gripper_finger_right) | 0 (all)
part_id = 0;

if (part_id == 1) {
    lightened_link(shoulder_len);
} else if (part_id == 2) {
    lightened_link(elbow_len);
} else if (part_id == 3) {
    translate([0, 0, 14]) servo_clevis_bracket();
} else if (part_id == 4) {
    gripper_finger();
} else if (part_id == 5) {
    mirror([0, 1, 0]) gripper_finger();
} else {
    // Layout preview
    lightened_link(shoulder_len);
    translate([0, 42, 0]) lightened_link(elbow_len);
    translate([0, 88, 14]) servo_clevis_bracket();
    translate([80, 88, 0]) gripper_finger();
    translate([80, 110, 0]) mirror([0, 1, 0]) gripper_finger();
}
