import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { STLLoader } from "three/addons/loaders/STLLoader.js";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const STATUS_HE = { done: "הושלם", completed: "הושלם", in_progress: "בתהליך", todo: "לביצוע", pending: "ממתין", not_started: "לא התחיל", blocked: "חסום" };

let state = null;
let lastGeneratedAt = null;
let printFilter = "all";
let currentTab = "overview";
let currentMode = "__assembled__";
let wireframe = false;

// ---------------- Remote joint state (degrees) ----------------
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

// ---------------- Three.js Studio Scene ----------------
const wrap = $("canvasWrap");
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(42, 1, 1, 5000);
camera.position.set(220, 210, 260);

const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.15;
wrap.appendChild(renderer.domElement);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.07;
controls.maxPolarAngle = Math.PI * 0.49;

// Studio lighting + ground grid
scene.add(new THREE.HemisphereLight(0xdbeafe, 0x0f172a, 0.9));
const keyLight = new THREE.DirectionalLight(0xffffff, 1.35);
keyLight.position.set(180, 320, 220);
keyLight.castShadow = true;
keyLight.shadow.mapSize.set(1024, 1024);
scene.add(keyLight);
const rimLight = new THREE.DirectionalLight(0x38bdf8, 0.6);
rimLight.position.set(-220, 160, -180);
scene.add(rimLight);

const grid = new THREE.GridHelper(460, 23, 0x263b5e, 0x152238);
scene.add(grid);

const rootGroup = new THREE.Group();
scene.add(rootGroup);

// Kinematic rig handles for live animation in __assembled__ mode
let rig = null;

function resizeRenderer() {
  const w = wrap.clientWidth, h = wrap.clientHeight;
  if (!w || !h) return;
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  renderer.setSize(w, h, false);
}
new ResizeObserver(resizeRenderer).observe(wrap);
resizeRenderer();

(function animate() {
  requestAnimationFrame(animate);
  controls.update();
  renderer.render(scene, camera);
})();

// ---------------- STL Loader + Cache ----------------
const stlLoader = new STLLoader();
const geoCache = new Map();
function loadGeo(url) {
  if (!geoCache.has(url)) {
    geoCache.set(url, new Promise((res, rej) => {
      stlLoader.load(url, (g) => { g.computeVertexNormals(); res(g); }, undefined, rej);
    }));
  }
  return geoCache.get(url);
}

const MAT = {
  base: new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.48, metalness: 0.25 }),
  spacer: new THREE.MeshStandardMaterial({ color: 0xd97706, roughness: 0.3, metalness: 0.65 }),
  turret: new THREE.MeshStandardMaterial({ color: 0x0ea5e9, roughness: 0.35, metalness: 0.2 }),
  link1: new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.42, metalness: 0.25 }),
  link2: new THREE.MeshStandardMaterial({ color: 0x475569, roughness: 0.4, metalness: 0.25 }),
  accent: new THREE.MeshStandardMaterial({ color: 0x38bdf8, roughness: 0.3, metalness: 0.35 }),
  claw: new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.32, metalness: 0.55 }),
};

function makeMesh(geo, mat) {
  const m = new THREE.Mesh(geo, mat.clone());
  m.material.wireframe = wireframe;
  m.castShadow = true;
  m.receiveShadow = true;
  return m;
}

function clearRoot() {
  while (rootGroup.children.length) rootGroup.remove(rootGroup.children[0]);
  rig = null;
}

function frameObject(obj) {
  const box = new THREE.Box3().setFromObject(obj);
  if (box.isEmpty()) return;
  const center = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3());
  const maxDim = Math.max(size.x, size.y, size.z, 60);
  controls.target.copy(center);
  camera.position.set(center.x + maxDim * 1.15, center.y + maxDim * 0.85, center.z + maxDim * 1.25);
  controls.update();
}

function applyRigAngles() {
  if (!rig) return;
  const rad = (deg) => (deg * Math.PI) / 180;
  // Base yaw around Y (up)
  rig.turret.rotation.y = rad(JOINTS[0].val - 90);
  // Shoulder pitch around Z
  rig.shoulder.rotation.z = rad(90 - JOINTS[1].val);
  // Elbow pitch around Z
  rig.elbow.rotation.z = rad(90 - JOINTS[2].val);
  // Wrist pitch & roll
  rig.wristPitch.rotation.z = rad(90 - JOINTS[3].val);
  rig.wristRoll.rotation.y = rad(JOINTS[4].val - 90);
  // Gripper spread
  const open = (140 - JOINTS[5].val) / 120; // 0..1
  rig.fingerL.position.z = 6 + open * 16;
  rig.fingerR.position.z = -(6 + open * 16);
}

