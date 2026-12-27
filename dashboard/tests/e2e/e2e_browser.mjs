#!/usr/bin/env node
/**
 * Zero-dependency Node v24 ESM Chrome CDP + WebGL2 (SwiftShader) E2E harness.
 * Supports:
 *   node e2e_browser.mjs --self-test
 *   node e2e_browser.mjs --url <http://127.0.0.1:port/> --scenario <name> [--out <path>]
 */

// Strip proxy environment variables BEFORE any fetch, WebSocket, or Chrome spawn.
for (const k of [
  'http_proxy',
  'https_proxy',
  'HTTP_PROXY',
  'HTTPS_PROXY',
  'ALL_PROXY',
  'all_proxy',
]) {
  delete process.env[k];
}

import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';

const DEFAULT_CHROME_PATH =
  process.env.E2E_CHROME_PATH ||
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';

function parseArgs(argv) {
  const args = {
    selfTest: false,
    url: null,
    scenario: 'initial_overview',
    part: null,
    search: null,
    assertText: null,
    out: null,
    timeoutMs: 45000,
    viewport: null,
    xssId: null,
  };
  for (let i = 2; i < argv.length; i += 1) {
    const a = argv[i];
    if (a === '--self-test') args.selfTest = true;
    else if (a === '--url') args.url = argv[++i];
    else if (a === '--scenario') args.scenario = argv[++i];
    else if (a === '--part') args.part = argv[++i];
    else if (a === '--search') args.search = argv[++i];
    else if (a === '--assert-text') args.assertText = argv[++i];
    else if (a === '--out') args.out = argv[++i];
    else if (a === '--timeout-ms') args.timeoutMs = Number(argv[++i]);
    else if (a === '--viewport') args.viewport = argv[++i];
    else if (a === '--xss-id') args.xssId = argv[++i];
    else throw new Error(`Unknown CLI arg: ${a}`);
  }
  return args;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function isLocalOrDataUrl(urlStr) {
  if (!urlStr) return true;
  return (
    urlStr.startsWith('http://127.0.0.1') ||
    urlStr.startsWith('http://localhost') ||
    urlStr.startsWith('ws://127.0.0.1') ||
    urlStr.startsWith('ws://localhost') ||
    urlStr.startsWith('data:') ||
    urlStr.startsWith('blob:') ||
    urlStr.startsWith('about:') ||
    urlStr.startsWith('chrome-error:')
  );
}

class CDPClient {
  constructor(wsUrl) {
    this.wsUrl = wsUrl;
    this.ws = null;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
  }

  async connect(timeoutMs = 10000) {
    await new Promise((resolve, reject) => {
      const ws = new WebSocket(this.wsUrl);
      this.ws = ws;
      const timer = setTimeout(() => {
        reject(new Error(`WebSocket connect timeout after ${timeoutMs}ms`));
      }, timeoutMs);

      ws.addEventListener('open', () => {
        clearTimeout(timer);
        resolve();
      });
      ws.addEventListener('error', (ev) => {
        clearTimeout(timer);
        reject(new Error(`WebSocket error: ${ev?.message || 'unknown'}`));
      });
      ws.addEventListener('close', () => {
        for (const [, p] of this.pending) {
          p.reject(new Error('CDP WebSocket closed before response'));
        }
        this.pending.clear();
      });
      ws.addEventListener('message', (ev) => {
        let msg;
        try {
          msg = JSON.parse(typeof ev.data === 'string' ? ev.data : String(ev.data));
        } catch {
          return;
        }
        if (typeof msg.id === 'number') {
          const entry = this.pending.get(msg.id);
          if (entry) {
            this.pending.delete(msg.id);
            if (msg.error) {
              entry.reject(
                new Error(`CDP error ${msg.error.code}: ${msg.error.message}`)
              );
            } else {
              entry.resolve(msg.result || {});
            }
          }
        } else if (msg.method) {
          const handlers = this.listeners.get(msg.method);
          if (handlers) {
            for (const h of handlers) {
              try {
                h(msg.params || {}, msg.sessionId || null);
              } catch {
                // listener error should not crash CDP loop
              }
            }
          }
        }
      });
    });
  }

  on(method, fn) {
    if (!this.listeners.has(method)) this.listeners.set(method, []);
    this.listeners.get(method).push(fn);
  }

  send(method, params = {}, sessionId = null, timeoutMs = 15000) {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      return Promise.reject(new Error(`WebSocket not open for ${method}`));
    }
    const id = this.nextId++;
    const payload = { id, method, params };
    if (sessionId) payload.sessionId = sessionId;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error(`CDP timeout (${timeoutMs}ms) on ${method}`));
      }, timeoutMs);
      this.pending.set(id, {
        resolve: (res) => {
          clearTimeout(timer);
          resolve(res);
        },
        reject: (err) => {
          clearTimeout(timer);
          reject(err);
        },
      });
      this.ws.send(JSON.stringify(payload));
    });
  }

  closeSocket() {
    try {
      if (this.ws && this.ws.readyState <= WebSocket.OPEN) {
        this.ws.close();
      }
    } catch {
      // ignore
    }
  }
}

