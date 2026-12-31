"""Rules every solved surface has to keep, whatever model or exercise: general, without a place or a point of any model in them.

* :func:`soften_creases` – no crease may be sharper than the net can show. Where the direction of the light turns by some 35 degrees or more from one point
  to the next, a player shows the crease as a saw edge, however smooth the shape itself is.
* :func:`round_edges` – the same for a fine net: there a ridge or the bottom of a groove can be as sharp as a knife although no single edge turns by much; it
  shows as a beaded bright line. What counts is the turn of the surface over a fixed length of some 3 mm, not from one point to the next.
* :func:`smooth_roughness` – a movement may not add roughness finer than some 6 mm that the model does not have. What is allowed is given for every point,
  measured with :func:`roughness` on the standing model and on its references. Natural curvature does not count.
* :func:`even_out` – where a joint folds the skin (the crook of the elbow), folds finer than two or three points of the net are only notches on the screen. They are
  averaged out over some 1.5 mm, straight in or out; the wider folds stay.
* :func:`slide` – skin slides over what lies under it. Where single edges are stretched too far while their neighbours are not, the points move within the
  surface; its shape stays. :func:`ease` does so only in a soft neighbourhood of such edges.
* :func:`steady` – corrections made for every moment by itself are evened out over time, so that none of them flickers.

All lengths in metres, all moves are limited, and every function returns the new points; nothing is changed in place."""
from __future__ import annotations

import numpy as np

from .meshops import _bary, closest_on_triangles, edges_of, face_normals, vertex_normals


def _neighbours(n, edges):
    import scipy.sparse as sp
    A = sp.coo_matrix((np.ones(2 * len(edges)), (np.r_[edges[:, 0], edges[:, 1]], np.r_[edges[:, 1], edges[:, 0]])), (n, n)).tocsr()
    return sp.diags(1 / np.maximum(np.asarray(A.sum(1)).ravel(), 1)) @ A


def turns(X, tris, edges):
    """Degrees by which the surface direction turns over every edge."""
    N = vertex_normals(X, tris)
    return np.degrees(np.arccos(np.clip((N[edges[:, 0]] * N[edges[:, 1]]).sum(1), -1, 1)))


def _limit(d, cap):
    return d * np.minimum(1, cap / np.maximum(np.linalg.norm(d, axis=1), 1e-15))[:, None]


def soften_creases(X, tris, start=24.0, full=34.0, cap=1e-3, where=None, rest=None, steps=40):
    """Points beside an edge that turns by more than ``start`` degrees go towards the middle of their neighbours, at ``full`` degrees with full strength,
    until no edge does or a point has moved by ``cap``. ``where``: share (0 to 1) per point, for skin nobody sees or that has to stay. ``rest``: the
    standing shape; a crease it has itself (the line between two muscles) belongs to the model and is left as it is."""
    X = np.asarray(X, float)
    e = edges_of(tris)
    M, Y, share = _neighbours(len(X), e), X.copy(), np.ones(len(X)) if where is None else np.asarray(where, float)
    e = e[share[e].max(1) > 0]
    from_ = start if rest is None else np.maximum(start, turns(np.asarray(rest, float), tris, e) + 3)
    for _ in range(steps):
        q = np.clip((turns(Y, tris, e) - from_) / (full - start), 0, 1)
        if not len(q) or q.max() <= 0:
            break
        v = np.zeros(len(X))
        np.maximum.at(v, e[:, 0], q)
        np.maximum.at(v, e[:, 1], q)
        v = np.maximum(v, M @ v)
        v = np.clip(np.maximum(v, M @ v), 0, 1) * share          # softly into the skin around
        Y = X + _limit(Y + 0.5 * v[:, None] * (M @ Y - Y) - X, cap)
    return Y


def _within(points, n, edges, rings):
    """Pairs of points: every one of ``points`` with all that lie within ``rings`` steps of the net."""
    import scipy.sparse as sp
    A = sp.coo_matrix((np.ones(2 * len(edges), np.float32), (np.r_[edges[:, 0], edges[:, 1]], np.r_[edges[:, 1], edges[:, 0]])), (n, n)).tocsr()
    Q = sp.coo_matrix((np.ones(len(points), np.float32), (np.arange(len(points)), points)), (len(points), n)).tocsr()
    for _ in range(rings):
        Q = Q @ A + Q
        Q.data[:] = 1
    Q = Q.tocoo()
    return points[Q.row], Q.col


