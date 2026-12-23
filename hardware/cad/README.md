# Parametric CAD Files for 3D Printing (PLA)

All parts in this directory are written in **OpenSCAD** and parameterized for your exact hardware:
- **6× `MG996R`** standard RC servos
- **2× `6806-2RS`** sealed ball bearings (`ID=30 mm, OD=42 mm, W=7 mm`)
- **M3 brass heat-set inserts** (`Ø4.1 mm` pilot holes) and `M3` fasteners
- **PLA print clearances** (`0.25 mm` clearance, `0.15 mm` press-fit allowance)

## Files
- `params.scad` — Central dimension and tolerance table (editing here updates every part).
- `base_turret.scad` — Heavy base (`base_housing`) with dual `6806-2RS` bearing seats and rotating turret (`turret_hub`).
- `arm_links.scad` — Lightened shoulder link (`120 mm`), elbow link (`110 mm`), servo U-bracket (`servo_clevis_bracket`), and gripper fingers (`gripper_finger`).
- `enclosures.scad` — 230V AC terminal safety cover (`psu_terminal_safety_cover`) and electronics mounting tray (`electronics_tray`) for NodeMCU + PCA9685.

> **Before printing `psu_terminal_safety_cover`:** Measure your metal PSU enclosure width and height with calipers and adjust `psu_w` and `psu_h` in `enclosures.scad` if needed.

## Exporting to STL
Open any `.scad` file in OpenSCAD (or render via the **CAD and Simulation** plugin once Python 3.12+ is installed), isolate a single module, press `F6` (Render), and choose `File > Export > Export as STL`.
