"""Take fine dark lines that were painted into a skin picture out of it (lines "carved" by the picture, not by the shape).

    python3 tools/soften_picture.py PACKAGE MESH IN.png OUT.png --box X,X,Y,Y,Z,Z [--material 0] [--wide 0.016] [--fine 0.002] [--share 0.85] [--least 1.5] [--facing 0.1] [--report OUT.json]

Works on the body, not on the sheet: every dot of the picture inside the box (metres, standing model, soft edge of 25 mm) gets its place on the skin. The tone of the skin
round it (over ``--wide`` metres) is compared with its own (over ``--fine`` metres); where it is darker by more than ``--least`` of 255 it is lifted by ``--share``
of the difference, each colour for itself. Grain finer than ``--fine``, broad shading and light spots stay as they are. Pieces of the picture that lie apart on the
sheet but side by side on the body are treated as one. Only the picture changes, never the shape. ``--facing``: only skin that looks to the back at least this much.
Needs PIL and scipy. Private data: never committed. The report has no coordinates.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import meshops as mo              # noqa: E402
from hgpt_engine.deform import ModelPackage        # noqa: E402


def dots(P, T, uv, size):
    """(row, column, place on the body) of every dot of the picture that these triangles cover, with half a dot of margin."""
    h, w = size
    R, C, X = [], [], []
    for t, q in zip(T, uv):
        x, y = q[:, 0] * w - 0.5, (1 - q[:, 1]) * h - 0.5
        d = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0])
        if abs(d) < 1e-9:
            continue
        i, j = np.meshgrid(np.arange(max(int(np.floor(y.min())), 0), min(int(np.ceil(y.max())), h - 1) + 1), np.arange(max(int(np.floor(x.min())), 0), min(int(np.ceil(x.max())), w - 1) + 1), indexing="ij")
        a = ((j - x[0]) * (y[2] - y[0]) - (i - y[0]) * (x[2] - x[0])) / d
        b = ((x[1] - x[0]) * (i - y[0]) - (y[1] - y[0]) * (j - x[0])) / d
        e = 0.7 * max(np.ptp(x) + np.ptp(y), 1) / abs(d)
        m = (a > -e) & (b > -e) & (a + b < 1 + e)
        a, b = np.clip(a[m], 0, 1), np.clip(b[m], 0, 1)
        R.append(i[m])
        C.append(j[m])
        X.append(P[t[0]] + a[:, None] * (P[t[1]] - P[t[0]]) + b[:, None] * (P[t[2]] - P[t[0]]))
    R, C, X = np.concatenate(R), np.concatenate(C), np.vstack(X)
    _, k = np.unique(R.astype(np.int64) * w + C, return_index=True)
    return R[k], C[k], X[k]


def tones(X, V, fine, wide):
    """Mean colour over ``fine`` and tone of the surrounding skin over ``wide`` at every place; the darkest third of the surroundings does not count as skin tone."""
    from scipy.spatial import cKDTree
    cell = np.floor(X / (0.6 * fine)).astype(np.int64)
    _, g, n = np.unique(cell, axis=0, return_inverse=True, return_counts=True)
    g = g.ravel()
    mean = lambda q: np.stack([np.bincount(g, q[:, k]) / n for k in range(q.shape[1])], 1)
    Q, c = mean(X), mean(V)
    tree = cKDTree(Q)
    near = tree.query(Q, k=24)
    k = np.exp(-(near[0] / fine) ** 2) * n[near[1]]
    own = np.einsum("ij,ijk->ik", k, c[near[1]]) / k.sum(1)[:, None]
    pick = np.random.default_rng(0).permutation(len(Q))[:max(len(Q) // 6, 400)]
    d, i = cKDTree(Q[pick]).query(Q, k=min(160, len(pick)))
    light, w = own[pick][i], np.exp(-(d / (0.7 * wide)) ** 2)
    lum = light.sum(2)
    w = w * (lum >= np.percentile(lum, 34, axis=1)[:, None])
    around = np.einsum("ij,ijk->ik", w, light) / np.maximum(w.sum(1), 1e-12)[:, None]
    d, i = tree.query(X, k=6)
    w = np.exp(-(d / (0.6 * fine)) ** 2) + 1e-9
    w /= w.sum(1)[:, None]
    return np.einsum("ij,ijk->ik", w, own[i]), np.einsum("ij,ijk->ik", w, around[i])


def main(a):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    if Path(a[3]).exists():
        sys.exit(f"{a[3]} exists")
    pkg = ModelPackage(a[0])
    me = next(m for m in pkg.meshes if m.name == a[1])
    P, T = np.asarray(me.co, float), me.tris
    box = np.array([float(q) for q in opt["box"].split(",")]).reshape(3, 2)
    edge = 0.025
    N = mo.vertex_normals(P, T)
    c = P[T].mean(1)
    use = ((c > box[:, 0]) & (c < box[:, 1])).all(1) & (N[T].mean(1)[:, 1] > float(opt.get("facing", 0.1))) & (me.poly_mat[me.tri_poly] == int(opt.get("material", 0)))
    im = Image.open(a[2]).convert("RGB")
    A = np.asarray(im, float)
    r, k, X = dots(P, T[use], me.uv[me.tri_loops[use]], A.shape[:2])
    V = A[r, k]
    fine, wide, share, least = (float(opt.get(n, d)) for n, d in (("fine", 0.002), ("wide", 0.016), ("share", 0.85), ("least", 1.5)))
    own, around = tones(X, V, fine, wide)
    dark = around - own
    lift = np.maximum(dark - least, 0) * share * (dark.mean(1) > 0)[:, None]
    lift *= np.clip(np.minimum(X - box[:, 0], box[:, 1] - X).min(1) / edge, 0, 1)[:, None]
    A[r, k] = V + lift
    Image.fromarray(np.clip(np.round(A), 0, 255).astype(np.uint8)).save(a[3])
    rec = {"tool": "soften_picture", "dots_looked_at": int(len(r)), "dots_lifted": int((lift.mean(1) > 0.5).sum()), "darkest_line_before": round(float(np.percentile(dark.mean(1), 99.9)), 1),
           "after": round(float(np.percentile((dark - lift).mean(1), 99.9)), 1), "largest_lift": round(float(lift.max()), 1)}
    if "report" in opt:
        Path(opt["report"]).write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))


if __name__ == "__main__":
    main(sys.argv[1:])
