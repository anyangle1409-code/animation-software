"""Keeps the dumbbells and the arms themselves clear of the body: the straight-arm swing that is just enough.

A key pose gives the arm in angles. The same angles that clear one person's thighs push the weight into another's, whose thighs, clothes or arms differ. So the
angles stay as written and the arms swing out from the shoulder where, and only as far as, the body is in the way:

* one direction for the whole exercise and both arms (seen from the chest, or from the room when the exercise is written that way), the one that needs least;
* the amount follows the need over time as a smooth hump: at every frame at least what is needed there, coming and going gradually;
* nothing is resized, moved in the hand or pressed flat, and an exercise that already is clear stays exactly as it was.

An arm that hangs straight down on a slim person would pass through the side of a broad one: from the lower part of the upper arm to the wrist its skin may touch the
trunk and the thighs and press a few millimetres into them, no more. Higher up, arm and trunk grow together and the flesh is solved.

The body is the model's own standing skin and clothes carried by the bones, without the arms. The final surface is measured again by :mod:`equipment_checks`."""
from __future__ import annotations

import math

import numpy as np

from .deform import apply, blend_matrices, skin_matrices
from . import meshops as mo
from .press import dumbbell_axes
from .rotations import axis_angle, unit
from .solids import DumbbellSolid

MARGIN = 0.013                                                   # metres; the check asks for 10 mm
ARM_PRESS = 0.005                                                # metres the skin of the arm may press into the trunk
ARM_FROM = 0.6                                                   # share of the upper arm, from the shoulder joint, below which it has to stay outside
CELL = 0.010                                                     # metres, grid on which the depth inside the body is looked up
MOST_DEG = 25.0                                                  # a larger swing is another exercise: the definition has to change
DIRECTIONS = tuple(range(0, 91, 15))                             # degrees: 0 = to the front, 90 = to the side
REACH = 7                                                        # frames before and after within which the swing builds up


def swing(Q, line, direction, deg):
    """The upper arm's turn ``Q`` after the whole arm was swung by ``deg`` towards ``direction``; ``line``: from the shoulder to the weight (same axes)."""
    if deg <= 0:
        return Q
    d = np.array([math.cos(math.radians(direction)), 0.0, math.sin(math.radians(direction))])
    a = np.cross(unit(line), d)
    return Q if np.linalg.norm(a) < 1e-6 else axis_angle(unit(a), deg) @ Q


def hump(need, loop=True, reach=REACH, same=None):
    """A smooth curve that is nowhere below ``need``: its largest value nearby, then evened with a window no wider than that.

    ``same``: the number of the pose each frame shows. Frames with the same pose get the same value, so that a hold stays still and the way back is the way there;
    a hold counts as one moment, so that the swing comes and goes with the movement and not with the clock."""
    need = np.asarray(need, float)
    if same is not None:
        same = np.asarray(same)
        new = np.r_[True, same[1:] != same[:-1]]
        run = np.cumsum(new) - 1                                 # the moment every frame belongs to
        shut = bool(loop and run[-1] > 0 and same[0] == same[-1])
        moment = np.where(shut & (run == run[-1]), 0, run)
        top = np.full(moment.max() + 1, -np.inf)
        np.maximum.at(top, moment, need)
        out = hump(top, loop, reach)[moment]
        most = np.zeros(int(same.max()) + 1)
        np.maximum.at(most, same, out)
        return most[same]
    n, j = len(need), np.arange(-reach, reach + 1)
    at = np.arange(n)[:, None] + j[None]
    at = at % n if loop else np.clip(at, 0, n - 1)
    k = np.cos(np.pi * j / (2 * (reach + 1))) ** 2
    return (need[at].max(1)[at] * (k / k.sum())).sum(1)


