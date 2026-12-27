"""Tier 2: Boundary, negative, security/XSS, corrupt STL, CLI validation, and browser edge cases."""

from __future__ import annotations

import concurrent.futures
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    M1_ARTIFACTS,
    M2_ARTIFACTS,
    PROJECT_STATUS_FILE,
    SCAD_DIR,
    STATE_FILE,
    STL_DIR,
    WorkspaceRestorer,
    assert_clean_browser_diagnostics,
    get_existing_component_id,
    http_request,
    make_valid_binary_stl,
    require_live_or_skip,
    run_browser_scenario,
    run_sync_cli,
    scan_workspace_stl_ground_truth,
    start_dashboard_server,
)


@pytest.fixture(scope="module")
def live_m1_boundary_srv(request: pytest.FixtureRequest):
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 backend required")
    with start_dashboard_server() as srv:
        yield srv


# ---------------------------------------------------------------------------
# A. Server Routing, Traversal & Concurrency (T2-A-01 .. T2-A-06)
# ---------------------------------------------------------------------------


def test_t2_a_01_stl_path_traversal_dotdot(live_m1_boundary_srv: dict[str, Any]) -> None:
    status, _, body = http_request(f"{live_m1_boundary_srv['url']}/stl/../server.py")
    assert status in (403, 404)
    assert b"ThreadingHTTPServer" not in body
    # Server remains healthy afterward
    ok_status, _, _ = http_request(f"{live_m1_boundary_srv['url']}/api/state")
    assert ok_status == 200


def test_t2_a_02_stl_encoded_and_backslash_traversal(
    live_m1_boundary_srv: dict[str, Any],
) -> None:
    for suffix in ("..%2Fserver.py", "..%5Cserver.py", "..\\server.py"):
        status, _, body = http_request(f"{live_m1_boundary_srv['url']}/stl/{suffix}")
        assert status in (400, 403, 404), f"Unexpected status {status} on /stl/{suffix}"
        assert b"ThreadingHTTPServer" not in body


def test_t2_a_03_stl_non_stl_extension_blocked(
    live_m1_boundary_srv: dict[str, Any],
) -> None:
    assert (STL_DIR / "base_housing.3mf").exists()
    status, _, _ = http_request(f"{live_m1_boundary_srv['url']}/stl/base_housing.3mf")
    assert status in (403, 404)


def test_t2_a_04_missing_stl_and_api_404(live_m1_boundary_srv: dict[str, Any]) -> None:
    for path in ("/stl/does_not_exist.stl", "/api/nonexistent"):
        status, _, body = http_request(f"{live_m1_boundary_srv['url']}{path}")
        assert status == 404
        assert b"Traceback" not in body


def test_t2_a_05_wrong_http_methods_no_500(live_m1_boundary_srv: dict[str, Any]) -> None:
    for method, path in (
        ("GET", "/api/sync"),
        ("POST", "/api/state"),
        ("DELETE", "/stl/turret_hub.stl"),
    ):
        status, _, body = http_request(f"{live_m1_boundary_srv['url']}{path}", method=method)
        assert status in (404, 405, 501), f"{method} {path} returned {status}"
        assert b"Traceback" not in body


def test_t2_a_06_concurrent_stl_and_state_requests(
    live_m1_boundary_srv: dict[str, Any],
) -> None:
    truth = scan_workspace_stl_ground_truth()
    urls: list[tuple[str, int | None]] = [
        (f"{live_m1_boundary_srv['url']}/stl/{fname}", info["bytes"])
        for fname, info in truth["stls"].items()
    ]
    for _ in range(4):
        urls.append((f"{live_m1_boundary_srv['url']}/api/state", None))

    def _fetch(item: tuple[str, int | None]) -> tuple[int, int, int | None, bytes]:
        u, expected_len = item
        st, _, body = http_request(u)
        return st, len(body), expected_len, body

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_fetch, urls))

    for st, actual_len, expected_len, body in results:
        assert st == 200
        if expected_len is not None:
            assert actual_len == expected_len
        else:
            json.loads(body.decode("utf-8"))


# ---------------------------------------------------------------------------
# B. STL Auto-Discovery, Corrupt/Spoofed STLs, Staleness & UTF-8 (T2-B-01 .. T2-B-06)
# ---------------------------------------------------------------------------


def test_t2_b_01_3mf_ignored_by_discovery_and_check(
    live_m1_boundary_srv: dict[str, Any],
) -> None:
    truth = scan_workspace_stl_ground_truth()
    assert "base_housing.3mf" in truth["non_stls"]
    _, _, body = http_request(f"{live_m1_boundary_srv['url']}/api/cad/assets")
    names = [a["filename"] for a in json.loads(body.decode("utf-8"))["assets"]]
    assert "base_housing.3mf" not in names
    assert len(names) == truth["total_files"]
    assert run_sync_cli(["check"]).returncode == 0


