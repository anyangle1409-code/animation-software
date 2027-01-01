"""What a phone or a game engine plays: bones, four weights per vertex, a few corrective shapes with one curve each.

Authoring may use anything (elastic flesh, sliding skin, nine bone weights, fabric). None of that exists at runtime. This module
turns the finished surfaces into plain skinning plus shapes, and evaluates them exactly as a runtime does: bones are
interpolated on the sphere, shape weights along a straight line. Whatever the reduction to four weights loses is put into the
shapes, so nothing is lost at the authored frames and nothing at all in the standing pose.
"""
from __future__ import annotations

import json

import numpy as np

from . import meshops as mo
from .deform import apply, rest_delta, skin_matrices
from .layers import distinct_frames, smooth_in_time
from .parallel import Workers


def strongest_weights(mesh, limit=4, still_bone=0):
    """(n, limit) bones and weights: the strongest ones, normalised. Unweighted vertices are tied to a bone that never moves."""
    k = min(limit, mesh.w.shape[1])
    o = np.argsort(-mesh.w, axis=1, kind="stable")[:, :k]
    b, w = np.take_along_axis(mesh.w_bone, o, 1), np.take_along_axis(mesh.w, o, 1)
    b, w = np.pad(b, ((0, 0), (0, limit - k))), np.pad(w, ((0, 0), (0, limit - k)))
    w = np.where(mesh.unweighted[:, None], np.eye(1, limit), w / np.maximum(w.sum(1), 1e-12)[:, None]).astype(np.float32)
    w = (w / w.sum(1, keepdims=True)).astype(np.float32)
    return np.where(mesh.unweighted[:, None], still_bone, np.where(w > 0, b, 0)).astype(np.int32), w


def checked_weights(mesh, bones, weights):
    """Weights made outside the model for one movement: right size, never negative, sum one."""
    b, w = np.asarray(bones, np.int32), np.asarray(weights, np.float32)
    if b.shape != (len(mesh.w), 4) or w.shape != b.shape:
        raise ValueError(f"{mesh.name}: weights for {len(b)} vertices x {b.shape[-1]}, the mesh has {len(mesh.w)} x 4")
    if (w < 0).any() or np.abs(w.sum(1) - 1).max() > 1e-4:
        raise ValueError(f"{mesh.name}: weights must be positive and add up to one")
    return b, (w / w.sum(1, keepdims=True)).astype(np.float32)


class RuntimeMesh:
    """One mesh as it is played. ``shapes`` (K, m, 3) move the vertices ``vertices``; ``turns`` do the same for the normals."""

    def __init__(self, name, role, base, tris, bones, weights, normals):
        self.name, self.role, self.base, self.tris, self.bones, self.weights, self.n0 = name, role, base, tris, bones, weights, normals
        self.vertices = self.normal_vertices = np.zeros(0, int)
        self.shapes = self.turns = np.zeros((0, 0, 3))
        self.curve = np.zeros((1, 0))                          # (frames, K)
        self.rest_pairs, self.defect, self.report = set(), None, {}
        self.share = None                                      # see leave_out

    def matrices(self, S):
        return np.einsum("vk,vkij->vij", self.weights.astype(float), S[self.bones])

    def at(self, t):
        a = int(np.floor(t))
        u = t - a
        v = self.curve[a] if u < 1e-9 else self.curve[a] * (1 - u) + self.curve[a + 1] * u
        return v if self.share is None else v * self.share

    def leave_out(self, names=()):
        """Play without these named signs of life (:mod:`life`; they are the last shapes of the mesh); ``()`` plays all again. Returns what was found."""
        mine, k = self.report.get("life_shapes", []), self.curve.shape[1]
        found = [q for q in names if q in mine]
        self.share = np.ones(k) if found else None
        for q in found:
            self.share[k - len(mine) + mine.index(q)] = 0
        return found

    def shaped(self, t):
        X = self.base.copy()
        if len(self.vertices):
            X[self.vertices] += np.tensordot(self.at(t), self.shapes, axes=(0, 0))
        return X

    def positions(self, t, S):
        return apply(self.matrices(S), self.shaped(t))

    def normals(self, t, S):
        N = self.n0.copy()
        if len(self.normal_vertices):
            N[self.normal_vertices] += np.tensordot(self.at(t), self.turns, axes=(0, 0))
        N = np.einsum("vij,vj->vi", self.matrices(S)[:, :, :3], N)
        return N / np.maximum(np.linalg.norm(N, axis=1), 1e-30)[:, None]


