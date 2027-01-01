"""Mesh measurement library (numpy + scipy KD-tree). Every function here is checked against
closed-form answers on synthetic meshes in ``tests/test_meshops.py`` before it is trusted on
a character.

Conventions
-----------
* ``rest`` and ``posed`` are vertex arrays in the SAME vertex order and the same units; the
  functions check the shapes and refuse mismatched arrays.
* *Stretch* is current length / rest length (1 = unchanged). Edge stretch depends on edge
  direction, so the principal stretches of every triangle (singular values of its
  rest-plane -> posed-plane map) are reported as well: they do not depend on how the mesh is
  tessellated.
* Edges or triangles that are degenerate AT REST carry no strain information; they are
  excluded and counted, never silently clamped.
"""
from __future__ import annotations

import numpy as np

DEGENERATE_EDGE_M = 1e-5            # 0.01 mm
DEGENERATE_AREA_M2 = 1e-10          # 0.0001 mm^2


def edges_of(tris):
    """Unique undirected triangle edges (k, 2)."""
    T = np.asarray(tris)
    return np.unique(np.sort(np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1), axis=0)


def grow(mask, edges, rings=1):
    """Vertices within ``rings`` edges of the marked ones."""
    m = np.asarray(mask, bool).copy()
    for _ in range(rings):
        g = m.copy()
        np.logical_or.at(g, edges[:, 0], m[edges[:, 1]])
        np.logical_or.at(g, edges[:, 1], m[edges[:, 0]])
        m = g
    return m


def pieces(mask, edges):
    """Number of the connected patch every marked vertex belongs to (the smallest vertex number in it), -1 for the others."""
    m = np.asarray(mask, bool)
    lab = np.where(m, np.arange(len(m)), len(m))
    e = edges[m[edges].all(1)]
    while len(e):
        low = np.minimum(lab[e[:, 0]], lab[e[:, 1]])
        new = lab.copy()
        np.minimum.at(new, e[:, 0], low)
        np.minimum.at(new, e[:, 1], low)
        ok = m.copy()
        new[ok] = np.minimum(new[ok], new[new[ok]])                                  # jump to the patch's own lowest number
        if (new == lab).all():
            break
        lab = new
    return np.where(m, lab, -1)


