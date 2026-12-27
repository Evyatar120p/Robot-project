// Robot Arm 5-DOF Dashboard — Tabs, BOM, 3D Print/STL + Assembled WebGL Viewer + Remote UI.
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const STATUS_HE = { done: "הושלם", completed: "הושלם", in_progress: "בתהליך", todo: "לביצוע", pending: "ממתין", not_started: "לא התחיל", blocked: "חסום" };
let state = null;

// ---------------- Tabs ----------------
function switchTab(name) {
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".view-tab").forEach((m) => m.classList.toggle("active", m.id === "tab-" + name));
  if (name === "overview") requestAnimationFrame(draw);
}
$("tabs").addEventListener("click", (e) => {
  const b = e.target.closest(".tab");
  if (b) switchTab(b.dataset.tab);
});

// ---------------- Data ----------------
async function loadState() {
  try {
    const r = await fetch("data/state.json?t=" + Date.now(), { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    state = await r.json();
    render();
  } catch (e) {
    $("generated").textContent = "שגיאה בטעינת נתונים: " + e.message;
  }
}

function overallPct(s) {
  const p = s.project || {};
  let v = p.overall_progress_pct ?? p.progress_pct ?? s.overall_progress_pct;
  if (v == null && s.components?.length) v = s.components.reduce((a, c) => a + (+c.progress_pct || 0), 0) / s.components.length;
  return Math.round((+v || 0) * 10) / 10;
}

function render() {
  const s = state;
  const pct = overallPct(s);
  $("overallPct").textContent = pct + "%";
  $("ring").style.setProperty("--p", pct);
  $("generated").textContent = "עודכן: " + new Date(s.generated_at || Date.now()).toLocaleString("he-IL");

  const subs = s.subsystems || [];
  const subName = Object.fromEntries(subs.map((x) => [x.id, x.name]));
  $("subsystems").innerHTML = subs.map((x) => `
    <div class="card"><b>${esc(x.name)}</b>
      <div class="muted">${x.component_count ?? ""} רכיבים • ${x.progress_pct ?? 0}%</div>
      <div class="bar"><i style="width:${+x.progress_pct || 0}%"></i></div></div>`).join("");

  // Tab 2: Components in use (non-CAD)
  const inUseSubs = subs.filter((x) => x.id !== "cad_print");
  const f = $("subFilter"), curF = f.value;
  f.innerHTML = `<option value="">כל הקטגוריות</option>` + inUseSubs.map((x) => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join("");
  f.value = curF;

  const inUse = (s.components || []).filter((c) => c.subsystem !== "cad_print" && (!f.value || c.subsystem === f.value));
  $("inUseBody").innerHTML = inUse.map((c) => `
    <tr>
      <td><b>${esc(c.name)}</b></td>
      <td>${c.qty ?? 1}</td>
      <td>${esc(subName[c.subsystem] || c.subsystem)}</td>
      <td><span class="st ${esc(c.status)}">${esc(STATUS_HE[c.status] || c.status)}</span></td>
      <td><div class="bar" style="margin:0;min-width:70px"><i style="width:${+c.progress_pct || 0}%"></i></div><small>${c.progress_pct ?? 0}%</small></td>
      <td class="muted">${esc(c.notes)}</td>
    </tr>`).join("");

  // Tab 3: Printable parts & STL status
  const cad = (s.components || []).filter((c) => c.subsystem === "cad_print");
  const stlReady = cad.filter((c) => c.stl_url).length;
  const printed = cad.filter((c) => c.status === "done" || c.status === "completed").length;
  $("printStats").innerHTML = `
    <div class="card"><b>סה"כ פריטי CAD/הדפסה</b><div class="muted">${cad.length} פריטים</div></div>
    <div class="card"><b>STL מוכן ומקושר</b><div class="muted">${stlReady} קבצים מוכנים לצפייה</div></div>
    <div class="card"><b>הושלמו</b><div class="muted">${printed} / ${cad.length}</div></div>`;

  $("printBody").innerHTML = cad.map((c) => `
    <tr title="${esc(c.notes)}">
      <td><b>${esc(c.name)}</b></td>
      <td><span class="st ${esc(c.status)}">${esc(STATUS_HE[c.status] || c.status)}</span></td>
      <td>${c.stl_file ? `<code>${esc(c.stl_file)}</code>` : `<span class="muted">טרם יוצא</span>`}</td>
      <td class="muted">${esc(c.slicer_preset || "—")}</td>
      <td><div class="bar" style="margin:0;min-width:70px"><i style="width:${+c.progress_pct || 0}%"></i></div><small>${c.progress_pct ?? 0}%</small></td>
      <td>${c.stl_url ? `<button class="view" data-stl="${esc(c.stl_url)}">צפה ב-3D</button>` : "—"}</td>
    </tr>`).join("");

  // Activity
  const acts = Array.isArray(s.activity) ? s.activity : [...(s.activity?.activity_log || []), ...(s.activity?.recent_commits || [])];
  $("activity").innerHTML = acts.slice(0, 25).map((a) => {
    if (typeof a === "string") return `<li>${esc(a)}</li>`;
    const t = a.timestamp || a.date || a.at || a.time || "";
    const msg = a.message || a.subject || a.text || a.title || a.summary || JSON.stringify(a);
    return `<li><div>${esc(msg)}</div><small>${esc(a.author || a.actor || a.owner || "")} ${t ? "• " + esc(new Date(t).toLocaleString("he-IL")) : ""}</small></li>`;
  }).join("") || "<li class='muted'>אין פעילות</li>";

  // STL Dropdown
  const sel = $("stlSelect"), curStl = sel.value;
  const assets = stlList(true);
  sel.innerHTML =
    `<option value="__assembled__">🤖 הרכבה מחוברת (כל הזרוע)</option>` +
    `<option value="__all__">🧩 כל החלקים פרוסים (רשת)</option>` +
    assets.map((a) => `<option value="${esc(a.url)}">${esc(a.name)}</option>`).join("");
  sel.value = curStl && [...sel.options].some((o) => o.value === curStl) ? curStl : "__assembled__";
  if (!viewer.loadedKey) showSelection();
}

function stlList(includePreview = false) {
  const raw = state?.stl_assets;
  const arr = Array.isArray(raw) ? raw : (raw?.files || raw?.assets || []);
  const out = arr.map((a) => ({ name: a.file || a.filename || a.name, url: a.url || a.stl_url || "stl/" + (a.file || a.filename || a.name) })).filter((a) => a.name);
  if (!out.length) (state?.components || []).forEach((c) => c.stl_url && out.push({ name: c.stl_file, url: c.stl_url }));
  return includePreview ? out : out.filter((a) => !/cutaway|preview/i.test(a.name));
}

function openInViewer(mode) {
  switchTab("overview");
  const sel = $("stlSelect");
  if ([...sel.options].some((o) => o.value === mode)) sel.value = mode;
  showSelection();
  $("viewer").scrollIntoView({ behavior: "smooth", block: "center" });
}

document.addEventListener("click", (e) => {
  const v = e.target.closest("button.view");
  if (v) return openInViewer(v.dataset.stl);
  const m = e.target.closest("[data-mode]");
  if (m) return openInViewer(m.dataset.mode);
});
$("openAssembledBtn").addEventListener("click", () => openInViewer("__assembled__"));
$("stlSelect").addEventListener("change", showSelection);
$("subFilter").addEventListener("change", render);

// ---------------- STL Parsing ----------------
function parseSTL(buf) {
  const dv = new DataView(buf);
  const n = buf.byteLength >= 84 ? dv.getUint32(80, true) : 0;
  if (84 + n * 50 === buf.byteLength) {
    const pos = new Float32Array(n * 9), nor = new Float32Array(n * 9);
    for (let i = 0; i < n; i++) {
      const o = 84 + i * 50;
      for (let v = 0; v < 3; v++) for (let k = 0; k < 3; k++) {
        pos[i * 9 + v * 3 + k] = dv.getFloat32(o + 12 + v * 12 + k * 4, true);
        nor[i * 9 + v * 3 + k] = dv.getFloat32(o + k * 4, true);
      }
    }
    return fixNormals(pos, nor);
  }
  const txt = new TextDecoder().decode(buf);
  const vs = [...txt.matchAll(/vertex\s+(\S+)\s+(\S+)\s+(\S+)/g)].map((m) => [+m[1], +m[2], +m[3]]).flat();
  const pos = new Float32Array(vs);
  return fixNormals(pos, new Float32Array(pos.length));
}
function fixNormals(p, nm) {
  for (let i = 0; i < p.length; i += 9) {
    const ax = p[i + 3] - p[i], ay = p[i + 4] - p[i + 1], az = p[i + 5] - p[i + 2];
    const bx = p[i + 6] - p[i], by = p[i + 7] - p[i + 1], bz = p[i + 8] - p[i + 2];
    let x = ay * bz - az * by, y = az * bx - ax * bz, z = ax * by - ay * bx;
    const l = Math.hypot(x, y, z) || 1; x /= l; y /= l; z /= l;
    for (let v = 0; v < 3; v++) { nm[i + v * 3] = x; nm[i + v * 3 + 1] = y; nm[i + v * 3 + 2] = z; }
  }
  return { pos: p, nor: nm };
}

// ---------------- WebGL Viewer ----------------
const viewer = { meshes: [], yaw: 0.75, pitch: 0.45, dist: 320, center: [0, 0, 80], loadedKey: null };
const canvas = $("viewer");
const gl = canvas.getContext("webgl", { antialias: true });
const VS = `attribute vec3 p;attribute vec3 n;uniform mat4 m;varying vec3 vn;void main(){vn=n;gl_Position=m*vec4(p,1.0);}`;
const FS = `precision mediump float;varying vec3 vn;uniform vec3 c;void main(){vec3 l=normalize(vec3(0.4,0.8,0.6));float d=abs(dot(normalize(vn),l));gl_FragColor=vec4(c*(0.28+0.72*d),1.0);}`;
let prog;
if (gl) {
  const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); return o; };
  prog = gl.createProgram();
  gl.attachShader(prog, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FS));
  gl.linkProgram(prog); gl.useProgram(prog); gl.enable(gl.DEPTH_TEST);
} else $("viewerInfo").textContent = "WebGL לא נתמך בדפדפן זה";

