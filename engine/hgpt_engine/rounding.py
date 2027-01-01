"""A finer, rounder or calmer net where a part of a person is modelled too coarsely (the rim of an ear, the corner of the jaw, the bend under the chin).

Seen close up, the outline of a thin part shows the straight edges of its triangles; no evening of the points removes that, only more triangles do.
``rounded`` divides every triangle of the part into four and puts the points where Loop's subdivision puts them, so the surface becomes round instead of
staying a polyhedron.

Where rows of points alternate a little in height (a comb of triangles 10 mm long and 2 mm wide in the bend between jaw and neck), a rounded net would only draw
the comb more sharply. There the needles are divided first, without leaving the surface (``finer_m``), and the surface is evened afterwards (``even_m``) like a
thin elastic plate: short waves go, the form of the bend stays.

Around a part nothing changes: its border keeps its place, and the triangles beside it are divided so that the net stays closed. New points are mixtures of old
ones, so bone weights, shapes and picture coordinates carry over (tools/round_part.py). Meant for parts that ride on one bone or move very little.

A part is a box, {"low": [x, y, z], "high": [x, y, z]}, or everything within a distance of a line, {"line": [[x, y, z], ...], "within_m": r}, or several of these
taken together as one, {"any": [...]}; metres of the standing model; "both_sides": true (the default) takes the other side of the body as well."""
from __future__ import annotations

import numpy as np

from .eyelids import Net, refine, smooth01


def share(P, b, fade_m=0.006):
    """0 outside the part ``b``, 1 from ``fade_m`` inside its border on."""
    P = np.asarray(P, float)
    if "any" in b:
        return np.max([share(P, {"both_sides": b.get("both_sides", True), **q}, fade_m) for q in b["any"]], axis=0)
    if b.get("both_sides", True):
        P = np.column_stack([np.abs(P[:, 0]), P[:, 1:]])
    if "line" in b:
        L, d = np.asarray(b["line"], float), np.full(len(P), np.inf)
        for p, q in zip(L[:-1], L[1:]):
            t = np.clip((P - p) @ (q - p) / max((q - p) @ (q - p), 1e-18), 0, 1)
            d = np.minimum(d, np.linalg.norm(P - p - t[:, None] * (q - p), axis=1))
        return smooth01((b["within_m"] - d) / fade_m)
    low, high = np.asarray(b["low"], float).copy(), np.asarray(b["high"], float)
    if b.get("both_sides", True) and low[0] <= 0:
        low[0] = -np.inf                                               # the middle of the body is no border
    return smooth01(np.minimum(P - low, high - P).min(1) / fade_m)


def most_share(P, parts, fade_m=0.010):
    """The largest share of the parts at every point."""
    return np.max([share(P, b, fade_m) for b in parts], axis=0)


def light(before, now, s):
    """Light directions after the change. At the border of a part the finer net still lies in the flat triangles of the old one; taken from the surface, the light would
    show those facets. So it goes over from the old directions, spread over the new points (``before``), to those of the new surface (``now``) with the share ``s``."""
    unit = lambda v: v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-30)
    return unit((1 - s)[:, None] * unit(before) + s[:, None] * now)


LOOSE = 1e-5                # m; a point of the finer net that leaves the old surface by more than this in any played moment gets shapes of its own


def _frames(P, tri, row, of, at, other):
    """An upright cross (direction to a neighbour, across, normal of the surface) at the points ``at``; it turns and twists with the skin."""
    unit = lambda v: v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-30)
    n = np.cross(P[tri[:, 1]] - P[tri[:, 0]], P[tri[:, 2]] - P[tri[:, 0]])[of]
    n = unit(np.stack([np.bincount(row, n[:, k], len(at)) for k in range(3)], 1))
    t = P[other] - P[at]
    t = unit(t - np.einsum("ij,ij->i", t, n)[:, None] * n)
    return np.stack([t, np.cross(n, t), n], 2)


