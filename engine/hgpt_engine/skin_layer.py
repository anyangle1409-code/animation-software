"""Thin elastic skin that slides over the solved flesh (offline authoring; needs scipy).

The volume solver gives the shape of the flesh. Real skin is not glued to it: it slides sideways, so
that stretch spreads out instead of concentrating in one strip, and it resists sharp creases. This
module finds the skin that

* stays on the flesh in the direction of the normal (stiff) and may slide along it (very soft),
* keeps the relief of the resting model, carried along by the smooth part of the deformation, and
* forgets a fold of the resting pose once the fold has opened: where two skin walls that faced each
  other at rest (the front of the armpit) have moved apart, the old crease no longer has a cause.

At rest the solution is the resting surface itself, exactly.
"""
from __future__ import annotations

import numpy as np

from . import meshops as mo
from .lattice import _scipy

DEFAULTS = {
    "bend_mm": 4.5, "bend_open_mm": 17.0,      # length below which irregularities are ironed out; the larger value applies to opened folds
    "membrane_mm": 4.0, "slide_mm": 95.0,      # distance over which stretch evens out
    "fold_reach_m": 0.034, "fold_open_m": (0.010, 0.045),
    "smooth_field": 8, "iterations": 60, "tolerance_mm": 0.05, "foot_every": 4,
    "limit": (0.62, 1.55), "limit_mm": 12.0,   # stretch range the skin tries to keep by sliding along the flesh
    "limit_gain": 40.0, "limit_far": 2.2, "limit_rounds": 4,       # an edge that is ``limit_far`` times outside that range pulls (1 + gain) times harder
    "limit_short": 25.0,       # and up to this many times more if it is shorter than usual: a shift nobody sees stretches a very short edge many times
    "contact_rounds": 12, "contact_steps": 10, "contact_weight": 25.0, "contact_gap_mm": 0.25, "contact_reach_mm": 16.0,
    "time_passes": 2, "time_sigma": 1.5, "time_weight": 1.5,            # steadiness over a run of poses (sigma in poses)
    "crease_mm": 10.0, "crease_gain": 1.35, "crease_keep": 0.75, "crease_max_mm": 16.0,     # a crossing within one small crease is smoothed instead
    "fold_deg": 50.0, "fold_rest_deg": 40.0, "fold_rounds": 12,       # an edge bent further than this (and not so at rest) is a pinched triangle, not a fold: rounded off
    "close": 0.27,             # points nearer to each other than this part of the usual spacing are one spot of skin and move as one
    "defect_rings": 4,         # skin this near to a crossing of the RESTING surface is not pushed apart (a source defect no pose can cure); it is reported
}


