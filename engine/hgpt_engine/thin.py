"""Points a surface does not need: they are merged into a neighbour where the surface stays the same in every pose.

A fine body carries points where a muscle edge or a crease needs them in one pose; many others only halve a flat place. :func:`thin` takes out such
points for the phone's copy of an exercise. No point is ever moved: a point that stays keeps its place, its bones, its shapes and its picture
coordinates, so the copy can only differ from the full surface between its points. A point may go when, in every pose given,

* the surface without it passes no further than ``tol`` from the planes the surface had there (all points taken out before are counted in), nor from
  the point itself,
* light and shadow stay: between the points that remain, the surface direction is within ``light`` degrees of what the point had (what was taken out
  before counts in),
* the skin picture does not slide by more than ``slide`` at the point,
* no new triangle turns by more than ``turn`` degrees away from the surface direction at its corners, is a sliver or longer than ``longest``.

Points on an edge of the net (border of a garment, border of a picture part) always stay."""
from __future__ import annotations

import numpy as np

IU = np.triu_indices(4)
MUL = np.where(IU[0] == IU[1], 1.0, 2.0)


def _directions(X, T):
    c = np.cross(X[:, T[:, 1]] - X[:, T[:, 0]], X[:, T[:, 2]] - X[:, T[:, 0]])
    a = np.linalg.norm(c, axis=2)
    return c / np.maximum(a, 1e-18)[:, :, None], a / 2


def _net(T, n):
    import scipy.sparse as sp
    E = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    A = sp.coo_matrix((np.ones(len(E), np.int32), (E[:, 0], E[:, 1])), (n, n)).tocsr()
    return E, A, ((A + A.T) > 0).astype(np.int32).tocsr()


def _rows(M, i):
    """(which of ``i``, column) of every entry of the rows ``i`` of the sparse matrix ``M``."""
    c = np.diff(M.indptr)[i]
    k = np.repeat(np.arange(len(i)), c)
    first = np.repeat(M.indptr[i] - np.r_[0, np.cumsum(c)[:-1]], c) if len(i) else np.zeros(0, int)
    return k, M.indices[first + np.arange(len(k))]


def border(T, n):
    """Points on an edge that does not have exactly one triangle on either side, and points without a triangle."""
    _, A, S = _net(np.asarray(T, np.int64), n)
    q = (A + A.T).tocoo()
    d = (A - A.T).tocoo()
    b = np.zeros(n, bool)
    b[q.row[q.data != 2]] = True
    b[d.row[d.data != 0]] = True
    b[np.diff(S.indptr) == 0] = True
    return b


def _within(P, a, b, c):
    """Weights of the points ``P`` on the triangles a b c, seen square to the triangle."""
    u, v, w = b - a, c - a, P - a
    uu, uv, vv, wu, wv = (u * u).sum(-1), (u * v).sum(-1), (v * v).sum(-1), (w * u).sum(-1), (w * v).sum(-1)
    d = np.maximum(uu * vv - uv * uv, 1e-24)
    q, r = (vv * wu - uv * wv) / d, (uu * wv - uv * wu) / d
    return np.stack([1 - q - r, q, r], -1)


