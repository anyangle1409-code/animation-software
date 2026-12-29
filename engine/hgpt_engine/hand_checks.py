"""Is the hand really closed round the handle, and do its fingers and its thumb turn where they are attached?

``grip.closed`` looks at the whole hand at once: one finger that reaches round hides another one that stops at the front of the handle. Here every
finger is judged on its own piece of the handle, with the same limits. Its total bend is compared with hands scanned while they held cylinders.

A finger that turns about a point beside itself, and a thumb that is joined to the hand beside its own first bone, look wrong in every pose. Both are measured
in the standing skin: the middle of the finger at each joint against the axis about which the exercise turns it, and the place where the
tube of the thumb enters the hand against the line of its first bone.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .arm import ArmChain
from .checks import CheckList
from .coverage import FULL, Coverage
from .equipment_checks import equipment_pose, open_part
from .grip import DIGITS, FINGERS, HandModel
from .moments import moments
from .solids import DumbbellSolid

LIMITS = {
    "open": (120.0, 180.0),                # degrees of the handle left open: those of grip.closed
    "bend": (30.0, 50.0),                  # degrees away from the mean of the scanned hands: about 1.5 and 2.5 standard deviations of the sum of three joints
    "joint": (5.0, 10.0),                  # mm between the middle of the finger and the axis it turns about: a third and two thirds of a finger's half width
    "root": (5.0, 10.0),                   # mm between the root of the thumb and its first bone
    "pad": (0.0, 25.0),                    # degrees outside PAD_DEG
    "palm": (60.0, 35.0),                  # % of the width of the palm that lies on the handle
}
PAD_DEG = (40.0, 85.0)                     # how far the pad of a resting thumb looks away from the palm, towards the other fingers (assumption)
SLICE_M, NEAR_M = 0.007, 0.003             # half a finger along the handle; skin this near lies on it
REFERENCE = Path(__file__).resolve().parent.parent / "data" / "grip_reference_v1.json"


def expected_bend(finger, diameter_mm, ref=None):
    """Mean total bend of a finger of the scanned hands at this diameter, or None where the study was not obtained."""
    ref = ref or json.loads(REFERENCE.read_text())
    t = ref["bend_deg"].get(finger, {})
    if len(t) < 2:
        return None
    d = sorted(t, key=float)
    return float(np.interp(diameter_mm, [float(q) for q in d], [sum(v[0] for v in t[q]) for q in d]))


def turning_axis(M, c, least_deg=15.0):
    """Where a rigid motion ``M`` (4 x 4) turns: the point of its axis nearest to ``c``; None for less than ``least_deg``, where the axis says nothing."""
    R, t = M[:3, :3], M[:3, 3]
    a = np.degrees(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1)))
    if a < least_deg:
        return None
    n = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]])
    n = n / np.linalg.norm(n) if np.linalg.norm(n) > 1e-9 else np.linalg.eigh(R + R.T)[1][:, 2]
    t = t - (t @ n) * n
    return c + np.linalg.pinv(np.eye(3) - R, rcond=1e-6) @ (t - (np.eye(3) - R) @ c)


def tube_root(P, tris, own, step=0.002, wider=1.4):
    """Where the tube of a digit enters the hand, following its skin from the tip and not cutting through space, so that skin it merely passes does not count.

    ``own``: points of the digit's outer segments. The distance over the skin from the tip cuts it into rings; the tube ends where the rings become ``wider``
    than they were before. Returns (middle of the last ring, its distance from the tip over the skin)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    E = np.unique(np.sort(np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1), axis=0)
    L = np.linalg.norm(P[E[:, 0]] - P[E[:, 1]], axis=1) + 1e-9
    G = coo_matrix((np.r_[L, L], (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(len(P), len(P))).tocsr()
    far = lambda i: dijkstra(G, indices=int(i), limit=0.16)
    used = np.zeros(len(P), bool)
    used[np.unique(tris)] = True
    own = np.asarray(own)[used[own]]
    c = P[own].mean(0)
    ax = np.linalg.svd(P[own] - c, full_matrices=False)[2][0]
    ends = [own[int(((P[own] - c) @ ax * k).argmax())] for k in (1, -1)]                     # the tip is the end that has no skin beyond it
    near = [np.isin(np.where(far(e) < 0.012)[0], own).mean() for e in ends]
    d = far(ends[int(np.argmax(near))])
    a = np.where(np.isfinite(d), d, 1.0)[tris]
    rows = []
    for s in np.arange(0.008, 0.11, step):
        m = (a.min(1) <= s) & (a.max(1) > s)
        T, q = tris[m], a[m]
        if len(T) < 3:
            break
        k = np.argsort(q, axis=1)
        T, q = np.take_along_axis(T, k, 1), np.take_along_axis(q, k, 1)
        cut = lambda i, j: P[T[:, i]] + ((s - q[:, i]) / np.maximum(q[:, j] - q[:, i], 1e-12))[:, None] * (P[T[:, j]] - P[T[:, i]])
        A = cut(0, 2)
        B = np.where((q[:, 1] > s)[:, None], cut(0, 1), cut(1, 2))
        w = np.linalg.norm(A - B, axis=1)
        rows.append((s, float(w.sum()), (0.5 * (A + B) * w[:, None]).sum(0) / max(w.sum(), 1e-12)))
        if len(rows) > 6 and s > 0.03 and w.sum() > wider * np.median([r[1] for r in rows[3:]]):
            break
    r = rows[-2]
    return r[2], r[0]


class Hand:
    def __init__(self, stage, side):
        sk, me = stage.sk, stage.body
        rest = np.asarray(stage.rest(), float)
        self.sk, self.side, self.pose0 = sk, side, stage.ev.pose({})
        chain = ArmChain(sk, None).side[side]
        self.h = HandModel(stage.pkg, sk, side, chain, rest, me.tris, joints="skin")
        self.A = self.h.H.T @ self.h.M                           # model directions -> hand frame

    def model(self, p):
        """A point of the hand frame in the model's own frame."""
        return (p @ self.h.H.T + self.h.wjc) @ self.h.M

    def moved(self, pose):
        """{bone key: 4 x 4 motion of the bone from standing}; the hand is 'hand'."""
        b = {"hand": self.sk.side_bone("hand", self.side), **self.h.bone}
        return {k: pose[n] @ np.linalg.inv(self.pose0[n]) for k, n in b.items()}

    def joints_off(self, pose):
        """{digit: (largest distance in mm between the middle of the finger and the axis it turns about, joint)}."""
        D, out = self.moved(pose), {}
        for d in DIGITS:
            best = None
            for j in (1, 2, 3):
                if d == "thumb" and j == 1:                      # the thumb's base joint lies deep in the hand; no skin shows where
                    continue
                c = self.model(self.h.head[f"{d}_{j}"])
                x = turning_axis(np.linalg.inv(D["hand" if j == 1 else f"{d}_{j - 1}"]) @ D[f"{d}_{j}"], c)
                if x is not None:
                    q = float(np.linalg.norm(x - c)) * 1000
                    best = (q, j) if best is None or q > best[0] else best
            out[d] = best
        return out

    def bend(self, pose):
        """{finger: total bend in degrees from the straight finger}."""
        D, h, out = self.moved(pose), self.h, {}
        T = {k: self.A @ M[:3, :3] @ self.A.T for k, M in D.items()}
        for d in FINGERS:
            total, before, last = 0.0, np.array([1.0, 0, 0]), "hand"
            for j in (1, 2, 3):
                k = f"{d}_{j}"
                n = T[last] @ h.axis[f"{d}_2" if j == 1 else k]
                u, v = T[last] @ before, T[k] @ h.dir[k]
                u, v = u - (u @ n) * n, v - (v @ n) * n
                total += np.degrees(np.arctan2(np.cross(u, v) @ n, u @ v))
                before, last = h.dir[k], k
            out[d] = float(total)
        return out

    def thumb_root(self):
        """Millimetres between the middle of the thumb where it enters the hand and the line of its first bone."""
        h = self.h
        a, b = h.head["thumb_1"], h.head["thumb_2"]
        long = np.linalg.norm(b - a)
        u, c = (b - a) / long, tube_root(h.P, h.tris, np.where(np.isin(h.dom, [h.names.index(f"thumb_{j}") + 1 for j in (2, 3)]))[0])[0]
        return float(np.linalg.norm(c - a - np.clip((c - a) @ u, 0, long) * u)) * 1000

    def thumb_pad(self):
        """Degrees between the direction of the thumb's pad and the palm side, positive towards the other fingers."""
        ax, pal = self.h.dir["thumb_3"], self.h.pal["thumb_3"]
        up = np.array([0, 0, -1.0]) + ax[2] * ax
        up /= np.linalg.norm(up)
        in_ = np.cross(ax, up)
        in_ *= -np.sign(in_[1])
        return float(np.degrees(np.arctan2(pal @ in_, pal @ up)))


class Closure:
    """Per moment: how much of the handle each finger leaves open, and how much of the palm lies on it."""

    def __init__(self, stage, motion):
        from .deform import led_by
        sk, me, pkg = stage.sk, stage.body, stage.pkg
        self.eqs, self.hands, self.tris = {s: e for s, e in motion["equipment"].items() if s in ("R", "L")}, {}, {}
        self.solids = {s: DumbbellSolid(e["definition"]) for s, e in self.eqs.items()}
        self.sk = sk
        for s in self.eqs:
            b = lambda n: sk.side_bone(n, s)
            meta = [b(f"metacarpal_{f}") for f in FINGERS if b(f"metacarpal_{f}") in pkg.bone_index]
            own = {d: led_by(me, pkg, [b(f"{d}_0{j}") for j in (1, 2, 3)]) for d in DIGITS}
            own["palm"] = led_by(me, pkg, [b("hand"), *meta])
            own["hand"] = np.any(list(own.values()), 0)
            own["ends"] = {f: led_by(me, pkg, [b(f"{f}_02"), b(f"{f}_03")]) for f in FINGERS}
            self.hands[s] = own
            self.tris[s] = me.tris[own["hand"][me.tris].all(1)]

    def __call__(self, moment):
        t, X, pose = moment
        out = {}
        for s, e in self.eqs.items():
            c, R = equipment_pose(e, t)
            L, own, solid = (X - c) @ R, self.hands[s], self.solids[s]
            T = self.tris[s]
            mid = L[T].mean(1)
            r = {}
            for f in FINGERS:
                z = float(np.median(L[own["ends"][f], 2]))
                here = own["hand"] & (np.abs(L[:, 2] - z) < SLICE_M)
                r[f] = open_part(L, here, T[np.abs(mid[:, 2] - z) < SLICE_M], solid)
            q = np.vstack([L[own["palm"]], mid[own["palm"][T].all(1)]])
            z = sorted(((np.asarray(pose[self.sk.side_bone(f"{f}_01", s)])[:3, 3] - c) @ R)[2] for f in ("index", "pinky"))
            cuts = np.arange(z[0] - 0.005, z[1] + 0.005, 0.005)
            on = q[np.abs(np.hypot(q[:, 0], q[:, 1]) - solid.r) < NEAR_M, 2]
            r["palm"] = 100.0 * float(np.mean([np.any((on >= a) & (on < a + 0.005)) for a in cuts]))
            out[s] = r
        return out


NAME = {"thumb": "thumb", "index": "index finger", "middle": "middle finger", "ring": "ring finger", "pinky": "little finger"}


def check_hands(stage, motion, mode=FULL, step=4, subframes=1, model="", version="", workers=None, layer_hint=""):
    M = moments(stage, mode, step, subframes)
    cl, times = CheckList("hands", model, version), M.times
    C = Closure(stage, motion)
    rec = M.each(C, workers)
    series = {"times": [round(t, 4) for t in times]}
    still = Coverage(FULL, {"frames": (1, 1), "vertices": (stage.body.n, stage.body.n)}, includes=["the standing hand"])
    kw = dict(region="hand", provisional=True, layer=layer_hint or "grip / joints of the fingers")
    for s in C.eqs:
        one = series[s] = {}
        d = 2000 * C.solids[s].r
        for f in FINGERS:
            v = [r[s][f] for r in rec]
            cl.series(f"hand.open.{f}", f"This finger closes round the handle: {NAME[f]}", v, *LIMITS["open"], M.coverage(), frames=times, side=s, unit="degrees of the handle left open at this finger",
                      problem="the finger ends at the front of the handle", note=f"handle {d:.0f} mm thick", **kw)
            one[f"open_{f}"] = [round(float(x), 2) for x in v]
        v = [r[s]["palm"] for r in rec]
        cl.series("hand.palm", "The palm lies on the handle", v, *LIMITS["palm"], M.coverage({"slices along the handle": (1, 1)}), frames=times, higher_is_worse=False, side=s, unit="% of the width of the palm",
                  problem="the handle is held by the fingers alone", **kw)
        one["palm"] = [round(float(x), 2) for x in v]
        try:
            H = Hand(stage, s)
        except ValueError as e:                                  # a hand whose fingers cannot be followed in cross-sections
            for k, title in (("thumb_root", "The thumb grows out of its own first bone"), ("joint_centre", "Fingers turn about the middle of their joints")):
                cl.add(f"hand.{k}", title, "warn", still, side=s, problem=f"could not be measured: {e}", **kw)
            continue
        q = H.thumb_root()
        cl.series("hand.thumb_root", "The thumb grows out of its own first bone", [q], *LIMITS["root"], still, frames=[None], side=s, unit="mm between the root of the thumb and the bone",
                  problem="the thumb is joined to the hand beside its bone", note="standing hand; the bone's lower end is an estimate from the proportions of the hand", **{**kw, "layer": "model"})
        q = H.thumb_pad()
        away = max(PAD_DEG[0] - q, q - PAD_DEG[1], 0.0)
        cl.series("hand.thumb_pad", "The pad of the thumb looks towards the fingers", [away], *LIMITS["pad"], still, frames=[None], side=s, unit=f"degrees outside {PAD_DEG[0]:g} to {PAD_DEG[1]:g}",
                  problem="the thumb is turned about its own length the wrong way", note=f"the pad looks {q:.0f} degrees away from the palm side; a thumb that is nearly round has no clear direction", **{**kw, "layer": "model"})
        bends, off = [], {k: [] for k in DIGITS}
        for t, X, pose in M.shown:
            bends.append(H.bend(pose))
            for k, v in H.joints_off(pose).items():
                off[k].append(v)
        for f in FINGERS:
            v = np.array([bends[i][f] for i in M.index])
            one[f"bend_{f}"] = [round(float(x), 2) for x in v]
            want = expected_bend(f, d)
            if want is not None:
                i = int(np.abs(v - want).argmax())
                cl.series(f"hand.bend.{f}", f"Bends as far as gripping hands do: {NAME[f]}", np.abs(v - want), *LIMITS["bend"], M.coverage(), frames=times, side=s, unit="degrees away from the mean of scanned hands",
                          problem="the finger is bent " + ("less" if v[i] < want else "more") + " than in a real grip", note=f"{v[i]:.0f} degrees in all three joints together, scanned men's hands {want:.0f} at {d:.0f} mm",
                          source="Shimawaki 2019 (excerpt), see data/grip_reference_v1.json", **kw)
        for k in DIGITS:
            v = [off[k][i] for i in M.index]
            if all(x is None for x in v):
                continue
            w = np.array([x[0] if x else np.nan for x in v])
            i = int(np.nanargmax(w))
            cl.series(f"hand.joint_centre.{k}", f"Turns about the middle of its joints: {NAME[k]}", w, *LIMITS["joint"], M.coverage(), frames=times, side=s, unit="mm beside the middle of the finger",
                      problem="the finger swings about a point beside itself", note=f"joint {v[i][1]}, counted from the hand", **kw)
    return cl, series
