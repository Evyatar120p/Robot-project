"""Workspace synchronization engine and CLI for the Robot Arm 5-DOF dashboard.

Uses Python 3.12 stdlib only. Scans OpenSCAD sources, ASCII/Binary STL meshes,
PROJECT_STATUS.md & docs/wiring.md checklists, git metadata, and kinematics tests,
and reconciles them atomically with dashboard/project_state.json.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from typing import Any

VALID_STATUSES = {"pending", "in_progress", "completed", "blocked"}

CANONICAL_SUBSYSTEMS: list[dict[str, str]] = [
    {"id": "cad_print", "name": "CAD & 3D Printing"},
    {"id": "electronics_bom", "name": "Electronics & BOM"},
    {"id": "firmware", "name": "Firmware & Calibration"},
    {"id": "software_kinematics", "name": "Software & Kinematics"},
    {"id": "docs_checklists", "name": "Docs & Checklists"},
]

KNOWN_STL_SPECS: dict[str, dict[str, Any]] = {
    "base_housing.stl": {
        "component_id": "cad_base_housing",
        "scad_source": "hardware/cad/base_turret.scad",
        "scad_deps": ["hardware/cad/base_turret.scad", "hardware/cad/params.scad"],
        "part_id": 1,
        "role": "printable",
        "slicer_preset": "RobotArm-PLA-Base @BBL P2S",
        "assembly_transform": {
            "included_in_assembly": True,
            "group": "base",
            "joint": None,
            "joint_index": None,
            "parent_part": None,
            "offset_mm": [0.0, 0.0, 0.0],
            "pivot_mm": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "length_mm": None,
            "color_hex": "#3b82f6",
        },
    },
    "bearing_spacer.stl": {
        "component_id": "cad_bearing_spacer",
        "scad_source": "hardware/cad/base_turret.scad",
        "scad_deps": ["hardware/cad/base_turret.scad", "hardware/cad/params.scad"],
        "part_id": 4,
        "role": "printable",
        "slicer_preset": "RobotArm-PLA-Base @BBL P2S",
        "assembly_transform": {
            "included_in_assembly": True,
            "group": "base",
            "joint": None,
            "joint_index": None,
            "parent_part": "base_housing.stl",
            "offset_mm": [0.0, 0.0, 55.0],
            "pivot_mm": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "length_mm": None,
            "color_hex": "#f59e0b",
        },
    },
    "turret_hub.stl": {
        "component_id": "cad_turret_hub",
        "scad_source": "hardware/cad/base_turret.scad",
        "scad_deps": ["hardware/cad/base_turret.scad", "hardware/cad/params.scad"],
        "part_id": 2,
        "role": "printable",
        "slicer_preset": "RobotArm-PLA-Base @BBL P2S",
        "assembly_transform": {
            "included_in_assembly": True,
            "group": "base",
            "joint": "base",
            "joint_index": 0,
            "parent_part": "base_housing.stl",
            "offset_mm": [0.0, 0.0, 44.5],
            "pivot_mm": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "length_mm": None,
            "color_hex": "#06b6d4",
        },
    },
    "shoulder_link.stl": {
        "component_id": "cad_shoulder_link",
        "scad_source": "hardware/cad/arm_links.scad",
        "scad_deps": ["hardware/cad/arm_links.scad", "hardware/cad/params.scad"],
        "part_id": 1,
        "role": "printable",
        "slicer_preset": "RobotArm-PLA-Links @BBL P2S",
        "assembly_transform": {
            "included_in_assembly": True,
            "group": "arm",
            "joint": "shoulder",
            "joint_index": 1,
            "parent_part": "turret_hub.stl",
            "offset_mm": [0.0, -4.0, 0.0],
            "pivot_mm": [0.0, 0.0, 92.5],
            "pivot_frame": "world",
            "rotation_deg": [-90.0, -90.0, 0.0],
            "length_mm": 120.0,
            "color_hex": "#10b981",
        },
    },
    "elbow_link.stl": {
        "component_id": "cad_elbow_link",
        "scad_source": "hardware/cad/arm_links.scad",
        "scad_deps": ["hardware/cad/arm_links.scad", "hardware/cad/params.scad"],
        "part_id": 2,
        "role": "printable",
        "slicer_preset": "RobotArm-PLA-Links @BBL P2S",
        "assembly_transform": {
            "included_in_assembly": True,
            "group": "arm",
            "joint": "elbow",
            "joint_index": 2,
            "parent_part": "shoulder_link.stl",
            "offset_mm": [0.0, -4.0, 0.0],
            "pivot_mm": [120.0, 0.0, 0.0],
            "rotation_deg": [-90.0, 0.0, 0.0],
            "length_mm": 110.0,
            "color_hex": "#22c55e",
        },
    },
    "servo_clevis_bracket.stl": {
        "component_id": "cad_servo_clevis_bracket",
        "scad_source": "hardware/cad/arm_links.scad",
        "scad_deps": ["hardware/cad/arm_links.scad", "hardware/cad/params.scad"],
        "part_id": 3,
        "role": "printable",
        "slicer_preset": "RobotArm-PLA-Links @BBL P2S",
        "assembly_transform": {
            "included_in_assembly": True,
            "group": "arm",
            "joint": "elbow",
            "joint_index": 2,
            "parent_part": "elbow_link.stl",
            "offset_mm": [0.0, 0.0, -14.0],
            "pivot_mm": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "length_mm": 75.0,
            "instances": [
                {
                    "id": "clevis_elbow",
                    "joint": "elbow",
                    "joint_index": 2,
                    "parent_part": "shoulder_link.stl",
                    "offset_mm": [120.0, 0.0, -14.0],
                    "rotation_deg": [0.0, 0.0, 0.0],
                },
                {
                    "id": "clevis_wrist_pitch",
                    "joint": "wrist_pitch",
                    "joint_index": 3,
                    "parent_part": "elbow_link.stl",
                    "offset_mm": [110.0, 0.0, -14.0],
                    "rotation_deg": [0.0, 0.0, 0.0],
                },
                {
                    "id": "clevis_wrist_roll",
                    "joint": "wrist_roll",
                    "joint_index": 4,
                    "parent_part": "clevis_wrist_pitch",
                    "offset_mm": [45.0, 0.0, -14.0],
                    "rotation_deg": [90.0, 0.0, 0.0],
                },
            ],
            "color_hex": "#8b5cf6",
        },
    },
    "gripper_finger_left.stl": {
        "component_id": "cad_gripper_finger_left",
        "scad_source": "hardware/cad/arm_links.scad",
        "scad_deps": ["hardware/cad/arm_links.scad", "hardware/cad/params.scad"],
        "part_id": 4,
        "role": "printable",
        "slicer_preset": "RobotArm-PLA-Links @BBL P2S",
        "assembly_transform": {
            "included_in_assembly": True,
            "group": "gripper",
            "joint": "gripper_left",
            "joint_index": 5,
            "parent_part": "clevis_wrist_roll",
            "offset_mm": [0.0, 12.0, 0.0],
            "pivot_mm": [6.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "length_mm": 58.0,
            "color_hex": "#ec4899",
        },
    },
    "gripper_finger_right.stl": {
        "component_id": "cad_gripper_finger_right",
        "scad_source": "hardware/cad/arm_links.scad",
        "scad_deps": ["hardware/cad/arm_links.scad", "hardware/cad/params.scad"],
        "part_id": 5,
        "role": "printable",
        "slicer_preset": "RobotArm-PLA-Links @BBL P2S",
        "assembly_transform": {
            "included_in_assembly": True,
            "group": "gripper",
            "joint": "gripper_right",
            "joint_index": 5,
            "parent_part": "clevis_wrist_roll",
            "offset_mm": [0.0, -12.0, 0.0],
            "pivot_mm": [6.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "length_mm": 58.0,
            "color_hex": "#f43f5e",
        },
    },
    "psu_terminal_safety_cover.stl": {
        "component_id": "cad_psu_terminal_safety_cover",
        "scad_source": "hardware/cad/enclosures.scad",
        "scad_deps": ["hardware/cad/enclosures.scad", "hardware/cad/params.scad"],
        "part_id": 1,
        "role": "printable",
        "slicer_preset": "RobotArm-PLA-Base @BBL P2S",
        "assembly_transform": {
            "included_in_assembly": False,
            "group": "enclosures",
            "joint": None,
            "joint_index": None,
            "parent_part": None,
            "offset_mm": [-190.0, -17.0, 0.0],
            "pivot_mm": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "length_mm": None,
            "color_hex": "#ef4444",
        },
    },
    "electronics_tray.stl": {
        "component_id": "cad_electronics_tray",
        "scad_source": "hardware/cad/enclosures.scad",
        "scad_deps": ["hardware/cad/enclosures.scad", "hardware/cad/params.scad"],
        "part_id": 2,
        "role": "printable",
        "slicer_preset": "RobotArm-PLA-Base @BBL P2S",
        "assembly_transform": {
            "included_in_assembly": False,
            "group": "enclosures",
            "joint": None,
            "joint_index": None,
            "parent_part": None,
            "offset_mm": [110.0, -39.0, 0.0],
            "pivot_mm": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "length_mm": None,
            "color_hex": "#14b8a6",
        },
    },
    "base_assembly_preview.stl": {
        "component_id": "cad_base_assembly_preview",
        "scad_source": "hardware/cad/base_assembly_preview.scad",
        "scad_deps": [
            "hardware/cad/base_assembly_preview.scad",
            "hardware/cad/base_turret.scad",
            "hardware/cad/params.scad",
        ],
        "part_id": 0,
        "role": "preview",
        "slicer_preset": None,
        "assembly_transform": {
            "included_in_assembly": False,
            "group": "preview",
            "joint": None,
            "joint_index": None,
            "parent_part": None,
            "offset_mm": [0.0, 0.0, 0.0],
            "pivot_mm": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "length_mm": None,
            "color_hex": "#64748b",
        },
    },
    "base_assembly_cutaway.stl": {
        "component_id": "cad_base_assembly_cutaway",
        "scad_source": "hardware/cad/base_assembly_preview.scad",
        "scad_deps": [
            "hardware/cad/base_assembly_preview.scad",
            "hardware/cad/base_turret.scad",
            "hardware/cad/params.scad",
        ],
        "part_id": 1,
        "role": "preview",
        "slicer_preset": None,
        "assembly_transform": {
            "included_in_assembly": False,
            "group": "preview",
            "joint": None,
            "joint_index": None,
            "parent_part": None,
            "offset_mm": [0.0, 0.0, 0.0],
            "pivot_mm": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "length_mm": None,
            "color_hex": "#94a3b8",
        },
    },
}

_H2_RE = re.compile(r"^##\s+(.+?)\s*$")
_H3_RE = re.compile(r"^###\s+(.+?)\s*$")
_CHECKBOX_RE = re.compile(r"^\s*[-*]\s+\[(?P<mark>[xX ])\]\s+(?P<body>.+?)\s*$")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def epoch_to_utc_iso(epoch: float) -> str:
    return dt.datetime.fromtimestamp(epoch, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _zero_bbox() -> dict[str, list[float]]:
    return {
        "min": [0.0, 0.0, 0.0],
        "max": [0.0, 0.0, 0.0],
        "dims": [0.0, 0.0, 0.0],
        "center": [0.0, 0.0, 0.0],
    }


def _round_vec(vec: list[float], digits: int = 4) -> list[float]:
    return [round(float(v), digits) for v in vec]


def _has_binary_control_bytes(chunk: bytes) -> bool:
    if b"\x00" in chunk:
        return True
    for byte in chunk:
        if (byte < 32 and byte not in (9, 10, 13)) or byte == 127:
            return True
    return False


def parse_stl(path: Path) -> dict[str, Any]:
    """Parse binary or ASCII STL file and compute format, triangles, bytes, sha256, bbox, validity."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        return {
            "format": "invalid",
            "triangles": 0,
            "bytes": 0,
            "sha256": None,
            "bbox": _zero_bbox(),
            "valid": False,
            "error": f"Failed to read file: {exc}",
        }

    size = len(data)
    sha256 = hashlib.sha256(data).hexdigest()
    if size == 0:
        return {
            "format": "invalid",
            "triangles": 0,
            "bytes": 0,
            "sha256": sha256,
            "bbox": _zero_bbox(),
            "valid": False,
            "error": "Empty STL file",
        }

    # Binary STL detection with guard against ASCII files that coincidentally match byte length.
    if size >= 84:
        tri_count = struct.unpack("<I", data[80:84])[0]
        if size == 84 + 50 * tri_count:
            head = data[:512]
            head_lower = head.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
            looks_ascii = (
                not _has_binary_control_bytes(head)
                and head_lower.startswith(b"solid")
                and (
                    re.search(rb"\bfacet\s+normal\b", head_lower) is not None
                    or b"endsolid" in head_lower
                )
            )
            if not looks_ascii:
                if tri_count == 0:
                    return {
                        "format": "binary",
                        "triangles": 0,
                        "bytes": size,
                        "sha256": sha256,
                        "bbox": _zero_bbox(),
                        "valid": True,
                        "error": None,
                    }

                min_x = min_y = min_z = math.inf
                max_x = max_y = max_z = -math.inf
                offset = 84
                for idx in range(tri_count):
                    vals = struct.unpack_from("<12f", data, offset + idx * 50)
                    verts = vals[3:12]
                    for v in verts:
                        if not math.isfinite(v):
                            return {
                                "format": "binary",
                                "triangles": tri_count,
                                "bytes": size,
                                "sha256": sha256,
                                "bbox": _zero_bbox(),
                                "valid": False,
                                "error": f"Non-finite vertex float at triangle {idx}",
                            }
                    for vi in (0, 3, 6):
                        x, y, z = verts[vi], verts[vi + 1], verts[vi + 2]
                        if x < min_x:
                            min_x = x
                        if x > max_x:
                            max_x = x
                        if y < min_y:
                            min_y = y
                        if y > max_y:
                            max_y = y
                        if z < min_z:
                            min_z = z
                        if z > max_z:
                            max_z = z

                dims = [max_x - min_x, max_y - min_y, max_z - min_z]
                center = [(min_x + max_x) / 2.0, (min_y + max_y) / 2.0, (min_z + max_z) / 2.0]
                return {
                    "format": "binary",
                    "triangles": tri_count,
                    "bytes": size,
                    "sha256": sha256,
                    "bbox": {
                        "min": _round_vec([min_x, min_y, min_z]),
                        "max": _round_vec([max_x, max_y, max_z]),
                        "dims": _round_vec(dims),
                        "center": _round_vec(center),
                    },
                    "valid": True,
                    "error": None,
                }

    # ASCII STL parsing
    text = data.decode("utf-8", errors="replace").lstrip("\ufeff \t\r\n")
    if not text.lower().startswith("solid"):
        return {
            "format": "invalid",
            "triangles": 0,
            "bytes": size,
            "sha256": sha256,
            "bbox": _zero_bbox(),
            "valid": False,
            "error": "Not a valid binary or ASCII STL",
        }

    in_solid = False
    solid_count = 0
    in_facet = False
    in_loop = False
    verts_in_facet = 0
    endfacet_count = 0
    coords: list[tuple[float, float, float]] = []

    min_x = min_y = min_z = math.inf
    max_x = max_y = max_z = -math.inf

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lower = line.lower()
        tokens = lower.split()
        if tokens[0] == "solid":
            if in_solid or in_facet or in_loop:
                return {
                    "format": "ascii",
                    "triangles": endfacet_count,
                    "bytes": size,
                    "sha256": sha256,
                    "bbox": _zero_bbox(),
                    "valid": False,
                    "error": "Nested or unclosed solid in ASCII STL",
                }
            in_solid = True
            solid_count += 1
        elif len(tokens) >= 2 and tokens[0] == "facet" and tokens[1] == "normal":
            if not in_solid:
                return {
                    "format": "ascii",
                    "triangles": endfacet_count,
                    "bytes": size,
                    "sha256": sha256,
                    "bbox": _zero_bbox(),
                    "valid": False,
                    "error": "Facet outside solid block in ASCII STL",
                }
            if in_facet or in_loop:
                return {
                    "format": "ascii",
                    "triangles": endfacet_count,
                    "bytes": size,
                    "sha256": sha256,
                    "bbox": _zero_bbox(),
                    "valid": False,
                    "error": "Nested facet before endfacet in ASCII STL",
                }
            in_facet = True
            verts_in_facet = 0
        elif tokens == ["outer", "loop"]:
            if not in_facet or in_loop:
                return {
                    "format": "ascii",
                    "triangles": endfacet_count,
                    "bytes": size,
                    "sha256": sha256,
                    "bbox": _zero_bbox(),
                    "valid": False,
                    "error": "Unexpected outer loop in ASCII STL",
                }
            in_loop = True
        elif tokens[0] == "vertex":
            if not in_facet or not in_loop:
                return {
                    "format": "ascii",
                    "triangles": endfacet_count,
                    "bytes": size,
                    "sha256": sha256,
                    "bbox": _zero_bbox(),
                    "valid": False,
                    "error": "Vertex outside facet loop in ASCII STL",
                }
            parts = line.split()
            if len(parts) != 4:
                return {
                    "format": "ascii",
                    "triangles": endfacet_count,
                    "bytes": size,
                    "sha256": sha256,
                    "bbox": _zero_bbox(),
                    "valid": False,
                    "error": f"Malformed vertex line: {line}",
                }
            try:
                x = float(parts[1])
                y = float(parts[2])
                z = float(parts[3])
            except ValueError as exc:
                return {
                    "format": "ascii",
                    "triangles": endfacet_count,
                    "bytes": size,
                    "sha256": sha256,
                    "bbox": _zero_bbox(),
                    "valid": False,
                    "error": f"Invalid vertex float: {exc}",
                }
            if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                return {
                    "format": "ascii",
                    "triangles": endfacet_count,
                    "bytes": size,
                    "sha256": sha256,
                    "bbox": _zero_bbox(),
                    "valid": False,
                    "error": "Non-finite vertex coordinate in ASCII STL",
                }
            coords.append((x, y, z))
            verts_in_facet += 1
            if x < min_x:
                min_x = x
            if x > max_x:
                max_x = x
            if y < min_y:
                min_y = y
            if y > max_y:
                max_y = y
            if z < min_z:
                min_z = z
            if z > max_z:
                max_z = z
        elif tokens == ["endloop"]:
            if not in_facet or not in_loop:
                return {
                    "format": "ascii",
                    "triangles": endfacet_count,
                    "bytes": size,
                    "sha256": sha256,
                    "bbox": _zero_bbox(),
                    "valid": False,
                    "error": "Unexpected endloop in ASCII STL",
                }
            in_loop = False
        elif tokens == ["endfacet"]:
            if not in_facet or in_loop or verts_in_facet != 3:
                return {
                    "format": "ascii",
                    "triangles": endfacet_count,
                    "bytes": size,
                    "sha256": sha256,
                    "bbox": _zero_bbox(),
                    "valid": False,
                    "error": "Truncated or invalid facet in ASCII STL",
                }
            in_facet = False
            verts_in_facet = 0
            endfacet_count += 1
        elif tokens[0] == "endsolid":
            if not in_solid:
                return {
                    "format": "ascii",
                    "triangles": endfacet_count,
                    "bytes": size,
                    "sha256": sha256,
                    "bbox": _zero_bbox(),
                    "valid": False,
                    "error": "Stray endsolid outside solid block",
                }
            if in_facet or in_loop:
                return {
                    "format": "ascii",
                    "triangles": endfacet_count,
                    "bytes": size,
                    "sha256": sha256,
                    "bbox": _zero_bbox(),
                    "valid": False,
                    "error": "Truncated facet or loop before endsolid in ASCII STL",
                }
            in_solid = False

    if in_facet or in_loop or len(coords) % 3 != 0 or (len(coords) // 3 != endfacet_count):
        return {
            "format": "ascii",
            "triangles": endfacet_count,
            "bytes": size,
            "sha256": sha256,
            "bbox": _zero_bbox(),
            "valid": False,
            "error": "Truncated facet data in ASCII STL",
        }

    if in_solid or solid_count == 0:
        return {
            "format": "ascii",
            "triangles": endfacet_count,
            "bytes": size,
            "sha256": sha256,
            "bbox": _zero_bbox(),
            "valid": False,
            "error": "Incomplete ASCII STL (missing endsolid)",
        }

    if endfacet_count == 0:
        return {
            "format": "ascii",
            "triangles": 0,
            "bytes": size,
            "sha256": sha256,
            "bbox": _zero_bbox(),
            "valid": True,
            "error": None,
        }

    dims = [max_x - min_x, max_y - min_y, max_z - min_z]
    center = [(min_x + max_x) / 2.0, (min_y + max_y) / 2.0, (min_z + max_z) / 2.0]
    return {
        "format": "ascii",
        "triangles": endfacet_count,
        "bytes": size,
        "sha256": sha256,
        "bbox": {
            "min": _round_vec([min_x, min_y, min_z]),
            "max": _round_vec([max_x, max_y, max_z]),
            "dims": _round_vec(dims),
            "center": _round_vec(center),
        },
        "valid": True,
        "error": None,
    }


def _clean_markdown_text(raw: str) -> str:
    text = _MD_LINK_RE.sub(r"\1", raw)
    text = text.replace("**", "").replace("`", "")
    return " ".join(text.split())


def parse_project_status(path: Path) -> dict[str, Any]:
    """Dynamically parse Markdown checkboxes and headings from PROJECT_STATUS.md."""
    if not path.is_file():
        return {"source": path.name, "done": 0, "total": 0, "pct": 0.0, "items": []}

    content = path.read_text(encoding="utf-8", errors="replace")
    current_h2 = ""
    current_h3 = ""
    items: list[dict[str, Any]] = []

    for line_no, raw_line in enumerate(content.splitlines(), start=1):
        h2_m = _H2_RE.match(raw_line)
        if h2_m:
            current_h2 = _clean_markdown_text(h2_m.group(1))
            current_h3 = ""
            continue
        h3_m = _H3_RE.match(raw_line)
        if h3_m:
            current_h3 = _clean_markdown_text(h3_m.group(1))
            continue

        cb_m = _CHECKBOX_RE.match(raw_line)
        if cb_m:
            done = cb_m.group("mark").lower() == "x"
            clean = _clean_markdown_text(cb_m.group("body"))
            lower_h2 = current_h2.lower()
            if "done" in lower_h2 or "בוצע" in lower_h2:
                category = "done"
            elif "in progress" in lower_h2 or "בתהליך" in lower_h2:
                category = "in_progress"
            elif "to-do" in lower_h2 or "עוד צריך" in lower_h2:
                category = "todo"
            else:
                category = "other"
            items.append(
                {
                    "line": line_no,
                    "done": done,
                    "section": current_h2,
                    "subsection": current_h3,
                    "category": category,
                    "text": clean,
                }
            )

    done_count = sum(1 for item in items if item["done"])
    total_count = len(items)
    pct = round((100.0 * done_count / total_count), 1) if total_count else 0.0
    return {
        "source": path.name,
        "done": done_count,
        "total": total_count,
        "pct": pct,
        "items": items,
    }


def parse_wiring_checklist(path: Path) -> dict[str, Any]:
    """Parse Pre-Power-On Checklist checkboxes from docs/wiring.md."""
    if not path.is_file():
        return {"source": "docs/wiring.md", "done": 0, "total": 0, "pct": 0.0, "items": []}

    content = path.read_text(encoding="utf-8", errors="replace")
    in_checklist = False
    items: list[dict[str, Any]] = []
    for line_no, raw_line in enumerate(content.splitlines(), start=1):
        h2_m = _H2_RE.match(raw_line)
        if h2_m:
            in_checklist = "pre-power-on checklist" in h2_m.group(1).lower()
            continue
        if in_checklist:
            cb_m = _CHECKBOX_RE.match(raw_line)
            if cb_m:
                done = cb_m.group("mark").lower() == "x"
                items.append(
                    {
                        "line": line_no,
                        "done": done,
                        "text": _clean_markdown_text(cb_m.group("body")),
                    }
                )
    done_count = sum(1 for item in items if item["done"])
    total_count = len(items)
    pct = round((100.0 * done_count / total_count), 1) if total_count else 0.0
    return {
        "source": "docs/wiring.md",
        "done": done_count,
        "total": total_count,
        "pct": pct,
        "items": items,
    }


def collect_git_metadata(workspace_dir: Path, limit: int = 15) -> dict[str, Any]:
    """Collect git branch, porcelain dirty files, and recent commits safely."""

    def _run_git(args: list[str]) -> subprocess.CompletedProcess[str] | None:
        try:
            proc = subprocess.run(
                ["git", *args],
                cwd=str(workspace_dir),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
            )
            if proc.returncode != 0:
                return None
            return proc
        except (FileNotFoundError, subprocess.SubprocessError, OSError):
            return None

    branch_proc = _run_git(["rev-parse", "--abbrev-ref", "HEAD"])
    if branch_proc is None:
        return {"git_branch": "unavailable", "dirty_files": [], "recent_commits": []}

    git_branch = branch_proc.stdout.strip() or "HEAD"

    dirty_files: list[dict[str, Any]] = []
    status_proc = _run_git(["status", "--porcelain=v1", "-uall"])
    if status_proc is not None:
        for line in status_proc.stdout.splitlines():
            if len(line) < 4:
                continue
            code = line[:2]
            raw_path = line[3:]
            if " -> " in raw_path:
                raw_path = raw_path.split(" -> ", 1)[1]
            if len(raw_path) >= 2 and raw_path.startswith('"') and raw_path.endswith('"'):
                raw_path = raw_path[1:-1]
            dirty_files.append(
                {
                    "status": code.strip() or code,
                    "raw_code": code,
                    "staged": code[0] not in (" ", "?"),
                    "untracked": code == "??",
                    "path": raw_path,
                }
            )

    recent_commits: list[dict[str, Any]] = []
    log_proc = _run_git(
        ["log", "-n", str(limit), "--format=%H%x1f%h%x1f%an%x1f%aI%x1f%s"]
    )
    if log_proc is not None:
        for line in log_proc.stdout.splitlines():
            parts = line.split("\x1f")
            if len(parts) == 5:
                recent_commits.append(
                    {
                        "hash": parts[0],
                        "short_hash": parts[1],
                        "author": parts[2],
                        "date": parts[3],
                        "subject": parts[4],
                    }
                )

    return {
        "git_branch": git_branch,
        "dirty_files": dirty_files,
        "recent_commits": recent_commits,
    }


def check_kinematics_tests(
    workspace_dir: Path,
    existing_result: dict[str, Any] | None = None,
    run_tests: bool = False,
) -> dict[str, Any]:
    """Check software/test_kinematics.py with mtime caching so GET /api/state stays fast."""
    kin_py = workspace_dir / "software" / "kinematics.py"
    test_py = workspace_dir / "software" / "test_kinematics.py"
    cmd_str = "C:\\Users\\evyat\\AppData\\Local\\Programs\\Python\\Python312\\python.exe -m pytest software/test_kinematics.py -v"

    if not test_py.is_file():
        return {
            "command": cmd_str,
            "status": "not_present",
            "passed": 0,
            "failed": 0,
            "total": 0,
            "duration_s": 0.0,
            "checked_at": utc_now_iso(),
            "source_mtime": 0.0,
        }

    mtimes = [p.stat().st_mtime for p in (kin_py, test_py) if p.is_file()]
    source_mtime = max(mtimes) if mtimes else 0.0

    if (
        not run_tests
        and existing_result
        and abs(float(existing_result.get("source_mtime", -1.0)) - source_mtime) < 1e-6
        and existing_result.get("status") in ("passed", "failed")
    ):
        return existing_result

    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", str(test_py), "-q"],
            cwd=str(workspace_dir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        duration = round(time.monotonic() - t0, 3)
        output = proc.stdout + "\n" + proc.stderr
        passed_m = re.search(r"(\d+)\s+passed", output)
        failed_m = re.search(r"(\d+)\s+failed", output)
        passed = int(passed_m.group(1)) if passed_m else 0
        failed = int(failed_m.group(1)) if failed_m else (0 if proc.returncode == 0 else 1)
        status = "passed" if proc.returncode == 0 else "failed"
        return {
            "command": cmd_str,
            "status": status,
            "passed": passed,
            "failed": failed,
            "total": passed + failed,
            "duration_s": duration,
            "checked_at": utc_now_iso(),
            "source_mtime": source_mtime,
        }
    except (FileNotFoundError, subprocess.SubprocessError, OSError) as exc:
        duration = round(time.monotonic() - t0, 3)
        return {
            "command": cmd_str,
            "status": "error",
            "passed": 0,
            "failed": 0,
            "total": 0,
            "duration_s": duration,
            "checked_at": utc_now_iso(),
            "source_mtime": source_mtime,
            "error": str(exc),
        }


def _infer_scad_info(workspace_dir: Path, filename: str) -> dict[str, Any]:
    """Infer scad_source, scad_deps, part_id, role, slicer_preset, assembly_transform for unknown STLs."""
    stem = Path(filename).stem.lower()
    cad_dir = workspace_dir / "hardware" / "cad"
    scad_source: str | None = None
    part_id: int | None = None
    scad_deps: list[str] = []

    direct_scad = cad_dir / f"{stem}.scad"
    if direct_scad.is_file():
        scad_source = f"hardware/cad/{direct_scad.name}"
    elif cad_dir.is_dir():
        mod_re = re.compile(rf"\bmodule\s+{re.escape(stem)}\s*\(")
        part_re = re.compile(rf"part_id\s*==\s*(\d+).*?{re.escape(stem)}", re.IGNORECASE)
        for scad_path in sorted(cad_dir.glob("*.scad")):
            text = scad_path.read_text(encoding="utf-8", errors="replace")
            if mod_re.search(text) or stem in text:
                scad_source = f"hardware/cad/{scad_path.name}"
                pm = part_re.search(text)
                if pm:
                    part_id = int(pm.group(1))
                break

    if scad_source:
        scad_deps.append(scad_source)
    params_scad = cad_dir / "params.scad"
    if params_scad.is_file() and "hardware/cad/params.scad" not in scad_deps:
        scad_deps.append("hardware/cad/params.scad")

    is_preview = any(tok in stem for tok in ("preview", "cutaway", "assembly"))
    role = "preview" if is_preview else "printable"
    if is_preview:
        slicer_preset = None
    elif any(tok in stem for tok in ("base", "housing", "turret", "tray", "cover", "psu", "spacer")):
        slicer_preset = "RobotArm-PLA-Base @BBL P2S"
    else:
        slicer_preset = "RobotArm-PLA-Links @BBL P2S"

    return {
        "component_id": f"cad_{stem}",
        "scad_source": scad_source,
        "scad_deps": scad_deps,
        "part_id": part_id,
        "role": role,
        "slicer_preset": slicer_preset,
        "assembly_transform": {
            "included_in_assembly": False,
            "group": "preview" if is_preview else "custom",
            "joint": None,
            "joint_index": None,
            "parent_part": None,
            "offset_mm": [0.0, 0.0, 0.0],
            "pivot_mm": [0.0, 0.0, 0.0],
            "rotation_deg": [0.0, 0.0, 0.0],
            "length_mm": None,
            "color_hex": "#9ca3af",
        },
    }


def _make_component(
    *,
    comp_id: str,
    name: str,
    subsystem: str,
    status: str,
    stage: str,
    progress_pct: float,
    owner: str,
    qty: int = 1,
    stl_file: str | None = None,
    scad_source: str | None = None,
    slicer_preset: str | None = None,
    notes: str = "",
    updated_at: str | None = None,
    auto_discovered: bool = False,
) -> dict[str, Any]:
    comp: dict[str, Any] = {
        "id": comp_id,
        "name": name,
        "subsystem": subsystem,
        "status": status,
        "stage": stage,
        "progress_pct": max(0.0, min(100.0, float(progress_pct))),
        "owner": owner,
        "qty": int(qty),
        "stl_file": stl_file,
        "stl_url": f"stl/{stl_file}" if stl_file else None,
        "scad_source": scad_source,
        "slicer_preset": slicer_preset,
        "notes": notes,
        "updated_at": updated_at or utc_now_iso(),
    }
    if auto_discovered:
        comp["auto_discovered"] = True
    return comp


def build_default_components(now_iso: str | None = None) -> list[dict[str, Any]]:
    """Build the canonical 41-component list across all 5 subsystems."""
    ts = now_iso or utc_now_iso()
    return [
        # 1. CAD & 3D Printing (12 STLs + 2 Bambu P2S Slicer Presets)
        _make_component(
            comp_id="cad_base_housing",
            name="Base Housing (base_housing.3mf + .stl)",
            subsystem="cad_print",
            status="in_progress",
            stage="stl_exported",
            progress_pct=60,
            owner="STL",
            qty=1,
            stl_file="base_housing.stl",
            scad_source="hardware/cad/base_turret.scad",
            slicer_preset="RobotArm-PLA-Base @BBL P2S",
            notes="ASCII STL (2,944 tris) + 3MF exported; awaiting Bambu P2S PLA print.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="cad_bearing_spacer",
            name="Bearing Spacer (4 mm)",
            subsystem="cad_print",
            status="in_progress",
            stage="stl_exported",
            progress_pct=60,
            owner="STL",
            qty=1,
            stl_file="bearing_spacer.stl",
            scad_source="hardware/cad/base_turret.scad",
            slicer_preset="RobotArm-PLA-Base @BBL P2S",
            notes="4mm spacer between dual 6806-2RS bearings; re-export from base_turret.scad recommended.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="cad_turret_hub",
            name="Turret Hub (Ø29.85 mm shaft)",
            subsystem="cad_print",
            status="in_progress",
            stage="stl_exported",
            progress_pct=60,
            owner="STL",
            qty=1,
            stl_file="turret_hub.stl",
            scad_source="hardware/cad/base_turret.scad",
            slicer_preset="RobotArm-PLA-Base @BBL P2S",
            notes="Binary STL exported; shoulder MG996R pivot sits at Z=92.5mm.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="cad_shoulder_link",
            name="Shoulder Link (120 mm)",
            subsystem="cad_print",
            status="in_progress",
            stage="stl_exported",
            progress_pct=60,
            owner="STL",
            qty=1,
            stl_file="shoulder_link.stl",
            scad_source="hardware/cad/arm_links.scad",
            slicer_preset="RobotArm-PLA-Links @BBL P2S",
            notes="Lightened 120mm link (qty 1-2 per CAD README); awaiting Bambu P2S PLA print.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="cad_elbow_link",
            name="Elbow Link (110 mm)",
            subsystem="cad_print",
            status="in_progress",
            stage="stl_exported",
            progress_pct=60,
            owner="STL",
            qty=1,
            stl_file="elbow_link.stl",
            scad_source="hardware/cad/arm_links.scad",
            slicer_preset="RobotArm-PLA-Links @BBL P2S",
            notes="Lightened 110mm link (qty 1-2 per CAD README); awaiting Bambu P2S PLA print.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="cad_servo_clevis_bracket",
            name="Servo Clevis U-Bracket",
            subsystem="cad_print",
            status="in_progress",
            stage="stl_exported",
            progress_pct=60,
            owner="STL",
            qty=3,
            stl_file="servo_clevis_bracket.stl",
            scad_source="hardware/cad/arm_links.scad",
            slicer_preset="RobotArm-PLA-Links @BBL P2S",
            notes="Qty 3 required (Elbow, Wrist Pitch, Wrist Roll MG996R mounts).",
            updated_at=ts,
        ),
        _make_component(
            comp_id="cad_gripper_finger_left",
            name="Gripper Finger (Left)",
            subsystem="cad_print",
            status="in_progress",
            stage="stl_exported",
            progress_pct=60,
            owner="STL",
            qty=1,
            stl_file="gripper_finger_left.stl",
            scad_source="hardware/cad/arm_links.scad",
            slicer_preset="RobotArm-PLA-Links @BBL P2S",
            notes="Parallel/scissor gripper left jaw; awaiting PLA print.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="cad_gripper_finger_right",
            name="Gripper Finger (Right)",
            subsystem="cad_print",
            status="in_progress",
            stage="stl_exported",
            progress_pct=60,
            owner="STL",
            qty=1,
            stl_file="gripper_finger_right.stl",
            scad_source="hardware/cad/arm_links.scad",
            slicer_preset="RobotArm-PLA-Links @BBL P2S",
            notes="Parallel/scissor gripper right jaw; awaiting PLA print.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="cad_psu_terminal_safety_cover",
            name="PSU 230V AC Terminal Safety Cover",
            subsystem="cad_print",
            status="in_progress",
            stage="stl_exported",
            progress_pct=50,
            owner="STL",
            qty=1,
            stl_file="psu_terminal_safety_cover.stl",
            scad_source="hardware/cad/enclosures.scad",
            slicer_preset="RobotArm-PLA-Base @BBL P2S",
            notes="Verify metal PSU width/height (98x38mm) with calipers before printing.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="cad_electronics_tray",
            name="Electronics Tray (NodeMCU + PCA9685)",
            subsystem="cad_print",
            status="in_progress",
            stage="stl_exported",
            progress_pct=60,
            owner="STL",
            qty=1,
            stl_file="electronics_tray.stl",
            scad_source="hardware/cad/enclosures.scad",
            slicer_preset="RobotArm-PLA-Base @BBL P2S",
            notes="Holds NodeMCU + PCA9685 with M3 heat-set standoffs.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="cad_base_assembly_preview",
            name="Base Assembly Preview (Visualization Only)",
            subsystem="cad_print",
            status="completed",
            stage="validated",
            progress_pct=100,
            owner="STL",
            qty=1,
            stl_file="base_assembly_preview.stl",
            scad_source="hardware/cad/base_assembly_preview.scad",
            slicer_preset=None,
            notes="Visualization-only 3-part base stackup (do not print as one piece).",
            updated_at=ts,
        ),
        _make_component(
            comp_id="cad_base_assembly_cutaway",
            name="Base Assembly Half-Cutaway (Visualization Only)",
            subsystem="cad_print",
            status="completed",
            stage="validated",
            progress_pct=100,
            owner="STL",
            qty=1,
            stl_file="base_assembly_cutaway.stl",
            scad_source="hardware/cad/base_assembly_preview.scad",
            slicer_preset=None,
            notes="Visualization-only half-cutaway showing 6806-2RS spacer & shaft fit.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="slicer_preset_base",
            name="Bambu P2S Preset: RobotArm-PLA-Base @BBL P2S",
            subsystem="cad_print",
            status="completed",
            stage="ready",
            progress_pct=100,
            owner="STL",
            qty=1,
            stl_file=None,
            scad_source=None,
            slicer_preset="RobotArm-PLA-Base @BBL P2S",
            notes="hardware/slicer/bambu_p2s/RobotArm-PLA-Base @BBL P2S.json (4 walls, 30% gyroid, tree supports).",
            updated_at=ts,
        ),
        _make_component(
            comp_id="slicer_preset_links",
            name="Bambu P2S Preset: RobotArm-PLA-Links @BBL P2S",
            subsystem="cad_print",
            status="completed",
            stage="ready",
            progress_pct=100,
            owner="STL",
            qty=1,
            stl_file=None,
            scad_source=None,
            slicer_preset="RobotArm-PLA-Links @BBL P2S",
            notes="hardware/slicer/bambu_p2s/RobotArm-PLA-Links @BBL P2S.json (4 walls, 20% gyroid, tree supports).",
            updated_at=ts,
        ),
        # 2. Electronics & BOM (All 15 PDF inventory items + 3 doc-required consumables)
        _make_component(
            comp_id="bom_mg996r_servos",
            name="MG996R Standard RC Servos (180°)",
            subsystem="electronics_bom",
            status="in_progress",
            stage="on_hand_uncalibrated",
            progress_pct=40,
            owner="PLANER",
            qty=6,
            notes="PDF #1 (6x). Must be centered to 90° with servo_center.ino before mounting horns.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_pca9685_drivers",
            name="PCA9685 16-Channel I2C PWM Drivers",
            subsystem="electronics_bom",
            status="in_progress",
            stage="on_hand_unwired",
            progress_pct=40,
            owner="PLANER",
            qty=3,
            notes="PDF #2 (1 active + 2 spares). Needs 1000uF cap soldered on C2 and I2C wiring.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_arduino_nano",
            name="Arduino Nano-Compatible (USB-C)",
            subsystem="electronics_bom",
            status="completed",
            stage="spare_optional",
            progress_pct=100,
            owner="PLANER",
            qty=1,
            notes="PDF #3. Optional secondary controller; header pins currently unmounted.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_nodemcu_esp8266",
            name="LOLIN NodeMCU (ESP8266MOD)",
            subsystem="electronics_bom",
            status="in_progress",
            stage="on_hand_unflashed",
            progress_pct=40,
            owner="PLANER",
            qty=1,
            notes="PDF #4. Primary Wi-Fi controller; awaiting servo_center.ino & main firmware flash.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_relay_5v",
            name="Songle SRD-05VDC-SL-C 1-Ch 5V Relay Module",
            subsystem="electronics_bom",
            status="completed",
            stage="spare_optional",
            progress_pct=100,
            owner="PLANER",
            qty=1,
            notes="PDF #5. Optional auxiliary 5V relay module.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_psu_5v_10a",
            name="5V / 10A Metal AC-DC Switching PSU",
            subsystem="electronics_bom",
            status="in_progress",
            stage="needs_voltage_check",
            progress_pct=30,
            owner="PLANER",
            qty=1,
            notes="PDF #6. Verify 5V/10A label and trim +V ADJ to 5.0V ± 0.1V with multimeter before wiring.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_cpt_dcdc_usbc",
            name="CPT DC-DC Converter (12V->5V 3A USB-C)",
            subsystem="electronics_bom",
            status="completed",
            stage="spare_unassigned",
            progress_pct=100,
            owner="PLANER",
            qty=1,
            notes="PDF #7 (in inventory PDF, not in README BOM; auxiliary spare).",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_dc_barrel_jack",
            name="Panel-Mount DC Barrel Jack (5.5 x 2.5 mm)",
            subsystem="electronics_bom",
            status="completed",
            stage="spare_unassigned",
            progress_pct=100,
            owner="PLANER",
            qty=1,
            notes="PDF #8 (in inventory PDF, not in README BOM; auxiliary spare).",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_dupont_ribbons",
            name="Dupont Jumper-Wire Ribbons",
            subsystem="electronics_bom",
            status="completed",
            stage="on_hand",
            progress_pct=100,
            owner="PLANER",
            qty=3,
            notes="PDF #9 (3 ribbons; logic/I2C only — forbidden for 10A servo power rail).",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_cap_1000uf",
            name="Radial Electrolytic Capacitors (1000uF / 16V)",
            subsystem="electronics_bom",
            status="in_progress",
            stage="on_hand_unsoldered",
            progress_pct=40,
            owner="PLANER",
            qty=10,
            notes="PDF #10 (10 on hand). Solder 1-2 to PCA9685 C2 footprint observing polarity.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_bearings_6806",
            name="6806-2RS Sealed Ball Bearings (30x42x7 mm)",
            subsystem="electronics_bom",
            status="in_progress",
            stage="on_hand_uninstalled",
            progress_pct=50,
            owner="PLANER",
            qty=2,
            notes="PDF #11 (2x). Press into base_housing around bearing_spacer during assembly.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_m3_fasteners",
            name="M3 Screws & Nuts Assortment Kit",
            subsystem="electronics_bom",
            status="in_progress",
            stage="on_hand_unverified",
            progress_pct=40,
            owner="PLANER",
            qty=1,
            notes="PDF #12 (1 kit box; verify exact M3 screw lengths during assembly).",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_m3_heat_inserts",
            name="Brass Heat-Set Inserts + Insertion Tip",
            subsystem="electronics_bom",
            status="in_progress",
            stage="on_hand_uninstalled",
            progress_pct=40,
            owner="PLANER",
            qty=1,
            notes="PDF #13 (1 bag + tip; install into Ø4.1mm PLA holes at 200-220°C).",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_resistors",
            name="Axial Through-Hole Resistors Assortment",
            subsystem="electronics_bom",
            status="completed",
            stage="on_hand",
            progress_pct=100,
            owner="PLANER",
            qty=1,
            notes="PDF #14 (1 bag; use 220-330 ohm resistors for optional D6/D7 status LEDs).",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_leds",
            name="Through-Hole LEDs Assortment",
            subsystem="electronics_bom",
            status="completed",
            stage="on_hand",
            progress_pct=100,
            owner="PLANER",
            qty=1,
            notes="PDF #15 (1 pack; optional D6 green ready & D7 moving indicators).",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_ac_mains_cord",
            name="Grounded 3-Wire 230V AC Power Cord (with PE)",
            subsystem="electronics_bom",
            status="pending",
            stage="not_in_pdf_inventory",
            progress_pct=0,
            owner="PLANER",
            qty=1,
            notes="Required by README.md & docs/wiring.md; not shown in PDF inventory.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_power_wire_16awg",
            name="Heavy-Gauge Power Wire (16-18 AWG)",
            subsystem="electronics_bom",
            status="pending",
            stage="not_in_pdf_inventory",
            progress_pct=0,
            owner="PLANER",
            qty=1,
            notes="Required by docs/wiring.md for 5V/10A PSU-to-PCA9685 rail; not in PDF.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="bom_pla_filament",
            name="1.75 mm PLA+ Filament Spool (~300-400 g needed)",
            subsystem="electronics_bom",
            status="pending",
            stage="not_in_pdf_inventory",
            progress_pct=0,
            owner="STL",
            qty=1,
            notes="Required by docs/SETUP_AND_WORKFLOW.md for Bambu Lab P2S printing; not in PDF.",
            updated_at=ts,
        ),
        # 3. Firmware & Calibration
        _make_component(
            comp_id="fw_servo_center",
            name="Servo 90° Calibration Sketch (servo_center.ino)",
            subsystem="firmware",
            status="in_progress",
            stage="code_ready_unflashed",
            progress_pct=70,
            owner="Manager",
            qty=1,
            notes="firmware/calibration/servo_center/servo_center.ino implemented; pending upload & 6-servo 90° centering.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="fw_nodemcu_controller",
            name="Main NodeMCU Controller (nodemcu_arm_controller)",
            subsystem="firmware",
            status="in_progress",
            stage="code_ready_unflashed",
            progress_pct=70,
            owner="Manager",
            qty=1,
            notes="PlatformIO ESP8266 SoftAP Web UI + Serial JSON + 50Hz interpolation; pending upload & RobotArm-AP test.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="fw_wiring_verification",
            name="Pre-Power-On Wiring Verification (5-item checklist)",
            subsystem="firmware",
            status="pending",
            stage="awaiting_hardware",
            progress_pct=0,
            owner="PLANER",
            qty=5,
            notes="5 unchecked items in docs/wiring.md § 5 (5V/10A label, PE earth, 5.0V no-load, C2 polarity, 3V3 logic).",
            updated_at=ts,
        ),
        # 4. Software & Kinematics
        _make_component(
            comp_id="sw_kinematics_core",
            name="Analytical FK/IK & Serial JSON (software/kinematics.py)",
            subsystem="software_kinematics",
            status="completed",
            stage="verified",
            progress_pct=100,
            owner="Manager",
            qty=1,
            notes="Analytical 5-DOF FK/IK + joint limits matching main.cpp and docs/wiring.md.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="sw_kinematics_tests",
            name="Kinematics Unit Tests (software/test_kinematics.py)",
            subsystem="software_kinematics",
            status="completed",
            stage="tests_passing",
            progress_pct=100,
            owner="Manager",
            qty=7,
            notes="7 parametrized pytest cases verifying home pose, IK/FK roundtrips, unreachable errors, and Serial JSON.",
            updated_at=ts,
        ),
        # 5. Docs & Checklists
        _make_component(
            comp_id="docs_core_guides",
            name="Core Guides (README, wiring, assembly, SETUP_AND_WORKFLOW)",
            subsystem="docs_checklists",
            status="completed",
            stage="published",
            progress_pct=100,
            owner="Manager",
            qty=4,
            notes="Complete English hardware, wiring, assembly, and Bambu P2S setup guides.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="docs_project_status",
            name="Shared Coordination Board (PROJECT_STATUS.md)",
            subsystem="docs_checklists",
            status="in_progress",
            stage="needs_reconciliation",
            progress_pct=70,
            owner="Manager",
            qty=1,
            notes="16 checkboxes tracked; stale STL lines awaiting M3 reconciliation.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="docs_firebase_hosting",
            name="Firebase Hosting Target (robot-arm-5dof)",
            subsystem="docs_checklists",
            status="in_progress",
            stage="placeholder_deployed",
            progress_pct=60,
            owner="Manager",
            qty=1,
            notes=".firebaserc, firebase.json, and public/index.html configured for robot-arm-5dof.",
            updated_at=ts,
        ),
        _make_component(
            comp_id="docs_dashboard_workflow",
            name="Visual Dashboard & Continuous Sync Workflow",
            subsystem="docs_checklists",
            status="in_progress",
            stage="m1_backend_active",
            progress_pct=50,
            owner="Manager",
            qty=1,
            notes="Local HTTP server, sync_dashboard.py engine, WebGL2 STL viewer, and workflow rules.",
            updated_at=ts,
        ),
    ]


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    """Atomically write JSON via temp file in the target directory + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _compute_rollups(
    components: list[dict[str, Any]],
    stl_assets: list[dict[str, Any]],
    existing_subsystems: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    sub_map: dict[str, str] = {s["id"]: s["name"] for s in CANONICAL_SUBSYSTEMS}
    if existing_subsystems:
        for s in existing_subsystems:
            if s.get("id") and s["id"] not in sub_map:
                sub_map[s["id"]] = s.get("name") or s["id"].replace("_", " ").title()

    for comp in components:
        sid = comp["subsystem"]
        if sid not in sub_map:
            sub_map[sid] = sid.replace("_", " ").title()

    subsystems_out: list[dict[str, Any]] = []
    for sid, sname in sub_map.items():
        sub_comps = [c for c in components if c["subsystem"] == sid]
        cnt = len(sub_comps)
        pct = round(sum(float(c["progress_pct"]) for c in sub_comps) / cnt, 1) if cnt else 0.0
        subsystems_out.append(
            {
                "id": sid,
                "name": sname,
                "progress_pct": pct,
                "component_count": cnt,
            }
        )

    total_comps = len(components)
    overall_pct = (
        round(sum(float(c["progress_pct"]) for c in components) / total_comps, 1)
        if total_comps
        else 0.0
    )
    counts = {
        "total_components": total_comps,
        "completed": sum(1 for c in components if c["status"] == "completed"),
        "in_progress": sum(1 for c in components if c["status"] == "in_progress"),
        "pending": sum(1 for c in components if c["status"] == "pending"),
        "blocked": sum(1 for c in components if c["status"] == "blocked"),
        "total_stls": len(stl_assets),
        "stale_stls": sum(1 for a in stl_assets if a.get("stale_vs_scad")),
    }
    return subsystems_out, {"overall_progress_pct": overall_pct, "counts": counts}


def sync_all(
    workspace_dir: Path,
    state_file: Path | None = None,
    write_state: bool = True,
    run_tests: bool = False,
) -> dict[str, Any]:
    """Scan workspace files, reconcile with project_state.json, and return canonical state."""
    workspace_dir = Path(workspace_dir).resolve()
    target_state_file = (
        Path(state_file).resolve()
        if state_file is not None
        else workspace_dir / "dashboard" / "project_state.json"
    )
    now_iso = utc_now_iso()

    existing_state: dict[str, Any] = {}
    state_existed = target_state_file.is_file()
    if state_existed:
        try:
            existing_state = json.loads(target_state_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            existing_state = {}
            state_existed = False

    stl_dir = workspace_dir / "hardware" / "cad" / "stl"
    stl_paths = sorted(stl_dir.glob("*.stl")) if stl_dir.is_dir() else []
    disk_stl_names = {p.name for p in stl_paths}

    # Initialize or load components
    if state_existed and isinstance(existing_state.get("components"), list):
        components: list[dict[str, Any]] = [dict(c) for c in existing_state["components"]]
    else:
        defaults = build_default_components(now_iso=now_iso)
        components = [
            c for c in defaults if c.get("stl_file") is None or c["stl_file"] in disk_stl_names
        ]

    activity_log: list[dict[str, Any]] = list(
        existing_state.get("activity", {}).get("activity_log", [])
    )
    if not state_existed and not activity_log:
        activity_log.append(
            {
                "timestamp": now_iso,
                "actor": "M1",
                "summary": "Initialized canonical project_state.json from workspace scan.",
                "component": None,
            }
        )

    # Remove auto-discovered components whose STL file was deleted
    kept_components: list[dict[str, Any]] = []
    for comp in components:
        stl_name = comp.get("stl_file")
        if comp.get("auto_discovered") and stl_name and stl_name not in disk_stl_names:
            activity_log.insert(
                0,
                {
                    "timestamp": now_iso,
                    "actor": "sync_dashboard",
                    "summary": f"Removed deleted auto-discovered STL component: {stl_name}",
                    "component": comp.get("id"),
                },
            )
            continue
        if stl_name and stl_name not in disk_stl_names:
            comp["stl_url"] = None
            comp["stl_missing"] = True
        elif stl_name and stl_name in disk_stl_names:
            comp["stl_url"] = f"stl/{stl_name}"
            comp.pop("stl_missing", None)
        kept_components.append(comp)
    components = kept_components

    # Map existing components by stl_file
    comp_by_stl: dict[str, dict[str, Any]] = {
        c["stl_file"]: c for c in components if c.get("stl_file")
    }
    existing_ids = {c["id"] for c in components}

    # Build stl_assets by scanning hardware/cad/stl/*.stl only (ignores .3mf)
    stl_assets: list[dict[str, Any]] = []
    for stl_path in stl_paths:
        fname = stl_path.name
        parsed = parse_stl(stl_path)
        stl_mtime = stl_path.stat().st_mtime

        if fname in KNOWN_STL_SPECS:
            spec = KNOWN_STL_SPECS[fname]
        else:
            spec = _infer_scad_info(workspace_dir, fname)

        # Ensure component exists for every STL on disk
        matched_comp = comp_by_stl.get(fname)
        if matched_comp is None:
            new_id = spec["component_id"]
            if new_id in existing_ids:
                suffix = 2
                while f"{new_id}_{suffix}" in existing_ids:
                    suffix += 1
                new_id = f"{new_id}_{suffix}"
            existing_ids.add(new_id)
            stem = stl_path.stem
            matched_comp = _make_component(
                comp_id=new_id,
                name=stem.replace("_", " ").title(),
                subsystem="cad_print",
                status="in_progress",
                stage="stl_discovered",
                progress_pct=50,
                owner="STL",
                qty=1,
                stl_file=fname,
                scad_source=spec.get("scad_source"),
                slicer_preset=spec.get("slicer_preset"),
                notes="Auto-discovered STL asset in hardware/cad/stl/.",
                updated_at=now_iso,
                auto_discovered=True,
            )
            components.append(matched_comp)
            comp_by_stl[fname] = matched_comp
            activity_log.insert(
                0,
                {
                    "timestamp": now_iso,
                    "actor": "sync_dashboard",
                    "summary": f"Auto-discovered new STL asset: {fname}",
                    "component": new_id,
                },
            )

        dep_paths = [workspace_dir / dep for dep in spec.get("scad_deps", [])]
        existing_dep_mtimes = [dp.stat().st_mtime for dp in dep_paths if dp.is_file()]
        stale_vs_scad = bool(existing_dep_mtimes and stl_mtime < max(existing_dep_mtimes))

        stl_assets.append(
            {
                "filename": fname,
                "url": f"stl/{fname}",
                "component_id": matched_comp["id"],
                "subsystem": matched_comp["subsystem"],
                "format": parsed["format"],
                "triangles": parsed["triangles"],
                "bytes": parsed["bytes"],
                "sha256": parsed.get("sha256"),
                "bbox": parsed["bbox"],
                "valid": parsed["valid"],
                "error": parsed["error"],
                "mtime_utc": epoch_to_utc_iso(stl_mtime),
                "scad_source": spec.get("scad_source"),
                "scad_deps": spec.get("scad_deps", []),
                "part_id": spec.get("part_id"),
                "stale_vs_scad": stale_vs_scad,
                "role": spec.get("role", "printable"),
                "slicer_preset": matched_comp.get("slicer_preset", spec.get("slicer_preset")),
                "assembly_transform": spec.get("assembly_transform"),
            }
        )

    subsystems_out, project_rollup = _compute_rollups(
        components, stl_assets, existing_state.get("subsystems")
    )

    git_meta = collect_git_metadata(workspace_dir)
    checklist_summary = parse_project_status(workspace_dir / "PROJECT_STATUS.md")
    wiring_checklist = parse_wiring_checklist(workspace_dir / "docs" / "wiring.md")
    existing_kt = existing_state.get("activity", {}).get("kinematics_tests")
    kinematics_tests = check_kinematics_tests(
        workspace_dir, existing_result=existing_kt, run_tests=run_tests
    )

    # Cap activity log to recent 100 entries
    activity_log = activity_log[:100]

    state: dict[str, Any] = {
        "schema_version": 1,
        "generated_at": now_iso,
        "project": {
            "name": "Robot Arm 5-DOF + Gripper (6x MG996R)",
            "description": (
                "Desktop 5-DOF + Gripper robotic arm with 6x MG996R servos, PCA9685 PWM driver, "
                "LOLIN NodeMCU (ESP8266), parametric OpenSCAD PLA parts, and analytical FK/IK."
            ),
            "overall_progress_pct": project_rollup["overall_progress_pct"],
            "counts": project_rollup["counts"],
        },
        "subsystems": subsystems_out,
        "components": components,
        "stl_assets": stl_assets,
        "activity": {
            "git_branch": git_meta["git_branch"],
            "dirty_files": git_meta["dirty_files"],
            "recent_commits": git_meta["recent_commits"],
            "activity_log": activity_log,
            "checklist_summary": checklist_summary,
            "wiring_checklist": wiring_checklist,
            "kinematics_tests": kinematics_tests,
        },
        "workflow": {
            "state_file": "dashboard/project_state.json",
            "sync_command": (
                "C:\\Users\\evyat\\AppData\\Local\\Programs\\Python\\Python312\\python.exe "
                "dashboard/sync_dashboard.py sync"
            ),
            "static_export_command": (
                "C:\\Users\\evyat\\AppData\\Local\\Programs\\Python\\Python312\\python.exe "
                "dashboard/sync_dashboard.py export-static --out public"
            ),
            "check_command": (
                "C:\\Users\\evyat\\AppData\\Local\\Programs\\Python\\Python312\\python.exe "
                "dashboard/sync_dashboard.py check"
            ),
            "owner_rule": (
                "Update component status via sync_dashboard.py set-component (or add-activity) "
                "after every CAD export, print, firmware flash, or test run; run sync_dashboard.py sync before committing."
            ),
        },
    }

    if write_state:
        atomic_write_json(target_state_file, state)

    return state


def _load_or_init_state(workspace_dir: Path, state_file: Path) -> dict[str, Any]:
    if not state_file.is_file():
        return sync_all(workspace_dir, state_file=state_file, write_state=True, run_tests=False)
    return json.loads(state_file.read_text(encoding="utf-8"))


def set_component(
    workspace_dir: Path,
    *,
    comp_id: str,
    status: str | None = None,
    stage: str | None = None,
    progress: float | None = None,
    notes: str | None = None,
    owner: str | None = None,
    qty: int | None = None,
    stl_file: str | None = None,
    create: bool = False,
    name: str | None = None,
    subsystem: str | None = None,
    state_file: Path | None = None,
) -> dict[str, Any]:
    workspace_dir = Path(workspace_dir).resolve()
    target_state_file = (
        Path(state_file).resolve()
        if state_file is not None
        else workspace_dir / "dashboard" / "project_state.json"
    )
    if status is not None and status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{status}'. Must be one of {sorted(VALID_STATUSES)}.")
    if progress is not None and not (0.0 <= progress <= 100.0):
        raise ValueError(f"Progress must be between 0 and 100, got {progress}.")
    if qty is not None and (isinstance(qty, bool) or int(qty) < 1):
        raise ValueError(f"qty must be >= 1, got {qty}.")

    state = _load_or_init_state(workspace_dir, target_state_file)
    components: list[dict[str, Any]] = state.get("components", [])
    now_iso = utc_now_iso()

    target = next((c for c in components if c.get("id") == comp_id), None)
    if target is None:
        if not create:
            raise KeyError(f"Unknown component id: '{comp_id}' (pass --create to create it).")
        if not name or not subsystem:
            raise ValueError("--name and --subsystem are required when using --create.")
        target = _make_component(
            comp_id=comp_id,
            name=name,
            subsystem=subsystem,
            status=status or "pending",
            stage=stage or "planned",
            progress_pct=progress if progress is not None else 0.0,
            owner=owner or "Manager",
            qty=int(qty) if qty is not None else 1,
            stl_file=stl_file,
            notes=notes or "",
            updated_at=now_iso,
        )
        components.append(target)
        summary = f"Created component {comp_id} ({target['status']}, {target['progress_pct']}%)"
    else:
        changes: list[str] = []
        if status is not None:
            target["status"] = status
            changes.append(f"status={status}")
        if stage is not None:
            target["stage"] = stage
            changes.append(f"stage={stage}")
        if progress is not None:
            target["progress_pct"] = float(progress)
            changes.append(f"progress={progress}%")
        if notes is not None:
            target["notes"] = notes
            changes.append("notes updated")
        if owner is not None:
            target["owner"] = owner
            changes.append(f"owner={owner}")
        if qty is not None:
            target["qty"] = int(qty)
            changes.append(f"qty={int(qty)}")
        if stl_file is not None:
            target["stl_file"] = stl_file
            target["stl_url"] = f"stl/{stl_file}" if stl_file else None
            changes.append(f"stl_file={stl_file}")
        if name is not None:
            target["name"] = name
        if subsystem is not None:
            target["subsystem"] = subsystem
        target["updated_at"] = now_iso
        summary = f"Updated component {comp_id}: {', '.join(changes) or 'touched'}"

    activity_log = state.setdefault("activity", {}).setdefault("activity_log", [])
    activity_log.insert(
        0,
        {
            "timestamp": now_iso,
            "actor": owner or target.get("owner", "CLI"),
            "summary": summary,
            "component": comp_id,
        },
    )
    atomic_write_json(target_state_file, state)
    return sync_all(workspace_dir, state_file=target_state_file, write_state=True, run_tests=False)


def add_component(
    workspace_dir: Path,
    *,
    comp_id: str,
    name: str,
    subsystem: str,
    status: str = "pending",
    stage: str = "planned",
    progress: float = 0.0,
    owner: str = "Manager",
    qty: int = 1,
    stl_file: str | None = None,
    scad_source: str | None = None,
    slicer_preset: str | None = None,
    notes: str = "",
    state_file: Path | None = None,
) -> dict[str, Any]:
    workspace_dir = Path(workspace_dir).resolve()
    target_state_file = (
        Path(state_file).resolve()
        if state_file is not None
        else workspace_dir / "dashboard" / "project_state.json"
    )
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{status}'. Must be one of {sorted(VALID_STATUSES)}.")
    if not (0.0 <= progress <= 100.0):
        raise ValueError(f"Progress must be between 0 and 100, got {progress}.")
    if isinstance(qty, bool) or int(qty) < 1:
        raise ValueError(f"qty must be >= 1, got {qty}.")

    state = _load_or_init_state(workspace_dir, target_state_file)
    components: list[dict[str, Any]] = state.get("components", [])
    if any(c.get("id") == comp_id for c in components):
        raise ValueError(f"Component id already exists: '{comp_id}'.")

    now_iso = utc_now_iso()
    new_comp = _make_component(
        comp_id=comp_id,
        name=name,
        subsystem=subsystem,
        status=status,
        stage=stage,
        progress_pct=progress,
        owner=owner,
        qty=qty,
        stl_file=stl_file,
        scad_source=scad_source,
        slicer_preset=slicer_preset,
        notes=notes,
        updated_at=now_iso,
    )
    components.append(new_comp)
    activity_log = state.setdefault("activity", {}).setdefault("activity_log", [])
    activity_log.insert(
        0,
        {
            "timestamp": now_iso,
            "actor": owner,
            "summary": f"Added component {comp_id} ({name}) to {subsystem}",
            "component": comp_id,
        },
    )
    atomic_write_json(target_state_file, state)
    return sync_all(workspace_dir, state_file=target_state_file, write_state=True, run_tests=False)


def remove_component(
    workspace_dir: Path,
    *,
    comp_id: str,
    state_file: Path | None = None,
) -> dict[str, Any]:
    workspace_dir = Path(workspace_dir).resolve()
    target_state_file = (
        Path(state_file).resolve()
        if state_file is not None
        else workspace_dir / "dashboard" / "project_state.json"
    )
    state = _load_or_init_state(workspace_dir, target_state_file)
    components: list[dict[str, Any]] = state.get("components", [])
    idx = next((i for i, c in enumerate(components) if c.get("id") == comp_id), None)
    if idx is None:
        raise KeyError(f"Unknown component id: '{comp_id}'.")

    removed = components.pop(idx)
    now_iso = utc_now_iso()
    activity_log = state.setdefault("activity", {}).setdefault("activity_log", [])
    activity_log.insert(
        0,
        {
            "timestamp": now_iso,
            "actor": "CLI",
            "summary": f"Removed component {comp_id} ({removed.get('name', '')})",
            "component": comp_id,
        },
    )
    atomic_write_json(target_state_file, state)
    return sync_all(workspace_dir, state_file=target_state_file, write_state=True, run_tests=False)


def add_activity(
    workspace_dir: Path,
    *,
    actor: str,
    summary: str,
    component: str | None = None,
    state_file: Path | None = None,
) -> dict[str, Any]:
    workspace_dir = Path(workspace_dir).resolve()
    target_state_file = (
        Path(state_file).resolve()
        if state_file is not None
        else workspace_dir / "dashboard" / "project_state.json"
    )
    state = _load_or_init_state(workspace_dir, target_state_file)
    now_iso = utc_now_iso()
    activity_log = state.setdefault("activity", {}).setdefault("activity_log", [])
    activity_log.insert(
        0,
        {
            "timestamp": now_iso,
            "actor": actor,
            "summary": summary,
            "component": component,
        },
    )
    atomic_write_json(target_state_file, state)
    return sync_all(workspace_dir, state_file=target_state_file, write_state=True, run_tests=False)


def check_state(
    workspace_dir: Path,
    state_file: Path | None = None,
    strict_staleness: bool = False,
) -> tuple[bool, list[str], list[str]]:
    """Validate project_state.json schema, STL catalog sync, PROJECT_STATUS.md sync, and rollups."""
    workspace_dir = Path(workspace_dir).resolve()
    target_state_file = (
        Path(state_file).resolve()
        if state_file is not None
        else workspace_dir / "dashboard" / "project_state.json"
    )
    errors: list[str] = []
    warnings: list[str] = []

    if not target_state_file.is_file():
        return False, [f"State file not found: {target_state_file}"], warnings

    try:
        state = json.loads(target_state_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return False, [f"Failed to parse state JSON: {exc}"], warnings

    required_top = {
        "schema_version",
        "generated_at",
        "project",
        "subsystems",
        "components",
        "stl_assets",
        "activity",
        "workflow",
    }
    missing_top = required_top - set(state.keys())
    if missing_top:
        errors.append(f"Missing top-level keys: {sorted(missing_top)}")
        return False, errors, warnings

    # Subsystem checks
    sub_ids = {s.get("id") for s in state.get("subsystems", [])}
    canonical_ids = {s["id"] for s in CANONICAL_SUBSYSTEMS}
    missing_subs = canonical_ids - sub_ids
    if missing_subs:
        errors.append(f"Missing canonical subsystems: {sorted(missing_subs)}")

    # Component checks
    components = state.get("components", [])
    seen_ids: set[str] = set()
    req_comp = {
        "id",
        "name",
        "subsystem",
        "status",
        "stage",
        "progress_pct",
        "owner",
        "qty",
        "updated_at",
    }
    for idx, comp in enumerate(components):
        missing_c = req_comp - set(comp.keys())
        if missing_c:
            errors.append(f"Component[{idx}] missing keys: {sorted(missing_c)}")
            continue
        cid = comp["id"]
        if cid in seen_ids:
            errors.append(f"Duplicate component id: {cid}")
        seen_ids.add(cid)
        if comp["status"] not in VALID_STATUSES:
            errors.append(f"Component {cid} invalid status: {comp['status']}")
        pct = comp["progress_pct"]
        if not isinstance(pct, (int, float)) or not (0 <= pct <= 100):
            errors.append(f"Component {cid} invalid progress_pct: {pct}")

    # STL catalog & disk sync checks
    stl_dir = workspace_dir / "hardware" / "cad" / "stl"
    disk_stls = {p.name: p for p in sorted(stl_dir.glob("*.stl"))} if stl_dir.is_dir() else {}
    stl_assets = state.get("stl_assets", [])
    asset_map = {a.get("filename"): a for a in stl_assets if a.get("filename")}
    comp_stl_set = {c.get("stl_file") for c in components if c.get("stl_file")}

    for fname in sorted(disk_stls):
        stl_path = disk_stls[fname]
        if fname not in asset_map:
            errors.append(f"Uncataloged STL on disk (missing from stl_assets): {fname}")
        else:
            asset = asset_map[fname]
            if not asset.get("valid", False):
                errors.append(f"Invalid STL asset {fname}: {asset.get('error')}")
            try:
                stat_res = stl_path.stat()
            except OSError as exc:
                errors.append(f"Failed to stat STL on disk {fname}: {exc}")
                stat_res = None

            if stat_res is not None:
                live_bytes = stat_res.st_size
                live_mtime_utc = epoch_to_utc_iso(stat_res.st_mtime)
                recorded_bytes = asset.get("bytes")
                recorded_mtime_utc = asset.get("mtime_utc")
                if live_bytes != recorded_bytes:
                    errors.append(
                        f"STL byte size drift on disk for {fname}: "
                        f"state has {recorded_bytes}, disk has {live_bytes}"
                    )
                if live_mtime_utc != recorded_mtime_utc:
                    errors.append(
                        f"STL mtime drift on disk for {fname}: "
                        f"state has {recorded_mtime_utc}, disk has {live_mtime_utc}"
                    )

                live_parsed = parse_stl(stl_path)
                if not live_parsed.get("valid", False):
                    errors.append(
                        f"Live STL on disk is corrupt/invalid for {fname}: {live_parsed.get('error')}"
                    )
                elif (
                    live_parsed.get("triangles") != asset.get("triangles")
                    or live_parsed.get("format") != asset.get("format")
                ):
                    errors.append(
                        f"Live STL geometry drift on disk for {fname}: "
                        f"state has {asset.get('format')}/{asset.get('triangles')} tris, "
                        f"disk has {live_parsed.get('format')}/{live_parsed.get('triangles')} tris"
                    )
                else:
                    recorded_sha256 = asset.get("sha256")
                    live_sha256 = live_parsed.get("sha256")
                    if recorded_sha256 and live_sha256 != recorded_sha256:
                        errors.append(
                            f"STL content sha256 drift on disk for {fname}: "
                            f"state has {recorded_sha256[:12]}..., disk has {(live_sha256 or 'none')[:12]}..."
                        )

                scad_deps = asset.get("scad_deps")
                if scad_deps is None:
                    spec = (
                        KNOWN_STL_SPECS[fname]
                        if fname in KNOWN_STL_SPECS
                        else _infer_scad_info(workspace_dir, fname)
                    )
                    scad_deps = spec.get("scad_deps", [])
                dep_paths = [workspace_dir / dep for dep in scad_deps]
                existing_dep_mtimes = [dp.stat().st_mtime for dp in dep_paths if dp.is_file()]
                live_stale_vs_scad = bool(
                    existing_dep_mtimes and stat_res.st_mtime < max(existing_dep_mtimes)
                )
                if live_stale_vs_scad != bool(asset.get("stale_vs_scad")):
                    errors.append(
                        f"SCAD dependency staleness drift for {fname}: "
                        f"state has stale_vs_scad={bool(asset.get('stale_vs_scad'))}, "
                        f"disk has {live_stale_vs_scad}"
                    )
        if fname not in comp_stl_set:
            errors.append(f"Uncataloged STL on disk (no component links stl_file={fname})")

    for fname in sorted(asset_map):
        if fname not in disk_stls:
            errors.append(f"Stale stl_assets entry missing from disk: {fname}")

    for comp in components:
        sf = comp.get("stl_file")
        if sf and sf not in disk_stls:
            errors.append(f"Component {comp['id']} references missing STL: {sf}")
        if comp.get("stl_missing"):
            errors.append(f"Component {comp['id']} has stl_missing=True")

    # Staleness check
    stale_assets = [a["filename"] for a in stl_assets if a.get("stale_vs_scad")]
    if stale_assets:
        msg = f"STLs older than .scad dependencies: {', '.join(stale_assets)}"
        if strict_staleness:
            errors.append(msg)
        else:
            warnings.append(msg)

    # PROJECT_STATUS.md checkbox sync check
    live_checklist = parse_project_status(workspace_dir / "PROJECT_STATUS.md")
    recorded_checklist = state.get("activity", {}).get("checklist_summary", {})
    if (
        recorded_checklist.get("done") != live_checklist["done"]
        or recorded_checklist.get("total") != live_checklist["total"]
    ):
        errors.append(
            f"PROJECT_STATUS.md checklist drift: state has "
            f"{recorded_checklist.get('done')}/{recorded_checklist.get('total')} "
            f"but file has {live_checklist['done']}/{live_checklist['total']}"
        )

    # Rollup verification
    expected_subs, expected_proj = _compute_rollups(
        components, stl_assets, state.get("subsystems")
    )
    if state.get("subsystems") != expected_subs:
        errors.append("Subsystem rollup mismatch (re-run sync_dashboard.py sync)")
    if state.get("project", {}).get("overall_progress_pct") != expected_proj["overall_progress_pct"]:
        errors.append(
            f"Project overall_progress_pct mismatch: {state.get('project', {}).get('overall_progress_pct')} "
            f"!= {expected_proj['overall_progress_pct']}"
        )
    if state.get("project", {}).get("counts") != expected_proj["counts"]:
        errors.append("Project counts mismatch (re-run sync_dashboard.py sync)")

    return len(errors) == 0, errors, warnings


def export_static(
    workspace_dir: Path,
    out_dir: Path | None = None,
    state_file: Path | None = None,
    static_dir: Path | None = None,
    skip_tests: bool = False,
) -> dict[str, Any]:
    """Run full sync and export a self-contained static bundle (e.g., for Firebase Hosting)."""
    workspace_dir = Path(workspace_dir).resolve()
    if out_dir is None:
        out_path = (workspace_dir / "public").resolve()
    else:
        out_path = out_dir.resolve() if out_dir.is_absolute() else (workspace_dir / out_dir).resolve()

    if out_path.exists() and not out_path.is_dir():
        raise FileExistsError(f"Output path exists and is not a directory: {out_path}")

    src_static = (
        Path(static_dir).resolve()
        if static_dir is not None
        else workspace_dir / "dashboard" / "static"
    )

    state = sync_all(
        workspace_dir,
        state_file=state_file,
        write_state=True,
        run_tests=not skip_tests,
    )

    out_path.mkdir(parents=True, exist_ok=True)

    static_files_copied = 0
    if src_static.is_dir():
        for item in sorted(src_static.rglob("*")):
            if item.is_file():
                rel = item.relative_to(src_static)
                dest = out_path / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, dest)
                static_files_copied += 1

    src_stl_dir = workspace_dir / "hardware" / "cad" / "stl"
    out_stl_dir = out_path / "stl"
    out_stl_dir.mkdir(parents=True, exist_ok=True)

    src_stl_paths = sorted(src_stl_dir.glob("*.stl")) if src_stl_dir.is_dir() else []
    src_stl_names = {p.name for p in src_stl_paths}

    stls_pruned = 0
    for existing_stl in sorted(out_stl_dir.glob("*.stl")):
        if existing_stl.name not in src_stl_names:
            existing_stl.unlink()
            stls_pruned += 1

    for src_stl in src_stl_paths:
        shutil.copy2(src_stl, out_stl_dir / src_stl.name)

    static_state = dict(state)
    static_state["static_mode"] = True
    atomic_write_json(out_path / "data" / "state.json", static_state)

    assets = state.get("stl_assets", [])
    cad_payload = {
        "generated_at": state["generated_at"],
        "static_mode": True,
        "assets": assets,
        "total_triangles": sum(int(a.get("triangles", 0)) for a in assets),
        "total_bytes": sum(int(a.get("bytes", 0)) for a in assets),
        "stale_count": state["project"]["counts"]["stale_stls"],
    }
    atomic_write_json(out_path / "data" / "cad_assets.json", cad_payload)

    # Verify every referenced STL exists in <out>/stl/
    missing_exported: list[str] = []
    for asset in assets:
        fname = asset.get("filename")
        if fname and not (out_stl_dir / fname).is_file():
            missing_exported.append(fname)
    for comp in state.get("components", []):
        sf = comp.get("stl_file")
        if sf and not (out_stl_dir / sf).is_file() and sf not in missing_exported:
            missing_exported.append(sf)

    if missing_exported:
        raise RuntimeError(
            f"Exported bundle missing referenced STL(s): {', '.join(missing_exported)}"
        )

    return {
        "out_dir": str(out_path),
        "static_files_copied": static_files_copied,
        "stls_copied": len(src_stl_paths),
        "stls_pruned": stls_pruned,
        "total_components": state["project"]["counts"]["total_components"],
    }


def build_cli_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--workspace",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Workspace root directory (default: repo root)",
    )
    common.add_argument(
        "--state-file",
        type=Path,
        default=None,
        help="Path to project_state.json (default: <workspace>/dashboard/project_state.json)",
    )

    parser = argparse.ArgumentParser(
        description="Sync and validate Robot Arm 5-DOF dashboard state."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_sync = sub.add_parser("sync", parents=[common], help="Re-scan workspace and write state")
    p_sync.add_argument("--skip-tests", action="store_true", help="Skip running pytest")

    p_set = sub.add_parser("set-component", parents=[common], help="Update a component entry")
    p_set.add_argument("--id", required=True, dest="comp_id")
    p_set.add_argument("--status", choices=sorted(VALID_STATUSES))
    p_set.add_argument("--stage")
    p_set.add_argument("--progress", type=float)
    p_set.add_argument("--notes")
    p_set.add_argument("--owner")
    p_set.add_argument("--qty", type=int, default=None)
    p_set.add_argument("--stl-file")
    p_set.add_argument("--create", action="store_true")
    p_set.add_argument("--name")
    p_set.add_argument("--subsystem")

    p_add = sub.add_parser("add-component", parents=[common], help="Add a new component entry")
    p_add.add_argument("--id", required=True, dest="comp_id")
    p_add.add_argument("--name", required=True)
    p_add.add_argument("--subsystem", required=True)
    p_add.add_argument("--status", default="pending", choices=sorted(VALID_STATUSES))
    p_add.add_argument("--stage", default="planned")
    p_add.add_argument("--progress", type=float, default=0.0)
    p_add.add_argument("--owner", default="Manager")
    p_add.add_argument("--qty", type=int, default=1)
    p_add.add_argument("--stl-file", default=None)
    p_add.add_argument("--scad-source", default=None)
    p_add.add_argument("--slicer-preset", default=None)
    p_add.add_argument("--notes", default="")

    p_rm = sub.add_parser("remove-component", parents=[common], help="Remove a component entry")
    p_rm.add_argument("--id", required=True, dest="comp_id")

    p_act = sub.add_parser("add-activity", parents=[common], help="Append an activity log entry")
    p_act.add_argument("--actor", required=True)
    p_act.add_argument("--summary", required=True)
    p_act.add_argument("--component", default=None)

    p_chk = sub.add_parser("check", parents=[common], help="Validate state schema & drift")
    p_chk.add_argument(
        "--strict-staleness",
        action="store_true",
        help="Fail if any STL is older than its .scad dependencies",
    )

    p_exp = sub.add_parser(
        "export-static",
        parents=[common],
        help="Run sync and export self-contained static dashboard bundle",
    )
    p_exp.add_argument(
        "--out",
        type=Path,
        default=Path("public"),
        help="Output static bundle directory (default: <workspace>/public)",
    )
    p_exp.add_argument(
        "--static-dir",
        type=Path,
        default=None,
        help="Source static frontend directory (default: <workspace>/dashboard/static)",
    )
    p_exp.add_argument("--skip-tests", action="store_true", help="Skip running pytest")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_cli_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "sync":
            state = sync_all(
                args.workspace,
                state_file=args.state_file,
                write_state=True,
                run_tests=not args.skip_tests,
            )
            counts = state["project"]["counts"]
            print(
                f"Synced {counts['total_components']} components, "
                f"{counts['total_stls']} STLs ({counts['stale_stls']} stale), "
                f"overall {state['project']['overall_progress_pct']}%."
            )
            return 0

        if args.command == "set-component":
            state = set_component(
                args.workspace,
                comp_id=args.comp_id,
                status=args.status,
                stage=args.stage,
                progress=args.progress,
                notes=args.notes,
                owner=args.owner,
                qty=args.qty,
                stl_file=args.stl_file,
                create=args.create,
                name=args.name,
                subsystem=args.subsystem,
                state_file=args.state_file,
            )
            print(
                f"Updated component '{args.comp_id}'. Overall progress: "
                f"{state['project']['overall_progress_pct']}%."
            )
            return 0

        if args.command == "add-component":
            state = add_component(
                args.workspace,
                comp_id=args.comp_id,
                name=args.name,
                subsystem=args.subsystem,
                status=args.status,
                stage=args.stage,
                progress=args.progress,
                owner=args.owner,
                qty=args.qty,
                stl_file=args.stl_file,
                scad_source=args.scad_source,
                slicer_preset=args.slicer_preset,
                notes=args.notes,
                state_file=args.state_file,
            )
            print(
                f"Added component '{args.comp_id}'. Total components: "
                f"{state['project']['counts']['total_components']}."
            )
            return 0

        if args.command == "remove-component":
            state = remove_component(
                args.workspace,
                comp_id=args.comp_id,
                state_file=args.state_file,
            )
            print(
                f"Removed component '{args.comp_id}'. Total components: "
                f"{state['project']['counts']['total_components']}."
            )
            return 0

        if args.command == "add-activity":
            add_activity(
                args.workspace,
                actor=args.actor,
                summary=args.summary,
                component=args.component,
                state_file=args.state_file,
            )
            print(f"Added activity entry by {args.actor}.")
            return 0

        if args.command == "check":
            ok, errors, warnings = check_state(
                args.workspace,
                state_file=args.state_file,
                strict_staleness=args.strict_staleness,
            )
            for w in warnings:
                print(f"WARN: {w}", file=sys.stderr)
            for e in errors:
                print(f"ERROR: {e}", file=sys.stderr)
            if ok:
                print("Check PASSED: state schema, STL catalog, checklists, and rollups are in sync.")
                return 0
            print(f"Check FAILED with {len(errors)} error(s).", file=sys.stderr)
            return 1

        if args.command == "export-static":
            res = export_static(
                args.workspace,
                out_dir=args.out,
                state_file=args.state_file,
                static_dir=args.static_dir,
                skip_tests=args.skip_tests,
            )
            print(
                f"Exported static bundle to {res['out_dir']} "
                f"({res['static_files_copied']} static file(s), "
                f"{res['stls_copied']} STL(s) copied, {res['stls_pruned']} stale STL(s) pruned)."
            )
            return 0
    except (KeyError, ValueError, RuntimeError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
