"""Clothes that stay on the outside of moving skin (offline authoring; needs scipy).

Fabric is not glued to skin. A garment carried by the flesh is torn and folded wherever skin moves far, above all under a
raised arm. Here the garment is elastic fabric that is held only by its own shape and by the body under it, and it is the garment
that gives way, never the body. :class:`GarmentFit` knows where the body lies under the cloth and which way is out,
:class:`ClothSheet` solves the fabric pose after pose, and ``GarmentFit.covered`` tells which skin is under cloth: only skin that
is covered in every pose may be left out of an exported file.
"""
from __future__ import annotations

import numpy as np

from . import meshops as mo
from .lattice import _scipy
from .skin_layer import _closest

DEFAULTS = {"reach_mm": 45.0, "facing": 0.2, "neighbours": 12, "border_mm": 14.0}


class GarmentFit:
    def __init__(self, G0, tris, B0, body_tris, options=None):
        self.o = {**DEFAULTS, **(options or {})}
        self.T, self.BT = np.asarray(tris), np.asarray(body_tris)
        self.G0 = np.asarray(G0, float)
        E = np.sort(np.vstack([self.T[:, [0, 1]], self.T[:, [1, 2]], self.T[:, [2, 0]]]), axis=1)
        u, cnt = np.unique(E, axis=0, return_counts=True)
        self.edges, self.border = u, np.unique(u[cnt == 1])
        B0 = self.B0 = np.asarray(B0, float)
        lo, hi = self.G0.min(0) - 0.12, self.G0.max(0) + 0.12
        near = ((B0 > lo) & (B0 < hi)).all(1)
        self.near_tris = np.where(near[self.BT].all(1))[0]                             # only this part of the body can ever lie under the garment
        self.near_verts = np.unique(self.BT[self.near_tris])
        self.out0 = self._outward(B0)
        _, _, self.gap0 = self.gap(self.G0, B0, self.out0)

    def _outward(self, B0, rounds=6):
        """Which way is out, per garment vertex at rest: the normal of the body under it. A hem that is rolled over has an
        inner side that faces the body, so the garment's own normals cannot tell."""
        _, SN, T, tree = self.prepare(B0)
        N, k = mo.vertex_normals(self.G0, self.T), self.o["neighbours"]
        _, c = tree.query(self.G0, k=k)
        i, c = np.repeat(np.arange(len(self.G0)), k), c.ravel()
        q, b = _closest(self.G0[i], B0[T[c, 0]], B0[T[c, 1]], B0[T[c, 2]])
        n = np.einsum("cj,cjk->ck", b, SN[T[c]])
        d = np.linalg.norm(self.G0[i] - q, axis=1)
        # the outer side of the cloth votes with its own direction; every vertex then takes the opinion around it
        sm = N.copy()
        e = self.edges
        for _ in range(12):
            a = sm.copy()
            for k3 in range(3):
                a[:, k3] += np.bincount(e[:, 0], sm[e[:, 1], k3], len(sm)) + np.bincount(e[:, 1], sm[e[:, 0], k3], len(sm))
            sm = a / np.maximum(np.linalg.norm(a, axis=1), 1e-12)[:, None]
        d = d + 10.0 * (np.sum(n * sm[i], 1) < 0)
        out = n[d.reshape(-1, k).argmin(1) + np.arange(len(self.G0)) * k]
        for _ in range(rounds):
            a = out.copy()
            for k3 in range(3):
                a[:, k3] += np.bincount(e[:, 0], out[e[:, 1], k3], len(out)) + np.bincount(e[:, 1], out[e[:, 0], k3], len(out))
            out = a / np.maximum(np.linalg.norm(a, axis=1), 1e-12)[:, None]
        return out

    def outward(self, Y):
        """The same directions on the moved garment: turned with the cloth around each vertex."""
        return np.einsum("vij,vj->vi", self.turn(Y), self.out0)

    def turn(self, Y):
        """How the cloth around each vertex has turned since rest (3x3 rotations)."""
        from .lattice import polar
        e, n = self.edges, len(Y)
        i, j = np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]]
        if not hasattr(self, "_hood"):                                                  # neighbourhood of three rings, wide enough to ignore a rolled hem
            _, sp, _, _ = _scipy()
            A = sp.coo_matrix((np.ones(len(i)), (i, j)), shape=(n, n)).tocsr() + sp.identity(n, format="csr")
            A = (A @ A @ A).tocsr()
            A.data[:] = 1
            self._hood = sp.diags(1 / np.asarray(A.sum(1)).ravel()) @ A
            c = self._hood @ self.G0
            self._cov0 = (self._hood @ np.einsum("vi,vj->vij", self.G0, self.G0).reshape(n, 9)).reshape(n, 3, 3) - np.einsum("vi,vj->vij", c, c)
            self._c0 = c
            w, V = np.linalg.eigh(self._cov0)
            self._eig = w, V, np.sign(np.linalg.det(V))
        H = self._hood
        c = H @ Y
        M = (H @ np.einsum("vi,vj->vij", Y, self.G0).reshape(n, 9)).reshape(n, 3, 3) - np.einsum("vi,vj->vij", c, self._c0)
        # nearly flat patches say nothing across the cloth: complete them with their own normal
        w, V, sign = self._eig
        N0 = V[:, :, 0]
        a, b = np.einsum("vij,vj->vi", M, V[:, :, 1]), np.einsum("vij,vj->vi", M, V[:, :, 2])
        N1 = np.cross(a, b) * sign[:, None]
        N1 /= np.maximum(np.linalg.norm(N1, axis=1), 1e-18)[:, None]
        return polar(M / np.maximum(w[:, 2], 1e-18)[:, None, None] + np.einsum("vi,vj->vij", N1, N0))[0]

    def gap(self, Y, B, N=None):
        """Nearest body point that faces the way the cloth does: (point, body normal, signed distance; far = +reach)."""
        return self.gap_near(Y, self.outward(Y) if N is None else N, self.prepare(B))

    def prepare(self, B):
        """Everything about one posed body that nearest-point queries need."""
        from scipy.spatial import cKDTree
        T = self.BT[self.near_tris]
        return B, mo.vertex_normals(B, self.BT), T, cKDTree(B[T].mean(1))

    def gap_near(self, Y, N, near):
        return self._nearest(Y, N, *near, self.o["reach_mm"] / 1000)[:3]

    def _nearest(self, X, N, S, SN, T, tree, reach):
        k = self.o["neighbours"]
        _, c = tree.query(X, k=k)
        i, c = np.repeat(np.arange(len(X)), k), c.ravel()
        q, b = _closest(X[i], S[T[c, 0]], S[T[c, 1]], S[T[c, 2]])
        n = np.einsum("cj,cjk->ck", b, SN[T[c]])
        n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
        d = np.linalg.norm(X[i] - q, axis=1) + 10.0 * (np.sum(n * N[i], 1) < self.o["facing"])
        j = d.reshape(-1, k).argmin(1) + np.arange(len(X)) * k
        ok = d[j] < reach
        s = np.where(ok, np.sum((X - q[j]) * n[j], 1), reach)
        return np.where(ok[:, None], q[j], X), n[j], s, c[j], b[j]

    def covered(self, X, B, all_body):
        """Mask over all body vertices: safely under cloth in this pose, away from every hem."""
        from scipy.spatial import cKDTree
        o, T, V = self.o, self.T, self.near_verts
        NG, BN = self.outward(X), mo.vertex_normals(B, self.BT)
        q, m, s, t, _ = self._nearest(B[V], BN[V], X, NG, T, cKDTree(X[T].mean(1)), o["reach_mm"] / 1000)
        under = (s < 0) & (s > -o["reach_mm"] / 1000 + 1e-9)
        hem = cKDTree(X[self.border]).query(q)[0] > o["border_mm"] / 1000 if len(self.border) else np.ones(len(V), bool)
        v, n = q - B[V], BN[V]                                   # the cloth has to lie above the point, not beside it: next to a strap the nearest cloth is its edge
        up = np.sum(v * n, 1)
        above = np.linalg.norm(v - up[:, None] * n, axis=1) < 0.001 + 0.35 * np.abs(up)
        out = np.zeros(all_body, bool)
        out[V[under & hem & above]] = True
        return out


