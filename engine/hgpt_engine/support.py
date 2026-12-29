"""Exercises done lying on something: a flat bench, and a body whose back rests on it while the feet stand on the floor.

Nothing about a particular person is written into an exercise. The person's own back decides how it lies: the buttocks and the upper back both touch the
pad (their line becomes level), the pad gives way by a few millimetres, and the hips go as far from the feet as the asked bend of the knees allows.
"""
from __future__ import annotations

import math

import numpy as np

from .body import BodyChain
from .legs import root
from .rotations import from_quat_wxyz

SINK_M = 0.008                   # how far the firm foam of a training bench gives way under the back (assumption)


class Box:
    def __init__(self, centre, half):
        self.c, self.h = np.asarray(centre, float), np.asarray(half, float)

    def sdf(self, X):
        q = np.abs(np.asarray(X, float) - self.c) - self.h
        return np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(1), 0)

    def mesh(self):
        s = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float)
        T = [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]]
        return self.c + s * self.h, np.array(T)


class BenchSolid:
    """Local frame: x across, y along the bench towards the head, z up; origin on the floor under the edge of the pad next to the hips."""

    def __init__(self, d):
        self.d = d
        w, l, h, t = (float(d[k]) for k in ("width", "length", "height", "pad"))
        self.pad = Box((0, l / 2, h - t / 2), (w / 2, l / 2, t / 2))
        post = [Box((0, y, (h - t) / 2), (0.03, 0.03, (h - t) / 2)) for y in (0.18, l - 0.18)]
        foot = [Box((0, y, 0.02), (w * 0.75, 0.03, 0.02)) for y in (0.18, l - 0.18)]
        self.parts = [self.pad, Box((0, l / 2, h - t - 0.02), (0.03, l / 2 - 0.12, 0.02)), *post, *foot]

    def sdf(self, L):
        return np.min([p.sdf(L) for p in self.parts], axis=0)

    def mesh(self, seg=0):
        P, T, n = [], [], 0
        for p in self.parts:
            a, b = p.mesh()
            P.append(a)
            T.append(b + n)
            n += len(a)
        return np.vstack(P), np.vstack(T)


def solid(definition):
    if definition.get("type") != "flat_bench":
        raise ValueError(f"unknown support {definition.get('type')!r}")
    return BenchSolid(definition)


def back_parts(mesh, order, sk):
    """Which points of the skin can lie on a pad: {"trunk": mask (pelvis to shoulder blades), "head": mask}."""
    names = {sk.bones[sk.side_bone("thigh", "R")].parent, "spine_01", "spine_02", "spine_03", *(sk.side_bone("scapula", s) for s in "RL")}
    lead, seen = mesh.dominant_bone(), ~mesh.hidden_vertices()
    return {k: np.array([i >= 0 and order[i] in q for i in lead]) & seen for k, q in (("trunk", names), ("head", {"head"}))}


def back_points(meshes, co, order, sk):
    """The same as points of the standing model, over the skin that shows and the clothes on it (``co``: positions of each mesh)."""
    parts = [{k: np.asarray(P, float)[m] for k, m in back_parts(q, order, sk).items()} for q, P in zip(meshes, co)]
    return {k: np.vstack([p[k] for p in parts]) for k in ("trunk", "head")}


def lay_hair(P, root, head, across, origin, rotation, sdf, give=0.010, step=2.0):
    """Long hair of a head that lies on a pad: nobody lies on a pony tail, it is laid over the top of the head. Returns the turn (4x4, standing model) of the hair about its root.

    ``P`` hair and ``root`` its fastening in the standing model, ``head`` the head's movement (4x4), ``across`` the axis from ear to ear; ``sdf`` distance to the support in its own
    frame ``rotation``/``origin``. The hair is turned upwards until no more than ``give`` of it presses into the pad: the smallest such turn is where it comes to lie.
    None if it is clear of the pad as it hangs, or if no turn frees it."""
    from .rotations import axis_angle
    P, root = np.asarray(P, float), np.asarray(root, float)

    def turned(a):
        G = np.eye(4)
        G[:3, :3] = axis_angle(across, a)
        G[:3, 3] = root - G[:3, :3] @ root
        return G

    def deepest(a):
        M = head @ turned(a)
        return float(sdf((P @ M[:3, :3].T + M[:3, 3] - origin) @ rotation).min())
    if deepest(0.0) >= -give:
        return None
    up = np.cross(across, P.mean(0) - root)                                          # the way that lifts the tip away from the back first
    sign = 1.0 if up @ np.array([0, 0, 1.0]) >= 0 else -1.0
    for a in np.arange(60.0, 200.0, step):
        if deepest(sign * a) >= -give:
            return turned(sign * a)
    return None


