# Robot Project — סטטוס פרויקט, משימות וסקילים

> לוח תיאום משותף עבור **Manager**, **PLANER** ו-**STL**.
> יש לעדכן קובץ זה בסיום כל משימה כדי שכל הסוכנים יהיו מסונכרנים.

---

## 1. מה בוצע (Done)
- [x] **מבנה פרויקט ותיעוד:** קיימים מדריכים מלאים ([README.md](README.md), [docs/SETUP_AND_WORKFLOW.md](docs/SETUP_AND_WORKFLOW.md), [docs/wiring.md](docs/wiring.md), [docs/assembly.md](docs/assembly.md)).
- [x] **קושחה ותוכנה:**
  - קושחת כיול ל-90° (`firmware/calibration/servo_center/servo_center.ino`).
  - קושחת בקר ראשית ל-NodeMCU עם Web UI ו-Serial JSON (`firmware/nodemcu_arm_controller/`).
  - קינמטיקה (`software/kinematics.py`) ובדיקות יחידה (`software/test_kinematics.py`).
- [x] **תכנון CAD ופריסטים למדפסת:**
  - מודלים פרמטריים ב-OpenSCAD (`params.scad`, `base_turret.scad`, `arm_links.scad`, `enclosures.scad`).
  - פריסטים מוכנים ל-Bambu Studio P2S (`hardware/slicer/bambu_p2s/`).
  - ייצוא ראשוני ב-`hardware/cad/stl/`: `base_housing.stl`, `base_housing.3mf`, `bearing_spacer.stl`.
- [x] **סקילים של הפרויקט (2026-12-27):** הותקנו סקילים ייעודיים ל-OpenSCAD ולהדפסת תלת-ממד תחת `.agents/skills/`.
- [x] **סדר וארגון קבצים (2026-12-27):** נבדק עץ התיקיות ו-`.gitignore`, ועודכן `README.md`.

---

## 2. מה בתהליך (In Progress)
- [ ] **STL:** ייצוא, בדיקת מרווחים (clearances) ואימות מודלים מ-OpenSCAD ל-STL/3MF עבור מדפסת Bambu Lab P2S.
- [ ] **PLANER:** תכנון סדר העבודה והאבני דרך להדפסה, חיווט, כיול והרכבה.

---

## 3. מה עוד צריך לעשות (To-Do)
### א. CAD והדפסת תלת-ממד (STL + Bambu P2S)
- [ ] לייצא את שאר חלקי ה-STL החסרים ל-`hardware/cad/stl/` (למשל `turret_hub.stl`, חלקי הזרוע מ-`arm_links.scad`, ומכסה הבטיחות לספק הכוח מ-`enclosures.scad`).
- [ ] לבצע בדיקת הדפסתיות (עובי דופן, מרווחי מיסבים `6806-2RS`, חורים לאינסרטים `M3`, תמיכות) בעזרת הסקילים `openscad` ו-`3d-printing`.
- [ ] להתקין את פריסטי Bambu Studio P2S (`hardware/slicer/bambu_p2s/*.json`) ולהדפיס את החלקים ב-PLA/PLA+.

### ב. תוכנה, חשמל וכיול
- [ ] להריץ בדיקות קינמטיקה (`py -3.12 -m pytest software/test_kinematics.py -v`) ולוודא שכל 7 הבדיקות עוברות.
- [ ] לבדוק מתח `5.0V ± 0.1V` בספק הכוח (5V/10A) עם רב-מודד ולחווט לפי `docs/wiring.md` (כולל קבל `1000µF/16V`).
- [ ] לצרוב `servo_center.ino` ל-NodeMCU ולאפס את כל 6 סרוואים ה-MG996R ל-`90°` **לפני** הרכבת ראשי הסרוו.
- [ ] לצרוב את הקושחה הראשית (`firmware/nodemcu_arm_controller/`) ולבדוק חיבור ל-`RobotArm-AP` (`http://192.168.4.1`).

### ג. הרכבה מכנית
- [ ] להכניס אינסרטים `M3` בחום (`200°C–220°C`), להרכיב מיסבי `6806-2RS` + `bearing_spacer` + `turret_hub`, ולהרכיב את שאר המפרקים לפי `docs/assembly.md`.

---

## 4. סקילים וכלים מותקנים בפרויקט (Skills)
הסקילים הבאים מותקנים בתוך ה-workspace וזמינים אוטומטית לכל הסוכנים:

| סקיל | מיקום | שימוש עיקרי |
|---|---|---|
| **`openscad`** | `.agents/skills/openscad/SKILL.md` | תכנון פרמטרי ב-OpenSCAD, ייצוא STL, תצוגה מקדימה ובדיקות הדפסתיות FDM |
| **`3d-printing`** | `.agents/skills/3d-printing/SKILL.md` | תכנון מכני להדפסה: מרווחים (clearances), אינסרטים (heat-set inserts), הברגות, כיסי אומים ו-slicing |

### אינטגרציות אופציונליות להמשך (לא מותקנות כרגע)
- **`DMontgomery40/mcp-3D-printer-server` (MCP):** שליטה וניטור ישיר של מדפסת Bambu Lab P2S (דורש הגדרת `mcp_config.json` עם IP מקומי, LAN Access Code ו-Serial Number).
