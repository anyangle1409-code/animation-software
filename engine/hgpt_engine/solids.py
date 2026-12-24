"""Equipment as solids with an exact signed distance: negative inside, in metres.

Local frame of a dumbbell: z along the handle, origin in the middle of the handle.
"""
from __future__ import annotations

import math

import numpy as np

from .rotations import unit


class Cylinder:
    def __init__(self, radius, half_length, centre=0.0):
        self.r, self.h, self.c = float(radius), float(half_length), float(centre)

    def sdf(self, X):
        dr = np.hypot(X[:, 0], X[:, 1]) - self.r
        dz = np.abs(X[:, 2] - self.c) - self.h
        return np.minimum(np.maximum(dr, dz), 0) + np.hypot(np.maximum(dr, 0), np.maximum(dz, 0))


class HexPrism:
    """Regular hexagon (corner radius R) along z, flat side towards -y as it stands on the floor."""

    def __init__(self, corner_radius, z0, z1):
        self.R, self.z0, self.z1 = float(corner_radius), float(z0), float(z1)
        self.a = self.R * math.cos(math.pi / 6)                  # centre to flat
        k = np.arange(6) * math.pi / 3 + math.pi / 2             # flats face +y, -y, ...
        self.n = np.column_stack([np.cos(k), np.sin(k)])

    def sdf(self, X):
        d = X[:, :2] @ self.n.T                                  # distance along every flat's normal
        i = d.argmax(1)
        n = self.n[i]
        t = np.column_stack([-n[:, 1], n[:, 0]])
        along = np.abs(np.einsum("ij,ij->i", X[:, :2], t)) - self.R / 2
        out = d[np.arange(len(X)), i] - self.a
        d2 = np.where(out > 0, np.hypot(out, np.maximum(along, 0)), out)
        dz = np.maximum(self.z0 - X[:, 2], X[:, 2] - self.z1)
        return np.minimum(np.maximum(d2, dz), 0) + np.hypot(np.maximum(d2, 0), np.maximum(dz, 0))


class DumbbellSolid:
    """Handle plus two heads. ``shape`` 'hex' or 'round' heads; every size comes from the exercise's equipment entry."""

    def __init__(self, d: dict):
        self.d = dict(d)
        half = float(d.get("clear_length", d.get("handle_length", 0.135))) / 2
        w = float(d.get("head_length", d.get("plate_width", 0.05)))
        self.half, self.r = half, float(d["handle_radius"])
        self.total = 2 * (half + w)
        self.handle = Cylinder(self.r, half)
        if d.get("shape", "round") == "hex":
            R = float(d["head_circumradius"])
            self.heads = [HexPrism(R, half, half + w), HexPrism(R, -half - w, -half)]
        else:
            R = float(d["plate_radius"])
            self.heads = [Cylinder(R, w / 2, half + w / 2), Cylinder(R, w / 2, -half - w / 2)]
        self.R = R

    def frame(self, centre, axis, up=(0, 0, 1.0)):
        """(rotation with rows = local axes, origin): X_local = R (X - centre). Flats of hex heads face up and down."""
        z = unit(np.asarray(axis, float))
        y = np.asarray(up, float) - (np.asarray(up, float) @ z) * z
        if np.linalg.norm(y) < 1e-6:
            y = np.array([1.0, 0, 0]) - z[0] * z
        y = unit(y)
        return np.vstack([np.cross(y, z), y, z]), np.asarray(centre, float)

    def local(self, X, centre, axis, up=(0, 0, 1.0)):
        R, c = self.frame(centre, axis, up)
        return (np.asarray(X, float) - c) @ R.T

    def sdf_parts(self, L):
        """(handle, heads) signed distances of local points."""
        return self.handle.sdf(L), np.minimum(self.heads[0].sdf(L), self.heads[1].sdf(L))

    def sdf(self, L):
        a, b = self.sdf_parts(L)
        return np.minimum(a, b)

    def mesh(self, seg=24):
        """Closed triangle mesh in local coordinates (for pictures, the exported file and mesh-to-mesh tests)."""
        P, T = [], []

        def prism(ring, z0, z1):
            n, o = len(ring), sum(len(q) for q in P)
            P.append(np.vstack([np.column_stack([ring, np.full(n, z0)]), np.column_stack([ring, np.full(n, z1)]), [[0, 0, z0], [0, 0, z1]]]))
            for i in range(n):
                j = (i + 1) % n
                T.extend([[o + i, o + j, o + n + j], [o + i, o + n + j, o + n + i], [o + 2 * n, o + j, o + i], [o + 2 * n + 1, o + n + i, o + n + j]])
        a = np.linspace(0, 2 * np.pi, seg, endpoint=False)
        prism(self.r * np.column_stack([np.cos(a), np.sin(a)]), -self.half, self.half)
        for h in self.heads:
            if isinstance(h, HexPrism):
                k = np.arange(6) * np.pi / 3
                prism(h.R * np.column_stack([np.cos(k), np.sin(k)]), h.z0, h.z1)
            else:
                prism(h.r * np.column_stack([np.cos(a), np.sin(a)]), h.c - h.h, h.c + h.h)
        return np.vstack(P), np.array(T)


CONTACT = {"touch": 0.002, "tolerance": 0.004}


def surface_distance(sdf, X, tris, d=None, below=0.0, step=0.001, place=False):
    """Smallest signed distance of every triangle, over its whole area and not only at its corners.

    A distance changes by at most one metre per metre, and no place in a triangle is further than its longest edge / sqrt(3)
    from a corner. So triangles that cannot reach ``below`` need no closer look; the others are sampled on a grid no wider
    than ``step``. ``d``: the distances of the points X, when they are known already. ``place``: also return where in each
    triangle that smallest distance was found, as shares of its three corners."""
    d = sdf(X) if d is None else d
    V = X[tris]
    low, at = d[tris].min(1), np.eye(3)[d[tris].argmin(1)]
    e = np.sqrt(((V - np.roll(V, 1, axis=1)) ** 2).sum(2).max(1))
    look = np.where(low - e / math.sqrt(3) < below)[0]
    k = np.clip(np.ceil(e[look] / step), 2, 60).astype(int)
    for n in np.unique(k):
        q = look[k == n]
        i, j = (a.ravel() for a in np.meshgrid(np.arange(n + 1), np.arange(n + 1)))
        m = i + j <= n
        B = np.column_stack([i[m], j[m], n - i[m] - j[m]]) / n
        s = sdf(np.einsum("bk,tkx->tbx", B, V[q]).reshape(-1, 3)).reshape(len(q), -1)
        a = s.argmin(1)
        new = s[np.arange(len(q)), a] < low[q]
        low[q[new]], at[q[new]] = s[new, a[new]], B[a[new]]
    return (low, at) if place else low


def classify(d, touch=CONTACT["touch"], tolerance=CONTACT["tolerance"]):
    """Per point: 0 clear, 1 touching (within 2 mm), 2 pressed in up to 4 mm (soft tissue gives), 3 invalid penetration."""
    d = np.asarray(d, float)
    return np.where(d > touch, 0, np.where(d >= -touch, 1, np.where(d >= -tolerance, 2, 3)))
