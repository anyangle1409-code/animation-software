"""Corrective shapes in pose space: which shape belongs to which pose, where it stops being valid, and what it causes.

A corrective shape repairs the skin in the pose it was made for. Rigs often switch it with a single number (the total angle between two bones, the
height of the elbow). Two different poses can give the same number, and then the shape appears where it does not belong. This module

* describes an arm pose by all of its joints (:class:`ArmPose`): direction of the upper arm, its twist, the shoulder blade, the collarbone, the
  elbow and the forearm. No angle triplet is used, so there is no singular pose;
* activates shapes by nearness in that space (:class:`PoseSpace`), exactly 1 at the pose a shape was made for, exactly 0 with the arm hanging, and
  fading to 0 outside the poses it was made from, instead of guessing;
* limits how far a set of shapes may move the skin (:class:`CorrectiveSet`);
* examines the shapes a rig already has (:func:`audit_keys`): active in a pose they were not made for, pulling against each other, reacting to
  the other arm, visible in the standing pose;
* shares a measured defect out over the shapes that are active (:func:`shares`), so a shape is only blamed for what it causes.
"""
from __future__ import annotations

import itertools
import math

import numpy as np

from .isb import Frames, isb_basis
from .rotations import axis_angle, rotation_angle, rotation_between, unit

COORDS = ("direction", "twist", "blade", "collarbone", "elbow", "forearm")
SCALE = {"direction": 32.0, "twist": 45.0, "blade": 22.0, "collarbone": 18.0, "elbow": 32.0, "forearm": 60.0}      # degrees over which a shape stays valid
FULL_TWIST_FADE = (150.0, 175.0)            # upper arm turned this far from hanging: its twist from hanging loses its meaning


def _wrap(a):
    return (a + 180.0) % 360.0 - 180.0


class ArmPose:
    """One arm in one pose, relative to the ribs and to the standing pose. Both arms are described in right-arm terms."""

    __slots__ = ("direction", "twist", "blade", "collarbone", "elbow", "forearm", "swing")

    def __init__(self, direction, twist=0.0, blade=None, collarbone=None, elbow=0.0, forearm=0.0, swing=0.0):
        self.direction = unit(direction)
        self.twist, self.elbow, self.forearm, self.swing = float(twist), float(elbow), float(forearm), float(swing)
        self.blade = np.eye(3) if blade is None else np.asarray(blade, float)
        self.collarbone = np.eye(3) if collarbone is None else np.asarray(collarbone, float)

    @classmethod
    def of(cls, sk, pose, side, rest=None):
        """``rest``: Frames of the standing pose, may be passed to save time."""
        F0, F = rest or Frames(sk, sk.fk({}), side), Frames(sk, pose, side)
        h0, h = F0.thorax.T @ F0.humerus, F.thorax.T @ F.humerus
        change = lambda a: (F.thorax.T @ getattr(F, a)) @ (F0.thorax.T @ getattr(F0, a)).T
        d0, d = -h0[:, 1], -h[:, 1]                                  # along the arm, towards the elbow
        swing = rotation_between(d0, d)
        left = swing.T @ (h @ h0.T)                                  # what is left is a turn about the arm itself
        twist = math.degrees(math.atan2(float(np.dot(np.array([left[2, 1] - left[1, 2], left[0, 2] - left[2, 0], left[1, 0] - left[0, 1]]) / 2, d0)), (np.trace(left) - 1) / 2))
        e, e0 = F.elbow(), F0.elbow()
        return cls(d, twist, change("scapula"), change("clavicle"), e["flexion"], _wrap(e["pronation"] - e0["pronation"]), rotation_angle(swing))

    @property
    def elevation(self):
        return math.degrees(math.acos(float(np.clip(-self.direction[1], -1, 1))))

    @property
    def plane(self):
        return math.degrees(math.atan2(self.direction[0], self.direction[2]))

    def distance(self, other) -> np.ndarray:
        """Degrees apart in each of :data:`COORDS`."""
        lo, hi = FULL_TWIST_FADE
        w = 1 - np.clip((max(self.swing, other.swing) - lo) / (hi - lo), 0, 1)
        return np.array([math.degrees(math.acos(float(np.clip(self.direction @ other.direction, -1, 1)))), abs(_wrap(self.twist - other.twist)) * w,
                         rotation_angle(self.blade.T @ other.blade), rotation_angle(self.collarbone.T @ other.collarbone),
                         abs(self.elbow - other.elbow), abs(_wrap(self.forearm - other.forearm))])


