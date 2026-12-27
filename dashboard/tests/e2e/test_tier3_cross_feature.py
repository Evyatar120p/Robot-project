"""Tier 3: Pairwise cross-feature integration checks with strict clean restore."""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

import pytest

from .conftest import (
    M1_ARTIFACTS,
    M2_ARTIFACTS,
    PROJECT_STATUS_FILE,
    SCAD_DIR,
    STL_DIR,
    WorkspaceRestorer,
    assert_clean_browser_diagnostics,
    get_git_status_snapshot,
    http_request,
    make_valid_binary_stl,
    require_live_or_skip,
    run_browser_scenario,
    run_sync_cli,
    scan_workspace_stl_ground_truth,
    start_dashboard_server,
    start_static_file_server,
)


def test_t3_01_cli_mutation_api_sync_and_ui_reflection(
    request: pytest.FixtureRequest,
) -> None:
    """F7 (CLI) + F3 (POST /api/sync & /api/state) + F4 (UI DOM)."""
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    with WorkspaceRestorer() as restorer:
        assert (
            run_sync_cli(
                [
                    "add-component",
                    "--id",
                    "e2e_tmp_sensor",
                    "--name",
                    "E2E Limit Switch",
                    "--subsystem",
                    "electronics",
                    "--status",
                    "pending",
                ]
            ).returncode
            == 0
        )
        assert (
            run_sync_cli(
                [
                    "set-component",
                    "--id",
                    "e2e_tmp_sensor",
                    "--status",
                    "completed",
                    "--progress",
                    "100",
                ]
            ).returncode
            == 0
        )
        with start_dashboard_server() as srv:
            st, _, sync_body = http_request(
                f"{srv['url']}/api/sync",
                method="POST",
                data=b"{}",
                headers={"Content-Type": "application/json"},
            )
            assert st == 200
            state = json.loads(sync_body.decode("utf-8"))
            comp = next(c for c in state["components"] if c["id"] == "e2e_tmp_sensor")
            assert comp["status"] == "completed" and int(comp["progress_pct"]) == 100

            ui = run_browser_scenario(srv["url"], "inspect_state")
            assert_clean_browser_diagnostics(ui["diagnostics"])
            assert "E2E Limit Switch" in ui["bodyText"]

        assert run_sync_cli(["remove-component", "--id", "e2e_tmp_sensor"]).returncode == 0

    assert get_git_status_snapshot() == restorer.baseline_git_status


def test_t3_02_temp_stl_discovery_serve_and_3d_inspector(
    request: pytest.FixtureRequest,
) -> None:
    """F2 (STL Auto-Discovery) + F3 (/api/cad/assets, /stl/*) + F6 (3D Inspector)."""
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    truth = scan_workspace_stl_ground_truth()
    tmp_stl = STL_DIR / "e2e_tmp_cube.stl"

    with WorkspaceRestorer() as restorer:
        tmp_stl.write_bytes(make_valid_binary_stl())
        with start_dashboard_server() as srv:
            st, _, sync_body = http_request(
                f"{srv['url']}/api/sync",
                method="POST",
                data=b"{}",
                headers={"Content-Type": "application/json"},
            )
            assert st == 200
            st_assets, _, assets_body = http_request(f"{srv['url']}/api/cad/assets")
            assert st_assets == 200
            assets = json.loads(assets_body.decode("utf-8"))["assets"]
            assert len(assets) == truth["total_files"] + 1
            cube = next(a for a in assets if a["filename"] == "e2e_tmp_cube.stl")
            assert cube["triangles"] == 12

            st_stl, _, stl_bytes = http_request(f"{srv['url']}/stl/e2e_tmp_cube.stl")
            assert st_stl == 200 and len(stl_bytes) == 84 + 50 * 12

            ui = run_browser_scenario(
                srv["url"],
                "inspect_state",
                ["--part", "e2e_tmp_cube.stl"],
            )
            assert_clean_browser_diagnostics(ui["diagnostics"])
            assert ui["viewerDebug"]["loadedParts"] == ["e2e_tmp_cube.stl"]
            assert ui["viewerDebug"]["totalTriangles"] == 12
            assert ui["pixels"]["nonBgPixels"] > 50

    assert not tmp_stl.exists()
    assert get_git_status_snapshot() == restorer.baseline_git_status


def test_t3_03_add_activity_reflected_in_api_and_ui_feed(
    request: pytest.FixtureRequest,
) -> None:
    """F7 (add-activity) + F1 (State) + F4 (UI Activity Feed)."""
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    summary = "Bench PSU 5.0V verified E2E"
    with WorkspaceRestorer() as restorer:
        assert (
            run_sync_cli(
                ["add-activity", "--actor", "e2e-verifier", "--summary", summary]
            ).returncode
            == 0
        )
        with start_dashboard_server() as srv:
            _, _, body = http_request(f"{srv['url']}/api/state")
            state = json.loads(body.decode("utf-8"))
            assert summary in json.dumps(state["activity"]["activity_log"])
            ui = run_browser_scenario(srv["url"], "inspect_state")
            assert_clean_browser_diagnostics(ui["diagnostics"])
            assert summary in ui["bodyText"]

    assert get_git_status_snapshot() == restorer.baseline_git_status


