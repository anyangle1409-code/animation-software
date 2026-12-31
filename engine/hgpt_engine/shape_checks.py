"""Does the outside of the moving body still look like a body? Hanging tissue, lost muscle contours, local changes of volume.

Limits for strain do not see these faults: a lobe that hangs behind the armpit, an arm with flat sides or a muscle whose outline has been ironed
out can all be made of hardly stretched skin. Everything here is measured on the final outer surface, in every examined moment, and compared with
the same model standing.

* **hanging tissue** - with the arm raised high, the outline from the waist to the upper arm is a pulled line; it may bow outward only as gently
  as a stretched broad back muscle does. Seen from behind and from three oblique directions; the largest bow over a stretch of 8 cm counts.
* **contours of the limbs** - cross-sections of upper arm and forearm get no dents and no edges that they do not have while standing.
* **step** - a nearly straight arm shows no notch in its outline that it does not have while standing.
* **point of the elbow** - only skin covers the tip of the ulna, so the skin behind the elbow stays about one ulna away from the axis the elbow turns
  about, however far it bends.
* **contours of the muscles** - how much of the standing relief of a muscle region is still there.
* **local volume** - the areas of cross-sections that are fixed to the bones: the flesh between two such planes keeps its volume when their areas do.

The limits are reasoned, not taken from measurements of people; they are marked provisional and explained in ``data/check_register_v1.json``.
"""
from __future__ import annotations

import numpy as np

from . import meshops as mo
from .checks import CheckList
from .coverage import FULL
from .moments import moments
from .regions import NAMES

SPAN_M = 0.080                    # stretch of outline over which a bow is judged, for a stature of 1.75 m
RAISED_DEG = 120.0                # hanging tissue is judged once the arm is raised this far (upper arm against the hanging line of the trunk)
VIEWS_DEG = (-20.0, 0.0, 20.0, 40.0)          # direction of the outline: 0 = straight to the side, positive = towards the back
ARC_M = 0.024                     # an edge: turn of an outline within this stretch
UPPER = (0.45, 0.55, 0.65, 0.75)              # share of the upper arm, from the shoulder joint; closer to the elbow a cut runs into the bent forearm
FORE = (0.25, 0.35, 0.45, 0.55, 0.65, 0.75)     # share of the forearm, from the elbow
PATCH_M = 0.030                   # relief: a point against the mean of the skin within this distance
RELIEF_LEAST_MM = 0.35            # a region flatter than this while standing has no contour that could be lost
RELIEF = ("front_shoulder", "side_shoulder", "back_shoulder", "chest", "upper_arm_front", "upper_arm_back", "forearm", "lat", "teres", "shoulder_blade", "upper_back", "neck_shoulder")
LIMITS = {                        # (remark, failure)
    "hanging": (10.0, 18.0),      # mm: a circle of about 80 / 45 mm radius over the 80 mm stretch
    "dent": (3.0, 6.0),           # mm deeper below the hull of the section than standing
    "edge": (25.0, 45.0),         # degrees more turn within 24 mm than standing
    "relief": (50.0, 30.0),       # % of the standing relief left
    "volume": (5.0, 10.0),        # % change of the flesh between two planes fixed to the bones
    "volume_arm": (12.0, 25.0),   # the same for the upper arm: a contracted arm is 5 to 10 % larger round its middle, which is 10 to 21 % more area there
    "step": (4.0, 8.0),           # mm deeper than standing, over NOTCH_M
    "elbow": (12.0, 25.0),        # mm away from one ulna and the skin
}
GIRTH = {"upper": ((0.75,), -5.0, 8.0), "fore": ((0.45, 0.55), -5.0, 5.0)}    # where a tape goes round, % smaller and larger that is expected; twice that fails (rule U-VOLUME-01 of the male handover package)
NOTCH_M = 0.080                   # a step or notch along the arm is judged against the outline this far to both sides together
STRAIGHT_DEG = 45.0               # and only while the elbow bends less than this
ULNA_MM = 28.6                    # axis of the elbow to the back of the ulna at 1.77 m stature (adapter.RULES), and the skin over it
ELBOW_SKIN_MM = 5.0
WAIST_M = (-0.09, -0.13, -0.17, -0.21)        # planes below the lower end of the breastbone, at 1.77 m stature
NECK_M = (0.045, 0.060)                       # planes above the spine of C7


# ------------------------------------------------------------------------------------------------ outlines
def outline(P, E, way, up, levels):
    """For each height the outermost point in the direction ``way`` where the level cuts the edges ``E``: (k,3), NaN where nothing is cut."""
    z, w = P @ up, P @ way
    a, b = E[:, 0], E[:, 1]
    lo, hi = np.minimum(z[a], z[b]), np.maximum(z[a], z[b])
    out = np.full((len(levels), 3), np.nan)
    for i, h in enumerate(levels):
        m = np.where((lo <= h) & (hi > h))[0]
        if len(m):
            u = (h - z[a[m]]) / (z[b[m]] - z[a[m]])
            k = int(np.argmax(w[a[m]] + u * (w[b[m]] - w[a[m]])))
            out[i] = P[a[m[k]]] + u[k] * (P[b[m[k]]] - P[a[m[k]]])
    return out


