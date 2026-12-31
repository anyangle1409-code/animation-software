"""Thin elastic skin that slides over the solved flesh (offline authoring; needs scipy).

The volume solver gives the shape of the flesh. Real skin is not glued to it: it slides sideways, so
that stretch spreads out instead of concentrating in one strip, and it resists sharp creases. This
module finds the skin that

* stays on the flesh in the direction of the normal (stiff) and may slide along it (very soft),
* keeps the relief of the resting model, carried along by the smooth part of the deformation, and
* forgets a fold of the resting pose once the fold has opened: where two skin walls that faced each
  other at rest (the front of the armpit) have moved apart, the old crease no longer has a cause;
* loses relief that no longer has a cause: over a muscle that is pulled long and flat (``relief``), and
  where the skin has slid away from the spot whose shape it showed.

At rest the solution is the resting surface itself, exactly.
"""
from __future__ import annotations

import numpy as np

from . import meshops as mo
from .lattice import _scipy

DEFAULTS = {
    "bend_mm": 4.5, "bend_open_mm": 17.0,      # length below which NEW creases are ironed out (the relief of the standing model is the reference); the larger value applies to opened folds
    "relief_slide_mm": 0.0, "relief_looks": 5,         # skin that has slid this far shows 1/e of the relief it had (0 = the relief travels with the skin however far it
                                                       # slides); looked up this many times, then kept, so that the search settles
    "crease_reach_m": (0.010, 0.034),          # beside the edge of the hidden fold the old crease is released together with the fold: fully within the first, not at all beyond the second distance
    "crease_line_m": 0.0, "crease_gap_m": 0.012, "crease_line_reach_m": (0.008, 0.026),    # the furrow that runs on from the end of the fold: radius below which skin counts as creased (0 = not followed,
                                               # as in v0.3), widest gap in the line, and how far beside it the crease is released
    "crease_line_bend_mm": 0.0,                # the same as ``bend_open_mm`` for the strip beside that furrow (0 = no value of its own): its folded lips carry nothing, so once it has opened
                                               # they lie flat; without this they stay as a strand between two hollows. The hidden fold itself, from which the hollow opens, keeps its shape
    "crease_line_wide_mm": 0.0,                # takes the place of ``crease_line_bend_mm`` once the hidden fold stands wide open, as ``bend_wide_mm`` does for the rest (0 = the same value throughout)
    "bend_wide_mm": 0.0,                       # takes the place of ``bend_open_mm`` once the hidden fold stands wide open (0 = the same value throughout): just opened, its skin is slack and
    "fold_wide_m": (0.09, 0.14),               # lies round over what is under it; pulled wide by the raised arm it is taut and sinks into the hollow between the two armpit folds.
                                               # Distance of the two walls at which this begins and at which it is complete
    "crease_line_lips_m": (0.008, 0.022),      # how far those lips reach: fully within the first, not at all beyond the second distance
    "bend_back_mm": 0.0,                       # the same as ``bend_open_mm`` for the back end of the opened fold (0 = one value from front to back). In front the skin sinks in behind the
    "bend_back_wide_mm": 0.0,                  # takes the place of ``bend_back_mm`` once the hidden fold stands wide open (0 = ``bend_wide_mm``, as for the rest): too small a value leaves a pit at that corner
    "fold_back_at": (0.45, 0.85),              # chest, at the back it turns round a broad corner under the shoulder blade. Where along the fold, 0 = its front and 1 = its back end, this begins and is complete
    "bend_front_mm": 0.0, "front_reach_m": (0.006, 0.035), "fold_front_at": 0.12,         # the same round the front end, where chest and arm meet: pressed shut while standing, that end
                                               # would stay as a small sharp point. How firm (0 = nothing of its own), how far it reaches, which share of the fold counts as its front end
    "fine_back_mm": 0.0, "fine_reach_m": (0.10, 0.16),        # kinks of the standing skin behind the shoulder, narrower than about six times this, stay behind when the fold opens; broader
                                               # shapes, the muscles, keep theirs (0 = every kink is carried along). How far from the back end of the fold: fully within the first distance
    "spots_keep": 0.0,                         # small groups of close points where the fold has opened: 0 = spread evenly and flat inside the skin around them, 1 = left as solved:
                                               # skin that bends evenly there needs nothing more, and a flat patch in round skin shows as a jagged mark
    "slip_limit": (0.0, 0.0),                  # last step: single points beside an edge outside this stretch range slip along the finished skin until it is inside (0, 0 = off). The
                                               # surface keeps its shape: such a point is mostly the tip of a kink of the standing model, or one of two points that almost coincide
    "slip_rounds": 60,
    "bend_flat_mm": 0.0,                       # the same as ``bend_mm`` for skin that has lost its standing relief for another reason than the opened fold: over a stretched muscle, in the crook of a
                                               # bent joint. 0 = it takes ``bend_open_mm``, so that a value meant for the armpit also changes the elbow (as up to v10)
    "back_reach_m": (0.0, 0.0),                # the skin round the back end of the opened fold turns the corner with it: ``bend_back_mm`` holds fully within the first and fades out to the second
                                               # distance (0, 0 = only the strip of ``crease_reach_m``). This skin keeps its standing relief; without it a narrow firm strip ends in a kink
    "relief_squeeze": (0.0, 0.0),              # skin pushed together to the first share of its width has lost its standing relief, at the second it still has all of it (0, 0 = always kept)
    "membrane_mm": 4.0, "slide_mm": 95.0,      # distance over which stretch evens out
    "fold_reach_m": 0.034, "fold_open_m": (0.010, 0.045),
    "fold_floor_m": 0.0,                       # the floor of a furrow opens with its walls where they are this near (0 = every point is judged by the wall opposite to it alone)
    "smooth_field": 8, "iterations": 60, "tolerance_mm": 0.05, "foot_every": 4,
    "limit": (0.62, 1.55), "limit_mm": 12.0,   # stretch range the skin tries to keep by sliding along the flesh
    "spare_share": 0.0,        # where that harder pull brings back crossings it is given up. More than 0: first only this share of it is used there. Giving it up at once lets the
                               # skin of one pose fold up in the crook of the elbow, and its neighbours in time follow it
    "limit_gain": 40.0, "limit_far": 2.2, "limit_rounds": 4,       # an edge that is ``limit_far`` times outside that range pulls (1 + gain) times harder
    "limit_short": 25.0,       # and up to this many times more if it is shorter than usual: a shift nobody sees stretches a very short edge many times
    "squeeze_gain": 0.0,       # the same as ``limit_gain`` for edges that are too short (0 = one value for both): skin that is squeezed together, as in the crook of the elbow,
                               # spreads it along the arm; pulling as hard on stretched skin only moves the stretch to its neighbours
    "area_limit": (0.0, 0.0),  # stretch range of whole triangles, in every direction of the surface (0, 0 = only edges are looked at, as before). Three edges can all be of a good
                               # length while the triangle between them has fallen flat: skin squeezed to nothing that no edge shows. Works best with ``settle_rounds``: the last
                               # pass finds these pulls anew
    "area_gain": 100.0,        # as ``limit_gain``, for triangles outside that range
    "contact_rounds": 12, "contact_steps": 10, "contact_weight": 25.0, "contact_gap_mm": 0.25, "contact_reach_mm": 16.0,
    "time_passes": 2, "time_sigma": 1.5, "time_weight": 1.5,            # steadiness over a run of poses (sigma in poses)
    "time_sideways": 0.0,      # 1 = the neighbouring poses steady only where the skin has slid to; how deep it lies there follows from the flesh of its own pose (0 = both, as in v0.3)
    "settle_sigma": 0.0,       # the rounds below switch a correction on in one pose and not in the next: a last pass applies all of them, coming and going over about this many
                               # frames, and decides nothing anew (0 = no such pass, as in v0.3)
    "settle_rounds": 0,        # 0 = that last pass applies the harder pulls the poses had found from its first step on. That holds skin where it happens to be before it has come
                               # to rest, and in the crook of a bent joint it slips together again. Otherwise the pass finds them anew in so many rounds: how hard an edge pulls
                               # grows evenly with how far out it is, so nothing is switched on or off; only the smoothed spots, which are, are taken as given
    "untangle": 0,             # 1: poses that still cross themselves are solved again from a clean neighbour (:meth:`SkinLayer.untangle`)
    "untangle_steps": (1,),       # more numbers: tried again with the fold closing in so many small steps
    "even_sigma": 0.0,         # and at the very end the slide of the skin over the flesh is evened out over about this many frames (0 = not)
    "crease_mm": 10.0, "crease_gain": 1.35, "crease_keep": 0.75, "crease_max_mm": 16.0,     # a crossing within one small crease is smoothed instead
    "fold_deg": 50.0, "fold_rest_deg": 40.0, "fold_rounds": 12,       # an edge bent further than this (and not so at rest) is a pinched triangle, not a fold: rounded off
    "close": 0.27,             # points nearer to each other than this part of the usual spacing are one spot of skin and move as one
    "defect_rings": 4,         # skin this near to a crossing of the RESTING surface is not pushed apart (a source defect no pose can cure); it is reported
}
SHOULDER = {"bend_mm": 14.0, "bend_open_mm": 20.0, "crease_line_m": 0.050, "crease_line_reach_m": (0.020, 0.050), "relief_squeeze": (0.55, 0.9), "relief_slide_mm": 25.0, "fold_floor_m": 0.024, "settle_sigma": 2.0, "time_sideways": 1.0, "time_weight": 0.5, "even_sigma": 1.2, "untangle": 1}      # skin over the shoulder and armpit, which slides by centimetres over thick soft flesh (v0.3 used the defaults there)


