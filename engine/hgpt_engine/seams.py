"""Slivers along a seam: where new skin was joined to a mesh, a few triangles are far smaller than their neighbours. When the skin round them is pressed
together they crumple and catch the light, although nothing in the body has that shape.

Only the points of such slivers and the short edges round them are touched. Their places are written as one fixed combination of the skin round them, the
same for every moment, so the patch bends evenly and cannot flicker. The skin round it, and the standing model, stay exactly as they are.
"""
from __future__ import annotations

import numpy as np

from . import meshops as mo

SMALL = 0.35            # a sliver has less than this share of the usual triangle area round it, at rest
TURNED_DEG = 40.0       # and is turned against the skin round it by more than this at some moment
SHORT = 0.6             # edges shorter than this share of the usual edge belong to the same crumple
POINTED_MM = 0.10       # evening may make no point stand further out of its surroundings than the crumpled patch did in that moment, but for this much (bent skin that is evened bends a little)
FAR_MM = 4.0            # a patch that would have to move further is not a seam fault: left alone and reported


def _normals(P, T):
    n = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
    a = np.linalg.norm(n, axis=1)
    return n / np.maximum(a, 1e-18)[:, None], a / 2


def _ring_mean(v, E, n, rounds=2):
    for _ in range(rounds):
        s = v.copy()
        np.add.at(s, E[:, 0], v[E[:, 1]])
        np.add.at(s, E[:, 1], v[E[:, 0]])
        v = s
    return v


def slivers(rest, tris, frames) -> np.ndarray:
    """Triangles (index) that are small at rest and stand against their surroundings in at least one of ``frames`` (list of positions)."""
    n, E = len(rest), mo.edges_of(tris)
    _, a0 = _normals(rest, tris)
    s, k = np.zeros(n), np.zeros(n)
    for c in range(3):
        np.add.at(s, tris[:, c], a0)
        np.add.at(k, tris[:, c], 1)
    usual = _ring_mean(s, E, n) / np.maximum(_ring_mean(k, E, n), 1)
    small = a0 < SMALL * usual[tris].mean(1)
    out = np.zeros(len(tris), bool)
    for P in frames:
        f, a = _normals(P, tris)
        v = np.zeros((n, 3))
        for c in range(3):
            np.add.at(v, tris[:, c], f * a[:, None])
        v = _ring_mean(v, E, n)
        v /= np.maximum(np.linalg.norm(v, axis=1), 1e-18)[:, None]
        out |= np.sum(f * v[tris[:, 0]], 1) < np.cos(np.radians(TURNED_DEG))
    return np.where(out & small)[0]


def patches(rest, tris, bad, allowed, reach=3, ring=1) -> list:
    """Groups of points round the slivers: over ``reach`` short edges, then ``ring`` rings more; only ``allowed`` points."""
    n, E = len(rest), mo.edges_of(tris)
    if not len(bad):
        return []
    L = np.linalg.norm(rest[E[:, 0]] - rest[E[:, 1]], axis=1)
    m = np.isin(np.arange(n), tris[bad])
    near = mo.grow(m, E, 3)
    usual = np.median(L[near[E].all(1)])
    short = E[L < SHORT * usual]
    m = mo.grow(mo.grow(m, short, reach), E, ring) & allowed
    spot = mo.pieces(m, E)
    return [np.where(spot == k)[0] for k in np.unique(spot[m])]


def fairing(rest, tris, idx):
    """(points round the patch, matrix): places of ``idx`` as a fixed combination of the points round it, the smoothest one (bending)."""
    n, E = len(rest), mo.edges_of(tris)
    m = np.isin(np.arange(n), idx)
    one = mo.grow(m, E, 1)
    two = mo.grow(one, E, 1)
    three = mo.grow(two, E, 1)
    use = np.where(three)[0]
    at = np.full(n, -1)
    at[use] = np.arange(len(use))
    e = at[E[three[E].all(1)]]
    w = 1 / np.maximum(np.linalg.norm(rest[use][e[:, 0]] - rest[use][e[:, 1]], axis=1), 2e-4)
    K = np.zeros((len(use), len(use)))
    K[e[:, 0], e[:, 1]] = K[e[:, 1], e[:, 0]] = w
    K = K / K.sum(1, keepdims=True) - np.eye(len(use))
    K = K[one[use]]                                              # rows whose whole ring is known
    B = K.T @ K
    i, o = at[idx], np.where(~m[use])[0]
    return use[o], -np.linalg.solve(B[np.ix_(i, i)] + 1e-12 * np.eye(len(i)), B[np.ix_(i, o)])


def standing_out(P, tris, idx, E, rings=2):
    """How far (metres) the points ``idx`` stand out of, or lie below, the skin round them; one value per point."""
    n = len(P)
    f = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
    v = np.zeros((n, 3))
    for c in range(3):
        np.add.at(v, tris[:, c], f)
    v = _ring_mean(v, E, n)
    v /= np.maximum(np.linalg.norm(v, axis=1), 1e-18)[:, None]
    q = _ring_mean(P, E, n, rings) / _ring_mean(np.ones(n), E, n, rings)[:, None]
    return np.abs(np.sum((P - q) * v, 1))[idx]


SIZES = ((3, 1), (1, 1), (2, 0), (0, 0))        # patch sizes tried, largest first


def settle(rest, tris, frames, allowed, pointed_mm=POINTED_MM):
    """Even out the slivers in ``frames`` (positions of the whole mesh, changed in place). Returns a record. ``pointed_mm=None``: do not look for new points (as before v0.4 press 6)."""
    E = mo.edges_of(tris)
    first = slivers(rest, tris, frames)
    rec = {"slivers": len(first), "patches": 0, "points": 0, "moved_mm_max": 0.0, "remaining": len(first), "undone_pointed": 0}
    for size in SIZES:
        bad = slivers(rest, tris, frames)
        for idx in patches(rest, tris, bad, allowed, *size):
            o, M = fairing(rest, tris, idx)
            near = tris[np.isin(tris, tris[mo.grow(np.isin(np.arange(len(rest)), idx), mo.edges_of(tris), 4)[tris].any(1)]).all(1)]
            cross = lambda: sum(len(mo.intersecting_triangles(P, near)[0]) for P in frames)
            had = cross()
            area = np.where(mo.grow(np.isin(np.arange(len(rest)), idx), E, 1))[0]
            out = lambda: np.array([standing_out(P, tris, area, E).max() for P in frames]) * 1000
            was = out() if pointed_mm is not None else None
            old, new = [P[idx].copy() for P in frames], [M @ P[o] for P in frames]
            far = max(float(np.linalg.norm(q - p, axis=1).max()) for q, p in zip(new, old)) * 1000
            if far > FAR_MM:
                continue
            for q, P in zip(new, frames):
                P[idx] = q
            now = slivers(rest, tris, frames)
            if len(now) >= rec["remaining"] or cross() > had:     # no better, or skin through skin: put it back
                for q, P in zip(old, frames):
                    P[idx] = q
                continue
            if was is not None and (out() - was).max() > pointed_mm:     # a spike in place of a crumple is no gain
                for q, P in zip(old, frames):
                    P[idx] = q
                rec["undone_pointed"] += 1
                continue
            rec.update(patches=rec["patches"] + 1, points=rec["points"] + len(idx), moved_mm_max=round(max(rec["moved_mm_max"], far), 3), remaining=len(now))
    return rec
