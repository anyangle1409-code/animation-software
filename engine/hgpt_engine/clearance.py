"""Keeps the dumbbells clear of the body: the straight-arm swing that is just enough.

A key pose gives the arm in angles. The same angles that clear one person's thighs push the weight into another's, whose thighs, clothes or arms differ. So the
angles stay as written and the arms swing out from the shoulder where, and only as far as, the body is in the way:

* one direction for the whole exercise and both arms (seen from the chest, or from the room when the exercise is written that way), the one that needs least;
* the amount follows the need over time as a smooth hump: at every frame at least what is needed there, coming and going gradually;
* nothing is resized, moved in the hand or pressed flat, and an exercise that already is clear stays exactly as it was.

The body is the model's own standing skin and clothes carried by the bones, without the arms. The final surface is measured again by :mod:`equipment_checks`."""
from __future__ import annotations

import math

import numpy as np

from .deform import apply, blend_matrices, skin_matrices
from .press import dumbbell_axes
from .rotations import axis_angle, unit
from .solids import DumbbellSolid

MARGIN = 0.013                                                   # metres; the check asks for 10 mm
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

    def swing_needed(self, s, X, info, M, direction):
        """Degrees of swing after which the dumbbell, moved without turning, is clear; ``M`` leads from the room into the axes of the arm."""
        g, c, a = (np.asarray(info[k], float) for k in ("gh", "handle", "handle_axis"))
        v = M @ (c - g)

        def at(deg):
            return self.free(s, X, g + M.T @ (swing(np.eye(3), v, direction, deg) @ v), a)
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
        n, gen.swing = gen.d["frame_count"], None
        loop = gen.d["timeline"][0]["start"] == gen.d["timeline"][-1]["end"]
        same, first, total, direction = None, True, np.zeros(n), None
        for r in range(rounds):
            seen, keys, need = {}, [], np.zeros((n, len(DIRECTIONS)))
            for f in range(n):
                basis, info = gen.solve_frame(f)
                key = tuple(np.round(np.concatenate([np.asarray(info[s][k], float) for s in self.solids for k in ("handle", "gh")] + [np.asarray(basis[b])[:3, 3] for b in sorted(basis) if np.asarray(basis[b]).shape == (4, 4)]), 7))
                if key not in seen:
                    X = self.body(basis)
                    ways = [DIRECTIONS.index(direction)] if direction is not None else range(len(DIRECTIONS))
                    seen[key] = np.zeros(len(DIRECTIONS))
                    for k in ways:
                        seen[key][k] = max(self.swing_needed(s, X, info[s], gen.arm_axes(s), DIRECTIONS[k]) for s in self.solids)
                keys.append(key)
                need[f] = seen[key]
            if same is None:
                look = {k: i for i, k in enumerate(seen)}
                same = np.array([look[k] for k in keys])
            if direction is None:
                if need.max() == 0:
                    return None
                worst = need.max(0)
                if not np.isfinite(worst.min()):
                    raise ExerciseError("the dumbbells run through the body and no swing of the arms clears them: the key poses have to change")
                direction = DIRECTIONS[int(worst.argmin())]
            now = need[:, DIRECTIONS.index(direction)]
            if not first and now.max() < 0.05:
                break
            first, total = False, total + now                    # small rests are left because the real arm also turns the handle a little
            if hump(total, loop, same=same).max() > MOST_DEG:
                raise ExerciseError(f"the arms would have to swing out by {hump(total, loop, same=same).max():.0f} degrees to clear the body: the key poses have to change")
            gen.swing = (direction, np.round(hump(total, loop, same=same), 6))
        return {"direction_deg": direction, "largest_swing_deg": round(float(gen.swing[1].max()), 2), "frames": int((gen.swing[1] > 0.01).sum()), "margin_mm": self.margin * 1000, "rounds": r,
                "why": "the angles of the key poses would have put a dumbbell into the body"}