def resample(xy, step, closed=False):
    q = np.vstack([xy, xy[:1]]) if closed else np.asarray(xy, float)
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
    keep = np.r_[True, np.diff(d) > 1e-12]
    q, d = q[keep], d[keep]
    n = max(int(round(d[-1] / step)), 2)
    s = np.linspace(0, d[-1], n + 1)[:-1] if closed else np.linspace(0, d[-1], n + 1)
    return np.column_stack([np.interp(s, d, q[:, k]) for k in range(q.shape[1])])


def bow(xy, span, step=0.003):
    """Largest outward bow of an open line over a stretch ``span`` along it: (height over the chord, index of the place in the resampled line, that line).

    ``xy`` = (outward, up), ordered from below to above.
    """
    n = max(int(np.ceil(span / step)), 2)                        # whole steps fill the stretch exactly
    p = np.asarray(xy, float)
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    s = np.arange(int(d[-1] / span * n + 1e-9) + 1) * span / n
    q = np.column_stack([np.interp(s, d, p[:, k]) for k in range(2)])
    if len(q) <= n:
        return 0.0, 0, q
    A, B = q[:-n], q[n:]
    d = B - A
    L = np.linalg.norm(d, axis=1)
    nrm = np.column_stack([d[:, 1], -d[:, 0]]) / np.maximum(L, 1e-9)[:, None]       # walking up, outward is on the right
    h = np.stack([np.einsum("ij,ij->i", q[k:len(q) - n + k] - A, nrm) for k in range(n + 1)], 1)
    h[L < 0.35 * span] = 0                                       # the line doubles back on itself: a chord says nothing here
    i, k = np.unravel_index(int(h.argmax()), h.shape)
    return float(h[i, k]), int(i + k), q


def hull(xy):
    """Indices of the convex hull of an ordered outline, in the order of the outline."""
    o = np.lexsort((xy[:, 1], xy[:, 0]))

    def half(ids):
        out = []
        for i in ids:
            while len(out) > 1:
                a, b = xy[out[-1]] - xy[out[-2]], xy[i] - xy[out[-2]]
                if a[0] * b[1] - a[1] * b[0] > 0:
                    break
                out.pop()
            out.append(int(i))
        return out[:-1]
    return np.array(sorted(set(half(o) + half(o[::-1]))))


def tape(xy):
    """Length of a tape laid round an outline: it bridges hollows."""
    h = xy[hull(xy)]
    return float(np.linalg.norm(h - np.roll(h, -1, axis=0), axis=1).sum())


def dent(xy):
    """Depth of the deepest place of a closed outline below its hull, and the index of that place."""
    H = hull(xy)
    best, at = 0.0, 0
    for a, b in zip(H, np.r_[H[1:], H[0] + len(xy)]):
        if b - a < 2:
            continue
        i = np.arange(a + 1, b) % len(xy)
        d = xy[b % len(xy)] - xy[a]
        L = np.linalg.norm(d)
        q = xy[i] - xy[a]
        h = np.abs(d[0] * q[:, 1] - d[1] * q[:, 0]) / L if L > 1e-9 else np.linalg.norm(q, axis=1)
        k = int(h.argmax())
        if h[k] > best:
            best, at = float(h[k]), int(i[k])
    return best, at


