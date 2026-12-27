"""Shared fixtures, subprocess/HTTP/CDP helpers, and workspace restoration guards."""

from __future__ import annotations

import functools
import http.server
import json
import os
import queue
import socketserver
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

E2E_DIR = Path(__file__).resolve().parent
REPO_ROOT = E2E_DIR.parent.parent.parent
DASHBOARD_DIR = REPO_ROOT / "dashboard"
SERVER_SCRIPT = DASHBOARD_DIR / "server.py"
SYNC_SCRIPT = DASHBOARD_DIR / "sync_dashboard.py"
STATE_FILE = DASHBOARD_DIR / "project_state.json"
PROJECT_STATUS_FILE = REPO_ROOT / "PROJECT_STATUS.md"
STL_DIR = REPO_ROOT / "hardware" / "cad" / "stl"
SCAD_DIR = REPO_ROOT / "hardware" / "cad"
BROWSER_SCRIPT = E2E_DIR / "e2e_browser.mjs"
CHROME_PATH = Path(
    os.environ.get(
        "E2E_CHROME_PATH",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    )
)

PROXY_ENV_KEYS = (
    "http_proxy",
    "https_proxy",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "all_proxy",
)

M1_ARTIFACTS = [
    "dashboard/server.py",
    "dashboard/sync_dashboard.py",
    "dashboard/project_state.json",
]
M2_ARTIFACTS = [
    "dashboard/static/index.html",
    "dashboard/static/styles.css",
    "dashboard/static/app.js",
    "dashboard/static/webgl_stl_viewer.js",
]
M3_ARTIFACTS = [
    "dashboard/WORKFLOW.md",
    "docs/SETUP_AND_WORKFLOW.md",
    "README.md",
    "PROJECT_STATUS.md",
    ".github/workflows/deploy-dashboard.yml",
]


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--require-live",
        action="store_true",
        default=False,
        help="Fail instead of skipping when M1/M2/M3 artifacts do not exist yet.",
    )