const COLORS = [[0.22, 0.74, 0.97], [0.96, 0.62, 0.04], [0.13, 0.77, 0.37], [0.93, 0.27, 0.6], [0.66, 0.55, 0.98], [0.98, 0.8, 0.2], [0.4, 0.9, 0.85], [0.95, 0.45, 0.3]];
const cache = new Map();
async function fetchMesh(url) {
  if (!cache.has(url)) cache.set(url, fetch(url).then((r) => { if (!r.ok) throw new Error(url + " " + r.status); return r.arrayBuffer(); }).then(parseSTL));
  return cache.get(url);
}
function bbox(p) {
  const mn = [Infinity, Infinity, Infinity], mx = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < p.length; i += 3) for (let k = 0; k < 3; k++) { mn[k] = Math.min(mn[k], p[i + k]); mx[k] = Math.max(mx[k], p[i + k]); }
  return { mn, mx };
}

// Assembled arm placement (centers each part in XY and stacks along Z / arm chain)
const ASSEMBLED_SPEC = [
  { file: "base_housing.stl", pos: [0, 0, 0], rotY: 0, color: [0.22, 0.74, 0.97] },
  { file: "bearing_spacer.stl", pos: [0, 0, 48], rotY: 0, color: [0.96, 0.62, 0.04] },
  { file: "turret_hub.stl", pos: [0, 0, 56], rotY: 0, color: [0.13, 0.77, 0.37] },
  { file: "shoulder_link.stl", pos: [0, 0, 108], rotY: -Math.PI / 2, color: [0.66, 0.55, 0.98] },
  { file: "elbow_link.stl", pos: [0, 0, 228], rotY: -Math.PI / 3, color: [0.98, 0.8, 0.2] },
  { file: "servo_clevis_bracket.stl", pos: [92, 0, 282], rotY: 0, color: [0.93, 0.27, 0.6] },
  { file: "gripper_finger_left.stl", pos: [122, 16, 290], rotY: 0, color: [0.4, 0.9, 0.85] },
  { file: "gripper_finger_right.stl", pos: [122, -16, 290], rotY: 0, color: [0.4, 0.9, 0.85] },
];