def edge(xy, arc=ARC_M, step=0.002):
    """Largest outward turn of a closed outline within a stretch ``arc``, in degrees, and the place: a round arm turns evenly, an edge turns at once."""
    q = resample(xy, step, closed=True)
    if mo.polygon_area(q) < 0:
        q = q[::-1]
    for _ in range(3):
        q = 0.25 * np.roll(q, 1, 0) + 0.5 * q + 0.25 * np.roll(q, -1, 0)
    d = np.roll(q, -1, 0) - q
    a = np.arctan2(d[:, 1], d[:, 0])
    t = np.degrees((np.diff(np.r_[a, a[0]]) + np.pi) % (2 * np.pi) - np.pi)      # turn at the point after segment i
    n = max(int(round(arc / step)), 1)
    s = np.convolve(np.r_[t, t[:n - 1]], np.ones(n), mode="valid")
    i = int(s.argmax())
    return float(s[i]), q[(i + n // 2 + 1) % len(q)]


# ------------------------------------------------------------------------------------------------ relief
class Relief:
    """How far each point stands out from the mean of the skin round it (same sheet, within ``reach`` at rest), and how much of that is left later."""

    def __init__(self, P, tris, regions, reach=PATCH_M, names=RELIEF):
        P = np.asarray(P, float)
        self.tris = tris
        N = mo.vertex_normals(P, tris)
        A = np.zeros(len(P))
        f = np.linalg.norm(np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]]), axis=1) / 6
        for k in range(3):
            np.add.at(A, tris[:, k], f)
        self.groups = {}
        q = mo.nearest_index(P)
        for name in names:
            for s in "RL":
                I = np.where(regions.mask(name, side=s))[0]
                if len(I) < 30:
                    continue
                rows = q.query_ball_point(P[I], reach) if hasattr(q, "query_ball_point") else [np.where(np.linalg.norm(P - p, axis=1) < reach)[0] for p in P[I]]
                n = np.array([len(r) for r in rows])
                i, j = np.repeat(np.arange(len(I)), n), np.concatenate([np.asarray(r, int) for r in rows])
                ok = np.einsum("ij,ij->i", N[I[i]], N[j]) > 0.2                  # not the skin of the other side of a fold
                i, j = i[ok], j[ok]
                w = A[j] * (1 - (np.linalg.norm(P[I[i]] - P[j], axis=1) / reach) ** 2)
                w = w / np.bincount(i, w, len(I))[i]
                r = self._relief(P, N, I, i, j, w)
                a = A[I] / A[I].sum()
                r0 = r - a @ r
                rms = float(np.sqrt(a @ r0 ** 2))
                self.groups[(name, s)] = (I, i, j, w, a, r0, rms)

    @staticmethod
    def _relief(X, N, I, i, j, w):
        M = np.column_stack([np.bincount(i, w * X[j, k], len(I)) for k in range(3)])
        return np.einsum("ij,ij->i", X[I] - M, N[I])

    def kept(self, X):
        """{(region, side): (relief now against standing, mm of relief now, share of the standing pattern in it)}; regions that are flat while standing are left out.

        The first number judges: a muscle that shortens or stretches changes its pattern, but it does not become smooth."""
        N = mo.vertex_normals(X, self.tris)
        out = {}
        for k, (I, i, j, w, a, r0, rms) in self.groups.items():
            if rms * 1000 < RELIEF_LEAST_MM:
                continue
            r = self._relief(X, N, I, i, j, w)
            r = r - a @ r
            now = float(np.sqrt(a @ r ** 2))
            out[k] = (now / rms, now * 1000, float(a @ (r * r0) / (a @ r0 ** 2)))
        return out


