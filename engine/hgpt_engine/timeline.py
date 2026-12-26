"""Neighbours in time: which poses of an exercise follow each other, and weights that even out what is solved pose by pose.

Flesh and skin are solved at rest, one pose after the other. Where tissue folds up, a solution at rest can change over to another shape within one
frame. Living tissue is damped and cannot do that. So every pose is solved a second time near its own path evened out over time; the weights for that
are made here, from the exercise's own timeline: a pose that is held counts as often as it is shown, and a loop leads from its last frame to its first.
"""
from __future__ import annotations

import numpy as np


def weights(index, count=None, sigma=2.0, loop=True):
    """(count, count) matrix with rows that add up to 1. ``index``: for every frame the number of the distinct pose it shows; ``sigma``: frames."""
    index = np.asarray(index, int)
    m, n = int(count or index.max() + 1), len(index)
    if sigma <= 0 or n < 3:
        return np.eye(m)
    r = int(np.ceil(4 * sigma))
    q = np.arange(-r, r + 1)
    k = np.exp(-0.5 * (q / sigma) ** 2)
    k /= k.sum()
    j = np.arange(n)[:, None] + q[None]
    j = j % n if loop else np.clip(j, 0, n - 1)
    W = np.zeros((m, m))
    np.add.at(W, (np.repeat(index, len(q)), index[j].ravel()), np.tile(k, n))
    s = W.sum(1)
    W[s == 0, np.where(s == 0)[0]] = 1.0                         # a pose that no frame shows stays as it is
    return W / W.sum(1)[:, None]


def held(values, W, power=4.0):
    """A correction that is switched on in some poses (0 = not at all) made to come and go gradually: between the average and the largest of the poses nearby, so that
    a pose that needs it keeps nearly all of it. ``values`` (poses, ...), ``W`` from :func:`weights`."""
    v = np.maximum(np.asarray(values, float), 0)
    return np.tensordot(W, v ** power, axes=(1, 0)) ** (1 / power)


def closes(first, last, tol=1e-6):
    """Whether an exercise ends as it begins: both arguments are the bases {bone: 4x4} of the first and the last frame."""
    e = np.eye(4)
    return all(np.abs(np.asarray(first.get(b, e))[:3] - np.asarray(last.get(b, e))[:3]).max() < tol for b in {*first, *last})


def carriers(X, moves):
    """For every point the frame of reference that explains its path best. ``X`` (poses, points, 3); ``moves`` (poses, frames of reference, 4, 4), each the
    movement of a bone from the first moment. Returns the index of the frame of reference per point."""
    p0 = np.einsum("kji,knj->kni", moves[0][:, :3, :3], X[0][None] - moves[0][:, None, :3, 3])
    err = np.zeros(p0.shape[:2])
    for x, D in zip(X, moves):
        err += np.linalg.norm(np.einsum("kij,knj->kni", D[:, :3, :3], p0) + D[:, None, :3, 3] - x[None], axis=2)
    return err.argmin(0)


def evened(X, moves, W, own=None):
    """Paths of points evened out over time in the frame of the bone each of them goes with, so that the movement of the limb itself is kept.
    ``X`` (poses, points, 3), ``moves`` as in :func:`carriers`, ``W`` from :func:`weights`."""
    X, moves = np.asarray(X, float), np.asarray(moves, float)
    own = carriers(X, moves) if own is None else own
    out = np.empty_like(X)
    for k in np.unique(own):
        i = np.where(own == k)[0]
        R, t = moves[:, k, :3, :3], moves[:, k, :3, 3]
        local = np.einsum("fji,fnj->fni", R, X[:, i] - t[:, None])
        out[:, i] = np.einsum("fij,fnj->fni", R, np.tensordot(W, local, axes=(1, 0))) + t[:, None]
    return out
