// Assembled preview of the 3 base parts: base_housing + bearing_spacer + turret_hub
// Note: For visualization only — print each part individually from hardware/cad/stl/!
use <base_turret.scad>
include <params.scad>

// mode = 0: full assembled | mode = 1: half-cutaway (to see bearing_spacer & shaft inside)
mode = 0;

module base_assembly_3parts() {
    // 1. Base housing at z = 0..66 (bearing shelf lip_z = 48)
    base_housing();

    // 2. 4mm bearing spacer between lower (48..55) and upper (59..66) 6806-2RS bearings
    translate([0, 0, 48 + bearing_w])
        bearing_spacer();

    // 3. Turret hub (shaft_h = 22mm) passing through both bearings (z = 44..66)
    //    Top plate sits at z = 66.5 (0.5mm clearance above housing top)
    translate([0, 0, 44.5])
        turret_hub();
}

if (mode == 1) {
    difference() {
        base_assembly_3parts();
        translate([-100, -100, -1]) cube([200, 100, 150]);
    }
} else {
    base_assembly_3parts();
}
