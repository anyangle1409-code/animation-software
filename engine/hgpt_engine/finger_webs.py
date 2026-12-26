"""Fingers that the model has joined by skin further than a real web reaches: measured on every model, parted on an experimental copy.

Generated and retopologised hands often have neighbouring fingers melted together where they touch. Standing still this is hardly seen; round a
handle the fingers bend by different amounts and the skin between them is torn along. Here the four fingers are followed in cuts from their tips
towards the palm. Where two of them share one outline the groove between them is followed as well. Up to the place where a real web begins the
groove is opened, and the slit is lined with two walls that lie against each other, exactly like the hidden fold of the armpit
(:mod:`hidden_fold`). The outside of the hand stays as it is: every point keeps its number and its place. The skin of each side then follows its own finger.

Where a web begins (excerpts only, data/evidence_v3.json, ``finger_web_position``): the normal web slopes at about 45 degrees from the knuckle on the
back of the hand to the middle of the first finger bone on the palm side. The knuckle is the rig's own finger joint, the first bone is 0.48 of the length from
there to the fingertip (``hand_proportions_2010``), and a web lies half-way between the places its two fingers ask for. That 12 mm more are still normal is an assumption.
"""
from __future__ import annotations

import math

import numpy as np

from . import hidden_fold as hf

FINGERS = ("index", "middle", "ring", "pinky")
FIRST_BONE = 44.63 / 92.3                     # first bone of a finger over knuckle to fingertip (middle finger, 4 mm of soft tissue at the tip)
SLOPE_DEG = 45.0                              # the web rises from the palm side to the back of the hand
NORMAL_M = 0.012                              # joined this much further than the web's edge still counts as normal (half the width of a finger)
OPTIONS = {"scale": 0.30, "band": 1.5, "spacing_mm": 2.4, "gap_mm": 0.16, "rim_gap_mm": 0.03, "roof_mm": 1.0, "furrow_deg": 12.0, "edge_mm": 3.0, "hand_over_mm": 9.0}


def frame(sk, side):
    """The hanging hand seen along its fingers: {"o": wrist, "R": axes as rows (x towards the index finger, z up from the fingertips), "palm": where the
    palm lies in the cuts, "knuckle": {finger: height of its base joint}}. Taken from the rig."""
    rest = lambda n: sk.bones[sk.side_bone(n, side)]
    head = lambda b: b.rest[:3, 3]
    along = np.zeros(3)
    for f in FINGERS:
        b = rest(f"{f}_03")
        v = head(b) + b.rest[:3, 1] * b.length - head(rest(f"{f}_01"))
        along += v / np.linalg.norm(v)
    up = -along / np.linalg.norm(along)
    x = head(rest("index_01")) - head(rest("pinky_01"))
    x = x - (x @ up) * up
    x /= np.linalg.norm(x)
    o = sk.landmark_world(sk.fk({}), f"WJC_{side}") if f"WJC_{side}" in sk.landmarks else head(rest("hand"))
    return {"o": o, "R": np.stack([x, np.cross(up, x), up]), "palm": np.array([0.0, 1.0 if side == "R" else -1.0]),
            "knuckle": {f: float((head(rest(f"{f}_01")) - o) @ up) for f in FINGERS}}


def hand_part(sk, side, bone_index, w_bone, w, tris):
    """(points of the four fingers and the palm, triangles that touch them) without the thumb."""
    kids = {sk.side_bone("hand", side)}
    for n in sk.order:
        if sk.bones[n].parent in kids:
            kids.add(n)
    thumb = {n for n in kids if "thumb" in n}
    share = lambda names: np.where(np.isin(w_bone, [bone_index[n] for n in names if n in bone_index]), w, 0).sum(1)
    own = (share(kids - thumb) > 0.5) & (share(thumb) < 0.4)
    return own, tris[own[tris].any(1)]


def _inside(q, step=0.001):
    lo, hi = q.min(0), q.max(0)
    g = np.stack(np.meshgrid(np.arange(lo[0], hi[0] + step, step), np.arange(lo[1], hi[1] + step, step), indexing="ij"), -1).reshape(-1, 2)
    return g[hf._in_polygon(g, q)]


