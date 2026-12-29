"""One weight carried by both hands in front of the chest (goblet hold).

The dumbbell stands upright before the breastbone, its upper head cupped from below by both palms. Where it stands follows from the person's own chest
(clear of skin and clothes by ``clear`` metres, upper head at the height the exercise names); the arms are then found so that each palm lies against the lower
rim of the head and no arm sinks into the trunk, and the fingers close until their skin meets it. Nothing is resized and no hand is moved into the metal.

The palm presses inward and upward; how the weight is shared between friction and support is not computed."""
from __future__ import annotations

import math

import numpy as np

from .clearance import ARM_PRESS, Clearance
from .grip import FINGERS, GripSolver, HandModel
from .rotations import to_quat_wxyz

BOTH = "both"
START = {"elevation": 28.0, "plane": 55.0, "crease": 0.0, "elbow_flexion": 128.0, "palm": -35.0, "wrist_extension": 35.0}
STEP = {"elevation": 1.0, "plane": 1.0, "crease": 1.0, "elbow_flexion": 1.0, "palm": 1.0, "wrist_extension": 1.0}
# where a joint is at ease (middle, half width); outside it costs. Choices, not measurements.
EASE = {"elevation": (30, 20), "plane": (60, 35), "crease": (0, 40), "elbow_flexion": (125, 15), "palm": (-40, 40), "wrist_extension": (35, 25)}
OPEN = {"mcp": -5.0, "pip": 6.0, "dip": 3.0}
SHUT = {"mcp": 80.0, "pip": 60.0, "dip": 35.0}
GIVE = 0.0015                    # metres the palm's skin gives way


def held_by_both(definition):
    return next((e for e in definition.get("equipment", []) if e.get("hand") == BOTH), None)


MOST = 0.45                      # of the way from open to shut: a finger that misses the metal does not curl up on its own


def _together(close, step=0.12):
    """Fingers lie side by side: none closes much further than its neighbour."""
    v = [close[d] for d in FINGERS]
    for _ in v:
        v = [min([v[i]] + [v[j] + step for j in (i - 1, i + 1) if 0 <= j < len(v)]) for i in range(len(v))]
    return dict(zip(FINGERS, v))


