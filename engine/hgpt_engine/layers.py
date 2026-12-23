"""From solved shapes to a runtime layer: corrective shapes in the resting pose plus one weight curve each.

The solver's result is a set of posed surfaces. A game-style runtime can only do "add shapes, then skin
with bones", so every posed surface is taken back through the skinning into the resting pose. The
differences there are smooth over time, and a handful of shapes reproduces all of them.

What replaces what: where the solved flesh owns a vertex (weight 1) the model's own corrective keys no
longer influence it, because the stored difference already ends exactly on the solved surface. Where it
owns nothing (weight 0) the model's keys act unchanged. In between both are blended. ``ownership_of_keys``
reports this per key, so that nothing is replaced silently.
"""
from __future__ import annotations

import numpy as np

from .deform import apply, blend_matrices, rest_delta, skin_matrices


class TissueResult:
    """The solved surfaces of one or both sides (files written by tools/solve_tissue.py)."""

    def __init__(self, files):
        self.side = {}
        for s, p in files.items():
            z = np.load(p, allow_pickle=True)
            self.side[s] = {k: z[k] for k in z.files}

    def rep(self, s, f):
        r = self.side[s]
        return int(np.where(r["frames"] == r["rep_of_frame"][int(f)])[0][0])

    def owned(self, mesh_name, body_name):
        """[(side, vertex indices, weights, positions (poses, k, 3))] for one mesh."""
        out = []
        for s, r in self.side.items():
            if mesh_name == body_name:
                out.append((s, r["idx"], r["w"], r["P"]))
            else:
                for k in r:
                    if k.endswith("_name") and str(r[k]) == mesh_name:
                        g = k[:-5]
                        out.append((s, r[g + "_idx"], r[g + "_w"], r[g + "_P"]))
        return out

    def blend(self, mesh_name, body_name, X, f):
        """Hand the owned vertices of the rig's result X over to the solved surface of frame f."""
        X = X.copy()
        for s, i, w, P in self.owned(mesh_name, body_name):
            X[i] = X[i] * (1 - w[:, None]) + P[self.rep(s, f)] * w[:, None]
        return X


class HandShapes:
    """The closed hand of one or both sides (files written by tools/generate_motion.py): one constant shape that rides on the hand bone."""

    def __init__(self, files, sk):
        self.side = {}
        for s, p in files.items():
            z = np.load(p, allow_pickle=True)
            b = sk.side_bone("hand", s)
            self.side[s] = {"bone": b, "inv": np.linalg.inv(sk.bones[b].rest), "idx": z["idx"], "w": z["w"], "P": z["P"].astype(float)}

    def blend(self, mesh_name, body_name, X, pose):
        if mesh_name != body_name:
            return X
        X = X.copy()
        for h in self.side.values():
            D = pose[h["bone"]] @ h["inv"]
            i, w = h["idx"], h["w"][:, None]
            X[i] = X[i] * (1 - w) + (h["P"] @ D[:3, :3].T + D[:3, 3]) * w
        return X


class GarmentResult:
    """Clothes fitted to the solved skin (file written by tools/fit_garments.py)."""

    def __init__(self, path):
        z = np.load(path, allow_pickle=True)
        self.P = {str(z[k]): z[k[:-5] + "_P"] for k in z.files if k.endswith("_name")}
        self.names, self.hide = list(self.P), z["hide"]
        self.reps, self.rep_of_frame = z["reps"], z["rep_of_frame"]

    def at(self, name, f):
        return self.P[name][int(np.where(self.reps == self.rep_of_frame[int(f)])[0][0])].astype(float)

    def positions(self, name, t):
        a = int(np.floor(t))
        u = t - a
        return self.at(name, a) if u < 1e-9 else self.at(name, a) * (1 - u) + self.at(name, a + 1) * u