def carried(old, new, mix, moments, loose_m=LOOSE):
    """Let every point of the finer net go where the old surface went, and let what was moved by the evening turn along with the skin.

    ``old``, ``new``: the playable mesh (runtime.RuntimeMesh) before and after; ``new`` in its final standing form. ``mix``: shares of the old points in the new ones.
    ``moments``: [(time, bone matrices), ...]. A new point can hang on four bones only, and near a joint its neighbours hang on different ones, each with shapes that
    belong to its own. The mean of those shapes is wrong for the mean point: it would stand out of the skin like a splinter. So the shapes of such points are worked
    out anew, by least squares over all moments, for the bones they really have. Returns what was off before and after (m) and the number of points."""
    unit = lambda v: v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-30)
    n0, T, K = len(old.base), new.tris, new.curve.shape[1]
    flat = np.asarray(mix @ old.base)
    some = np.flatnonzero((np.abs(new.base - flat).max(1) > 0) | (np.arange(len(new.base)) >= n0))
    if not len(some) or not K:
        return {"points": 0, "off_before_m": 0.0, "off_after_m": 0.0}
    tri = T[np.isin(T, some).any(1)]
    sub = np.unique(tri)
    tri, at = np.searchsorted(sub, tri), np.searchsorted(sub, some)
    place = np.full(len(sub), -1)
    place[at] = np.arange(len(at))
    of, corner = np.nonzero(place[tri] >= 0)
    row = place[tri[of, corner]]
    far = np.zeros(len(at)) - 1
    other = np.zeros(len(at), int)
    M, Z = mix[sub], flat[sub]
    for turn in (1, 2):                                                 # the farthest neighbour gives the steadiest direction
        q = tri[of, (corner + turn) % 3]
        L = np.linalg.norm(Z[q] - Z[at[row]], axis=1)
        o = np.argsort(L)
        best = np.full(len(at), -1)
        best[row[o]] = o
        better = L[best] > far
        other[better], far[better] = q[best[better]], L[best[better]]
    stand = _frames(Z, tri, row, of, at, other)
    d = (new.base - flat)[some]
    lit = new.n0[some] - unit(np.asarray(mix[some] @ old.n0))
    w, b = new.weights[some].astype(float), new.bones[some]
    want, face, off, askew = [], [], np.zeros(len(some)), np.zeros(len(some))
    for t, S in moments:
        P = np.asarray(M @ old.positions(t, S))
        turn = np.einsum("vij,vkj->vik", _frames(P, tri, row, of, at, other), stand)
        aim = P[at] + np.einsum("vij,vj->vi", turn, d)
        A = np.einsum("vk,vkij->vij", w, S[b])
        back = np.linalg.inv(A[:, :, :3])
        want.append((np.einsum("vij,vj->vi", back, aim - A[:, :, 3]) - new.base[some]).astype(np.float32))
        off = np.maximum(off, np.linalg.norm(new.positions(t, S)[some] - aim, axis=1))
        n = unit(unit(np.asarray(mix[some] @ old.normals(t, S))) + np.einsum("vij,vj->vi", turn, lit))
        askew = np.maximum(askew, np.linalg.norm(new.normals(t, S)[some] - n, axis=1))
        face.append((unit(np.einsum("vij,vj->vi", back, n)) - new.n0[some]).astype(np.float32))
    G = np.linalg.pinv(np.stack([new.at(t) for t, _ in moments]), rcond=1e-6)
    told = {"points": int((off > loose_m).sum()), "off_before_m": float(off.max())}
    C = np.stack([new.at(t) for t, _ in moments])
    for points, which, need, aims in (("vertices", "shapes", off > loose_m, want), ("normal_vertices", "turns", (off > loose_m) | (askew > 0.01), face)):
        Q = np.stack([a[need] for a in aims]).astype(float)
        fit = np.einsum("km,mvi->kvi", G, Q)
        if which == "shapes":
            left = np.linalg.norm(np.einsum("mk,kvi->mvi", C, fit) - Q, axis=2)
            told["off_after_m"] = float(max(left.max(initial=0), off[~need].max(initial=0)))
        have, S = getattr(new, points), getattr(new, which)
        stay = ~np.isin(have, some[need])
        both = np.r_[have[stay], some[need]]
        o = np.argsort(both)
        setattr(new, points, both[o]), setattr(new, which, np.concatenate([S[:, stay], fit], 1)[:, o])
    return told


