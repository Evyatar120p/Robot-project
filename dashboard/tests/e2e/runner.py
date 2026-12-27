#!/usr/bin/env python3
"""Single-entry CLI runner for the opaque-box 4-tier E2E test suite."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

E2E_DIR = Path(__file__).resolve().parent
REPO_ROOT = E2E_DIR.parent.parent.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the Robot Arm 5-DOF Visual Dashboard E2E suite."
    )
    parser.add_argument(
        "--require-live",
        action="store_true",
        help="Fail instead of skipping when M1/M2/M3 artifacts are absent.",
    )
    parser.add_argument(
        "--infra-only",
        action="store_true",
        help="Run only Tier 0 infrastructure & CDP WebGL2 self-tests.",
    )
    args, unknown = parser.parse_known_args(argv)

    target = str(E2E_DIR / "test_tier0_infra.py") if args.infra_only else str(E2E_DIR)
    cmd = [sys.executable, "-m", "pytest", target, "-v"]
    if args.require_live:
        cmd.append("--require-live")
    cmd.extend(unknown)

    env = os.environ.copy()
    for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "all_proxy"):
        env.pop(k, None)
    if args.require_live:
        env["E2E_REQUIRE_LIVE"] = "1"

    return subprocess.run(cmd, cwd=str(REPO_ROOT), env=env).returncode


if __name__ == "__main__":
    raise SystemExit(main())
