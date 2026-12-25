"""The base of the thumb: metacarpal, ball of the thumb and web, rebuilt on an experimental copy of a hand that lacks them (offline authoring; needs scipy).

A thumb is not a tube stuck to the side of a hand. Its first bone lies inside the palm's edge, a cushion of muscle covers it on the palm's side, and a web
of skin and muscle joins it to the index finger's first bone. Some source models leave all of that out, or run the thumb's skin through the hand and join it
at a wrong place. Such a thumb looks odd at rest and cannot close round a handle.

The repair is made from the hand's own parts:

1. where the thumb's skin joins the hand at a wrong place, that joint is undone: the hole it leaves is closed with a patch of the hand's own mesh, and the thumb is
   joined where the patch was taken from. No point is added, lost or renumbered (:func:`rejoin`);
2. the volumes that belong there are laid out from the thumb's knuckle, its length and the index finger's knuckle (:func:`flesh`);
3. the skin between thumb and palm is drawn smoothly over them (:func:`drape`). Thumb end, fingers and the rest of the palm stay where they are.

Nothing is copied from another body, no vertex is named, and the source is only read.
"""
from __future__ import annotations

import numpy as np

from . import meshops as mo

DEFAULTS = {
    "misplaced_m": 0.010,        # a thumb whose skin joins the hand further than this from where it belongs is joined anew
    "hole_m": 0.022,             # skin this near to the hole it leaves is smoothed after the hole is closed ...
    "hole_rows": 12,             # ... and not further than this many rows of points away
    "bone_radius": 0.84,         # radius over the metacarpal at its wrist end, as a share of the thumb's radius; at the knuckle it is the thumb's own
    "ball": (0.50, 0.62),        # the ball of the thumb lies this far towards the palm and towards the little finger, in thumb radii
    "ball_radius": (0.80, 0.32), # its radius at the ends and what the middle adds, in thumb radii
    "slope": (0.12, 1.45),       # the flatter muscle beside it, over which the ball runs out into the palm: same directions ...
    "slope_radius": (0.62, 0.34),# ... and same meaning
    "slope_end": 0.62,           # it ends this far along the metacarpal
    "web": (0.78, 0.36),         # half thickness of the web beside the bones and in the middle of its free edge, in thumb radii
    "web_reach": 0.80,           # how far the web runs along the index finger's metacarpal, as a share of its length
    "web_dip": 0.28,             # how far the free edge hangs back in its middle, as a share of its span
    "wrist_m": 0.008,            # the thumb side of the wrist is looked up this far behind the wrist joint
    "reach_m": 0.005,            # skin this near to the new volumes takes part
    "keep_m": 0.007,             # this much of the thumb behind its knuckle's front stays as it is
    "roll": True,                # turn the thumb about its middle line where its flat side does not face the way it bends:
    "roll_rest": 60.0,           # pad of a straight thumb at rest, degrees from facing the palm side towards facing the fingers
    "roll_range": (40.0, 85.0),  # what is believed from the thumb's own curve
    "roll_least": 15.0,          # smaller deviations are left alone
    "straight_deg": 8.0,         # a thumb that curves less than this counts as straight
}


# ------------------------------------------------------------------------------------------------ the thumb as a tube of rings
def neighbours(edges, n):
    import scipy.sparse as sp
    return sp.coo_matrix((np.ones(2 * len(edges)), (np.r_[edges[:, 0], edges[:, 1]], np.r_[edges[:, 1], edges[:, 0]])), shape=(n, n)).tocsr()


def sides(quads):
    """{edge: the quads that share it} and {point: the quads round it}."""
    use, own = {}, {}
    for k, q in enumerate(quads.tolist()):
        for i in range(4):
            a, b = q[i], q[(i + 1) % 4]
            use.setdefault((min(a, b), max(a, b)), []).append(k)
            own.setdefault(a, []).append(k)
    return use, own


def _straight(quads, own, a, b):
    """The point after b when one walks from a over b straight on, or None at an irregular point."""
    if len(own.get(b, ())) != 4:
        return None
    near = {v for k in own[b] if a in quads[k] for v in quads[k].tolist()}
    far = [v for v in {quads[k][(quads[k].tolist().index(b) + d) % 4] for k in own[b] for d in (1, 3)} if v not in near]
    return int(far[0]) if len(far) == 1 else None


def closed_walk(quads, own, a, b, most=60):
    """The closed row of points through the edge a-b, or None."""
    out = [int(a), int(b)]
    while len(out) < most:
        c = _straight(quads, own, out[-2], out[-1])
        if c is None:
            return None
        if c == out[0]:
            return out
        out.append(c)
    return None


