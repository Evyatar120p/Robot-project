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
- [x] **סקילים של הפרויקט (2026-12-27):** הותקנו סקילים ייעודיים תחת `.agents/skills/` — CAD/הדפסה (`openscad`, `3d-printing`), קושחה/Embedded (`build-platformio`, `flash-platformio`, `serial-monitor`, `arduino-cli-skill`, `interface-and-bus-debugging`, `power-rail-design`), Firebase (`firebase-basics`, `firebase-hosting-basics`, `firebase-firestore`), ויזואליזציית 3D (`threejs-fundamentals`, `threejs-loaders`, `threejs-animation`), ורובוטיקה (`robotics-design-patterns`, `robot-bringup`, `physical-safety-protocol`).
- [x] **סדר וארגון קבצים (2026-12-27):** נבדק עץ התיקיות ו-`.gitignore`, ועודכן `README.md`.
- [x] **Firebase Project (2026-12-27):** הוקם פרויקט Firebase חדש בשם **`Robot Arm 5-DOF`** (Project ID: `robot-arm-5dof`) — מוכן ל-Firebase Hosting ולחיבור דומיין לאחר שהדשבורד יושלם.
- [x] **מעבר לדגם זרוע `Taarun666 6-Axis Robotic Arm` (2026-12-31):**
  - **מקור ה-STL וה-STEP:** [`Taarun666/6-axis-robotic-arm`](https://github.com/Taarun666/6-axis-robotic-arm) (ריפוזיטורי קוד פתוח ב-GitHub, תיקיית `roarm/`).
  - **מיקום מקומי:** `hardware/cad/taarun666_6axis/roarm/` (10 חלקי STL להדפסה + `Robotic Arm.stl` + `Robotic Arm tnp.step`) ועותק לאתר תחת `public/stl/taarun666/`.
  - **התאמה לחומרה:** 6× `MG996R` + `ESP8266` (`NodeMCU` + `PCA9685`) + ברגי `M3` (ללא צורך במיסבים מיוחדים).
  - **הגדרות הדפסה (Bambu Lab P2S):** דיזת `0.4 mm`, גובה שכבה `0.20 mm`, `4 Wall Loops`, `Arachne`, מילוי `25%–30% Gyroid` לבסיס (`base.stl`, `waist.stl`) ו-`20% Gyroid` לזרועות ולתפסן.
  - **עדכון אתר:** עודכנו `public/data/cad_assets.json` ו-`public/data/state.json` ונפרס ל-Firebase Hosting (`https://robot-arm-5dof.web.app`).
- [x] **Dashboard חי (2026-12-27):** https://robot-arm-5dof.web.app — סטטוס, תתי-מערכות, רכיבים, פעילות ומציג STL תלת-ממדי (WebGL).
  - מקומי: `python dashboard/server.py` → http://127.0.0.1:8765
  - **נוהל עדכון (חובה לכל סוכן בסוף משימה):** לעדכן קובץ זה → `python dashboard/sync_dashboard.py export-static --out public` → `firebase deploy --only hosting`.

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
| **`build-platformio`** | `.agents/skills/build-platformio/SKILL.md` | בניית קושחת ESP8266/NodeMCU ב-PlatformIO |
| **`flash-platformio`** | `.agents/skills/flash-platformio/SKILL.md` | צריבת קושחה ל-NodeMCU דרך PlatformIO |
| **`serial-monitor`** | `.agents/skills/serial-monitor/SKILL.md` | ניטור ודיבוג תקשורת Serial / JSON מול ה-NodeMCU |
| **`arduino-cli-skill`** | `.agents/skills/arduino-cli-skill/SKILL.md` | בנייה וצריבה של סקצ'ים (`servo_center.ino`) ב-Arduino CLI |
| **`interface-and-bus-debugging`** | `.agents/skills/interface-and-bus-debugging/SKILL.md` | דיבוג אפיק I2C מול בקר ה-PCA9685 |
| **`power-rail-design`** | `.agents/skills/power-rail-design/SKILL.md` | תכנון קו מתח 5V/10A, קבלי סינון ומניעת נפילות מתח (brownout) ל-6 סרוואים |
| **`firebase-basics`** | `.agents/skills/firebase-basics/SKILL.md` | עבודה בסיסית והגדרות לפרויקט Firebase (`robot-arm-5dof`) |
| **`firebase-hosting-basics`** | `.agents/skills/firebase-hosting-basics/SKILL.md` | פריסת הדשבורד של הזרוע ב-Firebase Hosting |
| **`firebase-firestore`** | `.agents/skills/firebase-firestore/SKILL.md` | שמירת תנוחות (poses), מסלולים והגדרות ב-Firestore |
| **`threejs-fundamentals`** | `.agents/skills/threejs-fundamentals/SKILL.md` | בניית סצנת 3D בדפדפן (Three.js) לדשבורד הזרוע |
| **`threejs-loaders`** | `.agents/skills/threejs-loaders/SKILL.md` | טעינת מודלי STL/URDF של הזרוע בדפדפן |
| **`threejs-animation`** | `.agents/skills/threejs-animation/SKILL.md` | אנימציה ותנועת מפרקים חיה ב-3D (Digital Twin) |
| **`robotics-design-patterns`** | `.agents/skills/robotics-design-patterns/SKILL.md` | ארכיטקטורה ותבניות עיצוב לקינמטיקה ולולאות בקרה |
| **`robot-bringup`** | `.agents/skills/robot-bringup/SKILL.md` | נוהל הפעלה ראשונית ואימות חומרה לזרוע |
| **`physical-safety-protocol`** | `.agents/skills/physical-safety-protocol/SKILL.md` | פרוטוקול בטיחות פיזית להפעלת מנועים וסרוואים |

### אינטגרציות MCP וספריות מומלצות להמשך (אופציונלי)
- **`DMontgomery40/bambu-printer-mcp`** / **`DMontgomery40/mcp-3D-printer-server` (MCP):** שליטה וניטור ישיר של מדפסת Bambu Lab P2S ברשת המקומית (דורש הגדרת `mcp_config.json` עם IP מקומי, LAN Access Code ו-Serial Number).
- **`Adancurusul/serial-mcp-server` (MCP):** אוטומציה ושליחת פקודות JSON / קריאת טלמטריה מה-NodeMCU דרך USB-UART.
- **`gannonh/firebase-mcp` (MCP):** ניהול Firestore/Auth/Storage ישירות מהסוכן עבור הדשבורד (`robot-arm-5dof`).
- **ספריות קוד פתוח מומלצות:** `Phylliade/ikpy` (קינמטיקה בפייתון), `gkjohnson/urdf-loaders` + `gkjohnson/closed-chain-ik-js` (תצוגת 3D ו-IK בדפדפן).
