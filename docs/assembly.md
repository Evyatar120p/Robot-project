# Mechanical Assembly Guide (PLA 3D Prints + Heat-Set Inserts + Bearings)

## 1. Recommended Print Settings (PLA)
- **Layer Height:** `0.20 mm` (use `0.16 mm` for gripper linkages and bearing seats if desired)
- **Walls / Perimeters:** `4` perimeters (essential for strong M3 heat-set insert retention)
- **Infill:**
  - Base (`base_housing`, `turret_hub`): `30%` Gyroid or Cubic for stiffness and stability
  - Arm links (`shoulder`, `elbow`, `wrist`, `gripper`): `20%–25%` Gyroid (lightweight to respect MG996R shoulder torque)
- **Supports:** Tree supports, touching build plate only where needed

---

## 2. Installing M3 Brass Heat-Set Inserts
1. Fit the brass insertion tip onto your soldering iron and set temperature to **200°C–220°C** (for PLA — avoid excessive heat).
2. Align the insert straight over the `Ø4.1 mm` pilot hole and press down gently and vertically.
3. Stop flush with the surface (or `0.2 mm` below) and let it cool for 15 seconds before threading an M3 screw.

---

## 3. Dual `6806-2RS` Base Bearing Assembly
The base uses **2× `6806-2RS` sealed ball bearings** (`ID=30 mm, OD=42 mm, W=7 mm`) to carry the radial and overturning load of the arm so the base MG996R servo only provides rotational torque:
1. Press both bearings into the upper and lower bearing seats inside `base_housing` (light press fit; lightly sand the bore if too tight).
2. Slide the `turret_hub` central shaft (`Ø29.85 mm`) through both bearings.
3. Fasten the round servo horn to the underside pocket of `turret_hub` before securing the Base servo.

---

## 4. Mandatory 90° Servo Centering Before Mounting Horns

> [!WARNING]
> **Never screw servo horns onto the arm before electrically centering every servo to 90°.**
> Mounting a horn at an unknown angle can drive a joint into its mechanical end-stop, stripping gears or cracking printed parts.

1. Wire the NodeMCU and PCA9685 per [docs/wiring.md](wiring.md).
2. Flash `firmware/calibration/servo_center/servo_center.ino`.
3. Power on the system and verify all 6 servos move to neutral (`90°`).
4. Attach each servo horn at the mechanical midpoint of its joint and tighten the center screw.

---

## 5. Recommended Assembly Order
1. **PSU Terminal Safety Cover** → install first before working near AC mains.
2. **Base Housing + 2× `6806-2RS` Bearings + Base Servo (Channel 0)**.
3. **Turret Hub + Shoulder Servo (Channel 1)**.
4. **Shoulder Link (`120 mm`) + Elbow Servo (Channel 2)**.
5. **Elbow Link (`110 mm`) + Wrist Pitch Servo (Channel 3)**.
6. **Wrist Roll Bracket (Channel 4) + Gripper Mechanism (Channel 5)**.
7. **Cable Management:** Leave gentle slack loops at each pivot so servo wires never pull taut across `10°–170°` travel.