def rings(P, quads, start, inwards, known=None, most=60):
    """Rings of points round a digit, from the one through ``start`` to the place where the digit's regular tube ends in the hand.

    ``inwards``: direction from the digit's tip to the hand. Every ring lists its points in the same order, so column k runs along the digit."""
    use, own = known or sides(quads)
    best = None
    for nb in {int(quads[k][(quads[k].tolist().index(start) + d) % 4]) for k in own[start] for d in (1, 3)}:
        r = closed_walk(quads, own, start, nb)
        if r and (best is None or np.ptp(P[r] @ inwards) < np.ptp(P[best] @ inwards)):
            best = r
    if best is None:
        raise ValueError("the digit is not a regular tube there")
    out = [best]
    last = None
    while len(out) < most:
        r, n = out[-1], len(best)
        nxt, used = [], []
        for i in range(n):
            a, b = r[i], r[(i + 1) % n]
            ks = [k for k in use[(min(a, b), max(a, b))] if k not in (last or ())]
            if last is None:
                ks = [max(ks, key=lambda k: float(P[quads[k]].mean(0) @ inwards))]
            if len(ks) != 1:
                return out
            q = quads[ks[0]].tolist()
            i0 = q.index(a)
            nxt.append(q[(i0 + 1) % 4] if q[(i0 + 1) % 4] != b else q[(i0 + 3) % 4])
            used.append(ks[0])
        if len(set(nxt)) != n or len(set(used)) != n or set(nxt) & set(r):
            return out
        e = {(min(a, b), max(a, b)) for a, b in zip(nxt, nxt[1:] + nxt[:1])}
        if not e <= set(use):
            return out
        out.append(nxt)
        last = set(used)
        if any(len(own[v]) != 4 for v in nxt):                   # the last ring may touch irregular points; behind it the tube is over
            return out
    return out


# ------------------------------------------------------------------------------------------------ joining the tube at another place
def patch(quads, v0, half, known=None):
    """The square of (2 half) x (2 half) quads round point ``v0``: ({(i, j): point}, {(i, j): quad number}), or None where the mesh is not a plain grid."""
    use, own = known or sides(quads)
    own = own.get(int(v0), [])
    if len(own) != 4:
        return None
    q = [int(x) for x in quads[own[0]]]
    s = q.index(v0)
    q = q[s:] + q[:s]
    at, cell = {(0, 0): q[0], (1, 0): q[1], (1, 1): q[2], (0, 1): q[3]}, {(0, 0): own[0]}
    todo = [(0, 0)]
    while todo:
        i, j = todo.pop()
        c = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
        for e, (di, dj) in enumerate(((0, -1), (1, 0), (0, 1), (-1, 0))):
            n = (i + di, j + dj)
            if not (-half <= n[0] < half and -half <= n[1] < half) or n in cell:
                continue
            a, b = at[c[e]], at[c[(e + 1) % 4]]
            other = [k for k in use[(min(a, b), max(a, b))] if k != cell[(i, j)]]
            if len(other) != 1:
                return None
            r = [int(x) for x in quads[other[0]]]
            r = r[r.index(b):] + r[:r.index(b)]                  # the neighbour runs along the shared side the other way: b, a, ...
            if r[1] != a:
                return None
            for p, v in zip(((c[e][0] + di, c[e][1] + dj), (c[(e + 1) % 4][0] + di, c[(e + 1) % 4][1] + dj)), (r[2], r[3])):
                if at.setdefault(p, v) != v:
                    return None
            cell[n] = other[0]
            todo.append(n)
    if len(cell) != (2 * half) ** 2 or len(set(at.values())) != (2 * half + 1) ** 2:
        return None
    return at, cell