def _crossing(r, X, sub):
    """Triangle pairs that cross in X, of which one belongs to ``sub``, without what already crosses in the model at rest."""
    p, _ = mo.intersecting_triangles(X, r.tris, subset=sub)
    D = r.defect[r.tris].any(1) if r.defect is not None else np.zeros(len(r.tris), bool)          # beside a source defect: no pose can cure it
    return [q for q in p.tolist() if tuple(sorted(q)) not in r.rest_pairs and not (D[q[0]] and D[q[1]])]


def _near(r, X, tris):
    """All triangles in the box around the triangles ``tris`` (a mask)."""
    lo, hi = X[r.tris].min(1), X[r.tris].max(1)
    return np.where((hi >= lo[tris].min(0)).all(1) & (lo <= hi[tris].max(0)).all(1))[0] if tris.any() else np.zeros(0, int)


def _moment(a):
    """Crossing skin of one played moment: (time, triangle pairs that do not already cross at rest)."""
    r, t, S = a
    X = r.positions(t, S)
    go = (np.linalg.norm(X - r.base, axis=1) > 1e-6)[r.tris].any(1)              # pairs that did not move are as they were at rest
    sub = _near(r, X, go)
    return t, _crossing(r, X, sub) if len(sub) else []


def _ease(a):
    """Mend one played moment where the surface crosses itself: displacement in the resting pose (vertices, values, pairs left).

    Every crossing spot is a patch of its own, so one that cannot be cured does not keep the others from being cured. Skin is parted like
    two surfaces that press on each other. A fabric's layers are first given back the arrangement they have at rest, in the smallest
    patch that is enough. What gets no better, or only by moving far, stays as it was and is reported.
    """
    from .skin_layer import SkinLayer, own_shape
    r, t, S, pairs = a
    X, E, M, n = r.positions(t, S), mo.edges_of(r.tris), r.matrices(S), len(r.base)
    pairs = np.array(pairs)
    around = lambda tri, rings: mo.grow(np.isin(np.arange(n), r.tris[np.ravel(tri)]), E, rings)
    spot = mo.pieces(around(pairs, EASE_RINGS), E)
    inside = spot[r.tris[pairs[:, 0], 0]]
    I, V, left = [], [], 0
    for k in np.unique(inside):
        mine, best = pairs[inside == k], None
        whole = np.where(spot == k)[0]
        ways = [("own", g) for g in OWN_SHAPE_RINGS] + [("part", None)]
        for way, rings in ways if r.role == "garment" else ways[-1:] + ways[:-1]:
            if way == "part":
                idx = whole
                y = SkinLayer.part(X, r.tris, idx, EASE, r.defect)[0]
            else:
                idx = np.where(around(mine, rings))[0]
                y = own_shape(r.base, X, r.tris, E, idx)
            far = np.linalg.norm(y - X[idx], axis=1).max()
            Y = X.copy()
            Y[idx] = y
            now = len(_crossing(r, Y, _near(r, Y, np.isin(r.tris, idx).any(1))))
            if far <= EASE_LIMIT_M and now < (len(mine) if best is None else best[0]):
                best = now, idx, y
            if best and best[0] == 0:
                break
        left += len(mine) if best is None else best[0]
        if best:
            idx, y = best[1:]
            I.append(idx)
            V.append(np.linalg.solve(M[idx][:, :, :3] + 1e-9 * np.eye(3), (y - X[idx])[:, :, None])[:, :, 0])
    return (t, np.concatenate(I), np.concatenate(V), left) if I else (t, np.zeros(0, int), np.zeros((0, 3)), left)