async function render3D(mode) {
  if (!state) return;
  currentMode = mode;
  $("stlSelect").value = mode;
  document.querySelectorAll("[data-mode]").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
  $("viewerLoader").classList.remove("done");

  const byName = Object.fromEntries(stlList(true).map((a) => [a.name, a.url]));
  clearRoot();
  let count = 0;

  try {
    if (mode === "__assembled__") {
      $("viewerTitle").textContent = "🤖 זרוע רובוטית מחוברת (קינמטיקה חיה)";
      // Convert OpenSCAD Z-up meshes into Three.js Y-up via -PI/2 around X
      const armRoot = new THREE.Group();

      // 1. Base housing (Z: 0..66 -> Y: 0..66)
      if (byName["base_housing.stl"]) {
        const g = await loadGeo(byName["base_housing.stl"]);
        const m = makeMesh(g, MAT.base);
        m.rotation.x = -Math.PI / 2;
        armRoot.add(m);
        count++;
      }
      // 2. Bearing spacer inside base top
      if (byName["bearing_spacer.stl"]) {
        const g = await loadGeo(byName["bearing_spacer.stl"]);
        const m = makeMesh(g, MAT.spacer);
        m.rotation.x = -Math.PI / 2;
        m.position.y = 50;
        armRoot.add(m);
        count++;
      }
      // 3. Rotating Turret Group (origin at base top Y=44.5 -> turret top at 108.5)
      const turret = new THREE.Group();
      turret.position.y = 44.5;
      if (byName["turret_hub.stl"]) {
        const g = await loadGeo(byName["turret_hub.stl"]);
        const m = makeMesh(g, MAT.turret);
        m.rotation.x = -Math.PI / 2;
        turret.add(m);
        count++;
      }
      armRoot.add(turret);

      // 4. Shoulder Joint at top of turret (Y = +48 above turret base = 92.5 total)
      const shoulder = new THREE.Group();
      shoulder.position.set(0, 48, 0);
      if (byName["shoulder_link.stl"]) {
        const g = await loadGeo(byName["shoulder_link.stl"]);
        // Link lies along +X (0..120), thickness Z (0..8) -> stand upright along +Y!
        const m = makeMesh(g, MAT.link1);
        m.rotation.z = Math.PI / 2;
        m.position.z = -4;
        shoulder.add(m);
        count++;
      }
      turret.add(shoulder);

      // 5. Elbow Joint at L1 = 120mm along shoulder (+Y)
      const elbow = new THREE.Group();
      elbow.position.set(0, 120, 8);
      if (byName["elbow_link.stl"]) {
        const g = await loadGeo(byName["elbow_link.stl"]);
        const m = makeMesh(g, MAT.link2);
        m.rotation.z = Math.PI / 2;
        m.position.z = -4;
        elbow.add(m);
        count++;
      }
      shoulder.add(elbow);

      // 6. Wrist Pitch + Roll at L2 = 110mm along elbow (+Y)
      const wristPitch = new THREE.Group();
      wristPitch.position.set(0, 110, 0);
      const wristRoll = new THREE.Group();
      wristPitch.add(wristRoll);
      if (byName["servo_clevis_bracket.stl"]) {
        const g = await loadGeo(byName["servo_clevis_bracket.stl"]);
        const m = makeMesh(g, MAT.accent);
        m.rotation.x = -Math.PI / 2;
        wristRoll.add(m);
        count++;
      }
      elbow.add(wristPitch);

      // 7. Gripper fingers attached directly to wristRoll top (Y = 26)
      const fingerL = new THREE.Group();
      const fingerR = new THREE.Group();
      fingerL.position.set(0, 26, 12);
      fingerR.position.set(0, 26, -12);
      if (byName["gripper_finger_left.stl"]) {
        const g = await loadGeo(byName["gripper_finger_left.stl"]);
        const m = makeMesh(g, MAT.claw);
        m.rotation.z = Math.PI / 2;
        m.position.z = -3;
        fingerL.add(m);
        count++;
      }
      if (byName["gripper_finger_right.stl"]) {
        const g = await loadGeo(byName["gripper_finger_right.stl"]);
        const m = makeMesh(g, MAT.claw);
        m.rotation.z = Math.PI / 2;
        m.position.z = -3;
        fingerR.add(m);
        count++;
      }
      wristRoll.add(fingerL, fingerR);

      rootGroup.add(armRoot);
      rig = { turret, shoulder, elbow, wristPitch, wristRoll, fingerL, fingerR };
      applyRigAngles();
      frameObject(rootGroup);
      $("viewerMeta").textContent = `${count} חלקים מחוברים • גרור לסיבוב`;
    } else if (mode === "__all__") {
      $("viewerTitle").textContent = "🧩 כל חלקי ה-STL להדפסה";
      const list = stlList(false);
      const geos = await Promise.all(list.map((a) => loadGeo(a.url).catch(() => null)));
      const cols = Math.ceil(Math.sqrt(list.length));
      const palette = [MAT.base, MAT.turret, MAT.link1, MAT.link2, MAT.accent, MAT.spacer, MAT.claw];
      let x = 0, z = 0, rowD = 0;
      geos.forEach((g, i) => {
        if (!g) return;
        const m = makeMesh(g, palette[i % palette.length]);
        m.rotation.x = -Math.PI / 2;
        const box = new THREE.Box3().setFromObject(m);
        const sz = box.getSize(new THREE.Vector3());
        if (i && i % cols === 0) { x = 0; z += rowD + 24; rowD = 0; }
        m.position.set(x - box.min.x, -box.min.y, z - box.min.z);
        x += sz.x + 24;
        rowD = Math.max(rowD, sz.z);
        rootGroup.add(m);
        count++;
      });
      frameObject(rootGroup);
      $("viewerMeta").textContent = `${count} חלקים פרוסים`;
    } else {
      const item = stlList(true).find((a) => a.url === mode);
      $("viewerTitle").textContent = `🔍 ${item ? item.name : mode}`;
      const g = await loadGeo(mode);
      const m = makeMesh(g, MAT.turret);
      m.rotation.x = -Math.PI / 2;
      const box = new THREE.Box3().setFromObject(m);
      const c = box.getCenter(new THREE.Vector3());
      m.position.set(-c.x, -box.min.y, -c.z);
      rootGroup.add(m);
      frameObject(rootGroup);
      $("viewerMeta").textContent = `${Math.round(g.attributes.position.count / 3).toLocaleString()} משולשים`;
    }
  } catch (e) {
    $("viewerMeta").textContent = "שגיאה בטעינת STL";
    console.error(e);
  } finally {
    $("viewerLoader").classList.add("done");
  }
}