class GobletHold:
    def __init__(self, sk, chain, evaluator, pkg, solid, spec):
        self.sk, self.chain, self.solid, self.spec = sk, chain, solid, spec
        me = pkg.body
        rest = me.with_keys(evaluator.static_values(me))
        self.hand = {s: HandModel(pkg, sk, s, chain.side[s], rest, me.tris, joints="skin") for s in "RL"}
        up, fw = np.asarray(sk.up, float), np.asarray(sk.forward, float)
        aside = np.cross(up, fw)
        gh = [chain.side[s]["M"].T @ chain.side[s]["gh"] for s in "RL"]
        mid = (gh[0] + gh[1]) / 2
        w = (solid.total / 2 - solid.half)
        c = mid - (mid @ fw) * fw + up * (float(spec.get("head_below_shoulder", 0.05)) * -1 - solid.half - w / 2)
        arms = {sk.side_bone(b, s) for s in "RL" for b in ("upperarm", "forearm", "forearm_tw0", "forearm_tw1", "hand")}
        X = []
        for m in pkg.meshes:                                     # trunk, neck, head and clothes: what the weight must stay clear of
            lead = m.dominant_bone()
            own = lambda i: i >= 0 and pkg.order[i] not in arms and not any(pkg.order[i].startswith(q) for q in ("thumb", "index", "middle", "ring", "pinky", "metacarpal"))
            X.append(m.with_keys(evaluator.static_values(m))[np.array([own(i) for i in lead]) & ~m.hidden_vertices()])
        X = np.vstack(X)
        self.R = np.column_stack([np.cross(aside, up), aside, up])                                                # flat sides of the head face the palms
        lo, hi = 0.0, 0.6
        near = X[(np.abs((X - c) @ aside) < 0.2) & (np.abs((X - c) @ up) < 0.35)]
        for _ in range(40):
            m = (lo + hi) / 2
            lo, hi = (lo, m) if solid.sdf((near - c - m * fw) @ self.R).min() > float(spec.get("clear", 0.015)) else (m, hi)
        self.c = c + hi * fw
        self.aside = aside
        self.arm = {}                                            # skin of the arms that must not sink into the trunk, as carried by its bone
        near = Clearance(pkg, sk, evaluator, {})
        room, lead = near.depth({}) or {}, me.dominant_bone()
        for s, (V, at) in room.items():
            thin = np.arange(0, len(V), max(len(V) // 400, 1))
            name = np.array([pkg.order[i] for i in lead[near.arm[s][thin]]])
            V, self.arm[s] = V[thin], []
            for b in ("upperarm", "forearm", "forearm_tw0", "forearm_tw1"):      # the lower half of the forearm rolls with the palm
                n = sk.side_bone(b, s)
                m = name == n if b != "upperarm" else np.char.startswith(name, "upperarm")
                if m.any():
                    R = chain.rest[n]
                    self.arm[s].append((n, (V[m] - R[:3, 3]) @ R[:3, :3], at))

    def _sunk(self, s, q):
        """Millimetres the deepest point of the arm's skin lies in the trunk, beyond what soft flesh gives way."""
        if not self.arm.get(s):
            return 0.0
        world, heads, _ = self.chain.reach(s, q["elbow_flexion"], q["elevation"], q["plane"], q["crease"], palm=q["palm"], wrist_extension=q["wrist_extension"])
        return max(0.0, max(1000 * (float(at(np.asarray(heads[n], float) + V @ np.asarray(world[n])[:3, :3].T).max()) - ARM_PRESS) for n, V, at in self.arm[s]))

    def _place(self, s, q, P):
        """Points of the hand (hand frame) and its palm direction in the axes of the dumbbell."""
        world, _, info = self.chain.reach(s, q["elbow_flexion"], q["elevation"], q["plane"], q["crease"], palm=q["palm"], wrist_extension=q["wrist_extension"])
        d, b = self.chain.side[s], self.sk.side_bone("hand", s)
        A = world[b] @ self.chain.rest[b][:3, :3].T @ d["M"].T @ d["hand"]
        o = (np.asarray(info["wjc"], float) - self.c)
        return (o + P @ A.T) @ self.R, self.R.T @ A, d["M"] @ np.asarray(world[self.sk.side_bone("forearm", s)] @ self.chain.rest[self.sk.side_bone("forearm", s)][:3, :3].T @ d["M"].T @ d["f"])

    def _digits(self, s, close):
        h = self.hand[s]
        a = {**{f"{d}_{j}": OPEN[j] + (SHUT[j] - OPEN[j]) * close[d] for d in FINGERS for j in OPEN}, **{f"{d}_spread": 0.0 for d in FINGERS},
             "thumb_flex": 0.0, "thumb_out": 0.0, "thumb_roll": 0.0, "thumb_mcp": 0.0, "thumb_ip": 0.0}
        return GripSolver.angles(h, a)

    def solve(self):
        """{"R"/"L": the arm in the words of a key pose}, and the fingers in ``self.grip``."""
        out, self.grip, self.record = {}, {}, {}
        for s in "RL":
            h, k = self.hand[s], list(START)
            sign = float(np.sign((self.chain.side[s]["M"].T @ self.chain.side[s]["gh"] - self.c) @ self.aside))
            palm = h.P[h.palm]
            L = h.head["middle_1"][0]
            pc = palm[(palm[:, 0] > 0.45 * L) & (palm[:, 0] < 0.95 * L)].mean(0)
            tilt = math.radians(float(self.spec.get("palm_up", 40)))
            n = np.array([0.0, -sign * math.cos(tilt), math.sin(tilt)])                                           # the palm pushes inward and up
            a, z0 = self.solid.heads[0].a if hasattr(self.solid.heads[0], "a") else self.solid.R, self.solid.half
            rim = np.array([0.0, sign * a, z0]) + np.array([0.0, -sign * 0.004, 0.004])
            q, close = np.array([START[j] for j in k]), {d: 0.0 for d in FINGERS}
            back = 0.0                                           # how far the palm is drawn back so that the skin only just gives way
            for turn in range(6):
                P = h.positions(h.motions(self._digits(s, close)))
                body = np.where(h.dom == 0)[0]

                def res(x, P=P, rim=rim - back * n):
                    v = dict(zip(k, x))
                    X, A, f = self._place(s, v, np.vstack([P, pc[None]]))
                    deep = np.maximum(-self.solid.sdf(X[:-1][body]) - GIVE, 0) * 1000
                    at = X[-1] - rim
                    r = [*(1000 * (at - (at @ n) * n) / 6), 1000 * float(np.clip(at @ n, -1, 1) + 0.0) / 4, *(3.0 * (-A[:, 2] - n)), 1.2 * math.sqrt(float((deep ** 2).mean())) * 4]
                    r += [0.5 * float(np.sign(x[i] - EASE[j][0]) * max(abs(x[i] - EASE[j][0]) - EASE[j][1], 0)) / 5 + 0.08 * (x[i] - EASE[j][0]) / EASE[j][1] for i, j in enumerate(k)]
                    return np.array(r + [0.4 * self._sunk(s, v)])
                lam, r = 1.0, res(q)
                for _ in range(40):
                    J = np.column_stack([(res(q + 0.2 * np.eye(len(k))[i]) - r) / 0.2 for i in range(len(k))])
                    d = np.linalg.solve(J.T @ J + lam * 1e-2 * np.eye(len(k)), -J.T @ r)
                    new = q + np.clip(d, -12, 12)
                    rn = res(new)
                    if rn @ rn < r @ r:
                        done = np.abs(new - q).max() < 1e-3
                        q, r, lam = new, rn, lam / 3
                        if done:
                            break
                    else:
                        lam *= 5
                        if lam > 1e8:
                            break
                v = dict(zip(k, q))
                for d in FINGERS:                                # each finger closes until its skin meets the metal
                    own = np.where(np.isin(h.dom, [h.names.index(f"{d}_{j}") + 1 for j in (1, 2, 3)]))[0]

                    def deep(c):
                        Q = h.positions(h.motions(self._digits(s, {**close, d: c})))[own]
                        return float(self.solid.sdf(self._place(s, v, Q)[0]).min())
                    close[d] = 0.0
                    for c in np.arange(0.0, MOST + 0.01, 0.03):
                        if deep(c) < -0.0005:
                            break
                        close[d] = float(c)
                close = _together(close)
                back += max(0.0, -float(self.solid.sdf(self._place(s, v, h.positions(h.motions(self._digits(s, close))))[0]).min()) - GIVE) if turn < 5 else 0.0
            out[s] = {j: float(x) for j, x in zip(k, q)}
            ang = self._digits(s, close)
            X = self._place(s, out[s], h.positions(h.motions(ang)))[0]
            D = self.solid.sdf(X)
            self.grip[s] = {"finger_basis": {b: np.asarray(B).tolist() for b, B in h.basis(ang).items()}}
            self.record[s] = {**{j: round(x, 2) for j, x in out[s].items()}, "closed": close, "deepest_mm": round(float(-D.min() * 1000), 2), "points_touching": int((np.abs(D) < 0.003).sum()), "arm_in_trunk_mm": round(self._sunk(s, out[s]), 1), "rest": round(float(r @ r), 3)}
        return out

    def track(self, poses):
        """The dumbbell of every pose: it goes with the chest, as the arms do."""
        b, out = "spine_03", []
        inv = np.linalg.inv(self.sk.fk({})[b])
        for P in poses:
            T = P[b] @ inv
            R = T[:3, :3] @ self.R
            out.append({"centre": (T[:3, :3] @ self.c + T[:3, 3]).tolist(), "axis": R[:, 2].tolist(), "rotation": to_quat_wxyz(R)})
        return out


def check_hold(cl, stage, motion, times, extra, cov, need=10.0):
    """Two palms on one weight, measured on the final skin: contact of either hand, support from below, depth, slip, and the weight against the body."""
    from .deform import bone_share
    from .equipment_checks import equipment_pose, nearest, stage_key
    from .grip import DIGITS
    from .solids import DumbbellSolid
    e, body, sk = motion["equipment"][BOTH], stage.body, stage.sk
    solid, rows, seen, first = DumbbellSolid(e["definition"]), {}, {}, {}
    hand = {s: bone_share(body, stage.pkg, [sk.side_bone("hand", s)] + [sk.side_bone(f"{d}_0{j}", s) for d in DIGITS for j in (1, 2, 3)] +
                          [b for b in (sk.side_bone(f"metacarpal_{f}", s) for f in FINGERS) if b in stage.pkg.bone_index]) > 0.5 for s in "RL"}
    free = ~(hand["R"] | hand["L"]) & ~body.hidden_vertices()
    tris = body.tris[free[body.tris].all(1)]
    keep = [[] for _ in range(7)]
    for t in times:
        key = stage_key(stage, motion["equipment"], t)
        if key in seen:
            for k in keep:
                k.append(k[seen[key]])
            continue
        seen[key] = len(keep[0])
        c, R = equipment_pose(e, t)
        L = (stage.positions(t) - c) @ R
        d, P, row = solid.sdf(L) * 1000, stage.pose(t), []
        for s in "RL":
            H = P[sk.side_bone("hand", s)]
            rel = H[:3, :3].T @ (c - H[:3, 3])
            first.setdefault(s, rel)
            under = hand[s] & (d < 3) & (L[:, 2] < solid.half + 0.012) & (np.hypot(L[:, 0], L[:, 1]) > solid.r + 0.005)
            row += [float(-min(d[hand[s]].min(), 0)), float((d[hand[s]] < 3).sum()), float(under.sum())]
        w = nearest(solid.sdf, L, tris, d / 1000, float(d[free].min() / 1000)) * 1000
        for m in extra:
            Q = (stage.positions(t, m) - c) @ R
            w = min(w, float(solid.sdf(Q).min() * 1000))
        slip = max(float(np.linalg.norm(P[sk.side_bone("hand", s)][:3, :3].T @ (c - P[sk.side_bone("hand", s)][:3, 3]) - first[s]) * 1000) for s in "RL")
        for k, v in zip(keep, (row[0], row[3], min(row[1], row[4]), row[2], row[5], w, slip)):
            k.append(v)
    kw = {"frames": times, "layer": "two-handed hold"}
    for s, v, u in (("R", keep[0], keep[3]), ("L", keep[1], keep[4])):
        cl.series("grip.too_deep", "Hand sinking into the dumbbell", v, 2.0, 4.0, cov, side=s, region="hand", unit="mm inside at the deepest place", problem="the hand passes into the metal", **kw)
        cl.series("hold.under", "The palm supports the head from below", u, 8, 1, cov, higher_is_worse=False, side=s, region="hand", unit="skin points within 3 mm of the lower rim",
                  problem="the weight is not carried by this hand", provisional=True, **kw)
    cl.series("equipment.slip", "The weight does not slip in the hands", keep[6], 0.5, 2.0, cov, region="hand", unit="mm", problem="the weight moves against a hand", **kw)
    cl.series("equipment.body", "Dumbbell against the body", keep[5], need, 0.0, cov, higher_is_worse=False, region="body, arms, hair and clothes", unit="mm clearance", problem="the dumbbell passes into the body", **kw)
    return cl