class SkinLayer:
    crease = pairs = across = furrow = back = round = tip = fine = None

    def __init__(self, P, tris, idx, w, options=None, fold=None):
        """``fold``: the hidden fold between arm and trunk of an adapted model (``hidden_fold.load_fold``), or None."""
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
        self.sheet = self._sheet() if o["area_limit"][1] else None
        self._folds()
        self.faces = mo.EdgeFaces(T)
        self.flat = np.abs(self.faces.signed_dihedral(P, T)) < o["fold_rest_deg"]
        self.rest_pairs = mo.intersecting_triangles(P, T)[0]
        self.defect = self._rings(self.rest_pairs, o["defect_rings"]) if len(self.rest_pairs) else np.zeros(n, bool)
        self.spots = self._spots()
        if fold is not None:
            self._hidden_fold(fold, loc)

    def _sheet(self):
        """(operator, area per triangle): the operator gives the 3x2 deformation of every triangle, one row for each of the two directions of its resting plane."""
        _, sp, _, _ = _scipy()
        D, A, _ = mo._plane_frames(self.P, self.T)
        ok = A > mo.DEGENERATE_AREA_M2
        D = np.where(ok[:, None, None], D, np.eye(2))
        I = np.linalg.inv(D) * ok[:, None, None]                 # F = [b - a, c - a] I
        m = len(self.T)
        C = np.stack([-(I[:, 0] + I[:, 1]), I[:, 0], I[:, 1]], 1)                       # (m, corner, direction)
        row = np.concatenate([np.repeat(np.arange(m), 3), np.repeat(np.arange(m), 3) + m])
        return sp.csr_matrix((np.concatenate([C[:, :, 0].ravel(), C[:, :, 1].ravel()]), (row, np.tile(self.T.ravel(), 2))), shape=(2 * m, len(self.P))), np.where(ok, A, 0.0)

    def _hidden_fold(self, fold, loc):
        """Skin that belongs to the hidden fold and to the crease along its edge: their resting bends vanish when the fold opens."""
        a, b = (loc[np.asarray(fold[k])[:int(fold["rim"])]] for k in ("arm", "trunk"))
        ok = (a >= 0) & (b >= 0)
        self.pairs = a[ok], b[ok]
        lo, hi = self.o["crease_reach_m"]
        d = surface_distance(self.P, self.edges, np.unique(np.concatenate(self.pairs)), 2 * hi)
        t = np.clip((hi - d) / (hi - lo), 0, 1)
        rim = np.unique(np.concatenate(self.pairs))

        def zone(ends, reach):                                   # 1 near these points of the rim, fading out along the skin
            far = surface_distance(self.P, self.edges, ends, 2 * reach[1])
            q = np.clip((reach[1] - far) / (reach[1] - reach[0]), 0, 1)
            return q * q * (3 - 2 * q)
        lo, hi = np.percentile(self.P[np.concatenate(self.pairs), 1], (2, 98))                # models face -y
        if self.o["bend_front_mm"]:
            self.tip = zone(rim[self.P[rim, 1] < lo + self.o["fold_front_at"] * (hi - lo)], self.o["front_reach_m"])
        if self.o["bend_back_mm"]:
            a, b = self.o["fold_back_at"]
            s = np.clip(((self.P[:, 1] - lo) / max(hi - lo, 1e-6) - a) / (b - a), 0, 1)
            self.back = s * s * (3 - 2 * s)
            if self.o["back_reach_m"][1]:
                self.round = zone(rim[self.back[rim] > 0.5], self.o["back_reach_m"])
        if self.o["fine_back_mm"]:
            from scipy.sparse.linalg import spsolve
            _, sp, _, _ = _scipy()
            s = (self.o["fine_back_mm"] / 1000) ** 4
            soft = spsolve((sp.diags(self.area) + s * self.L.T @ sp.diags(1 / self.area) @ self.L).tocsc(), self.area[:, None] * self.P)
            a, b = self.o["fold_back_at"]
            ends = rim[self.P[rim, 1] > lo + 0.5 * (a + b) * (hi - lo)]
            self.fine = zone(ends, self.o["fine_reach_m"])[:, None] * (self.L @ soft - self.delta)
        walls = loc[np.unique(np.concatenate([fold["arm"], fold["trunk"]]))]
        t[walls[walls >= 0]] = 1
        slit = t
        if self.o["crease_line_m"]:
            line = self._crease_line(t > 0.5)
            if line.any():
                a, b = self.o["crease_line_reach_m"]
                far = surface_distance(self.P, self.edges, np.where(line)[0], 2 * b)
                t = np.maximum(t, np.clip((b - far) / (b - a), 0, 1))
                a, b = self.o["crease_line_lips_m"]
                beside = np.clip((b - far) / (b - a), 0, 1) * (1 - slit)
                self.furrow = beside * beside * (3 - 2 * beside)
        self.crease = t * t * (3 - 2 * t)

    def _crease_line(self, start):
        """The sharp furrow in which the edge of the fold runs out over the back and the front of the shoulder: skin bent inwards more tightly than ``crease_line_m``
        (radius), followed from the fold (``start``) over gaps of at most ``crease_gap_m``. It is pressed in by the hanging arm like the fold itself; furrows that do not
        begin at the fold belong to the muscles and keep their shape."""
        from scipy.spatial import cKDTree
        k = self.avg @ (np.sum(self.delta * self.N0, 1) / self.area / 2)                # mean curvature, + = bulging
        sharp = np.where((k < -1 / self.o["crease_line_m"]) & ~self.pin)[0]
        on = np.zeros(len(self.P), bool)
        front = np.where(start)[0]
        while len(front) and len(sharp):
            d = cKDTree(self.P[front]).query(self.P[sharp], distance_upper_bound=self.o["crease_gap_m"])[0]
            front, sharp = sharp[np.isfinite(d)], sharp[~np.isfinite(d)]
            on[front] = True
        return on

    def fold_opening(self, X):
        """0 = the hidden fold is closed as in the standing model, 1 = it is open."""
        if self.pairs is None or not len(self.pairs[0]):
            return 0.0
        d = np.linalg.norm(X[self.pairs[0]] - X[self.pairs[1]], axis=1)
        lo, hi = self.o["fold_open_m"]
        t = float(np.clip((np.percentile(d, 75) - lo) / (hi - lo), 0, 1))
        return t * t * (3 - 2 * t)

    def fold_width(self, X):
        """Distance between the two walls of the hidden fold (m), 0 without a fold."""
        return float(np.percentile(np.linalg.norm(X[self.pairs[0]] - X[self.pairs[1]], axis=1), 75)) if self.pairs is not None and len(self.pairs[0]) else 0.0

    def _by_width(self, X, slack, wide):
        """``slack`` while the hidden fold has only just opened, ``wide`` once it is pulled wide (0 = no value of its own)."""
        if not wide:
            return slack
        lo, hi = self.o["fold_wide_m"]
        t = float(np.clip((self.fold_width(X) - lo) / (hi - lo), 0, 1))
        return slack + t * t * (3 - 2 * t) * (wide - slack)

    def open_bend(self, X):
        """``bend_open_mm`` of this pose."""
        return self._by_width(X, self.o["bend_open_mm"], self.o["bend_wide_mm"])

    def line_bend(self, X):
        """``crease_line_bend_mm`` of this pose."""
        return self._by_width(X, self.o["crease_line_bend_mm"], self.o["crease_line_wide_mm"])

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
        self.floor = None
        if self.o["fold_floor_m"] and len(self.fold_i):
            q = t.query_pairs(self.o["fold_floor_m"], output_type="ndarray")
            k = np.arange(len(self.P))
            i, j = np.r_[k, q[:, 0], q[:, 1]], np.r_[k, q[:, 1], q[:, 0]]
            m = np.argsort(i, kind="stable")
            self.floor = j[m], np.r_[0, np.cumsum(np.bincount(i, minlength=len(k)))[:-1]]

    def _across(self):
        """For every point the direction within the resting skin in which it is bent most: across a line between two muscles, not along it."""
        N, (a, b) = self.N0, self.edges.T
        a, b = np.r_[a, b], np.r_[b, a]
        d = self.P[b] - self.P[a]
        t = d - np.sum(d * N[a], 1)[:, None] * N[a]
        L = np.maximum(np.linalg.norm(t, axis=1), 1e-9)
        t /= L[:, None]
        k = np.sum((N[b] - N[a]) * t, 1) / L                                    # bend along this edge, 1/m
        S = np.zeros((len(N), 3, 3))
        np.add.at(S, a, (k * L)[:, None, None] * t[:, :, None] * t[:, None, :])
        S /= np.maximum(np.bincount(a, L, len(N)), 1e-12)[:, None, None]
        m = np.einsum("cij,cjk->cik", S, S)                                     # inwards and outwards count alike; neighbours are asked too
        for _ in range(2):
            m = 0.5 * m + 0.5 * (self.avg @ m.reshape(len(N), 9)).reshape(-1, 3, 3)
        e = np.linalg.eigh(m)[1][:, :, 2]
        e -= np.sum(e * N, 1)[:, None] * N
        return e / np.maximum(np.linalg.norm(e, axis=1), 1e-9)[:, None]

    def squeezed(self, G):
        """1 = keeps the standing relief, towards 0 = flat: skin that is pushed together ACROSS its lines. A shallow line between two muscles pushed to half its width
        at full depth would stand up as a cut; the flesh beside it fills it instead. A muscle that shortens along its lines keeps them."""
        if self.across is None:
            self.across = self._across()
        lo, hi = self.o["relief_squeeze"]
        t = np.clip((np.linalg.norm(np.einsum("cij,cj->ci", G, self.across), axis=1) - lo) / (hi - lo), 0, 1)
        return t * t * (3 - 2 * t)

    def _floor_follows(self, u):
        """The points at the bottom of a furrow lie close together also when its walls have opened wide; seen for themselves they would keep the standing
        crease for ever. Whatever lies between opened walls opens with them; skin outside the furrow keeps its own value."""
        if self.floor is None:
            return u
        j, first = self.floor
        return np.maximum(u, np.minimum.reduceat(np.maximum.reduceat(u[j], first)[j], first))

    def opened(self, X):
        """0 = as at rest, 1 = the fold this vertex belonged to has opened."""
        u = np.zeros(len(X))
        if len(self.fold_i):
            d = np.linalg.norm(X[self.fold_i] - X[self.fold_j], axis=1) - self.fold_d
            lo, hi = self.o["fold_open_m"]
            t = np.clip((d - lo) / (hi - lo), 0, 1)
            u[self.fold_i] = t * t * (3 - 2 * t)
            u = self._floor_follows(u)
            for _ in range(3):                                   # soft edge towards the neighbours
                u = np.maximum(u * 0.98, self.avg @ u)
        if self.crease is not None:                              # the ends of the slit never part far: they follow the fold as a whole
            u = np.maximum(u, self.crease * self.fold_opening(X))
        return u

    def relax_sequence(self, Xs, Fs, reliefs=None, index=None, loop=True, turns=None, begin=None):
        """Skin for a run of neighbouring poses: solved one after the other, then once more close to its own
        path smoothed over time, so that the skin never picks a different slide from one pose to the next.
        ``index``: the pose every frame of the exercise shows (:mod:`timeline`); without it the poses follow each other as given and the ends are held.
        ``turns``: how the limb has turned at every point, per pose ((n, 3, 3) each); the slide is compared between poses as seen from there. Best taken from the
        bones that carry the skin: without it the turn is read off the flesh, and where flesh is squeezed flat that turn can flip over from one pose to the next.
        ``begin``: the skins of an earlier run; only what follows the solving is done again: tangled poses, evening over time."""
        from .timeline import held, weights
        o = self.o
        reliefs = [None] * len(Xs) if reliefs is None else reliefs
        again = len(Xs) >= 3 and o["time_passes"] > 0
        if begin is None:
            Y, rec = self._in_order(Xs, Fs, reliefs, again)
            E = [r.pop("_ease") for r in rec]
        else:
            Y, rec = [np.array(y, float) for y in begin], []
            rec = [{"crossings": len(self.split_known(self.crossings(y))[0]), "begun_from": "earlier run"} for y in Y]
        if not again:
            return self._carried(Y, rec)
        R = [self.turn(F) for F in Fs] if turns is None else [np.asarray(q, float) for q in turns]
        if index is None:
            i = np.clip(np.arange(len(Xs))[:, None] + np.arange(-6, 7)[None], 0, len(Xs) - 1)      # the end poses are held
            Wt, k = np.zeros((len(Xs),) * 2), np.exp(-0.5 * (np.arange(-6, 7) / o["time_sigma"]) ** 2)
            np.add.at(Wt, (np.repeat(np.arange(len(Xs)), 13), i.ravel()), np.tile(k / k.sum(), len(Xs)))
        else:
            Wt = weights(index, len(Xs), o["time_sigma"], loop)
        if begin is None:
            Q, S = [np.ones(len(self.edges))] * len(Xs), [np.zeros(len(self.P), bool)] * len(Xs)
            last = o["time_passes"] if o["settle_sigma"] else -1
            for turn in range(o["time_passes"] + (last > 0)):
                slide = np.stack([np.einsum("cji,cj->ci", Rk, y - X) for Rk, y, X in zip(R, Y, Xs)])
                slide = np.tensordot(Wt, slide, axes=(1, 0))
                if turn == last:                                     # nothing is decided any more: what the poses needed comes and goes over time
                    We = weights(np.arange(len(Xs)) if index is None else index, len(Xs), o["settle_sigma"], loop and index is not None)
                    ease, pull = 1 + held(np.stack(E) - 1, We), np.exp(held(np.log(np.stack(Q)), We))
                else:
                    ease, pull = Wt @ np.stack(E), None              # spots that had to be smoothed stay so in the neighbouring poses
                Y, new, E, Q, S, touch = [], [], [], [], [], S
                for f, (X, F) in enumerate(zip(Xs, Fs)):
                    y, r = self.relax(X, F, (None, touch[f] if turn == last else np.zeros(len(X), bool), ease[f]), X + np.einsum("cij,cj->ci", R[f], slide[f]),
                                      fixed=None if pull is None else pull[f], **({} if reliefs[f] is None else {"relief": reliefs[f]}))
                    state = r.pop("state")
                    E.append(np.ones(len(X)) if state is None else state[2])
                    Q.append(np.ones(len(self.edges)) if state is None else state[3])
                    S.append(np.zeros(len(X), bool) if state is None else state[1])
                    Y.append(y)
                    new.append({**r, "crossings_first_pass": rec[f].get("crossings_first_pass", rec[f]["crossings"])})
                rec = new
        if o["untangle"]:
            Y, rec = self.untangle(Xs, Fs, R, Y, rec, reliefs)
        if o["even_sigma"]:
            Y, rec = self.even_out(Xs, R, Y, rec, weights(np.arange(len(Xs)) if index is None else index, len(Xs), o["even_sigma"], loop and index is not None))
        return self._carried(Y, rec)

    def _in_order(self, Xs, Fs, reliefs, again):
        """Every pose solved once, each starting from the one before."""
        o, state, Y, rec = self.o, None, [], []
        if again:                                                # rounding off sharp edges is left to the later passes, which start afresh anyway
            self.o = {**o, "fold_rounds": 0}
        for X, F, q in zip(Xs, Fs, reliefs):
            y, r = self.relax(X, F, state, **({} if q is None else {"relief": q}))
            state = r.pop("state")
            Y.append(y)
            rec.append(r)
            r["_ease"] = np.ones(len(X)) if state is None else state[2]
        self.o = o
        return Y, rec

    def turn(self, F):
        """The rotation in a field of 3x3 matrices (one per point), smoothed along the skin."""
        from .lattice import polar
        return polar(self._smooth(F))[0]

    def joined(self, y, base, w):
        """Skin ``y`` that does not cross itself where it hands over to the rig's own skin ``base`` with the weights ``w``: (y, crossings before, crossings left).

        The two surfaces differ by up to centimetres beside a deeply bent joint, so their mixture can cross itself although neither of them does."""
        mix = lambda q: (1 - w)[:, None] * base + w[:, None] * q
        J = mix(y)
        n0 = len(self.split_known(self.crossings(J))[0])
        if not n0:
            return y, 0, 0
        Z, _ = SkinLayer.part(J, self.T, np.arange(len(J)), {**self.o, "relief_slide_mm": 0.0, "limit_gain": 0.0, "fold_rounds": 0}, self.defect)
        m = (w > 0.2) & ~self.pin
        new = y + np.where(m[:, None], (Z - J) / np.maximum(w, 0.2)[:, None], 0.0)
        n1 = len(self.split_known(self.crossings(mix(new)))[0])
        return (new, n0, n1) if n1 < n0 else (y, n0, n0)

    def untangle(self, Xs, Fs, R, Ys, rec, reliefs):
        """Poses whose skin still crosses itself, solved again from the slide of a neighbouring pose that is clean, one after the other outwards from there.

        A closed fold that begins tangled can stay so although a tidy way of lying exists: contact only pushes the walls apart, it does not find out which of
        two folded layers belongs on top. Coming from the open pose, the fold closes as it does in the body. A pose only changes when crossings get fewer."""
        Y, new = list(Ys), [dict(r) for r in rec]
        left = [len(self.split_known(self.crossings(y))[0]) for y in Y]
        todo = [i for i in range(len(Y)) if left[i]]
        clean = [not n for n in left]
        while True:
            step = [(i, j) for i in todo for j in (i + 1, i - 1) if 0 <= j < len(Y) and clean[j]]
            if not step:
                break
            i, j = step[0]
            todo.remove(i)
            new[i]["tangled_before"], n = left[i], len(self.P)
            see = lambda Rk, y, X: np.einsum("cji,cj->ci", Rk, y - X)
            for steps in self.o["untangle_steps"]:               # in one go; if that tangles again the fold closes bit by bit, each bit from the one before
                y, X0, R0 = Y[j], Xs[j], R[j]
                for u in np.arange(1, steps + 1) / steps:
                    X, F, Ru = ((1 - u) * q[j] + u * q[i] if u < 1 else q[i] for q in (Xs, Fs, R))
                    aim = X + np.einsum("cij,cj->ci", Ru, see(R0, y, X0))
                    y, r = self.relax(X, F, (None, np.zeros(n, bool), np.ones(n)), aim, **({} if reliefs[i] is None else {"relief": reliefs[i]}))
                    X0, R0 = X, Ru
                r.pop("state")
                if r["crossings"] < left[i]:
                    Y[i], left[i], clean[i] = y, r["crossings"], not r["crossings"]
                    new[i].update(r, in_steps=steps)
                if clean[i]:
                    break
        return Y, new

    def even_out(self, Xs, R, Ys, rec, W):
        """The slide of the skin over the flesh evened out over time (``W``: weights between the poses, :func:`timeline.weights`), as seen from the turning limb ``R``.

        Every pose has found its own balance between sliding, bending and touching. Where two balances are nearly equal it changes over from one to the other
        within a single frame although the flesh beneath moves evenly; damped tissue cannot do that. Where the average of two skins crosses itself, the
        pose keeps its own skin there, and its surroundings lead over to it."""
        slide = np.tensordot(W, np.stack([np.einsum("cji,cj->ci", Rk, y - X) for Rk, y, X in zip(R, Ys, Xs)]), axes=(1, 0))
        out, new = [], []
        for Rk, X, y, s, r in zip(R, Xs, Ys, slide, rec):
            full = X + np.einsum("cij,cj->ci", Rk, s)
            full[self.pin] = y[self.pin]
            z, own = full, np.zeros(len(y), bool)
            for rings in (2, 3, 4, 6, 8, 10):
                bad = self.split_known(self.crossings(z))[0]
                if len(bad) <= r["crossings"]:
                    break
                own |= self._rings(bad, rings)
                m = own.astype(float)
                for _ in range(4):
                    m = np.maximum(own, 0.5 * m + 0.5 * (self.avg @ m))
                z = full + m[:, None] * (y - full)
            else:
                if len(self.split_known(self.crossings(z))[0]) > r["crossings"]:
                    z, own = y, ~own | own
            out.append(z)
            new.append({**r, "evened_mm": round(float(np.linalg.norm(z - y, axis=1).max()) * 1000, 2), "kept_own": int(own.sum())})
        return out, new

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
        """Each such spot turned and shifted as a whole with the skin around it; nothing else moves. On a model with a hidden fold a spot between arm and trunk is
        a small dent that only the closed pair of walls explains: as they part it is spread evenly inside the skin around it instead."""
        y = np.array(y, float)
        new = y.copy()
        free = self.opened(y) if self.crease is not None else None
        keep = self.o["spots_keep"]
        for k, near in self.spots:
            a, b = self.P[near] - self.P[near].mean(0), y[near] - y[near].mean(0)
            U, _, V = np.linalg.svd(a.T @ b)
            R = V.T @ np.diag([1, 1, np.sign(np.linalg.det(V.T @ U.T))]) @ U.T
            new[k] = y[k].mean(0) + (self.P[k] - self.P[k].mean(0)) @ R.T
            c = float(free[k].mean()) if free is not None else 0.0
            if c > 1e-3:
                new[k] += c * ((1 - keep) * self._spread(k, y) + keep * y[k] - new[k])
        return new

    def _spread(self, k, y):
        """The points ``k`` spread inside the ring of skin around them: each at the mean of its neighbours, near neighbours counting more."""
        inside = np.zeros(len(self.P), bool)
        inside[k] = True
        e = np.where(inside[self.edges].any(1))[0]
        at = np.full(len(self.P), -1)
        at[k] = np.arange(len(k))
        w = 1 / np.maximum(self.edge_rest[e], 1e-5)
        A, B = np.zeros((len(k), len(k))), np.zeros((len(k), 3))
        for i, j in ((0, 1), (1, 0)):
            a, b = self.edges[e, i], self.edges[e, j]
            m = inside[a]
            np.add.at(A, (at[a[m]], at[a[m]]), w[m])
            q = m & inside[b]
            np.add.at(A, (at[a[q]], at[b[q]]), -w[q])
            q = m & ~inside[b]
            np.add.at(B, at[a[q]], w[q, None] * y[b[q]])
        return np.linalg.solve(A, B)

    def slip(self, y):
        """Points beside an edge outside ``slip_limit`` moved along the surface ``y`` itself, just far enough; whatever they push on follows, the rest stays."""
        lo, hi = self.o["slip_limit"]
        a, b = self.edges[:, 0], self.edges[:, 1]
        N = mo.vertex_normals(y, self.T)
        new, nor = np.array(y, float), N
        free = ~self.pin
        for i in range(self.o["slip_rounds"]):
            e = new[a] - new[b]
            ln = np.maximum(np.linalg.norm(e, axis=1), 1e-12)
            want = np.clip(ln / self.edge_rest, lo * 1.02, hi * 0.98) * self.edge_rest
            bad = np.abs(want - ln) > 1e-9
            if not bad.any():
                break
            c = np.where(bad, (want - ln) / ln, 0)[:, None] * e / np.maximum(free[a] * 1 + free[b], 1)[:, None]
            step, count = np.zeros_like(new), np.zeros(len(new))
            for q, sign in ((a, 1), (b, -1)):
                np.add.at(step, q[bad], sign * c[bad])
                np.add.at(count, q[bad], 1)
            step *= (free / np.maximum(count, 1))[:, None]
            step -= np.sum(step * nor, 1)[:, None] * nor
            m = np.linalg.norm(step, axis=1) > 0
            foot, n, _ = self._foot(new + step, y, N, nor)
            new[m], nor = foot[m], np.where(m[:, None], n, nor)
        return new

    def _slipped(self, Y, rec):
        if not self.o["slip_limit"][1]:
            return Y, rec
        out = []
        for y, r in zip(Y, rec):
            new = self.slip(y)
            a, b = (len(self.split_known(self.crossings(q))[0]) for q in (y, new))
            r["slipped_mm"] = round(float(np.linalg.norm(new - y, axis=1).max()) * 1000, 2) if b <= a else 0.0
            out.append(new if b <= a else y)                                   # never at the price of a crossing
        return out, rec

    def _carried(self, Y, rec):
        return self._slipped(*self._spots_carried(Y, rec))

    def _spots_carried(self, Y, rec):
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

    def relax(self, X, F, state=None, target=None, obstacle=None, relief=None, fixed=None):
        """Skin over the flesh positions X with the deformation gradient F at every vertex.

        ``state`` is the record's ``state`` of a neighbouring pose (where every vertex sat on the flesh, and
        where creases had to be eased); it saves time and keeps neighbouring poses alike. ``target``: positions the
        skin should stay close to (used to keep a sequence steady). ``obstacle``: function of positions that returns
        (signed distance to equipment, outward direction, how far skin may press in); skin is kept outside of it.
        ``relief``: 0..1 per vertex, share of the standing relief that is left (1 or None = all of it).
        ``fixed``: how many times harder than usual every edge pulls; given, the easing of ``state`` and these pulls are applied as they are and no further
        round of smoothing or pulling is started (crossings are still parted).
        """
        o, n = self.o, len(X)
        if np.abs(X - self.P).max() < 1e-9:
            return X.copy(), {"opened": 0.0, "crossings": 0, "state": None, "iterations": 0, "last_step_mm": 0.0}
        G = self._smooth(F)
        u = fold = self.opened(X)
        if relief is not None:
            u = 1 - (1 - u) * relief
        if o["relief_squeeze"][1]:
            u = 1 - (1 - u) * self.squeezed(G)
        start, touch, ease = state[:3] if state is not None else (None, np.zeros(n, bool), np.ones(n))
        y, rec, state = self._solve(X, G, u, start, touch, ease if fixed is not None else 1 + (ease - 1) * o["crease_keep"], target, obstacle, fixed, fold)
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

    def _factor(self, kb, km, ks, hold, kq=None):
        """Scalar system shared by x, y and z. ``ks``: one value per edge, ``kq``: one per triangle (None = no limit on triangles)."""
        _, sp, _, sl = _scipy()
        A = (self.L.T @ sp.diags(kb) @ self.L + km * self.L + self.Le.T @ sp.diags(ks) @ self.Le + sp.diags(hold)).tocsr()
        if kq is not None:
            A = (A + self.sheet[0].T @ sp.diags(np.tile(kq * self.sheet[1], 2)) @ self.sheet[0]).tocsr()
        f, h = np.where(~self.pin)[0], np.where(self.pin)[0]
        return sl.splu(A[f][:, f].tocsc(), permc_spec="MMD_AT_PLUS_A", options={"SymmetricMode": True}, diag_pivot_thresh=0.0), A[f][:, h], f, h

    def _solve(self, X, G, u, start, touch, ease, target=None, obstacle=None, fixed=None, fold=None):
        from .lattice import polar
        o, n, a = self.o, len(X), self.area
        wide = self.open_bend(X)
        lb = (o["bend_mm"] + u * (wide - o["bend_mm"])) / 1000
        if o["crease_line_bend_mm"] and self.furrow is not None:
            lb = lb + u * self.furrow * (self.line_bend(X) - wide) / 1000
        if self.back is not None:
            lb = lb + u * self.back * (self._by_width(X, o["bend_back_mm"], o["bend_back_wide_mm"] or o["bend_wide_mm"]) / 1000 - lb)
        if o["bend_flat_mm"] and fold is not None:               # what the fold has opened keeps the values above, the rest of the flattened skin has its own
            own = np.clip(fold / np.maximum(u, 1e-9), 0, 1)
            lb = own * lb + (1 - own) * (o["bend_mm"] + u * (o["bend_flat_mm"] - o["bend_mm"])) / 1000
        if self.round is not None:
            lb = lb + self.round * self.fold_opening(X) * np.maximum(self._by_width(X, o["bend_back_mm"], o["bend_back_wide_mm"] or o["bend_wide_mm"]) / 1000 - lb, 0)
        if self.tip is not None:
            lb = lb + self.tip * self.fold_opening(X) * np.maximum(o["bend_front_mm"] / 1000 - lb, 0)

        def still_here():                                        # relief of skin that has slid to another place: 1 = still where it belongs
            s = o["relief_slide_mm"] / 1000
            if at is None or not s:
                return 1.0
            g = y - X
            k = np.exp(-(np.linalg.norm(g - nor * np.sum(nor * g, 1)[:, None], axis=1) / s) ** 2)
            for _ in range(2):
                k = 0.5 * k + 0.5 * (self.avg @ k)
            return k

        def bending(ease):                                       # a smoothed crease also loses the relief it had at rest
            q = np.clip((ease - 1.3) / 0.9, 0, 1)
            kb = np.minimum(lb * ease, np.maximum(lb, o["crease_max_mm"] / 1000)) ** 4 / a
            return kb, self.L.T @ ((kb * (1 - q * q * (3 - 2 * q)) * still_here())[:, None] * td) + km * mem
        km = (o["membrane_mm"] / 1000) ** 2
        ks0 = (o["limit_mm"] / 1000) ** 2
        ks = np.full(len(self.edges), ks0) * (1.0 if fixed is None or o["settle_rounds"] else fixed)
        kq = np.full(len(self.T), ks0) if self.sheet is not None else None
        tau = (o["membrane_mm"] / o["slide_mm"]) ** 2
        R = polar(G)[0]
        relief0 = self.delta if self.fine is None else self.delta + self.fold_opening(X) * self.fine
        td = np.einsum("cij,cj->ci", G, relief0) * (1 - u)[:, None]
        # membrane wants unstretched edges, turned with the flesh
        K = self.K.tocoo()
        e0 = self.P[K.row] - self.P[K.col]
        Re = np.einsum("cij,cj->ci", 0.5 * (R[K.row] + R[K.col]), e0) * K.data[:, None]
        mem = np.column_stack([np.bincount(K.row, Re[:, k], n) for k in range(3)])
        at, looked = None, 0
        kb, base = bending(ease)
        E0, E1 = self.edges[:, 0], self.edges[:, 1]
        rest = self.edge_rest
        short = np.clip((np.median(rest) / np.maximum(rest, 1e-9)) ** 2, 1, max(o["limit_short"], 1))
        cen0 = self.P[self.T].mean(1)
        VN = mo.vertex_normals(X, self.T)
        y, foot, nor = X.copy(), X.copy(), VN.copy()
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
        lu, Afh, f, h = self._factor(kb, km, ks, hold + kt, kq)
        first, cross, known, rounds, it, total, firm, unfold = None, np.zeros((0, 2), int), (), 0, 0, 0, 0, 0
        if fixed is not None:
            firm, unfold = o["limit_rounds"] - o["settle_rounds"], o["fold_rounds"]
        clean, undone, tries, spare, say = None, False, 0, np.zeros(n, bool), np.ones(n)          # spare: spots where pulling harder brings back crossings; the limit stays gentle there

        def eased(spot):                                         # more bending stiffness round a spot, fading out
            m = spot.astype(float)
            for _ in range(3):
                m = 0.5 * m + 0.5 * (self.avg @ m)
            return np.minimum(ease * (1 + (o["crease_gain"] - 1) * m), 5.0)

        def sheet(y):                                            # how every triangle is deformed: (m, 3, 2)
            return (self.sheet[0] @ y).reshape(2, -1, 3).transpose(1, 2, 0)

        def harder():                                            # edges far outside the range get more say
            if o["limit_gain"] <= 0:
                return
            if kq is not None:
                v = np.linalg.svd(sheet(y), compute_uv=False)
                v = np.log(np.maximum(np.maximum(v[:, 0] / o["area_limit"][1], o["area_limit"][0] / np.maximum(v[:, 1], 1e-6)), 1)) / np.log(o["limit_far"])
                v = np.clip(v, 0, 1) * say[self.T].min(1)
                kq[:] = np.maximum(kq, ks0 * (1 + o["area_gain"] * v * v * (3 - 2 * v)))
            q = np.linalg.norm(y[E0] - y[E1], axis=1) / rest
            v = np.log(np.maximum(np.maximum(q / o["limit"][1], o["limit"][0] / np.maximum(q, 1e-6)), 1)) / np.log(o["limit_far"])
            v = np.clip(v, 0, 1) * np.minimum(say[E0], say[E1])
            gain = np.where(q < o["limit"][0], o["squeeze_gain"] or o["limit_gain"], o["limit_gain"])
            ks[:] = np.maximum(ks, ks0 * (1 + gain * short * v * v * (3 - 2 * v)))
        gs, fs = [], []
        while True:
            it, total = it + 1, total + 1
            if it % o["foot_every"] == 1 and total > 1:
                foot, nor, at = self._foot(y, X, VN, nor)
                if o["relief_slide_mm"] and looked < o["relief_looks"]:
                    looked, base, gs, fs = looked + 1, bending(ease)[1], [], []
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
                    lu, Afh, f, h = self._factor(kb, km, ks, hold + kt, kq)
            e = y[E0] - y[E1]
            ln = np.maximum(np.linalg.norm(e, axis=1), 1e-9)
            c = e * (np.clip(ln / rest, *o["limit"]) * rest / ln - 1)[:, None]
            nm = nor[E0] + nor[E1]
            nm /= np.maximum(np.linalg.norm(nm, axis=1), 1e-9)[:, None]
            c -= np.sum(c * nm, 1)[:, None] * nm                 # only sideways: skin slides, it is not pulled off the flesh
            rhs = base + hold[:, None] * p + self.Le.T @ (ks[:, None] * (e + c))
            if kq is not None:                                   # triangles likewise: into their range, only along the surface
                Q = sheet(y)
                U, v, Vt = np.linalg.svd(Q, full_matrices=False)
                c = (U * (np.clip(v, *o["area_limit"]) - v)[:, None, :]) @ Vt
                nm = nor[self.T].sum(1)
                nm /= np.maximum(np.linalg.norm(nm, axis=1), 1e-9)[:, None]
                Q = Q + c - nm[:, :, None] * np.einsum("ci,cij->cj", nm, c)[:, None, :]
                rhs = rhs + self.sheet[0].T @ (np.tile(kq * self.sheet[1], 2)[:, None] * Q.transpose(2, 0, 1).reshape(-1, 3))
            if target is not None:
                t = target
                if o["time_sideways"]:                           # otherwise a crease that is still closed a few poses earlier is carried into this one
                    t = t + o["time_sideways"] * nor * np.sum(nor * (p - t), 1)[:, None]
                rhs = rhs + kt[:, None] * t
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
                moving = np.trace(H) > 1e-30                     # a small patch can come to rest exactly: nothing left to accelerate
                th = np.linalg.solve(H + 1e-8 * np.trace(H) * np.eye(len(H)), dF.T @ r.ravel()) if moving else np.full(1, np.inf)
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
                clean = (y, known, plane, ease, step, ks.copy(), None if kq is None else kq.copy())
                if firm < o["limit_rounds"] and o["limit_gain"] > 0:
                    firm, it, gs, fs = firm + 1, 0, [], []
                    harder()
                    lu, Afh, f, h = self._factor(kb, km, ks, hold + kt, kq)
                    continue
                bent = self.pinched(y) if unfold < o["fold_rounds"] else ()
                if len(bent):                                    # clean, but triangles are bent back on each other: round that spot off
                    unfold, firm, it, gs, fs = unfold + 1, min(firm, o["limit_rounds"] - 1), 0, [], []          # and look at the edges once more afterwards
                    ease = eased(self._around(bent, 2))
                    kb, base = bending(ease)
                    harder()
                    lu, Afh, f, h = self._factor(kb, km, ks, hold + kt, kq)
                    continue
                break
            if rounds == o["contact_rounds"]:
                if clean is not None:                            # pulling harder brought back crossings that cannot be parted: undo it
                    y, known, plane, ease, step, ks[:], q = clean
                    if kq is not None:
                        kq[:] = q
                    if tries < 2 and firm:                       # but only there: all other skin keeps its limit
                        spot = self._rings(cross, 6)
                        spare |= spot
                        say[spot] = o["spare_share"] if tries == 0 else 0.0      # first a gentler pull there, only then none
                        tries, rounds, it, gs, fs = tries + 1, 0, 0, [], []
                        kb, base = bending(ease)
                        hold = weights()
                        harder()
                        lu, Afh, f, h = self._factor(kb, km, ks, hold + kt, kq)
                        continue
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
            lu, Afh, f, h = self._factor(kb, km, ks, hold + kt, kq)
        foot, nor, at = self._foot(y, X, VN, nor)
        still = np.zeros(n, bool)
        still[plane[0]] = True
        d = y - foot
        return y, {"iterations": total, "last_step_mm": round(step * 1000, 3),
                   "off_flesh_mm": round(float(np.abs(np.sum(d * nor, 1)).max()) * 1000, 2),
                   "slide_mm": round(float(np.linalg.norm(y - X, axis=1).max()) * 1000, 2),
                   "crossings_before_contact": first, "crossings": len(cross), "crossings_at_source_defect": len(known), "touching_vertices": int(still.sum()),
                   "smoothed_vertices": int((ease > 1.2).sum()), "limit_pull_undone": undone, "limit_pull_spared": int(spare.sum()), "spared_at": np.round(y[spare].mean(0), 3).tolist() if spare.any() else None, "pinched_vertices": len(self.pinched(y))}, (at, still, ease, ks / ks0)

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


def surface_distance(P, edges, sources, limit):
    """Shortest way along the edges of a surface from the nearest of the given points (m; ``inf`` beyond ``limit``)."""
    _, sp, _, _ = _scipy()
    from scipy.sparse.csgraph import dijkstra
    e = np.asarray(edges)
    w = np.maximum(np.linalg.norm(P[e[:, 0]] - P[e[:, 1]], axis=1), 1e-9)
    A = sp.coo_matrix((np.r_[w, w], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(len(P), len(P))).tocsr()
    return dijkstra(A, indices=np.asarray(sources), min_only=True, limit=limit)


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