def _hem(a):
    """One spot of fabric given back its resting arrangement in every pose of the movement: (vertices, displacement per pose, pairs left, farthest move).

    Layers of cloth that lie on each other (a rolled hem, a seam) and pass through each other in one pose are close to it in the poses before and after.
    The same patch gets its own shape everywhere, so nothing jumps in time.
    """
    from .skin_layer import own_shape
    r, poses, idx = a
    E, V, left, far = mo.edges_of(r.tris), [], 0, 0.0
    beside = np.isin(r.tris, idx).any(1)
    for t, S in poses:
        X, M = r.positions(t, S), r.matrices(S)[idx][:, :, :3]
        y = own_shape(r.base, X, r.tris, E, idx)
        V.append(np.linalg.solve(M + 1e-9 * np.eye(3), (y - X[idx])[:, :, None])[:, :, 0])
        far = max(far, float(np.linalg.norm(y - X[idx], axis=1).max()))
        X[idx] = y
        left += len(_crossing(r, X, _near(r, X, beside)))
    return idx, np.stack(V), left, far


def _whole_patches(fixes, reps, index, order, shape, E):
    """The repairs of single moments put together, for every pose: displacement per pose and vertex.

    A repair is right as a whole only. So every place of a pose takes one repair and not a mixture: its own, else that of the half moment beside it,
    else, softer, that of the poses before and after.
    """
    n, C = len(reps), np.zeros(shape)
    own = [[] for _ in range(n)]
    for t, i, d, _ in fixes:
        if not len(i):
            continue
        mask, D = np.zeros(shape[1], bool), np.zeros(shape[1:])
        mask[i], D[i] = True, d
        spot = mo.pieces(mask, E)
        for k in np.unique(spot[mask]):
            v = np.where(spot == k)[0]
            for f in {int(np.floor(t)), int(np.ceil(t))}:                        # a half moment is mended from both sides
                own[order.get(f, index[f])].append((0 if f == t else 1, -float(np.abs(D[v]).max()), v, D[v]))
    for k in range(n):
        near = [(2 + q, w, v, d * u) for q, u in ((1, 0.6), (2, 0.25)) for j in (k - q, k + q) if 0 <= j < n for _, w, v, d in own[j]]
        taken = np.zeros(shape[1], bool)
        for _, _, v, d in sorted(own[k] + near, key=lambda c: c[:2]):
            if not taken[v].any():
                C[k, v], taken[v] = d, True
    return C


OWN_SHAPE_RINGS = (2, 3, 4, 6)
EASE_RINGS, EASE_LIMIT_M = 7, 0.008
EASE = {"bend_mm": 1.2, "bend_open_mm": 1.2, "membrane_mm": 0.8, "slide_mm": 4.0, "contact_gap_mm": 0.35, "crease_mm": 2.0, "iterations": 40}
OPTIONS = {"tolerance_mm": 0.15, "max_shapes": 20, "sigma": 1.1, "normal_tolerance_deg": 0.5, "max_normal_shapes": 6, "rounds": 3, "workers": 4}


def _compress(D, tolerance_mm, max_shapes):
    """Few shapes with one weight per pose each that reproduce all rest-space displacements D (poses, vertices, 3)."""
    n = len(D)
    moved = np.where(np.abs(D).max(axis=(0, 2)) > 2e-6)[0]
    if not len(moved):
        return moved, np.zeros((0, 0, 3)), np.zeros((n, 0))
    A = D[:, moved].reshape(n, -1)
    U, s, Vt = np.linalg.svd(A, full_matrices=False)
    for k in range(1, min(max_shapes, len(s)) + 1):
        if np.linalg.norm(((U[:, :k] * s[:k]) @ Vt[:k] - A).reshape(n, -1, 3), axis=2).max() * 1000 < tolerance_mm:
            break
    W, V = U[:, :k] * s[:k], Vt[:k].reshape(k, -1, 3)
    m = np.abs(W).max(0)
    W, V = W / m, V * m[:, None, None]
    # what no eye can see is left out: a shape is zero where it moves a vertex by less than a sixtieth of the tolerance
    V = np.where(np.linalg.norm(V, axis=2, keepdims=True) * 1000 < tolerance_mm / 60, 0, V)
    return moved, V.astype(np.float32).astype(float), W.astype(np.float32).astype(float)