function transformMesh(m, offset, rotY) {
  const b = bbox(m.pos);
  const cx = (b.mn[0] + b.mx[0]) / 2, cy = (b.mn[1] + b.mx[1]) / 2, z0 = b.mn[2];
  const cr = Math.cos(rotY), sr = Math.sin(rotY);
  const p = new Float32Array(m.pos.length), nm = new Float32Array(m.nor.length);
  for (let i = 0; i < p.length; i += 3) {
    const x = m.pos[i] - cx, y = m.pos[i + 1] - cy, z = m.pos[i + 2] - z0;
    p[i] = x * cr + z * sr + offset[0];
    p[i + 1] = y + offset[1];
    p[i + 2] = -x * sr + z * cr + offset[2];
    const nx = m.nor[i], ny = m.nor[i + 1], nz = m.nor[i + 2];
    nm[i] = nx * cr + nz * sr; nm[i + 1] = ny; nm[i + 2] = -nx * sr + nz * cr;
  }
  return { pos: p, nor: nm };
}

async function showSelection() {
  if (!gl || !state) return;
  const v = $("stlSelect").value;
  document.querySelectorAll("[data-mode]").forEach((b) => b.classList.toggle("active", b.dataset.mode === v));
  const key = v + "|" + (state.stl_assets?.length || 0);
  viewer.loadedKey = key;
  $("viewerInfo").textContent = "טוען מודלים…";

  viewer.meshes.forEach((m) => { gl.deleteBuffer(m.pb); gl.deleteBuffer(m.nb); });
  viewer.meshes = [];
  const gmn = [Infinity, Infinity, Infinity], gmx = [-Infinity, -Infinity, -Infinity];
  let tris = 0;

  const pushMesh = (p, nor, color) => {
    for (let j = 0; j < p.length; j += 3) for (let k = 0; k < 3; k++) {
      gmn[k] = Math.min(gmn[k], p[j + k]); gmx[k] = Math.max(gmx[k], p[j + k]);
    }
    const pb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, pb); gl.bufferData(gl.ARRAY_BUFFER, p, gl.STATIC_DRAW);
    const nb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, nb); gl.bufferData(gl.ARRAY_BUFFER, nor, gl.STATIC_DRAW);
    viewer.meshes.push({ pb, nb, count: p.length / 3, color });
    tris += p.length / 9;
  };

  if (v === "__assembled__") {
    const byName = Object.fromEntries(stlList(true).map((a) => [a.name, a.url]));
    const items = ASSEMBLED_SPEC.filter((s) => byName[s.file]);
    const loaded = await Promise.all(items.map((s) => fetchMesh(byName[s.file]).catch(() => null)));
    if (viewer.loadedKey !== key) return;
    loaded.forEach((m, i) => {
      if (!m || !m.pos.length) return;
      const t = transformMesh(m, items[i].pos, items[i].rotY);
      pushMesh(t.pos, t.nor, items[i].color);
    });
  } else {
    const list = v === "__all__" ? stlList(false) : stlList(true).filter((a) => a.url === v);
    const parsed = await Promise.all(list.map((a) => fetchMesh(a.url).catch(() => null)));
    if (viewer.loadedKey !== key) return;
    let cursor = 0, rowY = 0, rowH = 0;
    const cols = Math.ceil(Math.sqrt(parsed.length));
    parsed.forEach((m, i) => {
      if (!m || !m.pos.length) return;
      const b = bbox(m.pos), w = b.mx[0] - b.mn[0], d = b.mx[1] - b.mn[1];
      if (i && i % cols === 0) { cursor = 0; rowY += rowH + 15; rowH = 0; }
      const off = [cursor - b.mn[0], rowY - b.mn[1], -b.mn[2]];
      cursor += w + 15; rowH = Math.max(rowH, d);
      const p = new Float32Array(m.pos.length);
      for (let j = 0; j < p.length; j += 3) for (let k = 0; k < 3; k++) p[j + k] = m.pos[j + k] + off[k];
      pushMesh(p, m.nor, COLORS[i % COLORS.length]);
    });
  }

  if (viewer.meshes.length) {
    viewer.center = [0, 1, 2].map((k) => (gmn[k] + gmx[k]) / 2);
    viewer.dist = Math.max(...[0, 1, 2].map((k) => gmx[k] - gmn[k])) * 1.65 || 200;
  }
  $("viewerInfo").textContent = `${viewer.meshes.length} חלקים • ${tris.toLocaleString()} משולשים • גרור לסיבוב, גלגלת לזום`;
  draw();
}

