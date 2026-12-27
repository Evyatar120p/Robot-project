# Complete Setup, Slicer Settings, and End-to-End Workflow Guide

This document explains everything needed after running `git clone` or `git pull` on this repository — from installing software and Bambu Studio P2S print presets, to exporting CAD STLs, running kinematics tests, wiring safely, calibrating servos, and flashing the NodeMCU controller.

---

## 1. Clone or Pull the Repository

```powershell
git clone https://github.com/Evyatar120p/Robot-project.git
cd Robot-project
```

To update an existing local copy:

```powershell
git pull origin main
```

---

## 2. Software & Toolchain Setup (Windows)

### A. Python 3.12+ and Python Dependencies
Install Python 3.12 and the required packages (`pytest` for kinematics tests, `pyserial` for USB control, `platformio` for ESP8266 firmware builds):

```powershell
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
py -3.12 -m pip install --upgrade pytest pyserial platformio
```

### B. OpenSCAD (Parametric CAD & STL Export)
Install OpenSCAD (either via `winget` or the portable ZIP):
- Official download: https://openscad.org/downloads.html
- Portable Windows install (no admin prompt required): extract `OpenSCAD-2021.01-x86-64.zip` into `%LOCALAPPDATA%\Programs\OpenSCAD\`.

### C. Bambu Studio (For Bambu Lab P2S Combo)
- Official download: https://bambulab.com/en/download/studio
- In the Setup Wizard, select **`Bambu Lab P2S 0.4 nozzle`** with **`Textured PEI Plate`** and **`PLA`** filament.

---

## 3. Installing the Bambu Lab P2S Print Presets

This repository includes two pre-tuned Bambu Studio process presets in `hardware/slicer/bambu_p2s/`:

| Preset Name | Used For | Wall Loops | Top / Bottom Shells | Infill | Wall Generator | Supports |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **`RobotArm-PLA-Base @BBL P2S`** | `base_housing`, `bearing_spacer`, `turret_hub` | `4` | `5` / `5` | `30%` Gyroid | `Arachne` | `Tree (auto)`, Build plate only |
| **`RobotArm-PLA-Links @BBL P2S`** | `shoulder_link`, `elbow_link`, `wrist`, `gripper` | `4` | `5` / `5` | `20%` Gyroid | `Arachne` | `Tree (auto)`, Build plate only |

### Why These Settings Matter
- **4 Wall Loops (~1.7 mm perimeter):** Provides enough solid PLA around `Ø4.1 mm` holes so M3 brass heat-set inserts grip securely without pulling out.
- **Arachne Wall Generator:** Produces more accurate circular bores for the `6806-2RS` bearings (`OD = 42.0 mm`, printed bore `Ø42.15 mm`).
- **Gyroid Infill (`30%` base / `20%` links):** Isotropic strength against twisting/bending while keeping the moving arm links lightweight for the MG996R shoulder servo (~10 kg·cm stall torque).
- **Tree (auto) + On build plate only:** Cleanly supports the lower servo cavity roof in `base_housing` without putting supports inside the upper bearing bore.

### One-Line Preset Installation (PowerShell)
Run this from the repository root, then restart **Bambu Studio**:

```powershell
Copy-Item "hardware\slicer\bambu_p2s\*.json" "$env:APPDATA\BambuStudio\user\default\process\" -Force
```

After restarting Bambu Studio, both presets appear under **Process → User presets**.

### Filament Recommendation
- **Recommended:** `1.75 mm PLA+` (1 kg spool is more than enough; the full arm uses ~300–400 g including supports).
- **Optional heat-resistant parts:** `PETG` for the PSU terminal safety cover and servo brackets if running long duty cycles.
- **Bearing fit tuning:** If `6806-2RS` bearings feel slightly too tight or loose in `base_housing`, adjust `Quality → X-Y hole compensation` by `±0.1 mm` in Bambu Studio.

---

## 4. Exporting & Inspecting Parametric CAD Parts

All mechanical dimensions live in `hardware/cad/params.scad`. Changing a tolerance or link length there updates every part automatically.

### Exporting Individual STLs via OpenSCAD CLI
All printable STLs are already exported and validated in `hardware/cad/stl/`. To re-export after editing `params.scad` or any model:

```powershell
$scad = "$env:LOCALAPPDATA\Programs\OpenSCAD\openscad-2021.01\openscad.com"

# Base assembly
& $scad --export-format binstl -D part_id=1 -o "hardware/cad/stl/base_housing.stl" "hardware/cad/base_turret.scad"
& $scad --export-format binstl -D part_id=4 -o "hardware/cad/stl/bearing_spacer.stl" "hardware/cad/base_turret.scad"
& $scad --export-format binstl -D part_id=2 -o "hardware/cad/stl/turret_hub.stl" "hardware/cad/base_turret.scad"