def runs_round(index, n):
    """Does the last of ``n`` distinct poses lead straight to the first (True), or does the movement go back the way it came (False)?"""
    q = np.asarray(index)
    return n > 2 and bool(((q[:-1] == n - 1) & (q[1:] == 0)).any())


def within_unit_range(curve, shapes, turns):
    """The same movement with every shape weight between 0 and 1: (curve, shapes, turns), exactly the same surface at every moment.

    The file format allows any weight, but some programs cut off what lies outside 0..1 (Blender's importer does, from the second key on), and the
    surface is then torn. A weight that would become negative is raised by a constant; what that adds is taken away by one extra shape that is always on.
    """
    lo = np.minimum(curve.min(0), 0) if curve.size else np.zeros(0)
    if (lo < -1e-9).any():
        one = lambda V: np.tensordot(lo, V, axes=(0, 0))[None]
        curve, shapes = np.column_stack([curve - lo, np.ones(len(curve))]), np.concatenate([shapes, one(shapes)])
        turns = np.concatenate([turns, one(turns)]) if len(turns) else turns
    m = np.maximum(curve.max(0), 0) if curve.size else np.zeros(0)
    m = np.where(m > 0, m, 1.0)
    return np.clip(curve / m, 0, 1), shapes * m[:, None, None], turns * m[:, None, None] if len(turns) else turns


def rest_light(mesh, base):
    """(light directions of the standing model, those that follow from the surface alone). They differ only where a piece brings its own on purpose
    (``own_light`` in the package): hair whose border takes over the light of the scalp, so that no line shows where it comes out of the skin."""
    plain = mo.vertex_normals(base, mesh.tris)
    if not getattr(mesh, "own_light", False):
        return plain, plain
    N = np.stack([np.bincount(mesh.tris.ravel(), mesh.corner_normals[mesh.tri_loops.ravel(), ax], minlength=len(base)) for ax in range(3)], 1)
    length = np.linalg.norm(N, axis=1)
    return np.where(length[:, None] > 1e-9, N / np.maximum(length, 1e-30)[:, None], plain), plain


