"""Tier 0: Infrastructure, CDP WebGL2, proxy-bypass, and WorkspaceRestorer probes.

Always runs (even before M1/M2/M3 exist) using real local processes and ephemeral
temp fixtures cleaned up in try/finally blocks.
"""

from __future__ import annotations

import http.server
import json
import os
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

from .conftest import (
    BROWSER_SCRIPT,
    CHROME_PATH,
    REPO_ROOT,
    WorkspaceRestorer,
    clean_env,
    http_request,
    scan_workspace_stl_ground_truth,
)


def test_t0_python_pytest_and_workspace_stl_truth() -> None:
    assert sys.version_info >= (3, 12), f"Expected Python >= 3.12, got {sys.version}"
    assert pytest.__version__, "pytest version missing"

    truth = scan_workspace_stl_ground_truth()
    assert truth["total_files"] >= 12
    formats = {v["format"] for v in truth["stls"].values()}
    assert "ascii" in formats and "binary" in formats
    assert "base_housing.3mf" in truth["non_stls"]


def test_t0_node_chrome_and_mjs_syntax() -> None:
    node_proc = subprocess.run(
        ["node", "--version"],
        cwd=str(REPO_ROOT),
        env=clean_env(),
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert node_proc.returncode == 0, f"node --version failed: {node_proc.stderr}"
    major = int(node_proc.stdout.strip().lstrip("v").split(".")[0])
    assert major >= 22, f"Expected Node >= 22 for native WebSocket, got {node_proc.stdout}"

    assert CHROME_PATH.exists(), f"Chrome binary missing at {CHROME_PATH}"

    chk = subprocess.run(
        ["node", "--check", str(BROWSER_SCRIPT)],
        cwd=str(REPO_ROOT),
        env=clean_env(),
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert chk.returncode == 0, f"node --check failed: {chk.stderr}"


def test_t0_proxy_bypass_local_http_probe() -> None:
    class _ProbeHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            payload = json.dumps({"probe": "ok", "path": self.path}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    class _Srv(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True

    srv = _Srv(("127.0.0.1", 0), _ProbeHandler)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        status, headers, body = http_request(f"http://127.0.0.1:{port}/health")
        assert status == 200
        assert "application/json" in headers.get("content-type", "")
        assert json.loads(body.decode("utf-8")) == {"probe": "ok", "path": "/health"}
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=3.0)


def test_t0_chrome_cdp_webgl2_swiftshader_self_test() -> None:
    proc = subprocess.run(
        ["node", str(BROWSER_SCRIPT), "--self-test"],
        cwd=str(REPO_ROOT),
        env=clean_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=45,
    )
    assert proc.returncode == 0, f"--self-test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    data = json.loads(proc.stdout)
    assert data["ok"] is True
    assert data["scenario"] == "self_test"
    assert "swiftshader" in (data.get("renderer") or "").lower()
    assert data["nonBgPixels"] >= 500
    assert data["uniqueLuminance"] >= 3
    assert data["capturedIntentionalExceptions"] >= 1
    assert data["capturedIntentionalConsoleErrors"] >= 1


def test_t0_workspace_restorer_round_trip() -> None:
    with tempfile.TemporaryDirectory(prefix="e2e_restorer_test_") as tmp:
        root = Path(tmp)
        state_file = root / "project_state.json"
        status_file = root / "PROJECT_STATUS.md"
        stl_dir = root / "stl"
        scad_file = root / "part.scad"
        stl_dir.mkdir(parents=True)

        orig_state = '{"version": 1, "note": "שלום"}\n'.encode("utf-8")
        orig_status = "- [ ] משימה ראשונה\n".encode("utf-8")
        state_file.write_bytes(orig_state)
        status_file.write_bytes(orig_status)
        (stl_dir / "existing.stl").write_bytes(b"solid x\nendsolid x\n")
        scad_file.write_text("cube(10);\n", encoding="utf-8")
        orig_mtime_ns = scad_file.stat().st_mtime_ns

        with WorkspaceRestorer(
            state_file=state_file,
            status_file=status_file,
            stl_dir=stl_dir,
            watch_mtimes=[scad_file],
        ):
            state_file.write_bytes(b'{"mutated": true}')
            status_file.write_bytes(b"- [x] mutated")
            (stl_dir / "e2e_tmp_part.stl").write_bytes(b"temp")
            (stl_dir / "untracked_temp.stl").write_bytes(b"temp2")
            now_ns = time.time_ns() + 60_000_000_000
            os.utime(scad_file, ns=(now_ns, now_ns))

        assert state_file.read_bytes() == orig_state
        assert status_file.read_bytes() == orig_status
        assert (stl_dir / "existing.stl").exists()
        assert not (stl_dir / "e2e_tmp_part.stl").exists()
        assert not (stl_dir / "untracked_temp.stl").exists()
        assert abs(scad_file.stat().st_mtime_ns - orig_mtime_ns) < 1_000_000

        # Also verify non-existent state_file is unlinked on exit
        absent_state = root / "absent_state.json"
        with WorkspaceRestorer(
            state_file=absent_state,
            status_file=status_file,
            stl_dir=stl_dir,
        ):
            absent_state.write_text("{}", encoding="utf-8")
            assert absent_state.exists()
        assert not absent_state.exists()
