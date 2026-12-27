"""Comprehensive unit and integration tests for Milestone M1 (sync engine + HTTP server)."""

from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import threading
import urllib.error
import urllib.request

import pytest

from dashboard import server, sync_dashboard

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _clean_env() -> dict[str, str]:
    env = os.environ.copy()
    for key in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        env.pop(key, None)
    return env


def _http_get(url: str) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, method="GET")
    try:
        with OPENER.open(req, timeout=10) as resp:
            headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, headers, resp.read()
    except urllib.error.HTTPError as err:
        headers = {k.lower(): v for k, v in err.headers.items()}
        return err.code, headers, err.read()


def _http_post(url: str, body: bytes = b"") -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, data=body, method="POST")
    try:
        with OPENER.open(req, timeout=15) as resp:
            headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, headers, resp.read()
    except urllib.error.HTTPError as err:
        headers = {k.lower(): v for k, v in err.headers.items()}
        return err.code, headers, err.read()


def _make_binary_stl(triangles: list[tuple[tuple[float, float, float], ...]]) -> bytes:
    header = b"Test Binary STL".ljust(80, b"\x00")
    chunks = [header, struct.pack("<I", len(triangles))]
    for v1, v2, v3 in triangles:
        chunks.append(struct.pack("<12fH", 0.0, 0.0, 1.0, *v1, *v2, *v3, 0))
    return b"".join(chunks)


def _setup_minimal_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    cad = ws / "hardware" / "cad"
    stl = cad / "stl"
    docs = ws / "docs"
    stl.mkdir(parents=True)
    docs.mkdir(parents=True)

    for scad_name in ("params.scad", "base_turret.scad"):
        shutil.copy2(REPO_ROOT / "hardware" / "cad" / scad_name, cad / scad_name)
    for stl_name in ("base_housing.stl", "bearing_spacer.stl", "turret_hub.stl"):
        shutil.copy2(REPO_ROOT / "hardware" / "cad" / "stl" / stl_name, stl / stl_name)

    shutil.copy2(REPO_ROOT / "PROJECT_STATUS.md", ws / "PROJECT_STATUS.md")
    shutil.copy2(REPO_ROOT / "docs" / "wiring.md", docs / "wiring.md")
    return ws


def test_parse_real_workspace_stls() -> None:
    stl_dir = REPO_ROOT / "hardware" / "cad" / "stl"
    expected = {
        "base_housing.stl": ("ascii", 2944, [136.0, 136.0, 66.0]),
        "bearing_spacer.stl": ("ascii", 512, [41.7, 41.7, 4.0]),
        "turret_hub.stl": ("binary", 2136, [72.0, 72.0, 64.0]),
        "shoulder_link.stl": ("binary", 2600, [150.0, 30.0, 8.0]),
        "elbow_link.stl": ("binary", 2600, [140.0, 30.0, 8.0]),
        "servo_clevis_bracket.stl": ("binary", 1072, [60.0, 27.8, 28.0]),
        "gripper_finger_left.stl": ("binary", 544, [58.0, 16.0, 6.0]),
        "gripper_finger_right.stl": ("binary", 544, [58.0, 16.0, 6.0]),
        "psu_terminal_safety_cover.stl": ("binary", 1068, [104.0, 34.0, 44.0]),
        "electronics_tray.stl": ("binary", 4108, [92.0, 78.0, 8.0]),
        "base_assembly_preview.stl": ("binary", 5592, [136.0, 136.0, 108.5]),
        "base_assembly_cutaway.stl": ("binary", 2840, [136.0, 68.0, 108.5]),
    }

    found_stls = sorted(p.name for p in stl_dir.glob("*.stl"))
    assert found_stls == sorted(expected.keys())

    for fname, (fmt, tris, dims) in expected.items():
        res = sync_dashboard.parse_stl(stl_dir / fname)
        assert res["valid"] is True, f"{fname} failed: {res}"
        assert res["format"] == fmt
        assert res["triangles"] == tris
        assert res["error"] is None
        assert res["bbox"]["dims"] == pytest.approx(dims, abs=0.05)


