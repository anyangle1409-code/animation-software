"""Layer 6 - equipment and contact.

Equipment is rigid geometry attached to a contact point on the body (a grip
centre on the hand). Geometry is described by primitives so the verifier can
measure clearances without a mesh: a dumbbell is a handle cylinder plus two
plate cylinders.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .rotations import unit


@dataclass
class Dumbbell:
    id: str
    hand: str                    # "R" or "L" (anatomical)
    mass_kg: float = 10.0
    handle_length: float = 0.135  # between the inner plate faces
    handle_radius: float = 0.016
    plate_radius: float = 0.095
    plate_width: float = 0.05

    @classmethod
    def from_def(cls, d: dict) -> "Dumbbell":
        keys = {"id", "hand", "mass_kg", "handle_length", "handle_radius", "plate_radius", "plate_width"}
        return cls(**{k: v for k, v in d.items() if k in keys})

    def plates(self, centre, axis):
        """Centres of the two plates (armature space) and the plate axis."""
        a = unit(axis)
        off = self.handle_length / 2 + self.plate_width / 2
        return [centre + a * off, centre - a * off], a

    def segment_points(self, centre, axis, n=7):
        """Sample points along the full bar (for clearance checks)."""
        a = unit(axis)
        half = self.handle_length / 2 + self.plate_width
        return [centre + a * t for t in np.linspace(-half, half, n)]


def cylinder_point_distance(c, axis, radius, half_len, p):
    """Distance from point p to a solid cylinder's surface (negative inside)."""
    a = unit(axis)
    v = np.asarray(p, float) - c
    h = float(v @ a)
    r = float(np.linalg.norm(v - h * a))
    dr, dh = r - radius, abs(h) - half_len
    if dr <= 0 and dh <= 0:
        return max(dr, dh)
    return float(np.hypot(max(dr, 0), max(dh, 0)))


def plate_plate_distance(db1: Dumbbell, c1, a1, db2: Dumbbell, c2, a2, samples=24):
    """Conservative minimum distance between the plates of two dumbbells (sampled rims)."""
    best = np.inf
    for pc1 in db1.plates(c1, a1)[0]:
        for pc2 in db2.plates(c2, a2)[0]:
            rim = _rim(pc1, a1, db1.plate_radius, samples)
            for q in rim + [pc1]:
                d = cylinder_point_distance(pc2, a2, db2.plate_radius, db2.plate_width / 2, q)
                best = min(best, d)
    return best


def _rim(c, axis, r, n):
    a = unit(axis)
    t = unit(np.cross(a, [1.0, 0, 0]) if abs(a[0]) < 0.9 else np.cross(a, [0, 1.0, 0]))
    u = np.cross(a, t)
    return [c + r * (np.cos(th) * t + np.sin(th) * u) for th in np.linspace(0, 2 * np.pi, n, endpoint=False)]