def rejoin(P, quads, end, mouth, at, cell, turn=0):
    """New corner lists for the quads that join the thumb elsewhere.

    ``end``: last ring of the thumb that is kept, ``mouth``: the ring behind it, which stays with the hand and is closed; ``at``/``cell``: the patch of the hand where the thumb belongs;
    ``turn``: which point of the thumb's ring meets the first point of the patch's rim.
    Returns ({quad number: four points}, {point of the patch's inside, which now closes the old hole: first guess of its place})."""
    half = max(i for i, _ in at)
    n = 8 * half
    if len(end) != n or len(mouth) != n:
        raise ValueError("thumb and patch do not have the same number of points round them")
    side = [(i, -half) for i in range(-half, half)] + [(half, j) for j in range(-half, half)] + [(i, half) for i in range(half, -half, -1)] + [(-half, j) for j in range(half, -half, -1)]
    rim = [at[p] for p in side]                                  # in the direction in which the patch's own quads use it
    way = {(int(a), int(b)) for q in quads for a, b in zip(q, np.roll(q, -1))}
    sm, se = set(mouth), set(end)
    collar = [k for k, q in enumerate(quads) if len(sm & set(q.tolist())) == 2 and len(se & set(q.tolist())) == 2]
    if len(collar) != n:
        raise ValueError("the thumb's last ring is not joined to the hand by one row of quads")
    gone = {(int(a), int(b)) for k in collar for a, b in zip(quads[k], np.roll(quads[k], -1))}
    along = lambda r: r if (r[0], r[1]) in gone else r[::-1]     # the direction in which the removed row used the ring, which is how the new quads must use it
    m, e = along(list(mouth)), along(list(end))
    if (m[0], m[1]) not in gone or (e[0], e[1]) not in gone or (rim[0], rim[1]) not in way:
        raise ValueError("the rings are not oriented like the mesh")
    new = {}
    for i, k in enumerate(collar):                               # the thumb's ring against the rim the patch leaves behind
        new[k] = [rim[i], rim[(i + 1) % n], e[(turn - i - 1) % n], e[(turn - i) % n]]
    # the old hole is closed by the patch itself, its rim replaced by the ring
    R, M = P[rim] - P[rim].mean(0), P[m] - P[m].mean(0)
    s = min(range(n), key=lambda s: float(((R - M[(np.arange(n) + s) % n]) ** 2).sum()))
    swap = {p: m[(i + s) % n] for i, p in enumerate(side)}
    for (i, j), k in cell.items():
        new[k] = [swap.get(p, at[p]) for p in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))]
    guess = {}
    for (i, j), v in at.items():                                 # rows and columns of the ring's square, mixed
        if (i, j) not in swap:
            u, w = (i + half) / (2 * half), (j + half) / (2 * half)
            guess[v] = 0.5 * ((1 - u) * P[swap[-half, j]] + u * P[swap[half, j]] + (1 - w) * P[swap[i, -half]] + w * P[swap[i, half]])
    return new, guess


def quad_edges(quads):
    return np.unique(np.sort(np.concatenate([quads[:, [0, 1]], quads[:, [1, 2]], quads[:, [2, 3]], quads[:, [3, 0]]]), axis=1), axis=0)