# Arm links, brackets & gripper
& $scad --export-format binstl -D part_id=1 -o "hardware/cad/stl/shoulder_link.stl" "hardware/cad/arm_links.scad"
& $scad --export-format binstl -D part_id=2 -o "hardware/cad/stl/elbow_link.stl" "hardware/cad/arm_links.scad"
& $scad --export-format binstl -D part_id=3 -o "hardware/cad/stl/servo_clevis_bracket.stl" "hardware/cad/arm_links.scad"
& $scad --export-format binstl -D part_id=4 -o "hardware/cad/stl/gripper_finger_left.stl" "hardware/cad/arm_links.scad"
& $scad --export-format binstl -D part_id=5 -o "hardware/cad/stl/gripper_finger_right.stl" "hardware/cad/arm_links.scad"

# PSU safety cover & electronics tray
& $scad --export-format binstl -D part_id=1 -o "hardware/cad/stl/psu_terminal_safety_cover.stl" "hardware/cad/enclosures.scad"
& $scad --export-format binstl -D part_id=2 -o "hardware/cad/stl/electronics_tray.stl" "hardware/cad/enclosures.scad"
```

> **Tip:** To inspect how the 3 base parts fit together before printing, open `hardware/cad/stl/base_assembly_cutaway.stl` (half-cutaway) or `hardware/cad/stl/base_assembly_preview.stl` (full assembly), generated from `hardware/cad/base_assembly_preview.scad`.

---

## 5. Running the Kinematics Unit Tests

Verify the analytical forward/inverse kinematics (`software/kinematics.py`) match the CAD link lengths (`base = 85 mm`, `L1 = 120 mm`, `L2 = 110 mm`, `L3 = 75 mm`) and firmware soft limits:

```powershell
py -3.12 -m pytest software/test_kinematics.py -v
```

Expected result: **`7 passed`**.

---

## 6. Electrical Safety, Wiring, and Servo Calibration

Follow [docs/wiring.md](wiring.md) strictly before powering anything on:
1. **230V AC Safety:** Verify the metal PSU label reads **5V / 10A**, connect a grounded 3-wire AC cord (`PE` to chassis), and measure `5.0V ± 0.1V` DC with a multimeter before connecting logic boards.
2. **Power Rail:** Use **16–18 AWG** wire (never Dupont jumpers) from the PSU to the PCA9685 `V+` / `GND` screw terminal, and solder a **`1000µF / 16V`** electrolytic capacitor on `C2` (double-checking polarity!).
3. **Logic Wiring:** Connect NodeMCU `3V3 → VCC`, `GND → GND`, `D2 (GPIO4) → SDA`, `D1 (GPIO5) → SCL`, and optionally `D5 (GPIO14) → OE`.
4. **Mandatory 90° Centering:** Flash `firmware/calibration/servo_center/servo_center.ino` and center all 6 MG996R servos to `90°` **before** screwing on any servo horns.

---

## 7. Building & Flashing the NodeMCU Controller

Build and upload the main firmware from `firmware/nodemcu_arm_controller/`:

```powershell
cd firmware/nodemcu_arm_controller
pio run
pio run -t upload
pio device monitor -b 115200
```

Once booted:
- **Wi-Fi Web UI:** Connect to Wi-Fi network **`RobotArm-AP`** (password `12345678`) and open **`http://192.168.4.1`** in your phone or PC browser.
- **Serial JSON API (115200 baud):** Send newline-delimited JSON commands from Python or Serial Monitor:
  ```json
  {"cmd":"move","angles":[90,75,60,80,90,60],"speed":45}
  {"cmd":"home"}
  {"cmd":"stop"}
  ```

---

## 8. Mechanical Assembly Order

Follow [docs/assembly.md](assembly.md) in this sequence:
1. Print and install the PSU terminal safety cover (`enclosures.scad`).
2. Press M3 brass heat-set inserts at `200°C–220°C` into `base_housing` and links.
3. Drop in lower `6806-2RS` bearing → `bearing_spacer` (`4 mm`) → upper `6806-2RS` bearing into `base_housing`.
4. Mount the centered Base MG996R (Channel 0) from underneath, then slide `turret_hub` through both bearings and fasten the round servo horn.
5. Assemble Shoulder (Ch 1) → Elbow (Ch 2) → Wrist Pitch (Ch 3) → Wrist Roll (Ch 4) → Gripper (Ch 5), leaving gentle wire slack at every joint.