class SkinLayer:
    def __init__(self, P, tris, idx, w, options=None):
        _, sp, _, _ = _scipy()
        o = self.o = {**DEFAULTS, **(options or {})}
        self.idx = np.asarray(idx)
        n = len(self.idx)
        loc = np.full(len(P), -1)
        loc[self.idx] = np.arange(n)
        T = loc[np.asarray(tris)]
        T = T[(T >= 0).all(1)]
        self.T, self.P = T, np.asarray(P, float)[self.idx]
        P = self.P
        A, B, C = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]

        def cot(a, b, c):
            u, v = b - a, c - a
            return np.sum(u * v, 1) / np.maximum(np.linalg.norm(np.cross(u, v), axis=1), 1e-12)
        I = np.concatenate([T[:, 1], T[:, 2], T[:, 0]])
        J = np.concatenate([T[:, 2], T[:, 0], T[:, 1]])
        W = 0.5 * np.concatenate([cot(A, B, C), cot(B, C, A), cot(C, A, B)])
        K = sp.coo_matrix((np.r_[W, W], (np.r_[I, J], np.r_[J, I])), shape=(n, n)).tocsr()
        K.data = np.clip(K.data, 0.03, 4.0)
        self.K = K
        self.L = (sp.diags(np.asarray(K.sum(1)).ravel()) - K).tocsr()
        ar = np.linalg.norm(np.cross(B - A, C - A), axis=1) / 6
        self.area = np.maximum(np.bincount(T.ravel(), np.repeat(ar, 3), n), 1e-9)
        self.delta = self.L @ P
        adj = K.copy()
        adj.data[:] = 1
        self.avg = sp.diags(1 / np.maximum(np.asarray(adj.sum(1)).ravel(), 1)) @ adj
        # border of the owned patch and vertices without triangles stay where the flesh puts them
        E = np.sort(np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1)
        u, cnt = np.unique(E, axis=0, return_counts=True)
        pin = np.zeros(n, bool)
        pin[u[cnt == 1].ravel()] = True
        pin[np.bincount(T.ravel(), minlength=n) == 0] = True
        pin |= np.asarray(w) < 0.02
        self.pin = pin
        self.edges = u
        self.edge_rest = np.linalg.norm(P[u[:, 0]] - P[u[:, 1]], axis=1)
        m = len(u)
        self.Le = sp.csr_matrix((np.r_[np.ones(m), -np.ones(m)], (np.r_[np.arange(m), np.arange(m)], u.T.ravel())), shape=(m, n))
        self._folds()
        self.faces = mo.EdgeFaces(T)
        self.flat = np.abs(self.faces.signed_dihedral(P, T)) < o["fold_rest_deg"]
        self.rest_pairs = mo.intersecting_triangles(P, T)[0]
        self.defect = self._rings(self.rest_pairs, o["defect_rings"]) if len(self.rest_pairs) else np.zeros(n, bool)
        self.spots = self._spots()

    def _folds(self):
        """Pairs of skin walls that face each other closely at rest."""
        from scipy.spatial import cKDTree
        N = self.N0 = mo.vertex_normals(self.P, self.T)
        r = self.o["fold_reach_m"]
        t = cKDTree(self.P)
        pairs = t.query_pairs(r, output_type="ndarray")
        a, b = np.r_[pairs[:, 0], pairs[:, 1]], np.r_[pairs[:, 1], pairs[:, 0]]
        d = self.P[b] - self.P[a]
        L = np.linalg.norm(d, axis=1)
        ok = (np.sum(N[a] * N[b], 1) < -0.35) & (np.sum(d * N[a], 1) > 0.55 * L)
        a, b, L = a[ok], b[ok], L[ok]
        o = np.lexsort((L, a))
        first = np.unique(a[o], return_index=True)
        self.fold_i, self.fold_j, self.fold_d = first[0], b[o][first[1]], L[o][first[1]]

    def opened(self, X):
        """0 = as at rest, 1 = the fold this vertex belonged to has opened."""
        u = np.zeros(len(X))
        if len(self.fold_i):
            d = np.linalg.norm(X[self.fold_i] - X[self.fold_j], axis=1) - self.fold_d
            lo, hi = self.o["fold_open_m"]
            t = np.clip((d - lo) / (hi - lo), 0, 1)
            u[self.fold_i] = t * t * (3 - 2 * t)
            for _ in range(3):                                   # soft edge towards the neighbours
                u = np.maximum(u * 0.98, self.avg @ u)
        return u

    def relax_sequence(self, Xs, Fs):
        """Skin for a run of neighbouring poses: solved one after the other, then once more close to its own
        path smoothed over time, so that the skin never picks a different slide from one pose to the next."""
        from .lattice import polar
        o, state, Y, rec, E = self.o, None, [], [], []
        again = len(Xs) >= 3 and o["time_passes"] > 0
        if again:                                                # rounding off sharp edges is left to the later passes, which start afresh anyway
            self.o = {**o, "fold_rounds": 0}
        for X, F in zip(Xs, Fs):
            y, r = self.relax(X, F, state)
            state = r.pop("state")
            Y.append(y)
            rec.append(r)
            E.append(np.ones(len(X)) if state is None else state[2])
        self.o = o
        if not again:
            return self._carried(Y, rec)
        R = [polar(self._smooth(F))[0] for F in Fs]
        for _ in range(o["time_passes"]):
            slide = np.stack([np.einsum("cji,cj->ci", Rk, y - X) for Rk, y, X in zip(R, Y, Xs)])
            q = np.arange(-6, 7)
            k = np.exp(-0.5 * (q / o["time_sigma"]) ** 2)
            i = np.clip(np.arange(len(Xs))[:, None] + q[None], 0, len(Xs) - 1)      # the end poses are held
            slide = np.tensordot(k / k.sum(), slide[i], axes=(0, 1))
            ease = np.tensordot(k / k.sum(), np.stack(E)[i], axes=(0, 1))          # spots that had to be smoothed stay so in the neighbouring poses
            Y, new, E = [], [], []
            for f, (X, F) in enumerate(zip(Xs, Fs)):
                y, r = self.relax(X, F, (None, np.zeros(len(X), bool), ease[f]), X + np.einsum("cij,cj->ci", R[f], slide[f]))
                state = r.pop("state")
                E.append(np.ones(len(X)) if state is None else state[2])
                Y.append(y)
                new.append({**r, "crossings_first_pass": rec[f]["crossings"]})
            rec = new
        return self._carried(Y, rec)

    def _spots(self):
        """Groups of points that lie far closer together than the mesh usually is: (members, members and their neighbours)."""
        size = np.median(self.edge_rest) if len(self.edges) else 0.0
        e = self.edges[self.edge_rest < self.o["close"] * size]
        e = e[~self.pin[e].any(1)]
        m = np.zeros(len(self.P), bool)
        m[e.ravel()] = True
        lab, out = mo.pieces(m, e), []
        for g in np.unique(lab[m]):
            k = np.where(lab == g)[0]
            if np.linalg.norm(np.ptp(self.P[k], axis=0)) < 0.5 * size:         # a finely built area is not a spot
                out.append((k, np.where(self._around(k, 1))[0]))
        return out

    def carry(self, y):
        """Each such spot turned and shifted as a whole with the skin around it; nothing else moves."""
        y = np.array(y, float)
        new = y.copy()
        for k, near in self.spots:
            a, b = self.P[near] - self.P[near].mean(0), y[near] - y[near].mean(0)
            U, _, V = np.linalg.svd(a.T @ b)
            R = V.T @ np.diag([1, 1, np.sign(np.linalg.det(V.T @ U.T))]) @ U.T
            new[k] = y[k].mean(0) + (self.P[k] - self.P[k].mean(0)) @ R.T
        return new

    def _carried(self, Y, rec):
        if not self.spots:
            return Y, rec
        k, out = np.unique(np.concatenate([q[0] for q in self.spots])), []
        for y, r in zip(Y, rec):
            new = self.carry(y)
            reach = 2 * np.linalg.norm(y[self.edges[:, 0]] - y[self.edges[:, 1]], axis=1).max()        # whatever can touch a triangle at such a spot
            near = np.where((mo.nearest_index(y[k]).query(y)[0] < reach)[self.T].any(1))[0]
            a, b = (len(self.split_known(mo.intersecting_triangles(q, self.T, subset=near)[0])[0]) for q in (y, new))
            r["spots_moved_mm"] = round(float(np.linalg.norm(new - y, axis=1).max()) * 1000, 3) if b <= a else 0.0
            out.append(new if b <= a else y)                                   # never at the price of a crossing
        return out, rec

    def _smooth(self, F):
        G = np.asarray(F).reshape(len(F), 9)
        for _ in range(self.o["smooth_field"]):
            G = 0.4 * G + 0.6 * (self.avg @ G)
        return G.reshape(-1, 3, 3)

    def relax(self, X, F, state=None, target=None, obstacle=None):
        """Skin over the flesh positions X with the deformation gradient F at every vertex.

        ``state`` is the record's ``state`` of a neighbouring pose (where every vertex sat on the flesh, and
        where creases had to be eased); it saves time and keeps neighbouring poses alike. ``target``: positions the
        skin should stay close to (used to keep a sequence steady). ``obstacle``: function of positions that returns
        (signed distance to equipment, outward direction, how far skin may press in); skin is kept outside of it.
        """
        o, n = self.o, len(X)
        if np.abs(X - self.P).max() < 1e-9:
            return X.copy(), {"opened": 0.0, "crossings": 0, "state": None, "iterations": 0, "last_step_mm": 0.0}
        G = self._smooth(F)
        u = self.opened(X)
        start, touch, ease = state if state is not None else (None, np.zeros(n, bool), np.ones(n))
        y, rec, state = self._solve(X, G, u, start, touch, 1 + (ease - 1) * o["crease_keep"], target, obstacle)
        rec.update({"opened": round(float(u.max()), 3), "state": state})
        return y, rec

    @classmethod
    def part(cls, X, tris, idx, options=None, defect=None):
        """Separate skin that crosses itself in the surface ``X``, moving it as little as possible: the surface is its own reference
        shape, so nothing changes away from the contact. ``defect``: vertices beside crossings of the source mesh, left alone.

        Returns (positions of ``idx``, crossings left)."""
        n = len(idx)
        L = cls(X, tris, idx, np.ones(n), options)
        L.defect = np.zeros(n, bool) if defect is None else np.asarray(defect, bool)[idx]
        y, rec, _ = L._solve(L.P.copy(), np.broadcast_to(np.eye(3), (n, 3, 3)), np.zeros(n), None, np.zeros(n, bool), np.ones(n))
        return y, rec["crossings"]

    def crossings(self, y):
        return mo.intersecting_triangles(y, self.T)[0]

    def split_known(self, pairs):
        """(crossings to answer for, crossings beside skin that already crosses at rest in the source)."""
        if not len(pairs) or not self.defect.any():
            return pairs, pairs[:0]
        k = self.defect[self.T[pairs[:, 0]]].any(1) & self.defect[self.T[pairs[:, 1]]].any(1)
        return pairs[~k], pairs[k]

    def pinched(self, y):
        """Vertices of edges where the skin is bent back on itself within one triangle; real skin always keeps some radius."""
        a = np.abs(self.faces.signed_dihedral(y, self.T))
        E = self.faces.edge[(a > self.o["fold_deg"]) & self.flat]
        return np.unique(E[~(self.pin[E].all(1) | self.defect[E].any(1))])

    def _rings(self, pairs, rings):
        """Vertices within a few edges of the given triangles."""
        return self._around(self.T[pairs.ravel()].ravel(), rings)

    def _around(self, vertices, rings):
        m = np.zeros(len(self.P))
        m[vertices] = 1
        for _ in range(rings):
            m = np.maximum(m, (self.avg @ m > 0.05).astype(float))
        return m > 0

    def _caps(self):
        """Fans that close the open borders of the owned patch, so that inside and outside are well defined."""
        E = np.vstack([self.T[:, [0, 1]], self.T[:, [1, 2]], self.T[:, [2, 0]]])
        key = {(int(a), int(b)) for a, b in E}
        nxt = {}
        for a, b in key:
            if (b, a) not in key:
                nxt[b] = a                                       # walk the border against the triangles' direction
        loops, seen = [], set()
        for v in list(nxt):
            if v in seen:
                continue
            L = [v]
            seen.add(v)
            while nxt.get(L[-1]) is not None and nxt[L[-1]] not in seen:
                L.append(nxt[L[-1]])
                seen.add(L[-1])
            if len(L) > 2:
                loops.append(np.array(L))
        return loops

    def _inside(self, y, idx, eps=2e-4):
        """True for vertices whose outer side lies inside the body: the skin there has passed through other skin."""
        if not hasattr(self, "_loops"):
            self._loops = self._caps()
        V, T = [y], [self.T]
        n = len(y)
        for L in self._loops:
            V.append(y[L].mean(0, keepdims=True))
            T.append(np.column_stack([L, np.roll(L, -1), np.full(len(L), n)]))
            n += 1
        V, T = np.vstack(V), np.vstack(T)
        P = y[idx] + eps * mo.vertex_normals(y, self.T)[idx]
        A, B, C = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
        w = np.empty(len(P))
        for k in range(0, len(P), 48):
            p = P[k:k + 48, None]
            a, b, c = A - p, B - p, C - p
            la, lb, lc = (np.sqrt(np.einsum("ijk,ijk->ij", q, q)) for q in (a, b, c))
            num = np.einsum("ijk,ijk->ij", a, np.cross(b, c))
            den = la * lb * lc + np.einsum("ijk,ijk->ij", a, b) * lc + np.einsum("ijk,ijk->ij", b, c) * la + np.einsum("ijk,ijk->ij", c, a) * lb
            w[k:k + 48] = np.arctan2(num, den).sum(1) / (2 * np.pi)
        return w > 0.5

    def _planes(self, y, near, pairs=None):
        """Half-spaces that separate two walls of skin which have passed through each other.

        Returns (vertices, plane normals, plane offsets): vertex i must keep normal . y >= offset. Two sources:
        vertices whose outer side lies inside the body, and triangles that cut each other edge against edge."""
        from scipy.spatial import cKDTree
        T, half = self.T, 0.5 * self.o["contact_gap_mm"] / 1000
        fn, vn = mo.face_normals(y, T), mo.vertex_normals(y, T)
        V, N, O = [], [], []
        i = np.where(near & ~self.defect)[0]
        if len(i):
            i = i[self._inside(y, i)]
        if len(i):
            k = min(60, len(T))
            dist, c = cKDTree(y[T].mean(1)).query(y[i], k=k, distance_upper_bound=self.o["contact_reach_mm"] / 1000)
            r = np.repeat(np.arange(len(i)), k)
            dist, c = dist.ravel(), c.ravel()
            ok = np.isfinite(dist)
            r, c = r[ok], c[ok]
            ok = (np.sum(fn[c] * vn[i[r]], 1) < 0.1) & ~(T[c] == i[r][:, None]).any(1)
            r, c = r[ok], c[ok]
            q, _ = _closest(y[i[r]], y[T[c, 0]], y[T[c, 1]], y[T[c, 2]])
            d = y[i[r]] - q
            ok = np.sum(d * fn[c], 1) < 0
            r, c, q, d = r[ok], c[ok], q[ok], d[ok]
            o = np.lexsort((np.linalg.norm(d, axis=1), r))
            u, f = np.unique(r[o], return_index=True)
            j = o[f]
            nq = fn[c[j]]
            V.append(i[u])
            N.append(nq)
            O.append(np.sum(0.5 * (y[i[u]] + q[j]) * nq, 1) + half)
        if pairs is not None and len(pairs):
            A, B = pairs[:, 0], pairs[:, 1]
            n = vn[T[A]].mean(1) - vn[T[B]].mean(1)              # A looks along n and B against it
            L = np.linalg.norm(n, axis=1)
            ok = L > 0.25
            A, B, n = A[ok], B[ok], n[ok] / L[ok][:, None]
            m = np.sum(0.5 * (y[T[A]].mean(1) + y[T[B]].mean(1)) * n, 1)
            V += [T[A].ravel(), T[B].ravel()]
            N += [np.repeat(-n, 3, 0), np.repeat(n, 3, 0)]
            O += [np.repeat(half - m, 3), np.repeat(m + half, 3)]
        if not V:
            return np.zeros(0, int), np.zeros((0, 3)), np.zeros(0)
        V, N, O = np.concatenate(V), np.vstack(N), np.concatenate(O)
        o = np.lexsort((np.sum(y[V] * N, 1) - O, V))             # the most violated plane of every vertex counts
        u, f = np.unique(V[o], return_index=True)
        return u, N[o[f]], O[o[f]]

    def _factor(self, kb, km, ks, hold):
        """Scalar system shared by x, y and z. ``ks``: one value per edge."""
        _, sp, _, sl = _scipy()
        A = (self.L.T @ sp.diags(kb) @ self.L + km * self.L + self.Le.T @ sp.diags(ks) @ self.Le + sp.diags(hold)).tocsr()
        f, h = np.where(~self.pin)[0], np.where(self.pin)[0]
        return sl.splu(A[f][:, f].tocsc(), permc_spec="MMD_AT_PLUS_A", options={"SymmetricMode": True}, diag_pivot_thresh=0.0), A[f][:, h], f, h

    def _solve(self, X, G, u, start, touch, ease, target=None, obstacle=None):
        from .lattice import polar
        o, n, a = self.o, len(X), self.area
        lb = (o["bend_mm"] + u * (o["bend_open_mm"] - o["bend_mm"])) / 1000

        def bending(ease):                                       # a smoothed crease also loses the relief it had at rest
            q = np.clip((ease - 1.3) / 0.9, 0, 1)
            kb = np.minimum(lb * ease, np.maximum(lb, o["crease_max_mm"] / 1000)) ** 4 / a
            return kb, self.L.T @ ((kb * (1 - q * q * (3 - 2 * q)))[:, None] * td) + km * mem
        km = (o["membrane_mm"] / 1000) ** 2
        ks0 = (o["limit_mm"] / 1000) ** 2
        ks = np.full(len(self.edges), ks0)
        tau = (o["membrane_mm"] / o["slide_mm"]) ** 2
        R = polar(G)[0]
        td = np.einsum("cij,cj->ci", G, self.delta) * (1 - u)[:, None]
        # membrane wants unstretched edges, turned with the flesh
        K = self.K.tocoo()
        e0 = self.P[K.row] - self.P[K.col]
        Re = np.einsum("cij,cj->ci", 0.5 * (R[K.row] + R[K.col]), e0) * K.data[:, None]
        mem = np.column_stack([np.bincount(K.row, Re[:, k], n) for k in range(3)])
        kb, base = bending(ease)
        E0, E1 = self.edges[:, 0], self.edges[:, 1]
        rest = self.edge_rest
        short = np.clip((np.median(rest) / np.maximum(rest, 1e-9)) ** 2, 1, max(o["limit_short"], 1))
        cen0 = self.P[self.T].mean(1)
        VN = mo.vertex_normals(X, self.T)
        y, foot, nor, at = X.copy(), X.copy(), VN.copy(), None
        if start is not None:                                    # same material spot of the flesh as last time
            t, bary = start
            on = t >= 0
            foot[on] = np.einsum("cj,cjk->ck", bary[on], X[self.T[t[on]]])
            nor[on] = np.einsum("cj,cjk->ck", bary[on], VN[self.T[t[on]]])
            nor /= np.maximum(np.linalg.norm(nor, axis=1), 1e-9)[:, None]
            y = np.where(self.pin[:, None], X, foot)
        kt = a * o["time_weight"] if target is not None else 0 * a
        if target is not None:
            y = np.where(self.pin[:, None], X, target)
            foot, nor, at = self._foot(y, X, VN, VN)
        plane = (np.zeros(0, int), np.zeros((0, 3)), np.zeros(0))
        if touch.any():                                          # skin that touched in the neighbouring pose
            plane = self._planes(y, touch)
        near_solid = np.zeros(n, bool)

        def weights():
            hold = a.copy()
            hold[plane[0]] *= 1 + o["contact_weight"]
            if obstacle is not None:
                d, _, give = obstacle(y)
                near_solid[:] |= d < 1e-4 - give
                hold[near_solid] = a[near_solid] * (1 + o["contact_weight"])
            return hold
        hold = weights()
        lu, Afh, f, h = self._factor(kb, km, ks, hold + kt)
        first, cross, known, rounds, it, total, firm, unfold = None, np.zeros((0, 2), int), (), 0, 0, 0, 0, 0
        clean, undone = None, False

        def eased(spot):                                         # more bending stiffness round a spot, fading out
            m = spot.astype(float)
            for _ in range(3):
                m = 0.5 * m + 0.5 * (self.avg @ m)
            return np.minimum(ease * (1 + (o["crease_gain"] - 1) * m), 5.0)

        def harder():                                            # edges far outside the range get more say
            if o["limit_gain"] <= 0:
                return
            q = np.linalg.norm(y[E0] - y[E1], axis=1) / rest
            v = np.log(np.maximum(np.maximum(q / o["limit"][1], o["limit"][0] / np.maximum(q, 1e-6)), 1)) / np.log(o["limit_far"])
            v = np.clip(v, 0, 1)
            ks[:] = np.maximum(ks, ks0 * (1 + o["limit_gain"] * short * v * v * (3 - 2 * v)))
        gs, fs = [], []
        while True:
            it, total = it + 1, total + 1
            if it % o["foot_every"] == 1 and total > 1:
                foot, nor, at = self._foot(y, X, VN, nor)
            # where every vertex wants to be: on the flesh along the normal, free sideways except for a faint pull home
            p = y - nor * np.sum(nor * (y - foot), 1)[:, None]
            g = X - y
            p += tau * (g - nor * np.sum(nor * g, 1)[:, None])
            i, nq, off = plane
            if len(i):                                           # flesh gives way where skin meets skin
                p[i] = y[i] + nq * np.maximum(off - np.sum(y[i] * nq, 1), 0)[:, None]
            if obstacle is not None:                             # skin lies on the equipment instead of in it
                d, out, give = obstacle(p)
                deep = d < -give
                p = p + out * np.where(deep, -give - d, 0)[:, None]
                if (deep & ~near_solid).any() and it % 4 == 0:
                    hold = weights()
                    lu, Afh, f, h = self._factor(kb, km, ks, hold + kt)
            e = y[E0] - y[E1]
            ln = np.maximum(np.linalg.norm(e, axis=1), 1e-9)
            c = e * (np.clip(ln / rest, *o["limit"]) * rest / ln - 1)[:, None]
            nm = nor[E0] + nor[E1]
            nm /= np.maximum(np.linalg.norm(nm, axis=1), 1e-9)[:, None]
            c -= np.sum(c * nm, 1)[:, None] * nm                 # only sideways: skin slides, it is not pulled off the flesh
            rhs = base + hold[:, None] * p + self.Le.T @ (ks[:, None] * (e + c))
            if target is not None:
                rhs = rhs + kt[:, None] * target
            z = lu.solve(rhs[f] - Afh @ X[h])
            r = z - y[f]
            step = float(np.abs(r).max())
            gs.append(z)
            fs.append(r)
            if len(fs) > 6:
                gs.pop(0)
                fs.pop(0)
            new = z
            if len(fs) > 2:                                      # Anderson acceleration
                dF = np.stack([(fs[k + 1] - fs[k]).ravel() for k in range(len(fs) - 1)], 1)
                dG = np.stack([(gs[k + 1] - gs[k]).ravel() for k in range(len(gs) - 1)], 1)
                H = dF.T @ dF
                th = np.linalg.solve(H + 1e-8 * np.trace(H) * np.eye(len(H)), dF.T @ r.ravel())
                if np.abs(th).max() < 15:
                    q = z - (dG @ th).reshape(-1, 3)
                    m = np.abs(q - z).max()
                    new = z + (q - z) * min(1.0, 0.006 / max(m, 1e-12))
            y = y.copy()
            y[f] = new
            y[h] = X[h]
            if it < (o["iterations"] if rounds == 0 else o["contact_steps"]) and not (step < o["tolerance_mm"] / 1000 and it > 3):
                continue
            cross, known = self.split_known(self.crossings(y))
            if first is None:
                first = len(cross)
            if not len(cross):                                   # a clean skin; from here on the worst edges may pull harder
                clean = (y, known, plane, ease, step)
                if firm < o["limit_rounds"] and o["limit_gain"] > 0:
                    firm, it, gs, fs = firm + 1, 0, [], []
                    harder()
                    lu, Afh, f, h = self._factor(kb, km, ks, hold + kt)
                    continue
                bent = self.pinched(y) if unfold < o["fold_rounds"] else ()
                if len(bent):                                    # clean, but triangles are bent back on each other: round that spot off
                    unfold, firm, it, gs, fs = unfold + 1, min(firm, o["limit_rounds"] - 1), 0, [], []          # and look at the edges once more afterwards
                    ease = eased(self._around(bent, 2))
                    kb, base = bending(ease)
                    harder()
                    lu, Afh, f, h = self._factor(kb, km, ks, hold + kt)
                    continue
                break
            if rounds == o["contact_rounds"]:
                if clean is not None:                            # pulling harder brought back crossings that cannot be parted: undo it
                    y, known, plane, ease, step = clean
                    cross, undone = cross[:0], True
                break
            rounds, it, gs, fs = rounds + 1, 0, [], []
            local = np.linalg.norm(cen0[cross[:, 0]] - cen0[cross[:, 1]], axis=1) < o["crease_mm"] / 1000
            if rounds > o["contact_rounds"] // 2:                # what is left after several rounds is smoothed as well
                local[:] = True
            if local.any():
                ease = eased(self._rings(cross[local], 4))
                kb, base = bending(ease)
            if (~local).any():
                i, nq, off = self._planes(y, self._rings(cross[~local], 3), cross[~local])
                old = ~np.isin(plane[0], i)                      # planes that work stay as they are
                plane = tuple(np.concatenate([k[old], v]) for k, v in zip(plane, (i, nq, off)))
            hold = weights()
            lu, Afh, f, h = self._factor(kb, km, ks, hold + kt)
        foot, nor, at = self._foot(y, X, VN, nor)
        still = np.zeros(n, bool)
        still[plane[0]] = True
        d = y - foot
        return y, {"iterations": total, "last_step_mm": round(step * 1000, 3),
                   "off_flesh_mm": round(float(np.abs(np.sum(d * nor, 1)).max()) * 1000, 2),
                   "slide_mm": round(float(np.linalg.norm(y - X, axis=1).max()) * 1000, 2),
                   "crossings_before_contact": first, "crossings": len(cross), "crossings_at_source_defect": len(known), "touching_vertices": int(still.sum()),
                   "smoothed_vertices": int((ease > 1.2).sum()), "limit_pull_undone": undone, "pinched_vertices": len(self.pinched(y))}, (at, still, ease)

    def _foot(self, y, X, VN, nor):
        """Nearest point of the flesh surface, never jumping to the far wall of a fold; also (triangle, weights)."""
        from scipy.spatial import cKDTree
        T = self.T
        cen = X[T].mean(1)
        cen0 = self.P[T].mean(1)
        k = 14
        _, c = cKDTree(cen).query(y, k=k)
        i = np.repeat(np.arange(len(y)), k)
        c = c.ravel()
        q, bary = _closest(y[i], X[T[c, 0]], X[T[c, 1]], X[T[c, 2]])
        d = np.linalg.norm(q - y[i], axis=1)
        nn = np.einsum("cj,cjk->ck", bary, VN[T[c]])
        nn /= np.maximum(np.linalg.norm(nn, axis=1), 1e-9)[:, None]
        far = np.linalg.norm(cen0[c] - self.P[i], axis=1) > 0.075
        d = d + 1.0 * (np.sum(nn * nor[i], 1) < 0.2) + 1.0 * far
        D = d.reshape(-1, k)
        b = D.argmin(1) + np.arange(len(y)) * k
        ok = D.min(1) < 0.5
        return np.where(ok[:, None], q[b], X), np.where(ok[:, None], nn[b], VN), (np.where(ok, c[b], -1), bary[b])