def tension(X, edges, free):
    """Length squared of all edges of the tightest skin through the points round ``free``: tells a twisted joint from a straight one."""
    import scipy.sparse as sp
    import scipy.sparse.linalg as sl
    n, e = len(X), edges[free[edges].any(1)]
    W = sp.coo_matrix((np.ones(2 * len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n)).tocsr()
    i, h = np.where(free)[0], np.where(~free)[0]
    L = sp.diags(np.asarray(W.sum(1)).ravel()) - W
    Y = X.copy()
    Y[i] = sl.spsolve(L[i][:, i].tocsc(), -(L[i][:, h] @ X[h])).reshape(-1, 3)
    return float(((Y[e[:, 0]] - Y[e[:, 1]]) ** 2).sum()), Y


def flatten(X, tris, free, passes=3):
    """The skin in ``free`` without the crease that ran into the closed hole: first pulled tight, which spaces its rows evenly, then bent as little as possible.

    Bending is measured on the tightened skin itself. Measured row by row, surplus rows would come out as a small fold."""
    import scipy.sparse as sp
    import scipy.sparse.linalg as sl
    from .meshops import edges_of
    _, Y = tension(X, edges_of(tris), free)
    keep = free[tris].any(1)
    ids = np.unique(tris[keep])
    ids = np.unique(tris[np.isin(tris, ids).any(1)])
    loc = np.full(len(X), -1)
    loc[ids] = np.arange(len(ids))
    t = loc[tris]
    t = t[(t >= 0).all(1)]
    n = len(ids)
    f, h = np.where(free[ids])[0], np.where(~free[ids])[0]
    for _ in range(passes):
        P = Y[ids]
        I, J, V, M = [], [], [], np.zeros(n)
        for a, b, c in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
            u, v = P[t[:, a]] - P[t[:, c]], P[t[:, b]] - P[t[:, c]]
            area2 = np.linalg.norm(np.cross(u, v), axis=1)
            w = np.clip(np.einsum("ij,ij->i", u, v) / np.maximum(area2, 1e-12), 0.05, 5.0) / 2
            I += [t[:, a], t[:, b]]
            J += [t[:, b], t[:, a]]
            V += [w, w]
            np.add.at(M, t[:, c], area2 / 6)
        W = sp.coo_matrix((np.concatenate(V), (np.concatenate(I), np.concatenate(J))), shape=(n, n)).tocsr()
        L = sp.diags(np.asarray(W.sum(1)).ravel()) - W
        B = (L @ sp.diags(1 / np.maximum(M, 1e-9)) @ L).tocsr()
        P[f] = sl.spsolve(B[f][:, f].tocsc(), -(B[f][:, h] @ P[h])).reshape(-1, 3)
        Y[ids] = P
    return Y


# ------------------------------------------------------------------------------------------------ what lies under the skin
def flesh(base, knuckle, index, radius, options=None, step=0.0015, border=None):
    """Balls that fill the base of the thumb: (centres, radii, share of each that moves with the thumb's first bone, place from wrist 0 to knuckle 1).

    Hand frame: x along the fingers, y towards the thumb, z towards the back of the hand. ``index``: knuckle of the index finger, ``radius``: of the thumb behind its knuckle,
    ``border``: a point of the skin at the thumb side of the wrist; the hand runs from there to the thumb without a dent."""
    o = {**DEFAULTS, **(options or {})}
    c, r, share, at = [], [], [], []
    d = knuckle - base
    L = np.linalg.norm(d)
    n = max(int(L / step), 8)
    for t in np.linspace(0, 1, n):                               # the bone and what covers it all round
        c.append(base + t * d)
        r.append(radius * (o["bone_radius"] + (1 - o["bone_radius"]) * t))
        share.append(0.35 + 0.65 * min(t / 0.35, 1))
        at.append(t)
    if border is not None:
        w, q = o["bone_radius"] * radius, np.array(border, float)
        q[1] -= w + 0.0008
        for s in np.linspace(0, 1, max(int(np.linalg.norm(q - base) / step), 4)):
            c.append(base + s * (q - base))
            r.append(w)
            share.append(0.35 * (1 - s))
            at.append(0.0)
    u = d / L
    ulnar = np.array([0.0, -1.0, 0.0]) + u[1] * u
    ulnar /= np.linalg.norm(ulnar)
    palm = np.cross(u, ulnar)
    palm *= -np.sign(palm[2])
    for where, size, s, end in (("ball", "ball_radius", 0.65, 1.0), ("slope", "slope_radius", 0.30, o["slope_end"])):      # the ball of the thumb and its slope
        for t in np.linspace(0.02, 0.86, n) * end:
            b = np.sin(np.pi * t / end) ** 0.7
            c.append(base + t * d + radius * b * (o[where][0] * palm + o[where][1] * ulnar))
            r.append(radius * (o[size][0] + o[size][1] * b))
            share.append(s * min(t / 0.35, 1))
            at.append(t)
    far = o["web_reach"] * index
    near = np.array([base[0], 0.45 * index[1], 0.5 * index[2]])
    for t in np.linspace(0.05, 1, max(int(L / (2 * step)), 8)):  # the web, rung by rung from the wrist to its free edge
        a, b = base + t * d, near + t * (far - near)
        span = np.linalg.norm(b - a)
        for v in np.linspace(0, 1, max(int(span / (2 * step)), 5)):
            m = 4 * v * (1 - v)
            c.append(a + v * (b - a) - o["web_dip"] * span * t ** 3 * m * (0.5 * (u + (far - near) / np.linalg.norm(far - near))))
            r.append(radius * (o["web"][0] * (1 - m) + m * ((1 - t ** 2) * o["web"][0] + t ** 2 * o["web"][1])))
            share.append(1 - v)
            at.append(t)
    return np.array(c), np.array(r), np.array(share), np.array(at)


def depth(X, balls):
    """(how deep each point lies in the balls, m; its nearest ball)."""
    c, r = balls[0], balls[1]
    best, at = np.full(len(X), -np.inf), np.zeros(len(X), int)
    for a in range(0, len(X), 2000):
        g = r - np.linalg.norm(X[a:a + 2000, None] - c[None], axis=2)
        at[a:a + 2000] = g.argmax(1)
        best[a:a + 2000] = g.max(1)
    return best, at


# ------------------------------------------------------------------------------------------------ the skin over it
def drape(X, edges, free, balls=None, hold=60.0, steps=40, rounds=30):
    """The smoothest skin through the points round ``free`` that leaves no ball uncovered. Returns (positions, record).

    The balls are laid in from the wrist to the knuckle, one row after the other, as one would fill the gap with clay: the skin at the bottom of the gap
    between thumb and hand is carried outwards by the filling, and is never pushed through it."""
    import scipy.sparse as sp
    import scipy.sparse.linalg as sl
    A = np.where(mo.grow(free, edges, 2))[0]
    loc = np.full(len(X), -1)
    loc[A] = np.arange(len(A))
    e = loc[edges]
    e = e[(e >= 0).all(1)]
    n = len(A)
    W = sp.coo_matrix((np.ones(2 * len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n)).tocsr()
    d = np.asarray(W.sum(1)).ravel()
    L = sp.diags(d) - W
    B = (L @ sp.diags(1 / np.maximum(d, 1)) @ L).tocsr()
    f, h = loc[np.where(free)[0]], loc[A[~free[A]]]
    K, rhs = B[f][:, f].tocsc(), -(B[f][:, h] @ X[A[h]])
    Y = X.copy()
    ids = A[f]
    Y[ids] = sl.spsolve(K, rhs).reshape(-1, 3)
    if balls is None:
        return Y, {"free": len(ids), "covered": 0}
    m = len(ids)
    K3 = sp.kron(K, sp.identity(3), format="csc")
    active, k, total = np.zeros(m, bool), 0, 0
    for s in np.r_[np.linspace(0, 1, steps), np.ones(1)]:
        now = [b[balls[3] <= s + 1e-9] for b in balls[:2]]
        if not len(now[0]):
            continue
        for k in range(rounds if s == 1 else 3):
            g, at = depth(Y[ids], now)
            nrm = Y[ids] - now[0][at]
            nrm /= np.maximum(np.linalg.norm(nrm, axis=1), 1e-9)[:, None]
            new = (g > 0) | (active & (g > -3e-4))               # inside a ball or resting on it; skin that wants to leave is let go
            if s == 1 and k and (new == active).all() and g.max() < 2e-4:
                break
            active = new
            i = np.where(active)[0]
            if not len(i):
                break
            to = now[0][at[i]] + (now[1][at[i]] + 1e-5)[:, None] * nrm[i]
            N = sp.csr_matrix((nrm[i].ravel(), (np.repeat(np.arange(len(i)), 3), (3 * i[:, None] + np.arange(3)).ravel())), shape=(len(i), 3 * m))
            Z = sl.spsolve((K3 + hold * (N.T @ N)).tocsc(), rhs.ravel() + hold * (N.T @ np.einsum("ij,ij->i", nrm[i], to)))
            Y[ids] = Z.reshape(-1, 3)
            total += 1
    g, _ = depth(Y[ids], balls)
    return Y, {"free": m, "covered": int(active.sum()), "solves": total, "still_uncovered_mm": round(float(max(g.max(), 0)) * 1000, 2)}


def spread(W, edges, free, target, pull, passes=60):
    """Bone weights of the free skin: evened out from the skin round it, drawn to ``target`` where ``pull`` (0..1) says so."""
    A = neighbours(edges, len(W))
    deg = np.maximum(np.asarray(A.sum(1)).ravel(), 1)
    i = np.where(free)[0]
    Ai = A[i].multiply(1 / deg[i][:, None]).tocsr()
    out = W.copy()
    p = pull[i][:, None]
    for _ in range(passes):
        out[i] = (1 - p) * (Ai @ out) + p * target[i]
    return out / np.maximum(out.sum(1, keepdims=True), 1e-12)


# ------------------------------------------------------------------------------------------------ one hand
def triangles(quads):
    return np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]])


