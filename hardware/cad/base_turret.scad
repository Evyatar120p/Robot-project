// Base Housing + Dual 6806-2RS Bearing Bore + Concentric MG996R Base Servo Mount + Turret Hub
include <params.scad>

// MG996R output shaft is 10mm from one end of the 40.7mm body -> body center offset = 10.35mm
servo_center_offset = servo_body_l/2 - servo_shaft_offset;

module mg996r_mount_cutout(cut_h = 60) {
    // Centered on the servo OUTPUT SHAFT at (0, 0)
    translate([servo_center_offset, 0, 0]) {
        cube([servo_body_l + 2*pla_clearance, servo_body_w + 2*pla_clearance, cut_h], center=true);
        for (sx = [-1, 1], sy = [-1, 1]) {
            translate([sx * servo_hole_dx / 2, sy * servo_hole_dy / 2, 0])
                cylinder(d=m3_insert_d, h=cut_h, center=true);
        }
    }
}

module base_housing() {
    foot_od = 136.0;          // Wide stable mounting foot
    col_od = 88.0;            // R=44mm > 39.35mm servo flange reach -> solid >=4.6mm wall everywhere
    col_h = 66.0;             // Total height: 36mm servo cavity + 12mm shelf/lip + 18mm dual bearing bore
    bearing_bore_h = 2*bearing_w + 4.0; // Two 6806-2RS (7+7mm) + 4mm printed spacer = 18mm
    lip_z = col_h - bearing_bore_h;     // Bearing support shoulder at z = 48mm
    servo_shelf_z = 36.0;     // Mounting shelf for Base MG996R flange (bolts from underneath)

    difference() {
        union() {
            // Wide stable mounting foot (136mm diameter, 6mm thick)
            cylinder(d=foot_od, h=6.0);
            // Central bearing + servo column
            cylinder(d=col_od, h=col_h);
            // 4x structural triangular gusset ribs at 45/135/225/315 deg (clear of cable tunnel at 180 deg)
            for (a = [45:90:315]) {
                rotate([0, 0, a])
                    translate([col_od/2 - 2, 0, 6])
                        rotate([90, 0, 0])
                            linear_extrude(height=5, center=true)
                                polygon(points=[[0, 0], [22, 0], [0, 24]]);
            }
        }

        // 1. Top precision bore for 2x 6806-2RS bearings (drop-in from top with 4mm spacer)
        translate([0, 0, lip_z])
            cylinder(d=bearing_od + press_fit_tol, h=bearing_bore_h + 1);

        // 2. Central clearance bore through bearing shoulder (36mm -> clears 30mm inner race!)
        translate([0, 0, servo_shelf_z - 1])
            cylinder(d=36.0, h=(lip_z - servo_shelf_z) + 2);

        // 3. Lower cavity for Base MG996R servo (open from bottom up to servo mounting shelf)
        translate([servo_center_offset, 0, -1])
            linear_extrude(height=servo_shelf_z + 1)
                translate([-servo_flange_l/2 - 2, -13])
                    square([servo_flange_l + 4, 26]);

        // 4. Concentric MG996R flange mounting holes (M3 brass inserts in shelf from z=36..45)
        translate([servo_center_offset, 0, servo_shelf_z])
            for (sx = [-1, 1], sy = [-1, 1]) {
                translate([sx * servo_hole_dx / 2, sy * servo_hole_dy / 2, -1])
                    cylinder(d=m3_insert_d, h=10);
            }

        // 5. Clean rear cable exit tunnel at -X (starts ABOVE the 6mm foot so foot stays intact)
        translate([-col_od/2 - 2, 0, 14])
            rotate([0, 90, 0])
                hull() {
                    translate([-3, -5, 0]) cylinder(d=8, h=35);
                    translate([-3,  5, 0]) cylinder(d=8, h=35);
                    translate([ 4, -5, 0]) cylinder(d=8, h=35);
                    translate([ 4,  5, 0]) cylinder(d=8, h=35);
                }

        // 6. 4x M3 table/board mounting holes on the foot (at 0/90/180/270 deg, clear of ribs)
        for (a = [0:90:270]) {
            rotate([0, 0, a])
                translate([foot_od/2 - 11, 0, -1])
                    cylinder(d=m3_clearance_d, h=10);
        }
    }
}

module bearing_spacer() {
    // 4mm outer-race spacer between the two 6806-2RS bearings
    difference() {
        cylinder(d=bearing_od - 0.3, h=4.0);
        translate([0, 0, -1]) cylinder(d=37.0, h=6.0);
    }
}

module turret_hub() {
    shaft_d = bearing_id - press_fit_tol;
    shaft_h = 2*bearing_w + 4.0 + 4.0; // Passes through both bearings + spacer + 4mm clearance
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
                mg996r_mount_cutout(60);
    }
}

// Select part via CLI: -D part_id=1 (base_housing) | 2 (turret_hub) | 3 (base_housing cross-section) | 4 (bearing_spacer) | 0 (all)
part_id = 0;

if (part_id == 1) {
    base_housing();
} else if (part_id == 2) {
    turret_hub();
} else if (part_id == 3) {
    difference() {
        base_housing();
        translate([-100, -100, -1]) cube([200, 100, 100]);
    }
} else if (part_id == 4) {
    bearing_spacer();
} else {
    base_housing();
    translate([145, 0, 0]) turret_hub();
}