def test_t3_04_project_status_checkbox_edit_reflected_in_api_and_ui(
    request: pytest.FixtureRequest,
) -> None:
    """F2 (PROJECT_STATUS.md parse) + F3 (/api/state) + F4 (UI Checklist)."""
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    with WorkspaceRestorer() as restorer:
        with start_dashboard_server() as srv:
            _, _, base_body = http_request(f"{srv['url']}/api/state")
            base_done = json.loads(base_body.decode("utf-8"))["activity"]["checklist_summary"]["done"]

            orig_text = PROJECT_STATUS_FILE.read_text(encoding="utf-8")
            assert "- [ ] " in orig_text
            PROJECT_STATUS_FILE.write_text(
                orig_text.replace("- [ ] ", "- [x] ", 1),
                encoding="utf-8",
            )

            _, _, next_body = http_request(f"{srv['url']}/api/state")
            next_done = json.loads(next_body.decode("utf-8"))["activity"]["checklist_summary"]["done"]
            assert next_done == base_done + 1

            ui = run_browser_scenario(srv["url"], "inspect_state")
            assert_clean_browser_diagnostics(ui["diagnostics"])
            assert str(next_done) in ui["bodyText"]

    assert get_git_status_snapshot() == restorer.baseline_git_status


def test_t3_05_filter_then_component_link_then_combined_return(
    request: pytest.FixtureRequest,
) -> None:
    """F4 (Search/Filter) + F6 (Component 3D Link) + F5 (Assembly Switch)."""
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    truth = scan_workspace_stl_ground_truth()["stls"]
    with start_dashboard_server() as srv:
        filtered = run_browser_scenario(
            srv["url"],
            "inspect_state",
            ["--search", "elbow", "--part", "elbow_link.stl"],
        )
        assert_clean_browser_diagnostics(filtered["diagnostics"])
        assert filtered["viewerDebug"]["loadedParts"] == ["elbow_link.stl"]
        assert filtered["viewerDebug"]["totalTriangles"] == truth["elbow_link.stl"]["triangles"]
        assert filtered["pixels"]["nonBgPixels"] > 100

        combined = run_browser_scenario(srv["url"], "rapid_switch")
        assert_clean_browser_diagnostics(combined["diagnostics"])
        assert len(combined["viewerDebug"]["loadedParts"]) >= 6


def test_t3_06_scad_staleness_propagates_to_assets_and_ui_badge(
    request: pytest.FixtureRequest,
) -> None:
    """F2 (SCAD Staleness) + F3 (/api/cad/assets) + F6 (Inspector Badge)."""
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    scad = SCAD_DIR / "base_turret.scad"
    with WorkspaceRestorer(watch_mtimes=[scad]) as restorer:
        future_ns = time.time_ns() + 120_000_000_000
        os.utime(scad, ns=(future_ns, future_ns))
        with start_dashboard_server() as srv:
            st, _, sync_body = http_request(
                f"{srv['url']}/api/sync",
                method="POST",
                data=b"{}",
                headers={"Content-Type": "application/json"},
            )
            assert st == 200
            assets = json.loads(sync_body.decode("utf-8"))["stl_assets"]
            turret = next(a for a in assets if a["filename"] == "turret_hub.stl")
            assert turret["stale_vs_scad"] is True

            ui = run_browser_scenario(
                srv["url"],
                "inspect_state",
                ["--part", "turret_hub.stl"],
            )
            assert_clean_browser_diagnostics(ui["diagnostics"])
            assert "stale" in ui["bodyText"].lower()

    assert get_git_status_snapshot() == restorer.baseline_git_status


def test_t3_07_static_bundle_headless_chrome_zero_api_backend(
    request: pytest.FixtureRequest,
) -> None:
    """F7 (export-static) + F4/F5/F6 (Static-mode UI & WebGL2 with zero /api/* backend)."""
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    with WorkspaceRestorer() as restorer:
        with tempfile.TemporaryDirectory(prefix="e2e_static_serve_") as tmp:
            out_dir = Path(tmp)
            res = run_sync_cli(["export-static", "--out", str(out_dir)])
            assert res.returncode == 0, f"export-static failed: {res.stderr}"

            with start_static_file_server(out_dir) as static_url:
                ov = run_browser_scenario(static_url, "initial_overview")
                assert_clean_browser_diagnostics(ov["diagnostics"])
                assert not ov.get("externalRefs")
                assert ov["dashboardState"] is not None
                assert len(ov["dashboardState"]["components"]) > 0
                assert "base_housing" in ov["bodyText"].lower()
                assert len(ov["viewerDebug"]["loadedParts"]) >= 6
                assert ov["viewerDebug"]["totalTriangles"] >= 10000
                assert ov["pixels"]["nonBgPixels"] > 100

                links = run_browser_scenario(static_url, "per_component_links")
                assert_clean_browser_diagnostics(links["diagnostics"])
                assert links["parts"]["base_housing.stl"]["pixels"]["nonBgPixels"] > 100
                assert links["parts"]["turret_hub.stl"]["pixels"]["nonBgPixels"] > 100

    assert get_git_status_snapshot() == restorer.baseline_git_status