def to_round(b):
    """Is this part to be rounded? Yes unless it asks for dividing or evening and says nothing about it."""
    return bool(b.get("round", not (b.get("finer_m") or b.get("even_m"))))


def part(X, T, parts):
    """Triangles with all corners inside one of the parts."""
    hit = np.zeros(len(T), bool)
    for b in parts:
        hit |= (share(X, b) > 0)[T].all(1)
    return hit


def well_shaped(X, T, corner=None, rounds=200, flat_deg=40.0):
    """The same surface through the same points with better shaped triangles: an edge between two triangles is turned over where the other diagonal is the better one
    (Delaunay's rule), except across a real crease. ``corner`` (triangles, 3, k): values at the corners, such as picture coordinates; an edge with different values on
    its two sides is a seam and stays. Returns the triangles and, for every corner, the number of the old corner (3 * triangle + place) whose values it takes over."""
    X, T = np.asarray(X, float), np.asarray(T, int).copy()
    K = np.arange(3 * len(T)).reshape(-1, 3)
    value = None if corner is None else np.asarray(corner, float).reshape(3 * len(T), -1)
    unit = lambda v: v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-30)
    normal = lambda t: unit(np.cross(X[t[:, 1]] - X[t[:, 0]], X[t[:, 2]] - X[t[:, 0]]))

    def angle(at, p, q):
        u, v = X[p] - X[at], X[q] - X[at]
        return np.arctan2(np.linalg.norm(np.cross(u, v), axis=1), np.einsum("ij,ij->i", u, v))
    for _ in range(rounds):
        m = len(T)
        a, b = np.r_[T[:, 0], T[:, 1], T[:, 2]], np.r_[T[:, 1], T[:, 2], T[:, 0]]
        o, of = np.r_[T[:, 2], T[:, 0], T[:, 1]], np.tile(np.arange(m), 3)
        key = np.minimum(a, b) * len(X) + np.maximum(a, b)
        order = np.argsort(key, kind="stable")
        k = key[order]
        first = np.where((k[1:] == k[:-1]) & np.r_[True, k[1:-1] != k[:-2]] & np.r_[k[2:] != k[1:-1], True])[0]
        i, j = order[first], order[first + 1]                           # the two sides of every inner edge
        ca, cb, co = np.r_[K[:, 0], K[:, 1], K[:, 2]], np.r_[K[:, 1], K[:, 2], K[:, 0]], np.r_[K[:, 2], K[:, 0], K[:, 1]]
        proper = a[i] == b[j]
        if value is not None:
            proper &= (np.abs(value[ca[i]] - value[cb[j]]).max(1) < 1e-6) & (np.abs(value[cb[i]] - value[ca[j]]).max(1) < 1e-6)
        i, j = i[proper], j[proper]
        p, q, c, d, t1, t2 = a[i], b[i], o[i], o[j], of[i], of[j]        # triangles p q c and q p d
        gain = angle(c, p, q) + angle(d, p, q) - np.pi
        flat = np.einsum("ij,ij->i", normal(T)[t1], normal(T)[t2]) > np.cos(np.radians(flat_deg))
        new = normal(np.column_stack([c, d, q])), normal(np.column_stack([d, c, p]))
        same = np.minimum(np.einsum("ij,ij->i", new[0], normal(T)[t1]), np.einsum("ij,ij->i", new[1], normal(T)[t2])) > 0.5
        there = np.isin(np.minimum(c, d) * len(X) + np.maximum(c, d), k)
        want = np.where((gain > 1e-6) & flat & same & ~there)[0]
        if not len(want):
            break
        want = want[np.argsort(-gain[want], kind="stable")]
        rank = np.full(m, len(want))                                    # every triangle takes part in one turn per round: that of its worst edge
        np.minimum.at(rank, t1[want], np.arange(len(want)))
        np.minimum.at(rank, t2[want], np.arange(len(want)))
        go = want[(rank[t1[want]] == np.arange(len(want))) & (rank[t2[want]] == np.arange(len(want)))]
        pair = np.minimum(c[go], d[go]) * len(X) + np.maximum(c[go], d[go])
        go = go[np.sort(np.unique(pair, return_index=True)[1])]
        i, j = i[go], j[go]
        T[t1[go]], T[t2[go]] = np.column_stack([c[go], d[go], q[go]]), np.column_stack([d[go], c[go], p[go]])
        K[t1[go]], K[t2[go]] = np.column_stack([co[i], co[j], cb[i]]), np.column_stack([co[j], co[i], ca[i]])
    return T, K