def roll(h, X, own, options=None):
    """The thumb turned about its own middle line until its flat side faces the way it bends. Returns (places, degrees turned).

    ``own``: points of the thumb. A thumb is wider from side to side than from nail to pad. It bends towards the pad; which way that is shows in the thumb's own
    curve at rest, or, for a straight thumb, follows from the usual rest position (the pad looks towards the other fingers, turned about 60 degrees from the palm)."""
    from .finger_chain import Outline
    o = {**DEFAULTS, **(options or {})}
    H = h.head
    f = Outline(h.P, h.tris if np.linalg.det(h.H.T @ h.M) > 0 else h.tris[:, ::-1], np.where(np.isin(h.dom, [h.names.index("thumb_2") + 1, h.names.index("thumb_3") + 1]))[0],
                H["thumb_3"] - H["thumb_1"])
    a, b = h.dir["thumb_1"], h.dir["thumb_3"]
    side = np.cross(a, b)
    sharp = np.degrees(np.arcsin(min(np.linalg.norm(side), 1.0)))
    ax = h.dir["thumb_3"]
    up = np.array([0, 0, -1.0]) - (np.array([0, 0, -1.0]) @ ax) * ax                # towards the palm, square to the thumb
    up /= np.linalg.norm(up)
    in_ = np.cross(ax, up)
    in_ *= -np.sign(in_[1])                                     # towards the other fingers
    if sharp > o["straight_deg"]:
        pad = np.cross(side / np.linalg.norm(side), ax)
        want = np.degrees(np.arctan2(pad @ in_, pad @ up))
        if not o["roll_range"][0] <= want <= o["roll_range"][1]:
            want = float(np.clip(want, *o["roll_range"]))
    else:
        want = o["roll_rest"]
    have = np.degrees(np.arctan2(h.pal["thumb_3"] @ in_, h.pal["thumb_3"] @ up))
    turn = (want - have + 90) % 180 - 90                        # an oval has no front: the shorter way round will do
    if abs(turn) < o["roll_least"]:
        return X, 0.0, want, have
    s = (f.tip - X[own]) @ f.axis
    c = np.array([f.at(float(np.clip(q, 0.002, f.free))) - (q - np.clip(q, 0.002, f.free)) * f.axis for q in s])
    q = np.clip(s, 0.006, f.free - 0.006)
    d = np.array([f.at(float(v - 0.004)) - f.at(float(v + 0.004)) for v in q])
    d /= np.linalg.norm(d, axis=1)[:, None]
    way = np.sign(np.cross(up, in_) @ ax)                        # a positive turn goes from the palm side towards the fingers
    r, k = X[own] - c, np.radians(turn) * way
    Y = X.copy()
    Y[own] = c + r * np.cos(k) + np.cross(d, r) * np.sin(k) + d * np.einsum("ij,ij->i", d, r)[:, None] * (1 - np.cos(k))
    return Y, float(turn), want, have