# ------------------------------------------------------------------------------------------------ along the arm
def notch(z, r, span, standing=None):
    """Deepest inward notch of an outline ``r`` over the even positions ``z``: how far it lies below the lower of the two highest places within half a span to
    either side. With ``standing`` (the same outline at rest) only what is deeper than there counts. Returns (depth, index)."""
    n = max(int(round(0.5 * span / (z[1] - z[0]))), 1)

    def depth(r):
        q = np.pad(r, n, constant_values=np.nan)
        L, R = (np.stack([q[n + s * k:len(q) - n + s * k] for k in range(1, n + 1)]) for s in (-1, 1))
        with np.errstate(all="ignore"):
            top = np.minimum(np.nanmax(np.where(np.isfinite(L), L, -np.inf), 0), np.nanmax(np.where(np.isfinite(R), R, -np.inf), 0))
        return np.where(np.isfinite(top) & np.isfinite(r), np.maximum(top - r, 0), 0.0)
    d = depth(np.asarray(r, float))
    if standing is not None:                                     # the same notch may sit a little further along
        d0 = depth(np.asarray(standing, float))
        m = max(n // 2, 1)
        q = np.pad(d0, m)
        d = np.maximum(d - np.max(np.stack([q[k:len(q) - 2 * m + k] for k in range(2 * m + 1)]), 0), 0)
    i = int(np.argmax(d))
    return float(d[i]), i


# ------------------------------------------------------------------------------------------------ all of it for one moment
class Contours:
    """Everything about the standing body that the per-moment measurement needs."""

    def __init__(self, stage):
        self.stage, self.sk = stage, stage.sk
        P = np.asarray(stage.rest(), float)
        me = stage.body
        R = stage.regions()
        self.P, self.tris, self.R = P, me.tris, R
        self.scale = float(self.sk.meta.get("mesh_height_m") or np.ptp(P[:, 2])) / 1.75
        self.pose0 = stage.ev.pose({})
        E = me.edges
        self.side_edges, self.elbow_edges, off = {}, {}, np.isin(R.label, [R.keys.index(k) for k in ("chest", "hand", "head", "belly", "forearm", "elbow")])
        for s in "RL":
            lat = self.sk.anatomical_right if s == "R" else -self.sk.anatomical_right
            ok = (P @ lat > 0.03) & ~off
            self.side_edges[s] = E[ok[E].all(1)]
            ok = (P @ lat > 0.03) & np.isin(R.label, [R.keys.index("elbow"), R.keys.index("forearm")])
            self.elbow_edges[s] = E[ok[E].any(1)]
        self.arm_tris = {}
        arm = [R.keys.index(k) for k in ("upper_arm_front", "upper_arm_back", "elbow", "forearm", "hand", "side_shoulder", "front_shoulder", "back_shoulder", "armpit_outer_wall",
                                         "front_fold", "back_fold")]
        lead = np.array([stage.pkg.order[i] if i >= 0 else "" for i in me.dominant_bone()])
        for s in "RL":
            m = np.isin(R.label, arm) & (R.side == s)
            hs = self.sk.side_bone("upperarm", s)[len("upperarm"):]
            m |= np.array([q.startswith(("upperarm", "forearm")) and q.endswith(hs) for q in lead])       # the arm's side of the hollow belongs to its outline
            self.arm_tris[s] = me.tris[m[me.tris].any(1)]
        self.relief = Relief(P, me.tris, R)
        self.trunk_tris = me.tris[np.isin(R.label, [R.keys.index(k) for k in ("belly", "lower_back", "other", "legs", "lat", "side_ribs", "head", "neck_shoulder", "chest", "upper_back")])[me.tris].any(1)]
        self.beyond = {}                                         # triangles that belong to the other side of the elbow, by their place on the standing body
        for s in "RL":
            GH, EJ, WJ = (np.asarray(self.sk.landmark_world(self.pose0, f"{q}_{s}")) for q in ("GH", "EJC", "WJC"))
            T = self.arm_tris[s]
            self.beyond[s, "upper"], self.beyond[s, "fore"] = self.halves(P, T, GH, EJ, WJ)
        self.standing = self.sections(P, self.pose0)
        self.planes = self.level_areas(P, self.pose0)
        self.places = {}
        self.along = {s: self.lengthwise(P, self.pose0, s) for s in "RL"}
        self.front = {}                                          # +1 or -1: the side of the hinge that faces forward while the arm hangs
        for s in "RL":
            W = lambda q: np.asarray(self.sk.landmark_world(self.pose0, f"{q}_{s}"))
            self.front[s] = float(np.sign(np.cross(W("EL") - W("EM"), W("GH") - W("EJC")) @ np.asarray(self.sk.forward, float)))
        self.reach0 = {s: self.elbow_reach(P, self.pose0, s)[0] for s in "RL"}

    @staticmethod
    def halves(P, tris, GH, EJ, WJ):
        """The triangles of the forearm and those of the upper arm. A standing arm is slightly bent, and its two halves meet in the plane that halves the bend: in the crook the
        forearm begins a centimetre or two before the level of the joint, and a cut that only just grazes that skin is no longer a cut of the upper arm alone."""
        d = (P - EJ) @ ((EJ - GH) / np.linalg.norm(EJ - GH) + (WJ - EJ) / np.linalg.norm(WJ - EJ))
        return tris[(d > 0)[tris].all(1)], tris[(d < 0)[tris].all(1)]

    @staticmethod
    def crosses(X, tris, loop, point, normal):
        """Whether an outline runs over any of these triangles. Its size does not tell: an upper arm joined to a bit of forearm can be hardly larger than the arm."""
        cut = [q for q, _ in mo.section_loops(X, tris, point, normal)] if len(tris) else []
        from scipy.spatial import cKDTree
        return bool(cut) and float(cKDTree(np.asarray(loop)).query(np.vstack(cut))[0].min()) < 1e-9

    def sections(self, X, pose, standing=None):
        """{(side, 'upper'|'fore', share): (dent m, edge deg, their places, size)} of the outlines round the arm bones."""
        out = {}
        for s in "RL":
            GH, EJ, WJ = (self.sk.landmark_world(pose, f"{q}_{s}") for q in ("GH", "EJC", "WJC"))
            for part, A, B, shares in (("upper", GH, EJ, UPPER), ("fore", EJ, WJ, FORE)):
                n = (B - A) / np.linalg.norm(B - A)
                x = np.cross(n, [0.31, 0.95, 0.05])
                for f in shares:
                    c = A + f * (B - A)
                    L = mo.enclosing_loop(mo.section_loops(X, self.arm_tris[s], c, n), c, n)
                    if L is None:                                # skin in the armpit that counts as trunk is missing from the arm's own patch: the outline of the whole body closes there
                        L = mo.enclosing_loop(mo.section_loops(X, self.tris, c, n), c, n)
                    if L is None or self.crosses(X, self.beyond[s, part], L, c, n):
                        continue                                 # of a bent arm: the cut went on through the crease of the elbow into the other half
                    xy = resample(mo.loop_plane_coords(L, c, n, x), 0.002, closed=True)
                    size = float(np.linalg.norm(xy - xy.mean(0), axis=1).max())
                    if size > (0.14 * self.scale if standing is None else 1.35 * standing.get((s, part, f), (0, 0, 0, 0, 0))[4]):
                        continue                                 # the cut ran into the trunk, or into the forearm of a bent arm
                    d, i = dent(xy)
                    e, p = edge(xy, ARC_M * self.scale)
                    x1 = x / np.linalg.norm(x)
                    lift = lambda q: c + q[0] * x1 + q[1] * np.cross(n, x1)
                    out[(s, part, f)] = (d, e, lift(xy[i]), lift(p), size, abs(mo.polygon_area(xy)), tape(xy))
        return out

    def level_areas(self, X, pose):
        """{"waist"/"neck": [areas]} of cross-sections at planes carried by the bones of the breastbone's end and of the neck."""
        k, out = self.scale * 1.75 / 1.77, {}
        for name, lm, heights in (("waist", "PX", WAIST_M), ("neck", "C7", NECK_M)):
            b = self.sk.landmarks[lm].bone
            D = pose[b] @ np.linalg.inv(self.pose0[b])
            p0 = self.sk.landmark_world(self.pose0, lm)
            n = D[:3, :3] @ np.array([0, 0, 1.0])
            mid = np.array([np.asarray(self.sk.landmark_world(self.pose0, "PX"))[0], 0.5 * (p0[1] + self.sk.landmark_world(self.pose0, "PX" if name == "waist" else "IJ")[1]), 0.0])
            if name == "waist":
                mid[1] = self.stage.centre_line_y if hasattr(self.stage, "centre_line_y") else p0[1] - 0.09 * k * np.asarray(self.sk.forward)[1]
            areas = []
            for h in heights:
                c = D[:3, :3] @ np.array([mid[0], mid[1], p0[2] + h * k]) + D[:3, 3]
                L = mo.enclosing_loop(mo.section_loops(X, self.trunk_tris, c, n), c, n)
                areas.append(abs(mo.polygon_area(mo.loop_plane_coords(L, c, n, [1.0, 0.05, 0.0]))) if L is not None else np.nan)
            out[name] = np.array(areas)
        return out

    def lengthwise(self, X, pose, s, step=0.004):
        """Outlines of the arm from eight directions round its bones, from 40 % of the upper arm to 80 % of the forearm: (distance along, (directions, places) of distance from the bones, points)."""
        GH, EJ, WJ, EL, EM = (np.asarray(self.sk.landmark_world(pose, f"{q}_{s}")) for q in ("GH", "EJC", "WJC", "EL", "EM"))
        h = (EL - EM) / np.linalg.norm(EL - EM)
        C, N, at, z = [], [], [], 0.0
        for k, (A, B, a, b) in enumerate(((GH, EJ, 0.40, 1.0), (EJ, WJ, 0.0, 0.80))):
            L = np.linalg.norm(B - A)
            n = self.places.setdefault((s, k), int(round((b - a) * L / step)))         # as many places as while standing, so that outlines can be compared
            f = a + (b - a) * np.arange(n) / n
            C.append(A + f[:, None] * (B - A))
            N.append(np.repeat(((B - A) / L)[None], len(f), 0))
            at.append(z + (f - a) * L)
            z += (b - a) * L
        C, N, at = np.vstack(C), np.vstack(N), np.concatenate(at)
        k = np.exp(-0.5 * ((at[:, None] - at[None]) / 0.02) ** 2)         # the planes turn evenly from one bone to the other
        N = k @ N
        N /= np.linalg.norm(N, axis=1)[:, None]
        r = np.full((8, len(C)), np.nan)
        Q = np.full((8, len(C), 3), np.nan)
        T = self.arm_tris[s]
        mid = X[T].mean(1)
        for i, (c, n) in enumerate(zip(C, N)):
            t = T[np.linalg.norm(mid - c, axis=1) < 0.16 * self.scale]
            L = mo.enclosing_loop(mo.section_loops(X, t, c, n), c, n) if len(t) else None
            if L is None:
                continue
            x = h - (h @ n) * n
            x /= np.linalg.norm(x)
            y = np.cross(n, x)
            for j, a in enumerate(np.radians(np.arange(0, 360, 45))):
                w = (L - c) @ (np.cos(a) * x + np.sin(a) * y)
                m = int(np.argmax(w))
                r[j, i], Q[j, i] = w[m], L[m]
        return at, r, Q

    def elbow_reach(self, X, pose, s):
        """Distance from the axis of the elbow to the skin behind it, away from the bend: (metres, the place)."""
        GH, EJ, WJ, EL, EM = (np.asarray(self.sk.landmark_world(pose, f"{q}_{s}")) for q in ("GH", "EJC", "WJC", "EL", "EM"))
        u, f, h = (q / np.linalg.norm(q) for q in (GH - EJ, WJ - EJ, EL - EM))
        way = -self.front[s] * (np.cross(h, u) / np.linalg.norm(np.cross(h, u)) + np.cross(h, -f) / np.linalg.norm(np.cross(h, -f)))      # behind both bones
        way /= np.linalg.norm(way)
        T = self.arm_tris[s]
        T = T[np.linalg.norm(X[T].mean(1) - EJ, axis=1) < 0.14 * self.scale]
        best = (0.0, EJ)
        for a in (-0.35, -0.17, 0.0, 0.17, 0.35):
            d = np.cos(a) * way + np.sin(a) * np.cross(h, way)
            t = _ray(EJ, d, X[T[:, 0]], X[T[:, 1]], X[T[:, 2]])
            if t is not None and t > best[0]:
                best = (t, EJ + t * d)
        return best

    def __call__(self, moment):
        t, X, pose = moment
        sk, r = self.sk, {}
        up = np.array([0, 0, 1.0])
        px = sk.landmark_world(pose, "PX")[2]
        for s in "RL":
            lat = sk.anatomical_right if s == "R" else -sk.anatomical_right
            GH, EJ = sk.landmark_world(pose, f"GH_{s}"), sk.landmark_world(pose, f"EJC_{s}")
            h = EJ - GH
            raised = float(np.degrees(np.arccos(np.clip(-h[2] / np.linalg.norm(h), -1, 1))))
            q = {"raised": raised}
            if raised >= RAISED_DEG:
                levels = np.arange(px - 0.06 * self.scale, GH[2] + 0.75 * h[2], 0.004)
                best = (0.0, None, None)
                for v in VIEWS_DEG:
                    way = np.cos(np.radians(v)) * lat - np.sin(np.radians(v)) * np.asarray(sk.forward, float)
                    O = outline(X, self.side_edges[s], way, up, levels)
                    ok = np.isfinite(O[:, 0])
                    B = outline(X, self.elbow_edges[s], way, up, levels)       # where the elbow is the outline, the line without it would end in a corner
                    ok &= ~(np.nan_to_num(B @ way, nan=-9.0) > np.nan_to_num(O @ way, nan=9.0))
                    f = (O - GH) @ h / (h @ h)
                    ok &= ~((f > 0.72) & ((O - GH) @ up > 0))
                    O = O[ok]
                    if len(O) < 30:
                        continue
                    b, i, line = bow(np.column_stack([O @ way, O @ up]), SPAN_M * self.scale)
                    if b > best[0]:
                        k = int(np.argmin(np.abs(O @ up - line[i, 1])))
                        best = (b, O[k], v)
                q["hanging"] = best
            r[s] = q
        now = self.sections(X, pose, self.standing)
        r["sections"] = {k: (now[k][0] - self.standing[k][0], now[k][1] - self.standing[k][1], now[k][2], now[k][3], now[k][0], now[k][1]) for k in now if k in self.standing}
        r["relief"] = self.relief.kept(X)
        vol = {}
        for (s, part, f), q in now.items():
            if (s, part, f) in self.standing:
                vol.setdefault((PART[part], s), []).append((q[5], self.standing[(s, part, f)][5], f))
        for k, a in self.level_areas(X, pose).items():
            vol[(k, "")] = [(p, q, i) for i, (p, q) in enumerate(zip(a, self.planes[k])) if np.isfinite(p) and np.isfinite(q)]
        r["volume"] = {k: ((sum(p for p, _, _ in v) / sum(q for _, q, _ in v) - 1) * 100, [(round((p / q - 1) * 100, 1), f) for p, q, f in v]) for k, v in vol.items() if v}
        r["girth"] = {(s, p): 100 * float(np.mean([now[s, p, f][6] / self.standing[s, p, f][6] - 1 for f in g[0]])) for s in "RL" for p, g in GIRTH.items() if all((s, p, f) in now and (s, p, f) in self.standing for f in g[0])}
        r["step"], r["elbow"] = {}, {}
        for s in "RL":
            r["elbow"][s] = self.elbow_reach(X, pose, s)
            GH, EJ, WJ = (np.asarray(self.sk.landmark_world(pose, f"{q}_{s}")) for q in ("GH", "EJC", "WJC"))
            bend = np.degrees(np.arccos(np.clip((EJ - GH) @ (WJ - EJ) / (np.linalg.norm(EJ - GH) * np.linalg.norm(WJ - EJ)), -1, 1)))
            if bend < STRAIGHT_DEG:
                at, d, Q = self.lengthwise(X, pose, s)
                best = (0.0, None)
                for j in range(len(d)):
                    v, i = notch(at, d[j], NOTCH_M * self.scale, self.along[s][1][j])
                    if v > best[0]:
                        best = (v, Q[j, i])
                r["step"][s] = best
        return r


def _ray(o, d, A, B, C):
    """Distance to the first triangle that a ray leaves through, or None."""
    e1, e2 = B - A, C - A
    p = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-14
    inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
    s = o - A
    u = np.einsum("ij,ij->i", s, p) * inv
    q = np.cross(s, e1)
    v = (q @ d) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 1e-6)
    return float(t[hit].min()) if hit.any() else None