def build_mesh(stage, mesh, reps, index, options=None, weights=None):
    """Reduce every distinct pose of one mesh of a finished case to a :class:`RuntimeMesh`.

    ``weights``: (bones, weights), four per vertex, made for this movement (see ``compact.py``); without them the strongest four of the
    model are used.

    The solved surfaces are made steady over time, written as shapes, and then examined as they will be played, between the frames as
    well: wherever the played skin still crosses itself it is parted locally and the shapes are made again.
    """
    o = {**OPTIONS, **(options or {})}
    base, n = stage.rest(mesh), len(reps)
    still = stage.pkg.order.index(next(q for q in stage.pkg.order if stage.pkg.bones[q].parent is None))
    b, w = strongest_weights(stage.weighted(mesh), 4, still) if weights is None else checked_weights(mesh, *weights)
    light, plain = rest_light(mesh, base)
    r = RuntimeMesh(mesh.name, mesh.role, base, mesh.tris, b, w, light)
    S = {t: skin_matrices(stage.pkg, stage.pose(t)) for f in reps for t in (f, f + 0.5) if t <= stage.n - 1}
    D, want = [], []
    for f in reps:
        X = stage.positions(f, mesh)
        want.append(X)
        D.append(rest_delta(r.matrices(S[f]), X, base)[0])
    raw = np.stack(D)
    D = smooth_in_time(raw, n, o["sigma"], runs_round(index, n))
    r.report = {"mesh": mesh.name, "distinct_poses": n, "vertices_reduced_to_four_bones": int(((mesh.w > 0).sum(1) > 4).sum())}
    idx = np.array(index)
    r.vertices, r.shapes, W = _compress(D, o["tolerance_mm"], o["max_shapes"])
    r.curve = W[idx]
    solid = len(r.vertices) and mesh.role in ("body", "garment")                                     # surfaces that must not pass through themselves
    if solid:
        r.rest_pairs, r.defect = mo.source_crossings(base, mesh.tris, mesh.edges)
    log = []
    if solid and o["rounds"]:
        order, E = {f: i for i, f in enumerate(reps)}, mo.edges_of(mesh.tris)
        moments, best = sorted(S), None
        with Workers(o["workers"]) as ex:
            for turn in range(o["rounds"] + 1):
                bad = [q for q in ex.map(_moment, [(r, t, S[t]) for t in moments]) if q[1]]
                log.append({"moments_with_crossings": len(bad), "most_pairs": max([len(p) for _, p in bad], default=0)})
                total = sum(len(p) for _, p in bad)
                if best is None or total < best[0]:
                    best = total, D, (r.vertices, r.shapes, W)
                if not bad or turn == o["rounds"]:
                    break
                C = np.zeros_like(D)
                if mesh.role == "garment" and turn == 0:                         # fabric: the same patches in every pose
                    hit = np.isin(np.arange(len(base)), mesh.tris[np.concatenate([np.ravel(p) for _, p in bad])])
                    spot = mo.pieces(mo.grow(hit, E, max(OWN_SHAPE_RINGS) + 1), E)
                    jobs = [(r, [(f, S[f]) for f in reps], np.where(mo.grow(hit & (spot == k), E, g))[0]) for k in np.unique(spot[hit]) for g in OWN_SHAPE_RINGS]
                    tried = {}
                    for job, (i, d, left, far) in zip(jobs, ex.map(_hem, jobs)):
                        if far <= EASE_LIMIT_M:
                            tried.setdefault(spot[i[0]], []).append((left, len(i), i, d))
                    for ways in tried.values():
                        _, _, i, d = min(ways, key=lambda w: w[:2])
                        C[:, i] = d
                else:
                    C = _whole_patches(list(ex.map(_ease, [(r, t, S[t], p) for t, p in bad])), reps, idx, order, D.shape, E)
                D = D + C
                r.vertices, r.shapes, W = _compress(D, o["tolerance_mm"], o["max_shapes"])
                r.curve = W[idx]
        D, (r.vertices, r.shapes, W) = best[1:]
        r.curve = W[idx]
        r.report["crossings_while_played"], r.report["crossings_left"] = log, best[0]
    # normals: the directions that end up right after skinning, as a second set of shapes on the same curves; where those curves are
    # not enough (a surface that only bends with the bones, for example), a few curves of their own that move no vertex
    N, M, played = [], [], [r.positions(f, S[f]) for f in reps]
    for f, X in zip(reps, played):
        N.append(mo.vertex_normals(X, mesh.tris))
        M.append(r.matrices(S[f])[:, :, :3])
        if light is not plain:                                                   # what the piece added on purpose keeps its place on the turned surface
            as_it_bends = np.einsum("vij,vj->vi", M[-1], plain)
            N[-1] = np.einsum("vij,vj->vi", M[-1], light) + N[-1] - as_it_bends / np.maximum(np.linalg.norm(as_it_bends, axis=1, keepdims=True), 1e-30)
            N[-1] /= np.maximum(np.linalg.norm(N[-1], axis=1, keepdims=True), 1e-30)
    q = np.stack([np.linalg.solve(m + 1e-9 * np.eye(3), v[:, :, None])[:, :, 0] for m, v in zip(M, N)])
    q /= np.maximum(np.linalg.norm(q, axis=2, keepdims=True), 1e-30)
    off = np.stack([mo.angle_deg(np.einsum("vij,vj->vi", m, r.n0), v) for m, v in zip(M, N)])
    nv = r.normal_vertices = np.where(off.max(0) > o["normal_tolerance_deg"])[0]
    only = 0
    if len(nv):
        want_turn = q[:, nv] - r.n0[nv]
        r.turns = np.tensordot(np.linalg.pinv(W), want_turn, axes=(1, 0)) if W.shape[1] else np.zeros((0, len(nv), 3))
        U, s, Vt = np.linalg.svd((want_turn - np.tensordot(W, r.turns, axes=(1, 0))).reshape(n, -1), full_matrices=False)
        K = W.shape[1]
        for only in range(min(o["max_normal_shapes"], len(s)) + 1):
            if only:
                m = max(np.abs(U[:, only - 1]).max(), 1e-12)
                W = np.column_stack([W, U[:, only - 1] / m])
                r.turns = np.concatenate([r.turns, (Vt[only - 1] * s[only - 1] * m).reshape(1, -1, 3)])
            r.turns = r.turns.astype(np.float32).astype(float)
            r.curve = W[idx]
            r.shapes = np.concatenate([r.shapes[:K], np.zeros((only, len(r.vertices), 3))])
            ne = np.stack([mo.angle_deg(r.normals(f, S[f]), v) for f, v in zip(reps, N)])
            if np.percentile(ne, 99, axis=1).max() < o["normal_tolerance_deg"]:
                break
    r.curve, r.shapes, r.turns = within_unit_range(r.curve, r.shapes, r.turns)
    ne = np.stack([mo.angle_deg(r.normals(f, S[f]), v) for f, v in zip(reps, N)])
    e = np.stack([np.linalg.norm(r.positions(f, S[f]) - c, axis=1) for f, c in zip(reps, want)]) * 1000
    r.report.update({"shapes": len(r.shapes), "of_these_for_light_only": only, "vertices_with_shapes": int(len(r.vertices)), "from_solved_surface_mm_max": round(float(e.max()), 3), "from_solved_surface_mm_p99_9": round(float(np.percentile(e, 99.9)), 3),
                     "worst_frame": int(reps[int(e.max(1).argmax())]), "normal_error_deg_max": round(float(ne.max()), 2), "normal_error_deg_p99": round(float(np.percentile(ne, 99)), 3),
                     "normal_error_without_normal_shapes_deg_p99": round(float(np.percentile(off.max(0), 99)), 2)})
    return r