class Clearance:
    def __init__(self, pkg, sk, evaluator, definition, margin=MARGIN):
        self.sk, self.ev, self.pkg, self.margin = sk, evaluator, pkg, margin
        self.solids = {e["hand"]: DumbbellSolid(e) for e in definition.get("equipment", [])}
        arms = [sk.side_bone("upperarm", s) for s in "RL"]
        below = {b for b in pkg.order if any(a in self._line(b) for a in arms)}
        self.parts = []
        for m in pkg.meshes:
            m = pkg.mesh(m) if isinstance(m, str) else m
            lead = m.dominant_bone()
            keep = np.array([i < 0 or pkg.order[i] not in below for i in lead]) & ~m.hidden_vertices()
            if keep.any():
                self.parts.append((m, keep, m.with_keys(evaluator.static_values(m))))
        self._arms(pkg.body, arms)

    def _arms(self, m, arms):
        """The skin of each arm that has to stay outside, and the body without the arms as a closed surface (the cuts are covered)."""
        rest, lead = m.with_keys(self.ev.static_values(m)), np.array([self.pkg.order[i] if i >= 0 else "" for i in m.dominant_bone()])
        P, own = self.ev.pose({}), {b for b in self.pkg.order if any(a in self._line(b) for a in arms)}
        self.arm = {}
        for s, a in zip("RL", arms):
            g, e = (np.asarray(self.sk.landmark_world(P, f"{q}_{s}")) for q in ("GH", "EJC"))
            line = [b for b in own if a in self._line(b) and self.sk.side_bone("hand", s) not in self._line(b)]
            self.arm[s] = np.where(np.isin(lead, line) & ((rest - g) @ (e - g) > ARM_FROM * ((e - g) @ (e - g))))[0]
        self.skin, self.rest_skin = m, rest
        one = np.unique(np.round(rest, 6), axis=0, return_index=True, return_inverse=True)
        T = one[1][one[2].ravel()][m.tris[~np.isin(lead, list(own))[m.tris].all(1)]]      # points in the same place are one point: a seam is not a cut
        d = np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
        n = len(rest)
        rim = d[~np.isin(d[:, 0] * n + d[:, 1], d[:, 1] * n + d[:, 0])]
        spot = mo.pieces(np.isin(np.arange(n), rim), rim) if len(rim) else np.zeros(n, int)
        self.trunk, self.rims = T, [rim[spot[rim[:, 0]] == k] for k in np.unique(spot[rim[:, 0]])] if len(rim) else []

    def depth(self, basis):
        """{side: (skin of the arm now, how deep a point lies in the body)} for one pose; the depth is a function of positions, metres, 0 outside."""
        from scipy.ndimage import map_coordinates
        from scipy.spatial import cKDTree
        if not any(len(v) for v in self.arm.values()) or not len(self.trunk):
            return None
        X = apply(blend_matrices(self.skin, skin_matrices(self.pkg, self.ev.pose(basis))), self.rest_skin)
        V, T = X, [self.trunk]
        for r in self.rims:                                      # a lid over every cut
            T.append(np.column_stack([r[:, 1], r[:, 0], np.full(len(r), len(V))]))
            V = np.vstack([V, X[np.unique(r)].mean(0)])
        T = np.vstack(T)
        A = np.vstack([X[v] for v in self.arm.values()])
        lo, hi = np.maximum(V[T].min((0, 1)), A.min(0) - 0.2) - CELL, np.minimum(V[T].max((0, 1)), A.max(0) + 0.2) + 2 * CELL
        if (hi <= lo).any():
            return {s: (X[v], lambda Q: np.zeros(len(Q))) for s, v in self.arm.items()}
        D = np.zeros(np.ceil((hi - lo) / CELL).astype(int))
        q = np.argwhere(mo.voxel_inside(V, T, lo, CELL, D.shape))
        if len(q):
            D[tuple(q.T)] = cKDTree(X[np.unique(self.trunk)]).query(lo + CELL * q)[0]
        at = lambda Q: map_coordinates(D, ((Q - lo) / CELL).T, order=1, cval=0.0)
        return {s: (X[v], at) for s, v in self.arm.items()}

    def _line(self, b):
        out = []
        while b:
            out.append(b)
            b = self.pkg.bone_rec[b].get("parent") if isinstance(self.pkg.bone_rec, dict) else self.sk.bones[b].parent if b in self.sk.bones else None
        return out

    def body(self, basis):
        S = skin_matrices(self.pkg, self.ev.pose(basis))
        return np.vstack([apply(blend_matrices(m, S), co)[keep] for m, keep, co in self.parts])

    def free(self, s, X, centre, axis):
        """Distance from the dumbbell to the nearest point of the body, metres; negative = inside."""
        X = X[np.linalg.norm(X - centre, axis=1) < 0.35]
        return float(self.solids[s].sdf((X - centre) @ dumbbell_axes(axis, self.sk.up)).min()) if len(X) else 0.35

    def swing_needed(self, s, X, info, M, direction, arm=None):
        """Degrees of swing after which the arm is clear, and the dumbbell, moved without turning; ``M`` leads from the room into the axes of the arm.
        ``arm``: what :meth:`depth` says about this arm (None = only the dumbbell counts)."""
        g, c = np.asarray(info["gh"], float), np.asarray(info.get("handle", info["wjc"]), float)
        v = M @ (c - g)

        def at(deg):                                             # as far as the margin or further = free
            R = M.T @ swing(np.eye(3), v, direction, deg)
            room = self.free(s, X, g + R @ v, np.asarray(info["handle_axis"], float)) if s in self.solids else self.margin
            return room if arm is None or not len(arm[0]) else min(room, self.margin + ARM_PRESS - float(arm[1](g + (arm[0] - g) @ (R @ M).T).max()))
        if at(0.0) >= self.margin:
            return 0.0
        for hi in np.arange(1.0, MOST_DEG + 1.0):
            if at(hi) >= self.margin:
                lo = hi - 1.0
                for _ in range(12):
                    mid = 0.5 * (lo + hi)
                    lo, hi = (lo, mid) if at(mid) >= self.margin else (mid, hi)
                return float(hi)
        return float("inf")

    def solve(self, gen, rounds=6):
        """Gives the generator its swing over time (``gen.swing``). Returns a record, or None if nothing had to move."""
        from .exercise import ExerciseError
        gen.swing = None
        need, same = self._needs(gen, range(len(DIRECTIONS)))
        if need.max() == 0:
            return None
        worst, said = need.max(0), None
        if not np.isfinite(worst.min()):
            raise ExerciseError("the dumbbells or the arms run through the body and no swing of the arms clears them: the key poses have to change")
        for k in np.argsort(worst, kind="stable"):               # the way that needs least; another one if it leads nowhere further on
            if np.isfinite(worst[k]):
                try:
                    return self._along(gen, int(k), need[:, k], same, rounds)
                except ExerciseError as e:
                    said, gen.swing = said or e, None
        raise said

    def _needs(self, gen, ways):
        """(frames, directions) swing that is still needed in the generator's present movement, and the number of the pose every frame shows."""
        n = gen.d["frame_count"]
        seen, keys, need = {}, [], np.zeros((n, len(DIRECTIONS)))
        for f in range(n):
            basis, info = gen.solve_frame(f)
            key = tuple(np.round(np.concatenate([np.asarray(info[s][k], float) for s in "RL" for k in ("handle" if s in self.solids else "wjc", "gh")] + [np.asarray(basis[b])[:3, 3] for b in sorted(basis) if np.asarray(basis[b]).shape == (4, 4)]), 7))
            if key not in seen:
                X, arms = self.body(basis), self.depth(basis) or {}
                seen[key] = np.zeros(len(DIRECTIONS))
                for k in ways:
                    seen[key][k] = max(self.swing_needed(s, X, info[s], gen.arm_axes(s), DIRECTIONS[k], arms.get(s)) for s in "RL")
            keys.append(key)
            need[f] = seen[key]
        look = {k: i for i, k in enumerate(seen)}
        return need, np.array([look[k] for k in keys])

    def _along(self, gen, k, now, same, rounds):
        """The swing in one direction, made larger round by round until everything is clear."""
        from .exercise import ExerciseError
        loop = gen.d["timeline"][0]["start"] == gen.d["timeline"][-1]["end"]
        total, r = np.zeros(len(now)), 0
        while True:
            total = total + now                                  # small rests are left because the real arm also turns the handle a little
            most = hump(total, loop, same=same).max()
            if not most <= MOST_DEG:
                raise ExerciseError(f"the arms would have to swing out by {most:.0f} degrees to clear the body: the key poses have to change")
            gen.swing = (DIRECTIONS[k], np.round(hump(total, loop, same=same), 6))
            r += 1
            if r == rounds:
                break
            now = self._needs(gen, [k])[0][:, k]
            if now.max() < 0.05:
                break
        return {"direction_deg": DIRECTIONS[k], "largest_swing_deg": round(float(gen.swing[1].max()), 2), "frames": int((gen.swing[1] > 0.01).sum()), "margin_mm": self.margin * 1000, "rounds": r,
                "why": "the angles of the key poses would have put a dumbbell or an arm into the body"}