async function launchChrome() {
  if (!fs.existsSync(DEFAULT_CHROME_PATH)) {
    throw new Error(`Chrome binary not found at: ${DEFAULT_CHROME_PATH}`);
  }
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'e2e_chrome_'));
  const chromeArgs = [
    '--headless=new',
    '--no-sandbox',
    '--disable-gpu-sandbox',
    '--enable-webgl',
    '--use-gl=angle',
    '--use-angle=swiftshader',
    '--enable-unsafe-swiftshader',
    '--no-proxy-server',
    '--remote-debugging-port=0',
    `--user-data-dir=${userDataDir}`,
    '--no-first-run',
    '--no-default-browser-check',
    'about:blank',
  ];

  const proc = spawn(DEFAULT_CHROME_PATH, chromeArgs, {
    stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env },
    windowsHide: true,
  });

  let stderrBuf = '';
  let wsUrl = null;

  const wsPromise = new Promise((resolve, reject) => {
    const deadline = setTimeout(() => {
      // Fallback: check DevToolsActivePort before giving up
      const portFile = path.join(userDataDir, 'DevToolsActivePort');
      if (fs.existsSync(portFile)) {
        const lines = fs
          .readFileSync(portFile, 'utf8')
          .split(/\r?\n/)
          .filter(Boolean);
        if (lines.length >= 2) {
          resolve(`ws://127.0.0.1:${lines[0]}${lines[1]}`);
          return;
        }
      }
      reject(
        new Error(
          `Timed out waiting for Chrome DevTools WS URL. stderr=${stderrBuf}`
        )
      );
    }, 15000);

    proc.stderr.on('data', (chunk) => {
      stderrBuf += chunk.toString('utf8');
      const m = stderrBuf.match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (m && !wsUrl) {
        wsUrl = m[1];
        clearTimeout(deadline);
        resolve(wsUrl);
      }
    });

    proc.once('exit', (code, signal) => {
      if (!wsUrl) {
        clearTimeout(deadline);
        reject(
          new Error(
            `Chrome exited prematurely (code=${code}, signal=${signal}). stderr=${stderrBuf}`
          )
        );
      }
    });
  });

  const discoveredWsUrl = await wsPromise;
  return { proc, userDataDir, wsUrl: discoveredWsUrl };
}

async function closeChromeCleanly(proc, cdp, userDataDir) {
  try {
    if (cdp && cdp.ws && cdp.ws.readyState === WebSocket.OPEN) {
      await Promise.race([
        cdp.send('Browser.close', {}, null, 3000),
        sleep(3000),
      ]);
    }
  } catch {
    // fallback below
  }
  try {
    if (cdp) cdp.closeSocket();
  } catch {
    // ignore
  }

  if (proc && proc.exitCode === null) {
    const exited = await new Promise((resolve) => {
      const t = setTimeout(() => resolve(false), 3000);
      proc.once('exit', () => {
        clearTimeout(t);
        resolve(true);
      });
    });
    if (!exited && proc.pid) {
      if (process.platform === 'win32') {
        try {
          spawnSync('taskkill', ['/PID', String(proc.pid), '/T', '/F'], {
            stdio: 'ignore',
            windowsHide: true,
          });
        } catch {
          // ignore
        }
      }
      try {
        proc.kill('SIGKILL');
      } catch {
        // ignore
      }
      await sleep(250);
    }
  }

  if (userDataDir) {
    try {
      fs.rmSync(userDataDir, {
        recursive: true,
        force: true,
        maxRetries: 8,
        retryDelay: 120,
      });
    } catch {
      // best-effort
    }
  }
}

async function setupPageSession(cdp) {
  const { targetInfos } = await cdp.send('Target.getTargets');
  let pageTarget = (targetInfos || []).find((t) => t.type === 'page');
  if (!pageTarget) {
    const created = await cdp.send('Target.createTarget', {
      url: 'about:blank',
    });
    pageTarget = { targetId: created.targetId };
  }
  const { sessionId } = await cdp.send('Target.attachToTarget', {
    targetId: pageTarget.targetId,
    flatten: true,
  });
  await cdp.send('Page.enable', {}, sessionId);
  await cdp.send('Runtime.enable', {}, sessionId);
  await cdp.send('Network.enable', {}, sessionId);
  await cdp.send('Log.enable', {}, sessionId);
  await cdp.send('DOM.enable', {}, sessionId);
  return { sessionId, targetId: pageTarget.targetId };
}

function createDiagnosticsTracker(cdp, sessionId) {
  const state = {
    exceptions: [],
    consoleErrors: [],
    networkErrors: [],
    loadingFailures: [],
    logErrors: [],
    externalRequests: [],
    apiCalls: [],
  };

  cdp.on('Runtime.exceptionThrown', (params, sid) => {
    if (sid && sid !== sessionId) return;
    const det = params.exceptionDetails || {};
    state.exceptions.push(
      det.exception?.description || det.text || 'Runtime exception'
    );
  });

  cdp.on('Runtime.consoleAPICalled', (params, sid) => {
    if (sid && sid !== sessionId) return;
    if (params.type === 'error') {
      const msg = (params.args || [])
        .map((a) => a.value ?? a.description ?? a.type)
        .join(' ');
      state.consoleErrors.push(msg || 'console.error');
    }
  });

  cdp.on('Network.requestWillBeSent', (params, sid) => {
    if (sid && sid !== sessionId) return;
    const url = params.request?.url || '';
    if (!isLocalOrDataUrl(url)) {
      state.externalRequests.push(url);
    }
    if (url.includes('/api/')) {
      state.apiCalls.push({
        requestId: params.requestId,
        method: params.request?.method || 'GET',
        url,
        status: null,
      });
    }
  });

  cdp.on('Network.responseReceived', (params, sid) => {
    if (sid && sid !== sessionId) return;
    const resp = params.response || {};
    for (const c of state.apiCalls) {
      if (c.requestId === params.requestId) c.status = resp.status;
    }
    if (resp.status >= 400) {
      state.networkErrors.push({
        url: resp.url,
        status: resp.status,
        statusText: resp.statusText || '',
      });
    }
  });

  cdp.on('Network.loadingFailed', (params, sid) => {
    if (sid && sid !== sessionId) return;
    if (params.canceled) return;
    state.loadingFailures.push({
      errorText: params.errorText || 'loadingFailed',
      type: params.type || '',
    });
  });

  cdp.on('Log.entryAdded', (params, sid) => {
    if (sid && sid !== sessionId) return;
    const entry = params.entry || {};
    // Explicitly ignore SwiftShader ReadPixels performance warnings (`level === 'warning'`).
    if (entry.level === 'error') {
      state.logErrors.push({
        source: entry.source || '',
        text: entry.text || '',
        url: entry.url || '',
      });
    }
  });

  return {
    snapshot() {
      return JSON.parse(JSON.stringify(state));
    },
    clear() {
      state.exceptions.length = 0;
      state.consoleErrors.length = 0;
      state.networkErrors.length = 0;
      state.loadingFailures.length = 0;
      state.logErrors.length = 0;
      state.externalRequests.length = 0;
      state.apiCalls.length = 0;
    },
    state,
  };
}