def smooth_in_time(D, period_frames, sigma=1.1):
    """Gaussian smoothing over consecutive poses, exact for straight-line change; the ends are held (rests of the press)."""
    if sigma <= 0 or len(D) < 3:
        return D
    r = int(np.ceil(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    n = len(D)
    # D holds rack ... lockout; the lift is mirrored in time by the lowering, so reflect at both ends
    idx = np.arange(-r, n + r)
    idx = np.abs(idx)
    idx = np.where(idx > n - 1, 2 * (n - 1) - idx, idx)
    E = D[idx]
    return np.stack([np.tensordot(k, E[i:i + 2 * r + 1], axes=(0, 0)) for i in range(n)])


class RuntimeLayer:
    """Corrective shapes (components, vertices, 3) with weights per frame for one mesh."""

    def __init__(self, vertices, shapes, weights, error_mm):
        self.vertices, self.shapes, self.weights, self.error_mm = vertices, shapes, weights, error_mm

    def delta(self, f, n):
        w = self.at(f)
        out = np.zeros((n, 3))
        out[self.vertices] = np.tensordot(w, self.shapes, axes=(0, 0))
        return out

    def at(self, f):
        """Weights at a (fractional) frame, linear between frames, as a runtime plays them."""
        a = int(np.floor(f))
        u = f - a
        if u < 1e-9:
            return self.weights[a]
        return self.weights[a] * (1 - u) + self.weights[a + 1] * u


def distinct_frames(arrays, tol=1e-9):
    """(representative frame indices, index of the representative for every frame) for a list of flat arrays."""
    reps, idx, seen = [], [], {}
    for f, a in enumerate(arrays):
        k = np.round(np.asarray(a, float).ravel() / tol).astype(np.int64).tobytes()
        if k not in seen:
            seen[k] = len(reps)
            reps.append(f)
        idx.append(seen[k])
    return reps, idx


def build_layer(mesh, evaluator, pkg, bases, tissue, body_name, tolerance_mm=0.15, max_shapes=24, sigma=1.1, hands=None, garments=None):
    """Compress model keys + solved flesh of one mesh into a :class:`RuntimeLayer`.

    Returns the layer and a report with the largest remaining error over every frame.
    """
    co = mesh.with_keys(evaluator.static_values(mesh))
    flat = [np.concatenate([np.asarray(b[k])[:3].ravel() for k in sorted(b)]) for b in bases]
    reps, index = distinct_frames(flat)
    # poses in the order of the lift, so that smoothing in time means something
    D, B = [], []
    for f in reps:
        P = evaluator.pose(bases[f])
        S = blend_matrices(mesh, skin_matrices(pkg, P))
        keyed = mesh.with_keys(evaluator.key_values(mesh, P))
        X = apply(S, keyed)
        if tissue is not None:
            X = tissue.blend(mesh.name, body_name, X, f)
        if hands is not None:
            X = hands.blend(mesh.name, body_name, X, P)
        if garments is not None and mesh.name in garments.names:
            X = garments.at(mesh.name, f)
        D.append(rest_delta(S, X, co)[0])
        B.append(S)
    D = np.stack(D)
    raw = D
    D = smooth_in_time(D, len(reps), sigma)
    moved = np.where(np.abs(D).max(axis=(0, 2)) > 2e-6)[0]
    if not len(moved):
        return RuntimeLayer(moved, np.zeros((0, 0, 3)), np.zeros((len(bases), 0)), 0.0), {"shapes": 0, "max_error_mm": 0.0}
    M = D[:, moved].reshape(len(reps), -1)
    U, s, Vt = np.linalg.svd(M, full_matrices=False)
    for k in range(1, min(max_shapes, len(s)) + 1):
        R = (U[:, :k] * s[:k]) @ Vt[:k] - M
        err = np.linalg.norm(R.reshape(len(reps), -1, 3), axis=2).max() * 1000
        if err < tolerance_mm:
            break
    W, V = U[:, :k] * s[:k], Vt[:k].reshape(k, -1, 3)
    # sensible units: every shape's largest displacement-carrying weight is 1
    m = np.abs(W).max(0)
    W, V = W / m, V * m[:, None, None]
    layer = RuntimeLayer(moved, V, W[np.array(index)], float(err))
    rep = {"shapes": int(k), "vertices": int(len(moved)), "max_error_mm": round(float(err), 4), "distinct_poses": len(reps),
           "smoothing_moved_mm_max": round(float(np.linalg.norm(D - raw, axis=2).max() * 1000), 3),
           "smoothing_moved_mm_p99_9": round(float(np.percentile(np.linalg.norm(D - raw, axis=2)[:, moved] * 1000, 99.9)), 3)}
    return layer, rep


def ownership_of_keys(mesh, tissue, body_name):
    """Per corrective key of the model: how much of its displacement acts outside the solved flesh (0..1)."""
    w = np.zeros(mesh.n)
    for _, i, q, _ in tissue.owned(mesh.name, body_name):
        w[i] = np.maximum(w[i], q)
    out = {}
    base = mesh.with_keys({})
    for k in mesh.keys:
        name = k["name"] if isinstance(k, dict) else k
        d = np.linalg.norm(mesh.with_keys({name: 1.0}) - base, axis=1)
        e = float((d ** 2).sum())
        if e <= 0:
            continue
        out[name] = {"left_to_the_model": round(float(((d * (1 - w)) ** 2).sum() / e), 4),
                     "max_displacement_mm": round(float(d.max() * 1000), 2),
                     "max_outside_mm": round(float((d * (1 - w)).max() * 1000), 2)}
    return out