function mul(a, b) { const o = new Array(16); for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + j] * b[i * 4 + k]; o[i * 4 + j] = s; } return o; }
function draw() {
  if (!gl || !canvas.clientWidth) return;
  const dpr = window.devicePixelRatio || 1, w = canvas.clientWidth * dpr, h = canvas.clientHeight * dpr;
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  gl.viewport(0, 0, w, h); gl.clearColor(0.04, 0.06, 0.12, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  const f = 1 / Math.tan(0.4), near = viewer.dist / 50, far = viewer.dist * 20, a = w / h;
  const P = [f / a, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) / (near - far), -1, 0, 0, (2 * far * near) / (near - far), 0];
  const cy = Math.cos(viewer.yaw), sy = Math.sin(viewer.yaw), cp = Math.cos(viewer.pitch), sp = Math.sin(viewer.pitch);
  const Rz = [cy, sy, 0, 0, -sy, cy, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
  const Rx = [1, 0, 0, 0, 0, sp, -cp, 0, 0, cp, sp, 0, 0, 0, 0, 1];
  const [cx, cyy, cz] = viewer.center;
  const T = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -cx, -cyy, -cz, 1];
  const V = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, -viewer.dist, 1];
  const M = mul(P, mul(V, mul(Rx, mul(Rz, T))));
  gl.uniformMatrix4fv(gl.getUniformLocation(prog, "m"), false, new Float32Array(M));
  const pl = gl.getAttribLocation(prog, "p"), nl = gl.getAttribLocation(prog, "n");
  for (const m of viewer.meshes) {
    gl.uniform3fv(gl.getUniformLocation(prog, "c"), m.color);
    gl.bindBuffer(gl.ARRAY_BUFFER, m.pb); gl.enableVertexAttribArray(pl); gl.vertexAttribPointer(pl, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, m.nb); gl.enableVertexAttribArray(nl); gl.vertexAttribPointer(nl, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, m.count);
  }
}
let drag = null;
canvas.addEventListener("pointerdown", (e) => { drag = [e.clientX, e.clientY]; canvas.setPointerCapture(e.pointerId); });
canvas.addEventListener("pointermove", (e) => {
  if (!drag) return;
  viewer.yaw += (e.clientX - drag[0]) * 0.01;
  viewer.pitch = Math.max(-1.5, Math.min(1.5, viewer.pitch + (e.clientY - drag[1]) * 0.01));
  drag = [e.clientX, e.clientY]; draw();
});
canvas.addEventListener("pointerup", () => (drag = null));
canvas.addEventListener("wheel", (e) => { e.preventDefault(); viewer.dist *= e.deltaY > 0 ? 1.1 : 0.9; draw(); }, { passive: false });
window.addEventListener("resize", draw);