def follow(Q, T, own, top, step=0.0005):
    """The four fingers in cuts from their tips up to the height ``top`` (hand frame).

    Returns ({finger: {"tip", "z", "c"}}, {(finger, neighbour): {"from", "rows", "apart_again"}}). ``rows``: height, front and back point of the groove, turn at each."""
    used = Q[own]
    found, pairs = [], {}
    for z in np.arange(used[:, 2].min() + step, top + step, step):
        loops = [q for q in hf.section_loops(Q, T, z) if len(q) > 5]
        if not loops:
            continue
        at = []
        for f in found:
            i = next((i for i, q in enumerate(loops) if hf._holds(q, f["c"][-1])), None)
            if i is None:
                d = [np.linalg.norm(q.mean(0) - f["c"][-1]) for q in loops]
                i = int(np.argmin(d)) if min(d) < 0.006 else None
            at.append(i)
        for f, i in sorted(zip(list(found), list(at)), key=lambda x: -x[0]["tip"]):       # a bump on a finger is no finger: the younger one goes
            if i is not None and z - f["tip"] < 0.0025 and at.count(i) > 1:
                k = next(k for k, g in enumerate(found) if g is f)
                found.pop(k)
                at.pop(k)
        if len(found) < 4:
            for i, q in enumerate(loops):
                if i not in at and len(found) < 4 and np.linalg.norm(used[np.argmin(np.linalg.norm(used - [*q.mean(0), z], axis=1))] - [*q.mean(0), z]) < 0.012:
                    found.append({"tip": float(z), "z": [], "c": [q.mean(0)], "id": object()})
                    at.append(i)
        for i in {i for i in at if i is not None}:
            here = sorted((k for k, a in enumerate(at) if a == i), key=lambda k: -found[k]["c"][-1][0])
            if len(here) == 1:
                f = found[here[0]]
                f["z"].append(float(z))
                f["c"].append(loops[i].mean(0) if len(loops[i]) < 12 else _inside(loops[i]).mean(0))
                continue
            sides = []
            for a, b in zip(here[:-1], here[1:]):
                key = (id(found[a]["id"]), id(found[b]["id"]))
                p = pairs.setdefault(key, {"from": float(z), "rows": [], "last": float(z), "apart_again": 0, "who": (found[a], found[b])})
                p["apart_again"] += z - p["last"] > 1.6 * step
                p["last"] = float(z)
                ca, cb = found[a]["c"][-1], found[b]["c"][-1]
                r = p["rows"]
                e = hf.neck(loops[i], ca, cb, (r[-1][1:3], r[-1][3:5]) if r else None, step=0.0005, reach=0.003, longest=0.05, window=0.006)
                if e is None:
                    sides.append((0.5 * (ca + cb), cb - ca))
                    continue
                r.append(np.array([z, *e[0][0], *e[1][0], e[0][1], e[1][1]]))
                m, d = 0.5 * (e[0][0] + e[1][0]), e[1][0] - e[0][0]
                n = np.array([-d[1], d[0]]) if np.linalg.norm(d) > 0.004 else cb - ca
                sides.append((m, n * np.sign(n @ (cb - ca))))
            G = _inside(loops[i])
            for j, k in enumerate(here):
                keep = np.ones(len(G), bool)
                if j:
                    keep &= (G - sides[j - 1][0]) @ sides[j - 1][1] > 0
                if j < len(here) - 1:
                    keep &= (G - sides[j][0]) @ sides[j][1] < 0
                found[k]["z"].append(float(z))
                found[k]["c"].append(G[keep].mean(0) if keep.sum() > 5 else found[k]["c"][-1])
    if len(found) < 4:
        raise ValueError(f"only {len(found)} separate fingertips were found")
    order = sorted(found, key=lambda f: -f["c"][min(8, len(f["c"]) - 1)][0])
    name = {id(f["id"]): n for f, n in zip(order, FINGERS)}
    out = {n: {"tip": f["tip"], "z": np.array(f["z"]), "c": np.array(f["c"][1:])} for f, n in zip(order, FINGERS)}
    joined = {}
    for p in pairs.values():
        a, b = (name[id(f["id"])] for f in p["who"])
        if FINGERS.index(b) - FINGERS.index(a) == 1 and p["rows"]:
            joined[a, b] = {"from": p["from"], "rows": np.array(p["rows"]), "apart_again": int(p["apart_again"])}
    return out, joined


