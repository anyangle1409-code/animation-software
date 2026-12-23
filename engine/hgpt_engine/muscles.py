"""Layer 7 - invisible muscle map.

Each muscle-tendon unit is a path: an origin, optional via points and an
insertion, each fixed to a bone, with an optional wrap sphere (the humeral
head) the path may not cut through. Points are placed on the model from its
rest landmarks and joint centres by the rules in ``data/muscle_map_v1.json``,
so the map adapts to any model that has an engine profile.

Per frame the map gives every unit's length, its length relative to rest and
its lengthening velocity; ``check_trends`` compares those with an exercise's
expected shortening / lengthening phases. Nothing here is rendered on the
character; the viewer can draw the paths as an optional overlay.

Attachment points are approximations to the anatomical attachments (for
example "deltoid tuberosity at 45 % of humeral length"); they are flagged as
estimated in the map and are not a substitute for an imaging-derived model.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .rotations import unit
from .skeleton import Skeleton

DATA = Path(__file__).resolve().parent.parent / "data"


@dataclass
class PathPoint:
    bone: str
    local: np.ndarray


@dataclass
class Muscle:
    name: str
    side: str
    points: list[PathPoint]
    wrap: dict | None           # {"bone":..., "local":..., "radius":...}
    group: str = ""


def _resolve(expr, ctx):
    """Evaluate a placement expression: a list of [weight, term] or a term.

    Terms: landmark names, joint names "J:<bone>" (bone head), "TAIL:<bone>",
    or direction offsets "fwd", "up", "lat", "med", "back", "down" with a
    length in metres (scaled by stature).
    """
    total = np.zeros(3)
    wsum = 0.0
    for item in expr:
        w, term = item
        if term in ctx["dirs"]:
            total += ctx["dirs"][term] * w * ctx["scale"]
        else:
            total += ctx["point"](term) * w
            wsum += w
    if abs(wsum - 1.0) > 1e-6:
        raise ValueError(f"point weights must sum to 1, got {wsum} in {expr}")
    return total


class MuscleMap:
    def __init__(self, skel: Skeleton, path: str | Path | None = None, stature: float = 1.82):
        self.skel = skel
        self.spec = json.loads(Path(path or DATA / "muscle_map_v1.json").read_text())
        self.muscles: list[Muscle] = []
        rest = skel.fk({})
        for side in ("R", "L"):
            lat = skel.anatomical_right if side == "R" else -skel.anatomical_right
            dirs = {"fwd": skel.forward, "back": -skel.forward, "up": skel.up, "down": -skel.up,
                    "lat": lat, "med": -lat}

            def point(term, side=side):
                if term.startswith("J:"):
                    return rest[self._bone(term[2:], side)][:3, 3]
                if term.startswith("TAIL:"):
                    n = self._bone(term[5:], side)
                    return rest[n][:3, 3] + rest[n][:3, 1] * skel.bones[n].length
                n = term if term in skel.landmarks else f"{term}_{side}"
                return skel.landmark_world(rest, n)

            ctx = {"dirs": dirs, "point": point, "scale": stature / 1.82}
            for m in self.spec["muscles"]:
                pts = []
                for p in m["path"]:
                    bone = self._bone(p["bone"], side)
                    w = _resolve(p["at"], ctx)
                    R = skel.bones[bone].rest
                    pts.append(PathPoint(bone, R[:3, :3].T @ (w - R[:3, 3])))
                wrap = None
                if "wrap" in m:
                    wb = self._bone(m["wrap"]["bone"], side)
                    wc = _resolve(m["wrap"]["at"], ctx)
                    R = skel.bones[wb].rest
                    wrap = {"bone": wb, "local": R[:3, :3].T @ (wc - R[:3, 3]),
                            "radius": m["wrap"]["radius"] * ctx["scale"]}
                self.muscles.append(Muscle(f"{m['name']}_{side}", side, pts, wrap, m.get("group", "")))
        self.rest_lengths = {m.name: self.length(m, rest)[0] for m in self.muscles}

    def _bone(self, base, side):
        sk = self.skel
        if base in sk.bones:
            return base
        n = sk.side_bone(base, side)
        if n not in sk.bones:
            raise KeyError(f"muscle map names bone {base!r}, not in skeleton")
        return n

    @staticmethod
    def _world(pose, bone, local):
        P = pose[bone]
        return P[:3, :3] @ local + P[:3, 3]

    def length(self, m: Muscle, pose):
        pts = [self._world(pose, p.bone, p.local) for p in m.points]
        if m.wrap is not None:
            c = self._world(pose, m.wrap["bone"], m.wrap["local"])
            out, L = [pts[0]], 0.0
            for a, b in zip(pts[:-1], pts[1:]):
                seg, seg_pts = _wrap_segment(a, b, c, m.wrap["radius"])
                L += seg
                out += seg_pts[1:]
            return L, out
        L = sum(float(np.linalg.norm(b - a)) for a, b in zip(pts[:-1], pts[1:]))
        return L, pts

    def evaluate(self, poses, fps):
        names = [m.name for m in self.muscles]
        L = np.array([[self.length(m, P)[0] for m in self.muscles] for P in poses])
        rel = L / np.array([self.rest_lengths[n] for n in names])
        vel = np.gradient(L, axis=0) * fps if len(poses) > 1 else np.zeros_like(L)
        return {"names": names, "length": L, "relative": rel, "velocity": vel}

    def paths(self, pose):
        return {m.name: [p.tolist() for p in self.length(m, pose)[1]] for m in self.muscles}


def _wrap_segment(a, b, c, r):
    """Shortest path a->b that does not enter the sphere (c, r). Returns (length, points)."""
    ab = b - a
    t = float(np.clip(np.dot(c - a, ab) / max(np.dot(ab, ab), 1e-12), 0, 1))
    closest = a + t * ab
    if np.linalg.norm(closest - c) >= r or np.linalg.norm(a - c) <= r or np.linalg.norm(b - c) <= r:
        return float(np.linalg.norm(ab)), [a, b]
    # work in the plane through c containing a and b
    n = np.cross(a - c, b - c)
    if np.linalg.norm(n) < 1e-12:
        n = np.cross(a - c, [1.0, 0, 0])
    n = unit(n)
    da, db = float(np.linalg.norm(a - c)), float(np.linalg.norm(b - c))
    ta = math.sqrt(da * da - r * r)
    tb = math.sqrt(db * db - r * r)
    ua, ub = unit(a - c), unit(b - c)
    # tangent points: rotate from the radial direction by acos(r/d) toward the other point
    def tangent(u, d, toward):
        ang = math.acos(r / d)
        v = unit(np.cross(n, u)) if np.dot(np.cross(n, u), toward) >= 0 else -unit(np.cross(n, u))
        return c + r * (math.cos(ang) * u + math.sin(ang) * v)
    pa = tangent(ua, da, b - a)
    pb = tangent(ub, db, a - b)
    arc_ang = math.acos(float(np.clip(np.dot(unit(pa - c), unit(pb - c)), -1, 1)))
    arc = r * arc_ang
    mids = [c + r * unit((1 - s) * unit(pa - c) + s * unit(pb - c)) for s in (0.25, 0.5, 0.75)]
    return ta + arc + tb, [a, pa] + mids + [pb, b]


def check_trends(result, timeline, expectations, threshold=0.002):
    """Compare length change over phases with the exercise's expectations.

    ``expectations``: {"phase_prefix": {"shorten": [...], "lengthen": [...]}}.
    A unit passes if its relative length changes by more than ``threshold`` in
    the expected direction between the phase's first and last frame.
    """
    names = result["names"]
    rel = result["relative"]
    out = []
    for ph in timeline:
        for prefix, exp in expectations.items():
            if not ph["name"].startswith(prefix):
                continue
            for kind, sign in (("shorten", -1), ("lengthen", 1)):
                for base in exp.get(kind, []):
                    for side in ("R", "L"):
                        n = f"{base}_{side}"
                        if n not in names:
                            out.append({"phase": ph["name"], "muscle": n, "ok": False, "reason": "not in map"})
                            continue
                        i = names.index(n)
                        dl = float(rel[ph["to"], i] - rel[ph["from"], i])
                        out.append({"phase": ph["name"], "muscle": n, "expected": kind,
                                    "relative_change": dl, "ok": dl * sign > threshold})
    return out
