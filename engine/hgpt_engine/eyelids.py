"""Real upper lids for a head whose eyes are only painted on the skin.

The skin is cut along the painted edge of the upper lid. With the lids open nothing changes: every new point lies on the old
surface, with the old colours, the old light and the old bones. To blink, the skin above the cut slides down in front of the eye,
which stays where it is; the painted lash line travels with the lid and the eye is covered, not squashed.

The steps are general: a finer net inside given triangles (:func:`refine`), a cut along a line (:func:`cut`), and the two places of
the lid, half closed and closed (:func:`lowered`). Where the lid lines of a model run is data of that model, never written here.
"""
from __future__ import annotations

import numpy as np

UP, FRONT = np.array([0.0, 0.0, 1.0]), np.array([0.0, -1.0, 0.0])      # the head stands upright and looks along -y


class Net:
    """A net that grows out of an old one. ``src``, ``share``: every new point as a mixture of (up to three) old ones;
    ``up``, ``C``: the old triangle of every triangle and the shares of its corners in that old triangle."""

    def __init__(self, X, T):
        self.X, self.T, self.n_old = np.asarray(X, float), np.asarray(T, int).copy(), len(X)
        self.T0 = self.T.copy()                                       # the old triangles
        self.mix = {}                                                  # new point -> {old point: share}
        self.up = np.arange(len(T))                                   # the old triangle each triangle lies in
        self.at = np.repeat(self.up[:, None], 3, 1)                   # the same for every corner (they differ only where an edge was turned over)
        self.C = np.tile(np.eye(3), (len(T), 1, 1))

    def _parts(self, v):
        return self.mix.get(v, {v: 1.0})

    def add(self, a, b, t):
        """New points on the edges a-b (arrays), the shares ``t`` of b. Returns their numbers."""
        a, b = np.asarray(a, int), np.asarray(b, int)
        t = np.broadcast_to(np.asarray(t, float), a.shape)
        first = len(self.X)
        for k, (i, j, u) in enumerate(zip(a.tolist(), b.tolist(), t.tolist())):
            q = {}
            for v, s in ((i, 1 - u), (j, u)):
                for o, w in self._parts(v).items():
                    q[o] = q.get(o, 0.0) + s * w
            self.mix[first + k] = {o: w for o, w in q.items() if w > 1e-12}
        self.X = np.vstack([self.X, self.X[a] * (1 - t[:, None]) + self.X[b] * t[:, None]])
        return np.arange(first, first + len(a))

    def copies(self, points):
        """A second point at the place of each of ``points``. Returns their numbers."""
        points, first = np.asarray(points, int), len(self.X)
        for k, v in enumerate(points.tolist()):
            self.mix[first + k] = dict(self._parts(v))
        self.X = np.vstack([self.X, self.X[points]])
        return np.arange(first, first + len(points))

    def split(self, at):
        """``at``: {(low, high): (new point, share of high)}. Triangles on both sides of an edge are split alike, so the net stays closed."""
        if not at:
            return
        e = np.sort(np.stack([self.T[:, [0, 1]], self.T[:, [1, 2]], self.T[:, [2, 0]]], 1), 2)
        N = int(self.T.max()) + 1
        keys = np.array(sorted(a * N + b for a, b in at), dtype=np.int64)
        hit = np.isin(e[:, :, 0].astype(np.int64) * N + e[:, :, 1], keys)
        todo = np.where(hit.any(1))[0]
        T, up, C = [], [], []
        for k in todo:
            if (self.at[k] != self.up[k]).any():
                raise ValueError("divide the triangles first and turn edges over afterwards")
            v, c, mark, where = self.T[k], self.C[k], [None] * 3, [None] * 3
            for i in range(3):
                if hit[k, i]:
                    a, b = int(e[k, i, 0]), int(e[k, i, 1])
                    p, t = at[(a, b)]
                    t = t if v[i] == a else 1 - t                      # share of the corner that follows
                    mark[i], where[i] = p, c[i] * (1 - t) + c[(i + 1) % 3] * t
            m = [i for i in range(3) if mark[i] is not None]
            if len(m) == 1:
                i, j, o = m[0], (m[0] + 1) % 3, (m[0] + 2) % 3
                new = [((v[i], c[i]), (mark[i], where[i]), (v[o], c[o])), ((mark[i], where[i]), (v[j], c[j]), (v[o], c[o]))]
            elif len(m) == 2:
                i = next(q for q in range(3) if mark[q] is None)       # the whole edge a-b; p on b-d, q on d-a
                j, o = (i + 1) % 3, (i + 2) % 3
                A, B, D, P, Q = (v[i], c[i]), (v[j], c[j]), (v[o], c[o]), (mark[j], where[j]), (mark[o], where[o])
                first = np.linalg.norm(self.X[A[0]] - self.X[P[0]]) <= np.linalg.norm(self.X[B[0]] - self.X[Q[0]])
                new = [(P, D, Q)] + ([(A, B, P), (A, P, Q)] if first else [(A, B, Q), (B, P, Q)])
            else:
                V, M = [(v[i], c[i]) for i in range(3)], [(mark[i], where[i]) for i in range(3)]
                new = [(V[0], M[0], M[2]), (M[0], V[1], M[1]), (M[2], M[1], V[2]), (M[0], M[1], M[2])]
            for tri in new:
                T.append([q[0] for q in tri])
                C.append([q[1] for q in tri])
                up.append(self.up[k])
        keep = np.ones(len(self.T), bool)
        keep[todo] = False
        self.T = np.vstack([self.T[keep], np.array(T, int)])
        self.up = np.r_[self.up[keep], np.array(up, int)]
        self.at = np.vstack([self.at[keep], np.repeat(np.array(up, int)[:, None], 3, 1)])
        self.C = np.concatenate([self.C[keep], np.array(C, float)])

    def corners(self, a):
        """Values given at the corners of the old triangles (old triangles, 3, k), at the corners of the triangles of now."""
        return np.einsum("kij,kijl->kil", self.C, np.asarray(a, float)[self.at])

    def whole(self):
        """Triangles that are still the old ones."""
        return (self.C == np.eye(3)).all((1, 2)) & (self.at == self.up[:, None]).all(1)

    def edges(self, points=None):
        """All edges (low, high), or those of the triangles that touch ``points`` (a mask)."""
        T = self.T if points is None else self.T[points[self.T].any(1)]
        e = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1)
        return np.unique(e, axis=0)

    def mixture(self):
        """(points, old points) sparse table: new point = mixture of old ones."""
        from scipy.sparse import coo_matrix
        r, c, w = [np.arange(self.n_old)], [np.arange(self.n_old)], [np.ones(self.n_old)]
        for i, q in self.mix.items():
            r.append(np.full(len(q), i)), c.append(np.fromiter(q.keys(), int)), w.append(np.fromiter(q.values(), float))
        return coo_matrix((np.concatenate(w), (np.concatenate(r), np.concatenate(c))), (len(self.X), self.n_old)).tocsr()