def evened(X, T, parts):
    """Places of the points after evening the parts that ask for it: ``"even_m"``: waves shorter than this go, larger forms stay.

    The part is treated as a thin elastic plate held by the skin around it, measured on the surface itself (``well_shaped``), so that needles and slivers of the net
    cause no ripples and do not drag points along. The surface goes on without a bend at the border. Across the surface a point moves by little more than ``"most_m"`` (default 2 mm), along it freely."""
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.linalg import splu
    X = np.asarray(X, float).copy()
    for b in parts:
        wave = float(b.get("even_m", 0.0))
        if not wave:
            continue
        s = share(X, b)
        t = T[s[T].max(1) > 0]
        near = np.zeros(len(X), bool)
        for _ in range(2):                                             # two rings further: the plate is held at place and slope
            near[t] = True
            t = T[near[T].any(1)]
        use, F = np.unique(t, return_inverse=True)
        F, Q, n = F.reshape(-1, 3), X[use], len(use)
        ring = np.bincount(T.ravel(), minlength=len(X))[use] != np.bincount(F.ravel(), minlength=n)
        F = well_shaped(Q, F)[0]
        twice = np.linalg.norm(np.cross(Q[F[:, 1]] - Q[F[:, 0]], Q[F[:, 2]] - Q[F[:, 0]]), axis=1)
        L = coo_matrix((n, n)).tocsr()
        for k in range(3):
            i, j, o = F[:, k], F[:, (k + 1) % 3], F[:, (k + 2) % 3]
            w = np.clip(np.einsum("ij,ij->i", Q[i] - Q[o], Q[j] - Q[o]) / np.maximum(twice, 1e-12) / 2, 0.001, 50.0)
            L = L + coo_matrix((np.r_[w, w], (np.r_[i, j], np.r_[j, i])), (n, n)).tocsr()
        L = L - diags(np.asarray(L.sum(1)).ravel())
        area = np.maximum(np.bincount(F.ravel(), np.repeat(twice / 6, 3), n), 1e-9)
        whole = np.ones(n, bool)
        whole[ring] = False                                            # the rim of the cut-out knows only some of its triangles
        K = diags(whole.astype(float)) @ L
        B = (K.T @ diags(1 / area) @ K).tocsr()
        free = np.where(s[use] > 0)[0]
        held = np.setdiff1d(np.arange(n), free)
        w = area * (2 * np.pi / np.maximum(wave * s[use], 1e-4)) ** 4
        Z = Q.copy()
        Z[free] = splu((B[free][:, free] + diags(w[free])).tocsc()).solve(w[free, None] * Q[free] - B[free][:, held] @ Q[held])
        N = np.zeros_like(Z)
        c = np.cross(Z[F[:, 1]] - Z[F[:, 0]], Z[F[:, 2]] - Z[F[:, 0]])
        for k in range(3):
            np.add.at(N, F[:, k], c)
        N /= np.maximum(np.linalg.norm(N, axis=1), 1e-30)[:, None]
        most, across = float(b.get("most_m", 0.002)), np.einsum("ij,ij->i", Z - Q, N)
        X[use] = Z + (most * np.tanh(across / most) - across)[:, None] * N
    return X