async function evalJs(cdp, sessionId, expression, awaitPromise = true) {
  const res = await cdp.send(
    'Runtime.evaluate',
    {
      expression,
      returnByValue: true,
      awaitPromise,
    },
    sessionId
  );
  if (res.exceptionDetails) {
    throw new Error(
      `evalJs exception: ${
        res.exceptionDetails.exception?.description ||
        res.exceptionDetails.text
      }`
    );
  }
  return res.result ? res.result.value : undefined;
}

async function navigateAndLoad(cdp, sessionId, url, timeoutMs = 20000) {
  const loaded = new Promise((resolve) => {
    const handler = (params, sid) => {
      if (!sid || sid === sessionId) resolve();
    };
    cdp.on('Page.loadEventFired', handler);
  });
  await cdp.send('Page.navigate', { url }, sessionId);
  await Promise.race([
    loaded,
    sleep(timeoutMs).then(() => {
      throw new Error(`Timed out waiting for Page.loadEventFired on ${url}`);
    }),
  ]);
}

async function waitForCondition(fn, timeoutMs = 15000, pollMs = 100, label = 'condition') {
  const start = Date.now();
  let lastVal = null;
  while (Date.now() - start < timeoutMs) {
    lastVal = await fn();
    if (lastVal) return lastVal;
    await sleep(pollMs);
  }
  throw new Error(`Timed out waiting for ${label} after ${timeoutMs}ms`);
}

async function readCanvasPixels(cdp, sessionId, canvasSelector = '#stl-canvas') {
  return evalJs(
    cdp,
    sessionId,
    `(() => {
      const canvas = document.querySelector(${JSON.stringify(canvasSelector)});
      if (!canvas) return { found: false };
      const rect = canvas.getBoundingClientRect();
      const w = canvas.width;
      const h = canvas.height;
      if (w <= 0 || h <= 0) {
        return { found: true, width: w, height: h, clientWidth: rect.width, clientHeight: rect.height, nonBgPixels: 0 };
      }
      let data = null;
      let renderer = null;
      let webglError = null;
      const gl = canvas.getContext('webgl2');
      if (gl) {
        try {
          const dbg = gl.getExtension('WEBGL_debug_renderer_info');
          renderer = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
          const err = gl.getError();
          if (err !== gl.NO_ERROR) webglError = err;
          const buf = new Uint8Array(w * h * 4);
          gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
          data = buf;
        } catch (e) {
          webglError = String(e);
        }
      }
      if (!data) {
        const tmp = document.createElement('canvas');
        tmp.width = w;
        tmp.height = h;
        const ctx = tmp.getContext('2d');
        ctx.drawImage(canvas, 0, 0);
        data = ctx.getImageData(0, 0, w, h).data;
      }
      const bgR = data[0], bgG = data[1], bgB = data[2], bgA = data[3];
      let nonBgPixels = 0;
      const lumBuckets = new Set();
      let sum = 0;
      const step = 4;
      // Sample every pixel (or stride 1 for accuracy)
      for (let i = 0; i < data.length; i += step) {
        const r = data[i], g = data[i + 1], b = data[i + 2], a = data[i + 3];
        const diff = Math.abs(r - bgR) + Math.abs(g - bgG) + Math.abs(b - bgB) + Math.abs(a - bgA);
        if (diff > 14) {
          nonBgPixels += 1;
          const lum = Math.floor((0.299 * r + 0.587 * g + 0.114 * b) / 4);
          lumBuckets.add(lum);
        }
        sum = (sum + r * 3 + g * 5 + b * 7) % 1000000007;
      }
      // Also return a downsampled 64x64 signature for frame diffing
      const sig = [];
      const sw = Math.max(1, Math.floor(w / 32));
      const sh = Math.max(1, Math.floor(h / 32));
      for (let y = 0; y < h; y += sh) {
        for (let x = 0; x < w; x += sw) {
          const idx = (y * w + x) * 4;
          sig.push(data[idx], data[idx + 1], data[idx + 2]);
        }
      }
      const totalPixels = w * h;
      return {
        found: true,
        hasWebGL2: !!gl,
        renderer,
        webglError,
        width: w,
        height: h,
        clientWidth: rect.width,
        clientHeight: rect.height,
        totalPixels,
        nonBgPixels,
        nonBgRatio: totalPixels > 0 ? nonBgPixels / totalPixels : 0,
        uniqueLuminance: lumBuckets.size,
        bgColor: [bgR, bgG, bgB, bgA],
        checksum: sum,
        sig,
      };
    })()`
  );
}

function diffPixelSignatures(a, b) {
  if (!a?.sig || !b?.sig || a.sig.length !== b.sig.length) return -1;
  let changed = 0;
  for (let i = 0; i < a.sig.length; i += 3) {
    const d =
      Math.abs(a.sig[i] - b.sig[i]) +
      Math.abs(a.sig[i + 1] - b.sig[i + 1]) +
      Math.abs(a.sig[i + 2] - b.sig[i + 2]);
    if (d > 10) changed += 1;
  }
  return changed;
}

async function waitForDashboardReady(cdp, sessionId, timeoutMs = 20000) {
  return waitForCondition(
    () =>
      evalJs(
        cdp,
        sessionId,
        `(() => {
          const ds = window.__dashboardState;
          const vd = window.__viewerDebug;
          const canvas = document.querySelector('#stl-canvas');
          if (!ds || !vd || !canvas) return false;
          if ((vd.renderCount || 0) < 1) return false;
          if (!Array.isArray(vd.loadedParts) || vd.loadedParts.length < 1) return false;
          return { ds: true, vd };
        })()`
      ),
    timeoutMs,
    120,
    'dashboard and WebGL viewer ready'
  );
}

