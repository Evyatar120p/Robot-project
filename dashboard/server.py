"""Local HTTP server for the Robot Arm 5-DOF visual status dashboard & STL assets.

Uses Python 3.12 stdlib only (http.server.ThreadingHTTPServer). Serves both
API routes (/api/state, /api/cad/assets, /api/sync) and static-compatible
relative routes (/data/state.json, /data/cad_assets.json, /<asset>, /stl/*.stl)
with X-Dashboard-Mode: live-server so the frontend works identically locally
and on static Firebase Hosting.
"""

from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import html
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any
from urllib.parse import unquote, urlparse

try:
    from dashboard import sync_dashboard
except ImportError:
    import sync_dashboard  # type: ignore[no-redef]


MIME_TYPES: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".ico": "image/x-icon",
    ".stl": "model/stl",
    ".txt": "text/plain; charset=utf-8",
}


def _safe_resolve(base_dir: Path, raw_rel: str) -> tuple[Path | None, int]:
    """Safely resolve a relative request path inside base_dir, rejecting traversal."""
    if not raw_rel:
        return None, HTTPStatus.NOT_FOUND

    lower_raw = raw_rel.lower()
    if (
        "\x00" in raw_rel
        or "\\" in raw_rel
        or ":" in raw_rel
        or "%2f" in lower_raw
        or "%5c" in lower_raw
        or ".." in raw_rel.split("/")
    ):
        return None, HTTPStatus.FORBIDDEN

    rel = unquote(raw_rel)
    if "\x00" in rel or "\\" in rel or ":" in rel or rel.startswith("/"):
        return None, HTTPStatus.FORBIDDEN

    parts = [p for p in rel.split("/") if p != ""]
    if any(p in (".", "..") for p in parts):
        return None, HTTPStatus.FORBIDDEN

    base_resolved = base_dir.resolve()
    try:
        candidate = (base_resolved / rel).resolve()
    except OSError:
        return None, HTTPStatus.FORBIDDEN

    if not candidate.is_relative_to(base_resolved) or candidate == base_resolved:
        return None, HTTPStatus.FORBIDDEN

    if not candidate.is_file():
        return None, HTTPStatus.NOT_FOUND

    return candidate, HTTPStatus.OK


class DashboardHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        RequestHandlerClass: type[BaseHTTPRequestHandler],
        *,
        workspace_dir: Path,
        static_dir: Path,
        state_file: Path,
    ) -> None:
        self.workspace_dir = workspace_dir.resolve()
        self.static_dir = static_dir.resolve()
        self.state_file = state_file.resolve()
        self.sync_lock = threading.Lock()
        super().__init__(server_address, RequestHandlerClass)


class DashboardRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: DashboardHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write(
            f"[dashboard-http] {self.address_string()} - {format % args}\n"
        )
        sys.stderr.flush()

    def _send_bytes(
        self,
        status: int,
        content_type: str,
        body: bytes,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        if content_type:
            self.send_header("Content-Type", content_type)
        if status != HTTPStatus.NO_CONTENT:
            self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD" and status != HTTPStatus.NO_CONTENT and body:
            self.wfile.write(body)

    def _send_json(
        self,
        status: int,
        payload: dict[str, Any],
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, "application/json; charset=utf-8", body, extra_headers)

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message, "status": int(status)})

    def _get_live_state(self, *, write_state: bool, run_tests: bool) -> dict[str, Any]:
        with self.server.sync_lock:
            return sync_dashboard.sync_all(
                self.server.workspace_dir,
                state_file=self.server.state_file,
                write_state=write_state,
                run_tests=run_tests,
            )

    def _build_cad_assets_payload(self, state: dict[str, Any]) -> dict[str, Any]:
        assets = state.get("stl_assets", [])
        return {
            "generated_at": state.get("generated_at"),
            "assets": assets,
            "total_triangles": sum(int(a.get("triangles", 0)) for a in assets),
            "total_bytes": sum(int(a.get("bytes", 0)) for a in assets),
            "stale_count": state.get("project", {}).get("counts", {}).get("stale_stls", 0),
        }

    def _serve_file(self, file_path: Path, content_type_override: str | None = None) -> None:
        try:
            data = file_path.read_bytes()
        except OSError as exc:
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, f"Read error: {exc}")
            return
        ctype = content_type_override or MIME_TYPES.get(
            file_path.suffix.lower(), "application/octet-stream"
        )
        self._send_bytes(HTTPStatus.OK, ctype, data)

    def _serve_m1_fallback_index(self) -> None:
        try:
            state = self._get_live_state(write_state=False, run_tests=False)
        except Exception as exc:
            self._send_error_json(
                HTTPStatus.INTERNAL_SERVER_ERROR, f"Failed to load live dashboard state: {exc}"
            )
            return
        proj = state["project"]
        counts = proj["counts"]
        rows = "\n".join(
            f"<li><code>{html.escape(a['filename'])}</code> — "
            f"{html.escape(a['format'].upper())}, {a['triangles']} tris, "
            f"stale={html.escape(str(a['stale_vs_scad']).lower())} "
            f"(<a href=\"stl/{html.escape(a['filename'])}\">download</a>)</li>"
            for a in state.get("stl_assets", [])
        )
        page = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{html.escape(proj['name'])} — M1 Backend Status</title>
</head>
<body>
  <main>
    <h1>{html.escape(proj['name'])}</h1>
    <p>M1 backend server is running (awaiting M2 static frontend in <code>dashboard/static/</code>).</p>
    <p>Overall Progress: <strong>{proj['overall_progress_pct']}%</strong> |
       Components: {counts['total_components']} |
       STLs: {counts['total_stls']} ({counts['stale_stls']} stale)</p>
    <h2>API Endpoints</h2>
    <ul>
      <li><a href="api/state">/api/state</a></li>
      <li><a href="data/state.json">/data/state.json</a></li>
      <li><a href="api/cad/assets">/api/cad/assets</a></li>
      <li><a href="data/cad_assets.json">/data/cad_assets.json</a></li>
    </ul>
    <h2>STL Assets</h2>
    <ul>
      {rows}
    </ul>
  </main>
