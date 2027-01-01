# Robot Project — 5-DOF Robotic Arm + Gripper (6× MG996R)

A desktop **5-DOF + Gripper** robotic arm built around **6× MG996R servos**, a **PCA9685** 16-channel I2C PWM driver, a **LOLIN NodeMCU (ESP8266)** main controller with a built-in Wi-Fi Web UI, and custom parametric **PLA** 3D-printed parts.

## Bill of Materials (BOM)
Full photographed inventory is documented in [robotic-arm-equipment-inventory-2026-12-23-d0122a5e.pdf](robotic-arm-equipment-inventory-2026-12-23-d0122a5e.pdf):
- **6×** `MG996R` standard RC servos (180°)
- **1×** `PCA9685` 16-channel I2C PWM servo driver (+ 2 spares)
- **1×** `LOLIN NodeMCU (ESP8266MOD)` — primary controller (Wi-Fi Web UI + Serial JSON)
- **1×** `Arduino Nano (USB-C)` — optional secondary controller
- **1×** `5V / 10A` metal-enclosed AC–DC switching power supply + grounded 230V AC cord
- **1–2×** `1000µF / 16V` radial electrolytic capacitors for servo rail decoupling
- **2×** `6806-2RS` sealed ball bearings (`ID=30 mm, OD=42 mm, W=7 mm`) for the rotating base turret
- `M3` screws, nuts, and brass heat-set inserts for PLA joints
- Status `LEDs` + resistors, and optional `5V` single-channel relay module

## Repository Structure
```text
Robot-project/
├── .agents/
│   └── skills/                      # Project AI skills (CAD/3D, PlatformIO/ESP8266, Firebase, Three.js, Robotics)
├── docs/
│   ├── SETUP_AND_WORKFLOW.md        # Complete post-pull setup, slicer presets, and workflow guide
│   ├── wiring.md                    # Pinout, power wiring, and electrical safety guide
│   └── assembly.md                  # PLA print settings, heat-set inserts, and assembly guide
├── firmware/
│   ├── calibration/servo_center/    # Bench test & 90° centering utility (before mounting horns)
│   └── nodemcu_arm_controller/      # Main NodeMCU firmware (Web UI + smooth motion + Serial JSON)
├── hardware/
│   ├── cad/                         # CAD models: Taarun666 6-Axis STLs/STEP (github.com/Taarun666/6-axis-robotic-arm) + custom OpenSCAD
│   └── slicer/bambu_p2s/            # Ready-to-use Bambu Studio P2S process presets (.json)
├── software/
│   ├── kinematics.py                # Analytical forward & inverse kinematics (FK / IK)
│   └── test_kinematics.py           # Unit tests (pytest)
├── PROJECT_STATUS.md                # Shared status, completed tasks & handoff board
└── robotic-arm-equipment-inventory-2026-12-23-d0122a5e.pdf
```

## Quick Start
Start with the full step-by-step guide in **[docs/SETUP_AND_WORKFLOW.md](docs/SETUP_AND_WORKFLOW.md)** (covers toolchain installation, Bambu Studio P2S presets, STL export, testing, wiring, calibration, and flashing).

Summary:
1. Read [docs/wiring.md](docs/wiring.md) and verify `5.0V` output on the PSU with a multimeter before connecting any electronics.
2. Flash `firmware/calibration/servo_center/` to the NodeMCU and center all 6 servos to `90°` **before** attaching servo horns.
3. Install the Bambu Studio P2S presets from `hardware/slicer/bambu_p2s/`, print the parts in `hardware/cad/stl/`, and follow [docs/assembly.md](docs/assembly.md).
4. Flash `firmware/nodemcu_arm_controller/`, connect to the `RobotArm-AP` Wi-Fi network, and open `http://192.168.4.1` in your browser.