async function runSelfTest() {
  const html = `<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>E2E WebGL2 Self-Test</title>
  <link rel="icon" href="data:,">
</head>
<body style="margin:0;background:#111;">
  <canvas id="stl-canvas" width="320" height="240"></canvas>
  <script>
    const canvas = document.getElementById('stl-canvas');
    const gl = canvas.getContext('webgl2', { antialias: true, preserveDrawingBuffer: true });
    if (!gl) throw new Error('WebGL2 unavailable');
    const vs = gl.createShader(gl.VERTEX_SHADER);
    gl.shaderSource(vs, \`#version 300 es
      in vec2 aPos;
      in vec3 aCol;
      out vec3 vCol;
      void main() {
        gl_Position = vec4(aPos, 0.0, 1.0);
        vCol = aCol;
      }\`);
    gl.compileShader(vs);
    const fs = gl.createShader(gl.FRAGMENT_SHADER);
    gl.shaderSource(fs, \`#version 300 es
      precision mediump float;
      in vec3 vCol;
      out vec4 outColor;
      void main() { outColor = vec4(vCol, 1.0); }\`);
    gl.compileShader(fs);
    const prog = gl.createProgram();
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    gl.useProgram(prog);
    const verts = new Float32Array([
       0.0,  0.75, 1.0, 0.2, 0.2,
      -0.75, -0.75, 0.2, 1.0, 0.3,
       0.75, -0.75, 0.2, 0.4, 1.0,
    ]);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, verts, gl.STATIC_DRAW);
    const aPos = gl.getAttribLocation(prog, 'aPos');
    const aCol = gl.getAttribLocation(prog, 'aCol');
    gl.enableVertexAttribArray(aPos);
    gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 20, 0);
    gl.enableVertexAttribArray(aCol);
    gl.vertexAttribPointer(aCol, 3, gl.FLOAT, false, 20, 8);
    gl.viewport(0, 0, 320, 240);
    gl.clearColor(0.05, 0.07, 0.1, 1.0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    window.__selfTestReady = true;
  </script>
</body>
</html>`;

  const errorHtml = `<!doctype html>
<html>
<head><meta charset="utf-8"><link rel="icon" href="data:,"></head>
<body>
  <script>
    console.error('E2E intentional console error');
    setTimeout(() => { throw new Error('E2E intentional uncaught error'); }, 10);
  </script>
</body>
</html>`;

  const server = http.createServer((req, res) => {
    if (req.url === '/error') {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      res.end(errorHtml);
    } else {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      res.end(html);
    }
  });

  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const addr = server.address();
  const baseUrl = `http://127.0.0.1:${addr.port}/`;

  let chromeProc = null;
  let userDataDir = null;
  let cdp = null;

  try {
    const launched = await launchChrome();
    chromeProc = launched.proc;
    userDataDir = launched.userDataDir;

    cdp = new CDPClient(launched.wsUrl);
    await cdp.connect();
    const { sessionId } = await setupPageSession(cdp);
    const tracker = createDiagnosticsTracker(cdp, sessionId);

    await navigateAndLoad(cdp, sessionId, baseUrl);
    await waitForCondition(
      () => evalJs(cdp, sessionId, 'Boolean(window.__selfTestReady)'),
      10000,
      50,
      'selfTestReady'
    );
    const pixels = await readCanvasPixels(cdp, sessionId, '#stl-canvas');
    const cleanDiag = tracker.snapshot();

    if (!pixels.hasWebGL2 || pixels.nonBgPixels < 500 || pixels.uniqueLuminance < 3) {
      throw new Error(
        `Self-test WebGL2 render failed: ${JSON.stringify({
          hasWebGL2: pixels.hasWebGL2,
          nonBgPixels: pixels.nonBgPixels,
          uniqueLuminance: pixels.uniqueLuminance,
          renderer: pixels.renderer,
        })}`
      );
    }
    if (
      cleanDiag.exceptions.length > 0 ||
      cleanDiag.consoleErrors.length > 0 ||
      cleanDiag.networkErrors.length > 0 ||
      cleanDiag.loadingFailures.length > 0 ||
      cleanDiag.logErrors.length > 0 ||
      cleanDiag.externalRequests.length > 0
    ) {
      throw new Error(`Self-test clean page had unexpected errors: ${JSON.stringify(cleanDiag)}`);
    }

    // Verify CDP diagnostic listeners actively capture JS exceptions and console errors
    tracker.clear();
    await navigateAndLoad(cdp, sessionId, `${baseUrl}error`);
    await sleep(200);
    const errDiag = tracker.snapshot();
    if (errDiag.exceptions.length < 1 || errDiag.consoleErrors.length < 1) {
      throw new Error(
        `Self-test error detector failed to capture intentional errors: ${JSON.stringify(errDiag)}`
      );
    }

    return {
      ok: true,
      scenario: 'self_test',
      renderer: pixels.renderer,
      nonBgPixels: pixels.nonBgPixels,
      uniqueLuminance: pixels.uniqueLuminance,
      capturedIntentionalExceptions: errDiag.exceptions.length,
      capturedIntentionalConsoleErrors: errDiag.consoleErrors.length,
    };
  } finally {
    await closeChromeCleanly(chromeProc, cdp, userDataDir);
    await new Promise((resolve) => server.close(resolve));
  }
}

async function getSnapshotSummary(cdp, sessionId) {
  const data = await evalJs(
    cdp,
    sessionId,
    `(() => {
      const links = Array.from(document.querySelectorAll('[data-stl-link]')).map((el) => ({
        stl: el.getAttribute('data-stl-link'),
        href: el.getAttribute('href') || '',
        text: (el.textContent || '').trim(),
      }));
      const externalRefs = [];
      for (const el of document.querySelectorAll('script[src], link[href]')) {
        const ref = el.getAttribute('src') || el.getAttribute('href') || '';
        if (/^https?:\\/\\//i.test(ref) && !/^https?:\\/\\/(127\\.0\\.0\\.1|localhost)/i.test(ref)) {
          externalRefs.push(ref);
        }
      }
      return {
        hash: window.location.hash,
        title: document.title,
        bodyText: document.body ? document.body.innerText : '',
        dashboardState: window.__dashboardState || null,
        viewerDebug: window.__viewerDebug || null,
        stlLinks: links,
        externalRefs,
        xssGlobal: typeof window.__xss === 'undefined' ? null : window.__xss,
      };
    })()`
  );
  const pixels = await readCanvasPixels(cdp, sessionId, '#stl-canvas');
  return { ...data, pixels };
}

