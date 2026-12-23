"""What a phone or a game engine plays: bones, four weights per vertex, a few corrective shapes with one curve each.

Authoring may use anything (elastic flesh, sliding skin, nine bone weights, fabric). None of that exists at runtime. This module
turns the finished surfaces into plain skinning plus shapes, and evaluates them exactly as a runtime does: bones are
interpolated on the sphere, shape weights along a straight line. Whatever the reduction to four weights loses is put into the
shapes, so nothing is lost at the authored frames and nothing at all in the standing pose.
"""
from __future__ import annotations

import numpy as np

from . import meshops as mo
from .deform import apply, rest_delta, skin_matrices
from .layers import distinct_frames, smooth_in_time


def strongest_weights(mesh, limit=4, still_bone=0):
    """(n, limit) bones and weights: the strongest ones, normalised. Unweighted vertices are tied to a bone that never moves."""
    k = min(limit, mesh.w.shape[1])
    o = np.argsort(-mesh.w, axis=1, kind="stable")[:, :k]
    b, w = np.take_along_axis(mesh.w_bone, o, 1), np.take_along_axis(mesh.w, o, 1)
    b, w = np.pad(b, ((0, 0), (0, limit - k))), np.pad(w, ((0, 0), (0, limit - k)))
    w = np.where(mesh.unweighted[:, None], np.eye(1, limit), w / np.maximum(w.sum(1), 1e-12)[:, None]).astype(np.float32)
    w = (w / w.sum(1, keepdims=True)).astype(np.float32)
    return np.where(mesh.unweighted[:, None], still_bone, np.where(w > 0, b, 0)).astype(np.int32), w


class RuntimeMesh:
    """One mesh as it is played. ``shapes`` (K, m, 3) move the vertices ``vertices``; ``turns`` do the same for the normals."""

    def __init__(self, name, role, base, tris, bones, weights, normals):
        self.name, self.role, self.base, self.tris, self.bones, self.weights, self.n0 = name, role, base, tris, bones, weights, normals
        self.vertices = self.normal_vertices = np.zeros(0, int)
        self.shapes = self.turns = np.zeros((0, 0, 3))
        self.curve = None                                      # (frames, K)
        self.report = {}

    def matrices(self, S):
        return np.einsum("vk,vkij->vij", self.weights.astype(float), S[self.bones])

    def at(self, t):
        a = int(np.floor(t))
        u = t - a
        return self.curve[a] if u < 1e-9 else self.curve[a] * (1 - u) + self.curve[a + 1] * u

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


def build_mesh(stage, mesh, reps, index, tolerance_mm=0.12, max_shapes=20, sigma=0.0, normal_tolerance_deg=0.5):
    """Reduce every distinct pose of one mesh of a finished case to a :class:`RuntimeMesh`."""
    base = stage.rest(mesh)
    still = stage.pkg.order.index(next(n for n in stage.pkg.order if stage.pkg.bones[n].parent is None))
    b, w = strongest_weights(mesh, 4, still)
    r = RuntimeMesh(mesh.name, mesh.role, base, mesh.tris, b, w, mo.vertex_normals(base, mesh.tris))
    n = len(reps)
    D, M, TN = [], [], []
    for f in reps:
        B = r.matrices(skin_matrices(stage.pkg, stage.pose(f)))
        X = stage.positions(f, mesh)
        D.append(rest_delta(B, X, base)[0])
        M.append(B[:, :, :3])
        TN.append(mo.vertex_normals(X, mesh.tris))
    D, TN = np.stack(D), np.stack(TN)
    if sigma:
        D = smooth_in_time(D, n, sigma)
    moved = np.where(np.abs(D).max(axis=(0, 2)) > 2e-6)[0]
    if not len(moved):
        r.curve = np.zeros((len(index), 0))
        r.report = {"mesh": mesh.name, "shapes": 0, "max_error_mm": 0.0, "distinct_poses": n}
        return r
    A = D[:, moved].reshape(n, -1)
    U, s, Vt = np.linalg.svd(A, full_matrices=False)
    for k in range(1, min(max_shapes, len(s)) + 1):
        E = (U[:, :k] * s[:k]) @ Vt[:k] - A
        err = np.linalg.norm(E.reshape(n, -1, 3), axis=2).max() * 1000
        if err < tolerance_mm:
            break
    W, V = U[:, :k] * s[:k], Vt[:k].reshape(k, -1, 3)
    m = np.abs(W).max(0)
    W, V = W / m, V * m[:, None, None]
    # leave out what no eye can see: vertices a shape moves by less than a hundredth of the tolerance
    r.vertices, r.shapes, r.curve = moved, np.where(np.linalg.norm(V, axis=2, keepdims=True) * 1000 < tolerance_mm / 60, 0, V).astype(np.float32).astype(float), W[np.array(index)].astype(np.float32).astype(float)
    # normals: the directions that end up right after skinning, as a second set of shapes on the same curves
    pin = np.linalg.pinv(r.curve[np.array(reps)])
    want = np.empty_like(TN)
    for i in range(n):
        q = np.linalg.solve(M[i] + 1e-9 * np.eye(3), TN[i][:, :, None])[:, :, 0]
        want[i] = q / np.maximum(np.linalg.norm(q, axis=1), 1e-30)[:, None]
    plain = np.stack([np.einsum("vij,vj->vi", M[i], r.n0) for i in range(n)])
    off = mo.angle_deg(plain.reshape(-1, 3), TN.reshape(-1, 3)).reshape(n, -1).max(0)
    nv = r.normal_vertices = np.where(off > normal_tolerance_deg)[0]
    if len(nv):
        r.turns = np.tensordot(pin, want[:, nv] - r.n0[nv], axes=(1, 0)).astype(np.float32).astype(float)
    ne = [mo.angle_deg(r.normals(f, skin_matrices(stage.pkg, stage.pose(f))), TN[i]) for i, f in enumerate(reps)]
    e = [np.linalg.norm(r.positions(f, skin_matrices(stage.pkg, stage.pose(f))) - stage.positions(f, mesh), axis=1).max() * 1000 for f in reps]
    r.report = {"mesh": mesh.name, "shapes": int(k), "vertices_with_shapes": int(len(moved)), "distinct_poses": n, "max_error_mm": round(float(max(e)), 4),
                "worst_frame": int(reps[int(np.argmax(e))]), "normal_error_deg_max": round(float(max(q.max() for q in ne)), 2),
                "normal_error_deg_p99": round(float(max(np.percentile(q, 99) for q in ne)), 3), "normal_error_without_shapes_deg_p99": round(float(np.percentile(off, 99)), 2),
                "vertices_reduced_to_four_bones": int((mesh.w > 0).sum(1).__gt__(4).sum())}
    return r


class Runtime:
    """All visible meshes of one case, ready to play."""

    def __init__(self, stage, **options):
        self.stage = stage
        self.reps, self.index = distinct_frames([np.concatenate([np.asarray(b[k])[:3].ravel() for k in sorted(b)]) for b in stage.bases])
        meshes = [stage.body] + [m for m in stage.pkg.meshes if m is not stage.body and m.role in ("garment", "footwear", "hair")]
        self.meshes = {m.name: build_mesh(stage, m, self.reps, self.index, **options) for m in meshes}

    def positions(self, t, name=None):
        return self.meshes[name or self.stage.body.name].positions(t, skin_matrices(self.stage.pkg, self.stage.pose(t)))

    def normals(self, t, name=None):
        return self.meshes[name or self.stage.body.name].normals(t, skin_matrices(self.stage.pkg, self.stage.pose(t)))