class LyingBody(BodyChain):
    """``trunk_lean`` -90 = flat on the back; ``knee_flexion`` decides how far the hips are from the feet. The weight rests on the bench, so there is no balance to solve."""

    def __init__(self, sk, legs, balance, support, back):
        super().__init__(sk, legs, balance)
        self.support, up, fw = support, np.asarray(sk.up, float), np.asarray(sk.forward, float)
        r = np.asarray(back["trunk"], float) - self.hip
        z, b = r @ up, -(r @ fw)
        span = z.max() - z.min()
        low, high = z < z.min() + 0.35 * span, z > z.min() + 0.55 * span
        i, j = (np.where(m)[0][b[m].argmax()] for m in (low, high))
        for _ in range(20):                                      # the line that touches both
            k = (b[j] - b[i]) / (z[j] - z[i])
            q = b - k * z
            i2, j2 = (np.where(m)[0][q[m].argmax()] for m in (low, high))
            if (i2, j2) == (i, j):
                break
            i, j = i2, j2
        self.tip = math.degrees(math.atan(k))                    # so much less far back than -90, and buttocks and upper back lie level
        a = math.radians(self.tip)
        self.depth = float((b * math.cos(a) - z * math.sin(a)).max())     # of the touching skin below the middle of the hips
        self.height0 = float(self.hip @ up)
        self.contact = {"buttocks_above_hips_mm": float(z[i] * 1000), "upper_back_above_hips_mm": float(z[j] * 1000), "tip_deg": self.tip, "hips_above_pad_mm": 1000 * (self.depth - SINK_M)}
        self.hips_behind = None
        self.standing["neck_extension"] = self._head_down(np.asarray(back["head"], float)) if len(back["head"]) else 0.0

    def _head_down(self, X):
        """How far the neck gives way until the back of the head lies on the pad, degrees (at most 30)."""
        up = np.asarray(self.sk.up, float)
        pad = float(self.hip @ up) - self.depth + 0.5 * SINK_M

        def above(a):
            T = self.trunk(-90.0, 0.0, a)["head"]
            return float((X @ (T[:3, :3].T @ up)).min() + T[:3, 3] @ up) - pad
        return 0.0 if above(0.0) <= 0 else 30.0 if above(30.0) > 0 else root(above, 0.0, 30.0)

    def trunk(self, lean, lumbar=0.0, neck=0.0, shift=(0.0, 0.0), extra=None):
        return super().trunk(lean + self.tip, lumbar, neck, shift, extra)

    def solve(self, q, pose_of, loads=(), extra=None):
        q = {**self.standing, **q}
        down = self.height0 - (self.balance.floor + float(self.support["height"]) + self.depth - SINK_M)

        def bend(x):
            _, _, info = self._legs(self.trunk(q["trunk_lean"], q["lumbar_flexion"], q["neck_extension"], (x, down), extra))
            return float(np.mean([info[s]["knee_flexion"] - 300 * info[s]["short_mm"] / 1000 for s in "RL"])) - q["knee_flexion"]
        x = root(bend, -0.75, -0.05)
        D = self.trunk(q["trunk_lean"], q["lumbar_flexion"], q["neck_extension"], (x, down), extra)
        world, heads, info = self._legs(D)
        for b, T in D.items():
            world[b] = T[:3, :3] @ self.rest[b][:3, :3]
        heads["pelvis"] = D["pelvis"][:3, :3] @ self.rest["pelvis"][:3, 3] + D["pelvis"][:3, 3]
        self.hips_behind = x
        rep = {"knee_flexion": float(np.mean([info[s]["knee_flexion"] for s in "RL"])), "trunk_lean": q["trunk_lean"], "pelvis_tilt": q["trunk_lean"] - q["lumbar_flexion"],
               "lumbar_flexion": q["lumbar_flexion"], "neck_extension": q["neck_extension"], "hips_forward_mm": x * 1000, "hips_down_mm": down * 1000, "lies_on": self.support["type"],
               "leg": {s: {k: v for k, v in info[s].items() if k != "knee"} for s in "RL"}}
        return world, heads, D, rep

    def place(self):
        """Where the bench stands: (origin, 3x3 local axes as columns), armature space."""
        up, fw = np.asarray(self.sk.up, float), np.asarray(self.sk.forward, float)
        edge = self.hip + fw * (self.hips_behind + float(self.support.get("beyond_hips", 0.06)))
        o = edge + up * (self.balance.floor - edge @ up)
        return o, np.column_stack([np.cross(-fw, up), -fw, up])


