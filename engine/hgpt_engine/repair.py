"""Repair of parts of a closed skin that a source file stores inside out (offline authoring; needs scipy).

A limb end that was pulled through its own base keeps the right silhouette, so it looks harmless in a still, but its
faces point inwards and no flesh, contact or grip test can work on it. The fix is general and changes nothing else:
find the inside-out part by its exact winding number, mirror it across the plane through its own bone (which turns it
right side out without changing its size), and let a smooth surface re-join it to the untouched skin around it.

The result is an ordinary static shape (:func:`write_repairs`) that lives beside a model package. The source file is
never touched, and removing the file removes the repair.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import meshops as mo


def winding(P, tris, Q, chunk=40):
    """Exact winding number of the closed surface around every point of Q (1 inside, 0 outside, -1 inside out)."""
    A, B, C = (P[tris[:, k]] for k in range(3))
    out = np.empty(len(Q))
    dot = lambda a, b: np.einsum("ijk,ijk->ij", a, b)
    for k in range(0, len(Q), chunk):
        q = Q[k:k + chunk, None]
        a, b, c = A - q, B - q, C - q
        la, lb, lc = (np.sqrt(dot(x, x)) for x in (a, b, c))
        det = dot(a, np.cross(b, c))
        out[k:k + chunk] = np.arctan2(det, la * lb * lc + dot(a, b) * lc + dot(b, c) * la + dot(c, a) * lb).sum(1) / (2 * np.pi)
    return out


def rings(mask, edges, n):
    m = mask.copy()
    for _ in range(n):
        m[edges[m[edges].any(1)].ravel()] = True
    return m


def connected(mask, edges, seed):
    """Vertices of ``mask`` reachable from ``seed`` along edges inside the mask."""
    e = edges[mask[edges].all(1)]
    got = np.zeros(len(mask), bool)
    got[seed] = True
    while True:
        new = got.copy()
        new[e[got[e].any(1)].ravel()] = True
        if (new == got).all():
            return got
        got = new


def fair(X, edges, free):
    """Smoothest positions of ``free`` vertices between the vertices around them (thin-plate, uniform weights)."""
    import scipy.sparse as sp
    import scipy.sparse.linalg as sl
    A = np.where(rings(free, edges, 2))[0]
    loc = np.full(len(X), -1)
    loc[A] = np.arange(len(A))
    e = loc[edges]
    e = e[(e >= 0).all(1)]
    n = len(A)
    W = sp.coo_matrix((np.ones(2 * len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n)).tocsr()
    d = np.asarray(W.sum(1)).ravel()
    L = sp.diags(d) - W
    B = (L @ sp.diags(1 / np.maximum(d, 1)) @ L).tocsr()
    f, h = loc[np.where(free)[0]], loc[A[~free[A]]]
    Y = X.copy()
    Y[A[f]] = sl.spsolve(B[f][:, f].tocsc(), -(B[f][:, h] @ X[A[h]]))
    return Y


def turn_out(P, tris, edges, base, tip, axis, reach, band=3, rounds=3, core=0.2):
    """Turn the inside-out part around ``tip`` right side out. ``base``/``tip``: ends of its bone; ``axis``: the
    direction mirrored (the joint's flexion axis); ``reach``: radius examined around the base.

    Returns (new positions, record), or (P, record) unchanged when the part is already the right way round.
    """
    mid = 0.5 * (base + tip)
    near = np.where(((P - base) ** 2).sum(1) < reach ** 2)[0]
    N = mo.vertex_normals(P, tris)[near]
    out = winding(P, tris, P[near] + 3e-4 * N)
    ever = np.zeros(len(P), bool)
    ever[near[out < -0.5]] = True
    at = near[((P[near] - tip) ** 2).sum(1).argmin()]
    rec = {"winding_in_part_before": round(float(winding(P, tris, mid[None])[0]), 2), "examined_vertices": len(near)}
    if not ever[at]:
        return P, {**rec, "turned_vertices": 0}
    ever = connected(ever, edges, at)
    buried = np.zeros(len(P), bool)
    buried[near[out > 0.5]] = True
    u = (tip - base) / np.linalg.norm(tip - base)
    m = axis - (axis @ u) * u
    m /= np.linalg.norm(m)
    X = P.copy()
    X[ever] = P[ever] - 2 * np.outer((P[ever] - base) @ m, m)
    # what may be re-fitted: the join, and skin caught in crossings; never the far part of the digit itself
    keep = ever & (((P - base) @ u) > core * np.linalg.norm(tip - base))
    zone = ((P[tris] - base) ** 2).sum(2).min(1) < reach ** 2
    local = tris[zone]
    crossing = lambda Y: _crossing(Y, local, len(P))
    border = np.zeros(len(P), bool)
    border[edges[ever[edges].sum(1) == 1].ravel()] = True
    c0, pairs0 = crossing(P)
    free = (rings(border, edges, band) | (c0 & rings(border, edges, 8)) | buried) & ~keep
    log = []
    best = None
    for k in range(rounds):
        Y = fair(X, edges, free)
        c, pairs = crossing(Y)
        log.append([int(free.sum()), int(pairs)])
        if best is None or pairs < best[1]:
            best = (Y, pairs, free.copy())
        if not pairs:
            break
        free |= rings(c, edges, 2 + k) & ~keep                                  # wider each time a crossing survives
    Y, pairs, free = best
    rec["_refitted"] = np.where(free)[0]
    moved = np.linalg.norm(Y - P, axis=1)
    rec.update(turned_vertices=int(ever.sum()), refitted_vertices=int(free.sum()), crossing_pairs_before=int(pairs0), crossing_pairs_after=int(pairs),
               winding_in_part_after=round(float(winding(Y, tris, mid[None])[0]), 2), moved_skin_outside_part_max_mm=round(float(moved[~ever].max() * 1000), 2),
               rounds=log)
    return Y, rec


def even_weights(w_bone, w, edges, where, bones, limit=0.25, spread=2, passes=14, keep=8):
    """Even out bone weights that jump from one vertex to the next inside ``where`` (a part that was stored inside out gets its
    weights from the wrong side). Only the rough spots and a few edges around them change; a knuckle keeps its own gradient.

    Returns (vertices changed, (k, keep) bones, (k, keep) weights, record)."""
    import scipy.sparse as sp
    n = len(w)
    W = np.zeros((n, bones))
    np.add.at(W, (np.arange(n)[:, None], w_bone), w)
    M = sp.coo_matrix((np.ones(2 * len(edges)), (np.r_[edges[:, 0], edges[:, 1]], np.r_[edges[:, 1], edges[:, 0]])), shape=(n, n)).tocsr()
    M = sp.diags(1 / np.maximum(np.asarray(M.sum(1)).ravel(), 1)) @ M
    rough = lambda W: np.abs(W - M @ W).sum(1)
    r0 = rough(W)
    zone = mo.grow((r0 > limit) & where, edges, spread) & mo.grow(where, edges, spread)
    i = np.where(zone)[0]
    if not len(i):
        return i, np.zeros((0, keep), int), np.zeros((0, keep)), {"evened_vertices": 0}
    Mi = M[i]
    for _ in range(passes):
        W[i] = 0.5 * W[i] + 0.5 * (Mi @ W)
    o = np.argsort(-W[i], axis=1, kind="stable")[:, :keep]
    v = np.take_along_axis(W[i], o, 1)
    v = np.where(v < 0.004, 0, v)
    v /= v.sum(1, keepdims=True)
    W[i] = 0
    np.add.at(W, (i[:, None], o), v)
    return i, o, v, {"evened_vertices": len(i), "largest_jump_before": round(float(r0[i].max()), 2), "largest_jump_after": round(float(rough(W)[i].max()), 2)}


def _crossing(Y, tris, n):
    pr, _ = mo.intersecting_triangles(Y, tris)
    m = np.zeros(n, bool)
    if len(pr):
        m[tris[pr.ravel()].ravel()] = True
    return m, len(pr)


def write_repairs(package_dir, mesh_name, name, delta, record, tol=1e-6, weights=None):
    """Store a static repair beside a model package (read by ModelPackage). Never overwrites an existing repair.

    ``weights``: (vertices, bones, weights) that replace the source's own at these vertices."""
    f = Path(package_dir) / "repairs.npz"
    if f.exists():
        raise FileExistsError(f)
    i = np.where(np.abs(delta).max(1) > tol)[0]
    more = {} if weights is None else {"w_index": weights[0], "w_bone": weights[1], "w": weights[2]}
    np.savez_compressed(f, index=i, delta=delta[i], **more, meta=json.dumps({"mesh": mesh_name, "name": name, "record": record}))
    return f