def is_require_live(config: pytest.Config | None = None) -> bool:
    env_flag = os.environ.get("E2E_REQUIRE_LIVE", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    cli_flag = bool(config.getoption("--require-live")) if config is not None else False
    return env_flag or cli_flag


def require_live_or_skip(
    config: pytest.Config | None,
    rel_paths: list[str],
    reason: str = "Target milestone deliverables not yet built",
) -> None:
    missing = [p for p in rel_paths if not (REPO_ROOT / p).exists()]
    if not missing:
        return
    msg = f"{reason}; missing: {', '.join(missing)}"
    if is_require_live(config):
        pytest.fail(f"[--require-live] {msg}")
    pytest.skip(msg)


def clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    for key in PROXY_ENV_KEYS:
        env.pop(key, None)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if extra:
        env.update(extra)
    return env


def http_request(
    url: str,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 10.0,
) -> tuple[int, dict[str, str], bytes]:
    """Proxy-bypassing HTTP request returning (status, headers_lower, body_bytes)."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(
        url,
        data=data,
        headers=headers or {},
        method=method,
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, hdrs, resp.read()
    except urllib.error.HTTPError as exc:
        hdrs = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        body = exc.read() if exc.fp else b""
        return exc.code, hdrs, body


def run_git(args: list[str], timeout: float = 10.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(REPO_ROOT),
        env=clean_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def get_git_status_snapshot() -> str:
    res = run_git(["status", "--porcelain=v1", "-uall"])
    assert res.returncode == 0, f"git status failed: {res.stderr}"
    return res.stdout


def run_sync_cli(
    args: list[str],
    timeout: float = 30.0,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), *args],
        cwd=str(REPO_ROOT),
        env=clean_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _pump_lines(stream: Any, q: queue.Queue[str | None] | None, sink: list[str]) -> None:
    try:
        for line in iter(stream.readline, ""):
            sink.append(line)
            if q is not None:
                q.put(line)
    finally:
        if q is not None:
            q.put(None)


@contextmanager
def start_dashboard_server(
    host: str = "127.0.0.1",
    port: int = 0,
    ready_timeout: float = 10.0,
):
    """Spawn dashboard/server.py on an ephemeral port and clean up pipes safely."""
    proc = subprocess.Popen(
        [sys.executable, str(SERVER_SCRIPT), "--host", host, "--port", str(port)],
        cwd=str(REPO_ROOT),
        env=clean_env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    stdout_q: queue.Queue[str | None] = queue.Queue()
    stdout_lines: list[str] = []
    stderr_lines: list[str] = []

    t_out = threading.Thread(
        target=_pump_lines,
        args=(proc.stdout, stdout_q, stdout_lines),
        daemon=True,
    )
    t_err = threading.Thread(
        target=_pump_lines,
        args=(proc.stderr, None, stderr_lines),
        daemon=True,
    )
    t_out.start()
    t_err.start()

    ready_info: dict[str, Any] | None = None
    try:
        deadline = time.monotonic() + ready_timeout
        while time.monotonic() < deadline:
            remaining = max(0.05, deadline - time.monotonic())
            try:
                line = stdout_q.get(timeout=remaining)
            except queue.Empty:
                break
            if line is None:
                break
            stripped = line.strip()
            if stripped.startswith("{"):
                try:
                    parsed = json.loads(stripped)
                    if parsed.get("status") == "ready" and "url" in parsed and "port" in parsed:
                        ready_info = parsed
                        break
                except json.JSONDecodeError:
                    pass
        if ready_info is None:
            raise RuntimeError(
                "dashboard/server.py did not emit ready JSON line within "
                f"{ready_timeout}s. rc={proc.poll()}, stdout={''.join(stdout_lines)!r}, "
                f"stderr={''.join(stderr_lines)!r}"
            )
        yield {
            "proc": proc,
            "url": ready_info["url"].rstrip("/"),
            "port": int(ready_info["port"]),
            "ready": ready_info,
            "stdout_lines": stdout_lines,
            "stderr_lines": stderr_lines,
        }
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3.0)
        for pipe in (proc.stdout, proc.stderr):
            try:
                if pipe is not None:
                    pipe.close()
            except OSError:
                pass
        t_out.join(timeout=2.0)
        t_err.join(timeout=2.0)


class _QuietStaticHandler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".js": "application/javascript; charset=utf-8",
        ".mjs": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".stl": "model/stl",
    }

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


class _ThreadingStaticServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


@contextmanager
def start_static_file_server(root_dir: Path):
    """Serve an exported static bundle directory with zero /api/* backend routes."""
    handler = functools.partial(_QuietStaticHandler, directory=str(root_dir))
    httpd = _ThreadingStaticServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=3.0)


def run_browser_scenario(
    url: str,
    scenario: str,
    extra_args: list[str] | None = None,
    timeout: float = 90.0,
) -> dict[str, Any]:
    cmd = [
        "node",
        str(BROWSER_SCRIPT),
        "--url",
        url,
        "--scenario",
        scenario,
        *(extra_args or []),
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        env=clean_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"e2e_browser.mjs failed (rc={proc.returncode}, scenario={scenario}):\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


class WorkspaceRestorer:
    """Snapshots mutable repo files/mtimes and restores exact state in finally."""

    def __init__(
        self,
        state_file: Path = STATE_FILE,
        status_file: Path = PROJECT_STATUS_FILE,
        stl_dir: Path = STL_DIR,
        watch_mtimes: list[Path] | None = None,
    ) -> None:
        self.state_file = state_file
        self.status_file = status_file
        self.stl_dir = stl_dir
        self.watch_mtimes = watch_mtimes or []

        self.state_existed = False
        self.state_bytes: bytes | None = None
        self.status_existed = False
        self.status_bytes: bytes | None = None
        self.saved_mtimes: dict[Path, tuple[int, int]] = {}
        self.baseline_stls: set[str] = set()
        self.baseline_git_status: str = ""

    def __enter__(self) -> WorkspaceRestorer:
        self.baseline_git_status = get_git_status_snapshot()
        if self.state_file.exists():
            self.state_existed = True
            self.state_bytes = self.state_file.read_bytes()
        if self.status_file.exists():
            self.status_existed = True
            self.status_bytes = self.status_file.read_bytes()
        for p in self.watch_mtimes:
            if p.exists():
                st = p.stat()
                self.saved_mtimes[p] = (st.st_atime_ns, st.st_mtime_ns)
        if self.stl_dir.exists():
            self.baseline_stls = {p.name for p in self.stl_dir.iterdir()}
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        # 1. Remove any e2e_tmp_* or newly created temp files in stl_dir
        if self.stl_dir.exists():
            for item in list(self.stl_dir.iterdir()):
                if item.name.startswith("e2e_tmp_") or item.name not in self.baseline_stls:
                    if item.is_file():
                        item.unlink(missing_ok=True)

        # 2. Restore state file exact bytes
        if self.state_existed and self.state_bytes is not None:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.state_file.write_bytes(self.state_bytes)
        elif not self.state_existed and self.state_file.exists():
            self.state_file.unlink(missing_ok=True)

        # 3. Restore PROJECT_STATUS.md exact bytes
        if self.status_existed and self.status_bytes is not None:
            self.status_file.write_bytes(self.status_bytes)

        # 4. Restore watched mtimes
        for p, (atime_ns, mtime_ns) in self.saved_mtimes.items():
            if p.exists():
                os.utime(p, ns=(atime_ns, mtime_ns))


def get_existing_component_id(prefer_substr: str = "kinematics") -> str:
    """Discover a real component ID from project_state.json without hardcoding prefixes."""
    state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    comps = state.get("components", [])
    needle = prefer_substr.lower()
    for comp in comps:
        cid = str(comp.get("id", ""))
        cname = str(comp.get("name", ""))
        if needle in cid.lower() or needle in cname.lower():
            return cid
    assert comps, "project_state.json has no components"
    return str(comps[0]["id"])


def scan_workspace_stl_ground_truth() -> dict[str, Any]:
    """Dynamically compute ground truth for hardware/cad/stl/*.stl from disk."""
    stls: dict[str, dict[str, Any]] = {}
    non_stls: list[str] = []
    for entry in sorted(STL_DIR.iterdir(), key=lambda p: p.name):
        if not entry.is_file():
            continue
        if entry.suffix.lower() != ".stl":
            non_stls.append(entry.name)
            continue
        data = entry.read_bytes()
        size = len(data)
        fmt = "unknown"
        triangles = 0
        if size >= 84:
            tri_candidate = struct.unpack("<I", data[80:84])[0]
            if 84 + 50 * tri_candidate == size:
                fmt = "binary"
                triangles = tri_candidate
        if fmt == "unknown" and data.lstrip().lower().startswith(b"solid"):
            fmt = "ascii"
            triangles = data.lower().count(b"facet normal")
        stls[entry.name] = {
            "filename": entry.name,
            "format": fmt,
            "triangles": triangles,
            "bytes": size,
            "mtime": entry.stat().st_mtime,
        }
    return {
        "stls": stls,
        "non_stls": non_stls,
        "total_files": len(stls),
        "total_triangles": sum(v["triangles"] for v in stls.values()),
        "total_bytes": sum(v["bytes"] for v in stls.values()),
    }


def make_valid_binary_stl(
    header_prefix: bytes = b"E2E Unit Cube Binary STL",
) -> bytes:
    """Create a valid 12-triangle unit cube Binary STL (10x10x10 mm)."""
    header = header_prefix[:80].ljust(80, b"\x00")
    # 8 vertices of [0, 10]^3
    v = [
        (0.0, 0.0, 0.0),
        (10.0, 0.0, 0.0),
        (10.0, 10.0, 0.0),
        (0.0, 10.0, 0.0),
        (0.0, 0.0, 10.0),
        (10.0, 0.0, 10.0),
        (10.0, 10.0, 10.0),
        (0.0, 10.0, 10.0),
    ]
    tris = [
        ((0, 0, -1), v[0], v[2], v[1]),
        ((0, 0, -1), v[0], v[3], v[2]),
        ((0, 0, 1), v[4], v[5], v[6]),
        ((0, 0, 1), v[4], v[6], v[7]),
        ((0, -1, 0), v[0], v[1], v[5]),
        ((0, -1, 0), v[0], v[5], v[4]),
        ((0, 1, 0), v[2], v[3], v[7]),
        ((0, 1, 0), v[2], v[7], v[6]),
        ((-1, 0, 0), v[0], v[4], v[7]),
        ((-1, 0, 0), v[0], v[7], v[3]),
        ((1, 0, 0), v[1], v[2], v[6]),
        ((1, 0, 0), v[1], v[6], v[5]),
    ]
    chunks = [header, struct.pack("<I", len(tris))]
    for n, a, b, c in tris:
        chunks.append(
            struct.pack(
                "<12fH",
                *n,
                *a,
                *b,
                *c,
                0,
            )
        )
    return b"".join(chunks)


def assert_clean_browser_diagnostics(
    diag: dict[str, Any],
    allow_network_pred: Any | None = None,
) -> None:
    assert not diag.get("exceptions"), f"Uncaught JS exceptions: {diag.get('exceptions')}"
    assert not diag.get("consoleErrors"), f"Console errors: {diag.get('consoleErrors')}"
    assert not diag.get("loadingFailures"), f"Network loading failures: {diag.get('loadingFailures')}"
    assert not diag.get("logErrors"), f"Browser error logs: {diag.get('logErrors')}"
    assert not diag.get("externalRequests"), f"External non-local requests: {diag.get('externalRequests')}"
    net_errs = diag.get("networkErrors") or []
    if allow_network_pred is not None:
        net_errs = [e for e in net_errs if not allow_network_pred(e)]
    assert not net_errs, f"HTTP >= 400 responses: {net_errs}"


@pytest.fixture
def live_config(request: pytest.FixtureRequest) -> pytest.Config:
    return request.config


@pytest.fixture
def dashboard_server(request: pytest.FixtureRequest):
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "Live dashboard server required")
    with start_dashboard_server() as srv:
        yield srv


@pytest.fixture
def workspace_restorer():
    with WorkspaceRestorer() as restorer:
        yield restorer