def _closest(p, a, b, c):
    """Closest point of triangles (a, b, c) to p, row by row, with barycentric weights."""
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = np.sum(ab * ap, 1), np.sum(ac * ap, 1)
    bp = p - b
    d3, d4 = np.sum(ab * bp, 1), np.sum(ac * bp, 1)
    cp = p - c
    d5, d6 = np.sum(ab * cp, 1), np.sum(ac * cp, 1)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    s = np.maximum(va + vb + vc, 1e-30)
    v, w = vb / s, vc / s
    e = lambda x, y: np.clip(x / np.where(np.abs(y) < 1e-30, 1e-30, y), 0, 1)
    # edges and corners
    m = (vc <= 0) & (d1 >= 0) & (d3 <= 0)
    v, w = np.where(m, e(d1, d1 - d3), v), np.where(m, 0, w)
    m = (vb <= 0) & (d2 >= 0) & (d6 <= 0)
    v, w = np.where(m, 0, v), np.where(m, e(d2, d2 - d6), w)
    m = (va <= 0) & (d4 - d3 >= 0) & (d5 - d6 >= 0)
    t = e(d4 - d3, (d4 - d3) + (d5 - d6))
    v, w = np.where(m, 1 - t, v), np.where(m, t, w)
    m = (d1 <= 0) & (d2 <= 0)
    v, w = np.where(m, 0, v), np.where(m, 0, w)
    m = (d3 >= 0) & (d4 <= d3)
    v, w = np.where(m, 1, v), np.where(m, 0, w)
    m = (d6 >= 0) & (d5 <= d6)
    v, w = np.where(m, 0, v), np.where(m, 1, w)
    u = 1 - v - w
    return u[:, None] * a + v[:, None] * b + w[:, None] * c, np.column_stack([u, v, w])