def refine(net: Net, near, size_m, around=None, rounds=8):
    """Halve edges longer than ``size_m`` whose middle lies where ``near(points)`` says so, until there are none. ``around(points)``: where to look at all."""
    for _ in range(rounds):
        e = net.edges(None if around is None else around(net.X))
        long = np.linalg.norm(net.X[e[:, 0]] - net.X[e[:, 1]], axis=1) > size_m
        e = e[long]
        e = e[near((net.X[e[:, 0]] + net.X[e[:, 1]]) / 2)]
        if not len(e):
            return net
        new = net.add(e[:, 0], e[:, 1], 0.5)
        net.split({(a, b): (i, 0.5) for (a, b), i in zip(e.tolist(), new.tolist())})
    return net


def cut(net: Net, height, inside, snap_m, around=None):
    """Cut the net open along ``height == 0`` where ``inside``. Returns the points above the line, the new lid edge included, and the chain of the edge.

    Points nearer to the line than ``snap_m`` count as lying on it. The two ends of the cut stay joined, so the surface has no hole there.
    """
    h = height(net.X)
    h[np.abs(h) < snap_m] = 0.0
    look_at = lambda: None if around is None else around(net.X)
    e = net.edges(look_at())
    a, b = e[:, 0], e[:, 1]
    x = np.where(h[a] * h[b] < 0)[0]
    t = h[a[x]] / (h[a[x]] - h[b[x]])
    P = net.X[a[x]] * (1 - t[:, None]) + net.X[b[x]] * t[:, None]
    ok = inside(P)
    on = np.where((h == 0) & inside(net.X))[0]
    new = net.add(a[x][ok], b[x][ok], t[ok])
    at = {(i, j): (k, u) for i, j, k, u in zip(a[x][ok].tolist(), b[x][ok].tolist(), new.tolist(), t[ok].tolist())}
    net.split(at)
    h = np.r_[h, np.zeros(len(net.X) - len(h))]
    e = net.edges(look_at())
    line = np.zeros(len(net.X), bool)
    line[on] = line[new] = True
    side = lambda tri: h[net.T[tri]].sum(1)
    along = e[line[e].all(1)]
    # an edge belongs to the cut only if the skin on its two sides lies above and below the line
    key = lambda q: q[:, 0].astype(np.int64) * len(net.X) + q[:, 1]
    E = np.sort(np.concatenate([net.T[:, [0, 1]], net.T[:, [1, 2]], net.T[:, [2, 0]]]), 1)
    owner, s = np.tile(np.arange(len(net.T)), 3), np.isin(key(E), key(along))
    above, below = np.zeros(len(along), bool), np.zeros(len(along), bool)
    o = np.searchsorted(key(along), key(E[s]))
    v = side(owner[s])
    np.logical_or.at(above, o, v > 0), np.logical_or.at(below, o, v < 0)
    along = along[above & below]
    deg = np.bincount(along.ravel(), minlength=len(net.X))
    if (deg > 2).any() or not len(along):
        raise ValueError("the lid line does not cut the skin in one clean line")
    ends, inner = np.where(deg == 1)[0], np.where(deg == 2)[0]
    if len(ends) != 2:
        raise ValueError(f"the lid line falls into pieces ({len(ends)} ends)")
    look = np.arange(len(net.X))
    look[inner] = twin = net.copies(inner)
    up = (h[net.T].sum(1) > 0) & np.isin(net.T, inner).any(1)
    net.T[up] = look[net.T[up]]
    return {"edge": twin, "left_behind": inner, "ends": ends}


