"""Who moves which bone, and proof that every movement is applied exactly once.

Four kinds of owner (declared per model in the adapter):

* ``engine_anatomical``        joints the exercise engine solves (clavicle, scapula, humerus, ...);
* ``engine_follower``          a rig helper that repeats an anatomical bone's motion for the skin. The engine
                               drives it once; the model's own driver for it is switched off;
* ``model_constrained_helper`` / ``model_helper``  helpers the model drives itself, evaluated after the engine;
* everything else rests.

``audit`` measures the *complete* evaluated skeleton: no helper that carries skin weight is left out.
"""
from __future__ import annotations

import math

import numpy as np

from .deform import RigEvaluator, _as4


def followers(config: dict) -> dict:
    d = config.get("ownership", {}).get("engine_follower", {})
    return dict(d.get("follows", {}))


def make_evaluator(pkg, config, motion_has_followers=True) -> RigEvaluator:
    """Rig evaluator for engine motions: drivers of engine-owned followers are off, all others run as authored."""
    ev = RigEvaluator(pkg, "model")
    ev.key_overrides = dict(config.get("key_overrides", {}))
    if motion_has_followers:
        for b in followers(config):
            ev.driven.pop(b, None)
    return ev


def skin_weight(pkg) -> dict:
    """Total skin weight per bone over all meshes; a helper with weight influences the surface."""
    out = {n: 0.0 for n in pkg.order}
    for m in pkg.meshes:
        s = np.bincount(m.w_bone.ravel(), weights=m.w.ravel(), minlength=len(pkg.order))
        for n, i in pkg.bone_index.items():
            out[n] += float(s[i])
    return out


def rigid_motion(pkg, pose, bone, ref=None):
    """Motion of a bone from rest, relative to ``ref``'s motion when given (4x4)."""
    D = lambda n: pose[n] @ np.linalg.inv(pkg.bones[n].rest)
    M = D(bone)
    return np.linalg.inv(D(ref)) @ M if ref else M


def angle(M):
    return math.degrees(math.acos(float(np.clip((np.trace(M[:3, :3]) - 1) / 2, -1, 1))))


def audit(pkg, config, bases, evaluator, thorax="spine_03") -> dict:
    """Compare every follower with the bone it repeats, over the given frames.

    ``bases`` is a list of engine bases. For each follower: rotation and translation relative to the thorax,
    those of the followed bone, and the largest mismatch at the follower's own skin. ``applied`` counts the
    owners that move it: 1 is right, 0 means the motion is missing, 2 means it is applied twice.
    """
    fol, w = followers(config), skin_weight(pkg)
    out = {"followers": {}, "helpers": {}, "problems": []}
    poses = [evaluator.pose(b, with_owner=True) for b in bases]
    body = pkg.body
    for h, e in fol.items():
        if h not in pkg.bones:
            continue
        i = pkg.bone_index[h]
        pts = body.co[(body.w_bone == i).any(1) & ((body.w * (body.w_bone == i)).sum(1) > 0.05)]
        pts = pts if len(pts) else pkg.bones[h].rest[None, :3, 3]
        ratio, mm, ah, ae = [], [], [], []
        for P, _ in poses:
            Mh, Me = rigid_motion(pkg, P, h, thorax), rigid_motion(pkg, P, e, thorax)
            ah.append(angle(Mh))
            ae.append(angle(Me))
            d = (pts @ Mh[:3, :3].T + Mh[:3, 3]) - (pts @ Me[:3, :3].T + Me[:3, 3])
            mm.append(float(np.linalg.norm(d, axis=1).max() * 1000))
        k = int(np.argmax(ae))
        ratio = ah[k] / max(ae[k], 1e-6)
        engine = any(h in b for b in bases)
        model = h in evaluator.driven
        applied = int(engine) + int(model)
        row = {"follows": e, "skin_weight": round(w[h], 2), "applied_by": [n for n, q in (("engine", engine), ("model driver", model)) if q],
               "applied": applied, "rotation_deg_max": round(max(ah), 2), "followed_rotation_deg_max": round(max(ae), 2),
               "rotation_ratio": round(ratio, 3), "surface_mismatch_mm_max": round(max(mm), 2), "worst_index": int(np.argmax(mm))}
        out["followers"][h] = row
        if applied == 2 or ratio > 1.5:
            out["problems"].append(f"{h}: scapular motion applied twice (rotation {ratio:.2f} x the shoulder blade)")
        elif ae[k] > 5 and (applied == 0 or ratio < 0.5):
            out["problems"].append(f"{h}: scapular motion missing or only partly applied (rotation {ratio:.2f} x the shoulder blade)")
        elif max(mm) > 2.0:
            out["problems"].append(f"{h}: its skin is {max(mm):.1f} mm away from where the shoulder blade puts it")
    for n in sorted(evaluator.helpers | set(fol)):
        if n in fol or n not in pkg.bones:
            continue
        P, owner = poses[int(len(poses) // 2)]
        out["helpers"][n] = {"owner": owner[n], "skin_weight": round(w[n], 2),
                             "parent": pkg.bones[n].parent}
    return out


def doubled_bases(pkg, config, bases, thorax="spine_03"):
    """Known-bad example for tests: every follower receives the scapular motion twice."""
    ev = make_evaluator(pkg, config)
    out = []
    for b in bases:
        P = ev.pose(b)
        q = dict(b)
        for h, e in followers(config).items():
            M = rigid_motion(pkg, P, e, thorax)
            D = P[thorax] @ np.linalg.inv(pkg.bones[thorax].rest)
            bone = pkg.bones[h]
            A = P[bone.parent] @ np.linalg.inv(pkg.bones[bone.parent].rest) @ bone.rest
            q[h] = np.linalg.inv(A) @ (D @ M @ M @ bone.rest)
        out.append(q)
    return out


def basis_from_frame(fr) -> dict:
    """Engine basis matrices of one ``hgpt.motion/1`` frame."""
    from .rotations import from_quat_wxyz
    b = {}
    for n, q in fr["rot"].items():
        b[n] = _as4(from_quat_wxyz(q)).copy()
    for n, t in fr.get("loc", {}).items():
        b.setdefault(n, np.eye(4))[:3, 3] = t
    return b