def own_shape(P, X, tris, edges, idx, iterations=30):
    """New positions of the small patch ``idx`` with the fine shape it has at rest (P), carried along by its surroundings.

    The rim of the patch stays where X has it. Every point is turned as its neighbourhood is turned, nothing is stretched on purpose
    (as-rigid-as-possible). Meant for single points of cloth or skin that ended up on the wrong side of their neighbours.
    """
    _, sp, _, spla = _scipy()
    inside, loc = np.zeros(len(P), bool), np.full(len(P), -1)
    inside[idx], loc[idx] = True, np.arange(len(idx))
    rim = np.zeros(len(P), bool)
    rim[edges[inside[edges].sum(1) == 1].ravel()] = True
    f, p, x, m = rim[idx], P[idx], X[idx].copy(), len(idx)
    free, held = np.where(~f)[0], np.where(f)[0]
    if not len(free) or not len(held):
        return x
    T, I, J, K = tris[inside[tris].all(1)], [], [], []
    for k in range(3):
        i, j, o = T[:, k], T[:, (k + 1) % 3], T[:, (k + 2) % 3]
        u, v = P[i] - P[o], P[j] - P[o]
        c = np.clip(np.einsum("ij,ij->i", u, v) / np.maximum(np.linalg.norm(np.cross(u, v), axis=1), 1e-12), 0.05, 5.0) / 2
        I, J, K = I + [loc[i], loc[j]], J + [loc[j], loc[i]], K + [c, c]
    W = sp.coo_matrix((np.concatenate(K), (np.concatenate(I), np.concatenate(J))), shape=(m, m)).tocsr()
    C = W.tocoo()
    i, j, k = C.row, C.col, C.data
    L = (sp.diags(np.asarray(W.sum(1)).ravel() + 1e-9) - W).tocsr()
    solve, side = spla.splu(L[free][:, free].tocsc()), L[free][:, held]
    for _ in range(iterations):
        S = np.zeros((m, 3, 3))
        np.add.at(S, i, k[:, None, None] * (p[i] - p[j])[:, :, None] * (x[i] - x[j])[:, None, :])
        U, _, Vt = np.linalg.svd(S)
        mirrored = np.linalg.det(U) * np.linalg.det(Vt) < 0
        Vt[mirrored, 2] *= -1
        R = np.swapaxes(Vt, 1, 2) @ np.swapaxes(U, 1, 2)
        b = np.zeros((m, 3))
        np.add.at(b, i, (k / 2)[:, None] * np.einsum("nij,nj->ni", R[i] + R[j], p[i] - p[j]))
        x[free] = solve.solve(b[free] - side @ x[held])
    return x