def recipe_basis(sk, side, elevation=None, forward=0.0, elbow_inside=180.0, collarbone_lift=0.0) -> dict:
    """Bone transforms of a pose given in words, the way hand-made shapes are usually built (first-party ``shoulder_pose_lib.arm_pose``).

    The collarbone lifts everything that hangs on it; the upper arm is aimed ``elevation`` degrees from straight down in a plane ``forward`` degrees in
    front of sideways and turned about itself so that the elbow can bend towards the ceiling; the elbow opens to ``elbow_inside`` degrees. Without an
    elevation (or below 30 degrees) the upper arm keeps its resting turn and the elbow bends the way it is bent at rest.
    """
    fwd, up, lat = isb_basis(sk, side)
    n = {k: sk.side_bone(k, side) for k in ("clavicle", "scapula", "upperarm", "forearm")}
    along = lambda b: unit(sk.bones[b].rest[:3, 1])
    u0, f0 = along(n["upperarm"]), along(n["forearm"])
    h0 = unit(f0 - u0 * (f0 @ u0))                               # the way the elbow is bent at rest
    Qc = axis_angle(np.cross(lat, up), collarbone_lift)
    Qu, u = Qc, Qc @ u0
    if elevation is not None:
        e, p = math.radians(elevation), math.radians(forward)
        t = lat * math.sin(e) * math.cos(p) + fwd * math.sin(e) * math.sin(p) - up * math.cos(e)
        Qu, u = rotation_between(u, t) @ Qu, t
    h = Qu @ h0
    w = unit(h - u * (h @ u))
    if elevation is not None and elevation > 30:
        g = unit(up - u * (up @ u))
        Qu, w = axis_angle(u, math.degrees(math.atan2(float(np.cross(w, g) @ u), float(w @ g)))) @ Qu, g
    b = math.radians(180 - elbow_inside)
    Qf = rotation_between(Qu @ f0, u * math.cos(b) + w * math.sin(b)) @ Qu
    out, turn = {}, {n["clavicle"]: Qc, n["scapula"]: Qc, n["upperarm"]: Qu, n["forearm"]: Qf}
    for bone, Q in turn.items():
        R, B = sk.bones[bone].rest[:3, :3], np.eye(4)
        B[:3, :3] = R.T @ turn.get(sk.bones[bone].parent, np.eye(3)).T @ Q @ R
        out[bone] = B
    return out


def _smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def weights_of(uses=None, scale=None) -> np.ndarray:
    """1 / degrees for each of :data:`COORDS`; ``uses``: the joints that matter for a shape (an elbow shape does not care where the arm points)."""
    q = {**SCALE, **(scale or {})}
    return np.array([1.0 / q[c] if (uses is None or c in uses) and q[c] else 0.0 for c in COORDS])


class PoseSpace:
    """How much each example pose has to say in a given pose.

    Radial basis interpolation with the distance itself as kernel and weights that add up to one, the standing pose included. Along a movement this
    is a straight blend between neighbouring examples; it does not overshoot. (Gaussian and cubic kernels were tried on solved poses that had been
    left out: 5 to 200 times larger errors.) The standing pose is an example without a shape, so nothing can leak into it. Further than
    ``reach[0]`` from every example the weights fade, at ``reach[1]`` they are zero.
    """

    def __init__(self, examples, standing, uses=None, scale=None, reach=(1.0, 1.7)):
        self.examples, self.standing, self.reach = list(examples), standing, reach
        self.w = weights_of(uses, scale)
        pts = [standing] + self.examples
        n = len(pts)
        D = np.array([[self._r(a, b) for b in pts] for a in pts])
        off = D + np.eye(n) * 1e9
        if off.min() < 1e-3:
            i, j = np.unravel_index(off.argmin(), off.shape)
            raise ValueError(f"example poses {i} and {j} are the same (0 is the standing pose)")
        M = np.zeros((n + 1, n + 1))
        M[:n, :n], M[n, :n], M[:n, n] = -D, 1, 1
        self.C = np.linalg.solve(M, np.eye(n + 1)[:, :n])

    def _r(self, a, b):
        return float(np.linalg.norm(a.distance(b) * self.w))

    def weights(self, pose):
        """(weight of every example in 0..1, record). The record says how far from the examples the pose lies; nearest -1 = the standing pose."""
        r = np.array([self._r(pose, self.standing)] + [self._r(pose, e) for e in self.examples])
        a = np.clip((np.r_[-r, 1.0] @ self.C)[1:], 0, 1)
        if a.sum() > 1:
            a = a / a.sum()                                          # the shapes are complete repairs, not parts to be added up
        near = float(r.min())
        fade = 1 - float(_smooth(*self.reach, near))
        a = a * fade
        a[a < 1e-6] = 0
        return a, {"distance": round(near, 3), "inside": near <= self.reach[0], "fade": round(fade, 3), "nearest": int(r.argmin()) - 1}


