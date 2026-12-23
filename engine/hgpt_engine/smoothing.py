"""What a smoothing step does to a surface: how far it moves the skin, where, and whether it removes bumps or reshapes the body.

Three questions decide whether a smoothing step may stay in a pipeline:

* does it only take out small irregularities, or does it move whole areas (``broad``: the share of the movement that is left after everything smaller
  than ``length`` has been filtered out)?
* does it work on healthy skin, or does it cover up skin that was already torn or crushed before it (``at_invalid``)?
* does the body lose volume (``inwards_mm``, region volumes)?
"""
from __future__ import annotations

import numpy as np

from .lattice import _scipy


def low_pass(P, tris, length=0.015):
    """Filter for fields on the surface ``P``: what is smaller than about ``length`` metres disappears, what is much larger stays."""
    _, sp, _, spla = _scipy()
    n = len(P)
    a, b, c = P[tris[:, 0]], P[tris[:, 1]], P[tris[:, 2]]
    A2 = np.maximum(np.linalg.norm(np.cross(b - a, c - a), axis=1), 1e-14)
    cot = lambda u, v: np.sum(u * v, axis=1) / A2
    w = np.concatenate([cot(b - a, c - a), cot(a - b, c - b), cot(a - c, b - c)]) / 2
    i = np.concatenate([tris[:, 1], tris[:, 2], tris[:, 0]])
    j = np.concatenate([tris[:, 2], tris[:, 0], tris[:, 1]])
    w = np.maximum(w, 1e-6)                                      # slivers must not turn the filter around
    K = sp.coo_matrix((np.r_[-w, -w], (np.r_[i, j], np.r_[j, i])), shape=(n, n)).tocsr()
    K = K + sp.diags(-np.asarray(K.sum(1)).ravel())
    m = np.zeros(n)
    np.add.at(m, tris, A2[:, None] / 6)
    M = sp.diags(np.maximum(m, 1e-14))
    lu = spla.splu((M + (length / (2 * np.pi)) ** 2 * 4 * K).tocsc())

    def run(D):
        for _ in range(2):
            D = lu.solve(M @ D)
        return D
    return run


def moved(D, normals, area, low=None, regions=None, invalid=None, least_mm=0.01) -> dict:
    """Numbers for one movement field ``D`` (metres). ``area``: resting area per vertex; ``invalid``: vertices at skin that was already torn or crushed."""
    d = np.linalg.norm(D, axis=1) * 1000
    on = d > least_mm
    if not on.any():
        return {"vertices": 0, "max_mm": 0.0, "mean_mm": 0.0, "rms_mm": 0.0, "p95_mm": 0.0, "p99_mm": 0.0, "inwards_mm": 0.0, "broad %": 0.0, "at_invalid %": 0.0, "regions_max_mm": {}}
    e = area * d ** 2
    out = {"vertices": int(on.sum()), "max_mm": float(d.max()), "mean_mm": float(d[on].mean()), "rms_mm": float(np.sqrt(np.mean(d[on] ** 2))),
           "p95_mm": float(np.percentile(d[on], 95)), "p99_mm": float(np.percentile(d[on], 99)),
           "inwards_mm": float(-np.sum(area[on] * np.sum(D[on] * normals[on], axis=1)) / area[on].sum() * 1000)}
    if low is not None:
        out["broad %"] = float(100 * min(1.0, (area * np.linalg.norm(low(D), axis=1) ** 2 * 1e6).sum() / e.sum()))
    if invalid is not None:
        out["at_invalid %"] = float(100 * e[invalid].sum() / e.sum())
    if regions is not None:
        out["regions_max_mm"] = {f"{n}:{s}": float(d[q].max()) for n in regions.keys for s in "RL" if (q := regions.mask(n, side=s)).any() and d[q].max() > 1.0}
    return out
