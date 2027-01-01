"""A solved movement rewritten so that a phone needs only a few corrective shapes for it.

Two bones that turn far against each other (the trunk and a raised upper arm) must not be blended in equal parts: the skin between
them collapses, and the shapes then have to undo that in every pose. Here every point follows the bone in whose frame it moves
least during the movement, softly blended over the skin with its neighbours, with at most four bones. What the bones do not do is
written as one constant shift and a few shapes with one time course each. The movement that comes out *is* the solved movement from
then on: it is examined and played in the same form, so nothing is lost on the way to the phone.

Nothing in here knows a model: bones, points and time courses all come from the case.
"""
from __future__ import annotations

import numpy as np

from . import meshops as mo

SOFTNESS_M, SPREAD_ROUNDS, REACH_M, CARRIES = 0.010, 30, 0.10, 0.30


def dense_weights(mesh, bones):
    """(n, bones) weights of a mesh as one table."""
    W = np.zeros((len(mesh.w), bones), np.float32)
    for q in range(mesh.w.shape[1]):
        np.add.at(W, (np.arange(len(W)), mesh.w_bone[:, q]), mesh.w[:, q])
    return W


def reachable(co, W, points, reach=REACH_M, carries=CARRIES):
    """Which bones may carry which point: those that already carry skin (by at least ``carries``) within ``reach``."""
    from scipy.spatial import cKDTree
    ok = np.zeros((len(points), W.shape[1]), bool)
    for b in np.where((W > carries).any(0))[0]:
        d, _ = cKDTree(co[W[:, b] > carries]).query(co[points], distance_upper_bound=reach)
        ok[:, b] = np.isfinite(d)
    return ok


def movement_in_frames(S, P, bones, chunk=4000):
    """(n, bones) how far each point travels in the frame of each bone (root mean square over the poses, metres).

    ``S`` (poses, all bones, 3, 4) skinning matrices, ``P`` (poses, n, 3) the solved places.
    """
    B, out = S[:, bones].astype(np.float32), np.zeros((P.shape[1], len(bones)), np.float32)
    for a in range(0, P.shape[1], chunk):
        x = np.asarray(P[:, a:a + chunk], np.float32).transpose(1, 0, 2)
        y = np.einsum("fbji,nfbj->nfbi", B[..., :3], x[:, :, None] - B[None, ..., 3])
        out[a:a + chunk] = np.sqrt(((y - y.mean(1, keepdims=True)) ** 2).sum(3).mean(1))
    return out


def strongest(W, limit=4, least=0.004):
    """The ``limit`` largest columns of a weight table as (columns, weights), normalised; always ``limit`` columns wide."""
    o = np.argsort(-W, 1, kind="stable")[:, :limit]
    w = np.take_along_axis(W, o, 1)
    if o.shape[1] < limit:
        room = ((0, 0), (0, limit - o.shape[1]))
        o, w = np.pad(o, room), np.pad(w, room)
    w = np.where(w < least * w.sum(1, keepdims=True), 0, w)
    w = (w / w.sum(1, keepdims=True)).astype(np.float32)
    w /= w.sum(1, keepdims=True)
    return np.where(w > 0, o, o[:, :1]).astype(np.int32), w.astype(np.float32)


def follow_weights(co, tris, W, S, P, points, softness_m=SOFTNESS_M, rounds=SPREAD_ROUNDS, reach=REACH_M, limit=4):
    """(len(points), limit) bones and weights: each point with the bones it moves with, softly blended over the skin."""
    import scipy.sparse as sp
    ok = reachable(co, W, points, reach)
    used = np.where(ok.any(0))[0]
    ok = ok[:, used]
    if not ok.any(1).all():
        raise ValueError("points without any bone nearby: %d" % (~ok.any(1)).sum())
    v = movement_in_frames(S, P[:, points], used)
    v = np.where(ok, v, np.inf)
    w = np.exp(-(v - v.min(1, keepdims=True)) / softness_m)
    w /= w.sum(1, keepdims=True)
    new = np.full(len(co), -1)
    new[points] = np.arange(len(points))
    E = new[mo.edges_of(tris)]
    E = E[(E >= 0).all(1)]
    A = sp.coo_matrix((np.ones(2 * len(E)), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), (len(points),) * 2).tocsr()
    n = np.asarray(A.sum(1)).ravel()
    A = sp.diags(1 / np.maximum(n, 1)) @ A
    for _ in range(rounds):
        w = np.where((n > 0)[:, None], 0.5 * w + 0.5 * (A @ w), w)
    b, w = strongest(w, limit)
    return used[b].astype(np.int32), w


