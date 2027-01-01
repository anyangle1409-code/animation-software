"""Skin of the skull is carried by the skull alone.

Weights made by a program for a standing model spread the turn between head and neck over whatever lies near the joint, so a part of the face hangs on the
neck. As long as the head hardly turns nobody sees it; in the first exercise in which it nods, the face changes its shape. Here the place is found by rule:
everything above a plane from the floor of the mouth (``face_checks.find_face``) to the base of the skull at the nape belongs to the head, below it the
share of the head fades out evenly down the neck. What the head gives up or takes is shared among the other bones of the point as before.
"""
from __future__ import annotations

import numpy as np

from .face_checks import BELOW, find_face

BACK_BELOW_JOINT, FADE, MARGIN = 0.020, 0.048, 0.004                     # metres: nape under the joint of head and neck; length of the fade; a little beyond the border


def smooth01(u):
    u = np.clip(u, 0, 1)
    return u * u * (3 - 2 * u)


def skull_share(P, sk, joint, fade_m=FADE):
    """(n,) share of the head bone for every point of the standing skin ``P``; ``joint``: place of the joint between neck and head."""
    P, joint = np.asarray(P, float), np.asarray(joint, float)
    _, chin, throat = find_face(P, sk)
    ahead = P @ np.asarray(sk.forward, float)
    back = float(joint @ np.asarray(sk.forward, float))
    near = np.abs(P[:, 2] - joint[2]) < 0.02
    if near.any():
        back = min(back, float(ahead[near].min()))                       # the skin of the nape at the height of the joint
    a, b = np.array([throat, chin - BELOW]), np.array([back, joint[2] - BACK_BELOW_JOINT])
    along = (b - a) / max(np.linalg.norm(b - a), 1e-9)
    up = np.array([along[1], -along[0]])
    up = up * np.sign(up[1])                                             # the side of the plane on which the skull lies
    d = (np.stack([ahead, P[:, 2]], 1) - a) @ up + MARGIN
    s = smooth01(1 + d / fade_m)
    return np.where((ahead > throat) & (P[:, 2] > chin - BELOW), 1.0, s)


def give(W, column, share):
    """Weight table with ``share`` for one bone; the other bones of each point keep their mutual proportion."""
    W, share = np.array(W, float), np.clip(np.asarray(share, float), 0, 1)
    W /= np.maximum(W.sum(1, keepdims=True), 1e-12)
    rest = 1 - W[:, column]
    if ((rest < 1e-6) & (share < 1 - 1e-6)).any():
        raise ValueError("points that hang on this bone alone have no other bone to share with")
    W *= ((1 - share) / np.maximum(rest, 1e-12))[:, None]
    W[:, column] = share
    return W