def test_parse_stl_edge_cases(tmp_path: Path) -> None:
    empty_file = tmp_path / "empty.stl"
    empty_file.write_bytes(b"")
    r_empty = sync_dashboard.parse_stl(empty_file)
    assert r_empty["valid"] is False
    assert r_empty["format"] == "invalid"

    bin_zero = tmp_path / "bin_zero.stl"
    bin_zero.write_bytes(_make_binary_stl([]))
    r_bin_zero = sync_dashboard.parse_stl(bin_zero)
    assert r_bin_zero["valid"] is True
    assert r_bin_zero["format"] == "binary"
    assert r_bin_zero["triangles"] == 0

    ascii_zero = tmp_path / "ascii_zero.stl"
    ascii_zero.write_text("solid empty_part\nendsolid empty_part\n", encoding="utf-8")
    r_ascii_zero = sync_dashboard.parse_stl(ascii_zero)
    assert r_ascii_zero["valid"] is True
    assert r_ascii_zero["format"] == "ascii"
    assert r_ascii_zero["triangles"] == 0

    trunc_bin = tmp_path / "trunc_bin.stl"
    trunc_bin.write_bytes(b"Header".ljust(80, b"\x00") + struct.pack("<I", 5) + b"\x00" * 16)
    r_trunc = sync_dashboard.parse_stl(trunc_bin)
    assert r_trunc["valid"] is False

    nan_bin = tmp_path / "nan_bin.stl"
    nan_bin.write_bytes(
        _make_binary_stl([((0.0, 0.0, 0.0), (1.0, float("nan"), 0.0), (0.0, 1.0, 0.0))])
    )
    r_nan_bin = sync_dashboard.parse_stl(nan_bin)
    assert r_nan_bin["valid"] is False
    assert r_nan_bin["format"] == "binary"

    nan_ascii = tmp_path / "nan_ascii.stl"
    nan_ascii.write_text(
        "solid bad\n"
        "facet normal 0 0 1\n"
        "  outer loop\n"
        "    vertex 0 0 0\n"
        "    vertex inf 0 0\n"
        "    vertex 0 1 0\n"
        "  endloop\n"
        "endfacet\n"
        "endsolid bad\n",
        encoding="utf-8",
    )
    r_nan_ascii = sync_dashboard.parse_stl(nan_ascii)
    assert r_nan_ascii["valid"] is False
    assert r_nan_ascii["format"] == "ascii"

    trunc_ascii = tmp_path / "trunc_ascii.stl"
    trunc_ascii.write_text(
        "solid trunc\n"
        "facet normal 0 0 1\n"
        "  outer loop\n"
        "    vertex 0 0 0\n"
        "    vertex 1 0 0\n"
        "  endloop\n"
        "endfacet\n"
        "endsolid trunc\n",
        encoding="utf-8",
    )
    r_trunc_ascii = sync_dashboard.parse_stl(trunc_ascii)
    assert r_trunc_ascii["valid"] is False


def test_sync_rollups_staleness_autodiscovery_and_cleanup(tmp_path: Path) -> None:
    ws = _setup_minimal_workspace(tmp_path)
    state_file = ws / "dashboard" / "project_state.json"

    state = sync_dashboard.sync_all(ws, state_file=state_file, write_state=True, run_tests=False)
    assert state["activity"]["git_branch"] == "unavailable"
    assert state["activity"]["dirty_files"] == []
    assert state["activity"]["checklist_summary"]["done"] == 6
    assert state["activity"]["checklist_summary"]["total"] == 16
    assert state["activity"]["wiring_checklist"]["total"] == 5
    assert state["activity"]["kinematics_tests"]["status"] == "not_present"

    # Touch params.scad to be strictly newer than all STLs -> all 3 STLs become stale
    future_t = (ws / "hardware" / "cad" / "stl" / "turret_hub.stl").stat().st_mtime + 120.0
    os.utime(ws / "hardware" / "cad" / "params.scad", (future_t, future_t))
    state2 = sync_dashboard.sync_all(ws, state_file=state_file, write_state=True, run_tests=False)
    assert state2["project"]["counts"]["stale_stls"] == 3
    assert all(a["stale_vs_scad"] is True for a in state2["stl_assets"])

    # Auto-discover an unknown binary STL
    custom_stl = ws / "hardware" / "cad" / "stl" / "custom_sensor_mount.stl"
    custom_stl.write_bytes(
        _make_binary_stl([((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 5.0, 0.0))])
    )
    state3 = sync_dashboard.sync_all(ws, state_file=state_file, write_state=True, run_tests=False)
    assert any(c["id"] == "cad_custom_sensor_mount" and c.get("auto_discovered") for c in state3["components"])
    custom_asset = next(a for a in state3["stl_assets"] if a["filename"] == "custom_sensor_mount.stl")
    assert custom_asset["url"] == "stl/custom_sensor_mount.stl"
    assert custom_asset["triangles"] == 1

    # Delete the unknown STL -> auto-discovered component is cleanly removed
    custom_stl.unlink()
    state4 = sync_dashboard.sync_all(ws, state_file=state_file, write_state=True, run_tests=False)
    assert not any(c["id"] == "cad_custom_sensor_mount" for c in state4["components"])
    assert not any(a["filename"] == "custom_sensor_mount.stl" for a in state4["stl_assets"])

    # Edit PROJECT_STATUS.md checkbox -> checklist_summary updates
    ps_path = ws / "PROJECT_STATUS.md"
    ps_text = ps_path.read_text(encoding="utf-8").replace("- [ ] **PLANER:**", "- [x] **PLANER:**", 1)
    ps_path.write_text(ps_text, encoding="utf-8")
    state5 = sync_dashboard.sync_all(ws, state_file=state_file, write_state=True, run_tests=False)
    assert state5["activity"]["checklist_summary"]["done"] == 7
    assert state5["activity"]["checklist_summary"]["total"] == 16