def bend(X, tris, a, b, over=0.003):
    """How strongly the surface turns between the points ``a`` and ``b`` (one over the radius, 1/m); 0 for pairs that are not some ``over`` apart."""
    N, d = vertex_normals(X, tris), np.linalg.norm(X[b] - X[a], axis=1)
    t = 2 * np.arcsin(np.clip(np.linalg.norm(N[b] - N[a], axis=1) / 2, 0, 1))
    return np.where((d > 0.6 * over) & (d < 1.3 * over), t / np.maximum(d, 1e-9), 0)


def round_edges(X, tris, radius=0.0065, over=0.003, cap=0.003, where=None, rest=None, along=1.0, rings=5, steps=90):
    """Where the surface turns more sharply than ``radius`` over a length of ``over``, the points go towards the middle of their neighbours until it
    (nearly) does not, or have moved by ``cap``. ``along``: share of the way within the surface; below one half, small edges between two points that both
    move straight in or out get crushed. ``rest``: what the standing shape has itself (and a tenth more) is allowed. ``rings``: steps of the net that reach over the
    length. Edges get stretched and squeezed by this; let the skin slide afterwards (:func:`ease`)."""
    X, n = np.asarray(X, float), len(X)
    T, e, share = np.asarray(tris), edges_of(tris), np.ones(n) if where is None else np.asarray(where, float)
    I = np.flatnonzero(share > 0.02)
    if not len(I):
        return X.copy()
    a, b = _within(I, n, e, rings)
    k = (a < b) | (share[b] <= 0.02)
    a, b = a[k], b[k]
    limit = np.full(len(a), 1 / radius)
    if rest is not None:
        limit = np.maximum(limit, bend(np.asarray(rest, float), T, a, b, over) * 1.1)
    hot, near = bend(X, T, a, b, over) > 0.6 * limit, np.zeros(n, bool)
    near[a[hot]] = near[b[hot]] = True
    for _ in range(5):
        near[e[near[e].any(1)].ravel()] = True
    k, W = near[a] & near[b], np.flatnonzero(near)
    if not len(W):
        return X.copy()
    a, b, limit, Y, Ts = a[k], b[k], limit[k], X.copy(), T[near[T].any(1)]
    M = _neighbours(n, e)[W]
    own, at = M[:, W], np.full(n, -1)
    at[W] = np.arange(len(W))
    for i in range(steps):
        if i % 15 == 0:                                           # all pairs now and then, in between only those near the limit
            h = bend(Y, Ts, a, b, over) > 0.7 * limit
        q = np.clip((bend(Y, Ts, a[h], b[h], over) / limit[h] - 1) / 0.35, 0, 1)
        g = q > 0
        if not g.any():
            break
        v = np.zeros(len(W))
        np.maximum.at(v, at[a[h][g]], q[g])
        np.maximum.at(v, at[b[h][g]], q[g])
        v = np.maximum(v, own @ v)
        v = np.clip(np.maximum(v, own @ v), 0, 1) * share[W]
        d, N = M @ Y - Y[W], vertex_normals(Y, Ts)[W]
        up = (d * N).sum(1)[:, None] * N
        Y[W] = X[W] + _limit(Y[W] + 0.5 * v[:, None] * (up + along * (d - up)) - X[W], cap)
    return Y


def roughness(X, tris, radius=0.007, k=48, where=None, chunk=12000):
    """Height of every point over the smooth (quadratic) patch through its neighbours within ``radius``: wrinkles finer than that, not natural curvature.
    Neighbours that look another way (the other side of a fold) do not count; where the net is coarse the patch is widened."""
    from scipy.spatial import cKDTree
    X = np.asarray(X, float)
    N, t, out = vertex_normals(X, tris), cKDTree(X), np.zeros(len(X))
    idx = np.arange(len(X)) if where is None else np.flatnonzero(where)
    k = min(k, len(X))
    for a in range(0, len(idx), chunk):
        i = idx[a:a + chunk]
        d, j = t.query(X[i], k=k)
        n = N[i]
        u = np.cross(np.where(np.abs(n[:, 2:3]) < 0.8, [[0.0, 0.0, 1.0]], [[1.0, 0.0, 0.0]]), n)
        u /= np.maximum(np.linalg.norm(u, axis=1), 1e-30)[:, None]
        v, q = np.cross(n, u), X[j] - X[i][:, None]
        x, y, z = (q * u[:, None]).sum(2) / radius, (q * v[:, None]).sum(2) / radius, (q * n[:, None]).sum(2)
        same = ((N[j] * n[:, None]).sum(2) > 0.5) & (j != i[:, None])                   # the point itself does not vote
        w = np.clip(1 - (d / radius) ** 2, 0, 1) * same
        few = (w > 0).sum(1) < 9
        if few.any():
            wide = np.maximum(np.sort(d, 1)[:, min(14, k - 1)][:, None] * 1.3, radius)
            w = np.where(few[:, None], np.clip(1 - (d / wide) ** 2, 0, 1) * same, w)
        A = np.stack([np.ones_like(x), x, y, x * x, x * y, y * y], 2)
        W = w[:, :, None] * A
        out[i] = -np.linalg.solve(np.einsum("ijk,ijl->ikl", W, A) + 1e-6 * np.eye(6), np.einsum("ijk,ij->ik", W, z)[:, :, None])[:, 0, 0]
    return out