def thin(X, T, tol, turn=18.0, light=6.0, slide=None, uv=None, longest=None, stay=None, sliver=0.14, rounds=400, chunk=60000):
    """``X`` (poses, points, 3); ``T`` triangles; ``uv`` (points, 2) picture coordinates; ``stay`` points that must not go. Lengths in the unit of ``X``.

    Returns the points that stay (sorted) and the triangles in the old numbering."""
    import scipy.sparse as sp
    X, T = np.asarray(X, float), np.array(T, np.int64)
    if X.ndim == 2:
        X = X[None]
    X = X - X.mean(1, keepdims=True)
    K, n = X.shape[:2]
    slide = 5 * tol if slide is None else slide
    N, A = _directions(X, T)
    q = np.concatenate([N, -(N * X[:, T[:, 0]]).sum(2)[:, :, None]], 2)
    q, w = q[:, :, IU[0]] * q[:, :, IU[1]] * (A / 3)[:, :, None], A / 3
    to_point = sp.coo_matrix((np.ones(3 * len(T)), (T.ravel(), np.repeat(np.arange(len(T)), 3))), (n, len(T))).tocsr()
    Q, W, V = np.stack([to_point @ a for a in q]), np.stack([to_point @ a for a in w]), np.stack([to_point @ (d * a[:, None]) for d, a in zip(N, A)])
    V /= np.maximum(np.linalg.norm(V, axis=2), 1e-18)[:, :, None]
    fixed = border(T, n)
    if stay is not None:
        fixed |= np.asarray(stay, bool)
    scale = None
    if uv is not None:                                           # length on the skin per unit of the picture, at every point
        uv = np.asarray(uv, float)
        e = uv[T[:, 1:]] - uv[T[:, :1]]
        s = np.sqrt(np.maximum(A[0], 1e-18) / np.maximum(abs(e[:, 0, 0] * e[:, 1, 1] - e[:, 0, 1] * e[:, 1, 0]) / 2, 1e-18))
        scale = (to_point @ (s * A[0])) / np.maximum(to_point @ A[0], 1e-18)
    cos, gone, rng = np.cos(np.radians(turn)), np.zeros(n, bool), np.random.default_rng(1)
    closed, dim = np.ones(n, bool), np.zeros(n)                   # dim: by how much the light is off already where this point holds it
    for _ in range(rounds):
        E, _, S = _net(T, n)
        to_point = sp.coo_matrix((np.ones(3 * len(T), np.int32), (T.ravel(), np.repeat(np.arange(len(T)), 3))), (n, len(T))).tocsr()
        cand = np.flatnonzero(~fixed & ~gone & closed)
        k, u = _rows(S, cand)
        v = cand[k]
        H = np.concatenate([X[:, u], np.ones((K, len(u), 1))], 2)
        err = np.sqrt(np.maximum(((Q[:, v] + Q[:, u]) * (H[:, :, IU[0]] * H[:, :, IU[1]] * MUL)).sum(2) / np.maximum(W[:, v] + W[:, u], 1e-18), 0)).max(0)
        del H
        i = np.flatnonzero(err < tol)
        if not len(i):
            break
        v, u, err = v[i], u[i], err[i]
        o = np.lexsort((err, v))                                 # the three best neighbours of every point are looked at closely
        v, u, err = v[o], u[o], err[o]
        start = np.flatnonzero(np.r_[True, v[1:] != v[:-1]])
        o = np.arange(len(v)) - np.repeat(start, np.diff(np.r_[start, len(v)])) < 3
        v, u, err = v[o], u[o], err[o]
        good, off, under = (np.concatenate(z) for z in zip(*(_allowed(X, T, V, S, to_point, v[a:a + chunk], u[a:a + chunk], tol, slide, cos, sliver, longest, uv, scale)
                                                             for a in range(0, len(v), chunk)), strict=True))
        off += dim[v]
        good &= off <= light
        closed[:] = False
        v, u, err, off, under = v[good], u[good], err[good], off[good], under[good]
        if not len(v):
            break
        o = np.r_[True, v[1:] != v[:-1]]
        v, u, err, off, under = v[o], u[o], err[o], off[o], under[o]
        closed[v] = True                                         # the others are asked again only when something changes beside them
        p = np.full(n, np.inf)
        p[v] = (err + 1e-3 * tol) * (1 + 0.6 * rng.random(len(v)))
        a = p.copy()
        for x, y in ((0, 1), (1, 0)):
            np.minimum.at(a, E[:, x], p[E[:, y]])
        b = a.copy()
        for x, y in ((0, 1), (1, 0)):
            np.minimum.at(b, E[:, x], a[E[:, y]])
        s = p[v] <= b[v]                                         # no two of one round share a neighbour
        v, u = v[s], u[s]
        np.maximum.at(dim, under[s].ravel(), np.repeat(off[s], 3))
        to = np.arange(n)
        to[v] = u
        T = to[T]
        T = T[(T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 2] != T[:, 0])]
        Q[:, u] += Q[:, v]
        W[:, u] += W[:, v]
        gone[v] = True
        near = np.zeros(n)
        near[v] = 1
        closed |= (S @ (S @ near)) > 0
    return np.flatnonzero(~gone), T


def _allowed(X, T, V, S, to_point, v, u, tol, slide, cos, sliver, longest, uv, scale):
    """May the points ``v`` be merged into their neighbours ``u``? With it: by how many degrees the light at ``v`` changes, and the three points that hold
    it then."""
    k, t = _rows(to_point, v)
    tri = T[t]
    has = (tri == u[k][:, None]).any(1)
    good = (np.bincount(k[has], minlength=len(v)) == 2) & (np.asarray(S[v].multiply(S[u]).sum(1)).ravel() == 2)
    k, tri = k[~has], tri[~has]
    new = np.where(tri == v[k][:, None], u[k][:, None], tri)
    a, b, c = (X[:, new[:, j]] for j in range(3))
    cr = np.cross(b - a, c - a)
    ar = np.linalg.norm(cr, axis=2)
    d = cr / np.maximum(ar, 1e-18)[:, :, None]
    m = np.min([(d * V[:, q]).sum(2).min(0) for q in (new[:, 0], new[:, 1], new[:, 2], v[k])], axis=0)
    ln = np.max([((x - y) ** 2).sum(2) for x, y in ((a, b), (b, c), (c, a))], axis=0)
    bad = (m < cos) | ((ar / np.maximum(ln, 1e-18)).min(0) < sliver)
    if longest is not None:
        bad |= ln.max(0) > longest ** 2
    good &= np.bincount(k[bad], minlength=len(v)) == 0
    w = _within(X[0, v[k]], a[0], b[0], c[0])                    # the new triangle under the point in the first pose
    o = np.lexsort((-w.min(1), k))
    first = o[np.r_[True, k[o][1:] != k[o][:-1]]] if len(o) else o
    w, j = w[first], k[first]
    good &= np.bincount(j[w.min(1) > -0.15], minlength=len(v)) > 0
    w = np.clip(w, 0, None)
    w /= w.sum(1, keepdims=True)
    e = X[:, v[j]] - w[:, 0, None] * a[:, first] - w[:, 1, None] * b[:, first] - w[:, 2, None] * c[:, first]
    off = abs((e * d[:, first]).sum(2))
    bad = (off.max(0) > tol) | (np.linalg.norm(e, axis=2).max(0) > slide)
    if uv is not None:
        q = uv[new[first]]
        bad |= np.linalg.norm(uv[v[j]] - (w[:, :, None] * q).sum(1), axis=1) * scale[v[j]] > slide
    f = (w[None, :, :, None] * V[:, new[first]]).sum(2)
    f = np.degrees(np.arccos(np.clip((f * V[:, v[j]]).sum(2) / np.maximum(np.linalg.norm(f, axis=2), 1e-18), -1, 1))).max(0)
    off, under = np.full(len(v), 180.0), np.repeat(v[:, None], 3, 1)
    off[j], under[j] = f, new[first]
    return good & (np.bincount(j[bad], minlength=len(v)) == 0), off, under