def smooth_line(points, step_m=5e-5, round_m=8e-4):
    """(x, z) control points -> a function z(x), evened over ``round_m`` with fixed ends."""
    q = np.asarray(points, float)
    q = q[np.argsort(q[:, 0])]
    x = np.arange(q[0, 0], q[-1, 0] + step_m / 2, step_m)
    z = np.interp(x, q[:, 0], q[:, 1])
    k = int(4 * round_m / step_m)
    g = np.exp(-0.5 * (np.arange(-k, k + 1) * step_m / round_m) ** 2)
    line = z[0] + (z[-1] - z[0]) * (x - x[0]) / (x[-1] - x[0])           # what is left is zero at both ends; continued oddly it stays so
    d = z - line
    d = np.r_[-d[k:0:-1], d, -d[-2:-k - 2:-1]]
    z = line + np.convolve(d, g / g.sum(), "valid")
    return lambda v: np.interp(v, x, z)


def smooth01(u):
    u = np.clip(u, 0, 1)
    return u * u * (3 - 2 * u)


def travel(s, lash_m, crease_m, reach_m, at_crease=0.35):
    """How much of the way of the lid edge a point takes that lies ``s`` above it: the lash line goes as one piece, the lid skin unrolls below the crease, the brow stays."""
    a = 1 - (1 - at_crease) * smooth01((s - lash_m) / (crease_m - lash_m))
    b = at_crease * (1 - smooth01((s - crease_m) / (reach_m - crease_m)))
    return np.where(s < crease_m, a, b)