def test_t2_b_02_binary_stl_with_spoofed_solid_header(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 required")
    tmp_stl = STL_DIR / "e2e_tmp_spoofed_solid.stl"
    with WorkspaceRestorer():
        tmp_stl.write_bytes(make_valid_binary_stl(b"solid spoofed_ascii_prefix_in_binary"))
        with start_dashboard_server() as srv:
            status, _, body = http_request(f"{srv['url']}/api/cad/assets")
            assert status == 200
            assets = {a["filename"]: a for a in json.loads(body.decode("utf-8"))["assets"]}
            assert tmp_stl.name in assets
            item = assets[tmp_stl.name]
            assert str(item["format"]).lower() == "binary"
            assert item["triangles"] == 12


def test_t2_b_03_empty_corrupt_stl_graceful_handling(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 required")
    tmp_stl = STL_DIR / "e2e_tmp_empty.stl"
    with WorkspaceRestorer():
        tmp_stl.write_bytes(b"")
        sync_res = run_sync_cli(["sync"])
        assert sync_res.returncode == 0
        with start_dashboard_server() as srv:
            status, _, body = http_request(f"{srv['url']}/api/state")
            assert status == 200
            state = json.loads(body.decode("utf-8"))
            match = next(a for a in state["stl_assets"] if a["filename"] == tmp_stl.name)
            assert match["triangles"] == 0


def test_t2_b_04_uncataloged_stl_detected_by_check(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 required")
    tmp_stl = STL_DIR / "e2e_tmp_uncataloged.stl"
    with WorkspaceRestorer():
        # Ensure baseline is synced first, then drop a new STL without syncing
        assert run_sync_cli(["sync"]).returncode == 0
        tmp_stl.write_bytes(make_valid_binary_stl())
        chk = run_sync_cli(["check"])
        assert chk.returncode != 0, "Expected check to fail when an uncataloged STL exists"
        with start_dashboard_server() as srv:
            st, _, body = http_request(f"{srv['url']}/api/state")
            assert st == 200
            assets = [a["filename"] for a in json.loads(body.decode("utf-8"))["stl_assets"]]
            assert tmp_stl.name in assets


def test_t2_b_05_scad_mtime_bump_flips_staleness(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 required")
    scad = SCAD_DIR / "base_turret.scad"
    with WorkspaceRestorer(watch_mtimes=[scad]):
        future_ns = time.time_ns() + 120_000_000_000
        os.utime(scad, ns=(future_ns, future_ns))
        with start_dashboard_server() as srv:
            st, _, body = http_request(f"{srv['url']}/api/state")
            assert st == 200
            state = json.loads(body.decode("utf-8"))
            turret = next(a for a in state["stl_assets"] if a["filename"] == "turret_hub.stl")
            assert turret["stale_vs_scad"] is True
            assert state["project"]["counts"]["stale_stls"] >= 1


def test_t2_b_06_hebrew_utf8_and_checkboxes_preserved(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 required")
    with WorkspaceRestorer():
        orig = PROJECT_STATUS_FILE.read_text(encoding="utf-8")
        assert any("\u0590" <= ch <= "\u05ff" for ch in orig)
        PROJECT_STATUS_FILE.write_text(
            orig + "\n- [ ] בדיקת תווים בעברית E2E\n",
            encoding="utf-8",
        )
        with start_dashboard_server() as srv:
            st, _, body = http_request(f"{srv['url']}/api/state")
            assert st == 200
            items_blob = json.dumps(
                json.loads(body.decode("utf-8"))["activity"]["checklist_summary"]["items"],
                ensure_ascii=False,
            )
            assert "בדיקת תווים בעברית E2E" in items_blob


# ---------------------------------------------------------------------------
# C. CLI Validation, Special Characters & Static Export Cleanup (T2-C-01 .. T2-C-07)
# ---------------------------------------------------------------------------


def test_t2_c_01_set_component_unknown_id_rejected(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 required")
    with WorkspaceRestorer():
        before = STATE_FILE.read_bytes()
        res = run_sync_cli(
            ["set-component", "--id", "unknown_xyz_999", "--status", "completed"]
        )
        assert res.returncode != 0
        assert STATE_FILE.read_bytes() == before


def test_t2_c_02_set_component_invalid_status_enum_rejected(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 required")
    comp_id = get_existing_component_id("base_housing")
    with WorkspaceRestorer():
        res = run_sync_cli(
            ["set-component", "--id", comp_id, "--status", "bogus_status"]
        )
        assert res.returncode != 0


def test_t2_c_03_set_component_out_of_range_progress_rejected(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 required")
    comp_id = get_existing_component_id("base_housing")
    with WorkspaceRestorer():
        for bad in ("150", "-10"):
            res = run_sync_cli(
                ["set-component", "--id", comp_id, "--progress", bad]
            )
            assert res.returncode != 0, f"Expected failure for --progress {bad}"


def test_t2_c_04_add_remove_component_validation(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 required")
    existing_id = get_existing_component_id("base_housing")
    with WorkspaceRestorer():
        # Missing required --name/--subsystem
        r1 = run_sync_cli(["add-component", "--id", "e2e_bad_1"])
        assert r1.returncode != 0
        # Duplicate existing id
        r2 = run_sync_cli(
            [
                "add-component",
                "--id",
                existing_id,
                "--name",
                "Dup",
                "--subsystem",
                "cad",
            ]
        )
        assert r2.returncode != 0
        # Remove unknown id
        r3 = run_sync_cli(["remove-component", "--id", "unknown_xyz_999"])
        assert r3.returncode != 0
        json.loads(STATE_FILE.read_text(encoding="utf-8"))


def test_t2_c_05_add_activity_missing_summary_and_unknown_subcommand(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 required")
    r1 = run_sync_cli(["add-activity", "--actor", "e2e"])
    assert r1.returncode != 0
    r2 = run_sync_cli(["frobnicate"])
    assert r2.returncode != 0


def test_t2_c_06_cli_special_chars_and_quotes_safe_json(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 required")
    comp_id = get_existing_component_id("kinematics")
    payload = 'Tolerance ±0.15mm; <script>alert(1)</script> & "quotes"'
    with WorkspaceRestorer():
        res = run_sync_cli(
            ["set-component", "--id", comp_id, "--notes", payload]
        )
        assert res.returncode == 0
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        comp = next(c for c in state["components"] if c["id"] == comp_id)
        assert comp["notes"] == payload


def test_t2_c_07_export_static_prunes_stale_stls_and_preserves_404_html(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    with WorkspaceRestorer():
        with tempfile.TemporaryDirectory(prefix="e2e_static_prune_") as tmp:
            out_dir = Path(tmp)
            stl_out = out_dir / "stl"
            stl_out.mkdir(parents=True)
            stale_stl = stl_out / "obsolete_stale_part.stl"
            keep_404 = out_dir / "404.html"
            stale_stl.write_bytes(b"stale")
            keep_404.write_text("<html>404</html>", encoding="utf-8")

            res = run_sync_cli(["export-static", "--out", str(out_dir)])
            assert res.returncode == 0, f"export-static failed: {res.stderr}"
            assert not stale_stl.exists(), "Stale .stl inside <out>/stl/ was not pruned"
            assert keep_404.exists() and keep_404.read_text(encoding="utf-8") == "<html>404</html>"


# ---------------------------------------------------------------------------
# D. UI XSS Safety, Empty Filter, Responsive & Rapid Sync (T2-D-01 .. T2-D-05)
# ---------------------------------------------------------------------------


def test_t2_d_01_ui_xss_payload_escaped_and_unicode_preserved(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    comp_id = get_existing_component_id("kinematics")
    xss_notes = '<img src=x onerror="window.__xss=1"> ±0.15mm שלום'
    with WorkspaceRestorer():
        assert (
            run_sync_cli(
                ["set-component", "--id", comp_id, "--notes", xss_notes]
            ).returncode
            == 0
        )
        with start_dashboard_server() as srv:
            res = run_browser_scenario(srv["url"], "inspect_state")
    assert_clean_browser_diagnostics(res["diagnostics"])
    assert res["xssGlobal"] is None
    assert "שלום" in res["bodyText"]


def test_t2_d_02_ui_empty_search_filter_clean_state(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    with WorkspaceRestorer():
        with start_dashboard_server() as srv:
            res = run_browser_scenario(srv["url"], "filter_and_sync")
    assert_clean_browser_diagnostics(res["diagnostics"])
    assert res["afterEmpty"]["count"] == 0
    assert res["afterClear"]["count"] >= res["beforeFilter"]["count"]


def test_t2_d_03_responsive_mobile_and_desktop_viewports(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    with WorkspaceRestorer():
        with start_dashboard_server() as srv:
            res = run_browser_scenario(srv["url"], "filter_and_sync")
    assert_clean_browser_diagnostics(res["diagnostics"])
    assert res["mobilePixels"]["clientWidth"] > 0
    assert res["mobilePixels"]["clientHeight"] > 0
    assert res["mobilePixels"]["nonBgPixels"] > 50
    assert res["desktopPixels"]["clientWidth"] >= 200
    assert res["desktopPixels"]["nonBgPixels"] > 100


def test_t2_d_04_cdp_zero_error_gate_across_interactions(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    with WorkspaceRestorer():
        with start_dashboard_server() as srv:
            res = run_browser_scenario(srv["url"], "per_component_links")
    assert_clean_browser_diagnostics(res["diagnostics"])


def test_t2_d_05_rapid_double_sync_clicks_safe(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    with WorkspaceRestorer():
        with start_dashboard_server() as srv:
            res = run_browser_scenario(srv["url"], "filter_and_sync")
    assert_clean_browser_diagnostics(res["diagnostics"])
    post_syncs = [
        c for c in res["rapidSyncCalls"] if c["method"] == "POST" and "/api/sync" in c["url"]
    ]
    assert len(post_syncs) >= 1
    assert all(c["status"] == 200 for c in post_syncs)


# ---------------------------------------------------------------------------
# E. 3D Viewer Edge Cases: Invalid Deep-Links, Rapid Switch, Slider Extremes (T2-E-01 .. T2-E-06)
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def live_m2_hash_edges(request: pytest.FixtureRequest):
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    with start_dashboard_server() as srv:
        yield run_browser_scenario(srv["url"], "hash_deeplink")


def test_t2_e_01_invalid_deeplink_graceful_error_and_recovery(
    live_m2_hash_edges: dict[str, Any],
) -> None:
    missing = live_m2_hash_edges["missingPart"]
    assert not missing["diagnostics"]["exceptions"]
    has_err = bool(missing["viewerDebug"].get("lastError")) or (
        "error" in missing["bodyText"].lower()
        or "not found" in missing["bodyText"].lower()
        or "failed" in missing["bodyText"].lower()
    )
    assert has_err, "Expected visible or viewerDebug.lastError for nonexistent STL"
    rec = live_m2_hash_edges["recovery"]
    assert_clean_browser_diagnostics(rec["diagnostics"])
    assert rec["viewerDebug"]["loadedParts"] == ["turret_hub.stl"]
    assert not rec["viewerDebug"].get("lastError")
    assert rec["pixels"]["nonBgPixels"] > 100


def test_t2_e_02_traversal_deeplink_blocked_no_crash(
    live_m2_hash_edges: dict[str, Any],
) -> None:
    trav = live_m2_hash_edges["traversalPart"]
    assert not trav["diagnostics"]["exceptions"]
    for ne in trav["diagnostics"]["networkErrors"]:
        assert ne["status"] in (403, 404)


def test_t2_e_03_rapid_switch_ascii_binary_combined_consistent(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    with start_dashboard_server() as srv:
        res = run_browser_scenario(srv["url"], "rapid_switch")
    assert_clean_browser_diagnostics(res["diagnostics"])
    assert len(res["viewerDebug"]["loadedParts"]) >= 6
    assert res["viewerDebug"]["totalTriangles"] >= 10000
    assert res["pixels"]["nonBgPixels"] > 100


def test_t2_e_04_joint_slider_min_max_extremes(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    with start_dashboard_server() as srv:
        res = run_browser_scenario(srv["url"], "assembly_interactions")
    assert_clean_browser_diagnostics(res["diagnostics"])
    sl = res["sliders"]
    assert sl["count"] >= 6
    assert sl["extremeMaxRender"] > sl["extremeMinRender"]
    assert sl["extremeMinNonBg"] > 100
    assert sl["extremeMaxNonBg"] > 100


def test_t2_e_05_small_vs_large_stl_autofit_visible(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    with start_dashboard_server() as srv:
        small = run_browser_scenario(
            srv["url"], "inspect_state", ["--part", "gripper_finger_left.stl"]
        )
        large = run_browser_scenario(
            srv["url"], "inspect_state", ["--part", "base_assembly_preview.stl"]
        )
    assert_clean_browser_diagnostics(small["diagnostics"])
    assert_clean_browser_diagnostics(large["diagnostics"])
    assert small["pixels"]["nonBgRatio"] > 0.005
    assert large["pixels"]["nonBgRatio"] > 0.005


def test_t2_e_06_deeplink_trailing_encoded_whitespace_no_exception(
    live_m2_hash_edges: dict[str, Any],
) -> None:
    ts = live_m2_hash_edges["trailingSpace"]
    assert not ts["diagnostics"]["exceptions"]