CLOTH = {
    "give": (0.86, 1.22),            # stretch fabric gives this much without resisting (it is worn slightly tight)
    "beyond": 12.0, "soft": 1.0,     # stiffness outside / inside that range
    "bend_mm": 7.0, "sliver_mm": 1.5,  # features smaller than this keep the shape they have at rest; triangles thinner than this count less
    "contact_mm": 5.0,               # contact stiffness as a length: smaller = harder
    "gap_mm": 1.2, "fold_mm": 6.0, "round_mm": 50.0, "hug_mm": 7.0, "hug_pull": 0.35, "hug_reach_mm": 25.0,
    "sew_mm": 4.0,                   # separate pieces of a garment that lie so close at rest are sewn together there
    "iterations": 60, "contact_every": 3, "tolerance_mm": 0.02,
}


def seams_between(P, E, reach):
    """(points, partners) where separate pieces of one garment overlap at rest, for example a strap laid on a cup: each such point and the nearest point of the other piece."""
    from scipy.spatial import cKDTree
    piece = mo.pieces(np.ones(len(P), bool), E)
    a, b = [], []
    names = np.unique(piece)
    for k in names if len(names) > 1 else ():
        own, other = np.where(piece == k)[0], np.where(piece != k)[0]
        d, j = cKDTree(P[other]).query(P[own], distance_upper_bound=reach)
        a.append(own[np.isfinite(d)])
        b.append(other[j[np.isfinite(d)]])
    return (np.concatenate(a), np.concatenate(b)) if a else (np.zeros(0, int), np.zeros(0, int))