def smooth_roughness(X, tris, allowed, where=None, cap=7e-4, steps=14, near=2e-5, **patch):
    """Points rougher than ``allowed`` (per point or one number) come back along the surface direction until they are not, by ``cap`` at most."""
    X = np.asarray(X, float)
    zone = np.ones(len(X), bool) if where is None else np.asarray(where, bool)
    al = np.broadcast_to(np.asarray(allowed, float), len(X))
    M, Y, N = _neighbours(len(X), edges_of(tris)), X.copy(), vertex_normals(X, tris)
    r = roughness(Y, tris, where=zone, **patch)
    for _ in range(steps):
        over = np.where(zone, r - np.clip(r, -al, al), 0.0)
        act = np.abs(over) > near
        if not act.any():
            break
        s = np.where(act, over, 0.0)
        m = M @ s
        s = 0.5 * s + 0.5 * np.where(np.abs(m) < np.abs(s), m, s)
        Y = X + _limit(Y - 0.7 * s[:, None] * N - X, cap)
        for _ in range(3):
            act = act | (M @ act.astype(float) > 0)
        N, act = vertex_normals(Y, tris), act & zone
        r[act] = roughness(Y, tris, where=act, **patch)[act]
    return Y


def even_out(X, tris, width=0.0015, share=None, rounds=2, rings=6):
    """Folds finer than the net can show go: every point moves, straight in or out only, to the middle of the skin around it, weighted with its area and a soft
    ``width``. After two rounds a wave ten times as long as ``width`` keeps two thirds of its height, one four times as long less than a tenth. Skin that looks another way
    (the other side of a fold) does not count. ``share`` (0 to 1 per point): where and how much; ``rings``: steps of the net that reach over three widths."""
    X, T, n = np.asarray(X, float), np.asarray(tris), len(X)
    share = np.ones(n) if share is None else np.asarray(share, float)
    I = np.flatnonzero(share > 0)
    if not len(I):
        return X.copy()
    import scipy.sparse as sp
    a, b = _within(I, n, edges_of(T), rings)
    a, b, Y, at = np.r_[a, I], np.r_[b, I], X.copy(), np.full(n, -1)
    at[I] = np.arange(len(I))
    for _ in range(rounds):
        N = vertex_normals(Y, T)
        d = np.linalg.norm(Y[a] - Y[b], axis=1)
        k = (d < 3 * width) & ((d > 0) | (a == b))
        i, j = a[k], b[k]
        size = np.linalg.norm(np.cross(Y[T[:, 1]] - Y[T[:, 0]], Y[T[:, 2]] - Y[T[:, 0]]), axis=1) / 6
        w = np.exp(-0.5 * (d[k] / width) ** 2) * np.bincount(T.ravel(), np.repeat(size, 3), n)[j] * np.clip((N[i] * N[j]).sum(1), 0, 1) ** 2
        G = sp.csr_matrix((w, (at[i], j)), (len(I), n))
        G = sp.diags(1 / np.maximum(np.asarray(G.sum(1)).ravel(), 1e-30)) @ G
        M = G @ N
        M /= np.maximum(np.linalg.norm(M, axis=1), 1e-12)[:, None]
        Y[I] += share[I][:, None] * (((G @ Y - Y[I]) * M).sum(1)[:, None] * M)
    return Y


