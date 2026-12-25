"""Bone weights of the skin round the wrist, for experimental copies of a model (offline authoring).

A bone can only carry skin that lies beside it or beyond its joint. On both fixtures the bones of the palm and the first bone of the thumb also hold skin of
the forearm, well behind the wrist. While the hand is open nobody notices; when it closes round a handle that skin is dragged along, and points that lie a
millimetre apart are pulled in different directions. Two rules cure it, the same for every model and both sides:

* Skin that lies behind the base joint of a finger or of the thumb does not follow that finger: its share goes to the hand.
* Across the wrist the shares of forearm and hand change gradually from point to point.

Nothing is decided per point, the standing shape does not change (weights act only when bones move), and the source package is never written to.
"""
from __future__ import annotations

import numpy as np

DEFAULTS = {"round_mm": 9.0,                 # a finger's hold on the skin fades out over this distance before and behind its base joint (stature 1.75 m)
            "band": (0.86, 0.92, 1.08, 1.14),        # where the shares are evened out: fades in, full from, full to, fades out (0 elbow, 1 wrist)
            "rounds": 12}


def smooth(x):
    t = np.clip(x, 0, 1)
    return t * t * (3 - 2 * t)


def chains(pkg, hand):
    """{first bone of a digit: all its bones} for everything that hangs on the hand bone."""
    out = {b: {b} for b in pkg.order if pkg.bones[b].parent == hand}
    for first, own in out.items():
        for b in pkg.order:                                      # parents come before their children
            if pkg.bones[b].parent in own:
                own.add(b)
    return out


def table(pkg, me, start, group, val):
    """(points x bones) shares of the bones and, untouched, the entries of all other vertex groups."""
    of = np.array([pkg.bone_index.get(g, -1) for g in me.groups])
    row = np.repeat(np.arange(len(start) - 1), np.diff(start))
    b = of[group]
    W = np.zeros((len(start) - 1, len(pkg.order)))
    k = b >= 0
    np.add.at(W, (row[k], b[k]), val[k])
    return W, (row[~k], np.asarray(group)[~k], np.asarray(val)[~k])


def packed(pkg, me, W, other, least=1e-4):
    group_of = {pkg.bone_index[g]: i for i, g in enumerate(me.groups) if g in pkg.bone_index}
    r, b = np.nonzero(W > least)
    miss = sorted({pkg.order[i] for i in set(b.tolist()) - set(group_of)})
    if miss:
        raise ValueError(f"the mesh has no vertex group for {miss}")
    row = np.concatenate([r, other[0]])
    grp = np.concatenate([np.array([group_of[int(i)] for i in b], int), other[1]])
    v = np.concatenate([W[r, b], other[2]])
    o = np.argsort(row, kind="stable")
    start = np.concatenate([[0], np.cumsum(np.bincount(row, minlength=len(W)))])
    return start.astype(np.int32), grp[o].astype(np.int16), v[o]


def merge(pkg, me, arrays, index, bone, w):
    """Other bone weights for some points (a repair kept beside a package) written into the arrays of a copy."""
    p = f"m{me.rec['index']}_"
    W, other = table(pkg, me, arrays[p + "w_start"], arrays[p + "w_group"], np.asarray(arrays[p + "w_val"], float))
    index = np.asarray(index, int)
    W[index] = 0
    np.add.at(W, (np.repeat(index, np.shape(w)[1]), np.ravel(bone)), np.ravel(w))
    arrays[p + "w_start"], arrays[p + "w_group"], arrays[p + "w_val"] = packed(pkg, me, W, other)


