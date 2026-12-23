// Parametric dimensions for 5-DOF + Gripper MG996R Robotic Arm (PLA)
// All units in millimeters (mm)

$fn = 64;

// --- PLA Print Tolerances ---
pla_clearance = 0.25;
press_fit_tol = 0.15;

// --- M3 Hardware & Brass Heat-Set Inserts ---
m3_clearance_d = 3.3;
m3_insert_d = 4.1;      // Standard M3 brass heat-set insert hole in PLA
m3_insert_depth = 5.5;

// --- 6806-2RS Sealed Ball Bearing (x2 in base) ---
bearing_id = 30.0;
bearing_od = 42.0;
bearing_w = 7.0;

// --- MG996R Standard RC Servo ---
servo_body_l = 40.7;
servo_body_w = 19.8;
servo_body_h = 42.9;
servo_flange_l = 54.0;
servo_hole_dx = 49.5;   // Center-to-center length between mounting holes
servo_hole_dy = 10.0;   // Center-to-center width between mounting holes
servo_shaft_offset = 10.0; // From body edge to output spline center
servo_horn_d = 20.0;    // Standard round horn diameter

// --- Arm Link Geometry (matched to software/kinematics.py) ---
base_outer_d = 120.0;
base_wall = 4.0;
base_height = 52.0;

shoulder_len = 120.0;   // Pivot-to-pivot (compact for MG996R torque)
elbow_len = 110.0;      // Pivot-to-pivot
wrist_len = 75.0;       // Wrist pitch pivot to gripper tip

link_wall = 4.0;
link_width = 30.0;