def test_cli_subcommands_roundtrip_and_export_static(tmp_path: Path) -> None:
    ws = _setup_minimal_workspace(tmp_path)
    state_file = ws / "dashboard" / "project_state.json"
    script = str(REPO_ROOT / "dashboard" / "sync_dashboard.py")
    env = _clean_env()

    def _run_cli(*cli_args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, script, *cli_args],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )

    assert _run_cli("sync", "--workspace", str(ws), "--state-file", str(state_file), "--skip-tests").returncode == 0
    assert _run_cli("check", "--workspace", str(ws), "--state-file", str(state_file)).returncode == 0

    # add-component & duplicate failure
    r_add = _run_cli(
        "add-component",
        "--workspace", str(ws),
        "--state-file", str(state_file),
        "--id", "test_lidar",
        "--name", "Test LiDAR Sensor",
        "--subsystem", "electronics_bom",
        "--status", "in_progress",
        "--progress", "50",
    )
    assert r_add.returncode == 0
    r_dup = _run_cli(
        "add-component",
        "--workspace", str(ws),
        "--state-file", str(state_file),
        "--id", "test_lidar",
        "--name", "Duplicate",
        "--subsystem", "electronics_bom",
    )
    assert r_dup.returncode != 0

    # set-component & unknown failure
    r_set = _run_cli(
        "set-component",
        "--workspace", str(ws),
        "--state-file", str(state_file),
        "--id", "test_lidar",
        "--status", "completed",
        "--progress", "100",
        "--notes", "Bench verified",
    )
    assert r_set.returncode == 0
    assert _run_cli(
        "set-component",
        "--workspace", str(ws),
        "--state-file", str(state_file),
        "--id", "nonexistent_part",
        "--status", "completed",
    ).returncode != 0

    # add-activity
    assert _run_cli(
        "add-activity",
        "--workspace", str(ws),
        "--state-file", str(state_file),
        "--actor", "QA",
        "--summary", "Verified CLI activity logging",
        "--component", "test_lidar",
    ).returncode == 0

    # remove-component
    assert _run_cli(
        "remove-component",
        "--workspace", str(ws),
        "--state-file", str(state_file),
        "--id", "test_lidar",
    ).returncode == 0
    assert _run_cli("check", "--workspace", str(ws), "--state-file", str(state_file)).returncode == 0

    # Simulate drift: delete STL on disk, check fails, re-sync or restore passes
    ps_path = ws / "PROJECT_STATUS.md"
    ps_path.write_text(
        ps_path.read_text(encoding="utf-8").replace("- [ ] **PLANER:**", "- [x] **PLANER:**", 1),
        encoding="utf-8",
    )
    r_drift = _run_cli("check", "--workspace", str(ws), "--state-file", str(state_file))
    assert r_drift.returncode != 0
    assert _run_cli("sync", "--workspace", str(ws), "--state-file", str(state_file), "--skip-tests").returncode == 0
    assert _run_cli("check", "--workspace", str(ws), "--state-file", str(state_file)).returncode == 0

    # export-static into isolated tmp_path (never mutating workspace public/)
    tmp_static = tmp_path / "mock_static"
    tmp_static.mkdir()
    (tmp_static / "index.html").write_text("<html><body>Mock</body></html>", encoding="utf-8")
    (tmp_static / "app.js").write_text("console.log('ok');", encoding="utf-8")

    out_bundle = tmp_path / "out_public"
    (out_bundle / "stl").mkdir(parents=True)
    (out_bundle / "404.html").write_text("<h1>404</h1>", encoding="utf-8")
    (out_bundle / "stl" / "stale_removed.stl").write_bytes(b"stale")

    r_exp = _run_cli(
        "export-static",
        "--workspace", str(ws),
        "--state-file", str(state_file),
        "--static-dir", str(tmp_static),
        "--out", str(out_bundle),
        "--skip-tests",
    )
    assert r_exp.returncode == 0, r_exp.stderr
    assert (out_bundle / "index.html").is_file()
    assert (out_bundle / "app.js").is_file()
    assert (out_bundle / "404.html").is_file()  # preserved
    assert not (out_bundle / "stl" / "stale_removed.stl").exists()  # stale STL pruned
    assert (out_bundle / "stl" / "base_housing.stl").is_file()
    static_state = json.loads((out_bundle / "data" / "state.json").read_text(encoding="utf-8"))
    assert static_state["static_mode"] is True
    cad_json = json.loads((out_bundle / "data" / "cad_assets.json").read_text(encoding="utf-8"))
    assert cad_json["static_mode"] is True
    assert len(cad_json["assets"]) == 3


