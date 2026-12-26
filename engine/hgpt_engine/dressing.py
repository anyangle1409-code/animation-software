"""Clothes that come without bone weights, or that were fitted to another standing form of the same body.

Model files hold clothes in different ways: some follow the skeleton like the skin, others are bound to the surface of the body and carry no weights at all. The engine
wants one thing: the garment standing on the standing body it works with, with weights that carry it along. Both come from the skin under the garment, point by point:

* :class:`Binding` remembers over which place of which triangle every point of the garment lies, and how far off;
* ``carry`` puts it over the same places of the same body in another form (both forms must have the same points and triangles);
* ``weights`` gives it the weights of the skin there;
* :func:`change_clothes` writes a copy of the model that wears it.

The garment is then *worn* by :mod:`garment`, which keeps it outside the moving skin.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import meshops as mo

NEIGHBOURS = 8                       # triangles whose turning is averaged, so that a small triangle cannot tilt a hem


def _frames(B, tris):
    a, b = B[tris[:, 1]] - B[tris[:, 0]], B[tris[:, 2]] - B[tris[:, 0]]
    n = np.cross(a, b)
    n = n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    return np.stack([a, b, n * np.sqrt(np.maximum(np.linalg.norm(np.cross(a, b), axis=1), 1e-18))[:, None]], axis=2)


def _rotation(M):
    U, _, V = np.linalg.svd(M)
    U = U.copy()
    U[:, :, 2] *= np.sign(np.linalg.det(U @ V))[:, None]
    return U @ V


def body_turn(A, B, tris):
    """How every triangle has turned between two forms of the body (rotations)."""
    return _rotation(_frames(B, tris) @ np.linalg.inv(_frames(A, tris)))


class Binding:
    def __init__(self, G, B, tris):
        """``G`` garment and ``B`` body, both standing in the form in which they fit each other."""
        self.tris, self.B, self.G = np.asarray(tris), np.asarray(B, float), np.asarray(G, float)
        _, q, _, t = mo.SurfaceDistance(self.B, self.tris, k=16).query(self.G)
        self.t, self.off = t, self.G - q
        T = self.tris[t]
        A = np.stack([self.B[T[:, k]] for k in range(3)], axis=2)                 # q = A b
        self.b = np.clip(np.stack([np.linalg.lstsq(np.vstack([A[i], np.ones(3)]), np.r_[q[i], 1.0], rcond=None)[0] for i in range(len(q))]), 0, 1)
        self.b /= self.b.sum(1, keepdims=True)
        mid = self.B[self.tris].mean(1)
        near = np.unique(T)
        few = np.where(np.isin(self.tris, near).any(1))[0]
        self.few, self.mid = few, mid[few]

    def carry(self, B2):
        """The garment over the same places of the body in its other form."""
        B2 = np.asarray(B2, float)
        R = body_turn(self.B, B2, self.tris[self.few])
        out = np.empty_like(self.G)
        q = np.einsum("ik,ikd->id", self.b, B2[self.tris[self.t]])
        for s in range(0, len(self.G), 2000):
            e = slice(s, min(s + 2000, len(self.G)))
            d = np.linalg.norm(self.mid[None] - (self.G[e] - self.off[e])[:, None], axis=2)
            i = np.argpartition(d, NEIGHBOURS, axis=1)[:, :NEIGHBOURS]
            w = 1.0 / (np.take_along_axis(d, i, 1) + 0.002)
            M = _rotation(np.einsum("ik,ikab->iab", w / w.sum(1, keepdims=True), R[i]))
            out[e] = q[e] + np.einsum("iab,ib->ia", M, self.off[e])
        return out

    def weights(self, bone, w, keep=4):
        """(bones, weights) for the garment from the skin's own (points, k) tables: the strongest ``keep``, summing to one."""
        n = int(bone.max()) + 1
        W = np.zeros((len(self.t), n))
        for k in range(3):
            v = self.tris[self.t][:, k]
            for j in range(bone.shape[1]):
                np.add.at(W, (np.arange(len(v)), bone[v, j]), self.b[:, k] * w[v, j])
        top = np.argsort(-W, axis=1, kind="stable")[:, :keep]
        x = np.take_along_axis(W, top, 1)
        return top.astype(np.int32), x / x.sum(1, keepdims=True)


def change_clothes(package, out, source, name, places, bones, weights, instead_of=None, what=""):
    """A copy of ``package`` in which the garment ``name`` of the package ``source`` is worn at ``places`` with the given bone weights, instead of another garment
    (its place in the file is taken) or as one more mesh. The model that is copied and the source stay untouched."""
    package, out, source = Path(package), Path(out), Path(source)
    if out.exists():
        raise FileExistsError(f"{out} exists already; a checkpoint is never overwritten")
    meta, src = json.loads((package / "package.json").read_text()), json.loads((source / "package.json").read_text())
    with np.load(package / "package.npz") as z:
        A = {k: z[k] for k in z.files}
    rec = dict(next(m for m in src["meshes"] if m["name"] == name))
    old = next((i for i, m in enumerate(meta["meshes"]) if m["name"] == instead_of), None)
    if instead_of and old is None:
        raise KeyError(instead_of)
    if any(m["name"] == name for m in meta["meshes"]):
        raise ValueError(f"{name} is worn already")
    slot = meta["meshes"][old]["index"] if instead_of else max(m["index"] for m in meta["meshes"]) + 1
    A = {k: v for k, v in A.items() if not k.startswith(f"m{slot}_")}
    with np.load(source / "package.npz") as z:
        A |= {f"m{slot}_{k.split('_', 1)[1]}": z[k] for k in z.files if k.startswith(f"m{rec['index']}_") and not k.split("_", 1)[1].startswith(("w_", "k"))}
    if len(places) != len(A[f"m{slot}_co"]):
        raise ValueError(f"{len(places)} places for {len(A[f'm{slot}_co'])} points")
    names = [b["name"] for b in meta["bones"]]
    used = sorted(set(np.asarray(bones)[np.asarray(weights) > 0].ravel().tolist()))
    keep = np.asarray(weights) > 0
    A |= {f"m{slot}_co": np.asarray(places, A[f"m{slot}_co"].dtype), f"m{slot}_w_start": np.r_[0, np.cumsum(keep.sum(1))].astype(np.int64),
          f"m{slot}_w_group": np.searchsorted(used, np.asarray(bones)[keep]).astype(np.int32), f"m{slot}_w_val": np.asarray(weights)[keep].astype(np.float32)}
    A.pop(f"m{slot}_corner_normals", None)                       # they belong to the shape the garment had before
    rec |= {"index": slot, "vertex_groups": [names[i] for i in used], "shape_keys": None, "modifiers": [], "custom_normals": False}
    meta["meshes"] = [rec if i == old else m for i, m in enumerate(meta["meshes"])] + ([] if instead_of else [rec])
    meta["changed_clothes"] = {"garment": name, "instead_of": instead_of, "from_sha256": src.get("source_sha256"), "what": what}
    out.mkdir(parents=True)
    for f in package.iterdir():                                  # repairs and folds of the body belong to it whatever it wears
        if f.name not in ("package.json", "package.npz") and f.is_file():
            (out / f.name).write_bytes(f.read_bytes())
    np.savez(out / "package.npz", **A)
    (out / "package.json").write_text(json.dumps(meta, indent=1))
    return out