def rebuild(h, Q, quads, options=None):
    """New places and corner lists for one hand whose thumb lacks its base.

    ``h``: the hand (``grip.HandModel`` with joints measured in the skin), ``Q``: the whole skin in the hand's frame, ``quads``: its four-sided faces near the hand.
    Returns (places, quads, free points, share of the thumb's first bone per free point, record)."""
    o = {**DEFAULTS, **(options or {})}
    n, H = len(Q), h.head
    base, knuckle = H["thumb_1"], H["thumb_2"]
    use, own = known = sides(quads)
    col = {k: i + 1 for i, k in enumerate(h.names)}
    of = lambda *names: h.index[np.isin(h.dom, [col[k] for k in names])]
    seg = of("thumb_2", "thumb_3")
    seg = np.array([v for v in seg if v in own])
    start = int(seg[np.argmin(np.linalg.norm(Q[seg] - 0.5 * (knuckle + H["thumb_3"]), axis=1))])
    R = rings(Q, quads, start, -h.dir["thumb_2"], known)
    size = len(R[0])
    u = knuckle - base
    long = np.linalg.norm(u)
    u /= long
    c = Q[R[-1]].mean(0)
    away = float(np.linalg.norm(c - base - np.clip((c - base) @ u, 0, 0.6 * long) * u))
    level = lambda p: (H["thumb_tip"] - p) @ h.dir["thumb_2"]
    tube = np.zeros(n, bool)
    tube[np.concatenate(R)] = True
    tube[seg[level(Q[seg]) < level(Q[R[0]].mean(0)) + 0.004]] = True
    rec = {"rings_behind_the_middle_of_the_thumb": len(R), "points_round_the_thumb": size, "joined_away_from_the_first_bone_mm": round(away * 1000, 1), "rejoined": False}
    Q0 = Q
    if o["roll"]:
        k = min(range(len(R)), key=lambda i: np.linalg.norm(Q[R[i]].mean(0) - knuckle))
        stays = tube.copy()
        stays[np.concatenate(R[k + 2:])] = False                 # what lies behind the knuckle is laid anew below
        Q, turned, want, have = roll(h, Q, np.where(stays)[0], o)
        rec.update(rolled_deg=round(turned, 1), pad_from_the_palm_deg=[round(float(have), 1), round(float(want), 1)])
    X, hand = Q.copy(), np.zeros(n, bool)
    hand[h.index] = True
    if away > o["misplaced_m"]:
        T = triangles(quads)
        skin = np.unique(T[~tube[T].any(1)])
        s = np.linspace(0.15, 1.2, 211)
        line = base + s[:, None] * (knuckle - base)
        out = line[int(np.argmin(np.linalg.norm(line[:, None] - Q[skin][None], axis=2).min(1)))]           # where the first bone leaves the hand
        half, g = size // 8, None
        for v in skin[np.argsort(np.linalg.norm(Q[skin] - out, axis=1))][:80]:
            g = patch(quads, int(v), half, known)
            if g and not tube[list(g[0].values())].any():
                break
            g = None
        if g is None:
            raise ValueError("no regular patch of skin where the thumb belongs")
        neck = np.zeros(n, bool)
        neck[np.concatenate(R[-9:-1])] = True
        best = None
        for turn in range(size):
            new, guess = rejoin(Q, quads, R[-2], R[-1], *g, turn=turn)
            q = quads.copy()
            for k, w in new.items():
                q[k] = w
            e, _ = tension(Q, quad_edges(q), neck)
            if best is None or e < best[0]:
                best = (e, q, guess)
        _, quads, guess = best
        plug = np.array(sorted(guess))
        X[plug] = [guess[v] for v in plug]
        E = quad_edges(quads)
        m = np.zeros(n, bool)
        m[plug] = True
        near = mo.grow(m, E, o["hole_rows"])
        i = np.where(near)[0]
        near[i] = np.linalg.norm(X[i][:, None] - X[plug][None], axis=2).min(1) < o["hole_m"]
        near[R[-2]] = False
        near = near & ~tube | m | np.isin(np.arange(n), R[-1])
        X = flatten(X, triangles(quads), near)
        free = near
        rec.update(rejoined=True, moved_joint_mm=round(float(np.linalg.norm(c - out)) * 1000, 1), closed_with_quads=len(g[1]))
        thumb_rings = R[:-1]
    else:
        E, free, thumb_rings = quad_edges(quads), np.zeros(n, bool), R
    k = min(range(len(R)), key=lambda i: np.linalg.norm(Q[R[i]].mean(0) - knuckle))
    ring = Q[R[k]] - Q[R[k]].mean(0)
    r = 0.25 * float(np.ptp(ring @ h.axis["thumb_2"]) + np.ptp(ring @ h.pal["thumb_2"]))
    wrist = Q[np.unique(quads)]
    wrist = wrist[np.abs(wrist[:, 0] + o["wrist_m"]) < 0.004]
    balls = flesh(base, knuckle, H["index_1"], r, o, border=wrist[np.argmax(wrist[:, 1])])
    t = np.zeros(n, bool)
    t[np.concatenate(thumb_rings)] = True
    fingers = np.zeros(n, bool)
    fingers[of(*(f"{f}_{j}" for f in ("index", "middle", "ring", "pinky") for j in (1, 2, 3)))] = True
    deep = np.full(n, -1.0)
    deep[h.index] = depth(X[h.index], balls)[0]
    f = (t & (level(X) > level(knuckle) - o["keep_m"])) | (hand & ~t & ~tube & ~fingers & (deep > -o["reach_m"]))
    f = mo.grow(f, E, 1)
    f = ~mo.grow(~f, E, 1) & ~fingers
    f = _piece(f, E, int(thumb_rings[-1][0]))
    X, d = drape(X, E, f, balls)
    free |= f | (np.linalg.norm(X - Q0, axis=1) > 1e-7)
    g, at = depth(X[free], balls)
    share = np.zeros(n)
    share[free] = np.where(g > -0.004, balls[2][at], 0)
    rec.update(thumb_radius_mm=round(r * 1000, 1), skin=d, moved_mm=[round(float(v) * 1000, 1) for v in np.percentile(np.linalg.norm(X - Q0, axis=1)[free], [50, 95, 100])])
    return X, quads, free, (share, balls), rec