class CorrectiveSet:
    """Shapes that belong to example poses. ``deltas``: (examples, vertices, 3) in metres. No vertex is ever moved further than ``limit_m``, and never
    further than the largest move any example makes at that vertex times ``slack``."""

    def __init__(self, space: PoseSpace, deltas, limit_m=0.06, slack=1.15):
        self.space, self.D, self.limit = space, np.asarray(deltas, float), limit_m
        if len(self.D) != len(space.examples):
            raise ValueError("one shape per example pose is needed")
        self.most = np.minimum(np.linalg.norm(self.D, axis=2).max(0) * slack, limit_m)

    def at(self, pose):
        a, rec = self.space.weights(pose)
        d = np.tensordot(a, self.D, 1)
        n = np.linalg.norm(d, axis=1)
        k = np.minimum(1.0, self.most / np.maximum(n, 1e-12))
        rec.update(weights=a, limited=int((k < 1 - 1e-9).sum()), largest_mm=round(float((n * k).max() * 1000), 2) if len(n) else 0.0)
        return d * k[:, None], rec


# ---------------------------------------------------------------- the shapes a rig already has
def _direction(d1, d2):
    """How two displacement fields relate where they overlap: +1 = same direction, -1 = against each other, with the shared size in millimetres."""
    n1, n2 = np.linalg.norm(d1, axis=1), np.linalg.norm(d2, axis=1)
    m = np.minimum(n1, n2)
    on = m > 2e-4
    if not on.any():
        return 0.0, 0.0, 0
    c = np.sum(d1 * d2, 1)[on] / (n1[on] * n2[on])
    return float((c * m[on]).sum() / m[on].sum()), float(m[on].max() * 1000), int(on.sum())


