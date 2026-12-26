"""Pelvis, spine and head over two planted legs, with the weight kept over the feet.

What an exercise says about the body (all from the standing pose, degrees):

* ``knee_flexion``     mean bend of both knees, 0 = straight; "standing" = as the model stands;
* ``trunk_lean``       how far the chest is tipped forward in the room;
* ``lumbar_flexion``   the part of it that the spine bends (0 = the back keeps its standing curve and everything comes from the hips);
* ``neck_extension``   how far neck and head are raised against the chest;
* ``weight_forward``   how far the weight wanders towards the toes, as a share of the foot's length (0 = it stays where it is in standing).

Where the pelvis has to be follows: the knees get the bend that is asked for and the centre of mass of body and dumbbells lies where the feet can carry it.
Those are two conditions for two unknowns (pelvis forward, pelvis down). Nothing sideways is asked: both feet stand as the model stands.
"""
from __future__ import annotations

import numpy as np

from .rotations import axis_angle, unit

# how a bend of the whole back is shared by the spine's bones (from below), and a raised head by neck and head: even, more in the loins (assumption)
SPINE = (("spine_01", 0.40), ("spine_02", 0.35), ("spine_03", 0.25))
NECK = (("neck", 0.5), ("head", 0.5))
FIELDS = ("knee_flexion", "trunk_lean", "lumbar_flexion", "neck_extension", "weight_forward")


def _about(axis, deg, point):
    X = np.eye(4)
    X[:3, :3] = axis_angle(axis, deg)
    X[:3, 3] = point - X[:3, :3] @ point
    return X


class BodyChain:
    def __init__(self, sk, legs, balance):
        """``legs``: :class:`legs.LegChain`; ``balance``: :class:`balance.Balance`."""
        self.sk, self.legs, self.balance = sk, legs, balance
        self.rest = legs.rest
        self.side_axis = unit(np.cross(sk.up, sk.forward))       # turning about it by a positive angle tips the body forward
        self.hip = (np.asarray(sk.landmark_world(self.rest, "HJCP_R")) + sk.landmark_world(self.rest, "HJCP_L")) / 2
        self.standing = {"knee_flexion": float(np.mean([legs.side[s]["bend0"] for s in "RL"])), "trunk_lean": 0.0, "lumbar_flexion": 0.0, "neck_extension": 0.0, "weight_forward": 0.0}
        self.weight0 = float(balance.centre(self.rest) @ sk.forward)
        heel, toes = balance.support()
        self.foot = (float(heel), float(toes))
        self._start = np.zeros(2)

    def trunk(self, lean, lumbar=0.0, neck=0.0, shift=(0.0, 0.0), extra=None):
        """Movement of pelvis, spine, neck and head from standing: {bone: 4x4 in armature space}. ``shift``: (forward, down) of the middle of the hips, metres.
        ``extra``: {bone: further turn against the bone below it, degrees}, for example from :mod:`upper_back`."""
        a, H = self.side_axis, lambda b: self.rest[b][:3, 3]
        T = np.eye(4)
        T[:3, 3] = np.asarray(self.sk.forward, float) * shift[0] - np.asarray(self.sk.up, float) * shift[1]
        out = {"pelvis": T @ _about(a, lean - lumbar, self.hip)}
        last = "pelvis"
        for b, k in SPINE + tuple((b, -k) for b, k in NECK):
            out[b] = out[last] @ _about(a, k * (lumbar if b.startswith("spine") else neck) + (extra or {}).get(b, 0.0), H(b))
            last = b
        return out

    def _legs(self, D):
        world, heads, info = {}, {}, {}
        for s in "RL":
            hip = D["pelvis"][:3, :3] @ self.sk.landmark_world(self.rest, f"HJCP_{s}") + D["pelvis"][:3, 3]
            w, h, info[s] = self.legs.solve(s, hip, D["pelvis"][:3, :3])
            world.update(w)
            heads.update(h)
        return world, heads, info

    def solve(self, q, pose_of, loads=(), extra=None):
        """World rotations, heads and a report for the values ``q``.

        ``pose_of(world, heads, D)``: the complete pose with arms on this trunk; ``loads``: [(share of the body's mass, function of the trunk's movement -> point)]."""
        q = {**self.standing, **q}
        fw, up = np.asarray(self.sk.forward, float), np.asarray(self.sk.up, float)
        want = self.weight0 + q["weight_forward"] * (self.foot[1] - self.foot[0])

        def at(x):
            D = self.trunk(q["trunk_lean"], q["lumbar_flexion"], q["neck_extension"], x, extra)
            world, heads, info = self._legs(D)
            for b, T in D.items():
                world[b] = T[:3, :3] @ self.rest[b][:3, :3]
            heads["pelvis"] = D["pelvis"][:3, :3] @ self.rest["pelvis"][:3, 3] + D["pelvis"][:3, 3]
            P = pose_of(world, heads, D["spine_03"])
            c = self.balance.centre(P, [(m, p(D["spine_03"])) for m, p in loads])
            # a leg that is too short counts as a negative bend, so that the search can find its way back
            bend = np.mean([info[s]["knee_flexion"] - info[s]["short_mm"] for s in "RL"])
            return np.array([c @ fw - want, np.radians(bend - q["knee_flexion"])]), (world, heads, info, D, P, c)
        x = self._start.copy()
        r, out = at(x)
        for _ in range(40):
            if np.abs(r).max() < 1e-7:
                break
            J = np.column_stack([(at(x + d)[0] - r) / 1e-5 for d in np.eye(2) * 1e-5])
            step = np.linalg.solve(J + 1e-9 * np.eye(2), -r)
            step *= min(1.0, 0.06 / max(np.abs(step).max(), 1e-12))
            for _ in range(12):
                r2, out2 = at(x + step)
                if np.linalg.norm(r2) < np.linalg.norm(r):
                    break
                step = step / 2
            x, r, out = x + step, r2, out2
        else:
            raise ValueError(f"no stand found for {q}: weight off by {r[0] * 1000:.1f} mm, knees by {np.degrees(r[1]):.1f} deg")
        self._start = x                                          # the next moment is near this one
        world, heads, info, D, P, c = out
        lo, hi = self.foot
        rep = {"knee_flexion": float(np.mean([info[s]["knee_flexion"] for s in "RL"])), "trunk_lean": q["trunk_lean"], "pelvis_tilt": q["trunk_lean"] - q["lumbar_flexion"],
               "lumbar_flexion": q["lumbar_flexion"], "neck_extension": q["neck_extension"], "hips_forward_mm": float(x[0] * 1000), "hips_down_mm": float(x[1] * 1000),
               "centre_of_mass": c.tolist(), "weight_on_foot": float((c @ fw - lo) / (hi - lo)), "leg": {s: {k: v for k, v in info[s].items() if k != "knee"} for s in "RL"}}
        return world, heads, D, rep
