"""Does the movement leave alone what takes no part in it?

A correction at the shoulder may pull at the belly, the back, the head or the legs through the model's bone weights or through solved tissue that is
handed back to the rig too far away. Two things show it, whatever the exercise is: skin whose own bones keep still is stretched, or it is moved
against these bones. Each region has a short list of bones that may move it. While these bones keep still against each other the region has to rest;
a region whose own bones move is not judged in that moment, and the row says in how many moments it was.

The forearm is judged always, with wider limits: it may twist, but nothing at the shoulder may stretch it. The part of it that the closing elbow lays
against the upper arm is folded by the elbow itself and is left to the checks of the skin; how far that part reaches follows from the bend and from how
far the crook lies in front of the axis: depth / tan(half the angle that is left open).

The limits are reasoned (see ``data/check_register_v1.json``); no measurements of real skin movement over a resting belly during a press were found.
"""
from __future__ import annotations

import numpy as np

from .checks import CheckList
from .coverage import FULL
from .moments import moments
from .regions import NAMES

OWN = {                                                          # the bones that may move a region; anything else that moves it is a transfer
    "belly": ("spine_01", "pelvis", "spine_02", "spine_03"),
    "lower_back": ("spine_01", "pelvis", "spine_02", "spine_03"),
    "head": ("head", "neck", "spine_03"),
    "legs": ("pelvis", "thigh", "shin", "foot", "toe"),
}
STILL_DEG, STILL_M = 1.0, 0.001            # bones that move less than this against each other keep still
LIMITS = {
    "stretch": (1.15, 1.30), "squeeze": (1.15, 1.30),            # resting regions: 99.9 % of the edges
    "forearm": (1.30, 1.60),
    "moved": (5.0, 15.0),                  # mm against the region's own bones, 99.9 % of the points
}


def own_bones(sk, names):
    """The bones of the list that this skeleton has, both sides of paired ones."""
    out = []
    for n in names:
        if n in sk.bones:
            out.append(n)
        else:
            out += [b for b in (sk.side_bone(n, s) for s in "RL") if b in sk.bones]
    return out


class Transfer:
    def __init__(self, stage):
        me, sk = stage.body, stage.sk
        R = stage.regions()
        self.P = np.asarray(stage.rest(), float)
        self.pose0 = stage.ev.pose({})
        ix = {b: i for i, b in enumerate(stage.pkg.order)}
        self.parts = {}
        arm = np.zeros(len(self.P), bool)                        # a strong arm hangs close beside the trunk: what belongs to it never counts as trunk
        h = float(sk.meta.get("mesh_height_m") or np.ptp(self.P[:, 2])) / 1.77
        for s in "RL":
            gh, ej = (np.asarray(sk.landmark_world(self.pose0, f"{q}_{s}")) for q in ("GH", "EJC"))
            t = np.clip((self.P - gh) @ (ej - gh) / ((ej - gh) @ (ej - gh)), 0, 1)
            lat = sk.anatomical_right if s == "R" else -sk.anatomical_right
            arm |= (np.linalg.norm(self.P - gh - t[:, None] * (ej - gh), axis=1) < 0.12 * h) & (self.P @ lat > 0.85 * (gh @ lat))
        for name, bones in {**OWN, "forearm": ()}.items():
            mask = R.mask(name) & ~(arm & (name != "forearm"))
            I = np.where(mask)[0]
            E = me.edges[mask[me.edges].all(1)]
            if len(E) < 20:
                continue
            L0 = np.linalg.norm(self.P[E[:, 0]] - self.P[E[:, 1]], axis=1)
            E, L0 = E[L0 > 2e-4], L0[L0 > 2e-4]
            own = [b for b in own_bones(sk, bones) if b in ix]
            base = None
            if own:                                              # each point follows the one of its own bones that holds it most
                w = np.zeros((len(I), len(own)))
                for k, b in enumerate(own):
                    w[:, k] = np.where(me.w_bone[I] == ix[b], me.w[I], 0).sum(1)
                base = np.where(w.max(1) > 0, w.argmax(1), 0)
            self.parts[name] = (I, E, L0, own, base)
        self.side = R.side
        self.crook, along = {}, np.full(len(self.P), np.inf)     # per side: how far the crook lies in front of the axis; per point: distance along the forearm
        for s in "RL":
            gh, ej, wj, el, em = (np.asarray(sk.landmark_world(self.pose0, f"{q}_{s}")) for q in ("GH", "EJC", "WJC", "EL", "EM"))
            f = (wj - ej) / np.linalg.norm(wj - ej)
            front = np.cross(el - em, f)
            front *= np.sign(front @ sk.forward) / np.linalg.norm(front)
            near = R.mask("elbow", "forearm", "upper_arm_front", side=s) & (np.abs((self.P - ej) @ f) < 0.03 * h)
            self.crook[s] = float(((self.P[near] - ej) @ front).max()) if near.any() else 0.0
            i = R.mask("forearm", side=s)
            along[i] = (self.P[i] - ej) @ f
        self.along, self.sk = along, sk

    def folded(self, pose, s):
        """How far down the forearm the closed elbow folds the skin, metres from the joint."""
        gh, ej, wj = (np.asarray(self.sk.landmark_world(pose, f"{q}_{s}")) for q in ("GH", "EJC", "WJC"))
        u, v = ej - gh, wj - ej
        bend = np.arccos(np.clip(u @ v / (np.linalg.norm(u) * np.linalg.norm(v)), -1, 1))
        return self.crook[s] / np.tan(max((np.pi - bend) / 2, 0.05))

    def __call__(self, moment):
        t, X, pose = moment
        out = {}
        for name, (I, E, L0, own, base) in self.parts.items():
            r = {"still": True, "turn": 0.0}
            if own:
                D = np.stack([pose[b] @ np.linalg.inv(self.pose0[b]) for b in own])
                rel = np.linalg.inv(D[0]) @ D
                turn = np.degrees(np.arccos(np.clip((np.trace(rel[:, :3, :3], axis1=1, axis2=2) - 1) / 2, -1, 1))).max()
                c = self.P[I].mean(0)
                shift = np.linalg.norm(rel[:, :3, :3] @ c + rel[:, :3, 3] - c, axis=1).max()
                r = {"still": bool(turn <= STILL_DEG and shift <= STILL_M + np.radians(STILL_DEG) * 0.3), "turn": float(turn)}
                if r["still"]:
                    want = np.einsum("nij,nj->ni", D[base][:, :3, :3], self.P[I]) + D[base][:, :3, 3]
                    d = np.linalg.norm(X[I] - want, axis=1) * 1000
                    k = max(int(np.ceil(len(d) * 0.001)), 1)
                    j = np.argpartition(d, -k)[-k:]
                    j = int(j[np.argmin(d[j])])
                    r["moved"] = (float(d[j]), int(I[j]), int((d > LIMITS["moved"][0]).sum()))
            if r["still"]:
                if name == "forearm":
                    out_of_reach = np.ones(len(E), bool)
                    for s in "RL":
                        out_of_reach &= (self.side[E[:, 0]] != s) | (self.along[E].min(1) > self.folded(pose, s))
                    E, L0 = E[out_of_reach], L0[out_of_reach]
                q = np.linalg.norm(X[E[:, 0]] - X[E[:, 1]], axis=1) / L0
                hi, lo = np.percentile(q, 99.9), np.percentile(q, 0.1)
                r["stretch"] = (float(hi), int(E[int(np.argmin(np.abs(q - hi)))][0]))
                r["squeeze"] = (float(1 / max(lo, 1e-6)), int(E[int(np.argmin(np.abs(q - lo)))][0]))
            out[name] = r
        return out


