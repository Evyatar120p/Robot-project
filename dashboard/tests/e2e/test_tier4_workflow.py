"""Tier 4: Real-world end-to-end developer, designer, engineer, and CI workflows."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from .conftest import (
    M1_ARTIFACTS,
    M2_ARTIFACTS,
    M3_ARTIFACTS,
    REPO_ROOT,
    STL_DIR,
    WorkspaceRestorer,
    assert_clean_browser_diagnostics,
    clean_env,
    get_existing_component_id,
    get_git_status_snapshot,
    http_request,
    make_valid_binary_stl,
    require_live_or_skip,
    run_browser_scenario,
    run_git,
    run_sync_cli,
    scan_workspace_stl_ground_truth,
    start_dashboard_server,
)


def test_t4_01_developer_onboarding_and_initial_health_verification(
    request: pytest.FixtureRequest,
) -> None:
    """T4-01: Start server -> Chrome health -> real data -> 3D arm -> sync check."""
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    branch = run_git(["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    with start_dashboard_server() as srv:
        ov = run_browser_scenario(srv["url"], "initial_overview")
        assert_clean_browser_diagnostics(ov["diagnostics"])
        assert not ov.get("externalRefs")
        ds = ov["dashboardState"]
        assert len(ds["subsystems"]) >= 5
        assert branch in ov["bodyText"]
        for tok in ("base_housing", "mg996r", "pca9685", "nodemcu", "kinematics"):
            assert tok in ov["bodyText"].lower()
        assert len(ov["viewerDebug"]["loadedParts"]) >= 6
        assert ov["viewerDebug"]["totalTriangles"] >= 10000
        assert ov["pixels"]["nonBgRatio"] > 0.01
        assert ov["pixels"]["uniqueLuminance"] > 5

    assert run_sync_cli(["check"]).returncode == 0


def test_t4_02_cad_designer_exports_new_stl_and_inspects_3d(
    request: pytest.FixtureRequest,
) -> None:
    """T4-02: Drop new STL -> sync + check -> UI Sync -> inspect #view=stl -> clean restore."""
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    tmp_stl = STL_DIR / "e2e_tmp_wrist_mount.stl"
    with WorkspaceRestorer() as restorer:
        tmp_stl.write_bytes(make_valid_binary_stl(b"E2E Wrist Mount"))
        assert run_sync_cli(["sync"]).returncode == 0
        assert run_sync_cli(["check"]).returncode == 0

        with start_dashboard_server() as srv:
            st, _, assets_raw = http_request(f"{srv['url']}/api/cad/assets")
            assert st == 200
            assets = json.loads(assets_raw.decode("utf-8"))["assets"]
            assert any(a["filename"] == "e2e_tmp_wrist_mount.stl" for a in assets)

            ui = run_browser_scenario(
                srv["url"],
                "inspect_state",
                ["--part", "e2e_tmp_wrist_mount.stl"],
            )
            assert_clean_browser_diagnostics(ui["diagnostics"])
            assert ui["viewerDebug"]["loadedParts"] == ["e2e_tmp_wrist_mount.stl"]
            assert ui["viewerDebug"]["totalTriangles"] == 12
            assert ui["pixels"]["nonBgPixels"] > 50

    assert not tmp_stl.exists()
    assert get_git_status_snapshot() == restorer.baseline_git_status


def test_t4_03_engineer_completes_milestone_task_and_logs_progress(
    request: pytest.FixtureRequest,
) -> None:
    """T4-03: CLI set-component + add-activity -> live UI update -> clean restore."""
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    comp_id = get_existing_component_id("kinematics")
    summary = "T4-03 IK solver tolerance verified"
    with WorkspaceRestorer() as restorer:
        assert (
            run_sync_cli(
                [
                    "set-component",
                    "--id",
                    comp_id,
                    "--status",
                    "completed",
                    "--progress",
                    "100",
                    "--notes",
                    "Verified 7/7 pytest cases",
                ]
            ).returncode
            == 0
        )
        assert (
            run_sync_cli(
                [
                    "add-activity",
                    "--actor",
                    "e2e_engineer",
                    "--summary",
                    summary,
                    "--component",
                    comp_id,
                ]
            ).returncode
            == 0
        )
        with start_dashboard_server() as srv:
            ui = run_browser_scenario(srv["url"], "inspect_state")
            assert_clean_browser_diagnostics(ui["diagnostics"])
            assert summary in ui["bodyText"]
            comp = next(
                c for c in ui["dashboardState"]["components"] if c["id"] == comp_id
            )
            assert comp["status"] == "completed"
            assert int(comp["progress_pct"]) == 100

    assert get_git_status_snapshot() == restorer.baseline_git_status