// ---------------- Tabs & Navigation ----------------
function switchTab(name) {
  currentTab = name;
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".view-tab").forEach((m) => m.classList.toggle("active", m.id === "tab-" + name));
  // Show the live 3D viewer on Overview and Remote tabs!
  const show3d = name === "overview" || name === "remote";
  $("viewerSection").classList.toggle("hidden", !show3d);
  if (show3d) {
    if (name === "remote" && currentMode !== "__assembled__") render3D("__assembled__");
    requestAnimationFrame(resizeRenderer);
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

// ---------------- Data & Rendering ----------------
function stlList(includePreview = false) {
  const raw = state?.stl_assets;
  const arr = Array.isArray(raw) ? raw : (raw?.files || raw?.assets || []);
  const out = arr.map((a) => ({ name: a.file || a.filename || a.name, url: a.url || a.stl_url || "stl/" + (a.file || a.filename || a.name) })).filter((a) => a.name);
  return includePreview ? out : out.filter((a) => !/cutaway|preview/i.test(a.name));
}

async function loadState(force = false) {
  try {
    const r = await fetch("data/state.json?t=" + Date.now(), { cache: "no-store" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const data = await r.json();
    // Avoid rebuilding DOM if nothing changed (prevents UI stutter!)
    if (!force && lastGeneratedAt && data.generated_at === lastGeneratedAt) return;
    state = data;
    lastGeneratedAt = data.generated_at;
    renderUI();
    if (!rootGroup.children.length) render3D(currentMode);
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

  // Activity
  const acts = [...(s.activity?.activity_log || []), ...(s.activity?.recent_commits || [])];
  $("actCount").textContent = `${acts.length} עדכונים`;
  $("activity").innerHTML = acts.slice(0, 20).map((a) => {
    const t = a.timestamp || a.date || "";
    const msg = a.message || a.subject || a.text || "";
    return `<li><div>${esc(msg)}</div><small>${esc(a.author || a.actor || "")}${t ? " • " + esc(new Date(t).toLocaleString("he-IL")) : ""}</small></li>`;
  }).join("") || "<li class='muted'>אין פעילות</li>";

  // Dropdown
  const sel = $("stlSelect");
  const assets = stlList(true);
  sel.innerHTML =
    `<option value="__assembled__">🤖 זרוע מחוברת (הכל יחד)</option>` +
    `<option value="__all__">🧩 כל החלקים פרוסים</option>` +
    assets.map((a) => `<option value="${esc(a.url)}">${esc(a.name)}</option>`).join("");
  sel.value = currentMode;

  // Subsystems filter for Tab 2
  const inUseSubs = subs.filter((x) => x.id !== "cad_print");
  const f = $("subFilter"), curF = f.value;
  f.innerHTML = `<option value="">כל הקטגוריות</option>` + inUseSubs.map((x) => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join("");
  f.value = curF;

  renderInUse(subName);
  renderPrinting();
}

function renderInUse(subName) {
  const q = $("inUseSearch").value.trim().toLowerCase();
  const sf = $("subFilter").value;
  const rows = (state.components || []).filter((c) =>
    c.subsystem !== "cad_print" &&
    (!sf || c.subsystem === sf) &&
    (!q || (c.name + " " + (c.notes || "")).toLowerCase().includes(q))
  );
  $("inUseBody").innerHTML = rows.map((c) => `
    <tr>
      <td><b>${esc(c.name)}</b></td>
      <td>${c.qty ?? 1}</td>
      <td class="muted">${esc(subName[c.subsystem] || c.subsystem)}</td>
      <td><span class="st ${esc(c.status)}">${esc(STATUS_HE[c.status] || c.status)}</span></td>
      <td><div class="bar" style="margin:0;min-width:65px"><i style="width:${+c.progress_pct || 0}%"></i></div><small class="muted">${c.progress_pct ?? 0}%</small></td>
      <td class="muted">${esc(c.notes)}</td>
    </tr>`).join("") || `<tr><td colspan="6" class="muted">לא נמצאו רכיבים תואמים</td></tr>`;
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
function updateCmd(stop = false) {
  const speed = +$("speedSlider").value;
  $("speedVal").textContent = speed + "°/s";
  const payload = stop ? { cmd: "stop" } : { cmd: "move", angles: JOINTS.map((j) => j.val), speed };
  $("cmdPreview").textContent = JSON.stringify(payload, null, 2);
}

// ---------------- Event Listeners ----------------
$("refreshBtn").addEventListener("click", () => loadState(true));
$("stlSelect").addEventListener("change", (e) => render3D(e.target.value));
$("resetCamBtn").addEventListener("click", () => frameObject(rootGroup));
$("wireBtn").addEventListener("click", () => {
  wireframe = !wireframe;
  $("wireBtn").classList.toggle("active", wireframe);
  rootGroup.traverse((o) => { if (o.isMesh) o.material.wireframe = wireframe; });
});
$("openAssembledBtn").addEventListener("click", () => openInViewer("__assembled__"));
$("inUseSearch").addEventListener("input", () => state && renderInUse(Object.fromEntries((state.subsystems || []).map((x) => [x.id, x.name]))));
$("subFilter").addEventListener("change", () => state && renderInUse(Object.fromEntries((state.subsystems || []).map((x) => [x.id, x.name]))));

$("sliders").addEventListener("input", (e) => {
  const j = e.target.dataset.j;
  if (j == null) return;
  JOINTS[j].val = +e.target.value;
  $("ang" + j).textContent = JOINTS[j].val + "°";
  applyRigAngles();
  updateCmd();
});
$("speedSlider").addEventListener("input", () => updateCmd());

document.addEventListener("click", (e) => {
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
    applyRigAngles();
    updateCmd();
  }
});

initRemote();
loadState(true);
setInterval(() => loadState(false), 15000);