class Runtime:
    """The visible meshes of one case, ready to play."""

    def __init__(self, meshes, info=None):
        self.meshes, self.info = {m.name: m for m in meshes}, info or {}

    @classmethod
    def build(cls, stage, names=None, options=None, weights=None):
        reps, index = distinct_frames([np.concatenate([np.asarray(b[k])[:3].ravel() for k in sorted(b)]) for b in stage.bases])
        todo = [m for m in stage.pkg.meshes if (m is stage.body or m.role in ("garment", "footwear", "hair")) and (names is None or m.name in names)]
        return cls([build_mesh(stage, m, reps, index, options, (weights or {}).get(m.name)) for m in todo], {"options": {**OPTIONS, **(options or {})}, "distinct_poses": len(reps)})

    def save(self, path):
        z = {"info": json.dumps({**self.info, "meshes": [{"name": m.name, "role": m.role, "report": m.report} for m in self.meshes.values()]})}
        for k, m in enumerate(self.meshes.values()):
            for q in FIELDS:
                v = getattr(m, q)
                z[f"m{k}_{q}"] = v.astype(np.float32) if v.dtype.kind == "f" and q != "base" else v
        np.savez_compressed(path, **z)

    @classmethod
    def load(cls, path):
        z = np.load(path, allow_pickle=False)
        info = json.loads(str(z["info"]))
        out = []
        for k, q in enumerate(info.pop("meshes")):
            g = {f: z[f"m{k}_{f}"] for f in FIELDS}
            m = RuntimeMesh(q["name"], q["role"], g["base"].astype(float), g["tris"], g["bones"], g["weights"], g["n0"].astype(float))
            m.vertices, m.normal_vertices, m.shapes, m.turns, m.curve = g["vertices"], g["normal_vertices"], g["shapes"].astype(float), g["turns"].astype(float), g["curve"].astype(float)
            m.report = q["report"]
            out.append(m)
        return cls(out, info)


FIELDS = ("base", "tris", "bones", "weights", "n0", "vertices", "normal_vertices", "shapes", "turns", "curve")