def rounded(net, inside):
    """One step of subdivision for the triangles ``inside`` (bool) of ``net``; ``net`` itself is changed."""
    X, T, inside, n = net.X.copy(), net.T.copy(), np.asarray(inside, bool), len(net.X)
    E = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1)
    opposite = np.concatenate([T[:, 2], T[:, 0], T[:, 1]])
    of = np.tile(np.arange(len(T)), 3)
    edges, k, count = np.unique(E, axis=0, return_inverse=True, return_counts=True)
    k = k.ravel()
    mine = np.bincount(k, inside[of], len(edges))                      # how many triangles of the part lie at this edge
    todo = np.where(mine > 0)[0]
    a, b = edges[todo].T
    new = net.add(a, b, 0.5)
    net.split({(int(i), int(j)): (int(p), 0.5) for i, j, p in zip(a, b, new)})
    Y = net.X.copy()
    both = (mine == 2) & (count == 2)                                  # well inside: both neighbours belong to the part
    far = np.zeros((len(edges), 3))
    np.add.at(far, k, X[opposite])
    q = both[todo]
    Y[new[q]] = 0.375 * (X[a[q]] + X[b[q]]) + 0.125 * far[todo[q]]
    around, every = np.bincount(T.ravel(), np.repeat(inside, 3), n), np.bincount(T.ravel(), minlength=n)
    edge_of = np.zeros(n, bool)
    edge_of[edges[count != 2].ravel()] = True
    free = (every > 0) & (around == every) & ~edge_of
    valence, ring = np.zeros(n), np.zeros((n, 3))
    for i, j in ((0, 1), (1, 0)):
        np.add.at(valence, edges[:, i], 1)
        np.add.at(ring, edges[:, i], X[edges[:, j]])
    beta = np.where(valence == 3, 3 / 16, 3 / (8 * np.maximum(valence, 1)))
    Y[:n][free] = ((1 - valence * beta)[:, None] * X + beta[:, None] * ring)[free]
    net.X = Y


def finer(net, b, corner=None):
    """Divide the edges of part ``b`` down to ``"finer_m"`` and give the part well shaped triangles; ``net`` itself is changed, the surface stays."""
    refine(net, lambda P: share(P, b) > 0, float(b["finer_m"]), lambda P: share(P, {**b, **_wider(b)}) > 0)
    mine = np.where((share(net.X, b) > 0)[net.T].all(1))[0]
    T, K = well_shaped(net.X, net.T[mine], None if corner is None else net.corners(corner)[mine])
    net.T[mine], net.C[mine], net.at[mine] = T, net.C[mine].reshape(-1, 3)[K], net.at[mine].reshape(-1)[K]


def made(X, T, parts, corner=None):
    """The net (``Net``: places ``X``, triangles ``T``, and which mixture of old points and corners everything is) after all parts are done, one after another: divided,
    evened, rounded, as each asks. ``corner`` (triangles, 3, k): values at the corners of the old triangles that seams show in (picture coordinates, material)."""
    net = Net(np.asarray(X, float), np.asarray(T, int))
    for b in sorted(parts, key=lambda b: bool(b.get("finer_m"))):      # rounding divides too, and a turned edge cannot be divided any more
        if b.get("finer_m"):
            finer(net, b, corner)
        net.X = evened(net.X, net.T, [b])
        if to_round(b):
            rounded(net, part(net.X, net.T, [b]))
    return net


def _wider(b, by=0.02):
    """The same part with its border further out: where the long edges that cross it have their ends."""
    if "any" in b:
        return {"any": [{**q, **_wider(q, by)} for q in b["any"]]}
    return {"within_m": b["within_m"] + by} if "line" in b else {"low": (np.asarray(b["low"], float) - by).tolist(), "high": (np.asarray(b["high"], float) + by).tolist()}