PART = {"upper": "upper arm", "fore": "forearm"}


def check_shape(stage, mode=FULL, step=4, subframes=1, model="", version="", workers=None, layer_hint=""):
    """The rows for the outer shape of one body in every moment. Returns (CheckList, series)."""
    M = moments(stage, mode, step, subframes)
    C = Contours(stage)
    rec = M.each(C, workers)
    times = M.times
    cl = CheckList("shape", model, version)
    series = {"times": [round(t, 4) for t in times], "distinct_geometries": len(M.shown)}
    kw = {"layer": layer_hint, "provisional": True}

    def row(id, title, values, key, cov, places=None, notes=None, **more):
        v = np.asarray(values, float)
        warn, fail = LIMITS[key]
        worse = fail > warn
        if not np.isfinite(v).any():                             # a check that cannot be done must not look like one that was passed
            cl.add(id, title, "warn", cov, **{**kw, **more, "problem": "could not be measured: no closed cross-section was found here"})
            return [None] * len(v)
        i = int(np.nanargmax(v) if worse else np.nanargmin(v))
        at = places[i] if places is not None else None
        level = "fail" if (v[i] > fail if worse else v[i] < fail) else ("warn" if (v[i] > warn if worse else v[i] < warn) else "ok")
        cl.add(id, title, level, cov, frame=times[i], value=v[i], limits=(warn, fail), expected=f"up to {warn:g} (fails above {fail:g})" if worse else f"at least {warn:g} (fails below {fail:g})",
               highlight={"points": [np.round(at, 4).tolist()]} if at is not None else {}, note=notes[i] if notes is not None else "", **{**kw, **more})
        return [None if not np.isfinite(x) else round(float(x), 3) for x in v]

    for s in "RL":
        one = {}
        up = np.array(["hanging" in r[s] for r in rec])
        cov = M.coverage({"directions of view": (len(VIEWS_DEG), len(VIEWS_DEG))}, includes=[f"judged while the arm is raised {RAISED_DEG:g} degrees or more; {int(up.sum())} moments"])
        if up.any():
            v = [r[s]["hanging"][0] * 1000 if u else np.nan for r, u in zip(rec, up)]
            one["hanging_mm"] = row("shape.hanging", "No hanging tissue behind or below the armpit", v, "hanging", cov, side=s, region="back armpit fold and side of the trunk", unit="mm of bulge over 8 cm of outline",
                                    problem="a lobe of tissue bulges out of the outline between the waist and the raised arm",
                                    places=[r[s]["hanging"][1] if u else None for r, u in zip(rec, up)],
                                    notes=[f"seen {r[s]['hanging'][2]:+.0f} degrees from the side towards the back, arm raised {r[s]['raised']:.0f} degrees" if u and r[s]["hanging"][2] is not None else "" for r, u in zip(rec, up)])
        else:
            cl.add("shape.hanging", "No hanging tissue behind or below the armpit", "ok", cov, side=s, region="back armpit fold and side of the trunk", note="the arm is never raised far enough to judge")
        for part, shares in (("upper", UPPER), ("fore", FORE)):
            ks = [(s, part, f) for f in shares if (s, part, f) in C.standing]
            cov = M.coverage({"cross-sections": (len(ks), len(ks))}, excludes=[f"{PART[part]} at {f * 100:.0f} % of its length: joined to the trunk while standing" for f in shares if (s, part, f) not in ks],
                             includes=["cuts that run into the bent forearm are left out"] if part == "upper" else [])
            for j, key, title, prob, unit in ((0, "dent", "No dents in the outline", "the outline has a dent it does not have while standing", "mm deeper than standing"),
                                              (1, "edge", "No edges in the outline", "the outline has an edge, as if the limb were folded paper", "degrees more turn within 24 mm than standing")):
                k1 = 1000 if j == 0 else 1
                got = [max(((r["sections"][k][j] * k1, r["sections"][k][2 + j], k[2]) for k in ks if k in r["sections"]), key=lambda q: q[0], default=(np.nan, None, None)) for r in rec]
                one[f"{key}_{part}"] = row(f"shape.{key}.{part}", f"{title}: {PART[part]}", [max(g[0], 0) if np.isfinite(g[0]) else np.nan for g in got], key, cov, side=s, region=PART[part], unit=unit, problem=prob,
                                           places=[g[1] for g in got], notes=[f"at {g[2] * 100:.0f} % of the length of the {PART[part]}" if g[2] else "" for g in got])
        for part, (shares, lo, hi) in GIRTH.items():
            v = np.array([r["girth"].get((s, part), np.nan) for r in rec])
            n = int(np.isfinite(v).sum())
            cov = M.coverage({"places": (len(shares), len(shares))}, includes=[f"measured at {n} of {len(v)} moments; elsewhere the cut runs into the bent arm"])
            what = dict(side=s, region=PART[part], unit="% change of the girth", expected=f"{lo:g} to {hi:+g} %")
            if not n:
                cl.add(f"shape.girth.{part}", f"A tape round the {PART[part]} stays as long", "warn", cov, **what, **{**kw, "problem": "could not be measured: no closed cross-section was found here"})
                continue
            far = np.where(v < 0, v / lo, v / hi)
            i = int(np.nanargmax(far))
            cl.add(f"shape.girth.{part}", f"A tape round the {PART[part]} stays as long", "ok" if far[i] <= 1 else "warn" if far[i] <= 2 else "fail", cov, frame=times[i], value=v[i], limits=(lo, hi), problem="the limb gets thinner" if v[i] < 0 else "the limb gets thicker", **what, **kw)
            one[f"girth_{part}"] = [None if not np.isfinite(x) else round(float(x), 3) for x in v]
        straight = np.array([s in r["step"] for r in rec])
        cov = M.coverage({"directions round the arm": (8, 8)}, includes=[f"judged while the elbow bends less than {STRAIGHT_DEG:g} degrees; {int(straight.sum())} moments"])
        if straight.any():
            got = [r["step"].get(s) for r in rec]
            one["step_mm"] = row("shape.step.arm", "No step or notch along the nearly straight arm", [g[0] * 1000 if g else np.nan for g in got], "step", cov, side=s, region="upper arm, elbow and forearm",
                                 unit="mm deeper than standing", problem="the outline of the arm has a notch that it does not have while standing", places=[g[1] if g else None for g in got])
        else:
            cl.add("shape.step.arm", "No step or notch along the nearly straight arm", "ok", cov, side=s, region="upper arm, elbow and forearm", note="the elbow never comes near to straight")
        k = C.scale * 1.75 / 1.77
        want = (ULNA_MM + ELBOW_SKIN_MM) * k
        reach = np.array([r["elbow"][s][0] * 1000 for r in rec])
        one["elbow_mm"] = row("shape.elbow_point", "The point of the elbow stays where the ulna puts it", np.abs(reach - want), "elbow", M.coverage({"rays": (5, 5)}), side=s, region=NAMES["elbow"],
                              unit="mm away from one ulna and the skin over it", problem="the elbow turns about an axis that does not fit the bone, so its point sinks in or stands out", places=[r["elbow"][s][1] for r in rec],
                              notes=[f"skin {q:.0f} mm behind the axis, expected {want:.0f} mm; standing {C.reach0[s] * 1000:.0f} mm" for q in reach])
        for name in RELIEF:
            if (name, s) in rec[0]["relief"]:
                v = [r["relief"][(name, s)][0] * 100 for r in rec]
                one[f"relief_{name}"] = row(f"shape.relief.{name}", f"Muscle contour stays visible: {NAMES[name]}", v, "relief", M.coverage(), side=s, region=NAMES[name], unit="% of the standing contour left",
                                            problem="the contour of the muscle has been ironed out",
                                            notes=[f"standing contour {C.relief.groups[(name, s)][6] * 1000:.1f} mm, here {r['relief'][(name, s)][1]:.1f} mm; {r['relief'][(name, s)][2] * 100:.0f} % of the standing pattern" for r in rec])
        series[s] = one
    for key in [(PART[p], s) for p in ("upper", "fore") for s in "RL"] + [("waist", ""), ("neck", "")]:
        name, s = key
        if not any(key in r["volume"] for r in rec):             # a check that cannot be done must not look like one that was passed
            cl.add(f"shape.volume.{name.replace(' ', '_')}", f"Local volume stays the same: {name}", "warn", M.coverage(), side=s or None, region=name, problem="could not be measured: no closed cross-section was found here",
                   **kw)
            continue
        got = [r["volume"].get(key) for r in rec]
        v = np.array([g[0] if g else np.nan for g in got])
        lim = "volume_arm" if name == PART["upper"] else "volume"
        planes = {"waist": len(WAIST_M), "neck": len(NECK_M), PART["upper"]: len(UPPER), PART["fore"]: len(FORE)}[name]
        used = max(len(g[1]) for g in got if g)
        row(f"shape.volume.{name.replace(' ', '_')}", f"Local volume stays the same: {name}", np.abs(v), lim, M.coverage({"cross-sections": (used, planes)}), side=s or None, region=name, unit="% change",
            problem="flesh appears or disappears here",
            notes=[(f"{'more' if x > 0 else 'less'} than standing; single sections " + ", ".join(f"{p:+.1f} %" for p, _ in g[1])) if g else "" for x, g in zip(v, got)])
        series.setdefault("volume", {})[f"{name} {s}".strip()] = [round(float(x), 3) if np.isfinite(x) else None for x in v]
    return cl, series