def check_transfer(stage, mode=FULL, step=4, subframes=1, model="", version="", workers=None, layer_hint=""):
    M = moments(stage, mode, step, subframes)
    C = Transfer(stage)
    rec = M.each(C, workers)
    cl, times = CheckList("transfer", model, version), M.times
    series = {"times": [round(t, 4) for t in times]}
    for name, (I, E, L0, own, base) in C.parts.items():
        still = np.array([r[name]["still"] for r in rec])
        cov = M.coverage({"points of this region": (len(I), len(I)), "edges of this region": (len(E), len(E))},
                         includes=[f"judged while {' and '.join(own[:2])} and the region's other bones keep still: {int(still.sum())} of {len(times)} moments"] if own else
                         ["beyond the part that the closing elbow folds"])
        kw = dict(region=NAMES[name], layer=layer_hint or "bone weights / hand-over of the solved tissue", provisional=True)
        if not still.any():
            cl.add(f"transfer.moved.{name}", f"Rests while the arms work: {NAMES[name]}", "ok", cov, note="the region's own bones move all the time in this exercise", **kw)
            continue
        one = series[name] = {}
        for key, title, unit, prob in (("stretch", "Not stretched from elsewhere", "x resting length (99.9 % of edges)", "skin that takes no part in the movement is stretched"),
                                       ("squeeze", "Not squeezed from elsewhere", "x shorter than at rest (99.9 % of edges)", "skin that takes no part in the movement is squeezed"),
                                       ("moved", "Rests while the rest of the body works", "mm against its own bones (99.9 % of points)", "skin that takes no part in the movement is dragged along")):
            if key == "moved" and not own:
                continue
            v = np.array([r[name][key][0] if r[name]["still"] else np.nan for r in rec])
            warn, fail = LIMITS["forearm"] if name == "forearm" else LIMITS[key]
            i = int(np.nanargmax(v))
            p = rec[i][name][key][1]
            cl.series(f"transfer.{key}.{name}", f"{title}: {NAMES[name]}", v, warn, fail, cov, frames=times, side=C.side[p] or None, unit=unit, problem=prob,
                      highlight={"points": [np.round(np.asarray(M.shown[M.index[i]][1][p]), 5).tolist()]},
                      note=f"{rec[i][name]['moved'][2]} points move more than {LIMITS['moved'][0]:g} mm" if key == "moved" else "", **kw)
            one[key] = [round(float(x), 4) if np.isfinite(x) else None for x in v]
    return cl, series