def measure(Q, T, own, fr):
    """How far neighbouring fingers are joined, against the edge of a real web: ({pair: numbers in mm}, fingers, grooves, {pair: height of the web's edge})."""
    fingers, joined = follow(Q, T, own, max(fr["knuckle"].values()) + 0.005)
    edge = {f: fr["knuckle"][f] - 0.5 * FIRST_BONE * (fr["knuckle"][f] - q["tip"]) for f, q in fingers.items()}
    out, web = {}, {}
    mm = lambda v: round(float(v) * 1000, 1)
    for a, b in zip(FINGERS[:-1], FINGERS[1:]):
        tip = max(fingers[a]["tip"], fingers[b]["tip"])
        web[a, b] = 0.5 * (edge[a] + edge[b])
        start = joined[a, b]["from"] if (a, b) in joined else None
        out[f"{a}-{b}"] = {"joined_below_the_tip_mm": None if start is None else mm(start - tip), "web_below_the_tip_mm": mm(web[a, b] - tip),
                           "beyond_the_web_mm": 0.0 if start is None else mm(max(web[a, b] - start, 0.0))}
    return out, fingers, joined, web


class Groove(hf.Crease):
    """The groove between two joined fingers, height by height, in the form the fold-opening code expects (the first finger is its "arm")."""

    def __init__(self, a, joined, palm, options):
        R = joined["rows"].copy()
        if np.sum((R[:, 1:3] - R[:, 3:5]) @ palm) < 0:           # front = palm side
            R = R[:, [0, 3, 4, 1, 2, 6, 5]]
        self.o, self.saddle, self._z, self._c = options, float(R[0, 0]) - 0.00025, a["z"], a["c"]
        self.gh = np.array([*a["c"][-1], a["z"][-1]])            # only used to write down distances
        self._take(R)

    def axis(self, z):
        return np.stack([np.interp(z, self._z, self._c[:, k]) for k in (0, 1)], -1)

    def ends(self, level):
        """Palm side: the edge of the web. Back of the hand: 45 degrees further up. Lower where the model's own groove has ended."""
        F, B = self.at(level)
        out = []
        for k, top in enumerate((level, level + np.linalg.norm(F - B) * math.tan(math.radians(SLOPE_DEG)))):
            t = np.convolve(np.pad(self.turn[:, k], 4, mode="edge"), np.ones(9) / 9, mode="valid")
            good = np.where(t >= self.o["furrow_deg"])[0]        # it may be shallow for a while in between
            out.append(float(min(top, self.z[good[-1]] if len(good) else self.z[0])))
        return out


def part(S, sk, side, own, options=None):
    """Open the grooves of one hand on the surface ``S`` (:class:`hidden_fold.Surface`, model frame) as far as a real web allows; changed in place.

    ``own``: which of the source's points belong to palm and fingers. Returns {"pairs": numbers, "frame", "tips": {finger: point in the hand frame},
    "levels": {pair: height below which its two fingers are apart now}, "points_added_along_the_grooves"}."""
    o = {**hf.DEFAULTS, **OPTIONS, **(options or {})}
    fr = frame(sk, side)
    o0, R = fr["o"], fr["R"]
    before = np.array(S.P)
    turned = (before - o0) @ R.T
    keep = _with_new(S, own)
    T = np.array(S.tris)
    rows, fingers, joined, web = measure(turned, T[keep[T].any(1)], keep, fr)
    out = {"pairs": rows, "frame": fr, "tips": {f: np.array([*q["c"][0], q["tip"]]) for f, q in fingers.items()}, "levels": {}, "points_added_along_the_grooves": 0}
    todo = [(a, b) for a, b in joined if rows[f"{a}-{b}"]["beyond_the_web_mm"] > NORMAL_M * 1000]
    if not todo:
        return out
    grooves = {p: Groove(fingers[p[0]], joined[p], fr["palm"], o) for p in todo}
    near = np.zeros(len(before), bool)                           # an even, finer mesh along the grooves: the walls join on there
    for p, g in grooves.items():
        k = np.where(keep & (turned[:, 2] < web[p] + 0.026) & (turned[:, 2] > g.saddle - 0.006))[0]
        F, B = g.at(turned[k, 2])
        near[k[np.minimum(np.linalg.norm(turned[k, :2] - F, axis=1), np.linalg.norm(turned[k, :2] - B, axis=1)) < 0.007]] = True
    out["points_added_along_the_grooves"] = hf.refine(S, near, o["edge_mm"] / 1000)
    held = np.array(S.P)
    start = (held - o0) @ R.T
    S.P = [p for p in start]
    for p in todo:
        r = hf.open_side(S, grooves[p], web[p], 1.75, o, own=_with_new(S, own))
        tip = max(fingers[f]["tip"] for f in p)
        z = np.array(S.P)[np.asarray(r["arm"], int)[:r["rim"]], 2]
        out["levels"][p] = float(min(z[0], z[-1], web[p]))
        rows["-".join(p)].update(parted_below_the_tip_mm={"palm": round(float(z[0] - tip) * 1000, 1), "back": round(float(z[-1] - tip) * 1000, 1)}, wall_cm2=r["wall_cm2"], rim_mm=r["rim_mm"])
        if joined[p]["apart_again"]:
            rows["-".join(p)]["places_where_they_were_apart_again"] = joined[p]["apart_again"]
    P = np.array(S.P)                                            # back into the model's frame; a point that was not moved keeps exactly the place it had
    d = P[:len(held)] - start
    S.P = [held[i] + d[i] @ R if np.abs(d[i]).max() > 0 else held[i] for i in range(len(held))] + [q for q in P[len(held):] @ R + o0]
    return out


