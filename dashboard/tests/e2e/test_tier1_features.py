"""Tier 1: Opaque-box feature coverage across F1–F7."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    M1_ARTIFACTS,
    M2_ARTIFACTS,
    M3_ARTIFACTS,
    REPO_ROOT,
    STATE_FILE,
    STL_DIR,
    WorkspaceRestorer,
    assert_clean_browser_diagnostics,
    get_existing_component_id,
    http_request,
    require_live_or_skip,
    run_browser_scenario,
    run_git,
    run_sync_cli,
    scan_workspace_stl_ground_truth,
    start_dashboard_server,
)


@pytest.fixture(scope="module")
def live_m1_read_server(request: pytest.FixtureRequest):
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 backend deliverables required")
    with start_dashboard_server() as srv:
        yield srv


@pytest.fixture(scope="module")
def live_m2_overview_bundle(request: pytest.FixtureRequest):
    require_live_or_skip(
        request.config,
        M1_ARTIFACTS + M2_ARTIFACTS,
        "M1 + M2 deliverables required for UI/WebGL2 checks",
    )
    with start_dashboard_server() as srv:
        _, _, raw_state = http_request(f"{srv['url']}/api/state")
        _, _, raw_assets = http_request(f"{srv['url']}/api/cad/assets")
        overview = run_browser_scenario(srv["url"], "initial_overview")
        yield {
            "srv": srv,
            "api_state": json.loads(raw_state.decode("utf-8")),
            "api_assets": json.loads(raw_assets.decode("utf-8")),
            "overview": overview,
        }


@pytest.fixture(scope="module")
def live_m2_assembly_interactions(request: pytest.FixtureRequest):
    require_live_or_skip(
        request.config,
        M1_ARTIFACTS + M2_ARTIFACTS,
        "M1 + M2 deliverables required for 3D assembly interactions",
    )
    with start_dashboard_server() as srv:
        res = run_browser_scenario(srv["url"], "assembly_interactions")
        yield res


@pytest.fixture(scope="module")
def live_m2_component_links(request: pytest.FixtureRequest):
    require_live_or_skip(
        request.config,
        M1_ARTIFACTS + M2_ARTIFACTS,
        "M1 + M2 deliverables required for per-component STL links",
    )
    with start_dashboard_server() as srv:
        _, _, raw_assets = http_request(f"{srv['url']}/api/cad/assets")
        res = run_browser_scenario(srv["url"], "per_component_links")
        yield {
            "assets": json.loads(raw_assets.decode("utf-8")),
            "browser": res,
        }


# ---------------------------------------------------------------------------
# F1: Canonical State Registry (T1-F1-01 .. T1-F1-06)
# ---------------------------------------------------------------------------


def test_t1_f1_01_five_subsystems_coverage(live_m1_read_server: dict[str, Any]) -> None:
    status, _, body = http_request(f"{live_m1_read_server['url']}/api/state")
    assert status == 200
    state = json.loads(body.decode("utf-8"))
    subsystems = state["subsystems"]
    assert isinstance(subsystems, list) and len(subsystems) >= 5
    names_joined = " ".join(
        f"{s.get('id', '')} {s.get('name', '')}".lower() for s in subsystems
    )
    for keyword in ("cad", "electron", "firm", "soft", "doc"):
        assert keyword in names_joined, f"Missing subsystem matching '{keyword}' in {names_joined}"
    for s in subsystems:
        assert s.get("id")
        assert s.get("name")
        assert 0 <= float(s["progress_pct"]) <= 100
        assert int(s["component_count"]) >= 1


def test_t1_f1_02_project_summary_schema_and_consistency(
    live_m1_read_server: dict[str, Any],
) -> None:
    status, _, body = http_request(f"{live_m1_read_server['url']}/api/state")
    assert status == 200
    state = json.loads(body.decode("utf-8"))
    proj = state["project"]
    assert proj.get("name")
    assert proj.get("description")
    assert 0 <= float(proj["overall_progress_pct"]) <= 100
    counts = proj["counts"]
    truth = scan_workspace_stl_ground_truth()
    assert counts["total_components"] == len(state["components"]) > 0
    assert (
        counts["completed"] + counts["in_progress"] + counts["pending"]
        <= counts["total_components"]
    )
    assert counts["total_stls"] == truth["total_files"]
    assert isinstance(counts["stale_stls"], int) and counts["stale_stls"] >= 0


def test_t1_f1_03_real_workspace_components_zero_placeholders(
    live_m1_read_server: dict[str, Any],
) -> None:
    _, _, body = http_request(f"{live_m1_read_server['url']}/api/state")
    state = json.loads(body.decode("utf-8"))
    comps = state["components"]
    blob = json.dumps(comps, ensure_ascii=False).lower()
    for expected in (
        "base_housing",
        "bearing_spacer",
        "turret_hub",
        "shoulder_link",
        "elbow_link",
        "electronics_tray",
        "mg996r",
        "pca9685",
        "nodemcu",
        "6806-2rs",
        "servo_center",
        "kinematics",
    ):
        assert expected in blob, f"Expected real component/BOM token '{expected}' missing"
    id_name_blob = " ".join(
        f"{c.get('id', '')} {c.get('name', '')}".lower() for c in comps
    )
    for banned in ("placeholder", "lorem ipsum", "example_component", "todo_component"):
        assert banned not in id_name_blob, f"Placeholder token '{banned}' found in component id/name"


def test_t1_f1_04_component_entry_contract(live_m1_read_server: dict[str, Any]) -> None:
    _, _, body = http_request(f"{live_m1_read_server['url']}/api/state")
    state = json.loads(body.decode("utf-8"))
    required_keys = {
        "id",
        "name",
        "subsystem",
        "status",
        "stage",
        "progress_pct",
        "owner",
        "qty",
        "stl_file",
        "stl_url",
        "scad_source",
        "slicer_preset",
        "notes",
        "updated_at",
    }
    seen_ids: set[str] = set()
    for comp in state["components"]:
        missing = required_keys - set(comp.keys())
        assert not missing, f"Component {comp.get('id')} missing keys: {missing}"
        cid = comp["id"]
        assert cid and cid not in seen_ids
        seen_ids.add(cid)
        assert comp["status"] in {"pending", "in_progress", "completed", "blocked"}
        assert 0 <= float(comp["progress_pct"]) <= 100
        if comp["stl_file"]:
            stl = comp["stl_file"]
            assert comp["stl_url"] in {f"stl/{stl}", f"/stl/{stl}"}


def test_t1_f1_05_activity_and_git_snapshot(live_m1_read_server: dict[str, Any]) -> None:
    _, _, body = http_request(f"{live_m1_read_server['url']}/api/state")
    act = json.loads(body.decode("utf-8"))["activity"]
    assert isinstance(act.get("git_branch"), str) and act["git_branch"]
    assert isinstance(act.get("dirty_files"), list)
    assert isinstance(act.get("recent_commits"), list) and len(act["recent_commits"]) >= 3
    assert isinstance(act.get("activity_log"), list)
    chk = act.get("checklist_summary")
    assert isinstance(chk, dict)
    assert 0 <= chk["done"] <= chk["total"]
    assert len(chk["items"]) == chk["total"]
    assert isinstance(act.get("kinematics_tests"), dict)


def test_t1_f1_06_workflow_contract_metadata(live_m1_read_server: dict[str, Any]) -> None:
    _, _, body = http_request(f"{live_m1_read_server['url']}/api/state")
    wf = json.loads(body.decode("utf-8"))["workflow"]
    for key in ("state_file", "sync_command", "static_export_command", "owner_rule"):
        assert isinstance(wf.get(key), str) and wf[key].strip(), f"workflow.{key} missing/empty"


# ---------------------------------------------------------------------------
# F2: Workspace & STL Auto-Discovery Engine (T1-F2-01 .. T1-F2-06)
# ---------------------------------------------------------------------------


def test_t1_f2_01_all_stls_discovered_3mf_excluded(
    live_m1_read_server: dict[str, Any],
) -> None:
    truth = scan_workspace_stl_ground_truth()
    _, _, body = http_request(f"{live_m1_read_server['url']}/api/cad/assets")
    payload = json.loads(body.decode("utf-8"))
    assets = payload["assets"]
    filenames = [a["filename"] for a in assets]
    assert len(filenames) == truth["total_files"]
    assert set(filenames) == set(truth["stls"].keys())
    for non_stl in truth["non_stls"]:
        assert non_stl not in filenames


def test_t1_f2_02_ascii_stl_parsing_accuracy(
    live_m1_read_server: dict[str, Any],
) -> None:
    truth = scan_workspace_stl_ground_truth()
    _, _, body = http_request(f"{live_m1_read_server['url']}/api/cad/assets")
    by_name = {a["filename"]: a for a in json.loads(body.decode("utf-8"))["assets"]}
    for fname, info in truth["stls"].items():
        if info["format"] == "ascii":
            asset = by_name[fname]
            assert str(asset["format"]).lower() == "ascii"
            assert asset["triangles"] == info["triangles"]
            assert asset["bytes"] == info["bytes"]


def test_t1_f2_03_binary_stl_parsing_and_totals(
    live_m1_read_server: dict[str, Any],
) -> None:
    truth = scan_workspace_stl_ground_truth()
    _, _, body = http_request(f"{live_m1_read_server['url']}/api/cad/assets")
    payload = json.loads(body.decode("utf-8"))
    by_name = {a["filename"]: a for a in payload["assets"]}
    for fname, info in truth["stls"].items():
        if info["format"] == "binary":
            asset = by_name[fname]
            assert str(asset["format"]).lower() == "binary"
            assert asset["triangles"] == info["triangles"]
            assert asset["bytes"] == info["bytes"]
    assert payload["total_triangles"] == truth["total_triangles"]
    assert payload["total_bytes"] == truth["total_bytes"]


def test_t1_f2_04_bounding_box_geometry_validity(
    live_m1_read_server: dict[str, Any],
) -> None:
    _, _, body = http_request(f"{live_m1_read_server['url']}/api/cad/assets")
    for asset in json.loads(body.decode("utf-8"))["assets"]:
        bbox = asset["bbox"]
        for key in ("min", "max", "dims", "center"):
            assert len(bbox[key]) == 3
        positive_axes = sum(1 for i in range(3) if bbox["max"][i] > bbox["min"][i])
        assert positive_axes >= 2
        for i in range(3):
            assert bbox["max"][i] >= bbox["min"][i]
            assert abs((bbox["max"][i] - bbox["min"][i]) - bbox["dims"][i]) < 1e-2


def test_t1_f2_05_scad_linkage_staleness_and_checklist_parse(
    live_m1_read_server: dict[str, Any],
) -> None:
    _, _, body = http_request(f"{live_m1_read_server['url']}/api/state")
    state = json.loads(body.decode("utf-8"))
    for asset in state["stl_assets"]:
        for key in ("scad_source", "part_id", "stale_vs_scad", "role", "assembly_transform", "mtime_utc"):
            assert key in asset, f"Asset {asset['filename']} missing {key}"
        assert isinstance(asset["stale_vs_scad"], bool)
        assert asset["url"] in {f"stl/{asset['filename']}", f"/stl/{asset['filename']}"}
    chk = state["activity"]["checklist_summary"]
    assert chk["total"] >= 10
    assert 0 <= chk["done"] <= chk["total"]
    assert len(chk["items"]) == chk["total"]


def test_t1_f2_06_git_log_and_dirty_file_ground_truth(
    live_m1_read_server: dict[str, Any],
) -> None:
    branch = run_git(["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    head_short = run_git(["rev-parse", "--short", "HEAD"]).stdout.strip()
    _, _, body = http_request(f"{live_m1_read_server['url']}/api/state")
    act = json.loads(body.decode("utf-8"))["activity"]
    assert act["git_branch"] == branch
    commits_blob = json.dumps(act["recent_commits"])
    assert head_short in commits_blob
    assert isinstance(act["dirty_files"], list)


# ---------------------------------------------------------------------------
# F3: Local HTTP Server & JSON/STL APIs (T1-F3-01 .. T1-F3-06)
# ---------------------------------------------------------------------------


def test_t1_f3_01_ephemeral_port_ready_line(
    live_m1_read_server: dict[str, Any],
) -> None:
    ready = live_m1_read_server["ready"]
    assert ready["status"] == "ready"
    assert 1024 <= int(ready["port"]) <= 65535
    assert ready["url"].startswith(f"http://127.0.0.1:{ready['port']}")


def test_t1_f3_02_root_html_and_zero_external_cdns(
    request: pytest.FixtureRequest,
    live_m1_read_server: dict[str, Any],
) -> None:
    status, headers, body = http_request(f"{live_m1_read_server['url']}/")
    assert status == 200
    assert headers.get("content-type", "").startswith("text/html")
    html = body.decode("utf-8", errors="replace")
    ext_refs = re.findall(
        r'(?:src|href)=["\'](https?://(?!(?:127\.0\.0\.1|localhost))[^"\']+)["\']',
        html,
        flags=re.IGNORECASE,
    )
    assert not ext_refs, f"External CDN/script/link references found: {ext_refs}"
    require_live_or_skip(request.config, M2_ARTIFACTS, "M2 index.html required for #stl-canvas")
    assert 'id="stl-canvas"' in html or "id='stl-canvas'" in html


def test_t1_f3_03_static_assets_and_relative_aliases_no_store(
    request: pytest.FixtureRequest,
    live_m1_read_server: dict[str, Any],
) -> None:
    require_live_or_skip(request.config, M2_ARTIFACTS, "M2 static assets required")
    for asset in ("styles.css", "app.js", "webgl_stl_viewer.js"):
        for route in (f"/{asset}", f"/static/{asset}"):
            status, headers, body = http_request(f"{live_m1_read_server['url']}{route}")
            assert status == 200, f"GET {route} returned {status}"
            assert len(body) > 0, f"GET {route} returned empty body"
            assert "no-store" in headers.get("cache-control", "").lower(), (
                f"GET {route} missing Cache-Control: no-store"
            )


def test_t1_f3_04_stl_streaming_exact_bytes(
    live_m1_read_server: dict[str, Any],
) -> None:
    truth = scan_workspace_stl_ground_truth()
    for fname in truth["stls"]:
        status, headers, body = http_request(f"{live_m1_read_server['url']}/stl/{fname}")
        assert status == 200, f"GET /stl/{fname} returned {status}"
        assert "model/stl" in headers.get("content-type", "").lower()
        disk_bytes = (STL_DIR / fname).read_bytes()
        assert hashlib.sha256(body).hexdigest() == hashlib.sha256(disk_bytes).hexdigest()


def test_t1_f3_05_json_apis_and_data_aliases_no_store(
    live_m1_read_server: dict[str, Any],
) -> None:
    for route, check_mode_hdr in (
        ("/api/state", True),
        ("/data/state.json", True),
        ("/api/cad/assets", False),
        ("/data/cad_assets.json", False),
    ):
        status, headers, body = http_request(f"{live_m1_read_server['url']}{route}")
        assert status == 200, f"GET {route} returned {status}"
        assert "application/json" in headers.get("content-type", "").lower()
        assert "no-store" in headers.get("cache-control", "").lower()
        if check_mode_hdr:
            assert headers.get("x-dashboard-mode") == "live-server", (
                f"GET {route} missing X-Dashboard-Mode: live-server"
            )
        json.loads(body.decode("utf-8"))


def test_t1_f3_06_post_api_sync(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 backend required")
    with WorkspaceRestorer():
        with start_dashboard_server() as srv:
            _, _, b1 = http_request(f"{srv['url']}/api/state")
            t1 = json.loads(b1.decode("utf-8"))["generated_at"]
            status, headers, b2 = http_request(
                f"{srv['url']}/api/sync",
                method="POST",
                data=b"{}",
                headers={"Content-Type": "application/json"},
            )
            assert status == 200
            assert "application/json" in headers.get("content-type", "").lower()
            s2 = json.loads(b2.decode("utf-8"))
            assert s2["generated_at"] >= t1
            assert STATE_FILE.exists()
            json.loads(STATE_FILE.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# F4: Visual Project Status Dashboard UI (T1-F4-01 .. T1-F4-06)
# ---------------------------------------------------------------------------


def test_t1_f4_01_clean_headless_render_gate(
    live_m2_overview_bundle: dict[str, Any],
) -> None:
    ov = live_m2_overview_bundle["overview"]
    assert_clean_browser_diagnostics(ov["diagnostics"])
    assert not ov.get("externalRefs"), f"External DOM refs: {ov.get('externalRefs')}"


def test_t1_f4_02_overview_and_subsystem_rendering(
    live_m2_overview_bundle: dict[str, Any],
) -> None:
    ov = live_m2_overview_bundle["overview"]
    api_state = live_m2_overview_bundle["api_state"]
    body_lower = ov["bodyText"].lower()
    assert api_state["project"]["name"].lower() in body_lower or "robot" in body_lower
    pct_int = str(int(round(float(api_state["project"]["overall_progress_pct"]))))
    pct_raw = str(api_state["project"]["overall_progress_pct"])
    assert pct_int in ov["bodyText"] or pct_raw in ov["bodyText"]
    for sub in api_state["subsystems"]:
        assert sub["name"].lower() in body_lower or sub["id"].lower() in body_lower


def test_t1_f4_03_component_board_real_data(
    live_m2_overview_bundle: dict[str, Any],
) -> None:
    ov = live_m2_overview_bundle["overview"]
    api_state = live_m2_overview_bundle["api_state"]
    assert ov["dashboardState"] is not None
    assert len(ov["dashboardState"]["components"]) == len(api_state["components"])
    body_lower = ov["bodyText"].lower()
    for token in ("base_housing", "turret_hub", "mg996r", "pca9685", "nodemcu", "kinematics"):
        assert token in body_lower, f"Real component '{token}' missing from rendered DOM"


def test_t1_f4_04_activity_and_git_history_rendering(
    live_m2_overview_bundle: dict[str, Any],
) -> None:
    ov = live_m2_overview_bundle["overview"]
    act = live_m2_overview_bundle["api_state"]["activity"]
    body = ov["bodyText"]
    assert act["git_branch"] in body
    head_sha = run_git(["rev-parse", "--short", "HEAD"]).stdout.strip()
    assert head_sha in body or act["recent_commits"][0]["message"][:20] in body
    chk = act["checklist_summary"]
    assert str(chk["done"]) in body and str(chk["total"]) in body


def test_t1_f4_05_interactive_filtering(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    with WorkspaceRestorer():
        with start_dashboard_server() as srv:
            res = run_browser_scenario(srv["url"], "filter_and_sync")
    assert_clean_browser_diagnostics(res["diagnostics"])
    assert res["hasSearch"] is True
    assert "turret_hub" in res["afterTurret"]["joined"].lower()
    assert "electronics_tray" not in res["afterTurret"]["joined"].lower()
    assert res["afterClear"]["count"] >= res["beforeFilter"]["count"]


def test_t1_f4_06_ui_sync_button_trigger(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    with WorkspaceRestorer():
        with start_dashboard_server() as srv:
            res = run_browser_scenario(srv["url"], "filter_and_sync")
    assert_clean_browser_diagnostics(res["diagnostics"])
    assert res["syncClicked"] is True
    assert any(
        c["method"] == "POST" and "/api/sync" in c["url"] and c["status"] == 200
        for c in res["syncCalls"]
    )


# ---------------------------------------------------------------------------
# F5: Combined/Assembled 3D STL Viewer (T1-F5-01 .. T1-F5-06)
# ---------------------------------------------------------------------------


def test_t1_f5_01_webgl2_canvas_contract(
    live_m2_overview_bundle: dict[str, Any],
) -> None:
    ov = live_m2_overview_bundle["overview"]
    px = ov["pixels"]
    vd = ov["viewerDebug"]
    assert px["found"] is True
    assert px["hasWebGL2"] is True
    assert px["clientWidth"] >= 200 and px["clientHeight"] >= 200
    assert not px.get("webglError"), f"WebGL error: {px.get('webglError')}"
    assert not vd.get("lastError"), f"viewerDebug.lastError: {vd.get('lastError')}"


def test_t1_f5_02_combined_assembly_part_loading(
    live_m2_overview_bundle: dict[str, Any],
) -> None:
    vd = live_m2_overview_bundle["overview"]["viewerDebug"]
    assert "combin" in str(vd["mode"]).lower() or "assemb" in str(vd["mode"]).lower()
    assert len(vd["loadedParts"]) >= 6
    assert vd["totalTriangles"] >= 10000
    assert vd["renderCount"] >= 1


def test_t1_f5_03_non_empty_multi_tone_pixel_readback(
    live_m2_overview_bundle: dict[str, Any],
) -> None:
    px = live_m2_overview_bundle["overview"]["pixels"]
    assert px["nonBgRatio"] > 0.01, f"Combined canvas appears empty: {px['nonBgRatio']}"
    assert px["uniqueLuminance"] > 5, f"Expected multi-tone 3D shading, got {px['uniqueLuminance']} tones"


def test_t1_f5_04_joint_pose_sliders_and_toggles(
    live_m2_assembly_interactions: dict[str, Any],
) -> None:
    res = live_m2_assembly_interactions
    assert_clean_browser_diagnostics(res["diagnostics"])
    assert res["sliders"]["count"] >= 6
    assert res["sliders"]["renderCountAfter"] > res["before"]["viewerDebug"]["renderCount"]
    assert res["sliders"]["diffPixels"] > 30
    assert len(res["toggles"]["clicked"]) >= 1
    assert res["toggles"]["renderCountAfter"] > res["sliders"]["renderCountAfter"]


def test_t1_f5_05_orbit_controls_camera_interaction(
    live_m2_assembly_interactions: dict[str, Any],
) -> None:
    res = live_m2_assembly_interactions
    assert_clean_browser_diagnostics(res["diagnostics"])
    assert res["orbit"]["postRenderCount"] > res["orbit"]["preRenderCount"]
    assert res["orbit"]["diffPixels"] > 30


def test_t1_f5_06_camera_reset_and_raycast_picking(
    live_m2_assembly_interactions: dict[str, Any],
) -> None:
    res = live_m2_assembly_interactions
    assert_clean_browser_diagnostics(res["diagnostics"])
    assert res["reset"]["clicked"] is True
    assert res["reset"]["nonBgPixels"] > 100
    assert not res["viewerDebugAfter"].get("lastError")


# ---------------------------------------------------------------------------
# F6: Per-Component 3D STL Inspector & Links (T1-F6-01 .. T1-F6-06)
# ---------------------------------------------------------------------------


def test_t1_f6_01_component_to_3d_link_presence(
    live_m2_overview_bundle: dict[str, Any],
) -> None:
    ov = live_m2_overview_bundle["overview"]
    api_state = live_m2_overview_bundle["api_state"]
    linked_files = {item["stl"] for item in ov["stlLinks"]}
    expected_files = {
        c["stl_file"] for c in api_state["components"] if c.get("stl_file")
    }
    missing = expected_files - linked_files
    assert not missing, f"Components missing [data-stl-link] in DOM: {missing}"


def test_t1_f6_02_binary_stl_component_link_navigation(
    live_m2_component_links: dict[str, Any],
) -> None:
    assert_clean_browser_diagnostics(live_m2_component_links["browser"]["diagnostics"])
    truth = scan_workspace_stl_ground_truth()["stls"]
    for part in ("turret_hub.stl", "shoulder_link.stl"):
        p_res = live_m2_component_links["browser"]["parts"][part]
        assert p_res["clicked"] is True
        vd = p_res["viewerDebug"]
        assert vd["loadedParts"] == [part]
        assert vd["totalTriangles"] == truth[part]["triangles"]
        assert p_res["pixels"]["nonBgPixels"] > 100
        assert p_res["pixels"]["uniqueLuminance"] > 3


def test_t1_f6_03_ascii_stl_component_link_navigation(
    live_m2_component_links: dict[str, Any],
) -> None:
    assert_clean_browser_diagnostics(live_m2_component_links["browser"]["diagnostics"])
    truth = scan_workspace_stl_ground_truth()["stls"]
    for part in ("base_housing.stl", "bearing_spacer.stl"):
        p_res = live_m2_component_links["browser"]["parts"][part]
        assert p_res["clicked"] is True
        vd = p_res["viewerDebug"]
        assert vd["loadedParts"] == [part]
        assert vd["totalTriangles"] == truth[part]["triangles"]
        assert p_res["pixels"]["nonBgPixels"] > 100


def test_t1_f6_04_direct_hash_deeplink(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS + M2_ARTIFACTS, "M1+M2 required")
    truth = scan_workspace_stl_ground_truth()["stls"]
    with start_dashboard_server() as srv:
        res = run_browser_scenario(srv["url"], "hash_deeplink")
    valid = res["validDeeplink"]
    assert_clean_browser_diagnostics(valid["diagnostics"])
    assert valid["viewerDebug"]["loadedParts"] == ["elbow_link.stl"]
    assert valid["viewerDebug"]["totalTriangles"] == truth["elbow_link.stl"]["triangles"]
    assert valid["pixels"]["nonBgPixels"] > 100


def test_t1_f6_05_inspector_metadata_and_staleness_display(
    live_m2_component_links: dict[str, Any],
) -> None:
    by_name = {a["filename"]: a for a in live_m2_component_links["assets"]["assets"]}
    p_base = live_m2_component_links["browser"]["parts"]["base_housing.stl"]
    assert "ascii" in p_base["bodyText"].lower()
    assert str(by_name["base_housing.stl"]["triangles"]) in p_base["bodyText"].replace(",", "")
    assert "base_turret.scad" in p_base["bodyText"]

    p_spacer = live_m2_component_links["browser"]["parts"]["bearing_spacer.stl"]
    if by_name["bearing_spacer.stl"]["stale_vs_scad"]:
        assert "stale" in p_spacer["bodyText"].lower()


def test_t1_f6_06_return_to_combined_assembly(
    live_m2_component_links: dict[str, Any],
) -> None:
    ret = live_m2_component_links["browser"]["returnedToCombined"]
    assert ret["clicked"] is True
    assert len(ret["viewerDebug"]["loadedParts"]) >= 6
    assert ret["viewerDebug"]["totalTriangles"] >= 10000
    assert ret["pixels"]["nonBgPixels"] > 100


# ---------------------------------------------------------------------------
# F7: Continuous Sync CLI, Static Export & Workflow (T1-F7-01 .. T1-F7-07)
# ---------------------------------------------------------------------------


def test_t1_f7_01_sync_subcommand(request: pytest.FixtureRequest) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 sync CLI required")
    with WorkspaceRestorer():
        res = run_sync_cli(["sync"])
        assert res.returncode == 0, f"sync failed: {res.stderr}\n{res.stdout}"
        assert STATE_FILE.exists()
        json.loads(STATE_FILE.read_text(encoding="utf-8"))


def test_t1_f7_02_check_subcommand(request: pytest.FixtureRequest) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 check CLI required")
    res = run_sync_cli(["check"])
    assert res.returncode == 0, f"check failed: {res.stderr}\n{res.stdout}"


def test_t1_f7_03_set_component_subcommand(request: pytest.FixtureRequest) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 set-component CLI required")
    comp_id = get_existing_component_id("kinematics")
    with WorkspaceRestorer():
        res = run_sync_cli(
            [
                "set-component",
                "--id",
                comp_id,
                "--status",
                "in_progress",
                "--progress",
                "55",
                "--notes",
                "E2E set-component check",
            ]
        )
        assert res.returncode == 0, f"set-component failed: {res.stderr}\n{res.stdout}"
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        comp = next(c for c in state["components"] if c["id"] == comp_id)
        assert comp["status"] == "in_progress"
        assert int(comp["progress_pct"]) == 55
        assert "E2E set-component check" in comp["notes"]
        assert any(comp_id in json.dumps(e) for e in state["activity"]["activity_log"])


def test_t1_f7_04_add_and_remove_component_subcommands(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 add/remove CLI required")
    with WorkspaceRestorer():
        add_res = run_sync_cli(
            [
                "add-component",
                "--id",
                "e2e_tmp_part",
                "--name",
                "E2E Temp Part",
                "--subsystem",
                "cad",
            ]
        )
        assert add_res.returncode == 0, f"add-component failed: {add_res.stderr}"
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        assert any(c["id"] == "e2e_tmp_part" for c in state["components"])

        rm_res = run_sync_cli(["remove-component", "--id", "e2e_tmp_part"])
        assert rm_res.returncode == 0, f"remove-component failed: {rm_res.stderr}"
        state2 = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        assert not any(c["id"] == "e2e_tmp_part" for c in state2["components"])


def test_t1_f7_05_add_activity_subcommand(request: pytest.FixtureRequest) -> None:
    require_live_or_skip(request.config, M1_ARTIFACTS, "M1 add-activity CLI required")
    with WorkspaceRestorer():
        res = run_sync_cli(
            [
                "add-activity",
                "--actor",
                "e2e_runner",
                "--summary",
                "E2E activity check",
            ]
        )
        assert res.returncode == 0, f"add-activity failed: {res.stderr}"
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        assert any(
            "e2e_runner" in json.dumps(e) and "E2E activity check" in json.dumps(e)
            for e in state["activity"]["activity_log"]
        )


def test_t1_f7_06_executable_workflow_docs_verification(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(
        request.config,
        M1_ARTIFACTS + M3_ARTIFACTS,
        "M1 + M3 workflow docs required",
    )
    for doc_rel in ("dashboard/WORKFLOW.md", "docs/SETUP_AND_WORKFLOW.md", "README.md"):
        text = (REPO_ROOT / doc_rel).read_text(encoding="utf-8")
        assert "server.py" in text, f"{doc_rel} missing server.py start command"
        assert "sync_dashboard.py" in text, f"{doc_rel} missing sync_dashboard.py command"
    wf_text = (REPO_ROOT / "dashboard/WORKFLOW.md").read_text(encoding="utf-8").lower()
    assert "export-static" in wf_text
    assert "owner" in wf_text or "responsib" in wf_text

    with WorkspaceRestorer():
        assert run_sync_cli(["sync"]).returncode == 0
        assert run_sync_cli(["check"]).returncode == 0


def test_t1_f7_07_export_static_subcommand_to_temp_dir(
    request: pytest.FixtureRequest,
) -> None:
    require_live_or_skip(
        request.config,
        M1_ARTIFACTS + M2_ARTIFACTS,
        "M1 + M2 required for static bundle export",
    )
    truth = scan_workspace_stl_ground_truth()
    with WorkspaceRestorer():
        with tempfile.TemporaryDirectory(prefix="e2e_static_bundle_") as tmp:
            out_dir = Path(tmp)
            res = run_sync_cli(["export-static", "--out", str(out_dir)])
            assert res.returncode == 0, f"export-static failed: {res.stderr}\n{res.stdout}"
            for rel in (
                "index.html",
                "styles.css",
                "app.js",
                "webgl_stl_viewer.js",
                "data/state.json",
                "data/cad_assets.json",
            ):
                assert (out_dir / rel).exists(), f"Static bundle missing {rel}"

            cad_json = json.loads((out_dir / "data/cad_assets.json").read_text(encoding="utf-8"))
            state_json = json.loads((out_dir / "data/state.json").read_text(encoding="utf-8"))
            assert cad_json.get("static_mode") is True or state_json.get("static_mode") is True
            exported_stls = sorted(p.name for p in (out_dir / "stl").glob("*.stl"))
            assert exported_stls == sorted(truth["stls"].keys())
