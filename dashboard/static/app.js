// Robot Arm 5-DOF Dashboard — 100% self-contained (zero external CDN deps).
(function () {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const STATUS_HE = { done: "הושלם", completed: "הושלם", in_progress: "בתהליך", todo: "לביצוע", pending: "ממתין", not_started: "לא התחיל", blocked: "חסום" };

  let state = null;
  let lastGeneratedAt = null;
  let printFilter = "all";
  let currentMode = "__assembled__";

  // ---------------- Remote Joint Angles ----------------
  const JOINTS = [
    { name: "בסיס (Ch 0)", min: 0, max: 180, val: 90 },
    { name: "כתף (Ch 1)", min: 15, max: 165, val: 75 },
    { name: "מרפק (Ch 2)", min: 15, max: 165, val: 110 },
    { name: "שורש יד Pitch (Ch 3)", min: 0, max: 180, val: 80 },
    { name: "שורש יד Roll (Ch 4)", min: 0, max: 180, val: 90 },
    { name: "צבת Gripper (Ch 5)", min: 20, max: 140, val: 65 },
  ];
  const PRESETS = {
    home: [90, 90, 90, 90, 90, 65],
    rest: [90, 45, 140, 110, 90, 35],
    pick: [90, 65, 95, 125, 90, 125],
    wave: [130, 70, 60, 100, 120, 50],
  };

  // ---------------- 4x4 Column-Major Matrix Helpers ----------------
  const I4 = () => [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1];
  function mul(a, b) {
    const o = new Float32Array(16);
    for (let c = 0; c < 4; c++)
      for (let r = 0; r < 4; r++)
        o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
    return o;
  }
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

    // Ground grid (Y=0 in Y-up space)
    const lines = [];
    for (let i = -200; i <= 200; i += 25) {
      lines.push(i, 0, -200, i, 0, 200, -200, 0, i, 200, 0, i);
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
        return { pb, nb, count: d.pos.length / 3, mn: d.mn, mx: d.mx, tris: d.tris };
      }));
    }
    return meshCache.get(url);
  }

  const cam = { yaw: 0.65, pitch: 0.42, dist: 380, target: [0, 125, 0] };
  let drawItems = []; // { gpu, color, modelFn: () => mat4 }

  const PALETTE = {
    base: [0.22, 0.30, 0.44],
    spacer: [0.85, 0.52, 0.08],
    turret: [0.14, 0.68, 0.92],
    link1: [0.32, 0.40, 0.54],
    link2: [0.42, 0.50, 0.64],
    accent: [0.22, 0.78, 0.98],
    claw: [0.68, 0.75, 0.84],
  };

  function buildAssembledDrawList(loaded) {
    // Kinematic chain in Y-up space (OpenSCAD is Z-up, so Rx(-PI/2) converts Z-up -> Y-up)
    const ZUP = Rx(-Math.PI / 2);
    const items = [];
    const getBase = () => I4();
    const getTurret = () => mul(T(0, 44.5, 0), Ry(rad(JOINTS[0].val - 90)));
    const getShoulder = () => mul(mul(getTurret(), T(0, 48, 0)), Rz(rad(90 - JOINTS[1].val)));
    const getElbow = () => mul(mul(getShoulder(), T(0, 120, 8)), Rz(rad(90 - JOINTS[2].val)));
    const getWrist = () => mul(mul(mul(getElbow(), T(0, 110, 0)), Rz(rad(90 - JOINTS[3].val))), Ry(rad(JOINTS[4].val - 90)));

    if (loaded["base_housing.stl"]) items.push({ gpu: loaded["base_housing.stl"], color: PALETTE.base, modelFn: () => mul(getBase(), ZUP) });
    if (loaded["bearing_spacer.stl"]) items.push({ gpu: loaded["bearing_spacer.stl"], color: PALETTE.spacer, modelFn: () => mul(T(0, 50, 0), ZUP) });
    if (loaded["turret_hub.stl"]) items.push({ gpu: loaded["turret_hub.stl"], color: PALETTE.turret, modelFn: () => mul(getTurret(), ZUP) });
    if (loaded["shoulder_link.stl"]) items.push({ gpu: loaded["shoulder_link.stl"], color: PALETTE.link1, modelFn: () => mul(mul(getShoulder(), T(0, 0, -4)), Rz(Math.PI / 2)) });
    if (loaded["elbow_link.stl"]) items.push({ gpu: loaded["elbow_link.stl"], color: PALETTE.link2, modelFn: () => mul(mul(getElbow(), T(0, 0, -4)), Rz(Math.PI / 2)) });
    if (loaded["servo_clevis_bracket.stl"]) items.push({ gpu: loaded["servo_clevis_bracket.stl"], color: PALETTE.accent, modelFn: () => mul(getWrist(), ZUP) });
    if (loaded["gripper_finger_left.stl"]) items.push({
      gpu: loaded["gripper_finger_left.stl"], color: PALETTE.claw,
      modelFn: () => { const open = (140 - JOINTS[5].val) / 120; return mul(mul(getWrist(), T(0, 26, 6 + open * 14)), Rz(Math.PI / 2)); }
    });
    if (loaded["gripper_finger_right.stl"]) items.push({
      gpu: loaded["gripper_finger_right.stl"], color: PALETTE.claw,
      modelFn: () => { const open = (140 - JOINTS[5].val) / 120; return mul(mul(getWrist(), T(0, 26, -(6 + open * 14))), Rz(Math.PI / 2)); }
    });
    return items;
  }

  function resetCamera() {
    if (currentMode === "__assembled__") {
      cam.yaw = 0.65; cam.pitch = 0.35; cam.dist = 420; cam.target = [0, 145, 0];
    } else if (currentMode === "__all__") {
      cam.yaw = 0.55; cam.pitch = 0.65; cam.dist = 480; cam.target = [0, 25, 0];
    } else {
      cam.yaw = 0.65; cam.pitch = 0.45; cam.dist = 200; cam.target = [0, 35, 0];
    }
    draw();
  }

  async function render3D(mode) {
    if (!gl || !state) return;
    currentMode = mode;
    $("stlSelect").value = mode;
    document.querySelectorAll("[data-mode]").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
    $("viewerLoader").classList.remove("done");

    const byName = Object.fromEntries(stlList(true).map((a) => [a.name, a.url]));
    try {
      let totalTris = 0;
      if (mode === "__assembled__") {
        $("viewerTitle").textContent = "🤖 זרוע רובוטית מחוברת (קינמטיקה חיה)";
        const names = ["base_housing.stl", "bearing_spacer.stl", "turret_hub.stl", "shoulder_link.stl", "elbow_link.stl", "servo_clevis_bracket.stl", "gripper_finger_left.stl", "gripper_finger_right.stl"].filter((n) => byName[n]);
        const loaded = {};
        await Promise.all(names.map(async (n) => { loaded[n] = await loadMeshGPU(byName[n]); }));
        drawItems = buildAssembledDrawList(loaded);
        totalTris = drawItems.reduce((a, x) => a + x.gpu.tris, 0);
        resetCamera();
      } else if (mode === "__all__") {
        $("viewerTitle").textContent = "🧩 כל חלקי ה-STL להדפסה";
        const list = stlList(false);
        const gpus = await Promise.all(list.map((a) => loadMeshGPU(a.url).catch(() => null)));
        const cols = Math.ceil(Math.sqrt(list.length));
        const colors = Object.values(PALETTE);
        const ZUP = Rx(-Math.PI / 2);
        let x = 0, z = 0, rowD = 0;
        const placed = [];
        gpus.forEach((g, i) => {
          if (!g) return;
          const w = g.mx[0] - g.mn[0], d = g.mx[1] - g.mn[1];
          if (i && i % cols === 0) { x = 0; z += rowD + 22; rowD = 0; }
          placed.push({ g, ox: x - g.mn[0], oz: z - g.mn[1], color: colors[i % colors.length] });
          x += w + 22; rowD = Math.max(rowD, d);
        });
        const cx = x / 2, cz = (z + rowD) / 2;
        drawItems = placed.map((p) => ({
          gpu: p.g, color: p.color,
          modelFn: () => mul(T(p.ox - cx, -p.g.mn[2], p.oz - cz), ZUP),
        }));
        totalTris = drawItems.reduce((a, x) => a + x.gpu.tris, 0);
        resetCamera();
      } else {
        const item = stlList(true).find((a) => a.url === mode);
        $("viewerTitle").textContent = "🔍 " + (item ? item.name : mode);
        const g = await loadMeshGPU(mode);
        const cx = (g.mn[0] + g.mx[0]) / 2, cy = (g.mn[1] + g.mx[1]) / 2, h = g.mx[2] - g.mn[2];
        const maxD = Math.max(g.mx[0] - g.mn[0], g.mx[1] - g.mn[1], h, 40);
        const ZUP = Rx(-Math.PI / 2);
        const M = mul(T(-cx, -g.mn[2], cy), ZUP);
        drawItems = [{ gpu: g, color: PALETTE.turret, modelFn: () => M }];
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
    const V = mul(mul(mul(T(0, 0, -cam.dist), Rx(cam.pitch)), Ry(cam.yaw)), T(-tx, -ty, -tz));
    const PV = mul(P, V);

    // Draw subtle ground grid
    gl.uniform1f(uUnlit, 1.0);
    gl.uniformMatrix4fv(uMVP, false, PV);
    gl.uniformMatrix4fv(uModel, false, I4());
    gl.uniform3f(uColor, 0.12, 0.19, 0.32);
    gl.bindBuffer(gl.ARRAY_BUFFER, gridBuf);
    gl.enableVertexAttribArray(aPos);
    gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 0, 0);
    gl.disableVertexAttribArray(aNor);
    gl.drawArrays(gl.LINES, 0, gridCount);

    // Draw STL meshes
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
      if (lastPinch > 0 && d > 0) { cam.dist = Math.max(80, Math.min(1400, cam.dist * (lastPinch / d))); draw(); }
      lastPinch = d;
    }
  });
  const endPtr = (e) => { pts.delete(e.pointerId); if (pts.size < 2) lastPinch = 0; };
  canvas.addEventListener("pointerup", endPtr);
  canvas.addEventListener("pointercancel", endPtr);
  canvas.addEventListener("wheel", (e) => { e.preventDefault(); cam.dist = Math.max(80, Math.min(1400, cam.dist * (e.deltaY > 0 ? 1.1 : 0.9))); draw(); }, { passive: false });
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

  // ---------------- State & UI Rendering ----------------
  function stlList(includePreview) {
    const arr = Array.isArray(state?.stl_assets) ? state.stl_assets : [];
    const out = arr.map((a) => ({ name: a.file || a.filename || a.name, url: a.url || a.stl_url || "stl/" + (a.file || a.filename || a.name) })).filter((a) => a.name);
    return includePreview ? out : out.filter((a) => !/cutaway|preview/i.test(a.name));
  }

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
    const pct = Math.round((+(s.project?.overall_progress_pct ?? 0)) * 10) / 10;
    $("overallPct").textContent = pct + "%";
    $("ring").style.setProperty("--p", pct);
    $("generated").textContent = "מעודכן ל-" + new Date(s.generated_at || Date.now()).toLocaleString("he-IL");

    const subs = s.subsystems || [];
    const subName = Object.fromEntries(subs.map((x) => [x.id, x.name]));
    $("subsystems").innerHTML = subs.map((x) => `
      <div class="card">
        <div class="card-top"><b>${esc(x.name)}</b><span class="card-num">${x.progress_pct ?? 0}%</span></div>
        <div class="muted">${x.component_count ?? 0} רכיבים</div>
        <div class="bar"><i style="width:${+x.progress_pct || 0}%"></i></div>
      </div>`).join("");

    const acts = [...(s.activity?.activity_log || []), ...(s.activity?.recent_commits || [])];
    $("actCount").textContent = `${acts.length} עדכונים`;
    $("activity").innerHTML = acts.slice(0, 20).map((a) => {
      const t = a.timestamp || a.date || "";
      const msg = a.message || a.subject || a.text || "";
      return `<li><div>${esc(msg)}</div><small>${esc(a.author || a.actor || "")}${t ? " • " + esc(new Date(t).toLocaleString("he-IL")) : ""}</small></li>`;
    }).join("") || "<li class='muted'>אין פעילות</li>";

    const sel = $("stlSelect");
    const assets = stlList(true);
    sel.innerHTML =
      `<option value="__assembled__">🤖 זרוע מחוברת (הכל יחד)</option>` +
      `<option value="__all__">🧩 כל החלקים פרוסים</option>` +
      assets.map((a) => `<option value="${esc(a.url)}">${esc(a.name)}</option>`).join("");
    sel.value = currentMode;

    const inUseSubs = subs.filter((x) => x.id !== "cad_print");
    const f = $("subFilter"), curF = f.value;
    f.innerHTML = `<option value="">כל הקטגוריות</option>` + inUseSubs.map((x) => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join("");
    f.value = curF;

    renderInUse(subName);
    renderPrinting();
  }

  const PART_IMGS = {
    bom_mg996r_servos: "img/part_01.jpg",
    bom_pca9685_drivers: "img/part_02.jpg",
    bom_arduino_nano: "img/part_03.jpg",
    bom_nodemcu_esp8266: "img/part_04.jpg",
    bom_relay_5v: "img/part_05.jpg",
    bom_psu_5v_10a: "img/part_06.jpg",
    bom_cpt_dcdc_usbc: "img/part_07.jpg",
    bom_dc_barrel_jack: "img/part_08.jpg",
    bom_dupont_ribbons: "img/part_09.jpg",
    bom_cap_1000uf: "img/part_10.jpg",
    bom_bearings_6806: "img/part_11.jpg",
    bom_m3_fasteners: "img/part_12.jpg",
    bom_m3_heat_inserts: "img/part_13.jpg",
    bom_resistors: "img/part_14.jpg",
    bom_leds: "img/part_15.jpg",
  };
  const SUB_ICON = { electronics_bom: "🔌", firmware: "💾", software_kinematics: "📐", docs_checklists: "📄" };

  function renderInUse(subName) {
    const q = $("inUseSearch").value.trim().toLowerCase();
    const sf = $("subFilter").value;
    const rows = (state.components || []).filter((c) =>
      c.subsystem !== "cad_print" && (!sf || c.subsystem === sf) && (!q || (c.name + " " + (c.notes || "")).toLowerCase().includes(q))
    );
    $("inUseBody").innerHTML = rows.map((c) => {
      const img = PART_IMGS[c.id];
      const media = img
        ? `<img class="part-thumb" src="${img}" alt="${esc(c.name)}" data-zoom-img="${img}" data-zoom-cap="${esc(c.name)}" loading="lazy" />`
        : `<div class="part-ph">${SUB_ICON[c.subsystem] || "⚙️"}</div>`;
      return `
      <tr>
        <td>${media}</td>
        <td><b>${esc(c.name)}</b></td>
        <td>${c.qty ?? 1}</td>
        <td class="muted">${esc(subName[c.subsystem] || c.subsystem)}</td>
        <td><span class="st ${esc(c.status)}">${esc(STATUS_HE[c.status] || c.status)}</span></td>
        <td><div class="bar" style="margin:0;min-width:65px"><i style="width:${+c.progress_pct || 0}%"></i></div><small class="muted">${c.progress_pct ?? 0}%</small></td>
        <td class="muted">${esc(c.notes)}</td>
      </tr>`;
    }).join("") || `<tr><td colspan="7" class="muted">לא נמצאו רכיבים תואמים</td></tr>`;
  }

  function renderPrinting() {
    const cad = (state.components || []).filter((c) => c.subsystem === "cad_print");
    const stlReady = cad.filter((c) => c.stl_url).length;
    const doneCnt = cad.filter((c) => c.status === "done" || c.status === "completed").length;
    $("printStats").innerHTML = `
      <div class="card"><div class="muted">סה"כ חלקי CAD / הדפסה</div><div class="card-num">${cad.length}</div></div>
      <div class="card"><div class="muted">קבצי STL מוכנים ומחוברים</div><div class="card-num">${stlReady}</div></div>
      <div class="card"><div class="muted">הושלמו</div><div class="card-num">${doneCnt} / ${cad.length}</div></div>`;

    const rows = cad.filter((c) => {
      if (printFilter === "ready") return Boolean(c.stl_url);
      if (printFilter === "todo") return c.status !== "done" && c.status !== "completed";
      return true;
    });
    document.querySelectorAll("[data-pfilter]").forEach((b) => b.classList.toggle("active", b.dataset.pfilter === printFilter));
    $("printBody").innerHTML = rows.map((c) => `
      <tr>
        <td><b>${esc(c.name)}</b></td>
        <td><span class="st ${esc(c.status)}">${esc(STATUS_HE[c.status] || c.status)}</span></td>
        <td>${c.stl_file ? `<code>${esc(c.stl_file)}</code>` : `<span class="muted">טרם יוצא</span>`}</td>
        <td class="muted">${esc(c.slicer_preset || "—")}</td>
        <td><div class="bar" style="margin:0;min-width:65px"><i style="width:${+c.progress_pct || 0}%"></i></div><small class="muted">${c.progress_pct ?? 0}%</small></td>
        <td>${c.stl_url ? `<button class="btn-3d" data-view-stl="${esc(c.stl_url)}">צפה ב-3D</button>` : "—"}</td>
      </tr>`).join("");
  }

  // ---------------- Remote UI ----------------
  function initRemote() {
    $("sliders").innerHTML = JOINTS.map((j, i) => `
      <div class="jrow">
        <span>${j.name}</span>
        <input type="range" min="${j.min}" max="${j.max}" value="${j.val}" data-j="${i}" />
        <b id="ang${i}">${j.val}°</b>
      </div>`).join("");
    updateCmd();
  }
  function updateCmd(stop) {
    const speed = +$("speedSlider").value;
    $("speedVal").textContent = speed + "°/s";
    const payload = stop ? { cmd: "stop" } : { cmd: "move", angles: JOINTS.map((j) => j.val), speed };
    $("cmdPreview").textContent = JSON.stringify(payload, null, 2);
  }

  // ---------------- Events ----------------
  $("refreshBtn").addEventListener("click", () => loadState(true));
  $("stlSelect").addEventListener("change", (e) => render3D(e.target.value));
  $("resetCamBtn").addEventListener("click", resetCamera);
  $("openAssembledBtn").addEventListener("click", () => openInViewer("__assembled__"));
  $("inUseSearch").addEventListener("input", () => state && renderInUse(Object.fromEntries((state.subsystems || []).map((x) => [x.id, x.name]))));
  $("subFilter").addEventListener("change", () => state && renderInUse(Object.fromEntries((state.subsystems || []).map((x) => [x.id, x.name]))));

  $("sliders").addEventListener("input", (e) => {
    const j = e.target.dataset.j;
    if (j == null) return;
    JOINTS[j].val = +e.target.value;
    $("ang" + j).textContent = JOINTS[j].val + "°";
    draw();
    updateCmd(false);
  });
  $("speedSlider").addEventListener("input", () => updateCmd(false));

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
    const pr = e.target.closest("[data-preset]");
    if (pr) {
      if (pr.dataset.preset === "stop") return updateCmd(true);
      PRESETS[pr.dataset.preset].forEach((v, i) => {
        JOINTS[i].val = v;
        document.querySelector(`[data-j="${i}"]`).value = v;
        $("ang" + i).textContent = v + "°";
      });
      draw();
      updateCmd(false);
    }
  });

  initRemote();
  loadState(true);
  setInterval(() => loadState(false), 15000);
})();
