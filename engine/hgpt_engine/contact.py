"""Scapulothoracic contact: how far the scapula's medial border sits from the thorax.

The thorax is the model's own back skin, sampled as a height field on a
1 cm grid (``meta.back_surface`` written by the profile extractor).
Depth is the signed distance of a scapula landmark (TS, AI) to that surface,
measured in the thorax's rest frame, so trunk motion does not count. The
verifier and the IK contact solver use the *change from rest*: the scapula
should glide on the ribcage, neither sinking into it nor lifting off (winging).
Without that surface the module falls back to a generic ellipse
(lateral:AP 1.3:1) around the thorax axis.
"""
from __future__ import annotations

import math

import numpy as np

from .adapt import back_posterior


def landmark_in_thorax_rest(skel, pose, name):
    """Landmark position carried back into the rest thorax (undo spine_03 motion)."""
    rest = skel.bones["spine_03"].rest
    D = rest @ np.linalg.inv(pose["spine_03"])
    p = skel.landmark_world(pose, name)
    return D[:3, :3] @ p + D[:3, 3]


def surface_depth(skel, p):
    """Signed distance (m) of armature-space point p from the back skin; negative = inside."""
    surf = skel.meta.get("back_surface")
    if surf:
        post, gx, gz = back_posterior(surf, p[0], p[2])
        return float((surf["back_sign"] * p[1] - post) / math.sqrt(1 + gx * gx + gz * gz))
    # fallback: generic elliptic metric around the vertical thorax axis
    c = skel.bones["spine_03"].rest[:3, 3]
    return float(math.hypot(p[1] - c[1], (p[0] - c[0]) / 1.3) - 0.10)


def depths(skel, pose, side):
    return {lm: surface_depth(skel, landmark_in_thorax_rest(skel, pose, f"{lm}_{side}")) for lm in ("TS", "AI")}
