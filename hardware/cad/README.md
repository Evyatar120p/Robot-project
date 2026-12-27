# Parametric CAD Files for 3D Printing (PLA)

All parts in this directory are written in **OpenSCAD** and parameterized for your exact hardware:
- **6× `MG996R`** standard RC servos
- **2× `6806-2RS`** sealed ball bearings (`ID=30 mm, OD=42 mm, W=7 mm`)
- **M3 brass heat-set inserts** (`Ø4.1 mm` pilot holes) and `M3` fasteners
- **PLA print clearances** (`0.25 mm` clearance, `0.15 mm` press-fit allowance)

## Files
- `params.scad` — Central dimension and tolerance table (editing here updates every part).
- `base_turret.scad` — Heavy base (`base_housing`), `4 mm` bearing spacer (`bearing_spacer`), and rotating turret (`turret_hub`).
- `arm_links.scad` — Lightened shoulder link (`120 mm`), elbow link (`110 mm`), servo U-bracket (`servo_clevis_bracket`), and gripper fingers (`gripper_finger`).
- `enclosures.scad` — 230V AC terminal safety cover (`psu_terminal_safety_cover`) and electronics mounting tray (`electronics_tray`) for NodeMCU + PCA9685.
- `base_assembly_preview.scad` — Visualization-only assembly of `base_housing` + `bearing_spacer` + `turret_hub` (`mode=0` full, `mode=1` half-cutaway).

## Exported STLs (`stl/`)
All printable parts are pre-exported and mesh-validated (watertight, outward normals, single shell) in `stl/`:
- **Base assembly (`RobotArm-PLA-Base`):** `base_housing.stl` (×1), `bearing_spacer.stl` (×1), `turret_hub.stl` (×1)
- **Arm & gripper (`RobotArm-PLA-Links`):** `shoulder_link.stl` (×1–2), `elbow_link.stl` (×1–2), `servo_clevis_bracket.stl` (×3), `gripper_finger_left.stl` (×1), `gripper_finger_right.stl` (×1)
- **Safety & electronics (`RobotArm-PLA-Base`):** `psu_terminal_safety_cover.stl` (×1), `electronics_tray.stl` (×1)
- **Visualization only (do not print as one piece):** `base_assembly_preview.stl`, `base_assembly_cutaway.stl`

> **Before printing `psu_terminal_safety_cover.stl`:** Measure your metal PSU enclosure width and height with calipers and adjust `psu_w` (`98 mm`) and `psu_h` (`38 mm`) in `enclosures.scad` if needed.

## Exporting to STL
All `.scad` files support `-D part_id=<N>` for batch CLI export (see [docs/SETUP_AND_WORKFLOW.md](../../docs/SETUP_AND_WORKFLOW.md)), or open any `.scad` file in OpenSCAD, press `F6` (Render), and choose `File > Export > Export as STL`.
