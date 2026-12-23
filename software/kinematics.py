"""Forward and inverse kinematics for the 5-DOF + Gripper MG996R robotic arm."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class ArmGeometry:
    """Link dimensions in millimeters, matched to hardware/cad/params.py."""

    base_height_mm: float = 85.0
    shoulder_len_mm: float = 120.0
    elbow_len_mm: float = 110.0
    wrist_len_mm: float = 75.0


@dataclass(frozen=True)
class JointAngles:
    """Servo angles in degrees [0..180], aligned with PCA9685 channels 0..5."""

    base: float
    shoulder: float
    elbow: float
    wrist_pitch: float
    wrist_roll: float = 90.0
    gripper: float = 90.0

    def as_list(self) -> list[float]:
        return [
            round(self.base, 2),
            round(self.shoulder, 2),
            round(self.elbow, 2),
            round(self.wrist_pitch, 2),
            round(self.wrist_roll, 2),
            round(self.gripper, 2),
        ]

    def to_serial_json(self, speed_deg_per_sec: float = 45.0) -> str:
        return json.dumps(
            {
                "cmd": "move",
                "angles": self.as_list(),
                "speed": round(speed_deg_per_sec, 1),
            }
        )


# Soft limits matching firmware/nodemcu_arm_controller/src/main.cpp
JOINT_LIMITS: Tuple[Tuple[float, float], ...] = (
    (10.0, 170.0),  # Base
    (20.0, 160.0),  # Shoulder
    (15.0, 165.0),  # Elbow
    (15.0, 165.0),  # Wrist Pitch
    (10.0, 170.0),  # Wrist Roll
    (40.0, 130.0),  # Gripper
)


def validate_limits(angles: JointAngles) -> None:
    """Raise ValueError if any joint exceeds firmware soft limits."""
    names = ("base", "shoulder", "elbow", "wrist_pitch", "wrist_roll", "gripper")
    for name, val, (lo, hi) in zip(names, angles.as_list(), JOINT_LIMITS):
        if not (lo <= val <= hi):
            raise ValueError(f"Joint '{name}'={val:.2f}° outside soft limits [{lo}°, {hi}°]")


def forward_kinematics(
    angles: JointAngles, geom: ArmGeometry = ArmGeometry()
) -> Tuple[float, float, float, float]:
    """Compute end-effector (x, y, z) in mm and tool pitch in degrees.

    Convention:
      - base = 90° points along +X (yaw = base - 90°).
      - shoulder = 90° points straight up (+Z); decreasing tilts forward (+R).
      - elbow = 90° is 90° bent forward relative to shoulder?
        Here: neutral (90°, 90°, 90°) has:
          theta1 = 90° (vertical up from +R)
          theta2 = elbow - 90° (0° = straight extension, negative = bent forward)
          theta3 = wrist_pitch - 90° (0° = straight with forearm)
    """
    yaw = math.radians(angles.base - 90.0)
    # Shoulder angle measured from horizontal +R plane: 90° servo -> 90° (up), 0° -> 0° (forward)
    q1 = math.radians(angles.shoulder)
    # Relative elbow angle: 90° servo -> 0° relative bend; <90° bends forward (clockwise)
    q2 = math.radians(angles.elbow - 90.0)
    # Relative wrist pitch: 90° servo -> 0° relative bend
    q3 = math.radians(angles.wrist_pitch - 90.0)

    a1 = q1
    a2 = a1 + q2
    a3 = a2 + q3

    r = (
        geom.shoulder_len_mm * math.cos(a1)
        + geom.elbow_len_mm * math.cos(a2)
        + geom.wrist_len_mm * math.cos(a3)
    )
    z = (
        geom.base_height_mm
        + geom.shoulder_len_mm * math.sin(a1)
        + geom.elbow_len_mm * math.sin(a2)
        + geom.wrist_len_mm * math.sin(a3)
    )
    x = r * math.cos(yaw)
    y = r * math.sin(yaw)
    return (x, y, z, math.degrees(a3))


def inverse_kinematics(
    x: float,
    y: float,
    z: float,
    tool_pitch_deg: float = 0.0,
    wrist_roll_deg: float = 90.0,
    gripper_deg: float = 90.0,
    geom: ArmGeometry = ArmGeometry(),
    check_limits: bool = True,
) -> JointAngles:
    """Analytical 3D inverse kinematics (elbow-up configuration).

    Args:
      x, y, z: Target end-effector position in mm (x >= 0 is forward).
      tool_pitch_deg: Desired gripper angle from horizontal (0° = horizontal forward, -90° = straight down).
      wrist_roll_deg: Servo angle for wrist roll.
      gripper_deg: Servo angle for gripper.
    """
    yaw_rad = math.atan2(y, x)
    base_deg = 90.0 + math.degrees(yaw_rad)

    r_tip = math.hypot(x, y)
    pitch_rad = math.radians(tool_pitch_deg)

    # Wrist pivot position (back off from tip along tool_pitch)
    r_wrist = r_tip - geom.wrist_len_mm * math.cos(pitch_rad)
    z_wrist = (z - geom.base_height_mm) - geom.wrist_len_mm * math.sin(pitch_rad)

    l1 = geom.shoulder_len_mm
    l2 = geom.elbow_len_mm
    dist_sq = r_wrist * r_wrist + z_wrist * z_wrist
    dist = math.sqrt(dist_sq)

    if dist > (l1 + l2) or dist < abs(l1 - l2) or dist < 1e-6:
        raise ValueError(
            f"Target ({x:.1f}, {y:.1f}, {z:.1f}) mm is unreachable "
            f"(wrist dist={dist:.1f} mm, range=[{abs(l1 - l2):.1f}, {l1 + l2:.1f}] mm)"
        )

    cos_q2 = (dist_sq - l1 * l1 - l2 * l2) / (2.0 * l1 * l2)
    cos_q2 = max(-1.0, min(1.0, cos_q2))

    # Elbow-up solution: q2 <= 0
    q2 = -math.acos(cos_q2)
    k1 = l1 + l2 * math.cos(q2)
    k2 = l2 * math.sin(q2)
    q1 = math.atan2(z_wrist, r_wrist) - math.atan2(k2, k1)
    q3 = pitch_rad - (q1 + q2)

    angles = JointAngles(
        base=base_deg,
        shoulder=math.degrees(q1),
        elbow=90.0 + math.degrees(q2),
        wrist_pitch=90.0 + math.degrees(q3),
        wrist_roll=wrist_roll_deg,
        gripper=gripper_deg,
    )
    if check_limits:
        validate_limits(angles)
    return angles