</body>
</html>
"""
        self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", page.encode("utf-8"))

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        raw_path = parsed.path

        if raw_path in ("/", "/index.html"):
            index_file = self.server.static_dir / "index.html"
            if index_file.is_file():
                self._serve_file(index_file, "text/html; charset=utf-8")
            else:
                self._serve_m1_fallback_index()
            return

        if raw_path == "/favicon.ico":
            fav = self.server.static_dir / "favicon.ico"
            if fav.is_file():
                self._serve_file(fav)
            else:
                self._send_bytes(HTTPStatus.NO_CONTENT, "image/x-icon", b"")
            return

        if raw_path in ("/api/state", "/data/state.json"):
            try:
                state = self._get_live_state(write_state=False, run_tests=False)
            except Exception as exc:
                self._send_error_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR, f"Failed to load live dashboard state: {exc}"
                )
                return
            self._send_json(
                HTTPStatus.OK,
                state,
                extra_headers={"X-Dashboard-Mode": "live-server"},
            )
            return

        if raw_path in ("/api/cad/assets", "/data/cad_assets.json"):
            try:
                state = self._get_live_state(write_state=False, run_tests=False)
                payload = self._build_cad_assets_payload(state)
            except Exception as exc:
                self._send_error_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR, f"Failed to load CAD assets: {exc}"
                )
                return
            self._send_json(
                HTTPStatus.OK,
                payload,
                extra_headers={"X-Dashboard-Mode": "live-server"},
            )
            return

        if raw_path.startswith("/stl/"):
            rel_stl = raw_path[len("/stl/"):]
            stl_dir = self.server.workspace_dir / "hardware" / "cad" / "stl"
            if "/" in rel_stl or "%2f" in rel_stl.lower():
                self._send_error_json(HTTPStatus.FORBIDDEN, "Invalid STL path")
                return
            resolved, status = _safe_resolve(stl_dir, rel_stl)
            if status == HTTPStatus.FORBIDDEN:
                self._send_error_json(HTTPStatus.FORBIDDEN, "Forbidden STL path")
                return
            if not unquote(rel_stl).lower().endswith(".stl"):
                self._send_error_json(HTTPStatus.FORBIDDEN, "Only .stl files are served at /stl/")
                return
            if resolved is None or status != HTTPStatus.OK:
                self._send_error_json(HTTPStatus.NOT_FOUND, "STL asset not found")
                return
            self._serve_file(resolved, "model/stl")
            return

        if raw_path.startswith("/static/"):
            rel_static = raw_path[len("/static/"):]
            resolved, status = _safe_resolve(self.server.static_dir, rel_static)
            if status == HTTPStatus.FORBIDDEN:
                self._send_error_json(HTTPStatus.FORBIDDEN, "Forbidden static path")
                return
            if resolved is None or status != HTTPStatus.OK:
                self._send_error_json(HTTPStatus.NOT_FOUND, "Static asset not found")
                return
            self._serve_file(resolved)
            return

        # Root-relative static assets (e.g., /styles.css, /app.js, /webgl_stl_viewer.js)
        rel_root = raw_path.lstrip("/")
        resolved, status = _safe_resolve(self.server.static_dir, rel_root)
        if status == HTTPStatus.FORBIDDEN:
            self._send_error_json(HTTPStatus.FORBIDDEN, "Forbidden path")
            return
        if resolved is not None and status == HTTPStatus.OK:
            self._serve_file(resolved)
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, f"Not found: {raw_path}")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        raw_path = parsed.path

        content_len = self.headers.get("Content-Length")
        if content_len:
            try:
                length = int(content_len)
                if length > 0:
                    self.rfile.read(min(length, 1024 * 1024))
            except (ValueError, OSError):
                pass

        if raw_path == "/api/sync":
            try:
                state = self._get_live_state(write_state=True, run_tests=True)
            except Exception as exc:
                self._send_error_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR, f"Dashboard sync failed: {exc}"
                )
                return
            self._send_json(
                HTTPStatus.OK,
                state,
                extra_headers={"X-Dashboard-Mode": "live-server"},
            )
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, f"Not found: {raw_path}")


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    workspace_dir: Path | str | None = None,
    static_dir: Path | str | None = None,
    state_file: Path | str | None = None,
) -> DashboardHTTPServer:
    """Factory creating a configured DashboardHTTPServer (supports port=0)."""
    ws = (
        Path(workspace_dir).resolve()
        if workspace_dir is not None
        else Path(__file__).resolve().parent.parent
    )
    st_dir = (
        Path(static_dir).resolve()
        if static_dir is not None
        else ws / "dashboard" / "static"
    )
    sf_path = (
        Path(state_file).resolve()
        if state_file is not None
        else ws / "dashboard" / "project_state.json"
    )
    return DashboardHTTPServer(
        (host, int(port)),
        DashboardRequestHandler,
        workspace_dir=ws,
        static_dir=st_dir,
        state_file=sf_path,
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run Robot Arm 5-DOF local dashboard server.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (0 for ephemeral)")
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Workspace root directory",
    )
    parser.add_argument(
        "--static-dir",
        type=Path,
        default=None,
        help="Static frontend directory (default: <workspace>/dashboard/static)",
    )
    parser.add_argument(
        "--state-file",
        type=Path,
        default=None,
        help="Path to project_state.json",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    server = create_server(
        host=args.host,
        port=args.port,
        workspace_dir=args.workspace,
        static_dir=args.static_dir,
        state_file=args.state_file,
    )
    actual_port = server.server_address[1]
    ready_payload = {
        "status": "ready",
        "url": f"http://{args.host}:{actual_port}/",
        "port": actual_port,
    }
    print(json.dumps(ready_payload, separators=(",", ":")), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