class ClothSheet:
    """Elastic fabric over a moving body, solved pose after pose (projective: local shapes, one global solve).

    The fabric is held by nothing but its own elasticity and the body under it, so it slides where skin slides away
    beneath it: the armhole of a top stays on the chest wall while the skin of the armpit moves up with the arm.
    With the body at rest the solution is the resting garment itself, exactly.
    """

    def __init__(self, G0, tris, fit, fixed=None, options=None):
        _, sp, _, sl = _scipy()
        o = self.o = {**CLOTH, **(options or {})}
        self.G0, self.fit = np.asarray(G0, float), fit
        P, n, T = self.G0, len(G0), np.asarray(tris)
        self.free = np.ones(n, bool) if fixed is None else ~np.asarray(fixed)
        T = T[self.free[T].any(1)]                                                     # nothing else enters the equations
        A, B, C = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
        e1, e2 = B - A, C - A
        area2 = np.linalg.norm(np.cross(e1, e2), axis=1)
        ok = area2 > 1e-12
        self.T = T = T[ok]
        e1, e2, area2 = e1[ok], e2[ok], area2[ok]
        # material frame of every triangle and the gradient operator (3 corners -> 2 tangents)
        u = e1 / np.linalg.norm(e1, axis=1)[:, None]
        w = np.cross(np.cross(e1, e2), u)
        w /= np.linalg.norm(w, axis=1)[:, None]
        D = np.stack([np.stack([np.sum(e1 * u, 1), np.sum(e2 * u, 1)], 1), np.stack([np.sum(e1 * w, 1), np.sum(e2 * w, 1)], 1)], 1)
        Di = np.linalg.inv(D)
        G = np.empty((len(T), 3, 2))                                                   # d position / d material = sum corner * G
        G[:, 1], G[:, 2] = Di[:, 0], Di[:, 1]
        G[:, 0] = -G[:, 1] - G[:, 2]
        longest = np.sqrt(np.maximum.reduce([np.sum(e1 ** 2, 1), np.sum(e2 ** 2, 1), np.sum((C - B)[ok] ** 2, 1)]))
        thin = np.clip(area2 / longest / (o["sliver_mm"] / 1000), 0, 1) ** 2           # hems are full of slivers; they must not dominate
        m = len(T)
        row = np.repeat(np.arange(2 * m), 3)
        val = G.transpose(0, 2, 1).reshape(2 * m, 3).ravel()
        self.Gr = sp.csr_matrix((val, (row, np.repeat(T, 2, axis=0).ravel())), shape=(2 * m, n))
        self.W = np.repeat(area2 / 2 * thin, 2)
        K = (self.Gr.T @ sp.diags(self.W) @ self.Gr).tocsr()
        # bending: how far a vertex stands out from its neighbours, with weights that ignore how the mesh happens to be cut
        E = np.unique(np.sort(np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1), axis=0)
        L = np.linalg.norm(P[E[:, 0]] - P[E[:, 1]], axis=1)
        k = 1 / np.maximum(L, o["sliver_mm"] / 1000)
        S = sp.coo_matrix((np.r_[k, k], (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n)).tocsr()
        d = np.asarray(S.sum(1)).ravel()
        U = (sp.identity(n) - sp.diags(1 / np.maximum(d, 1e-9)) @ S).tocsr()
        self.va = np.maximum(np.bincount(T.ravel(), np.repeat(area2 / 6, 3), n), 1e-9)
        h2 = np.bincount(np.r_[E[:, 0], E[:, 1]], np.r_[L, L] ** 2, n) / np.maximum(np.bincount(np.r_[E[:, 0], E[:, 1]], minlength=n), 1)
        wb = self.va / np.maximum(h2 / 4, 1e-7) ** 2 * (o["bend_mm"] / 1000) ** 2       # so that the result does not depend on the mesh size
        self.B = (sp.diags(np.sqrt(wb)) @ U).tocsr()
        self.curv = self.B @ P
        self.kc = self.va / (o["contact_mm"] / 1000) ** 2
        self.stiff = o["beyond"]
        a, b = self.sewn = seams_between(P, fit.edges, o["sew_mm"] / 1000)
        w = np.sqrt(self.stiff * np.maximum(K.diagonal()[a], np.median(K.diagonal()[T.ravel()])))
        i = np.arange(len(a))
        self.S = sp.coo_matrix((np.r_[w, -w], (np.r_[i, i], np.r_[a, b])), shape=(len(a), n)).tocsr()
        self.apart = (P[a] - P[b]) * w[:, None]
        H = (self.stiff * K + self.B.T @ self.B + self.S.T @ self.S + sp.diags(self.kc)).tocsr()
        f = self.f = np.where(self.free)[0]
        self.h = np.where(~self.free & (np.bincount(T.ravel(), minlength=n) > 0))[0]
        self.lu = sl.splu(H[f][:, f].tocsc())
        self.Hfh = H[f][:, self.h]
        E0 = fit.edges
        far = np.zeros(n)
        np.maximum.at(far, E0.ravel(), np.repeat(np.linalg.norm(P[E0[:, 0]] - P[E0[:, 1]], axis=1), 2))
        chord = np.minimum(far ** 2 / (8 * o["round_mm"] / 1000), 0.002)                # a long straight edge would cut through a rounded body between its two ends
        self.gap = o["gap_mm"] / 1000 + self._under(o["fold_mm"] / 1000) + chord
        self.rest_gap = np.maximum(fit.gap0, self.gap)
        self.hug = (np.abs(fit.gap0) < o["hug_mm"] / 1000)[f]

    def _under(self, reach, slope=0.2):
        """How much cloth lies between each vertex and the body at rest. A hem is folded over itself, and pressing all its layers to
        the same distance from the skin would push one through the other; so every layer keeps its height above the one beneath."""
        from scipy.spatial import cKDTree
        P, out, g0 = self.G0, self.fit.out0, self.fit.gap0
        d, c = cKDTree(P).query(P, k=min(24, len(P)))
        v = P[:, None] - P[c]
        h = np.einsum("ikj,ij->ik", v, out)
        across = np.sqrt(np.maximum(np.sum(v * v, 2) - h * h, 0))
        up = g0[:, None] - g0[c] - slope * across                                       # a gentle slope is no layer
        return np.clip(np.where(across < reach, up, 0).max(1), 0, reach)

    def _shape(self, X):
        """Per triangle the nearest allowed shape: rotation kept, stretch brought back towards the range the fabric gives."""
        o, m = self.o, len(self.T)
        F = (self.Gr @ X).reshape(m, 2, 3)                                             # rows: images of the two material directions
        a, b, c = np.sum(F[:, 0] ** 2, 1), np.sum(F[:, 0] * F[:, 1], 1), np.sum(F[:, 1] ** 2, 1)
        d = np.sqrt(np.maximum(((a - c) / 2) ** 2 + b * b, 0))
        s = np.sqrt(np.stack([(a + c) / 2 + d, np.maximum((a + c) / 2 - d, 1e-12)], 1))
        th = 0.5 * np.arctan2(2 * b, a - c)
        co, si = np.cos(th), np.sin(th)
        V = np.stack([np.stack([co, si], 1), np.stack([-si, co], 1)], 1)               # rows: principal material directions
        # inside the range only the soft spring acts, outside the stiff one; both share one matrix, so the target is mixed
        k = o["soft"] / o["beyond"]
        t = np.clip(s, *o["give"])
        t = t + (1 - t) * k
        t = np.where((s > o["give"][0]) & (s < o["give"][1]), s + (1 - s) * k, t)
        T = V.transpose(0, 2, 1) @ ((V @ F) * (t / np.maximum(s, 1e-9))[:, :, None])
        return T.reshape(2 * m, 3), s

    def step(self, X, B, near):
        """Solve one pose. ``near``: the body's prepared nearest-point query. Returns (positions, record)."""
        o, g, f = self.o, self.gap[self.f], self.f
        lam, reach, rest = np.zeros(len(f)), o["hug_reach_mm"] / 1000, self.rest_gap[self.f]
        X = X.copy()
        for it in range(o["iterations"]):
            if it % o["contact_every"] == 0:
                R = self.fit.turn(X)
                q, n, d = self.fit.gap_near(X[f], np.einsum("vij,vj->vi", R[f], self.fit.out0[f]), near)
                bend = self.B.T @ np.einsum("vij,vj->vi", R, self.curv) + self.S.T @ np.einsum("vij,vj->vi", R[self.sewn[0]], self.apart)
            else:
                d = np.sum((X[f] - q) * n, 1)
            need = g - d
            lam = np.maximum(lam + 0.5 * need, 0)                                      # the push builds up until the fabric really is outside
            c = np.maximum(need, 0) + lam
            pull = self.hug & (d > rest) & (d < reach) & (c <= 0)
            c = np.where(pull, o["hug_pull"] * (rest - d), c)
            tgt, s = self._shape(X)
            rhs = self.stiff * (self.Gr.T @ (self.W[:, None] * tgt)) + bend
            Y = self.lu.solve(rhs[f] + self.kc[f, None] * (X[f] + c[:, None] * n) - self.Hfh @ X[self.h])
            mv = np.linalg.norm(Y - X[f], axis=1).max()
            X[f] = Y
            if mv < o["tolerance_mm"] / 1000 and it > 8:
                break
        d = self.fit.gap_near(X[f], self.fit.outward(X)[f], near)[2]
        return X, {"iterations": it + 1, "last_move_mm": round(float(mv * 1000), 3), "least_gap_mm": round(float(d.min() * 1000), 2),
                   "stretch": (round(float(np.percentile(s[:, 0], 99.9)), 3), round(float(np.percentile(s[:, 1], 0.1)), 3))}


def taken_along(fit, X, near, B):
    """The cloth as the body under it takes it along to its next pose: around every point it moves like one stiff piece, with the average turn and shift of the skin beneath.
    A start for the solver when the whole body moves far (a squat); skin that only slides a little must not drag the cloth."""
    from .dressing import body_turn
    from .lattice import polar
    A, SN, T, tree = near
    q, _, d, t, b = fit._nearest(X, fit.outward(X), A, SN, T, tree, fit.o["reach_mm"] / 1000)
    on = (d < fit.o["reach_mm"] / 1000).astype(float)
    if not on.any():
        return X
    H, n = fit._hood, len(X)
    w = np.maximum(H @ on, 1e-9)[:, None]
    old, new = (H @ (q * on[:, None])) / w, (H @ (np.einsum("ik,ikd->id", b, B[T[t]]) * on[:, None])) / w
    R = polar(((H @ (body_turn(A, B, T[t]).reshape(n, 9) * on[:, None])) / w).reshape(n, 3, 3) + 1e-9 * np.eye(3))[0]
    Y = new + np.einsum("vij,vj->vi", R, X - old)
    lost = w[:, 0] <= 1e-9
    Y[lost] = X[lost] + (new - old)[~lost].mean(0)
    return Y


def wear(sheet, bodies, far=0.005):
    """Fabric for a run of body surfaces that starts at (or near) the resting one; each pose starts from the one before. Where the body under the cloth moves farther than
    ``far`` from one pose to the next, the cloth is first taken along with it."""
    X, out, rec, last = sheet.G0.copy(), [], [], sheet.fit.prepare(sheet.fit.B0)
    V = sheet.fit.near_verts
    for B in bodies:
        near = sheet.fit.prepare(B)
        if np.median(np.linalg.norm(B[V] - last[0][V], axis=1)) > far:
            Y = taken_along(sheet.fit, X, last, B)
            X = np.where(sheet.free[:, None], Y, X)
        X, r = sheet.step(X, B, near)
        out.append(X)
        rec.append(r)
        last = near
    return out, rec


def erode(mask, edges, rings):
    m = mask.copy()
    for _ in range(rings):
        e = edges[m[edges[:, 0]] != m[edges[:, 1]]]
        m[e.ravel()] = False
    return m