def same_place(P, tol=1e-7):
    """For every point the lowest number of a point at the same place. A cut (a seam, the edge of a lid) has every point of its edge twice."""
    _, first, inv = np.unique(np.round(np.asarray(P, float) / tol).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    return first[inv.ravel()]


def source_crossings(P, tris, edges, rings=4, same=None):
    """(pairs that already cross in the resting model as a set, vertices within a few edges of them).

    Movement can neither cause nor cure what crosses there; checks report it on a line of its own."""
    p, _ = intersecting_triangles(P, tris, same=same)
    m = np.zeros(len(P), bool)
    m[np.asarray(tris)[p.ravel()].ravel()] = True
    return {tuple(sorted(q)) for q in p.tolist()}, grow(m, edges, rings) if len(p) else m


def _same(rest, posed):
    rest, posed = np.asarray(rest, float), np.asarray(posed, float)
    if rest.shape != posed.shape or rest.ndim != 2 or rest.shape[1] != 3:
        raise ValueError(f"rest and posed vertices do not correspond: {rest.shape} vs {posed.shape}")
    return rest, posed


# ------------------------------------------------------------- strain
def edge_stretch(rest, posed, edges):
    """(stretch per edge, valid mask). Invalid = degenerate at rest."""
    rest, posed = _same(rest, posed)
    a, b = edges[:, 0], edges[:, 1]
    L0 = np.linalg.norm(rest[a] - rest[b], axis=1)
    L1 = np.linalg.norm(posed[a] - posed[b], axis=1)
    ok = L0 > DEGENERATE_EDGE_M
    out = np.ones(len(edges))
    out[ok] = L1[ok] / L0[ok]
    return out, ok


def correspondence_check(rest, posed, edges, max_median_deviation=0.15, max_extreme_fraction=0.2):
    """Do ``rest`` and ``posed`` list the same vertices in the same order?

    A real pose leaves most edges near their rest length (only joint regions strain); a
    re-ordered or re-indexed array scrambles nearly all of them. Returns (ok, info).
    """
    s, ok = edge_stretch(rest, posed, edges)
    s = s[ok]
    med = float(np.median(np.abs(np.log(np.maximum(s, 1e-9)))))
    ext = float(((s > 2) | (s < 0.5)).mean())
    return bool(med <= max_median_deviation and ext <= max_extreme_fraction), \
        {"median_abs_log_stretch": med, "fraction_beyond_2x": ext, "edges": int(len(s))}


def _plane_frames(P, tris):
    a, b, c = P[tris[:, 0]], P[tris[:, 1]], P[tris[:, 2]]
    e1, e2 = b - a, c - a
    n = np.cross(e1, e2)
    A2 = np.linalg.norm(n, axis=1)
    l1 = np.linalg.norm(e1, axis=1)
    x = e1 / np.maximum(l1, 1e-30)[:, None]
    nn = n / np.maximum(A2, 1e-30)[:, None]
    y = np.cross(nn, x)
    D = np.zeros((len(tris), 2, 2))
    D[:, 0, 0] = l1
    D[:, 0, 1] = np.einsum("ij,ij->i", e2, x)
    D[:, 1, 1] = np.einsum("ij,ij->i", e2, y)
    return D, A2 / 2, nn


def triangle_strain(rest, posed, tris):
    """Principal stretches and area ratio per triangle: dict(s_max, s_min, area_ratio, valid)."""
    rest, posed = _same(rest, posed)
    D0, A0, _ = _plane_frames(rest, tris)
    D1, A1, _ = _plane_frames(posed, tris)
    ok = A0 > DEGENERATE_AREA_M2
    inv = np.zeros_like(D0)
    det = D0[:, 0, 0] * D0[:, 1, 1]
    det = np.where(ok, det, 1.0)
    inv[:, 0, 0] = D0[:, 1, 1] / det
    inv[:, 1, 1] = D0[:, 0, 0] / det
    inv[:, 0, 1] = -D0[:, 0, 1] / det
    F = D1 @ inv
    # singular values of a 2x2 matrix in closed form
    a, b, c, d = F[:, 0, 0], F[:, 0, 1], F[:, 1, 0], F[:, 1, 1]
    q1 = np.hypot(a + d, c - b)
    q2 = np.hypot(a - d, c + b)
    s1, s2 = (q1 + q2) / 2, np.abs(q1 - q2) / 2
    out = dict(s_max=np.where(ok, s1, 1.0), s_min=np.where(ok, s2, 1.0),
               area_ratio=np.where(ok, A1 / np.maximum(A0, 1e-30), 1.0), valid=ok, area_rest=A0)
    return out


def pairs_within(A, B, r):
    """(i, j) of all pairs with |A[i] - B[j]| <= r, found over a grid of cells; numpy only."""
    A, B = np.asarray(A, float), np.asarray(B, float)
    lo = np.minimum(A.min(0), B.min(0)) - r
    a, b = np.floor((A - lo) / r).astype(np.int64), np.floor((B - lo) / r).astype(np.int64)
    n = np.maximum(a.max(0), b.max(0)) + 3
    key = lambda c: ((c[:, 0] + 1) * n[1] + c[:, 1] + 1) * n[2] + c[:, 2] + 1
    o = np.argsort(key(b), kind="stable")
    kb, ka, I, J = key(b)[o], key(a), [], []
    for x in (-1, 0, 1):
        for y in (-1, 0, 1):
            for z in (-1, 0, 1):
                k = ka + (x * n[1] + y) * n[2] + z
                f, t = np.searchsorted(kb, k), np.searchsorted(kb, k, side="right")
                m = t - f
                i = np.repeat(np.arange(len(A)), m)
                j = o[np.arange(m.sum()) - np.repeat(np.cumsum(m) - m, m) + np.repeat(f, m)]
                q = np.sum((A[i] - B[j]) ** 2, 1) <= r * r
                I.append(i[q])
                J.append(j[q])
    return np.concatenate(I), np.concatenate(J)


class PatchStrain:
    """Stretch of the skin over a small round patch about every vertex instead of along single mesh edges, so that it does not depend on how finely the mesh is built.

    The squared stretch in every direction of the surface (metric tensor) is averaged over the triangles whose middle lies within ``radius`` of the vertex, weighted by
    their resting area; a wall of skin that merely lies against this one (facing the other way) does not count. The result is the largest and the smallest
    stretch over that patch."""

    def __init__(self, rest, tris, radius=0.005):
        self.tris, self.n = np.asarray(tris), len(rest)
        P = np.asarray(rest, float)
        u, v = P[self.tris[:, 1]] - P[self.tris[:, 0]], P[self.tris[:, 2]] - P[self.tris[:, 0]]
        c = np.cross(u, v)
        A = np.linalg.norm(c, axis=1) / 2
        ok = A > DEGENERATE_AREA_M2
        n = c / np.maximum(2 * A, 1e-30)[:, None]
        # dual vectors of the two resting edges: d1.u = 1, d1.v = 0, d2.u = 0, d2.v = 1
        k = 1 / np.maximum(2 * A, 1e-30)[:, None]
        self.d1, self.d2 = np.cross(v, n) * k, np.cross(n, u) * k
        self.area = np.where(ok, A, 0.0)
        VN = vertex_normals(P, self.tris)
        i, j = pairs_within(P, P[self.tris].mean(1), radius)
        own = np.repeat(np.arange(len(self.tris)), 3)
        i, j = np.r_[i, self.tris.ravel()], np.r_[j, own]        # a vertex's own triangles always count, however large they are
        _, one = np.unique(i.astype(np.int64) * len(self.tris) + j, return_index=True)
        i, j = i[one], j[one]
        keep = (np.sum(VN[i] * n[j], 1) > 0) & ok[j]
        self.i, self.j = i[keep], j[keep]
        self.sum = np.bincount(self.i, self.area[self.j], self.n)
        self.valid = self.sum > 0
        w, Q = np.linalg.eigh(self._mean(np.sum(u * u, 1), np.sum(u * v, 1), np.sum(v * v, 1)))      # the resting patch itself: its plane and its share in it
        self.W = Q[:, :, 1:] / np.sqrt(np.maximum(w[:, None, 1:], 1e-12))

    def _mean(self, g11, g12, g22):
        a, b = self.d1, self.d2
        out = np.empty((self.n, 3, 3))
        for p in range(3):
            for q in range(p, 3):
                t = g11 * a[:, p] * a[:, q] + g12 * (a[:, p] * b[:, q] + b[:, p] * a[:, q]) + g22 * b[:, p] * b[:, q]
                out[:, p, q] = out[:, q, p] = np.bincount(self.i, (t * self.area)[self.j], self.n) / np.maximum(self.sum, 1e-30)
        return out

    def __call__(self, X):
        """(largest stretch, smallest stretch) per vertex; 1 where a vertex has no surface."""
        X = np.asarray(X, float)
        u, v = X[self.tris[:, 1]] - X[self.tris[:, 0]], X[self.tris[:, 2]] - X[self.tris[:, 0]]
        M = np.swapaxes(self.W, 1, 2) @ self._mean(np.sum(u * u, 1), np.sum(u * v, 1), np.sum(v * v, 1)) @ self.W
        a, b, c = M[:, 0, 0], M[:, 0, 1], M[:, 1, 1]
        m, r = (a + c) / 2, np.hypot((a - c) / 2, b)
        return tuple(np.where(self.valid, np.sqrt(np.maximum(q, 0)), 1.0) for q in (m + r, m - r))


def per_vertex_max(n, tris, values, fn=np.maximum, start=0.0):
    out = np.full(n, start)
    for k in range(3):
        fn.at(out, tris[:, k], values)
    return out


def edge_values_to_vertices(n, edges, values, how="max"):
    fn, start = (np.maximum, -np.inf) if how == "max" else (np.minimum, np.inf)
    out = np.full(n, start)
    fn.at(out, edges[:, 0], values)
    fn.at(out, edges[:, 1], values)
    return np.where(np.isfinite(out), out, 1.0)


# ------------------------------------------------------------- normals
def face_normals(P, tris, normalise=True):
    n = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
    if normalise:
        n = n / np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
    return n


def vertex_normals(P, tris):
    """Smooth vertex normals, weighted by corner angle (independent of tessellation density)."""
    P = np.asarray(P, float)
    fn = face_normals(P, tris)
    out = np.zeros_like(P)
    for k in range(3):
        a, b, c = P[tris[:, k]], P[tris[:, (k + 1) % 3]], P[tris[:, (k + 2) % 3]]
        u, v = b - a, c - a
        cu = np.einsum("ij,ij->i", u, v)
        su = np.linalg.norm(np.cross(u, v), axis=1)
        ang = np.arctan2(su, cu)
        w = fn * ang[:, None]
        for ax in range(3):
            out[:, ax] += np.bincount(tris[:, k], w[:, ax], minlength=len(P))
    return out / np.maximum(np.linalg.norm(out, axis=1), 1e-30)[:, None]


def angle_deg(a, b):
    """Angle between corresponding rows of two unit-vector arrays."""
    c = np.einsum("ij,ij->i", a, b)
    s = np.linalg.norm(np.cross(a, b), axis=1)
    return np.degrees(np.arctan2(s, c))


def nonrigid_normal_change(rest, posed, tris, R_vertex):
    """Angle between the posed normal and the rest normal carried by each vertex's own rotation."""
    n0, n1 = vertex_normals(rest, tris), vertex_normals(posed, tris)
    carried = np.einsum("vij,vj->vi", R_vertex, n0)
    carried /= np.maximum(np.linalg.norm(carried, axis=1), 1e-30)[:, None]
    return angle_deg(carried, n1)


class EdgeFaces:
    """Interior edges with their two triangles, for dihedral (crease) angles."""

    def __init__(self, tris):
        t = len(tris)
        e = np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]])
        owner = np.tile(np.arange(t), 3)
        opp = np.concatenate([tris[:, 2], tris[:, 0], tris[:, 1]])
        key = np.sort(e, axis=1)
        o = np.lexsort((key[:, 1], key[:, 0]))
        k = key[o]
        same = np.all(k[1:] == k[:-1], axis=1)
        i = np.where(same)[0]
        # manifold pairs only (an edge shared by exactly two triangles)
        cnt_start = np.concatenate([[True], ~same])
        gid = np.cumsum(cnt_start) - 1
        cnt = np.bincount(gid)
        i = i[cnt[gid[i]] == 2]
        self.f0, self.f1 = owner[o][i], owner[o][i + 1]
        self.edge = k[i]
        self.opp0, self.opp1 = opp[o][i], opp[o][i + 1]
        b = np.where(cnt == 1)[0]
        first = np.where(cnt_start)[0]
        self.boundary_edges = e[o][first[b]]             # directed as in their triangle
        self.nonmanifold_edges = int((cnt > 2).sum())

    def signed_dihedral(self, P, tris):
        """Signed bend per interior edge, degrees: 0 flat, + convex ridge, - concave valley."""
        n = face_normals(P, tris)
        n0, n1 = n[self.f0], n[self.f1]
        c = np.einsum("ij,ij->i", n0, n1)
        s = np.linalg.norm(np.cross(n0, n1), axis=1)
        ang = np.degrees(np.arctan2(s, c))
        d = P[self.opp1] - P[self.edge[:, 0]]
        concave = np.einsum("ij,ij->i", n0, d) > 0
        return np.where(concave, -ang, ang)