async function waitForViewerSettled(cdp, sessionId, predicateJs, prevRenderCount = 0, timeoutMs = 15000) {
  await waitForCondition(
    () =>
      evalJs(
        cdp,
        sessionId,
        `(() => {
          const vd = window.__viewerDebug;
          if (!vd) return false;
          const ok = ${predicateJs};
          if (!ok) return false;
          return (vd.renderCount || 0) >= ${prevRenderCount};
        })()`
      ),
    timeoutMs,
    80,
    `viewer settled (${predicateJs})`
  );
  await sleep(180);
}

async function runScenario(args) {
  if (!args.url) throw new Error('--url is required unless --self-test is set');
  let chromeProc = null;
  let userDataDir = null;
  let cdp = null;

  try {
    const launched = await launchChrome();
    chromeProc = launched.proc;
    userDataDir = launched.userDataDir;

    cdp = new CDPClient(launched.wsUrl);
    await cdp.connect();
    const { sessionId } = await setupPageSession(cdp);
    const tracker = createDiagnosticsTracker(cdp, sessionId);

    if (args.viewport) {
      const [vw, vh] = args.viewport.split('x').map(Number);
      await cdp.send(
        'Emulation.setDeviceMetricsOverride',
        { width: vw, height: vh, deviceScaleFactor: 1, mobile: vw < 600 },
        sessionId
      );
    }

    const baseUrl = args.url.endsWith('/') ? args.url : `${args.url}/`;
    const result = { ok: true, scenario: args.scenario };

    if (args.scenario === 'initial_overview') {
      await navigateAndLoad(cdp, sessionId, baseUrl, args.timeoutMs);
      await waitForDashboardReady(cdp, sessionId, args.timeoutMs);
      await sleep(250);
      const snap = await getSnapshotSummary(cdp, sessionId);
      Object.assign(result, snap, { diagnostics: tracker.snapshot() });
    } else if (args.scenario === 'assembly_interactions') {
      await navigateAndLoad(cdp, sessionId, baseUrl, args.timeoutMs);
      await waitForDashboardReady(cdp, sessionId, args.timeoutMs);
      await sleep(250);
      const before = await getSnapshotSummary(cdp, sessionId);

      // 1. Sliders interaction & extreme values
      const sliderCount = await evalJs(
        cdp,
        sessionId,
        `document.querySelectorAll('input[type="range"]').length`
      );
      let sliderDiff = 0;
      let sliderRenderAfter = before.viewerDebug?.renderCount || 0;
      let extremeMinRender = 0;
      let extremeMaxRender = 0;
      let extremeMinPixels = null;
      let extremeMaxPixels = null;

      if (sliderCount > 0) {
        await evalJs(
          cdp,
          sessionId,
          `(() => {
            const sliders = Array.from(document.querySelectorAll('input[type="range"]'));
            sliders.forEach((s, idx) => {
              const min = Number(s.min || 0);
              const max = Number(s.max || 180);
              const mid = min + (max - min) * (idx % 2 === 0 ? 0.72 : 0.28);
              s.value = String(Math.round(mid));
              s.dispatchEvent(new Event('input', { bubbles: true }));
              s.dispatchEvent(new Event('change', { bubbles: true }));
            });
          })()`
        );
        await sleep(220);
        const afterSliders = await readCanvasPixels(cdp, sessionId);
        sliderDiff = diffPixelSignatures(before.pixels, afterSliders);
        sliderRenderAfter = await evalJs(cdp, sessionId, `window.__viewerDebug?.renderCount || 0`);

        // Extremes: all min then all max
        await evalJs(
          cdp,
          sessionId,
          `(() => {
            for (const s of document.querySelectorAll('input[type="range"]')) {
              s.value = s.min || '0';
              s.dispatchEvent(new Event('input', { bubbles: true }));
              s.dispatchEvent(new Event('change', { bubbles: true }));
            }
          })()`
        );
        await sleep(180);
        extremeMinRender = await evalJs(cdp, sessionId, `window.__viewerDebug?.renderCount || 0`);
        extremeMinPixels = await readCanvasPixels(cdp, sessionId);

        await evalJs(
          cdp,
          sessionId,
          `(() => {
            for (const s of document.querySelectorAll('input[type="range"]')) {
              s.value = s.max || '180';
              s.dispatchEvent(new Event('input', { bubbles: true }));
              s.dispatchEvent(new Event('change', { bubbles: true }));
            }
          })()`
        );
        await sleep(180);
        extremeMaxRender = await evalJs(cdp, sessionId, `window.__viewerDebug?.renderCount || 0`);
        extremeMaxPixels = await readCanvasPixels(cdp, sessionId);
      }

      // 2. Exploded & enclosure/cutaway toggles
      const preTogglePixels = await readCanvasPixels(cdp, sessionId);
      const toggleInfo = await evalJs(
        cdp,
        sessionId,
        `(() => {
          const clicked = [];
          const candidates = Array.from(document.querySelectorAll('input[type="checkbox"], button'));
          for (const el of candidates) {
            const label = (
              el.textContent + ' ' +
              (el.getAttribute('aria-label') || '') + ' ' +
              (el.id || '') + ' ' +
              (el.closest('label')?.textContent || '')
            ).toLowerCase();
            if (/explod|cutaway|enclosure|housing/.test(label)) {
              el.click();
              clicked.push(label.trim().slice(0, 60));
            }
          }
          return clicked;
        })()`
      );
      await sleep(220);
      const postTogglePixels = await readCanvasPixels(cdp, sessionId);
      const toggleDiff = diffPixelSignatures(preTogglePixels, postTogglePixels);
      const toggleRenderAfter = await evalJs(cdp, sessionId, `window.__viewerDebug?.renderCount || 0`);

      // 3. OrbitControls drag + wheel
      const rect = await evalJs(
        cdp,
        sessionId,
        `(() => {
          const r = document.querySelector('#stl-canvas').getBoundingClientRect();
          return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
        })()`
      );
      const preOrbitPixels = await readCanvasPixels(cdp, sessionId);
      const preOrbitRender = await evalJs(cdp, sessionId, `window.__viewerDebug?.renderCount || 0`);

      await cdp.send('Input.dispatchMouseEvent', {
        type: 'mousePressed',
        x: rect.x,
        y: rect.y,
        button: 'left',
        clickCount: 1,
      }, sessionId);
      for (let step = 1; step <= 6; step += 1) {
        await cdp.send('Input.dispatchMouseEvent', {
          type: 'mouseMoved',
          x: rect.x + step * 18,
          y: rect.y - step * 10,
          button: 'left',
        }, sessionId);
      }
      await cdp.send('Input.dispatchMouseEvent', {
        type: 'mouseReleased',
        x: rect.x + 108,
        y: rect.y - 60,
        button: 'left',
        clickCount: 1,
      }, sessionId);
      await cdp.send('Input.dispatchMouseEvent', {
        type: 'mouseWheel',
        x: rect.x,
        y: rect.y,
        deltaX: 0,
        deltaY: -180,
      }, sessionId);
      await sleep(220);
      const postOrbitPixels = await readCanvasPixels(cdp, sessionId);
      const orbitDiff = diffPixelSignatures(preOrbitPixels, postOrbitPixels);
      const postOrbitRender = await evalJs(cdp, sessionId, `window.__viewerDebug?.renderCount || 0`);

      // 4. Reset View & Raycast Pick
      const resetClicked = await evalJs(
        cdp,
        sessionId,
        `(() => {
          const btn = Array.from(document.querySelectorAll('button')).find((b) =>
            /reset/i.test(b.textContent + ' ' + (b.getAttribute('aria-label') || '') + ' ' + (b.id || ''))
          );
          if (btn) { btn.click(); return true; }
          return false;
        })()`
      );
      await sleep(220);
      const postResetPixels = await readCanvasPixels(cdp, sessionId);
      const postResetRender = await evalJs(cdp, sessionId, `window.__viewerDebug?.renderCount || 0`);

      // Click canvas center for raycast pick
      await cdp.send('Input.dispatchMouseEvent', {
        type: 'mousePressed',
        x: rect.x,
        y: rect.y,
        button: 'left',
        clickCount: 1,
      }, sessionId);
      await cdp.send('Input.dispatchMouseEvent', {
        type: 'mouseReleased',
        x: rect.x,
        y: rect.y,
        button: 'left',
        clickCount: 1,
      }, sessionId);
      await sleep(150);

      result.before = {
        viewerDebug: before.viewerDebug,
        nonBgPixels: before.pixels.nonBgPixels,
      };
      result.sliders = {
        count: sliderCount,
        diffPixels: sliderDiff,
        renderCountAfter: sliderRenderAfter,
        extremeMinRender,
        extremeMaxRender,
        extremeMinNonBg: extremeMinPixels?.nonBgPixels || 0,
        extremeMaxNonBg: extremeMaxPixels?.nonBgPixels || 0,
      };
      result.toggles = {
        clicked: toggleInfo,
        diffPixels: toggleDiff,
        renderCountAfter: toggleRenderAfter,
      };
      result.orbit = {
        preRenderCount: preOrbitRender,
        postRenderCount: postOrbitRender,
        diffPixels: orbitDiff,
      };
      result.reset = {
        clicked: resetClicked,
        renderCountAfter: postResetRender,
        nonBgPixels: postResetPixels.nonBgPixels,
      };
      result.viewerDebugAfter = await evalJs(cdp, sessionId, `window.__viewerDebug`);
      result.diagnostics = tracker.snapshot();
    } else if (args.scenario === 'per_component_links') {
      await navigateAndLoad(cdp, sessionId, baseUrl, args.timeoutMs);
      await waitForDashboardReady(cdp, sessionId, args.timeoutMs);
      await sleep(200);

      const parts = [
        'base_housing.stl',
        'bearing_spacer.stl',
        'turret_hub.stl',
        'shoulder_link.stl',
        'elbow_link.stl',
        'gripper_finger_left.stl',
      ];
      const partResults = {};
      for (const part of parts) {
        const prevRc = await evalJs(cdp, sessionId, `window.__viewerDebug?.renderCount || 0`);
        const clicked = await evalJs(
          cdp,
          sessionId,
          `(() => {
            const el = document.querySelector('[data-stl-link="' + ${JSON.stringify(part)} + '"]');
            if (!el) return false;
            el.click();
            return true;
          })()`
        );
        if (clicked) {
          await waitForViewerSettled(
            cdp,
            sessionId,
            `Array.isArray(vd.loadedParts) && vd.loadedParts.length === 1 && vd.loadedParts[0] === ${JSON.stringify(part)}`,
            prevRc + 1,
            args.timeoutMs
          );
        }
        const snap = await getSnapshotSummary(cdp, sessionId);
        partResults[part] = {
          clicked,
          viewerDebug: snap.viewerDebug,
          pixels: {
            nonBgPixels: snap.pixels.nonBgPixels,
            nonBgRatio: snap.pixels.nonBgRatio,
            uniqueLuminance: snap.pixels.uniqueLuminance,
          },
          bodyText: snap.bodyText,
        };
      }

      // Return to combined assembly
      const prevRc = await evalJs(cdp, sessionId, `window.__viewerDebug?.renderCount || 0`);
      const combinedClicked = await evalJs(
        cdp,
        sessionId,
        `(() => {
          const btn = Array.from(document.querySelectorAll('button, a')).find((el) => {
            const txt = (el.textContent || '').toLowerCase();
            const href = (el.getAttribute('href') || '').toLowerCase();
            const dv = (el.getAttribute('data-view') || '').toLowerCase();
            return dv === 'assembly' || dv === 'combined' || href === '#view=assembly' || /combined|assembled|full arm|assembly view|all parts/.test(txt);
          });
          if (btn) { btn.click(); return true; }
          return false;
        })()`
      );
      if (combinedClicked) {
        await waitForViewerSettled(
          cdp,
          sessionId,
          `Array.isArray(vd.loadedParts) && vd.loadedParts.length >= 6`,
          prevRc + 1,
          args.timeoutMs
        );
      }
      const combinedSnap = await getSnapshotSummary(cdp, sessionId);
      result.parts = partResults;
      result.returnedToCombined = {
        clicked: combinedClicked,
        viewerDebug: combinedSnap.viewerDebug,
        pixels: {
          nonBgPixels: combinedSnap.pixels.nonBgPixels,
          uniqueLuminance: combinedSnap.pixels.uniqueLuminance,
        },
      };
      result.diagnostics = tracker.snapshot();
    } else if (args.scenario === 'hash_deeplink') {
      // Phase 1: valid deep-link
      await navigateAndLoad(
        cdp,
        sessionId,
        `${baseUrl}#view=stl&part=elbow_link.stl`,
        args.timeoutMs
      );
      await waitForViewerSettled(
        cdp,
        sessionId,
        `Array.isArray(vd.loadedParts) && vd.loadedParts.includes('elbow_link.stl')`,
        1,
        args.timeoutMs
      );
      const validSnap = await getSnapshotSummary(cdp, sessionId);
      const validDiag = tracker.snapshot();

      // Phase 2: trailing space encoded edge case
      tracker.clear();
      await evalJs(
        cdp,
        sessionId,
        `window.location.hash = '#view=stl&part=base_housing.stl%20';`
      );
      await sleep(400);
      const trailingSpaceDiag = tracker.snapshot();
      const trailingSpaceViewer = await evalJs(cdp, sessionId, `window.__viewerDebug`);

      // Phase 3: nonexistent part
      tracker.clear();
      await evalJs(
        cdp,
        sessionId,
        `window.location.hash = '#view=stl&part=nonexistent_part_999.stl';`
      );
      await sleep(500);
      const missingDiag = tracker.snapshot();
      const missingViewer = await evalJs(cdp, sessionId, `window.__viewerDebug`);
      const missingText = await evalJs(cdp, sessionId, `document.body.innerText`);

      // Phase 4: path traversal in hash
      tracker.clear();
      await evalJs(
        cdp,
        sessionId,
        `window.location.hash = '#view=stl&part=../server.py';`
      );
      await sleep(500);
      const traversalDiag = tracker.snapshot();
      const traversalViewer = await evalJs(cdp, sessionId, `window.__viewerDebug`);
      const traversalText = await evalJs(cdp, sessionId, `document.body.innerText`);

      // Phase 5: recovery on valid part
      tracker.clear();
      const prevRc = await evalJs(cdp, sessionId, `window.__viewerDebug?.renderCount || 0`);
      await evalJs(
        cdp,
        sessionId,
        `window.location.hash = '#view=stl&part=turret_hub.stl';`
      );
      await waitForViewerSettled(
        cdp,
        sessionId,
        `Array.isArray(vd.loadedParts) && vd.loadedParts.length === 1 && vd.loadedParts[0] === 'turret_hub.stl' && !vd.lastError`,
        prevRc + 1,
        args.timeoutMs
      );
      const recoverySnap = await getSnapshotSummary(cdp, sessionId);
      const recoveryDiag = tracker.snapshot();

      result.validDeeplink = {
        viewerDebug: validSnap.viewerDebug,
        pixels: {
          nonBgPixels: validSnap.pixels.nonBgPixels,
          uniqueLuminance: validSnap.pixels.uniqueLuminance,
        },
        diagnostics: validDiag,
      };
      result.trailingSpace = {
        viewerDebug: trailingSpaceViewer,
        diagnostics: trailingSpaceDiag,
      };
      result.missingPart = {
        viewerDebug: missingViewer,
        bodyText: missingText,
        diagnostics: missingDiag,
      };
      result.traversalPart = {
        viewerDebug: traversalViewer,
        bodyText: traversalText,
        diagnostics: traversalDiag,
      };
      result.recovery = {
        viewerDebug: recoverySnap.viewerDebug,
        pixels: { nonBgPixels: recoverySnap.pixels.nonBgPixels },
        diagnostics: recoveryDiag,
      };
    } else if (args.scenario === 'filter_and_sync') {
      await navigateAndLoad(cdp, sessionId, baseUrl, args.timeoutMs);
      await waitForDashboardReady(cdp, sessionId, args.timeoutMs);
      await sleep(200);

      const getVisibleComponents = async () =>
        evalJs(
          cdp,
          sessionId,
          `(() => {
            const items = Array.from(document.querySelectorAll('[data-component-id], tbody tr, .component-card, .component-row'));
            const visibleTexts = items
              .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).display !== 'none')
              .map((el) => (el.innerText || '').trim());
            return {
              count: visibleTexts.length,
              joined: visibleTexts.join('\\n'),
              bodyText: document.body.innerText,
            };
          })()`
        );

      const setSearch = async (val) =>
        evalJs(
          cdp,
          sessionId,
          `(() => {
            const inp = document.querySelector('input[type="search"], #component-search, #search-input, [data-search-input], input[placeholder*="search" i], input[placeholder*="filter" i], input[type="text"]');
            if (!inp) return false;
            inp.focus();
            inp.value = ${JSON.stringify(val)};
            inp.dispatchEvent(new Event('input', { bubbles: true }));
            inp.dispatchEvent(new Event('change', { bubbles: true }));
            return true;
          })()`
        );

      const beforeFilter = await getVisibleComponents();
      const hasSearch = await setSearch('turret');
      await sleep(200);
      const afterTurret = await getVisibleComponents();

      await setSearch('___no_matching_component___');
      await sleep(200);
      const afterEmpty = await getVisibleComponents();

      await setSearch('');
      await sleep(200);
      const afterClear = await getVisibleComponents();

      // Single Sync button click
      const syncPreCalls = tracker.state.apiCalls.length;
      const syncClicked = await evalJs(
        cdp,
        sessionId,
        `(() => {
          const btn = document.querySelector('[data-action="sync"], #sync-btn') ||
            Array.from(document.querySelectorAll('button')).find((b) =>
              /\\bsync\\b/i.test((b.textContent || '') + ' ' + (b.getAttribute('aria-label') || ''))
            );
          if (!btn) return false;
          btn.click();
          return true;
        })()`
      );
      if (syncClicked) {
        await waitForCondition(
          () =>
            tracker.state.apiCalls
              .slice(syncPreCalls)
              .some((c) => c.method === 'POST' && c.url.includes('/api/sync') && c.status === 200),
          10000,
          50,
          'POST /api/sync 200'
        );
      }

      // Rapid double click Sync
      const rapidPreCalls = tracker.state.apiCalls.length;
      await evalJs(
        cdp,
        sessionId,
        `(() => {
          const btn = document.querySelector('[data-action="sync"], #sync-btn') ||
            Array.from(document.querySelectorAll('button')).find((b) =>
              /\\bsync\\b/i.test((b.textContent || '') + ' ' + (b.getAttribute('aria-label') || ''))
            );
          if (btn) {
            btn.click();
            setTimeout(() => btn.click(), 25);
          }
        })()`
      );
      await sleep(600);
      const rapidPostCalls = tracker.state.apiCalls.slice(rapidPreCalls);

      // Responsive viewports: mobile 375x812 then desktop 1440x900
      await cdp.send(
        'Emulation.setDeviceMetricsOverride',
        { width: 375, height: 812, deviceScaleFactor: 1, mobile: true },
        sessionId
      );
      await sleep(250);
      const mobilePixels = await readCanvasPixels(cdp, sessionId);

      await cdp.send(
        'Emulation.setDeviceMetricsOverride',
        { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false },
        sessionId
      );
      await sleep(250);
      const desktopPixels = await readCanvasPixels(cdp, sessionId);

      result.hasSearch = hasSearch;
      result.beforeFilter = beforeFilter;
      result.afterTurret = afterTurret;
      result.afterEmpty = afterEmpty;
      result.afterClear = afterClear;
      result.syncClicked = syncClicked;
      result.syncCalls = tracker.state.apiCalls.slice(syncPreCalls);
      result.rapidSyncCalls = rapidPostCalls;
      result.mobilePixels = {
        clientWidth: mobilePixels.clientWidth,
        clientHeight: mobilePixels.clientHeight,
        nonBgPixels: mobilePixels.nonBgPixels,
      };
      result.desktopPixels = {
        clientWidth: desktopPixels.clientWidth,
        clientHeight: desktopPixels.clientHeight,
        nonBgPixels: desktopPixels.nonBgPixels,
      };
      result.diagnostics = tracker.snapshot();
    } else if (args.scenario === 'rapid_switch') {
      await navigateAndLoad(cdp, sessionId, baseUrl, args.timeoutMs);
      await waitForDashboardReady(cdp, sessionId, args.timeoutMs);
      await sleep(200);

      await evalJs(
        cdp,
        sessionId,
        `(() => {
          const l1 = document.querySelector('[data-stl-link="base_housing.stl"]');
          const l2 = document.querySelector('[data-stl-link="gripper_finger_left.stl"]');
          const comb = Array.from(document.querySelectorAll('button, a')).find((el) => {
            const txt = (el.textContent || '').toLowerCase();
            const href = (el.getAttribute('href') || '').toLowerCase();
            const dv = (el.getAttribute('data-view') || '').toLowerCase();
            return dv === 'assembly' || dv === 'combined' || href === '#view=assembly' || /combined|assembled|full arm|assembly view|all parts/.test(txt);
          });
          if (l1) l1.click();
          if (l2) l2.click();
          if (comb) comb.click();
        })()`
      );
      await waitForViewerSettled(
        cdp,
        sessionId,
        `Array.isArray(vd.loadedParts) && vd.loadedParts.length >= 6`,
        1,
        args.timeoutMs
      );
      await sleep(400);
      const snap = await getSnapshotSummary(cdp, sessionId);
      result.viewerDebug = snap.viewerDebug;
      result.pixels = {
        nonBgPixels: snap.pixels.nonBgPixels,
        uniqueLuminance: snap.pixels.uniqueLuminance,
      };
      result.diagnostics = tracker.snapshot();
    } else if (args.scenario === 'inspect_state') {
      const targetUrl = args.part
        ? `${baseUrl}#view=stl&part=${encodeURIComponent(args.part)}`
        : baseUrl;
      await navigateAndLoad(cdp, sessionId, targetUrl, args.timeoutMs);
      await waitForDashboardReady(cdp, sessionId, args.timeoutMs);
      if (args.part) {
        await waitForViewerSettled(
          cdp,
          sessionId,
          `Array.isArray(vd.loadedParts) && vd.loadedParts.includes(${JSON.stringify(args.part)})`,
          1,
          args.timeoutMs
        );
      }
      if (args.search) {
        await evalJs(
          cdp,
          sessionId,
          `(() => {
            const inp = document.querySelector('input[type="search"], #component-search, #search-input, [data-search-input], input[placeholder*="search" i], input[placeholder*="filter" i], input[type="text"]');
            if (inp) {
              inp.value = ${JSON.stringify(args.search)};
              inp.dispatchEvent(new Event('input', { bubbles: true }));
              inp.dispatchEvent(new Event('change', { bubbles: true }));
            }
          })()`
        );
        await sleep(200);
      }
      await sleep(250);
      const snap = await getSnapshotSummary(cdp, sessionId);
      Object.assign(result, snap, { diagnostics: tracker.snapshot() });
    } else {
      throw new Error(`Unknown scenario: ${args.scenario}`);
    }

    return result;
  } finally {
    await closeChromeCleanly(chromeProc, cdp, userDataDir);
  }
}

async function main() {
  const args = parseArgs(process.argv);
  const output = args.selfTest ? await runSelfTest() : await runScenario(args);
  const jsonText = JSON.stringify(output, null, 2);
  if (args.out) {
    fs.writeFileSync(args.out, jsonText, 'utf8');
  } else {
    process.stdout.write(jsonText + '\n');
  }
}

main().catch((err) => {
  process.stderr.write((err && err.stack) || String(err) + '\n');
  process.exit(1);
});
