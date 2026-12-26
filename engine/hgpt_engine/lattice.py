"""Volume lattice and elastic solver for soft tissue (offline authoring; needs scipy).

The body's inside is filled with ~10 mm cubes. Where two parts of the body pass close to each other
without being joined (arm and flank below the armpit) a plain grid would glue them together, so cells
are split into connected pieces and every piece gets its own corner nodes ("virtual nodes"). The arm
can then leave the flank, and only tissue that really is continuous stays continuous.

The solver finds the quasi-static shape for given bone positions by alternating a local step (best
rotation per cell, optional muscle stretch, volume preservation) and a global linear step
(projective dynamics). Nothing in here knows about shoulders; see ``tissue.py`` for the anatomy.
"""
from __future__ import annotations

import numpy as np

from . import meshops as mo

CORNERS = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)])


def _scipy():
    try:
        import scipy.ndimage as nd
        import scipy.sparse as sp
        import scipy.sparse.csgraph as cg
        import scipy.sparse.linalg as sl
    except ImportError as e:                                     # pragma: no cover
        raise ImportError("the offline tissue solver needs scipy (BSD licence); playback does not") from e
    return nd, sp, cg, sl


class Lattice:
    def __init__(self, P, tris, lo, hi, h=0.010, sub=4, keep=None, cuts=()):
        """Fill the part of the closed surface (P, tris) inside the box lo..hi.

        ``cuts``: sheets (points, triangles) along which two parts touch without being joined. No cell reaches across one."""
        nd, sp, cg, _ = _scipy()
        self.h, self.sub = h, sub
        lo, hi = np.asarray(lo, float), np.asarray(hi, float)
        n = np.ceil((hi - lo) / h).astype(int)
        self.lo, self.n = lo, n
        s = h / sub
        inside = mo.voxel_inside(P, tris, lo + s / 2, s, tuple(n * sub))
        if keep is not None:                                     # e.g. leave the thigh out of an arm lattice
            v = np.argwhere(inside)
            inside[tuple(v[~keep(lo + (v + 0.5) * s)].T)] = False
        for V, F in cuts:                                        # neighbours on both sides of a sheet are one voxel apart: the nearer one goes
            V = np.asarray(V, float)
            v = np.argwhere(inside)
            X = lo + (v + 0.5) * s
            near = ((X > V.min(0) - s) & (X < V.max(0) + s)).all(1)
            d = np.abs(mo.SurfaceDistance(V, np.asarray(F), k=12).query(X[near])[0])
            inside[tuple(v[near][d < 0.62 * s].T)] = False
        self.fine = inside
        # one empty plane between coarse cells, so that labelling cannot cross a cell border
        idx = [np.arange(m * sub) + np.arange(m * sub) // sub for m in n]
        big = np.zeros(tuple(m * (sub + 1) for m in n), bool)
        big[np.ix_(*idx)] = inside
        lab, count = nd.label(big)
        lab = lab[np.ix_(*idx)]                                  # fine voxel -> virtual cell (0 = outside)
        self.label = lab
        ijk = np.zeros((count + 1, 3), int)
        nz = np.nonzero(lab)
        ijk[lab[nz]] = np.column_stack(nz) // sub
        self.ijk = ijk[1:]
        self.fill = np.bincount(lab.ravel(), minlength=count + 1)[1:] / sub ** 3
        self.links = []                                          # pairs of face-connected cells
        I, J = [], []
        for ax in range(3):
            a = [slice(None)] * 3
            b = [slice(None)] * 3
            a[ax] = np.arange(sub - 1, n[ax] * sub - 1, sub)
            b[ax] = np.arange(sub, n[ax] * sub, sub)
            A, B = lab[tuple(a)], lab[tuple(b)]
            m = (A > 0) & (B > 0)
            pr = np.unique(np.column_stack([A[m], B[m]]), axis=0) - 1
            self.links.append(pr)
            ca = np.where(CORNERS[:, ax] == 1)[0]
            cb = np.where(CORNERS[:, ax] == 0)[0]                # same order in the other two axes
            I.append((pr[:, :1] * 8 + ca).ravel())
            J.append((pr[:, 1:] * 8 + cb).ravel())
        I, J = np.concatenate(I), np.concatenate(J)
        N = count * 8
        nn, node = cg.connected_components(sp.coo_matrix((np.ones(len(I)), (I, J)), shape=(N, N)), directed=False)
        self.cells = node.reshape(count, 8)
        self.q = np.zeros((nn, 3))
        self.q[self.cells.ravel()] = lo + (np.repeat(self.ijk, 8, 0) + np.tile(CORNERS, (count, 1))) * h
        self.centre = lo + (self.ijk + 0.5) * h
        links = np.vstack(self.links)
        self.adj = sp.csr_matrix((np.ones(2 * len(links)), (np.r_[links[:, 0], links[:, 1]], np.r_[links[:, 1], links[:, 0]])),
                                 shape=(count, count))
        self.G = (CORNERS - 0.5) * 2 / (4 * h) * 1.0             # shape-function gradients at the cell centre (8, 3)

    def __len__(self):
        return len(self.cells)

    def rest_volume_share(self):
        """Share of the flesh's resting volume held by each cell (cut cells at the surface count partly)."""
        return self.fill / self.fill.sum()

    def locate(self, X, inward=None, max_steps=4):
        """Virtual cell that holds each point; surface points are first moved a little inward."""
        X = np.asarray(X, float)
        s = self.h / self.sub
        out = np.full(len(X), -1)
        for step in np.linspace(0.6, max_steps, 8) if inward is not None else [0.0]:
            todo = np.where(out < 0)[0]
            if not len(todo):
                break
            Y = X[todo] + (inward[todo] * step * s if inward is not None else 0)
            k = np.floor((Y - self.lo) / s).astype(int)
            ok = ((k >= 0) & (k < np.array(self.label.shape))).all(1)
            v = np.zeros(len(todo), int)
            v[ok] = self.label[tuple(k[ok].T)]
            out[todo] = v - 1
        todo = np.where(out < 0)[0]
        if len(todo):                                            # thin skin flaps: nearest inside voxel
            nz = np.argwhere(self.label > 0)
            from scipy.spatial import cKDTree
            _, i = cKDTree(self.lo + (nz + 0.5) * s).query(X[todo] + (inward[todo] * s if inward is not None else 0))
            out[todo] = self.label[tuple(nz[i].T)] - 1
        return out

    def agree(self, X, cell, edges, steps=6, rounds=4):
        """Cells of surface points after a vote of their neighbours on the skin.

        Where two walls lie against each other a point can land in the flesh of the wrong wall. Then the way through the tissue to the cells of most of its neighbours is long
        (more than ``steps`` cells); such a point takes over the cell of its nearest neighbour among them. Returns (cells, points changed)."""
        _, sp, _, _ = _scipy()
        cell, edges = np.array(cell), np.asarray(edges, int).reshape(-1, 2)
        A = (self.adj.astype(np.int32) + sp.identity(len(self.cells), dtype=np.int32, format="csr")).tocsr()
        X, moved = np.asarray(X, float), set()
        for _ in range(rounds):
            used, inv = np.unique(cell, return_inverse=True)
            near = sp.identity(len(self.cells), format="csr", dtype=np.int32)[used]
            for _ in range(steps):
                near = (near @ A).tocsr()
                near.data[:] = 1
            linked = np.asarray(near[inv[edges[:, 0]], cell[edges[:, 1]]]).ravel() > 0
            both = np.bincount(edges.ravel(), minlength=len(cell))
            bad = np.bincount(edges[~linked].ravel(), minlength=len(cell))
            lost = np.where(2 * bad > both)[0]
            if not len(lost):
                break
            new = cell.copy()
            for v in lost:
                e = edges[(edges == v).any(1) & ~linked]
                n = np.where(e[:, 0] == v, e[:, 1], e[:, 0])
                n = n[~np.isin(n, lost)]
                if len(n):
                    new[v] = cell[n[np.argmin(np.linalg.norm(X[n] - X[v], axis=1))]]
                    moved.add(int(v))
            if np.array_equal(new, cell):
                break
            cell = new
        return cell, np.array(sorted(moved), int)

    def embed(self, X, cell, radius=1.9, detour=1):
        """Sparse matrix W with x(X) = W @ node_positions: smooth, exact for every affine motion.

        A smooth blend of the affine maps of nearby cells. A neighbour only counts when it is reached
        through connected tissue without a detour, so the arm never pulls on the flank across the gap.
        """
        _, sp, _, _ = _scipy()
        X = np.asarray(X, float)
        r = radius
        reach = int(np.ceil(r + 0.5)) * 2 + detour
        used, inv = np.unique(cell, return_inverse=True)
        # breadth-first rings from every used cell
        A = self.adj.astype(bool)
        ring = sp.identity(len(self.cells), format="csr", dtype=bool)[used]
        seen = ring.copy().astype(np.int8).tolil().tocsr()
        R, C, D = [np.arange(len(used))], [used], [np.zeros(len(used), int)]
        front = ring
        known = ring.astype(np.int32)
        for step in range(1, reach + 1):
            nxt = (front.astype(np.int32) @ A.astype(np.int32)).tocsr()
            nxt.data[:] = 1
            new = nxt - nxt.multiply(known)
            new.eliminate_zeros()
            c = new.tocoo()
            near = (np.abs(self.ijk[c.col] - self.ijk[used[c.row]]).max(1) <= int(np.ceil(r + 0.5)))
            R.append(c.row[near])
            C.append(c.col[near])
            D.append(np.full(near.sum(), step))
            known = known + new
            front = new
        R, C, D = np.concatenate(R), np.concatenate(C), np.concatenate(D)
        extra = D - np.abs(self.ijk[C] - self.ijk[used[R]]).sum(1)
        ok = extra <= detour
        R, C, extra = R[ok], C[ok], extra[ok]
        o = np.argsort(R, kind="stable")
        R, C, extra = R[o], C[o], extra[o]
        start = np.searchsorted(R, np.arange(len(used) + 1))
        cnt = np.diff(start)[inv]
        v = np.repeat(np.arange(len(X)), cnt)
        k = np.arange(len(v)) - np.repeat(np.concatenate([[0], np.cumsum(cnt)[:-1]]), cnt) + np.repeat(start[inv], cnt)
        c = C[k]
        d = np.linalg.norm(X[v] - self.centre[c], axis=1) / (r * self.h)
        w = np.clip(1 - d, 0, None) ** 4 * (4 * d + 1) * np.where(extra[k] > 0, 0.5, 1.0) * np.clip(self.fill[c] * 4, 0.05, 1)
        tot = np.bincount(v, w, len(X))
        bad = tot < 1e-12
        if bad.any():                                            # isolated sliver: its own cell only
            own = c == cell[v]
            w = np.where(bad[v] & own, 1.0, w)
            tot = np.bincount(v, w, len(X))
        w = w / tot[v]
        keep = w > 1e-9
        v, c, w = v[keep], c[keep], w[keep]
        loc = 0.125 + (X[v] - self.centre[c]) @ self.G.T         # (m, 8) weights of the cell's corners
        W = sp.coo_matrix(((w[:, None] * loc).ravel(), (np.repeat(v, 8), self.cells[c].ravel())), shape=(len(X), len(self.q)))
        self.blend = sp.coo_matrix((w, (v, c)), shape=(len(X), len(self.cells))).tocsr()   # points <- cells
        return W.tocsr()

    def embed_point(self, X, cell):
        """Trilinear weights inside the point's own cell (for bone attachments)."""
        _, sp, _, _ = _scipy()
        t = np.clip((np.asarray(X, float) - self.lo) / self.h - self.ijk[cell], -0.5, 1.5)
        w = np.prod(np.where(CORNERS[None] == 1, t[:, None], 1 - t[:, None]), axis=2)
        return sp.csr_matrix((w.ravel(), (np.repeat(np.arange(len(X)), 8), self.cells[cell].ravel())), shape=(len(X), len(self.q)))

    def deformation(self, x):
        """Deformation gradient per cell (C, 3, 3)."""
        return np.einsum("cai,aj->cij", x[self.cells], self.G)


def polar(F):
    """Nearest rotation of each 3x3 (reflections removed) plus the singular values."""
    U, s, Vt = np.linalg.svd(F)
    neg = np.linalg.det(U) * np.linalg.det(Vt) < 0
    U = U.copy()
    U[neg, :, 2] *= -1
    s = s.copy()
    s[neg, 2] *= -1
    return U @ Vt, U, s, Vt


def follow_rotation(R, F, iterations=2):
    """Update rotations R towards the rotational part of F (warm start, no decomposition needed)."""
    for _ in range(iterations):
        w = np.cross(R, F, axis=1).sum(2)
        w = w / (np.abs(np.einsum("cij,cij->c", R, F)) + 1e-9)[:, None]
        a = np.linalg.norm(w, axis=1)
        k = w / np.maximum(a, 1e-12)[:, None]
        s, c = np.sin(a)[:, None, None], np.cos(a)[:, None, None]
        kR = np.cross(k[:, :, None], R, axis=1)
        kkR = np.cross(k[:, :, None], kR, axis=1)
        R = R + s * kR + (1 - c) * kkR
    return R


def cofactor(F):
    a, b, c = F[:, :, 0], F[:, :, 1], F[:, :, 2]
    return np.stack([np.cross(b, c), np.cross(c, a), np.cross(a, b)], 2)


def unit_volume(F, R, target=1.0, iterations=4):
    """Closest matrix to F with determinant ``target``. Cells that are inverted or nearly flat restart from R."""
    det = np.einsum("ci,ci->c", F[:, :, 0], np.cross(F[:, :, 1], F[:, :, 2]))
    flat = det < 0.15 * target
    F0 = np.where(flat[:, None, None], 0.5 * F + 0.5 * R, F)
    G = np.where(flat[:, None, None], R, F0)
    D = G - F0
    for _ in range(iterations):
        g = cofactor(F0 + D)
        C = np.einsum("ci,ci->c", (F0 + D)[:, :, 0], g[:, :, 0]) - target
        lam = (np.einsum("cij,cij->c", g, D) - C) / np.maximum(np.einsum("cij,cij->c", g, g), 1e-9)
        D = np.clip(lam, -3, 3)[:, None, None] * g
    return F0 + D


class ElasticSolver:
    """Quasi-static elastic lattice with prescribed nodes and embedded attachments."""

    def __init__(self, lat: Lattice, shape, volume, fixed, attachments=(), contact=None, k_contact=0.0):
        """``shape``/``volume``: stiffness per cell; ``fixed``: bool per node; ``attachments``: [(W, weight array)], whose targets are given
        to :meth:`solve` as positions or as a function of the attached points' current positions (a cord that only pulls);
        ``contact``: bool per node, held outside obstacles through ``solve(project=...)``."""
        _, sp, _, sl = _scipy()
        self.lat, self.ks, self.kv = lat, np.asarray(shape, float), np.asarray(volume, float)
        nn = len(lat.q)
        moving = ~fixed[lat.cells].all(1)                        # cells of the rigid trunk need no work
        self.act = np.where(moving)[0]
        self.ks, self.kv = self.ks[self.act], self.kv[self.act]
        k = self.ks + self.kv
        L = np.eye(8) - 1 / 8
        C = lat.cells[self.act]
        self.C = C
        i = np.repeat(C, 8, 1).ravel()
        j = np.tile(C, (1, 8)).ravel()
        A = sp.csr_matrix(((k[:, None] * L.ravel()[None]).ravel(), (i, j)), shape=(nn, nn))
        self.att = [(W.tocsr(), np.broadcast_to(np.asarray(w, float), (W.shape[0],)).copy()) for W, w in attachments]
        for W, w in self.att:
            A = A + W.T @ sp.diags(w) @ W
        self.contact, self.kc = contact, k_contact
        if contact is not None and k_contact > 0:
            A = A + sp.diags(np.where(contact, k_contact, 0.0))
        self.prox = 1e-7                                         # keeps loose slivers where they are; no pull anywhere
        A = A + sp.identity(nn) * self.prox
        self.free = np.where(~fixed)[0]
        self.fixed = np.where(fixed)[0]
        A = A.tocsr()
        self.Aff = A[self.free][:, self.free].tocsc()
        self.Afc = A[self.free][:, self.fixed]
        self.lu = sl.splu(self.Aff, permc_spec="MMD_AT_PLUS_A", options={"SymmetricMode": True}, diag_pivot_thresh=0.0)
        self.Q = (CORNERS - 0.5) * lat.h                         # corner offsets from the cell centre
        self.A, self.held = A, {}
        self.own_k = np.asarray(np.bincount(C.ravel(), np.repeat(k, 8), nn)) / 8                # stiffness round every node
        # gather matrix: sum of per-corner cell loads into nodes
        self.gather = sp.csr_matrix((np.ones(C.size), (C.ravel(), np.arange(C.size))), shape=(nn, C.size))

    def _held(self, weight):
        """The system with every node held by ``weight`` times the stiffness around it: (factor, coupling to the fixed nodes, pull per node)."""
        if weight not in self.held:
            _, sp, _, sl = _scipy()
            d = weight * self.own_k
            A = (self.A + sp.diags(d)).tocsr()
            f = self.free
            self.held[weight] = (sl.splu(A[f][:, f].tocsc(), permc_spec="MMD_AT_PLUS_A", options={"SymmetricMode": True}, diag_pivot_thresh=0.0), A[f][:, self.fixed], d)
        return self.held[weight]

    def solve(self, x, x_fixed, targets, stretch=None, project=None, iterations=60, tol=5e-5, volume_target=1.0, history=5, settle=0, watch=None, near=None):
        """``x`` start positions; ``stretch`` optional (C,3,3) rest-space stretch each cell wants (muscles).
        ``near``: (positions, weight): every node is also drawn to a place of its own, as strongly as ``weight`` times the stiffness around it (steadiness over time).

        ``iterations`` fast steps, each combined from the last few (Anderson acceleration). They cover the distance, but a handful of badly squeezed cells
        can keep hopping by a millimetre or two for ever, which would show as flicker from one pose to the next. So up to ``settle`` plain steps
        follow, which do come to rest. (v0.3 had none of these.) ``watch``: bool per node, the nodes whose rest ends the work, for example those that
        carry the skin; gliding layers deep inside may go on creeping without any effect on the surface.
        Returns positions and a small record (iterations, last movement, worst cell).
        """
        lat, Q, G = self.lat, self.Q, self.lat.G
        x = x.copy()
        x[self.fixed] = x_fixed
        base = np.zeros((len(lat.q), 3))
        cords = [(W, w, t) for (W, w), t in zip(self.att, targets) if callable(t)]
        for (W, w), t in zip(self.att, targets):
            if not callable(t):
                base += W.T @ (w[:, None] * t)
        lu, Afc = self.lu, self.Afc
        if near is not None:
            lu, Afc, d = self._held(float(near[1]))
            base += d[:, None] * np.asarray(near[0], float)
        fixed_part = Afc @ x_fixed
        S = None if stretch is None else stretch[self.act]
        Si = None if S is None else np.linalg.inv(S)
        tr = np.array(volume_target, float)
        tr = tr[self.act] if tr.ndim else tr
        ks, kv, C = self.ks[:, None, None], self.kv[:, None, None], self.C
        R = None

        def step(x, R):
            F = np.einsum("cai,aj->cij", x[C], G)
            FS = F if S is None else F @ Si
            R = polar(FS)[0] if R is None else follow_rotation(R, FS)
            V = unit_volume(FS, R, tr)
            E = float(np.sum(ks * (FS - R) ** 2) + np.sum(kv * (FS - V) ** 2))
            g = ks * R + kv * V
            g = g if S is None else g @ S
            b = base + self.gather @ np.einsum("cij,aj->cai", g, Q).reshape(-1, 3) + self.prox * x
            for W, w, t in cords:
                b = b + W.T @ (w[:, None] * t(W @ x))
            if self.contact is not None and self.kc > 0:
                b = b + np.where(self.contact, self.kc, 0.0)[:, None] * project(x)
            return lu.solve(b[self.free] - fixed_part), R, E
        y = x[self.free].copy()
        gs, fs, last = [], [], np.inf
        see = slice(None) if watch is None else np.asarray(watch)[self.free]
        for it in range(iterations + settle):
            x[self.free] = y
            g, R, E = step(x, R)
            f = g - y
            last = float(np.abs(f[see]).max())
            if last < tol:
                y = g
                break
            if it >= iterations:
                y = g
                continue
            gs.append(g)
            fs.append(f)
            if len(fs) > history + 1:
                gs.pop(0)
                fs.pop(0)
            if len(fs) > 2:
                dF = np.stack([(fs[i + 1] - fs[i]).ravel() for i in range(len(fs) - 1)], 1)
                dG = np.stack([(gs[i + 1] - gs[i]).ravel() for i in range(len(gs) - 1)], 1)
                H = dF.T @ dF
                th = np.linalg.solve(H + 1e-8 * np.trace(H) * np.eye(len(H)), dF.T @ f.ravel())
                if np.abs(th).max() < 20:
                    y = g - (dG @ th).reshape(-1, 3)
                    cap = 0.012                                  # never jump further than about one cell
                    m = np.abs(y - g).max()
                    y = g + (y - g) * min(1.0, cap / max(m, 1e-12))
                    continue
            y = g
        x[self.free] = y
        J = np.linalg.det(np.einsum("cai,aj->cij", x[C], G))
        return x, {"iterations": it + 1, "last_step_mm": round(last * 1000, 4), "min_volume_ratio": round(float(J.min()), 3),
                   "inverted_cells": int((J <= 0).sum()), "energy": round(E, 5)}
