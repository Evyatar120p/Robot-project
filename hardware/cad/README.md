# קבצי CAD להדפסת תלת-ממד (PLA)

הקבצים בתיקייה זו נכתבו ב-**OpenSCAD** בצורה פרמטרית ומותאמים לציוד שלך:
- מנועי סרוו **MG996R**
- **2× מיסבי `6806-2RS`** (`ID=30 mm, OD=42 mm, W=7 mm`)
- **אינסרטים מפליז M3** (`Ø4.1 mm`) וברגי `M3`
- מרווחי הרכבה מותאמים ל-**PLA** (`0.25 mm`)

## רשימת קבצים
- `params.scad` — כל המידות והפרמטרים במקום אחד (שינוי כאן מעדכן את כל החלקים).
- `base_turret.scad` — בסיס הזרוע (`base_housing`) וצריח הסיבוב עם מושבים לשני מיסבי `6806-2RS` (`turret_hub`).
- `arm_links.scad` — זרוע כתף (`120 mm`), זרוע מרפק (`110 mm`), תושבת U לסרוו (`servo_clevis_bracket`) ואצבעות צבת (`gripper_finger`).
- `enclosures.scad` — מכסה בטיחות להדקי ה-230V של ספק הכוח (`psu_terminal_safety_cover`) ומגש הרכבה ל-NodeMCU + PCA9685 (`electronics_tray`).

> **חשוב לפני הדפסת `psu_terminal_safety_cover`:** מדוד עם קליבר/סרגל את רוחב וגובה מארז המתכת של הספק שלך ועדכן את `psu_w` ו-`psu_h` ב-`enclosures.scad` במידת הצורך.

## ייצוא ל-STL
פתח כל קובץ ב-OpenSCAD (או לאחר התקנת Python 3.12+ והפעלת התוסף **CAD and Simulation**), בחר מודול יחיד → לחץ `F6` (Render) → `File > Export > Export as STL`.