def even(W, edges, P, mask, rounds):
    """Shares moved towards the mean of their neighbours, near ones counting more, as strongly as ``mask`` says."""
    i, j = np.r_[edges[:, 0], edges[:, 1]], np.r_[edges[:, 1], edges[:, 0]]
    near = np.where(mask > 0)[0]
    at = np.full(len(W), -1)
    at[near] = np.arange(len(near))
    k = at[i] >= 0
    i, j = i[k], j[k]
    c = 1 / np.maximum(np.linalg.norm(P[i] - P[j], axis=1), 1e-5)
    tot = np.bincount(at[i], c, len(near))[:, None]
    out = W.copy()
    m = 0.5 * mask[near, None]
    for _ in range(rounds):
        s = np.zeros((len(near), W.shape[1]))
        np.add.at(s, at[i], out[j] * c[:, None])
        out[near] = (1 - m) * out[near] + m * s / tot
    return out


def rule(sk, options=None):
    """The function ``hidden_fold.adapt_package`` calls: (package, body mesh of the source, arrays of the copy, points of the copy) -> record."""
    from . import meshops as mo
    from .deform import triangulate
    o = {**DEFAULTS, **(options or {})}

    def apply(pkg, me, arrays, P):
        p = f"m{me.rec['index']}_"
        W, other = table(pkg, me, arrays[p + "w_start"], arrays[p + "w_group"], np.asarray(arrays[p + "w_val"], float))
        total = W.sum(1, keepdims=True)
        W0 = W = W / np.maximum(total, 1e-12)
        tris = triangulate(P, arrays[p + "loop_v"], arrays[p + "poly_start"], arrays[p + "poly_total"])[0]
        E = mo.edges_of(tris)
        rest, r = sk.fk({}), o["round_mm"] / 1000 * float(sk.meta.get("mesh_height_m") or 1.75) / 1.75
        rec = {}
        for s in "RL":
            hand = sk.side_bone("hand", s)
            if hand not in pkg.bone_index:
                continue
            W, h = W.copy(), pkg.bone_index[hand]
            keep = {}                                                # per finger: 0 behind its base joint, 1 beyond it
            for first, own in chains(pkg, hand).items():
                M = np.asarray(pkg.bones[first].rest)
                u = (P - M[:3, 3]) @ (M[:3, 1] / np.linalg.norm(M[:3, 1]))        # along the bone from its joint
                keep[first] = [pkg.bone_index[b] for b in own], smooth((u + r) / (2 * r))[:, None]

            def hand_over(W):
                given = np.zeros(len(W))
                for col, k in keep.values():
                    lose = W[:, col] * (1 - k)
                    W[:, col] -= lose
                    given += lose.sum(1)
                W[:, h] += given
                return given
            given = hand_over(W)
            e, w = sk.landmark_world(rest, f"EJC_{s}"), sk.landmark_world(rest, f"WJC_{s}")
            t = (P - e) @ (w - e) / ((w - e) @ (w - e))
            a, b, c, d = o["band"]
            on = np.minimum(smooth((t - a) / (b - a)), smooth((d - t) / (d - c)))
            fam = [pkg.bone_index[q] for q in pkg.order if q in (sk.side_bone("forearm", s), hand) or pkg.bones[q].parent == sk.side_bone("forearm", s)]
            on = np.where(W[:, fam].sum(1) > 0.5, on, 0.0)           # skin of this arm only, not of a leg that hangs beside it
            W = even(W, E, P, on, o["rounds"])
            hand_over(W)                                             # evening out brings a little of the fingers back
            rec[s] = {"points_that_lost_a_finger": int((given > 0.01).sum()), "largest_share_given_to_the_hand": round(float(given.max()), 3), "points_evened_out": int((on > 0).sum())}
        changed = np.abs(W - W0).max(1) > 1e-6
        W = np.where(changed[:, None], W / np.maximum(W.sum(1, keepdims=True), 1e-12), W0) * total
        arrays[p + "w_start"], arrays[p + "w_group"], arrays[p + "w_val"] = packed(pkg, me, W, other)
        rec["points_changed"], rec["options"] = int(changed.sum()), {k: list(v) if isinstance(v, tuple) else v for k, v in o.items()}
        return rec
    return apply
