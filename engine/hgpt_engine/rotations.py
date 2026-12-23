"""Rotation helpers (right-handed, column vectors, angles in degrees at the API)."""
from __future__ import annotations

import math

import numpy as np


def unit(v) -> np.ndarray:
    v = np.asarray(v, float)
    n = np.linalg.norm(v)
    if n < 1e-12:
        raise ValueError("zero-length vector")
    return v / n


def axis_angle(axis, deg: float) -> np.ndarray:
    a = unit(axis)
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    x, y, z = a
    C = 1 - c
    return np.array([[c + x * x * C, x * y * C - z * s, x * z * C + y * s],
                     [y * x * C + z * s, c + y * y * C, y * z * C - x * s],
                     [z * x * C - y * s, z * y * C + x * s, c + z * z * C]])


def rx(deg): return axis_angle((1, 0, 0), deg)
def ry(deg): return axis_angle((0, 1, 0), deg)
def rz(deg): return axis_angle((0, 0, 1), deg)


def rotation_between(a, b) -> np.ndarray:
    """Smallest rotation taking direction ``a`` onto direction ``b``."""
    a, b = unit(a), unit(b)
    v = np.cross(a, b)
    c = float(np.clip(np.dot(a, b), -1, 1))
    if np.linalg.norm(v) < 1e-10:
        if c > 0:
            return np.eye(3)
        perp = np.cross(a, [1, 0, 0])
        if np.linalg.norm(perp) < 1e-6:
            perp = np.cross(a, [0, 1, 0])
        return axis_angle(perp, 180.0)
    return axis_angle(v, math.degrees(math.atan2(np.linalg.norm(v), c)))


def frame_from_yz(y, z_hint) -> np.ndarray:
    """Right-handed frame (columns X, Y, Z) with exact Y and Z as close to ``z_hint``."""
    y = unit(y)
    x = unit(np.cross(y, z_hint))
    z = np.cross(x, y)
    return np.column_stack([x, y, z])


def frame_from_zy(z, y_hint) -> np.ndarray:
    z = unit(z)
    x = unit(np.cross(y_hint, z))
    y = np.cross(z, x)
    return np.column_stack([x, y, z])


def angle_between(a, b) -> float:
    a, b = unit(a), unit(b)
    return math.degrees(math.acos(float(np.clip(np.dot(a, b), -1, 1))))


def rotation_angle(R) -> float:
    return math.degrees(math.acos(float(np.clip((np.trace(R) - 1) / 2, -1, 1))))


# ---- Euler decompositions (intrinsic / mobile axes, R = R1(a) R2(b) R3(c)) ----

def euler_yxz(R):
    """R = Ry(a) Rx(b) Rz(c)."""
    b = math.asin(float(np.clip(-R[1, 2], -1, 1)))
    a = math.atan2(R[0, 2], R[2, 2])
    c = math.atan2(R[1, 0], R[1, 1])
    return tuple(math.degrees(t) for t in (a, b, c))


def euler_zxy(R):
    """R = Rz(a) Rx(b) Ry(c)."""
    b = math.asin(float(np.clip(R[2, 1], -1, 1)))
    a = math.atan2(-R[0, 1], R[1, 1])
    c = math.atan2(-R[2, 0], R[2, 2])
    return tuple(math.degrees(t) for t in (a, b, c))


def euler_yxy(R):
    """R = Ry(a) Rx(b) Ry(c), branch with b >= 0."""
    b = math.acos(float(np.clip(R[1, 1], -1, 1)))
    if abs(math.sin(b)) < 1e-9:
        a = 0.0
        c = math.atan2(R[0, 2], R[0, 0])
    else:
        a = math.atan2(R[0, 1], R[2, 1])
        c = math.atan2(R[1, 0], -R[1, 2])
    return tuple(math.degrees(t) for t in (a, b, c))


def compose(seq: str, angles) -> np.ndarray:
    f = {"x": rx, "y": ry, "z": rz}
    R = np.eye(3)
    for ax, ang in zip(seq.lower(), angles):
        R = R @ f[ax](ang)
    return R


def to_quat_wxyz(R) -> list[float]:
    R = np.asarray(R, float)
    t = np.trace(R)
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        q = [0.25 * s, (R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s]
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        s = math.sqrt(1.0 + R[0, 0] - R[1, 1] - R[2, 2]) * 2
        q = [(R[2, 1] - R[1, 2]) / s, 0.25 * s, (R[0, 1] + R[1, 0]) / s, (R[0, 2] + R[2, 0]) / s]
    elif R[1, 1] > R[2, 2]:
        s = math.sqrt(1.0 + R[1, 1] - R[0, 0] - R[2, 2]) * 2
        q = [(R[0, 2] - R[2, 0]) / s, (R[0, 1] + R[1, 0]) / s, 0.25 * s, (R[1, 2] + R[2, 1]) / s]
    else:
        s = math.sqrt(1.0 + R[2, 2] - R[0, 0] - R[1, 1]) * 2
        q = [(R[1, 0] - R[0, 1]) / s, (R[0, 2] + R[2, 0]) / s, (R[1, 2] + R[2, 1]) / s, 0.25 * s]
    q = np.asarray(q)
    if q[0] < 0:
        q = -q
    return (q / np.linalg.norm(q)).tolist()


def from_quat_wxyz(q) -> np.ndarray:
    w, x, y, z = unit(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def slerp(R0, R1, t: float) -> np.ndarray:
    q0, q1 = np.array(to_quat_wxyz(R0)), np.array(to_quat_wxyz(R1))
    d = float(np.dot(q0, q1))
    if d < 0:
        q1, d = -q1, -d
    if d > 0.9995:
        q = q0 + t * (q1 - q0)
    else:
        th = math.acos(d)
        q = (math.sin((1 - t) * th) * q0 + math.sin(t * th) * q1) / math.sin(th)
    return from_quat_wxyz(q)
