# Wiring, Power Distribution, and Electrical Safety Guide

> [!CAUTION]
> **230V AC Mains Safety:** The metal-enclosed switching power supply connects directly to AC mains.
> - Confirm the label on the PSU is rated **5V / 10A** before plugging it in.
> - Use a grounded 3-wire AC cord with **Protective Earth (PE, green/yellow)** firmly attached to the `⏚` chassis terminal.
> - **Never touch the AC terminals while powered**, and install the 3D-printed `psu_terminal_safety_cover` from `hardware/cad/enclosures.scad` before regular use.
> - Measure the DC output (`+V` / `-V`) with a multimeter **before** connecting the PCA9685 or NodeMCU and confirm `5.0V ± 0.1V` (adjust with `+V ADJ` trimpot if needed).

---

## 1. Logic Wiring — NodeMCU (ESP8266) ↔ PCA9685

| NodeMCU (ESP8266) | GPIO | PCA9685 | Notes |
| :--- | :--- | :--- | :--- |
| `3V3` | — | `VCC` | 3.3V logic power for PCA9685 (do **not** confuse with `V+`) |
| `GND` | — | `GND` | Common ground required between MCU, PCA9685, and PSU |
| `D2` | `GPIO4` | `SDA` | I2C Data |
| `D1` | `GPIO5` | `SCL` | I2C Clock |
| `D5` *(optional)* | `GPIO14` | `OE` | Output Enable (`LOW` = active, `HIGH` = instant PWM cutoff) |

---

## 2. Servo Power Rail (`5V / 10A`) & Decoupling Capacitor

1. **Use heavy-gauge wire (`16–18 AWG`):** Connect `+V` and `-V` from the `5V / 10A` PSU directly to the green screw terminal (`V+` and `GND`) on the **PCA9685**.
   - **Do NOT use Dupont jumper wires** for the main 10A power rail.
2. **Bulk decoupling capacitor (`1000µF / 16V`):**
   - Solder one `1000µF / 16V` electrolytic capacitor onto the `C2` footprint on the PCA9685 board.
   - **Check polarity twice:** long lead (`+`) to `+`, white stripe / short lead (`-`) to `-`.
3. **Powering the NodeMCU:**
   - During development: via USB cable from your PC (ensure `GND` is shared with the PCA9685).
   - Standalone operation: feed `5V` from the PSU to `VIN` and `GND` on the NodeMCU (avoid connecting USB and `VIN` simultaneously unless your board has a protection diode).

---

## 3. PCA9685 Servo Channel Map

| PCA9685 Channel | Joint | Motion | Home Angle | Recommended Soft Limits |
| :---: | :--- | :--- | :---: | :---: |
| **0** | `Base` | Base rotation (Yaw) | `90°` | `10° – 170°` |
| **1** | `Shoulder` | Lower arm pitch | `90°` | `20° – 160°` |
| **2** | `Elbow` | Upper arm pitch | `90°` | `15° – 165°` |
| **3** | `Wrist Pitch` | Wrist tilt | `90°` | `15° – 165°` |
| **4** | `Wrist Roll` | Wrist rotation | `90°` | `10° – 170°` |
| **5** | `Gripper` | Open / Close jaws | `90°` | `40° – 130°` *(calibrate to gripper)* |

> **Servo plug orientation on the PCA9685:**
> - **Brown / Black** → `GND` (bottom row)
> - **Red** → `V+` (middle row)
> - **Orange / Yellow** → `PWM` (top row)

---

## 4. Status LEDs (Optional)

Connect each LED in series with a `220Ω–330Ω` resistor to `GND`:
- `D6 (GPIO12)` → Green LED: System ready / Wi-Fi AP active
- `D7 (GPIO13)` → Yellow/Blue LED: Arm in motion

---

## 5. Pre-Power-On Checklist
- [ ] PSU label verified as `5V / 10A` and AC earth (`PE`) is connected.
- [ ] Multimeter reads `5.0V` on PSU DC output with no load.
- [ ] `1000µF` capacitor polarity on PCA9685 double-checked.
- [ ] Continuity test confirms no short between `V+` and `GND` (with power unplugged).
- [ ] PCA9685 `VCC` is connected to NodeMCU `3V3` (not `5V`).