def _piece(mask, edges, seed):
    from .repair import connected
    return connected(mask, edges, seed)


# ------------------------------------------------------------------------------------------------ package in, package out
def _groups_of(me, points):
    g0, gg, gv = me._raw
    return [dict(zip(gg[g0[i]:g0[i + 1]].tolist(), np.asarray(gv[g0[i]:g0[i + 1]], float).tolist())) for i in points]


def adapt_package(src, dst, sk, chain, rest, options=None):
    """Write a copy of the model package ``src`` to the new folder ``dst`` whose thumbs have a base. Returns the record that is also stored in the package.

    ``rest`` is the standing surface of the body, ``chain`` the arm chain (``arm.ArmChain``). Points keep their numbers; the points round the base of the
    thumbs move, a few faces get other corners, and the moved skin gets bone weights of its own. The source is only read."""
    import json
    from pathlib import Path

    from .deform import ModelPackage
    from .grip import HandModel
    src, dst = Path(src), Path(dst)
    if dst.exists() and any(dst.iterdir()):
        raise FileExistsError(f"{dst} is not empty; an adapted package never replaces another one")
    pkg = ModelPackage(src)
    me = pkg.body
    p = f"m{me.rec['index']}_"
    four = np.where(me.poly_total == 4)[0]
    allq = me.loop_v[me.poly_start[four][:, None] + np.arange(4)].astype(int)
    new, loop_v = np.asarray(rest, float).copy(), me.loop_v.copy()
    uv = None if me.uv is None else me.uv.copy()
    changed, sides_, weight = np.zeros(me.n, bool), {}, {}
    name = {g: i for i, g in enumerate(me.groups)}
    for side in "RL":
        h = HandModel(pkg, sk, side, chain.side[side], rest, me.tris, joints="skin")
        Q = h.to_hand(rest)
        near = np.where(np.linalg.norm(Q[allq].mean(1), axis=1) < 0.24)[0]
        Y, quads, free, (share, _), rec = rebuild(h, Q, allq[near], options)
        new[free] = ((Y[free] @ h.H.T) + h.wjc) @ h.M
        E = quad_edges(quads)
        # bone weights: the thumb's first bone carries what lies on it, the rest is evened out from the skin round it
        around = np.where(mo.grow(free, E, 1))[0]
        rows = _groups_of(me, around)
        used = sorted({g for r in rows for g in r} | {name[h.bone["thumb_1"]], name[sk.side_bone("hand", side)]})
        at = {g: k for k, g in enumerate(used)}
        W = np.zeros((me.n, len(used)))
        for i, r in zip(around, rows):
            for g, w in r.items():
                W[i, at[g]] = w
        W /= np.maximum(W.sum(1, keepdims=True), 1e-9)
        first, hand = at[name[h.bone["thumb_1"]]], at[name[sk.side_bone("hand", side)]]
        goal = np.zeros_like(W)
        goal[:, first], goal[:, hand] = share, 1 - share
        beyond = np.zeros(me.n, bool)                            # rings beyond the knuckle keep the model's own weights
        beyond[h.index] = (h.head["thumb_tip"] - h.P) @ h.dir["thumb_2"] < (h.head["thumb_tip"] - h.head["thumb_2"]) @ h.dir["thumb_2"]
        f = free & ~beyond
        W = spread(W, E, f, goal, np.where(share > 0, 0.35, 0.0))
        for i in np.where(f)[0]:
            r = W[i]
            r = np.where(r < 0.004, 0, r)
            weight[int(i)] = {used[k]: float(r[k] / r.sum()) for k in np.argsort(-r)[:4] if r[k] > 0}
        # corner lists, and the texture places of the corners that changed
        old = allq[near]
        for k in np.where((quads != old).any(1))[0]:
            s = int(me.poly_start[four[near[k]]])
            loop_v[s:s + 4] = quads[k]
        if uv is not None:
            _carry_uv(uv, me, four[near], old, quads)
        changed |= free
        rec["points_moved"] = int(free.sum())
        rec["faces_with_other_corners"] = int((quads != old).any(1).sum())
        sides_[side] = rec
    arrays = {k: pkg.arrays[k] for k in pkg.arrays.files}
    static = np.asarray(rest, float) - me.co
    rp_file = src / "repairs.npz"
    extra = dict(np.load(rp_file)) if rp_file.exists() else None
    if extra is not None and json.loads(str(extra["meta"]))["mesh"] == me.name:
        i = extra["index"]
        gone = changed[i]
        static[i[gone]] -= extra["delta"][gone]                  # the older repair ends where the thumb is built anew
        extra["index"], extra["delta"] = i[~gone], extra["delta"][~gone]
        if "w_index" in extra:
            k = ~np.isin(extra["w_index"], np.array(sorted(weight), int))
            extra["w_index"], extra["w_bone"], extra["w"] = extra["w_index"][k], extra["w_bone"][k], extra["w"][k]
    co = me.co.copy()
    co[changed] = new[changed] - static[changed]
    arrays[p + "co"] = co
    arrays[p + "loop_v"] = loop_v.astype(arrays[p + "loop_v"].dtype)
    if uv is not None:
        arrays[p + "uv"] = uv
    if me.corner_normals is not None:
        rest2 = np.where(changed[:, None], new, rest)
        from .deform import triangulate
        N = mo.vertex_normals(rest2, triangulate(rest2, loop_v, me.poly_start, me.poly_total)[0])
        cn = me.corner_normals.copy()
        k = np.where(mo.grow(changed, quad_edges(np.where(True, loop_v[me.poly_start[four][:, None] + np.arange(4)], 0)), 1)[loop_v])[0]
        cn[k] = N[loop_v[k]]
        arrays[p + "corner_normals"] = cn.astype(me.corner_normals.dtype)
    g0, gg, gv = me._raw
    G, V, st = [], [], [0]
    for i in range(me.n):
        r = weight.get(i)
        if r is None:
            G.append(gg[g0[i]:g0[i + 1]])
            V.append(np.asarray(gv[g0[i]:g0[i + 1]], float))
        else:
            G.append(np.array(list(r), int))
            V.append(np.array(list(r.values())))
        st.append(st[-1] + len(G[-1]))
    arrays[p + "w_start"], arrays[p + "w_group"], arrays[p + "w_val"] = np.array(st, np.int32), np.concatenate(G).astype(np.int16), np.concatenate(V)
    meta = json.loads((src / "package.json").read_text())
    meta["adapted_thumbs"] = {"what": "base of the thumbs rebuilt from the hand's own parts", "status": "DRAFT, experimental copy", "from": src.name,
                              "options": {**DEFAULTS, **(options or {})}, "sides": sides_}
    dst.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(dst / "package.npz", **arrays)
    (dst / "package.json").write_text(json.dumps(meta))
    if extra is not None:
        np.savez_compressed(dst / "repairs.npz", **extra)
    return meta["adapted_thumbs"]


def _carry_uv(uv, me, polys, old, quads):
    """Texture places for faces with other corners. A face that moved with its own points keeps its places; a face that now joins two parts takes them all from one part,
    so that no face reaches across the picture."""
    moved = (quads != old).any(1)
    where = {}
    for k in np.where(~moved)[0]:
        s = int(me.poly_start[polys[k]])
        for j, v in enumerate(old[k].tolist()):
            where.setdefault(v, uv[s + j].copy())
    for k in np.where(moved)[0]:
        s, q, o = int(me.poly_start[polys[k]]), quads[k].tolist(), set(old[k].tolist())
        if len(o & set(q)) >= 1 and len({v for v in q if v in where}) < 4:
            continue                                             # inner faces of the patch: their own places still fit together
        a = where.get(q[0], uv[s])
        b = where.get(q[1], a)
        for j, x in enumerate((a, b, b, a)):
            uv[s + j] = x