def slide(X, tris, rest, share, stretch=1.38, squeeze=1.45, steps=70, shortest=2e-4):
    """Points slide within the surface until no edge is longer than ``stretch`` times its length at rest, nor shorter than one ``squeeze``-th of it.
    ``share`` (0 to 1 per point) says where skin may slide and how freely; keep it at 0 where two skins touch, for they must not be pushed apart there."""
    from scipy.spatial import cKDTree
    X, rest, share = np.asarray(X, float), np.asarray(rest, float), np.asarray(share, float)
    e = edges_of(tris)
    e = e[(share[e] > 0).any(1)]
    L0 = np.linalg.norm(rest[e[:, 0]] - rest[e[:, 1]], axis=1)
    e, L0 = e[L0 > shortest], L0[L0 > shortest]
    N, Y, (a, b) = vertex_normals(X, tris), X.copy(), e.T
    for _ in range(steps):
        d = Y[b] - Y[a]
        L = np.linalg.norm(d, axis=1)
        over, under = np.clip(L / L0 - stretch, 0, None), np.clip(1 / squeeze - L / L0, 0, None)
        q = (over > 0) | (under > 0)
        if not q.any():
            break
        F, G, c = (over * 0.5 - under * 0.35)[:, None] * L0[:, None] * d / np.maximum(L, 1e-12)[:, None], np.zeros(X.shape), np.zeros(len(X))
        np.add.at(G, a, F)
        np.add.at(G, b, -F)
        np.add.at(c, a, q)
        np.add.at(c, b, q)
        G /= np.maximum(c, 1)[:, None]
        Y += 0.8 * share[:, None] * (G - (G * N).sum(1)[:, None] * N)
    i = np.flatnonzero(np.linalg.norm(Y - X, axis=1) > 1e-7)
    if len(i):                                                   # back onto the surface as it was
        T = np.asarray(tris)
        n = face_normals(X, T)
        C = np.hstack([X[T].mean(1), n * 0.01])                   # a triangle that looks another way is another sheet of skin
        near = cKDTree(C).query(np.hstack([Y[i], N[i] * 0.01]), k=min(10, len(T)))[1].reshape(len(i), -1)
        best = np.full(len(i), np.inf)
        Z = Y[i].copy()
        for t in near.T:
            y = closest_on_triangles(Y[i], *(X[T[t, c]] for c in range(3)))
            d = np.linalg.norm(y - Y[i], axis=1)
            Z[d < best] = y[d < best]
            best = np.minimum(best, d)
        S = Y.copy()
        S[i] = Z
        short = lambda Q: np.linalg.norm(Q[b] - Q[a], axis=1) / L0
        for _ in range(4):                                        # two points on one ridge can come down on the same spot: they stay where they slid to
            q = (short(S) < 1 / squeeze) & (short(S) < 0.8 * short(Y))
            if not q.any():
                break
            S[e[q].ravel()] = Y[e[q].ravel()]
        Y = S
    return Y


def ease(X, tris, rest, share, stretch=1.9, squeeze=3.2, rings=12, fade=0.9, rounds=3, steps=220, shortest=5e-5):
    """:func:`slide` for single places: only skin within ``rings`` steps of an edge that is stretched above ``stretch`` or squeezed below one ``squeeze``-th
    may slide, ``fade`` times as freely with every step away, so that the shape and all other skin stay untouched."""
    Y, rest, share, e = np.asarray(X, float).copy(), np.asarray(rest, float), np.asarray(share, float), edges_of(tris)
    L0 = np.linalg.norm(rest[e[:, 0]] - rest[e[:, 1]], axis=1)
    q = np.flatnonzero((share[e] > 0.3).all(1) & (L0 > shortest))
    for _ in range(rounds):
        s = np.linalg.norm(Y[e[q, 0]] - Y[e[q, 1]], axis=1) / L0[q]
        bad = q[(s > stretch) | (s < 1 / squeeze)]
        if not len(bad):
            break
        w = np.zeros(len(Y))
        w[e[bad].ravel()] = 1
        for _ in range(rings):
            v = w.copy()
            np.maximum.at(v, e[:, 0], w[e[:, 1]] * fade)
            np.maximum.at(v, e[:, 1], w[e[:, 0]] * fade)
            w = v
        w[w < 1.1 * fade ** rings] = 0
        Y = slide(Y, tris, rest, w * share, stretch=stretch - 0.05, squeeze=squeeze - 0.15, steps=steps, shortest=shortest)
    return Y


def steady(D, rounds=2, closes=True):
    """Corrections (moments, points, 3) evened out over neighbouring moments; ``closes``: the first moment follows the last one."""
    D = np.asarray(D)
    for _ in range(rounds):
        E = np.concatenate([D[-1:], D, D[:1]]) if closes else np.concatenate([D[:1], D, D[-1:]])
        D = 0.5 * D + 0.25 * (E[:-2] + E[2:])
    return D