def lowered(X, lid, skin, upper, lower, closure, lash_m, crease_m, reach_m, clear_m=3.5e-4, over_m=3e-4, fade_m=0.004, bulge_m=0.0):
    """Places of the ``lid`` points with the lid lowered by ``closure`` (0 open .. 1 closed).

    ``skin(x, z)`` -> depth (y) of the standing skin there; ``upper``, ``lower`` z(x) of the two lid lines. The lid rests ``clear_m`` in front of
    the eye and ends ``over_m`` below the lower line. ``bulge_m``: how far the closed lid is rounded forward over the eye.
    """
    P = X[lid].copy()
    x, s = P[:, 0], P[:, 2] - upper(P[:, 0])
    way = np.maximum(upper(x) - lower(x), 0)
    way = closure * (way + over_m * smooth01(way / 0.002))
    z = P[:, 2] - way * travel(np.maximum(s, 0), lash_m, crease_m, reach_m)
    above = np.maximum(z - (upper(x) - way), 0)                         # distance from the lowered edge
    front = 1 - smooth01((above - 0.5 * way) / np.maximum(0.5 * way + fade_m, 1e-9))
    there = smooth01(way / 0.0015)                                      # nothing to clear at the two corners
    off = clear_m * front * there
    if bulge_m:
        off = off + bulge_m * closure * smooth01(way / max(way.max(), 1e-9)) * np.sin(np.pi * np.clip(above / np.maximum(way + fade_m, 1e-9), 0, 1))
    moved = way * travel(np.maximum(s, 0), lash_m, crease_m, reach_m) > 1e-9
    y = np.where(moved, skin(x, z) - off, P[:, 1])
    P[:, 1], P[:, 2] = y, z
    return P


def point_normals(X, T):
    N = np.cross(X[T[:, 1]] - X[T[:, 0]], X[T[:, 2]] - X[T[:, 0]])
    out = np.zeros_like(X)
    for k in range(3):
        np.add.at(out, T[:, k], N)
    return out / np.maximum(np.linalg.norm(out, axis=1), 1e-30)[:, None]