def test_t4_04_full_interactive_3d_assembly_and_ascii_binary_audit(
    request: pytest.FixtureRequest,
) -> None:
    """T4-04: Combined assembly + sliders/toggles/orbit + ASCII & Binary links + return."""
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    truth = scan_workspace_stl_ground_truth()["stls"]
    with start_dashboard_server() as srv:
        inter = run_browser_scenario(srv["url"], "assembly_interactions")
        assert_clean_browser_diagnostics(inter["diagnostics"])
        assert len(inter["before"]["viewerDebug"]["loadedParts"]) >= 6
        assert inter["sliders"]["diffPixels"] > 30
        assert inter["orbit"]["diffPixels"] > 30
        assert inter["reset"]["clicked"] is True

        links = run_browser_scenario(srv["url"], "per_component_links")
        assert_clean_browser_diagnostics(links["diagnostics"])
        for part in (
            "base_housing.stl",
            "bearing_spacer.stl",
            "turret_hub.stl",
            "shoulder_link.stl",
            "elbow_link.stl",
            "gripper_finger_left.stl",
        ):
            p = links["parts"][part]
            assert p["clicked"] is True
            assert p["viewerDebug"]["totalTriangles"] == truth[part]["triangles"]
            assert p["pixels"]["nonBgPixels"] > 100
        ret = links["returnedToCombined"]
        assert ret["clicked"] is True
        assert len(ret["viewerDebug"]["loadedParts"]) >= 6


def test_t4_05_ci_precommit_integrity_docs_and_static_export_gate(
    request: pytest.FixtureRequest,
) -> None:
    """T4-05: Docs + Firebase workflow YAML + sync/check/export-static + kinematics tests."""
    require_live_or_skip(
        request.config,
        M1_ARTIFACTS + M2_ARTIFACTS + M3_ARTIFACTS,
        "M1 + M2 + M3 deliverables required",
    )
    for doc_rel in (
        "dashboard/WORKFLOW.md",
        "docs/SETUP_AND_WORKFLOW.md",
        "README.md",
        ".github/workflows/deploy-dashboard.yml",
    ):
        p = REPO_ROOT / doc_rel
        assert p.exists(), f"Missing documented workflow file: {doc_rel}"
        text = p.read_text(encoding="utf-8")
        assert "export-static" in text, f"{doc_rel} must reference export-static"

    deploy_yml = (REPO_ROOT / ".github/workflows/deploy-dashboard.yml").read_text(
        encoding="utf-8"
    )
    assert "robot-arm-5dof" in deploy_yml
    assert "public" in deploy_yml

    with WorkspaceRestorer() as restorer:
        assert run_sync_cli(["sync"]).returncode == 0
        assert run_sync_cli(["check"]).returncode == 0
        with tempfile.TemporaryDirectory(prefix="e2e_t4_static_") as tmp:
            assert (
                run_sync_cli(["export-static", "--out", str(Path(tmp))]).returncode == 0
            )

        kin_res = subprocess.run(
            [sys.executable, "-m", "pytest", "software/test_kinematics.py", "-v"],
            cwd=str(REPO_ROOT),
            env=clean_env(),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert kin_res.returncode == 0, f"Kinematics tests failed:\n{kin_res.stdout}\n{kin_res.stderr}"

    assert get_git_status_snapshot() == restorer.baseline_git_status
