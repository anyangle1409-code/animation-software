"""Take away colour steps in a skin picture where its separate pieces meet on the body.

    python3 tools/mend_picture.py PACKAGE MESH IN.png OUT.png [--material 0] [--near BONE,BONE:0.22] [--step 9] [--reach 0.035] [--leave x,y,z:R;x,y,z:R]
        [--original OLD.png]

A picture made for a standing figure has never been seen under the arm: its pieces there differ in colour, with hard edges between them. The places are found by
measuring (the same point of the body has a different colour in two pieces, by more than STEP of 255). Around them, over REACH metres, the colour is worked out
anew: smooth over the body's surface, fixed to the untouched skin around it, with the fine grain of the old picture kept. Only the picture changes, never the shape. ``--leave`` names places
(a mole, a nipple, a tattoo) that belong to the figure and are never repainted; with
``--original`` they are taken from that picture, when IN itself had lost them.
Needs PIL and scipy. Private data: never committed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.deform import ModelPackage        # noqa: E402

GRAIN, INSET, SQUARE, FRONT, CALM = 7.0, 0.2, 0.75, 0.8, 2.2


def sample(A, uv):
    h, w = A.shape[:2]
    x, y = np.clip(uv[..., 0] * w - .5, 0, w - 1.001), np.clip((1 - uv[..., 1]) * h - .5, 0, h - 1.001)
    i, j = x.astype(int), y.astype(int)
    fx, fy = (x - i)[..., None], (y - j)[..., None]
    return (A[j, i] * (1 - fx) + A[j, i + 1] * fx) * (1 - fy) + (A[j + 1, i] * (1 - fx) + A[j + 1, i + 1] * fx) * fy


def field(P, T, colour, step, reach):
    """(new colour per vertex, share 0..1 of the new colour per vertex, number of places). ``step`` is given per vertex (difference between pieces)."""
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.csgraph import dijkstra
    from scipy.sparse.linalg import splu

    n = len(P)
    e = np.unique(np.sort(np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1), axis=0)
    L = np.linalg.norm(P[e[:, 0]] - P[e[:, 1]], axis=1)
    G = coo_matrix((np.r_[L, L], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), (n, n)).tocsr()
    src = np.where(step)[0]
    if not len(src):
        return colour, np.zeros(n), 0
    d = dijkstra(G, indices=src, min_only=True, limit=reach * 1.01)
    free = np.where(d < reach)[0]
    k = np.full(n, -1)
    k[free] = np.arange(len(free))
    w = 1 / np.maximum(L, 1e-5)
    W = coo_matrix((np.r_[w, w], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), (n, n)).tocsr()
    A = (diags(np.asarray(W.sum(1)).ravel()) - W).tocsr()
    fixed = np.where(k < 0)[0]
    new = colour.copy()
    new[free] = splu(A[free][:, free].tocsc()).solve(-(A[free][:, fixed] @ colour[fixed]))
    t = np.clip((reach - np.where(np.isfinite(d), d, 9)) / (0.4 * reach), 0, 1)
    return new, t * t * (3 - 2 * t), len(src)


def main(a):
    from PIL import Image
    from scipy.ndimage import gaussian_filter

    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    pkg = ModelPackage(a[0])
    m = pkg.mesh(a[1])
    A = np.asarray(Image.open(a[2]).convert("RGB")).astype(float)
    mat, P, T, uv = int(opt.get("material", 0)), m.co, m.tris, m.uv[m.tri_loops]
    use = m.poly_mat[m.tri_poly] == mat
    inner = uv * (1 - INSET) + uv.mean(1, keepdims=True) * INSET
    c = sample(A, inner)
    v, q = T[use].ravel(), c[use].reshape(-1, 3)
    n = np.maximum(np.bincount(v, minlength=len(P)), 1)[:, None]
    mean = np.column_stack([np.bincount(v, q[:, k], len(P)) for k in range(3)]) / n
    # pieces: corners of one vertex with different picture places
    hi, lo = np.full((len(P), 3), -1.0), np.full((len(P), 3), 1e9)
    np.maximum.at(hi, v, q)
    np.minimum.at(lo, v, q)
    key = np.round(uv[use].reshape(-1, 2) * 1e5)
    seam = np.zeros(len(P), bool)
    first = np.full((len(P), 2), np.nan)
    first[v] = key
    np.logical_or.at(seam, v, np.abs(key - first[v]).max(1) > 1)
    step = seam & ((hi - lo).max(1) > float(opt.get("step", 9)))
    keep = np.ones(len(P))
    if "near" in opt:
        names, r = opt["near"].rsplit(":", 1)
        J = np.array([pkg.bones[b].rest[:3, 3] for b in names.split(",")])
        # what a camera in front of or behind the standing figure sees squarely was coloured well (and holds the nipples): only skin that faces sideways, up or down
        N = np.zeros((len(P), 3))
        fn = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
        for k in range(3):
            np.add.at(N, T[:, k], fn)
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
        keep = np.clip((FRONT - np.abs(N[:, 1])) / 0.12, 0, 1)
        area = (np.linalg.norm(P[:, None] - J[None], axis=2).min(1) < float(r)) & (np.abs(N[:, 1]) < SQUARE)
        e = np.vstack([T[use][:, [0, 1]], T[use][:, [1, 2]], T[use][:, [2, 0]]])
        jump = np.abs(mean[e[:, 0]] - mean[e[:, 1]]).max(1) > 1.6 * float(opt.get("step", 9))          # an edge painted inside one piece
        step[e[jump].ravel()] = True
        step &= area
    new, share, places = field(P, T[use], mean, step, float(opt.get("reach", .035)))
    spots = np.ones(len(P))
    for spot in filter(None, opt.get("leave", "").split(";")):
        q, r = spot.rsplit(":", 1)
        far = np.linalg.norm(P - np.array([float(x) for x in q.split(",")]), axis=1) / float(r)
        spots = spots * np.clip((far - 1) / 0.6, 0, 1)
    keep = keep * spots
    share, own = share * keep, 1 - spots
    B0 = np.asarray(Image.open(opt["original"]).convert("RGB")).astype(float) if "original" in opt else A
    grain = A - np.dstack([gaussian_filter(A[..., k], 6) for k in range(3)])
    rough = gaussian_filter(np.abs(grain).max(2), 5)                      # an old edge is not grain: where the picture changes more than skin does, no grain is kept
    grain = np.clip(grain, -GRAIN, GRAIN) * np.exp(-(rough / CALM) ** 4)[..., None]
    out, done = A.copy(), np.zeros(A.shape[:2], bool)
    h, w = done.shape
    for t in np.where(use & (np.maximum(share, own)[T].max(1) > 0))[0]:
        x = np.column_stack([uv[t][:, 0] * w - .5, (1 - uv[t][:, 1]) * h - .5])
        (x0, y0), (x1, y1) = np.floor(x.min(0)).astype(int) - 2, np.ceil(x.max(0)).astype(int) + 3
        x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, w), min(y1, h)
        X, Y = np.meshgrid(np.arange(x0, x1), np.arange(y0, y1))
        M = np.array([x[1] - x[0], x[2] - x[0]]).T
        if abs(np.linalg.det(M)) < 1e-9:
            continue
        b = np.einsum("ij,jhw->ihw", np.linalg.inv(M), np.stack([X - x[0, 0], Y - x[0, 1]]))
        B = np.stack([1 - b[0] - b[1], b[0], b[1]])
        pad = 2.0 * np.abs(np.linalg.inv(M)).sum()                       # two points beyond the edge, for smaller copies of the picture
        inside = B.min(0) >= -1e-6
        near = (B.min(0) > -pad) & ~done[y0:y1, x0:x1]
        take = inside | near
        B = np.clip(B, 0, None)
        B /= B.sum(0)
        col, s = np.einsum("ihw,ik->hwk", B, new[T[t]]), np.einsum("ihw,i->hw", B, share[T[t]])[..., None]
        z = A[y0:y1, x0:x1] * (1 - s) + (col + grain[y0:y1, x0:x1]) * s
        f = np.einsum("ihw,i->hw", B, own[T[t]])[..., None]
        z = z * (1 - f) + B0[y0:y1, x0:x1] * f
        out[y0:y1, x0:x1][take] = z[take]
        done[y0:y1, x0:x1] |= inside
    Image.fromarray(np.clip(np.rint(out), 0, 255).astype(np.uint8)).save(a[3])
    print(json.dumps({"mesh": a[1], "points_with_a_colour_step": int(places), "largest_step": round(float((hi - lo).max(1)[step].max()), 1) if places else 0, "points_recoloured": int((share > 0).sum()), "part_of_the_picture": round(float(done.mean()), 4)}))


if __name__ == "__main__":
    main(sys.argv[1:])
