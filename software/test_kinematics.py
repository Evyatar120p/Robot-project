"""Unit tests for robotic arm forward and inverse kinematics."""

import json
import math
import pytest

from kinematics import (
    ArmGeometry,
    JointAngles,
    forward_kinematics,
    inverse_kinematics,
    validate_limits,
)


def test_home_pose_points_straight_up():
    geom = ArmGeometry()
    home = JointAngles(90, 90, 90, 90, 90, 90)
    x, y, z, pitch = forward_kinematics(home, geom)
    assert math.isclose(x, 0.0, abs_tol=1e-6)
    assert math.isclose(y, 0.0, abs_tol=1e-6)
    expected_z = geom.base_height_mm + geom.shoulder_len_mm + geom.elbow_len_mm + geom.wrist_len_mm
    assert math.isclose(z, expected_z, abs_tol=1e-6)
    assert math.isclose(pitch, 90.0, abs_tol=1e-6)


@pytest.mark.parametrize(
    "x,y,z,pitch",
    [
        (250.0, 0.0, 160.0, 0.0),
        (220.0, 80.0, 170.0, -30.0),
        (230.0, -60.0, 180.0, -15.0),
        (210.0, 40.0, 150.0, -45.0),
    ],
)
def test_ik_fk_roundtrip(x, y, z, pitch):
    geom = ArmGeometry()
    angles = inverse_kinematics(x, y, z, tool_pitch_deg=pitch, geom=geom)
    validate_limits(angles)
    fx, fy, fz, fpitch = forward_kinematics(angles, geom)
    assert math.isclose(fx, x, abs_tol=1e-3)
    assert math.isclose(fy, y, abs_tol=1e-3)
    assert math.isclose(fz, z, abs_tol=1e-3)
    assert math.isclose(fpitch, pitch, abs_tol=1e-3)


def test_unreachable_target_raises():
    with pytest.raises(ValueError, match="unreachable"):
        inverse_kinematics(500.0, 0.0, 200.0)


def test_serial_json_format():
    angles = JointAngles(90, 80, 70, 60, 90, 50)
    payload = json.loads(angles.to_serial_json(speed_deg_per_sec=40))
    assert payload["cmd"] == "move"
    assert payload["angles"] == [90, 80, 70, 60, 90, 50]
    assert payload["speed"] == 40.0