def _with_new(S, own):
    """Which points belong to the hand: a new one does when all the points it was made from do."""
    out = np.zeros(len(S.P), bool)
    out[:len(own)] = own
    for i in range(len(own), len(out)):
        q = S.mix[i]
        while q and q[0] == "wall":
            q = S.mix[q[1]]
        out[i] = all(own[k] for k, _ in q)
    return out


def two_sides(Q, tris, tips, level):
    """The skin below ``level`` that hangs together with the first and with the second of two parted fingers: (point numbers, point numbers)."""
    from .meshops import edges_of
    free = Q[:, 2] < level
    E = edges_of(tris[free[tris].all(1)])
    lab = np.arange(len(Q))
    while True:                                                  # the smallest number travels along the edges
        new = lab.copy()
        np.minimum.at(new, E[:, 0], lab[E[:, 1]])
        np.minimum.at(new, E[:, 1], lab[E[:, 0]])
        new = new[new]
        if np.array_equal(new, lab):
            break
        lab = new
    k = np.unique(E)
    a, b = (lab[k[np.argmin(np.linalg.norm(Q[k] - p, axis=1))]] for p in tips)
    if a == b:
        raise ValueError("the two fingers are still one piece")
    return k[lab[k] == a], k[lab[k] == b]


def parting(sk, options=None):
    """The step ``hidden_fold.adapt_package`` runs on the opened body: (surface, package, body mesh) -> (record, function that changes the bone weights)."""
    from . import wrist_weights as ww
    from .deform import triangulate
    o = {**OPTIONS, **(options or {})}

    def step(S, pkg, me):
        hands = {s: part(S, sk, s, hand_part(sk, s, pkg.bone_index, me.w_bone, me.w, me.tris)[0], options) for s in "RL"}
        rec = {s: {**h["pairs"], "points_added_along_the_grooves": h["points_added_along_the_grooves"]} for s, h in hands.items()}

        def own_finger(pkg, me, arrays, P):
            """Below its web the skin of a parted finger follows this finger: what the model gave to the neighbour goes to the same segment of its own."""
            p = f"m{me.rec['index']}_"
            W, other = ww.table(pkg, me, arrays[p + "w_start"], arrays[p + "w_group"], np.asarray(arrays[p + "w_val"], float))
            tris = triangulate(P, arrays[p + "loop_v"], arrays[p + "poly_start"], arrays[p + "poly_total"])[0]
            done = {}
            for s, h in hands.items():
                Q = (P - h["frame"]["o"]) @ h["frame"]["R"].T
                col = {f: [pkg.bone_index[sk.side_bone(f"{f}_0{j}", s)] for j in (1, 2, 3)] for f in FINGERS}
                T = tris[(np.abs(Q[:, :2]).max(1) < 0.12)[tris].all(1)]
                for (a, b), level in h["levels"].items():
                    given = 0.0
                    for i, mine, his in zip(two_sides(Q, T, (h["tips"][a], h["tips"][b]), level), (a, b), (b, a)):
                        lose = W[np.ix_(i, col[his])] * ww.smooth((level - Q[i, 2]) / (o["hand_over_mm"] / 1000))[:, None]
                        W[np.ix_(i, col[his])] -= lose
                        W[np.ix_(i, col[mine])] += lose
                        given = max(given, float(lose.sum(1).max()))
                    done[f"{s} {a}-{b}"] = {"largest_share_taken_from_the_neighbour": round(given, 3)}
            arrays[p + "w_start"], arrays[p + "w_group"], arrays[p + "w_val"] = ww.packed(pkg, me, W, other)
            return done
        return rec, own_finger if any(h["levels"] for h in hands.values()) else None
    return step