// ---------------- Remote Control UI (Simulation only) ----------------
const JOINTS = ["בסיס (Ch 0)", "כתף (Ch 1)", "מרפק (Ch 2)", "שורש כף יד Pitch (Ch 3)", "שורש כף יד Roll (Ch 4)", "צבת Gripper (Ch 5)"];
const angles = [90, 90, 90, 90, 90, 60];
const PRESETS = { home: [90, 90, 90, 90, 90, 60], rest: [90, 35, 140, 110, 90, 30], pick: [90, 65, 85, 120, 90, 125] };

function initRemote() {
  $("sliders").innerHTML = JOINTS.map((name, i) => `
    <div class="jrow">
      <span>${name}</span>
      <input type="range" min="0" max="180" value="${angles[i]}" data-j="${i}" />
      <b id="ang${i}">${angles[i]}°</b>
    </div>`).join("");
  updateCmd();
}
function updateCmd(stop = false) {
  const speed = +$("speedSlider").value;
  $("speedVal").textContent = speed + "°/s";
  const payload = stop ? { cmd: "stop" } : { cmd: "move", angles: [...angles], speed };
  $("cmdPreview").textContent = JSON.stringify(payload, null, 2);
}
$("sliders").addEventListener("input", (e) => {
  const j = e.target.dataset.j;
  if (j == null) return;
  angles[j] = +e.target.value;
  $("ang" + j).textContent = angles[j] + "°";
  updateCmd();
});
$("speedSlider").addEventListener("input", () => updateCmd());
document.addEventListener("click", (e) => {
  const p = e.target.closest("[data-preset]");
  if (!p) return;
  if (p.dataset.preset === "stop") return updateCmd(true);
  const arr = PRESETS[p.dataset.preset];
  arr.forEach((v, i) => { angles[i] = v; document.querySelector(`[data-j="${i}"]`).value = v; $("ang" + i).textContent = v + "°"; });
  updateCmd();
});

initRemote();
loadState();
setInterval(loadState, 15000);
