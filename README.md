# Robot Project — 5-DOF Robotic Arm + Gripper (6× MG996R)

זרוע רובוטית שולחנית בעלת **5 דרגות חופש + צבת (Gripper)** המבוססת על **6 מנועי סרוו MG996R**, בקר PWM **PCA9685**, בקר ראשי **LOLIN NodeMCU (ESP8266)** עם ממשק שליטה אלחוטי בדפדפן (Wi-Fi Web UI), וחלקים מכניים פרמטריים להדפסת תלת-ממד ב-**PLA**.

## חומרה וציוד (BOM)
המלאי המלא מתועד ב-[robotic-arm-equipment-inventory-2026-12-23-d0122a5e.pdf](robotic-arm-equipment-inventory-2026-12-23-d0122a5e.pdf):
- **6×** מנועי סרוו `MG996R` (180°)
- **1×** בקר סרוו `PCA9685` (16 ערוצים, I2C) + 2 לגיבוי
- **1×** `LOLIN NodeMCU (ESP8266MOD)` — בקר ראשי (Wi-Fi Web UI + Serial)
- **1×** `Arduino Nano (USB-C)` — תמיכה משנית (שלב המשך)
- **1×** ספק כוח ממותג `5V / 10A` במארז מתכת + כבל 230V מוארק
- **1–2×** קבלים אלקטרוליטיים `1000µF / 16V` לייצוב קו הסרוואים
- **2×** מיסבים כדוריים `6806-2RS` (`ID=30mm, OD=42mm, W=7mm`) לבסיס הזרוע
- ברגי `M3` + אינסרטים מפליז לחיבור חלקי PLA
- נוריות `LED` + נגדים לחיווי מצב, ומודול ממסר `5V` (אופציונלי)

## מבנה המאגר
```text
Robot-project/
├── docs/
│   ├── wiring.md                    # מדריך חיווט, פינים ובטיחות חשמל
│   └── assembly.md                  # מדריך הרכבה מכנית, אינסרטים ואיפוס סרוואים
├── firmware/
│   ├── calibration/servo_center/    # קושחת בדיקת ספסל ואיפוס ל-90° לפני הרכבה
│   └── nodemcu_arm_controller/      # קושחה ראשית ל-NodeMCU (Web UI + Easing + Serial JSON)
├── hardware/
│   └── cad/                         # מודלי CAD פרמטריים (STEP / STL להדפסה ב-PLA)
├── software/
│   ├── kinematics.py                # קינמטיקה ישירה והפוכה (FK / IK)
│   └── test_kinematics.py           # בדיקות יחידה (pytest)
└── robotic-arm-equipment-inventory-2026-12-23-d0122a5e.pdf
```

## התחלה מהירה
1. קרא קודם את [מדריך החיווט והבטיחות](docs/wiring.md) ואמת מתח `5.0V` בספק בעזרת רב-מודד לפני חיבור רכיבים.
2. צרוב את `firmware/calibration/servo_center/` על ה-NodeMCU ומרכז את כל 6 הסרוואים ל-`90°` **לפני** הברגת זרועות הסרוו.
3. הדפס את חלקי ה-STL שבתיקיית `hardware/cad/stl/` ופעל לפי [מדריך ההרכבה](docs/assembly.md).
4. צרוב את `firmware/nodemcu_arm_controller/`, התחבר לרשת ה-Wi-Fi של הזרוע ופתח את ממשק השליטה בדפדפן.
