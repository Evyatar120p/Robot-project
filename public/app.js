// EEZYbotARM MK2 Dashboard — 100% self-contained WebGL 3D Sim + Inventory & Shopping List.
(function () {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  const LS_INV = "mk2_inventory_v1";
  const LS_SHOP = "mk2_shopping_v1";
  const LS_PRINTED = "mk2_printed_v1";

  let state = null;
  let lastGeneratedAt = null;
  let printFilter = "all";
  let shopFilter = "all";
  let currentMode = "__assembled__";
  let explodeFactor = 0; // 0..1
  let demoRunning = false;
  let demoRAF = null;

  // ---------------- EEZYbotARM MK2 Joints (3x MG996R + 1x SG90) ----------------
  const JOINTS = [
    { name: "סיבוב בסיס (Ch 0 — MG996R)", short: "סיבוב בסיס", min: 0, max: 180, val: 90 },
    { name: "זרוע ראשית (Ch 1 — MG996R)", short: "זרוע ראשית", min: 45, max: 135, val: 85 },
    { name: "זרוע אופקית (Ch 2 — MG996R)", short: "זרוע אופקית", min: 45, max: 135, val: 92 },
    { name: "צבת Gripper (Ch 3 — SG90)", short: "פתיחת צבת", min: 0, max: 90, val: 35 },
  ];
  const PRESETS = {
    home: [90, 85, 92, 35],
    rest: [90, 58, 120, 10],
    pick: [90, 118, 68, 78],
    reach: [125, 122, 82, 20],
  };

  // ---------------- Default Inventory (from Photographed Inventory PDF) ----------------
  const DEFAULT_INVENTORY = [
    { id: "inv_mg996r", name: "מנוע סרוו סטנדרטי MG996R (180°)", img: "img/part_01.jpg", total: 6, used: 0, note: "MK2 צריך 3 יח׳ (3 ספייר)" },
    { id: "inv_pca9685", name: "בקר סרוו PCA9685 (16 ערוצים I2C)", img: "img/part_02.jpg", total: 3, used: 0, note: "1 פעיל + 2 ספייר" },
    { id: "inv_nano", name: "לוח Arduino Nano-compatible (USB-C)", img: "img/part_03.jpg", total: 1, used: 0, note: "בקר משני אופציונלי" },
    { id: "inv_nodemcu", name: "לוח LOLIN NodeMCU (ESP8266MOD)", img: "img/part_04.jpg", total: 1, used: 0, note: "בקר ראשי עם Wi-Fi" },
    { id: "inv_relay", name: "מודול ממסר חד-ערוצי 5V (Songle)", img: "img/part_05.jpg", total: 1, used: 0, note: "אופציונלי" },
    { id: "inv_psu", name: "ספק כוח מתכת 5V / 10A (AC-DC)", img: "img/part_06.jpg", total: 1, used: 0, note: "לוודא 5.0V במולטימטר לפני חיבור" },
    { id: "inv_dcdc", name: "ממיר מתח CPT DC-DC (12V→5V 3A USB-C)", img: "img/part_07.jpg", total: 1, used: 0, note: "ספייר" },
    { id: "inv_barrel", name: "שקע הזנה עגול לפאנל (5.5×2.5 מ״מ)", img: "img/part_08.jpg", total: 1, used: 0, note: "ספייר" },
    { id: "inv_dupont", name: "צרורות חוטי גישור Dupont", img: "img/part_09.jpg", total: 3, used: 0, note: "ללוגיקה / I2C בלבד" },
    { id: "inv_caps", name: "קבלים אלקטרוליטיים 1000µF / 16V", img: "img/part_10.jpg", total: 10, used: 0, note: "1–2 על PCA9685 C2" },
    { id: "inv_bearings", name: "מיסבים כדוריים אטומים 6806-2RS", img: "img/part_11.jpg", total: 2, used: 0, note: "ID=30, OD=42, W=7 מ״מ" },
    { id: "inv_m3", name: "ערכת ברגים ואומי מתכת M3", img: "img/part_12.jpg", total: 1, used: 0, note: "קופסה אחת" },
    { id: "inv_inserts", name: "אינסרטים מפליז M3 + כלי החדרה", img: "img/part_13.jpg", total: 1, used: 0, note: "שקית אחת" },
    { id: "inv_resistors", name: "נגדים ציריים במבחר ערכים", img: "img/part_14.jpg", total: 1, used: 0, note: "שקית אחת" },
    { id: "inv_leds", name: "נוריות LED צבעוניות", img: "img/part_15.jpg", total: 1, used: 0, note: "אריזה אחת" },
  ];

  // ---------------- Default Shopping List (Missing for EEZYbotARM MK2) ----------------
  const DEFAULT_SHOPPING = [
    { id: "shop_sg90", name: "מיקרו-סרוו SG90 / MG90S", qty: "1", note: "חובה לתפסן (Claw) של EEZYbotARM MK2 — MG996R גדול מדי", bought: false },
    { id: "shop_bb6", name: "כדורי פלדה / BB בקוטר 6 מ״מ", qty: "30 יח׳", note: "למסילת הסיבוב בבסיס של EEZYbotARM MK2", bought: false },
    { id: "shop_m4", name: "ברגי M4 + אומי נעילה (Nyloc)", qty: "סט", note: "אורכים 16 / 20 / 25 / 30 / 40 מ״מ לצירים של MK2", bought: false },
    { id: "shop_ac", name: "כבל חשמל 230V מוארק (3 גידים עם PE)", qty: "1", note: "לחיווט ספק הכוח 5V/10A בצורה בטיחותית", bought: false },
    { id: "shop_16awg", name: "חוט הזנה עבה 16–18 AWG (אדום/שחור)", qty: "2 מ׳", note: "קו מתח 5V/10A מהספק ל-PCA9685 (אסור Dupont)", bought: false },
    { id: "shop_pla", name: "פילמנט PLA+ 1.75 מ״מ", qty: "1 גליל", note: "להדפסת חלקי MK2 ב-Bambu Lab P2S (~350g)", bought: false },
  ];

  function loadJSON(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      if (raw) return JSON.parse(raw);
    } catch {}
    return JSON.parse(JSON.stringify(fallback));
  }
  const saveJSON = (key, val) => { try { localStorage.setItem(key, JSON.stringify(val)); } catch {} };

  let inventory = loadJSON(LS_INV, DEFAULT_INVENTORY);
  let shopping = loadJSON(LS_SHOP, DEFAULT_SHOPPING);
  let printedMap = loadJSON(LS_PRINTED, {});

  // ---------------- 4x4 Column-Major Matrix Helpers ----------------
  const I4 = () => [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1];
  function mul(a, b) {
    const o = new Float32Array(16);
    for (let c = 0; c < 4; c++)
      for (let r = 0; r < 4; r++)
        o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
    return o;
  }
  const mulAll = (...ms) => ms.reduce((acc, m) => mul(acc, m), I4());
  const T = (x, y, z) => [1,0,0,0, 0,1,0,0, 0,0,1,0, x,y,z,1];
  const Rx = (a) => { const c = Math.cos(a), s = Math.sin(a); return [1,0,0,0, 0,c,s,0, 0,-s,c,0, 0,0,0,1]; };
  const Ry = (a) => { const c = Math.cos(a), s = Math.sin(a); return [c,0,-s,0, 0,1,0,0, s,0,c,0, 0,0,0,1]; };
  const Rz = (a) => { const c = Math.cos(a), s = Math.sin(a); return [c,s,0,0, -s,c,0,0, 0,0,1,0, 0,0,0,1]; };
  const rad = (d) => (d * Math.PI) / 180;

  // ---------------- STL Parser (Binary + ASCII) ----------------
  function parseSTL(buf) {
    const dv = new DataView(buf);
    const n = buf.byteLength >= 84 ? dv.getUint32(80, true) : 0;
    let pos;
    if (84 + n * 50 === buf.byteLength) {
      pos = new Float32Array(n * 9);
      for (let i = 0; i < n; i++) {
        const o = 84 + i * 50;
        for (let v = 0; v < 3; v++)
          for (let k = 0; k < 3; k++) pos[i * 9 + v * 3 + k] = dv.getFloat32(o + 12 + v * 12 + k * 4, true);
      }
    } else {
      const txt = new TextDecoder().decode(buf);
      const arr = [];
      const re = /vertex\s+([-+eE0-9.]+)\s+([-+eE0-9.]+)\s+([-+eE0-9.]+)/g;
      let m;
      while ((m = re.exec(txt))) arr.push(+m[1], +m[2], +m[3]);
      pos = new Float32Array(arr);
    }
    const nor = new Float32Array(pos.length);
    const mn = [Infinity, Infinity, Infinity], mx = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < pos.length; i += 9) {
      const ax = pos[i + 3] - pos[i], ay = pos[i + 4] - pos[i + 1], az = pos[i + 5] - pos[i + 2];
      const bx = pos[i + 6] - pos[i], by = pos[i + 7] - pos[i + 1], bz = pos[i + 8] - pos[i + 2];
      let x = ay * bz - az * by, y = az * bx - ax * bz, z = ax * by - ay * bx;
      const l = Math.hypot(x, y, z) || 1; x /= l; y /= l; z /= l;
      for (let v = 0; v < 3; v++) {
        nor[i + v * 3] = x; nor[i + v * 3 + 1] = y; nor[i + v * 3 + 2] = z;
        for (let k = 0; k < 3; k++) {
          const val = pos[i + v * 3 + k];
          if (val < mn[k]) mn[k] = val;
          if (val > mx[k]) mx[k] = val;
        }
      }
    }
    return { pos, nor, mn, mx, tris: pos.length / 9 };
  }

  // ---------------- Pure WebGL Studio Engine ----------------
  const canvas = $("viewer");
  const gl = canvas.getContext("webgl", { antialias: true, alpha: true });
  const VS = `
    attribute vec3 aPos; attribute vec3 aNor;
    uniform mat4 uMVP; uniform mat4 uModel;
    varying vec3 vN;
    void main() {
      vN = mat3(uModel) * aNor;
      gl_Position = uMVP * vec4(aPos, 1.0);
    }`;
  const FS = `
    precision mediump float;
    varying vec3 vN; uniform vec3 uColor; uniform float uUnlit;
    void main() {
      if (uUnlit > 0.5) { gl_FragColor = vec4(uColor, 1.0); return; }
      vec3 n = normalize(vN);
      vec3 l1 = normalize(vec3(0.55, 0.85, 0.65));
      vec3 l2 = normalize(vec3(-0.6, 0.35, -0.5));
      float d1 = max(dot(n, l1), 0.0);
      float d2 = max(dot(n, l2), 0.0) * 0.35;
      float back = max(dot(-n, l1), 0.0) * 0.25;
      vec3 col = uColor * (0.28 + 0.72 * d1 + d2 + back) + vec3(0.08, 0.16, 0.24) * d2;
      gl_FragColor = vec4(col, 1.0);
    }`;

  let prog, uMVP, uModel, uColor, uUnlit, aPos, aNor, gridBuf, gridCount = 0;
  if (gl) {
    const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); return o; };
    prog = gl.createProgram();
    gl.attachShader(prog, sh(gl.VERTEX_SHADER, VS));
    gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FS));
    gl.linkProgram(prog);
    gl.useProgram(prog);
    gl.enable(gl.DEPTH_TEST);
    uMVP = gl.getUniformLocation(prog, "uMVP");
    uModel = gl.getUniformLocation(prog, "uModel");
    uColor = gl.getUniformLocation(prog, "uColor");
    uUnlit = gl.getUniformLocation(prog, "uUnlit");
    aPos = gl.getAttribLocation(prog, "aPos");
    aNor = gl.getAttribLocation(prog, "aNor");

    const lines = [];
    for (let i = -300; i <= 300; i += 25) {
      lines.push(i, 0, -300, i, 0, 300, -300, 0, i, 300, 0, i);
    }
    gridBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, gridBuf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(lines), gl.STATIC_DRAW);
    gridCount = lines.length / 3;
  }

  const meshCache = new Map();
  async function loadMeshGPU(url) {
    if (!meshCache.has(url)) {
      meshCache.set(url, fetch(url).then((r) => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); }).then((buf) => {
        const d = parseSTL(buf);
        const pb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, pb); gl.bufferData(gl.ARRAY_BUFFER, d.pos, gl.STATIC_DRAW);
        const nb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, nb); gl.bufferData(gl.ARRAY_BUFFER, d.nor, gl.STATIC_DRAW);
        const ctr = [(d.mn[0] + d.mx[0]) / 2, (d.mn[1] + d.mx[1]) / 2, (d.mn[2] + d.mx[2]) / 2];
        return { pb, nb, count: d.pos.length / 3, mn: d.mn, mx: d.mx, ctr, tris: d.tris };
      }));
    }
    return meshCache.get(url);
  }

  const cam = { yaw: 0.72, pitch: 0.34, dist: 500, target: [45, 145, 0] };
  let drawItems = [];

  const GROUP_COLOR = {
    "בסיס": [0.22, 0.34, 0.52],
    "זרוע": [0.16, 0.66, 0.90],
    "מפרקים": [0.92, 0.58, 0.14],
    "תפסן": [0.88, 0.34, 0.54],
    "חלופי": [0.46, 0.52, 0.62],
  };

  // ---------------- EEZYbotARM MK2 Full Assembled Kinematic Chain ----------------
  function buildMK2AssembledDrawList(L) {
    const ZUP = Rx(-Math.PI / 2);
    const items = [];
    const add = (key, color, fn) => { if (L[key]) items.push({ gpu: L[key], color, modelFn: fn }); };

    // Colors by role
    const C_BASE = [0.20, 0.28, 0.42];
    const C_GEAR = [0.92, 0.58, 0.14];
    const C_TURRET = [0.14, 0.64, 0.88];
    const C_ARM1 = [0.26, 0.50, 0.78];
    const C_LINK = [0.56, 0.64, 0.76];
    const C_ARM2 = [0.20, 0.76, 0.95];
    const C_JOINT = [0.94, 0.62, 0.16];
    const C_CLAW = [0.88, 0.32, 0.52];

    // Kinematic state from JOINTS sliders
    const L1 = 135; // Main arm length (mm)
    const L2 = 147; // Horizontal forearm length (mm)
    const Y_SH = 114; // Shoulder pivot height above ground (mm)

    const getYaw = () => rad(JOINTS[0].val - 90);
    const getQ1 = () => rad(90 - JOINTS[1].val); // 0 = vertical up, + = lean forward
    const getQ2 = () => rad(JOINTS[2].val - 90); // 0 = horizontal forward, + = pitch up
    const getGrip = () => rad((JOINTS[3].val / 90) * 34); // 0..34 deg per finger
    const ex = () => explodeFactor; // 0..1 exploded view

    // 1. Static Main Base (012_mainbase, 013_lower_base, 019_drive_cover, 010_gearservo)
    add("EBAmk2_012_mainbase.STL", C_BASE, () => {
      const g = L["EBAmk2_012_mainbase.STL"];
      return mulAll(T(0, 0, 0), ZUP, T(-45, -g.ctr[1], -g.mn[2]));
    });
    add("EBAmk2_013_lower_base.STL", [0.15, 0.22, 0.34], () => {
      const g = L["EBAmk2_013_lower_base.STL"];
      return mulAll(T(0, -ex() * 28, 0), ZUP, T(-g.ctr[0], -g.ctr[1], -g.mn[2]));
    });
    add("EBAmk2_019_drive_cover.STL", [0.28, 0.38, 0.54], () => {
      const g = L["EBAmk2_019_drive_cover.STL"];
      return mulAll(T(0, 47 + ex() * 14, 0), ZUP, T(-g.ctr[0], -g.ctr[1], -g.mn[2]));
    });
    add("EBAmk2_010_gearservo.STL", C_GEAR, () => {
      const g = L["EBAmk2_010_gearservo.STL"];
      return mulAll(T(-55 - ex() * 18, 55 + ex() * 18, 0), Ry(-getYaw() * 2), ZUP, T(-g.ctr[0], -g.ctr[1], -g.mn[2]));
    });

    // Turret rotation frame
    const turretFrame = () => Ry(getYaw());

    // 2. Rotating Gear Mast + Turret Body (011_gearmast_full, 001_base)
    add("EBAmk2_011_gearmast_full.STL", C_GEAR, () => {
      const g = L["EBAmk2_011_gearmast_full.STL"];
      return mulAll(turretFrame(), T(0, 55 + ex() * 22, 0), ZUP, T(-g.ctr[0], -g.ctr[1], -g.mn[2]));
    });
    add("EBAmk2_001_base.STL", C_TURRET, () => {
      const g = L["EBAmk2_001_base.STL"];
      return mulAll(turretFrame(), T(0, 66 + ex() * 34, 0), ZUP, T(-g.ctr[0], -g.ctr[1], -g.mn[2]));
    });

    // Helper: shoulder & elbow & wrist positions in turret frame
    const shY = () => Y_SH + ex() * 44;
    const elbowPos = () => {
      const q1 = getQ1();
      return [L1 * Math.sin(-q1), shY() + L1 * Math.cos(-q1)];
    };
    const wristPos = () => {
      const [exX, exY] = elbowPos();
      const q2 = getQ2();
      return [exX + L2 * Math.cos(q2), exY + L2 * Math.sin(q2)];
    };

    // 3. Main Vertical Arm (002_mainarm) — length 135mm along STL Y
    add("EBAmk2_002_mainarm.STL", C_ARM1, () => {
      const g = L["EBAmk2_002_mainarm.STL"];
      return mulAll(turretFrame(), T(0, shY(), 0), Rz(getQ1()), T(-g.ctr[0], -(g.mn[1] + 13), -g.ctr[2]));
    });

    // 4. Rear Parallel Link (004_link135) — keeps elbow trialink level
    add("EBAmk2_004_link135.STL", C_LINK, () => {
      const g = L["EBAmk2_004_link135.STL"];
      return mulAll(turretFrame(), T(-24 - ex() * 14, shY() - 8, -22 - ex() * 22), Rz(getQ1()), T(-g.ctr[0], -(g.mn[1] + 7), -g.ctr[2]));
    });

    // 5. Right Drive Arm (003_varm) + 147mm Drive Link (008_link147_new)
    add("EBAmk2_003_varm.STL", C_JOINT, () => {
      const g = L["EBAmk2_003_varm.STL"];
      return mulAll(turretFrame(), T(0, shY(), 28 + ex() * 26), Rz(getQ2()), T(-(g.mn[0] + 15), -g.ctr[1], -g.ctr[2]));
    });
    add("EBAmk2_008_link147_new.STL", C_LINK, () => {
      const g = L["EBAmk2_008_link147_new.STL"];
      const q2 = getQ2();
      const vx = -48 * Math.cos(q2), vy = -48 * Math.sin(q2);
      return mulAll(turretFrame(), T(vx, shY() + vy, 30 + ex() * 34), Rz(getQ1()), T(-g.ctr[0], -(g.mn[1] + 7), -g.ctr[2]));
    });

    // 6. Elbow Triangular Link (007_trialink) — stays level!
    add("EBAmk2_007_trialink.STL", C_JOINT, () => {
      const g = L["EBAmk2_007_trialink.STL"];
      const [bx, by] = elbowPos();
      return mulAll(turretFrame(), T(bx, by + ex() * 14, -18 - ex() * 18), T(-g.ctr[0], -g.ctr[1], -g.ctr[2]));
    });

    // 7. Horizontal Forearm (006_horarm__) — length 147mm forward + rear tail
    add("EBAmk2_006_horarm__.STL", C_ARM2, () => {
      const g = L["EBAmk2_006_horarm__.STL"];
      const [bx, by] = elbowPos();
      return mulAll(turretFrame(), T(bx, by + ex() * 18, 0), Rz(getQ2() - Math.PI / 2), T(-g.ctr[0], -(g.mn[1] + 58), -g.ctr[2]));
    });

    // 8. Front Parallel Link (005_link135angled) — keeps wrist level!
    add("EBAmk2_005_link135angled.STL", C_LINK, () => {
      const g = L["EBAmk2_005_link135angled.STL"];
      const [bx, by] = elbowPos();
      return mulAll(turretFrame(), T(bx + 12, by + 18 + ex() * 26, -16 - ex() * 20), Rz(getQ2() - Math.PI / 2), T(-g.ctr[0], -(g.mn[1] + 8), -g.ctr[2]));
    });

    // 9. Wrist Front Trialink (009_trialinkfront) — always horizontal!
    add("EBAmk2_009_trialinkfront.STL", C_JOINT, () => {
      const g = L["EBAmk2_009_trialinkfront.STL"];
      const [wx, wy] = wristPos();
      return mulAll(turretFrame(), T(wx + ex() * 24, wy + ex() * 18, 0), ZUP, T(-g.ctr[0], -g.ctr[1], -g.ctr[2]));
    });

    // 10. Claw Base + Meshed Gears + Left & Right Fingers (always horizontal!)
    const clawOrigin = () => {
      const [wx, wy] = wristPos();
      return mulAll(turretFrame(), T(wx + 24 + ex() * 44, wy + ex() * 18, 0));
    };
    add("EBAmk2_014_claw_base.STL", C_BASE, () => {
      const g = L["EBAmk2_014_claw_base.STL"];
      return mulAll(clawOrigin(), ZUP, T(-g.mn[0], -g.ctr[1], -g.ctr[2]));
    });
    add("EBAmk2_016_claw_gear_drive.STL", C_GEAR, () => {
      const g = L["EBAmk2_016_claw_gear_drive.STL"];
      return mulAll(clawOrigin(), T(24, 15 + ex() * 14, 9 + ex() * 6), Ry(getGrip()), ZUP, T(-g.ctr[0], -g.ctr[1], -g.mn[2]));
    });
    add("EBAmk2_018_claw_gear_driven.STL", C_GEAR, () => {
      const g = L["EBAmk2_018_claw_gear_driven.STL"];
      return mulAll(clawOrigin(), T(24, 15 + ex() * 14, -9 - ex() * 6), Ry(-getGrip()), ZUP, T(-g.ctr[0], -g.ctr[1], -g.mn[2]));
    });
    add("EBAmk2_015_claw_finger_dx.STL", C_CLAW, () => {
      const g = L["EBAmk2_015_claw_finger_dx.STL"];
      return mulAll(clawOrigin(), T(34 + ex() * 18, 4, 13 + ex() * 12), Ry(getGrip()), ZUP, T(-g.mn[0] - 6, -g.ctr[1], -g.ctr[2]));
    });
    add("EBAmk2_017_claw_finger_sx.STL", C_CLAW, () => {
      const g = L["EBAmk2_017_claw_finger_sx.STL"];
      return mulAll(clawOrigin(), T(34 + ex() * 18, 4, -13 - ex() * 12), Ry(-getGrip()), ZUP, T(-g.mn[0] - 6, -g.ctr[1], -g.ctr[2]));
    });

    return items;
  }

  function resetCamera() {
    if (currentMode === "__assembled__") {
      cam.yaw = 0.72; cam.pitch = 0.34; cam.dist = 520; cam.target = [50, 150, 0];
    } else if (currentMode === "__all__") {
      cam.yaw = 0.55; cam.pitch = 0.72; cam.dist = 640; cam.target = [0, 20, 0];
    } else {
      cam.yaw = 0.65; cam.pitch = 0.45; cam.dist = 220; cam.target = [0, 30, 0];
    }
    draw();
  }

  function stlList(includeOptional) {
    const arr = Array.isArray(state?.stl_assets) ? state.stl_assets : [];
    const out = arr.map((a) => ({
      name: a.filename || a.name,
      label: a.label || a.filename || a.name,
      group: a.group || "אחר",
      optional: Boolean(a.optional),
      url: a.url || ("stl/mk2/" + (a.filename || a.name)),
    })).filter((a) => a.name);
    return includeOptional ? out : out.filter((a) => !a.optional);
  }

  async function render3D(mode) {
    if (!gl || !state) return;
    currentMode = mode;
    $("stlSelect").value = mode;
    document.querySelectorAll("[data-mode]").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
    $("simBar").classList.toggle("hidden", mode !== "__assembled__");
    $("viewerLoader").classList.remove("done");

    const byName = Object.fromEntries(stlList(true).map((a) => [a.name, a.url]));
    try {
      let totalTris = 0;
      if (mode === "__assembled__") {
        $("viewerTitle").textContent = "🤖 EEZYbotARM MK2 — זרוע מחוברת (סימולציה חיה)";
        const activeNames = [
          "EBAmk2_012_mainbase.STL", "EBAmk2_013_lower_base.STL", "EBAmk2_019_drive_cover.STL",
          "EBAmk2_010_gearservo.STL", "EBAmk2_011_gearmast_full.STL", "EBAmk2_001_base.STL",
          "EBAmk2_002_mainarm.STL", "EBAmk2_003_varm.STL", "EBAmk2_004_link135.STL",
          "EBAmk2_005_link135angled.STL", "EBAmk2_006_horarm__.STL", "EBAmk2_007_trialink.STL",
          "EBAmk2_008_link147_new.STL", "EBAmk2_009_trialinkfront.STL", "EBAmk2_014_claw_base.STL",
          "EBAmk2_015_claw_finger_dx.STL", "EBAmk2_016_claw_gear_drive.STL", "EBAmk2_017_claw_finger_sx.STL",
          "EBAmk2_018_claw_gear_driven.STL",
        ].filter((n) => byName[n]);
        const loaded = {};
        await Promise.all(activeNames.map(async (n) => { loaded[n] = await loadMeshGPU(byName[n]); }));
        drawItems = buildMK2AssembledDrawList(loaded);
        totalTris = drawItems.reduce((a, x) => a + x.gpu.tris, 0);
        resetCamera();
      } else if (mode === "__all__") {
        $("viewerTitle").textContent = "🧩 כל חלקי EEZYbotARM MK2 פרוסים להדפסה";
        const list = stlList(false);
        const gpus = await Promise.all(list.map((a) => loadMeshGPU(a.url).catch(() => null)));
        const cols = 5;
        const ZUP = Rx(-Math.PI / 2);
        let x = 0, z = 0, rowD = 0, maxX = 0;
        const placed = [];
        gpus.forEach((g, i) => {
          if (!g) return;
          const w = g.mx[0] - g.mn[0], d = g.mx[1] - g.mn[1];
          if (i && i % cols === 0) { maxX = Math.max(maxX, x); x = 0; z += rowD + 24; rowD = 0; }
          placed.push({ g, ox: x - g.mn[0], oz: z - g.mn[1], color: GROUP_COLOR[list[i].group] || GROUP_COLOR["זרוע"] });
          x += w + 24; rowD = Math.max(rowD, d);
        });
        maxX = Math.max(maxX, x);
        const cx = maxX / 2, cz = (z + rowD) / 2;
        drawItems = placed.map((p) => ({
          gpu: p.g, color: p.color,
          modelFn: () => mul(T(p.ox - cx, -p.g.mn[2], p.oz - cz), ZUP),
        }));
        totalTris = drawItems.reduce((a, x) => a + x.gpu.tris, 0);
        resetCamera();
      } else {
        const item = stlList(true).find((a) => a.url === mode);
        $("viewerTitle").textContent = "🔍 " + (item ? `${item.label} (${item.name})` : mode);
        const g = await loadMeshGPU(mode);
        const cx = g.ctr[0], cy = g.ctr[1], h = g.mx[2] - g.mn[2];
        const maxD = Math.max(g.mx[0] - g.mn[0], g.mx[1] - g.mn[1], h, 40);
        const ZUP = Rx(-Math.PI / 2);
        const M = mul(T(-cx, -g.mn[2], cy), ZUP);
        drawItems = [{ gpu: g, color: GROUP_COLOR[item?.group] || [0.16, 0.66, 0.90], modelFn: () => M }];
        totalTris = g.tris;
        cam.yaw = 0.65; cam.pitch = 0.45; cam.dist = maxD * 2.1; cam.target = [0, h / 2, 0];
        draw();
      }
      $("viewerMeta").textContent = `${drawItems.length} חלקים • ${Math.round(totalTris).toLocaleString()} משולשים`;
    } catch (e) {
      $("viewerMeta").textContent = "שגיאה בטעינת STL";
      console.error(e);
    } finally {
      $("viewerLoader").classList.add("done");
    }
  }

  function draw() {
    if (!gl || !canvas.clientWidth) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.floor(canvas.clientWidth * dpr), h = Math.floor(canvas.clientHeight * dpr);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    gl.viewport(0, 0, w, h);
    gl.clearColor(0.03, 0.05, 0.10, 1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

    const aspect = w / h, fov = 0.72, f = 1 / Math.tan(fov / 2), near = 2, far = 4000;
    const P = [f / aspect,0,0,0, 0,f,0,0, 0,0,(far + near) / (near - far),-1, 0,0,(2 * far * near) / (near - far),0];
    const [tx, ty, tz] = cam.target;
    const V = mulAll(T(0, 0, -cam.dist), Rx(cam.pitch), Ry(cam.yaw), T(-tx, -ty, -tz));
    const PV = mul(P, V);

    gl.uniform1f(uUnlit, 1.0);
    gl.uniformMatrix4fv(uMVP, false, PV);
    gl.uniformMatrix4fv(uModel, false, I4());
    gl.uniform3f(uColor, 0.12, 0.19, 0.32);
    gl.bindBuffer(gl.ARRAY_BUFFER, gridBuf);
    gl.enableVertexAttribArray(aPos);
    gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 0, 0);
    gl.disableVertexAttribArray(aNor);
    gl.drawArrays(gl.LINES, 0, gridCount);

    gl.uniform1f(uUnlit, 0.0);
    gl.enableVertexAttribArray(aNor);
    for (const it of drawItems) {
      const M = it.modelFn();
      gl.uniformMatrix4fv(uModel, false, M);
      gl.uniformMatrix4fv(uMVP, false, mul(PV, M));
      gl.uniform3fv(uColor, it.color);
      gl.bindBuffer(gl.ARRAY_BUFFER, it.gpu.pb);
      gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 0, 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, it.gpu.nb);
      gl.vertexAttribPointer(aNor, 3, gl.FLOAT, false, 0, 0);
      gl.drawArrays(gl.TRIANGLES, 0, it.gpu.count);
    }
  }

  // ---------------- Demo Animation ----------------
  function toggleDemo() {
    demoRunning = !demoRunning;
    $("demoBtn").classList.toggle("active", demoRunning);
    $("demoBtn").textContent = demoRunning ? "⏸ עצור הדגמה" : "▶ הדגמה";
    if (demoRunning) {
      if (currentMode !== "__assembled__") render3D("__assembled__");
      const t0 = performance.now();
      const step = (now) => {
        if (!demoRunning) return;
        const t = (now - t0) / 1000;
        setJointValue(0, Math.round(90 + Math.sin(t * 0.7) * 55));
        setJointValue(1, Math.round(90 + Math.sin(t * 1.1) * 28));
        setJointValue(2, Math.round(92 + Math.cos(t * 1.1) * 24));
        setJointValue(3, Math.round(45 + Math.sin(t * 2.2) * 38));
        draw();
        demoRAF = requestAnimationFrame(step);
      };
      demoRAF = requestAnimationFrame(step);
    } else if (demoRAF) {
      cancelAnimationFrame(demoRAF);
    }
  }

  // Pointer + Pinch-to-Zoom on canvas
  const pts = new Map();
  let lastPinch = 0;
  canvas.addEventListener("pointerdown", (e) => { pts.set(e.pointerId, [e.clientX, e.clientY]); canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener("pointermove", (e) => {
    if (!pts.has(e.pointerId)) return;
    const prev = pts.get(e.pointerId);
    pts.set(e.pointerId, [e.clientX, e.clientY]);
    if (pts.size === 1) {
      cam.yaw += (e.clientX - prev[0]) * 0.009;
      cam.pitch = Math.max(-0.2, Math.min(1.45, cam.pitch + (e.clientY - prev[1]) * 0.009));
      draw();
    } else if (pts.size === 2) {
      const [p1, p2] = [...pts.values()];
      const d = Math.hypot(p1[0] - p2[0], p1[1] - p2[1]);
      if (lastPinch > 0 && d > 0) { cam.dist = Math.max(80, Math.min(1600, cam.dist * (lastPinch / d))); draw(); }
      lastPinch = d;
    }
  });
  const endPtr = (e) => { pts.delete(e.pointerId); if (pts.size < 2) lastPinch = 0; };
  canvas.addEventListener("pointerup", endPtr);
  canvas.addEventListener("pointercancel", endPtr);
  canvas.addEventListener("wheel", (e) => { e.preventDefault(); cam.dist = Math.max(80, Math.min(1600, cam.dist * (e.deltaY > 0 ? 1.1 : 0.9))); draw(); }, { passive: false });
  window.addEventListener("resize", draw);

  // ---------------- Tabs ----------------
  function switchTab(name) {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    document.querySelectorAll(".view-tab").forEach((m) => m.classList.toggle("active", m.id === "tab-" + name));
    const show3d = name === "overview" || name === "remote";
    $("viewerSection").classList.toggle("hidden", !show3d);
    if (show3d) {
      if (name === "remote" && currentMode !== "__assembled__") render3D("__assembled__");
      else requestAnimationFrame(draw);
    }
  }
  $("tabs").addEventListener("click", (e) => {
    const b = e.target.closest(".tab");
    if (b) switchTab(b.dataset.tab);
  });

  function openInViewer(mode) {
    switchTab("overview");
    render3D(mode);
    $("viewerSection").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // ---------------- Synced Joint Controls (Inline SimBar + Remote Tab) ----------------
  function setJointValue(idx, val) {
    JOINTS[idx].val = val;
    document.querySelectorAll(`[data-j="${idx}"]`).forEach((el) => { el.value = val; });
    const a1 = $("ang" + idx); if (a1) a1.textContent = val + "°";
    const a2 = $("simAng" + idx); if (a2) a2.textContent = val + "°";
    updateCmd(false);
  }

  function initJointControls() {
    $("simSliders").innerHTML = JOINTS.map((j, i) => `
      <div class="sim-item">
        <div class="sim-item-top"><span>${j.short}</span><b id="simAng${i}">${j.val}°</b></div>
        <input type="range" min="${j.min}" max="${j.max}" value="${j.val}" data-j="${i}" />
      </div>`).join("");

    $("sliders").innerHTML = JOINTS.map((j, i) => `
      <div class="jrow">
        <span>${j.name}</span>
        <input type="range" min="${j.min}" max="${j.max}" value="${j.val}" data-j="${i}" />
        <b id="ang${i}">${j.val}°</b>
      </div>`).join("");

    updateCmd(false);
  }

  function updateCmd(stop) {
    const speed = +$("speedSlider").value;
    $("speedVal").textContent = speed + "°/s";
    const payload = stop ? { cmd: "stop" } : { cmd: "move", model: "EEZYbotARM_MK2", angles: JOINTS.map((j) => j.val), speed };
    $("cmdPreview").textContent = JSON.stringify(payload, null, 2);
  }

  // ---------------- Inventory & Shopping List Rendering ----------------
  function renderInventory() {
    const q = ($("invSearch")?.value || "").trim().toLowerCase();
    const totalTypes = inventory.length;
    const usedTypes = inventory.filter((x) => (+x.used || 0) > 0).length;
    const toBuyCnt = shopping.filter((x) => !x.bought).length;

    $("invStats").innerHTML = `
      <div class="card"><div class="muted">פריטים שיש לנו במלאי</div><div class="card-num">${totalTypes}</div></div>
      <div class="card"><div class="muted">פריטים שהתחלת להשתמש בהם</div><div class="card-num">${usedTypes}</div></div>
      <div class="card"><div class="muted">נשאר לקנות</div><div class="card-num" style="color:${toBuyCnt ? "var(--wip)" : "var(--ok)"}">${toBuyCnt}</div></div>`;

    const rows = inventory.filter((x) => !q || (x.name + " " + (x.note || "")).toLowerCase().includes(q));
    $("invBody").innerHTML = rows.map((item) => {
      const total = Math.max(0, +item.total || 0);
      const used = Math.max(0, Math.min(total, +item.used || 0));
      const left = Math.max(0, total - used);
      const media = item.img
        ? `<img class="part-thumb" src="${esc(item.img)}" alt="${esc(item.name)}" data-zoom-img="${esc(item.img)}" data-zoom-cap="${esc(item.name)}" loading="lazy" />`
        : `<div class="part-ph">📦</div>`;
      const leftCls = left === 0 ? "blocked" : used > 0 ? "in_progress" : "completed";
      return `
        <tr>
          <td>${media}</td>
          <td><b>${esc(item.name)}</b></td>
          <td>
            <div class="stepper">
              <button type="button" data-inv-total="${esc(item.id)}" data-delta="-1">−</button>
              <input type="number" min="0" value="${total}" data-inv-total-in="${esc(item.id)}" />
              <button type="button" data-inv-total="${esc(item.id)}" data-delta="1">+</button>
            </div>
          </td>
          <td>
            <div class="stepper">
              <button type="button" data-inv-used="${esc(item.id)}" data-delta="-1">−</button>
              <input type="number" min="0" max="${total}" value="${used}" data-inv-used-in="${esc(item.id)}" />
              <button type="button" data-inv-used="${esc(item.id)}" data-delta="1">+</button>
            </div>
          </td>
          <td><span class="st ${leftCls}">${left} פנוי</span></td>
          <td><input class="note-in" type="text" value="${esc(item.note || "")}" placeholder="הוסף הערה…" data-inv-note="${esc(item.id)}" /></td>
          <td><button type="button" class="btn-del" title="מחק פריט" data-inv-del="${esc(item.id)}">✕</button></td>
        </tr>`;
    }).join("") || `<tr><td colspan="7" class="muted">לא נמצאו פריטים תואמים</td></tr>`;

    renderShopping();
  }

  function renderShopping() {
    const todo = shopping.filter((x) => !x.bought).length;
    $("shopCount").textContent = `${todo} לקנות מתוך ${shopping.length}`;
    document.querySelectorAll("[data-sfilter]").forEach((b) => b.classList.toggle("active", b.dataset.sfilter === shopFilter));

    const rows = shopping.filter((x) => {
      if (shopFilter === "todo") return !x.bought;
      if (shopFilter === "bought") return x.bought;
      return true;
    });
    $("shopBody").innerHTML = rows.map((x) => `
      <tr class="${x.bought ? "row-done" : ""}">
        <td><input type="checkbox" class="chk" ${x.bought ? "checked" : ""} data-shop-toggle="${esc(x.id)}" /></td>
        <td><b>${esc(x.name)}</b></td>
        <td><code>${esc(x.qty || "1")}</code></td>
        <td class="muted">${esc(x.note || "")}</td>
        <td><button type="button" class="btn-del" title="מחק" data-shop-del="${esc(x.id)}">✕</button></td>
      </tr>`).join("") || `<tr><td colspan="5" class="muted">רשימת הקניות ריקה 🎉</td></tr>`;
  }

  // ---------------- Printing Tab Rendering (MK2) ----------------
  function renderPrinting() {
    const cad = (state?.components || []).filter((c) => c.subsystem === "cad_print");
    const req = cad.filter((c) => !c.optional);
    const printedCnt = req.filter((c) => printedMap[c.id]).length;
    $("printStats").innerHTML = `
      <div class="card"><div class="muted">חלקי MK2 חובה להדפסה</div><div class="card-num">${req.length}</div></div>
      <div class="card"><div class="muted">הודפסו כבר</div><div class="card-num" style="color:var(--ok)">${printedCnt} / ${req.length}</div></div>
      <div class="card"><div class="muted">חלקים חלופיים ב-ZIP</div><div class="card-num">${cad.length - req.length}</div></div>`;

    const rows = cad.filter((c) => printFilter === "all" || c.group === printFilter);
    document.querySelectorAll("[data-pfilter]").forEach((b) => b.classList.toggle("active", b.dataset.pfilter === printFilter));
    $("printBody").innerHTML = rows.map((c) => {
      const done = Boolean(printedMap[c.id]);
      const dims = Array.isArray(c.dims_mm) ? `${c.dims_mm[0]}×${c.dims_mm[1]}×${c.dims_mm[2]}` : "—";
      return `
        <tr class="${done ? "row-done" : ""}">
          <td><input type="checkbox" class="chk" ${done ? "checked" : ""} data-print-toggle="${esc(c.id)}" /></td>
          <td><b>${esc(c.name)}</b><div class="muted">${esc(c.notes || "")}</div></td>
          <td><span class="st ${c.optional ? "pending" : "in_progress"}">${esc(c.group || "—")}</span></td>
          <td><code>${esc(c.stl_file || "")}</code></td>
          <td class="muted">${dims}</td>
          <td class="muted">${esc(c.slicer_preset || "—")}</td>
          <td>${c.stl_url ? `<button class="btn-3d" data-view-stl="${esc(c.stl_url)}">צפה ב-3D</button>` : "—"}</td>
        </tr>`;
    }).join("");
  }

  // ---------------- State & Overview Rendering ----------------
  async function loadState(force) {
    try {
      const r = await fetch("data/state.json?t=" + Date.now(), { cache: "no-store" });
      if (!r.ok) throw new Error("HTTP " + r.status);
      const data = await r.json();
      if (!force && lastGeneratedAt && data.generated_at === lastGeneratedAt) return;
      state = data;
      lastGeneratedAt = data.generated_at;
      renderUI();
      if (!drawItems.length) render3D(currentMode);
    } catch (e) {
      $("generated").textContent = "שגיאה בטעינת נתונים: " + e.message;
    }
  }

  function renderUI() {
    const s = state;
    const cadReq = (s.components || []).filter((c) => c.subsystem === "cad_print" && !c.optional);
    const printedCnt = cadReq.filter((c) => printedMap[c.id]).length;
    const pct = cadReq.length ? Math.round((printedCnt / cadReq.length) * 100) : Math.round(+(s.project?.overall_progress_pct ?? 0));
    $("overallPct").textContent = pct + "%";
    $("ring").style.setProperty("--p", pct);
    $("generated").textContent = "מעודכן ל-" + new Date(s.generated_at || Date.now()).toLocaleString("he-IL");

    const subs = s.subsystems || [];
    $("subsystems").innerHTML = subs.map((x) => `
      <div class="card">
        <div class="card-top"><b>${esc(x.name)}</b><span class="card-num">${x.progress_pct ?? 0}%</span></div>
        <div class="muted">${x.component_count ?? 0} פריטים</div>
        <div class="bar"><i style="width:${+x.progress_pct || 0}%"></i></div>
      </div>`).join("");

    const acts = [...(s.activity?.activity_log || []), ...(s.activity?.recent_commits || [])];
    $("actCount").textContent = `${acts.length} עדכונים`;
    $("activity").innerHTML = acts.slice(0, 15).map((a) => {
      const t = a.timestamp || a.date || "";
      const msg = a.message || a.subject || a.text || "";
      return `<li><div>${esc(msg)}</div><small>${esc(a.author || a.actor || "")}${t ? " • " + esc(new Date(t).toLocaleString("he-IL")) : ""}</small></li>`;
    }).join("") || "<li class='muted'>אין פעילות</li>";

    const sel = $("stlSelect");
    const assets = stlList(true);
    sel.innerHTML =
      `<option value="__assembled__">🤖 EEZYbotARM MK2 — זרוע מחוברת</option>` +
      `<option value="__all__">🧩 כל 19 החלקים פרוסים</option>` +
      assets.map((a) => `<option value="${esc(a.url)}">${esc(a.label)} (${esc(a.name)})</option>`).join("");
    sel.value = currentMode;

    renderInventory();
    renderPrinting();
  }

  // ---------------- Events ----------------
  $("refreshBtn").addEventListener("click", () => loadState(true));
  $("stlSelect").addEventListener("change", (e) => render3D(e.target.value));
  $("resetCamBtn").addEventListener("click", resetCamera);
  $("demoBtn").addEventListener("click", toggleDemo);
  $("openAssembledBtn").addEventListener("click", () => openInViewer("__assembled__"));
  $("invSearch").addEventListener("input", renderInventory);

  $("explodeSlider").addEventListener("input", (e) => {
    explodeFactor = (+e.target.value) / 100;
    $("explodeVal").textContent = e.target.value + "%";
    draw();
  });

  $("resetInvBtn").addEventListener("click", () => {
    inventory = JSON.parse(JSON.stringify(DEFAULT_INVENTORY));
    saveJSON(LS_INV, inventory);
    renderInventory();
  });

  $("addInvForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const name = $("newInvName").value.trim();
    if (!name) return;
    inventory.push({
      id: "inv_" + Date.now(),
      name,
      img: null,
      total: Math.max(1, +$("newInvQty").value || 1),
      used: 0,
      note: $("newInvNote").value.trim(),
    });
    saveJSON(LS_INV, inventory);
    $("newInvName").value = ""; $("newInvQty").value = "1"; $("newInvNote").value = "";
    renderInventory();
  });

  $("addShopForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const name = $("newShopName").value.trim();
    if (!name) return;
    shopping.push({
      id: "shop_" + Date.now(),
      name,
      qty: $("newShopQty").value.trim() || "1",
      note: $("newShopNote").value.trim(),
      bought: false,
    });
    saveJSON(LS_SHOP, shopping);
    $("newShopName").value = ""; $("newShopQty").value = "1"; $("newShopNote").value = "";
    renderInventory();
  });

  document.addEventListener("input", (e) => {
    const j = e.target.dataset.j;
    if (j != null) {
      if (demoRunning) toggleDemo();
      setJointValue(+j, +e.target.value);
      draw();
      return;
    }
    if (e.target.id === "speedSlider") return updateCmd(false);

    const usedId = e.target.dataset.invUsedIn;
    if (usedId) {
      const it = inventory.find((x) => x.id === usedId);
      if (it) { it.used = Math.max(0, Math.min(it.total, +e.target.value || 0)); saveJSON(LS_INV, inventory); renderInventory(); }
      return;
    }
    const totId = e.target.dataset.invTotalIn;
    if (totId) {
      const it = inventory.find((x) => x.id === totId);
      if (it) { it.total = Math.max(0, +e.target.value || 0); if (it.used > it.total) it.used = it.total; saveJSON(LS_INV, inventory); renderInventory(); }
      return;
    }
    const noteId = e.target.dataset.invNote;
    if (noteId) {
      const it = inventory.find((x) => x.id === noteId);
      if (it) { it.note = e.target.value; saveJSON(LS_INV, inventory); }
    }
  });

  document.addEventListener("change", (e) => {
    const st = e.target.dataset.shopToggle;
    if (st) {
      const it = shopping.find((x) => x.id === st);
      if (it) { it.bought = e.target.checked; saveJSON(LS_SHOP, shopping); renderInventory(); }
      return;
    }
    const pt = e.target.dataset.printToggle;
    if (pt) {
      printedMap[pt] = e.target.checked;
      saveJSON(LS_PRINTED, printedMap);
      renderUI();
    }
  });

  document.addEventListener("click", (e) => {
    const z = e.target.closest("[data-zoom-img]");
    if (z) { $("imgModalSrc").src = z.dataset.zoomImg; $("imgModalCap").textContent = z.dataset.zoomCap || ""; $("imgModal").classList.remove("hidden"); return; }
    if (e.target.closest("#imgModal")) { $("imgModal").classList.add("hidden"); return; }

    const v = e.target.closest("[data-view-stl]");
    if (v) return openInViewer(v.dataset.viewStl);

    const m = e.target.closest("[data-mode]");
    if (m) return render3D(m.dataset.mode);

    const pf = e.target.closest("[data-pfilter]");
    if (pf) { printFilter = pf.dataset.pfilter; return state && renderPrinting(); }

    const sf = e.target.closest("[data-sfilter]");
    if (sf) { shopFilter = sf.dataset.sfilter; return renderShopping(); }

    const iu = e.target.closest("[data-inv-used]");
    if (iu) {
      const it = inventory.find((x) => x.id === iu.dataset.invUsed);
      if (it) { it.used = Math.max(0, Math.min(it.total, (+it.used || 0) + (+iu.dataset.delta))); saveJSON(LS_INV, inventory); renderInventory(); }
      return;
    }
    const itot = e.target.closest("[data-inv-total]");
    if (itot) {
      const it = inventory.find((x) => x.id === itot.dataset.invTotal);
      if (it) { it.total = Math.max(0, (+it.total || 0) + (+itot.dataset.delta)); if (it.used > it.total) it.used = it.total; saveJSON(LS_INV, inventory); renderInventory(); }
      return;
    }
    const idel = e.target.closest("[data-inv-del]");
    if (idel) {
      inventory = inventory.filter((x) => x.id !== idel.dataset.invDel);
      saveJSON(LS_INV, inventory);
      return renderInventory();
    }
    const sdel = e.target.closest("[data-shop-del]");
    if (sdel) {
      shopping = shopping.filter((x) => x.id !== sdel.dataset.shopDel);
      saveJSON(LS_SHOP, shopping);
      return renderInventory();
    }

    const pr = e.target.closest("[data-preset]");
    if (pr) {
      if (demoRunning) toggleDemo();
      if (pr.dataset.preset === "stop") return updateCmd(true);
      PRESETS[pr.dataset.preset].forEach((val, i) => setJointValue(i, val));
      draw();
    }
  });

  initJointControls();
  renderInventory();
  loadState(true);
  setInterval(() => loadState(false), 30000);
})();