# -------------------------------------------------------------- volume
def signed_volume(P, tris):
    a, b, c = P[tris[:, 0]], P[tris[:, 1]], P[tris[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


def boundary_loops(tris):
    """Border loops of an open patch as vertex lists, directed as in their triangles."""
    be, out, nxt = EdgeFaces(tris).boundary_edges, [], {}
    for a, b in be:
        nxt.setdefault(int(a), []).append(int(b))
    for a0 in list(nxt):
        while nxt.get(a0):
            loop, a = [a0], a0
            while nxt.get(a):
                b = nxt[a].pop()
                if b == a0:
                    break
                loop.append(b)
                a = b
                if len(loop) > len(be) + 1:
                    break
            if len(loop) >= 3:
                out.append(np.array(loop))
    return out


def capped_region_volume(P, tris, loops=None):
    """Volume of an open surface patch closed by fans from each boundary loop's centroid.

    The same patch and the same closing rule are used at rest and posed, so the *ratio* is a
    fair measure of local volume change even though the caps themselves are artificial.
    """
    P = np.asarray(P, float)
    vol = signed_volume(P, tris)
    for L in boundary_loops(tris) if loops is None else loops:
        p, q = P[L], P[np.roll(L, -1)]
        vol -= float(np.einsum("ij,ij->i", np.broadcast_to(p.mean(axis=0), p.shape), np.cross(p, q)).sum() / 6.0)
    return vol


# ------------------------------------------------------------ self-intersection
def _candidate_pairs(P, tris, cell=None, subset=None, other=None):
    """Triangle index pairs whose boxes overlap (uniform grid broad phase)."""
    T = P[tris]
    lo, hi = T.min(axis=1), T.max(axis=1)
    idx = np.arange(len(tris)) if subset is None else np.asarray(subset)
    lo, hi = lo[idx], hi[idx]
    if cell is None:
        cell = max(float(np.percentile((hi - lo).max(axis=1), 90)), 1e-4) * 1.05
    org = lo.min(axis=0)
    a = np.floor((lo - org) / cell).astype(np.int64)
    b = np.floor((hi - org) / cell).astype(np.int64)
    span = b - a + 1
    cnt = span.prod(axis=1)
    rep = np.repeat(np.arange(len(idx)), cnt)
    k = np.arange(len(rep)) - np.repeat(np.concatenate([[0], np.cumsum(cnt)[:-1]]), cnt)
    sx, sy = span[rep, 0], span[rep, 1]
    cx = a[rep, 0] + k % sx
    cy = a[rep, 1] + (k // sx) % sy
    cz = a[rep, 2] + k // (sx * sy)
    dims = b.max(axis=0) + 1
    key = cx + dims[0] * (cy + dims[1] * cz)
    o = np.argsort(key, kind="stable")
    key, rep = key[o], rep[o]
    start = np.concatenate([[0], np.where(np.diff(key))[0] + 1])
    size = np.diff(np.concatenate([start, [len(key)]]))
    I, J = [], []
    pos = np.arange(len(key)) - np.repeat(start, size)
    rem = np.repeat(size, size) - pos - 1                     # partners after me in my cell
    first = np.repeat(np.arange(len(key)), rem)
    off = np.arange(len(first)) - np.repeat(np.concatenate([[0], np.cumsum(rem)[:-1]]), rem) + 1
    I, J = rep[first], rep[first + off]
    keep = np.all((lo[I] <= hi[J]) & (lo[J] <= hi[I]), axis=1)
    I, J = I[keep], J[keep]
    u, v = np.minimum(I, J), np.maximum(I, J)
    code = np.unique(u * len(idx) + v)
    u, v = code // len(idx), code % len(idx)
    ok = u != v
    return idx[u[ok]], idx[v[ok]]


def _seg_tri(p, q, a, b, c, eps=1e-12):
    """Does segment p-q cross triangle a-b-c (interior crossing)? Vectorised; also returns the point."""
    d = q - p
    e1, e2 = b - a, c - a
    h = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, h)
    ok = np.abs(det) > eps
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    s = p - a
    u = np.einsum("ij,ij->i", s, h) * inv
    qv = np.cross(s, e1)
    v = np.einsum("ij,ij->i", d, qv) * inv
    t = np.einsum("ij,ij->i", e2, qv) * inv
    hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t >= 0) & (t <= 1)
    return hit, p + d * t[:, None]


def intersecting_triangles(P, tris, subset=None, min_depth=0.0, same=None):
    """Triangle pairs that share no vertex and cross each other. ``same`` (:func:`same_place`): points that count as one vertex.

    Returns (pairs (k,2), a point on each crossing (k,3)). Exact up to round-off for
    non-coplanar pairs; coplanar overlaps (measure zero on a body) are not reported.
    """
    P = np.asarray(P, float)
    i, j = _candidate_pairs(P, tris, subset=subset)
    if not len(i):
        return np.zeros((0, 2), int), np.zeros((0, 3))
    A, B = tris[i], tris[j]
    A_, B_ = (A, B) if same is None else (same[A], same[B])
    share = (A_[:, :, None] == B_[:, None, :]).any(axis=(1, 2))
    i, j, A, B = i[~share], j[~share], A[~share], B[~share]
    if not len(i):
        return np.zeros((0, 2), int), np.zeros((0, 3))
    # plane-side rejection
    def sides(X, Y):
        n = np.cross(P[X[:, 1]] - P[X[:, 0]], P[X[:, 2]] - P[X[:, 0]])
        return np.stack([np.einsum("ij,ij->i", n, P[Y[:, k]] - P[X[:, 0]]) for k in range(3)], 1)
    s1, s2 = sides(A, B), sides(B, A)
    cut = ~((s1 > 0).all(1) | (s1 < 0).all(1) | (s2 > 0).all(1) | (s2 < 0).all(1))
    i, j, A, B = i[cut], j[cut], A[cut], B[cut]
    if not len(i):
        return np.zeros((0, 2), int), np.zeros((0, 3))
    hit = np.zeros(len(i), bool)
    pt = np.zeros((len(i), 3))
    for X, Y in ((A, B), (B, A)):
        for k in range(3):
            h, p = _seg_tri(P[X[:, k]], P[X[:, (k + 1) % 3]], P[Y[:, 0]], P[Y[:, 1]], P[Y[:, 2]])
            new = h & ~hit
            pt[new] = p[new]
            hit |= h
    return np.column_stack([i[hit], j[hit]]), pt[hit]


def cross_intersections(PA, trisA, PB, trisB):
    """Crossing triangle pairs between two separate meshes (garment vs body, equipment vs hand)."""
    PA, PB = np.asarray(PA, float), np.asarray(PB, float)
    P = np.concatenate([PA, PB])
    T = np.concatenate([trisA, trisB + len(PA)])
    lo, hi = P[T].min(axis=1), P[T].max(axis=1)
    na = len(trisA)
    ba, bb = (lo[:na].min(0), hi[:na].max(0)), (lo[na:].min(0), hi[na:].max(0))
    l, h = np.maximum(ba[0], bb[0]), np.minimum(ba[1], bb[1])
    if (l > h).any():
        return np.zeros((0, 2), int), np.zeros((0, 3))
    sub = np.where(((lo <= h) & (hi >= l)).all(axis=1))[0]
    if not (sub < na).any() or not (sub >= na).any():
        return np.zeros((0, 2), int), np.zeros((0, 3))
    i, j = _candidate_pairs(P, T, subset=sub)
    x = (i < na) != (j < na)
    i, j = i[x], j[x]
    a, b = np.where(i < na, i, j), np.where(i < na, j, i)
    if not len(a):
        return np.zeros((0, 2), int), np.zeros((0, 3))
    A, B = T[a], T[b]
    hit = np.zeros(len(a), bool)
    pt = np.zeros((len(a), 3))
    for X, Y in ((A, B), (B, A)):
        for k in range(3):
            hh, p = _seg_tri(P[X[:, k]], P[X[:, (k + 1) % 3]], P[Y[:, 0]], P[Y[:, 1]], P[Y[:, 2]])
            new = hh & ~hit
            pt[new] = p[new]
            hit |= hh
    return np.column_stack([a[hit], b[hit] - na]), pt[hit]


# ----------------------------------------------------------- signed distance
def closest_on_triangles(p, a, b, c):
    """Closest points on triangles (Ericson), vectorised row by row."""
    ab, ac, ap = b - a, c - a, p - a
    dot = lambda x, y: np.einsum("ij,ij->i", x, y)
    d1, d2 = dot(ab, ap), dot(ac, ap)
    bp = p - b
    d3, d4 = dot(ab, bp), dot(ac, bp)
    cp = p - c
    d5, d6 = dot(ab, cp), dot(ac, cp)
    vc, vb, va = d1 * d4 - d3 * d2, d5 * d2 - d1 * d6, d3 * d6 - d5 * d4
    out = np.empty_like(p)
    done = np.zeros(len(p), bool)

    def put(m, val):
        m = m & ~done
        out[m] = val[m]
        done[m] = True
    put((d1 <= 0) & (d2 <= 0), a)
    put((d3 >= 0) & (d4 <= d3), b)
    v = d1 / np.where(np.abs(d1 - d3) > 1e-30, d1 - d3, 1)
    put((vc <= 0) & (d1 >= 0) & (d3 <= 0), a + ab * v[:, None])
    put((d6 >= 0) & (d5 <= d6), c)
    w = d2 / np.where(np.abs(d2 - d6) > 1e-30, d2 - d6, 1)
    put((vb <= 0) & (d2 >= 0) & (d6 <= 0), a + ac * w[:, None])
    den = (d4 - d3) + (d5 - d6)
    w2 = (d4 - d3) / np.where(np.abs(den) > 1e-30, den, 1)
    put((va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0), b + (c - b) * w2[:, None])
    s = va + vb + vc
    s = np.where(np.abs(s) > 1e-30, s, 1)
    put(np.ones(len(p), bool), a + ab * (vb / s)[:, None] + ac * (vc / s)[:, None])
    return out


class _BruteKNN:
    """Exact k-nearest search in plain numpy, for environments without scipy: slower, and the same answers in the same form as scipy's cKDTree."""

    def __init__(self, P):
        self.P = np.asarray(P, float)

    def query(self, X, k=1, distance_upper_bound=np.inf):
        """Distances and numbers of the k nearest points. One value for each place when k is 1; a neighbour that does not exist or is too far away has distance inf and the number len(P)."""
        X, n = np.asarray(X, float), len(self.P)
        if X.ndim == 1:
            D, I = self.query(X[None], k, distance_upper_bound)
            return D[0], I[0]
        D, I, q = np.full((len(X), k), np.inf), np.full((len(X), k), n), min(k, n)
        step = max(1, int(4e6 // max(n, 1)))
        pp = np.einsum("ij,ij->i", self.P, self.P)
        for a in range(0, len(X) if n else 0, step):
            x = X[a:a + step]
            i = np.argpartition(np.einsum("ij,ij->i", x, x)[:, None] + pp - 2 * x @ self.P.T, q - 1, axis=1)[:, :q]
            d = np.linalg.norm(self.P[i] - x[:, None], axis=2)                       # again from the points: the quick formula above loses digits where the distance is small
            o = np.argsort(d, axis=1)
            I[a:a + step, :q], D[a:a + step, :q] = np.take_along_axis(i, o, axis=1), np.take_along_axis(d, o, axis=1)
        far = ~(D < distance_upper_bound)
        D[far], I[far] = np.inf, n
        return (D[:, 0], I[:, 0]) if k == 1 else (D, I)


def gap(X, a, ta, b, tb):
    """Smallest distance between two pieces of surface in the same positions X: points ``a`` with triangles ``ta``, points ``b`` with triangles ``tb``."""
    best = float("inf")
    for p, t in ((a, tb), (b, ta)):
        if not len(p) or not len(t):
            continue
        V, P = X[t], X[p]
        size = np.sqrt(((V - np.roll(V, 1, axis=1)) ** 2).sum(2).max()) / np.sqrt(3)     # no place in a triangle is further from a corner
        d = nearest_index(X[np.unique(t)]).query(P)[0]
        best = min(best, float(d.min()))
        P = P[d - size <= best]
        near = nearest_index(P).query(V.reshape(-1, 3))[0].reshape(-1, 3).min(1) <= best + size
        V = V[near]
        for q in P:
            best = min(best, float(np.linalg.norm(closest_on_triangles(np.broadcast_to(q, V[:, 0].shape), V[:, 0], V[:, 1], V[:, 2]) - q, axis=1).min()))
    return best


def nearest_index(P):
    """scipy's cKDTree when available, otherwise an exact numpy search."""
    try:
        from scipy.spatial import cKDTree
        return cKDTree(P)
    except ImportError:
        return _BruteKNN(P)


class SurfaceDistance:
    """Signed distance from points to a (locally) closed surface: negative inside.

    The sign comes from the angle-weighted pseudo-normal of the closest feature, which is
    exact for closed manifold meshes and well behaved near open boundaries.
    """

    def __init__(self, P, tris, k=8):
        self.P, self.tris, self.k = np.asarray(P, float), np.asarray(tris), k
        self.vn = vertex_normals(self.P, self.tris)
        self.fn = face_normals(self.P, self.tris)
        # The search goes from the nearest corner points to their triangles. A large triangle can lie nearer than all of its corners, so it gets further
        # points, close enough that no place of any triangle is further than ``reach`` from one of them; that makes the result exact (see ``query``).
        used = np.unique(self.tris)
        A, B, C = (self.P[self.tris[:, i]] for i in range(3))
        r = np.sqrt(np.max([np.sum((A - B) ** 2, 1), np.sum((B - C) ** 2, 1), np.sum((C - A) ** 2, 1)], 0)) / np.sqrt(3)      # bound on the way to the nearest corner
        self.reach = float(np.percentile(r, 90)) if len(r) else 0.0
        pts, own = [], []
        big = np.where(r > self.reach * (1 + 1e-9))[0]
        cut = np.ceil(r[big] / max(self.reach, 1e-12)).astype(int)
        for m in np.unique(cut):                                 # m x m equal parts; their corners are the further points
            t = big[cut == m]
            i, j = np.array([(i, j) for i in range(m + 1) for j in range(m + 1 - i) if (i, j) not in ((0, 0), (m, 0), (0, m))]).T
            u, v = i / m, j / m
            pts.append((A[t][:, None] * (1 - u - v)[None, :, None] + B[t][:, None] * u[None, :, None] + C[t][:, None] * v[None, :, None]).reshape(-1, 3))
            own.append(np.repeat(t, len(i)))
        extra = np.concatenate(own) if own else np.zeros(0, int)
        self.n = len(used) + len(extra)
        self.tree = nearest_index(np.vstack([self.P[used], *pts]))
        # triangles of every search point
        o = np.argsort(self.tris.ravel(), kind="stable")
        start = np.searchsorted(self.tris.ravel()[o], np.arange(len(self.P) + 1))
        self._vt = np.concatenate([o // 3, extra])
        self._from = np.concatenate([start[used], len(o) + np.arange(len(extra))])
        self._to = np.concatenate([start[used + 1], len(o) + np.arange(len(extra)) + 1])

    def query(self, X, max_dist=np.inf):
        """(signed distance, nearest point, normal there, triangle) for every point; ``inf`` where nothing was found within ``max_dist``."""
        X = np.asarray(X, float)
        best = np.full(len(X), np.inf)
        cp = np.full((len(X), 3), np.nan)
        tri = np.full(len(X), -1)
        todo, seen, k = np.arange(len(X)), 0, min(self.k, self.n)
        limit = max_dist + self.reach
        while len(todo):
            d, nn = self.tree.query(X[todo], k=k, distance_upper_bound=limit)
            d, nn = np.asarray(d).reshape(len(todo), -1), np.asarray(nn).reshape(len(todo), -1)
            for c in range(seen, k):
                valid = np.isfinite(d[:, c])
                rows = todo[valid]
                if not len(rows):
                    break
                v = nn[valid, c]
                s, e = self._from[v], self._to[v]
                n = e - s
                r = np.repeat(rows, n)
                t = self._vt[np.repeat(s, n) + (np.arange(len(r)) - np.repeat(np.concatenate([[0], np.cumsum(n)[:-1]]), n))]
                T = self.tris[t]
                q = closest_on_triangles(X[r], self.P[T[:, 0]], self.P[T[:, 1]], self.P[T[:, 2]])
                dd = np.linalg.norm(q - X[r], axis=1)
                o = np.lexsort((dd, r))
                first = np.concatenate([[True], r[o][1:] != r[o][:-1]])
                oo = o[first]
                better = dd[oo] < best[r[oo]]
                oo = oo[better]
                best[r[oo]], cp[r[oo]], tri[r[oo]] = dd[oo], q[oo], t[oo]
            # a triangle that is nearer than the best one has a search point within best + reach; done where all of these were looked at
            last = d[:, -1]
            open_ = np.isfinite(last) & (last < np.minimum(best[todo], max_dist) + self.reach)
            if k >= self.n:
                break
            todo, seen, k = todo[open_], k, min(2 * k, self.n)
        far = best > max_dist
        tri[far], best[far] = -1, np.inf
        ok = tri >= 0
        sd = np.full(len(X), np.inf)
        nrm = np.zeros((len(X), 3))
        if ok.any():
            T = self.tris[tri[ok]]
            w = _bary(cp[ok], self.P[T[:, 0]], self.P[T[:, 1]], self.P[T[:, 2]])
            n = np.einsum("ik,ikj->ij", w, self.vn[T])
            inner = (w > 1e-6).all(axis=1)
            n[inner] = self.fn[tri[ok]][inner]
            nrm[ok] = n / np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
            sg = np.where(np.einsum("ij,ij->i", X[ok] - cp[ok], nrm[ok]) >= 0, 1.0, -1.0)
            sd[ok] = sg * best[ok]
        return sd, cp, nrm, tri


def _bary(p, a, b, c):
    v0, v1, v2 = b - a, c - a, p - a
    d00 = np.einsum("ij,ij->i", v0, v0)
    d01 = np.einsum("ij,ij->i", v0, v1)
    d11 = np.einsum("ij,ij->i", v1, v1)
    d20 = np.einsum("ij,ij->i", v2, v0)
    d21 = np.einsum("ij,ij->i", v2, v1)
    den = np.where(np.abs(d00 * d11 - d01 * d01) > 1e-30, d00 * d11 - d01 * d01, 1)
    v = (d11 * d20 - d01 * d21) / den
    w = (d00 * d21 - d01 * d20) / den
    return np.column_stack([1 - v - w, v, w])


def voxel_inside(P, tris, origin, spacing, shape):
    """Inside mask on a regular grid by signed crossings along +z columns (winding number > 0).

    Robust to overlapping parts of the surface. Grid points sit at ``origin + spacing*(i,j,k)``.
    """
    P = np.asarray(P, float)
    nx, ny, nz = shape
    T = P[tris]
    # tiny irrational shift keeps rays off vertices and edges
    sh = np.array([1.37e-7, 2.11e-7, 0.0])
    X = (T - np.asarray(origin) + sh) / spacing
    lo = np.ceil(X[:, :, :2].min(axis=1)).astype(int)
    hi = np.floor(X[:, :, :2].max(axis=1)).astype(int)
    lo = np.maximum(lo, 0)
    hi = np.minimum(hi, [nx - 1, ny - 1])
    span = np.maximum(hi - lo + 1, 0)
    cnt = span.prod(axis=1)
    r = np.repeat(np.arange(len(tris)), cnt)
    if not len(r):
        return np.zeros(shape, bool)
    k = np.arange(len(r)) - np.repeat(np.concatenate([[0], np.cumsum(cnt)[:-1]]), cnt)
    ix = lo[r, 0] + k % span[r, 0]
    iy = lo[r, 1] + k // span[r, 0]
    a, b, c = X[r, 0], X[r, 1], X[r, 2]
    px, py = ix.astype(float), iy.astype(float)
    d = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    ok = np.abs(d) > 1e-14
    dd = np.where(ok, d, 1)
    u = ((px - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (py - a[:, 1])) / dd
    v = ((b[:, 0] - a[:, 0]) * (py - a[:, 1]) - (px - a[:, 0]) * (b[:, 1] - a[:, 1])) / dd
    hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1)
    z = a[:, 2] + u * (b[:, 2] - a[:, 2]) + v * (c[:, 2] - a[:, 2])
    sgn = np.where(d > 0, 1, -1)                    # +1: normal has +z component (exit)
    ix, iy, z, sgn = ix[hit], iy[hit], z[hit], sgn[hit]
    # winding at height k = sum over crossings above k of (+1 exit / -1 entry)
    W = np.zeros((nx, ny, nz + 1), np.int32)
    kz = np.clip(np.floor(z).astype(int) + 1, 0, nz)     # grid points with index < kz lie below the crossing
    np.add.at(W, (ix, iy, kz), sgn)
    below = np.cumsum(W[:, :, ::-1], axis=2)[:, :, ::-1]  # crossings with kz >= k
    wind = np.zeros((nx, ny, nz), np.int32)
    wind[:] = below[:, :, 1:]
    return wind > 0


# -------------------------------------------------------------- statistics
def displacement_stats(a, b, mask=None):
    d = np.linalg.norm(np.asarray(a) - np.asarray(b), axis=1) * 1000
    if mask is not None:
        d = d[mask]
    if not len(d):
        return {"n": 0}
    return {"n": int(len(d)), "max_mm": float(d.max()), "mean_mm": float(d.mean()), "rms_mm": float(np.sqrt((d ** 2).mean())),
            "p95_mm": float(np.percentile(d, 95)), "p99_mm": float(np.percentile(d, 99)),
            "moved_over_0_1mm": int((d > 0.1).sum())}


def mean_curvature_normal(P, tris):
    """Cotangent-Laplacian mean curvature (1/m) with sign (+ convex for outward normals)."""
    P = np.asarray(P, float)
    n = len(P)
    L = np.zeros((n, 3))
    A = np.zeros(n)
    for k in range(3):
        i, j, o = tris[:, k], tris[:, (k + 1) % 3], tris[:, (k + 2) % 3]
        u, v = P[i] - P[o], P[j] - P[o]
        cot = np.einsum("ij,ij->i", u, v) / np.maximum(np.linalg.norm(np.cross(u, v), axis=1), 1e-18)
        cot = np.clip(cot, -20, 20)
        e = (P[j] - P[i]) * (cot / 2)[:, None]
        for ax in range(3):
            L[:, ax] += np.bincount(i, e[:, ax], minlength=n) - np.bincount(j, e[:, ax], minlength=n)
    area = np.linalg.norm(np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]]), axis=1) / 2
    for k in range(3):
        A += np.bincount(tris[:, k], area / 3, minlength=n)
    H = L / np.maximum(A, 1e-12)[:, None] / 2
    vn = vertex_normals(P, tris)
    return -np.einsum("ij,ij->i", H, vn)


def ramp(values, lo, hi, stops=((0.17, 0.32, 0.63), (0.44, 0.68, 0.82), (0.93, 0.93, 0.90), (0.95, 0.62, 0.32), (0.70, 0.09, 0.17))):
    """Colour ramp (diverging, colour-blind safe blue - neutral - red) as float RGB."""
    t = np.clip((np.asarray(values, float) - lo) / max(hi - lo, 1e-12), 0, 1) * (len(stops) - 1)
    i = np.minimum(t.astype(int), len(stops) - 2)
    f = (t - i)[:, None]
    S = np.asarray(stops)
    return S[i] * (1 - f) + S[i + 1] * f


# ------------------------------------------------------------- planar sections
def section_loops(P, tris, point, normal):
    """Ordered outlines where a plane cuts a surface: list of ``(points (k,3), closed)``.

    Neighbouring triangles are chained through their shared edges, so two separate parts that
    pass through the same plane (an arm beside the trunk, two fingers) give two separate loops.
    """
    P, tris = np.asarray(P, float), np.asarray(tris)
    d = (P - np.asarray(point, float)) @ (np.asarray(normal, float) / np.linalg.norm(normal))
    neg = d < 0
    c = neg[tris].sum(1)
    t = tris[(c > 0) & (c < 3)]
    if not len(t):
        return []
    ends = []
    for i in range(3):
        a, b = t[:, i], t[:, (i + 1) % 3]
        ends.append((neg[a] != neg[b], np.minimum(a, b), np.maximum(a, b)))
    n = len(P)
    keys = np.stack([np.where(m, lo * n + hi, -1) for m, lo, hi in ends], 1)
    keys.sort(axis=1)                                            # exactly two valid keys per triangle
    pair = keys[:, 1:]
    uk, inv = np.unique(pair, return_inverse=True)
    inv = inv.reshape(-1, 2)
    lo, hi = uk // n, uk % n
    s = d[lo] / (d[lo] - d[hi])
    X = P[lo] + s[:, None] * (P[hi] - P[lo])
    nb = [[] for _ in uk]
    for a, b in inv:
        nb[a].append(b)
        nb[b].append(a)
    seen, loops = np.zeros(len(uk), bool), []
    for start in sorted(range(len(uk)), key=lambda i: len(nb[i])):   # open ends first
        if seen[start]:
            continue
        chain, cur, prev = [start], start, -1
        seen[start] = True
        while True:
            nxt = [x for x in nb[cur] if x != prev and not seen[x]]
            if not nxt:
                break
            prev, cur = cur, nxt[0]
            seen[cur] = True
            chain.append(cur)
        closed = len(chain) > 2 and start in nb[cur]
        loops.append((X[chain], closed))
    return loops


def loop_plane_coords(L, point, normal, xdir):
    n = np.asarray(normal, float) / np.linalg.norm(normal)
    e1 = np.asarray(xdir, float) - (np.asarray(xdir, float) @ n) * n
    e1 /= np.linalg.norm(e1)
    q = np.asarray(L, float) - np.asarray(point, float)
    return np.column_stack([q @ e1, q @ np.cross(n, e1)])


def winding_number(xy, p=(0.0, 0.0)):
    """How many times a closed 2D polygon goes round ``p`` (0 = outside)."""
    q = np.asarray(xy, float) - np.asarray(p, float)
    a = np.arctan2(q[:, 1], q[:, 0])
    da = np.diff(np.append(a, a[0]))
    return int(np.round(np.sum((da + np.pi) % (2 * np.pi) - np.pi) / (2 * np.pi)))


def polygon_area(xy):
    x, y = np.asarray(xy, float).T
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def enclosing_loop(loops, point, normal):
    """The smallest closed section loop that goes round ``point`` (None if there is none)."""
    h = np.array([1.0, 0, 0]) if abs(np.asarray(normal)[0]) < 0.8 * np.linalg.norm(normal) else np.array([0, 1.0, 0])
    best, area = None, np.inf
    for L, closed in loops:
        if not closed or len(L) < 6:
            continue
        xy = loop_plane_coords(L, point, normal, h)
        if winding_number(xy) != 0 and abs(polygon_area(xy)) < area:
            best, area = L, abs(polygon_area(xy))
    return best


def ray_radius(xy, theta):
    """Outermost hit of a ray from the origin at angle ``theta`` with a closed 2D polyline (nan: no hit)."""
    a = np.asarray(xy, float)
    b = np.roll(a, -1, axis=0)
    out = np.full(len(np.atleast_1d(theta)), np.nan)
    for i, th in enumerate(np.atleast_1d(theta)):
        u, v = np.array([np.cos(th), np.sin(th)]), np.array([-np.sin(th), np.cos(th)])
        pa, pb = a @ v, b @ v
        m = (pa < 0) != (pb < 0)
        if m.any():
            s = pa[m] / (pa[m] - pb[m])
            r = (a[m] + s[:, None] * (b[m] - a[m])) @ u
            if (r > 0).any():
                out[i] = r[r > 0].max()
    return out