def audit_keys(sk, mesh, evaluator, poses, authored, tolerance=1.0, active=0.05) -> dict:
    """Examine the driven shapes of a rig over the poses of a motion.

    ``authored``: ``{key: {"side": "R"|"L"|"both", "poses": [ArmPose, ...], "why": text, "uses": coordinates or None}}``, the poses each shape was made in
    and the joints it depends on (see the model adapter).
    ``poses``: bone poses, one per frame. The value a shape has is the model's own, nothing is changed.
    """
    rest = sk.fk({})
    F0 = {s: Frames(sk, rest, s) for s in "RL"}
    here = {s: [ArmPose.of(sk, P, s, F0[s]) for P in poses] for s in "RL"}
    values = [evaluator.key_values(mesh, P) for P in poses]
    stand = evaluator.key_values(mesh, evaluator.pose({}))
    base = mesh.with_keys({})
    delta = {k: mesh.with_keys({k: 1.0}) - base for k in mesh.key_drivers}
    side_of = _sides(sk, base)
    out = {"frames": len(poses), "keys": [], "pairs": []}
    for k in sorted(mesh.key_drivers):
        v = np.array([q[k] for q in values])
        size = float(np.linalg.norm(delta[k], axis=1).max() * 1000)
        row = {"key": k, "size_mm": round(size, 2), "largest_value": round(float(v[np.abs(v).argmax()]), 4), "frame": int(np.abs(v).argmax()), "frames_active": int((np.abs(v) > active).sum()),
               "standing_value": round(float(stand[k]), 5), "standing_mm": round(abs(stand[k]) * size, 3)}
        a = authored.get(k)
        if a is not None:
            side, w = a["side"], weights_of(a.get("uses"))
            near = lambda p: min((p.distance(q) for q in a["poses"]), key=lambda d: np.linalg.norm(d * w))
            dist = {s: np.array([near(p) for p in here[s]]) for s in ("RL" if side == "both" else side)}
            r = np.min([np.linalg.norm(d * w, axis=1) for d in dist.values()], axis=0)
            on = np.abs(v) > active
            if on.any():
                i = int(np.where(on, np.abs(v) * np.maximum(r - tolerance, 0) + 1e-9 * np.abs(v), -1).argmax())
                s = min(dist, key=lambda q: np.linalg.norm(dist[q][i] * w))
                far = {c: round(float(x), 1) for c, x in zip(COORDS, dist[s][i])}
                out_of = [c for c, x in zip(COORDS, dist[s][i] * w) if x > tolerance]
                row.update(made_for=a["why"], worst_frame=i, value_there=round(float(v[i]), 4), distance=round(float(r[i]), 2), degrees_away=far, outside=out_of,
                           frames_outside=int((on & (r > tolerance)).sum()), effect_outside_mm=round(float((np.abs(v) * size * (r > tolerance)).max()), 2))
            else:
                row.update(made_for=a["why"], outside=[], frames_outside=0, note="never active in this motion")
            if side != "both":
                other = side_of == ("L" if side == "R" else "R")
                row["moves_other_side_mm"] = round(float(np.linalg.norm(delta[k][other], axis=1).max(initial=0) * 1000), 3)
        out["keys"].append(row)
    names = [r["key"] for r in out["keys"] if r["frames_active"]]
    for a, b in itertools.combinations(names, 2):
        both = np.array([abs(q[a]) * abs(q[b]) for q in values])
        f = int(both.argmax())
        if both[f] <= active * active:
            continue
        c, mm, n = _direction(delta[a] * values[f][a], delta[b] * values[f][b])
        if n and mm > 0.2:
            out["pairs"].append({"keys": [a, b], "frame": f, "agreement": round(c, 2), "shared_mm": round(mm, 2), "vertices": n,
                                 "verdict": "work against each other" if c < -0.3 else "add up" if c > 0.5 else "independent"})
    return out


def _sides(sk, P):
    x = P @ sk.anatomical_right
    return np.where(x > 0, "R", "L")


def crosstalk(sk, evaluator, mesh, basis, bones, side) -> dict:
    """Raise only one arm (``side``) and see which shapes move the skin of the other one. ``bones``: names of the arm to keep standing."""
    one = {n: b for n, b in basis.items() if n not in set(bones)}
    P = evaluator.pose(one)
    v, s0 = evaluator.key_values(mesh, P), evaluator.key_values(mesh, evaluator.pose({}))
    base = mesh.with_keys({})
    other = _sides(sk, base) == ("L" if side == "R" else "R")
    out = {}
    for k in mesh.key_drivers:
        d = float(np.linalg.norm((mesh.with_keys({k: 1.0}) - base)[other], axis=1).max(initial=0) * abs(v[k] - s0[k]) * 1000)
        if d > 0.05:
            out[k] = round(d, 2)
    return out


# ---------------------------------------------------------------- what a shape causes
def shares(names, measure) -> dict:
    """Shapley shares: how much of ``measure`` each of the switched shapes is responsible for, fairly split where they act together.

    ``measure(set_of_names_switched_on) -> number``. All combinations are evaluated (2 to the power of ``len(names)``).
    """
    names = list(names)
    if len(names) > 6:
        raise ValueError("group the shapes into at most six families first")
    val = {}
    for r in range(len(names) + 1):
        for c in itertools.combinations(names, r):
            val[frozenset(c)] = float(measure(frozenset(c)))
    n, out = len(names), {}
    for k in names:
        t = 0.0
        for c, v in val.items():
            if k not in c:
                t += math.factorial(len(c)) * math.factorial(n - len(c) - 1) / math.factorial(n) * (val[c | {k}] - v)
        out[k] = t
    none, all_ = val[frozenset()], val[frozenset(names)]
    return {"without_any": none, "with_all": all_, "share": out, "alone": {k: val[frozenset([k])] - none for k in names}, "removed_last": {k: all_ - val[frozenset(names) - {k}] for k in names},
            "best": min(val.items(), key=lambda q: q[1]), "values": {" + ".join(sorted(c)) or "none": v for c, v in val.items()}}