def few_courses(D, count, emphasis=None, fair=0, power=0.5):
    """Time courses (poses, count) and shapes (count, n, 3) that come closest to the displacements ``D`` (poses, n, 3).

    The first course is constant (a point may sit elsewhere during the whole movement than at rest: a closed hand, skin that has
    come out of a fold); the others are the best possible ones. ``emphasis``: weight of each pose (reference positions higher).

    Closest means the smallest sum over all points, so a small place with a movement of its own (the crook of the elbow) is outvoted
    by the large surfaces around it. With ``fair`` rounds the points that are still furthest off count more each time (``power``: how much
    more); the round with the smallest largest error is kept.
    """
    n = len(D)
    r = np.sqrt(np.ones(n) if emphasis is None else np.asarray(emphasis, float))[:, None]
    one = r / np.linalg.norm(r)
    A = D.reshape(n, -1).astype(np.float32) * r.astype(np.float32)
    R = A - (one @ (one.T @ A)).astype(np.float32)

    def courses(Q):
        G = (Q @ Q.T).astype(float)
        U = np.linalg.eigh(G - (np.trace(G) + 1) * (one @ one.T))[1][:, ::-1][:, :count - 1]      # the constant course is kept out of the others
        return np.column_stack([one, U])

    B = courses(R)
    if fair:
        def furthest(B):
            e = ((R - B.astype(np.float32) @ (B.T.astype(np.float32) @ R)) / r.astype(np.float32)).reshape(n, -1, 3)
            return np.sqrt((e ** 2).sum(2).max(0))
        off = furthest(B)
        best, g = (off.max(), B), np.ones(len(off))
        for _ in range(fair):
            g = g * (off / max(off.max(), 1e-12) + 1e-3) ** power
            g /= g.mean()
            B = courses(R * np.repeat(np.sqrt(g), 3).astype(np.float32))
            off = furthest(B)
            if off.max() < best[0]:
                best = (off.max(), B)
        B = best[1]
    return B / r, (B.T.astype(np.float32) @ A).reshape(count, -1, 3)


def compact(co, tris, W, S, P, count, points=None, given=None, emphasis=None, fair=0, **follow):
    """The movement ``P`` (poses, n, 3) as four bones per point and ``count`` shapes.

    ``points``: the points that get new weights (all others keep the strongest four of ``W``); ``given`` replaces them altogether;
    ``fair``: see ``few_courses``.
    Returns a dict: bones, weights, moved (points with shapes), curves, shapes, positions (the rewritten movement), off_mm (n,).
    """
    b, w = strongest(np.asarray(W, float)) if given is None else (given[0].copy(), given[1].copy())
    if given is None and points is not None and len(points):
        b[points], w[points] = follow_weights(co, tris, W, S, P, points, **follow)
    D = np.zeros((len(P), len(co), 3), np.float32)
    M = lambda k: np.einsum("vk,vkij->vij", w.astype(float), S[k][b])
    for k in range(len(P)):
        m = M(k)
        D[k] = np.linalg.solve(m[:, :, :3] + 1e-12 * np.eye(3), (np.asarray(P[k], float) - m[:, :, 3])[:, :, None])[:, :, 0] - co
    moved = np.where(np.abs(D).max(axis=(0, 2)) > 2e-6)[0]
    curves, shapes = few_courses(D[:, moved], count, emphasis, fair)
    Q, off = np.zeros_like(D), np.zeros(len(co))
    for k in range(len(P)):
        X = co.copy()
        X[moved] += np.tensordot(curves[k], shapes, axes=(0, 0))
        m = M(k)
        Q[k] = np.einsum("vij,vj->vi", m[:, :, :3], X) + m[:, :, 3]
        off = np.maximum(off, np.linalg.norm(Q[k] - P[k], axis=1) * 1000)
    return {"bones": b, "weights": w, "moved": moved, "curves": curves, "shapes": shapes, "positions": Q, "off_mm": off}