class RestCheck:
    """Measured on the final skin: does the body lie on the bench, neither in it nor above it, and do the weights stay clear of it?"""

    def __init__(self, stage, motion, extra=()):
        self.solid, q = solid(motion["support"]["definition"]), motion["support"]
        self.o, self.R = np.asarray(q["origin"], float), from_quat_wxyz(q["rotation"])[:3, :3]
        part = back_parts(stage.body, stage.pkg.order, stage.sk)
        up, z = np.asarray(stage.sk.up, float), stage.rest() @ np.asarray(stage.sk.up, float)
        t = z[part["trunk"]]
        lo, hi = t.min(), t.max()
        self.extra = []                                          # clothes lie between skin and pad: contact is the nearer of the two
        for m in extra:
            q, h = back_parts(m, stage.pkg.order, stage.sk)["trunk"], stage.rest(m) @ up
            self.extra.append({"buttocks": q & (h < lo + 0.35 * (hi - lo)), "upper back": q & (h > lo + 0.55 * (hi - lo))} if m.role == "garment" else {})
        self.part = {"buttocks": part["trunk"] & (z < lo + 0.35 * (hi - lo)), "upper back": part["trunk"] & (z > lo + 0.55 * (hi - lo)), "head": part["head"]}
        self.rest = ~(part["trunk"] | part["head"]) & ~stage.body.hidden_vertices()
        self.lies = (part["trunk"] | part["head"])
        self.rows = {k: [] for k in (*self.part, "inside", "limbs", "weights")}

    def _d(self, X):
        return self.solid.sdf((X - self.o) @ self.R) * 1000

    def add(self, X, others, weights):
        d, D = self._d(X), [self._d(q) for q in others]
        for k, m in self.part.items():
            self.rows[k].append(min([float(d[m].min(initial=1e3))] + [float(e[q[k]].min(initial=1e3)) for e, q in zip(D, self.extra) if k in q]))
        self.rows["inside"].append(float(max([0.0, -d[self.lies].min()] + [-e.min() for e in D])))
        self.rows["limbs"].append(float(max(-d[self.rest].min(), 0.0)))
        self.rows["weights"].append(min((float(self._d(q).min()) for q in weights), default=float("inf")))

    def repeat(self, i):
        for v in self.rows.values():
            v.append(v[i])

    def report(self, cl, times, cov):
        kw = {"frames": times, "layer": "body on the bench", "provisional": True}
        for k in self.part:
            cl.series("support.contact." + k.replace(" ", "_"), f"The {k} rest{'' if k == 'buttocks' else 's'} on the bench", np.maximum(self.rows[k], 0), 5.0, 20.0, cov, region="full body", unit="mm above the pad",
                      problem=f"the {k} hover{'' if k == 'buttocks' else 's'} above the bench", **kw)
        cl.series("support.inside", "The body does not sink into the bench", self.rows["inside"], 12.0, 25.0, cov, region="full body", unit="mm inside the pad", problem="the body passes into the bench", **kw)
        cl.series("support.limbs", "Arms and legs stay out of the bench", self.rows["limbs"], 12.0, 25.0, cov, region="full body", unit="mm inside the bench", problem="an arm or leg passes into the bench", **kw)
        if np.isfinite(self.rows["weights"]).all():
            cl.series("support.weights", "The dumbbells stay clear of the bench", self.rows["weights"], 10.0, 0.0, cov, higher_is_worse=False, region="dumbbells", unit="mm between them", problem="a dumbbell hits the bench", **kw)