def test_server_port0_subprocess_and_api(tmp_path: Path) -> None:
    ws = _setup_minimal_workspace(tmp_path)
    state_file = ws / "dashboard" / "project_state.json"
    server_script = str(REPO_ROOT / "dashboard" / "server.py")
    proc = subprocess.Popen(
        [
            sys.executable,
            server_script,
            "--host", "127.0.0.1",
            "--port", "0",
            "--workspace", str(ws),
            "--static-dir", str(tmp_path / "no_static_yet"),
            "--state-file", str(state_file),
        ],
        cwd=str(REPO_ROOT),
        env=_clean_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    try:
        assert proc.stdout is not None
        ready_line = proc.stdout.readline().strip()
        ready = json.loads(ready_line)
        assert ready["status"] == "ready"
        port = int(ready["port"])
        assert port > 0
        base_url = ready["url"].rstrip("/")

        for route in ("/api/state", "/data/state.json"):
            code, hdrs, body = _http_get(f"{base_url}{route}")
            assert code == 200
            assert hdrs.get("cache-control") == "no-store"
            assert hdrs.get("x-content-type-options") == "nosniff"
            assert hdrs.get("x-dashboard-mode") == "live-server"
            payload = json.loads(body.decode("utf-8"))
            assert payload["project"]["counts"]["total_stls"] == 3
            assert all(a["url"].startswith("stl/") for a in payload["stl_assets"])

        for route in ("/api/cad/assets", "/data/cad_assets.json"):
            code, hdrs, body = _http_get(f"{base_url}{route}")
            assert code == 200
            assert hdrs.get("x-dashboard-mode") == "live-server"
            cad_payload = json.loads(body.decode("utf-8"))
            assert len(cad_payload["assets"]) == 3
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def test_server_routes_stl_static_root_and_traversal(tmp_path: Path) -> None:
    ws = _setup_minimal_workspace(tmp_path)
    state_file = ws / "dashboard" / "project_state.json"
    static_dir = tmp_path / "static_bundle"

    srv = server.create_server(
        host="127.0.0.1",
        port=0,
        workspace_dir=ws,
        static_dir=static_dir,
        state_file=state_file,
    )
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{srv.server_address[1]}"

        # Fallback HTML5 page when static/index.html is absent
        code, hdrs, body = _http_get(f"{base_url}/")
        assert code == 200
        assert "text/html" in hdrs.get("content-type", "")
        assert "<!DOCTYPE html>" in body.decode("utf-8")

        # Create temp static assets and test both /static/<asset> and /<asset>
        static_dir.mkdir(parents=True)
        (static_dir / "index.html").write_text("<!DOCTYPE html><html><body>Dashboard</body></html>", encoding="utf-8")
        (static_dir / "styles.css").write_text("body { color: #111; }", encoding="utf-8")
        (static_dir / "app.js").write_text("export const ready = true;", encoding="utf-8")

        code, _, body = _http_get(f"{base_url}/")
        assert code == 200
        assert b"Dashboard" in body

        for path_url, expected_sub in (
            ("/static/app.js", b"export const ready = true;"),
            ("/app.js", b"export const ready = true;"),
            ("/styles.css", b"body { color: #111; }"),
        ):
            c, h, b = _http_get(f"{base_url}{path_url}")
            assert c == 200
            assert h.get("cache-control") == "no-store"
            assert expected_sub in b

        # STL serving
        c_stl, h_stl, b_stl = _http_get(f"{base_url}/stl/base_housing.stl")
        assert c_stl == 200
        assert h_stl.get("content-type") == "model/stl"
        assert len(b_stl) == 499693

        # Path traversal & invalid extension rejection
        for bad_path in (
            "/stl/../params.scad",
            "/stl/..%2fparams.scad",
            "/stl/foo.txt",
            "/static/../dashboard/project_state.json",
            "/../PROJECT_STATUS.md",
        ):
            c_bad, _, _ = _http_get(f"{base_url}{bad_path}")
            assert c_bad in (403, 404), f"{bad_path} returned {c_bad}"

        # POST /api/sync writes project_state.json
        c_post, h_post, b_post = _http_post(f"{base_url}/api/sync")
        assert c_post == 200
        assert h_post.get("x-dashboard-mode") == "live-server"
        assert state_file.is_file()
        assert json.loads(b_post.decode("utf-8"))["project"]["counts"]["total_stls"] == 3
    finally:
        srv.shutdown()
        srv.server_close()


def test_real_project_state_json_valid() -> None:
    state_file = REPO_ROOT / "dashboard" / "project_state.json"
    assert state_file.is_file(), "Run sync_dashboard.py sync before running tests."
    ok, errors, _warnings = sync_dashboard.check_state(REPO_ROOT, state_file=state_file)
    assert ok is True, f"check_state errors: {errors}"

    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert len(state["subsystems"]) == 5
    assert len(state["stl_assets"]) == 12
    assert state["project"]["counts"]["stale_stls"] == 1
    bearing = next(a for a in state["stl_assets"] if a["filename"] == "bearing_spacer.stl")
    assert bearing["stale_vs_scad"] is True
    shoulder = next(a for a in state["stl_assets"] if a["filename"] == "shoulder_link.stl")
    assert shoulder["assembly_transform"]["pivot_mm"] == [0.0, 0.0, 92.5]
    assert shoulder["assembly_transform"]["pivot_frame"] == "world"
    assert all(a["url"].startswith("stl/") for a in state["stl_assets"])
    assert state["activity"]["checklist_summary"]["done"] == 6
    assert state["activity"]["checklist_summary"]["total"] == 16
    assert state["activity"]["wiring_checklist"]["total"] == 5
    assert state["activity"]["kinematics_tests"]["status"] == "passed"
    assert state["activity"]["kinematics_tests"]["passed"] == 7


def test_parse_stl_whitespace_endsolid_and_binary_header_trap(tmp_path: Path) -> None:
    # 1. Tab and multi-space ASCII STL should parse cleanly
    ws_ascii = tmp_path / "tabs_spaces.stl"
    ws_ascii.write_text(
        "solid   tab_part\n"
        "  facet\tnormal   0   0  1\n"
        "    outer   loop\n"
        "      vertex\t0\t0\t0\n"
        "      vertex   1.5   0   0\n"
        "      vertex\t0\t2.5\t0\n"
        "    endloop\n"
        "  endfacet\n"
        "endsolid\ttab_part\n",
        encoding="utf-8",
    )
    r_ws = sync_dashboard.parse_stl(ws_ascii)
    assert r_ws["valid"] is True
    assert r_ws["format"] == "ascii"
    assert r_ws["triangles"] == 1
    assert r_ws["bbox"]["dims"] == [1.5, 2.5, 0.0]

    # 2. Truncated ASCII STL missing endsolid after valid endfacet must fail
    missing_endsolid = tmp_path / "missing_endsolid.stl"
    missing_endsolid.write_text(
        "solid truncated_after_facet\n"
        "facet normal 0 0 1\n"
        "  outer loop\n"
        "    vertex 0 0 0\n"
        "    vertex 1 0 0\n"
        "    vertex 0 1 0\n"
        "  endloop\n"
        "endfacet\n",
        encoding="utf-8",
    )
    r_trunc_end = sync_dashboard.parse_stl(missing_endsolid)
    assert r_trunc_end["valid"] is False
    assert r_trunc_end["format"] == "ascii"
    assert "endsolid" in (r_trunc_end["error"] or "").lower()

    # 3. 134-byte binary STL with 80-byte header starting with 'solid ' & containing 'facet normal'
    trap_header = b"solid part (converted from facet normal ascii)".ljust(80, b"\x00")
    tri_bytes = struct.pack(
        "<12fH",
        0.0, 0.0, 1.0,
        0.0, 0.0, 0.0,
        4.0, 0.0, 0.0,
        0.0, 3.0, 0.0,
        0,
    )
    bin_trap = tmp_path / "binary_solid_trap.stl"
    bin_trap.write_bytes(trap_header + struct.pack("<I", 1) + tri_bytes)
    assert len(bin_trap.read_bytes()) == 134
    r_trap = sync_dashboard.parse_stl(bin_trap)
    assert r_trap["valid"] is True
    assert r_trap["format"] == "binary"
    assert r_trap["triangles"] == 1
    assert r_trap["bbox"]["dims"] == [4.0, 3.0, 0.0]

    # 4. Valid 184-byte and 234-byte ASCII STLs starting with 'solid' -> format='ascii'
    ascii_184_base = (
        "solid p184\n"
        "facet normal 0 0 1\n"
        "outer loop\n"
        "vertex 0 0 0\n"
        "vertex 2 0 0\n"
        "vertex 0 2 0\n"
        "endloop\n"
        "endfacet\n"
        "endsolid p184\n"
    )
    pad_184 = 184 - len(ascii_184_base.encode("utf-8"))
    assert pad_184 >= 0
    ascii_184 = tmp_path / "ascii_184.stl"
    ascii_184.write_bytes(
        ascii_184_base.replace("p184\n", "p184" + " " * pad_184 + "\n", 1).encode("utf-8")
    )
    assert len(ascii_184.read_bytes()) == 184
    r_184 = sync_dashboard.parse_stl(ascii_184)
    assert r_184["valid"] is True
    assert r_184["format"] == "ascii"
    assert r_184["triangles"] == 1

    pad_234 = 234 - len(ascii_184_base.encode("utf-8"))
    ascii_234 = tmp_path / "ascii_234.stl"
    ascii_234.write_bytes(
        ascii_184_base.replace("p184\n", "p184" + " " * pad_234 + "\n", 1).encode("utf-8")
    )
    assert len(ascii_234.read_bytes()) == 234
    r_234 = sync_dashboard.parse_stl(ascii_234)
    assert r_234["valid"] is True
    assert r_234["format"] == "ascii"
    assert r_234["triangles"] == 1


def test_check_state_detects_post_sync_stl_corruption_and_scad_drift(tmp_path: Path) -> None:
    ws = _setup_minimal_workspace(tmp_path)
    state_file = ws / "dashboard" / "project_state.json"
    sync_dashboard.sync_all(ws, state_file=state_file, write_state=True, run_tests=False)

    ok, errors, _ = sync_dashboard.check_state(ws, state_file=state_file)
    assert ok is True, f"Expected initial check to pass, got: {errors}"

    # 1. Corrupt an STL on disk after sync -> check_state must fail
    turret_stl = ws / "hardware" / "cad" / "stl" / "turret_hub.stl"
    original_bytes = turret_stl.read_bytes()
    orig_stat = turret_stl.stat()
    turret_stl.write_bytes(b"CORRUPTED_ON_DISK_AFTER_SYNC")

    ok_corrupt, errs_corrupt, _ = sync_dashboard.check_state(ws, state_file=state_file)
    assert ok_corrupt is False
    assert any("turret_hub.stl" in e for e in errs_corrupt)

    script = str(REPO_ROOT / "dashboard" / "sync_dashboard.py")
    r_cli = subprocess.run(
        [sys.executable, script, "check", "--workspace", str(ws), "--state-file", str(state_file)],
        cwd=str(REPO_ROOT),
        env=_clean_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )
    assert r_cli.returncode == 1

    # Restore STL + mtime -> check passes again
    turret_stl.write_bytes(original_bytes)
    os.utime(turret_stl, (orig_stat.st_atime, orig_stat.st_mtime))
    ok_restored, errs_restored, _ = sync_dashboard.check_state(ws, state_file=state_file)
    assert ok_restored is True, f"Expected restored check to pass, got: {errs_restored}"

    # 2. Bump .scad mtime after sync -> check_state detects staleness drift
    future_t = orig_stat.st_mtime + 120.0
    os.utime(ws / "hardware" / "cad" / "params.scad", (future_t, future_t))
    ok_scad, errs_scad, _ = sync_dashboard.check_state(ws, state_file=state_file)
    assert ok_scad is False
    assert any("staleness drift" in e.lower() for e in errs_scad)


def test_server_head_favicon_204_no_content_length_and_sync_error_500(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = _setup_minimal_workspace(tmp_path)
    state_file = ws / "dashboard" / "project_state.json"
    static_dir = tmp_path / "no_static"

    srv = server.create_server(
        host="127.0.0.1",
        port=0,
        workspace_dir=ws,
        static_dir=static_dir,
        state_file=state_file,
    )
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        port = srv.server_address[1]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            conn.request("HEAD", "/favicon.ico")
            resp = conn.getresponse()
            resp.read()
            assert resp.status == 204
            header_names = {k.lower() for k, _ in resp.getheaders()}
            assert "content-length" not in header_names
        finally:
            conn.close()

        # Simulate unexpected error inside sync_all -> server returns 500 JSON instead of dropping connection
        def _boom(*_args: object, **_kwargs: object) -> dict[str, object]:
            raise RuntimeError("simulated disk failure")

        monkeypatch.setattr(sync_dashboard, "sync_all", _boom)
        base_url = f"http://127.0.0.1:{port}"
        for code, payload_bytes in (
            _http_get(f"{base_url}/api/state")[0::2],
            _http_get(f"{base_url}/api/cad/assets")[0::2],
            _http_get(f"{base_url}/")[0::2],
            _http_post(f"{base_url}/api/sync")[0::2],
        ):
            assert code == 500
            err_json = json.loads(payload_bytes.decode("utf-8"))
            assert err_json["status"] == 500
            assert "simulated disk failure" in err_json["error"]
    finally:
        srv.shutdown()
        srv.server_close()


def test_parse_stl_multi_solid_and_loop_state_machine(tmp_path: Path) -> None:
    tri_a = (
        "facet normal 0 0 1\n"
        "  outer loop\n"
        "    vertex 0 0 0\n"
        "    vertex 1 0 0\n"
        "    vertex 0 1 0\n"
        "  endloop\n"
        "endfacet\n"
    )
    tri_b = (
        "facet normal 0 0 1\n"
        "  outer loop\n"
        "    vertex 2 0 0\n"
        "    vertex 3 0 0\n"
        "    vertex 2 1 0\n"
        "  endloop\n"
        "endfacet\n"
    )

    # 1. Valid multi-solid ASCII STL -> valid=True, triangles=2
    valid_multi = tmp_path / "valid_multi.stl"
    valid_multi.write_text(
        f"solid a\n{tri_a}endsolid a\nsolid b\n{tri_b}endsolid b\n",
        encoding="utf-8",
    )
    r_valid_multi = sync_dashboard.parse_stl(valid_multi)
    assert r_valid_multi["valid"] is True
    assert r_valid_multi["format"] == "ascii"
    assert r_valid_multi["triangles"] == 2
    assert isinstance(r_valid_multi.get("sha256"), str) and len(r_valid_multi["sha256"]) == 64

    # 2. multi_solid_first_missing_endsolid -> valid=False
    first_missing_endsolid = tmp_path / "multi_first_missing_endsolid.stl"
    first_missing_endsolid.write_text(
        f"solid a\n{tri_a}solid b\n{tri_b}endsolid b\n",
        encoding="utf-8",
    )
    r_first_missing = sync_dashboard.parse_stl(first_missing_endsolid)
    assert r_first_missing["valid"] is False
    assert r_first_missing["format"] == "ascii"

    # 3. facet_after_endsolid_no_solid -> valid=False
    facet_outside = tmp_path / "facet_after_endsolid.stl"
    facet_outside.write_text(
        f"solid a\n{tri_a}endsolid a\n{tri_b}",
        encoding="utf-8",
    )
    r_outside = sync_dashboard.parse_stl(facet_outside)
    assert r_outside["valid"] is False
    assert r_outside["format"] == "ascii"

    # 4. Stray endsolid (after closed solid, and standalone) -> valid=False
    stray_after = tmp_path / "stray_endsolid_after.stl"
    stray_after.write_text(
        f"solid a\n{tri_a}endsolid a\nendsolid a\n",
        encoding="utf-8",
    )
    r_stray_after = sync_dashboard.parse_stl(stray_after)
    assert r_stray_after["valid"] is False
    assert "stray endsolid" in (r_stray_after["error"] or "").lower()

    stray_only = tmp_path / "stray_endsolid_only.stl"
    stray_only.write_text("endsolid stray\n", encoding="utf-8")
    assert sync_dashboard.parse_stl(stray_only)["valid"] is False

    # 5. Missing endloop before endsolid -> valid=False
    missing_endloop = tmp_path / "missing_endloop.stl"
    missing_endloop.write_text(
        "solid bad_loop\n"
        "facet normal 0 0 1\n"
        "  outer loop\n"
        "    vertex 0 0 0\n"
        "    vertex 1 0 0\n"
        "    vertex 0 1 0\n"
        "endsolid bad_loop\n",
        encoding="utf-8",
    )
    assert sync_dashboard.parse_stl(missing_endloop)["valid"] is False


def test_check_state_detects_subsecond_same_size_stl_edit_via_sha256(tmp_path: Path) -> None:
    ws = _setup_minimal_workspace(tmp_path)
    state_file = ws / "dashboard" / "project_state.json"
    state = sync_dashboard.sync_all(ws, state_file=state_file, write_state=True, run_tests=False)

    turret_asset = next(a for a in state["stl_assets"] if a["filename"] == "turret_hub.stl")
    assert isinstance(turret_asset.get("sha256"), str) and len(turret_asset["sha256"]) == 64

    turret_stl = ws / "hardware" / "cad" / "stl" / "turret_hub.stl"
    orig_bytes = turret_stl.read_bytes()
    orig_stat = turret_stl.stat()

    # Craft a valid binary STL of the exact same byte length & triangle count with one modified vertex float
    assert len(orig_bytes) >= 84 + 50
    modified_bytes = (
        orig_bytes[: 84 + 12]
        + struct.pack("<f", 99.0)
        + orig_bytes[84 + 16 :]
    )
    assert len(modified_bytes) == len(orig_bytes)
    assert modified_bytes != orig_bytes

    # Keep mtime within the exact same integer UTC second (e.g. +0.2s or exact integer second)
    same_sec_mtime = float(int(orig_stat.st_mtime)) + 0.2
    os.utime(turret_stl, (orig_stat.st_atime, same_sec_mtime))
    # Re-sync at the .2s timestamp so recorded mtime_utc is that exact integer second
    sync_dashboard.sync_all(ws, state_file=state_file, write_state=True, run_tests=False)

    # Now overwrite with same-size valid binary STL and bump mtime by +0.2s (same integer UTC second!)
    turret_stl.write_bytes(modified_bytes)
    os.utime(turret_stl, (orig_stat.st_atime, same_sec_mtime + 0.2))

    ok, errors, _ = sync_dashboard.check_state(ws, state_file=state_file)
    assert ok is False
    assert any("sha256" in e.lower() and "turret_hub.stl" in e for e in errors)

    # Backward compatibility: legacy fixture omitting sha256 still passes when size/mtime/tris match
    legacy_state = json.loads(state_file.read_text(encoding="utf-8"))
    for asset in legacy_state["stl_assets"]:
        asset.pop("sha256", None)
    sync_dashboard.atomic_write_json(state_file, legacy_state)
    turret_stl.write_bytes(orig_bytes)
    os.utime(turret_stl, (orig_stat.st_atime, same_sec_mtime + 0.2))
    ok_legacy, errs_legacy, _ = sync_dashboard.check_state(ws, state_file=state_file)
    assert ok_legacy is True, f"Legacy fixture without sha256 failed: {errs_legacy}"


def test_cli_qty_validation_and_export_static_existing_file_clean_error(tmp_path: Path) -> None:
    ws = _setup_minimal_workspace(tmp_path)
    state_file = ws / "dashboard" / "project_state.json"
    script = str(REPO_ROOT / "dashboard" / "sync_dashboard.py")
    env = _clean_env()

    def _run_cli(*cli_args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, script, *cli_args],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )

    assert _run_cli("sync", "--workspace", str(ws), "--state-file", str(state_file), "--skip-tests").returncode == 0

    for bad_qty in ("-5", "0"):
        r_bad_qty = _run_cli(
            "add-component",
            "--workspace", str(ws),
            "--state-file", str(state_file),
            "--id", f"bad_qty_{bad_qty}",
            "--name", "Bad Qty Part",
            "--subsystem", "electronics_bom",
            "--qty", bad_qty,
        )
        assert r_bad_qty.returncode == 1
        assert "ERROR:" in r_bad_qty.stderr
        assert "Traceback" not in r_bad_qty.stderr

    r_bad_set_qty = _run_cli(
        "set-component",
        "--workspace", str(ws),
        "--state-file", str(state_file),
        "--id", "bom_mg996r_servos",
        "--qty", "0",
    )
    assert r_bad_set_qty.returncode == 1
    assert "ERROR:" in r_bad_set_qty.stderr
    assert "Traceback" not in r_bad_set_qty.stderr

    existing_file = tmp_path / "not_a_directory.txt"
    existing_file.write_text("occupied", encoding="utf-8")
    r_exp_file = _run_cli(
        "export-static",
        "--workspace", str(ws),
        "--state-file", str(state_file),
        "--out", str(existing_file),
        "--skip-tests",
    )
    assert r_exp_file.returncode == 1
    assert "ERROR:" in r_exp_file.stderr
    assert "Traceback" not in r_exp_file.stderr
    assert existing_file.read_text(encoding="utf-8") == "occupied"