def make(X, T, eyes, size_m=1.6e-3, edge_m=8e-4, margin_m=0.004, lash_m=0.0015, crease_m=0.004, reach_m=0.010, snap_m=6e-5, **look):
    """Both lids of one head. ``eyes``: [{"upper": [[x, z], ...], "lower": [[x, z], ...]}, ...] lid lines seen from the front, in metres.

    Returns (net, lids): ``lids["half"]``, ``lids["closed"]`` = shifts (points, 3) from the open place, ``lids["half_turn"]``, ``lids["closed_turn"]`` the same for the
    normals, ``lids["points"]`` the points that move. An eye may have its own ``lash_m`` and ``crease_m`` (a number, or [[x, metres], ...] along the lid) and ``reach_m``.
    """
    from scipy.interpolate import LinearNDInterpolator
    net, done = Net(X, T), []
    facing = np.zeros(len(net.X), bool)
    N = np.cross(net.X[net.T[:, 1]] - net.X[net.T[:, 0]], net.X[net.T[:, 2]] - net.X[net.T[:, 0]])
    facing[net.T[(N @ FRONT) > 0.2 * np.linalg.norm(N, axis=1)]] = True
    deep = None
    for eye in eyes:
        up, low = smooth_line(eye["upper"]), smooth_line(eye["lower"])
        x0, x1 = np.array(eye["upper"])[:, 0].min(), np.array(eye["upper"])[:, 0].max()
        r = eye.get("reach_m", reach_m)
        q = facing & (X[:, 0] > x0) & (X[:, 0] < x1) & (np.abs(X[:, 2] - up(X[:, 0])) < 0.01)
        if q.sum() < 3 or not (X[facing, 0].min() < x0 and X[facing, 0].max() > x1):
            raise ValueError("the lid line is not on the face")
        deep = np.median(X[q, 1])                                       # the face, not the back of the head
        near = lambda P, a=x0, b=x1: (P[:, 0] > a - margin_m) & (P[:, 0] < b + margin_m) & (np.abs(P[:, 1] - deep) < 0.03) & \
            (P[:, 2] > low(np.clip(P[:, 0], a, b)) - margin_m) & (P[:, 2] < up(np.clip(P[:, 0], a, b)) + r + 0.001)
        around = lambda P, a=x0, b=x1, c=eye["upper"][0][1]: (P[:, 0] > a - 0.02) & (P[:, 0] < b + 0.02) & (np.abs(P[:, 1] - deep) < 0.04) & (np.abs(P[:, 2] - c) < 0.05)
        refine(net, near, size_m, around)
        refine(net, lambda P, a=x0, b=x1: near(P) & (np.abs(P[:, 2] - up(np.clip(P[:, 0], a, b))) < 2.5 * edge_m), edge_m, around)
        inside = lambda P, a=x0, b=x1: (P[:, 0] >= a) & (P[:, 0] <= b) & (np.abs(P[:, 1] - deep) < 0.03) & (np.abs(P[:, 2] - up(np.clip(P[:, 0], a, b))) < edge_m)
        face = lambda P, a=x0, b=x1: (P[:, 0] > a - margin_m) & (P[:, 0] < b + margin_m) & (np.abs(P[:, 1] - deep) < 0.03)
        height = lambda P, a=x0, b=x1: np.where(face(P), P[:, 2] - up(np.clip(P[:, 0], a, b)), 1.0)      # goes on evenly beyond the corners
        c = cut(net, height, inside, snap_m, around)
        done.append((eye, up, low, x0, x1, c, near, deep))
    n = len(net.X)
    shift, turn = {"half": np.zeros((n, 3)), "closed": np.zeros((n, 3))}, {"half": np.zeros((n, 3)), "closed": np.zeros((n, 3))}
    open_n = point_normals(net.X, net.T)
    moving, told, mine = np.zeros(n, bool), [], []
    for eye, up, low, x0, x1, c, near, deep in done:
        patch = near(net.X)
        skin = LinearNDInterpolator(net.X[patch][:, [0, 2]], net.X[patch][:, 1])
        h = np.zeros(n)
        i = np.where((net.X[:, 0] > x0) & (net.X[:, 0] < x1) & patch)[0]
        h[i] = net.X[i, 2] - up(net.X[i, 0])
        lid = np.zeros(n, bool)
        lid[i] = h[i] > snap_m
        lid[c["edge"]] = True
        lid[c["left_behind"]] = lid[c["ends"]] = False
        p = np.where(lid)[0]
        along = lambda v: v if np.isscalar(v) else np.interp(net.X[p, 0], *np.array(v, float).T)      # a number, or [[x, metres], ...] along the lid
        g = {k: along(eye.get(k, v)) for k, v in dict(lash_m=lash_m, crease_m=crease_m, reach_m=reach_m).items()}
        for name, closure in (("half", 0.5), ("closed", 1.0)):
            shift[name][p] = lowered(net.X, p, skin, up, low, closure, **g, **look) - net.X[p]
        moving[p] = True
        mine.append(p)
        told.append({"cut_points": len(c["edge"]), "lid_points": len(p), "largest_way_mm": float(np.linalg.norm(shift["closed"][p], axis=1).max() * 1000)})
    for name in shift:
        # the net of the open eye shares the corner points with the lid; the light of the lid is taken from the lid alone
        turn[name] = point_normals(net.X + shift[name], net.T) - open_n
        turn[name][~moving] = 0
    return net, {"half": shift["half"], "closed": shift["closed"], "half_turn": turn["half"], "closed_turn": turn["closed"], "points": np.where(moving)[0],
                 "edges": [d[5]["edge"] for d in done], "left_behind": [d[5]["left_behind"] for d in done], "lid": mine, "report": told}


def weights(closure):
    """Shares of the two shapes (half closed, closed) for a closure 0..1: from open over half closed to closed."""
    c = np.clip(np.asarray(closure, float), 0, 1)
    return np.stack([1 - np.abs(2 * c - 1), np.maximum(2 * c - 1, 0)], -1)
