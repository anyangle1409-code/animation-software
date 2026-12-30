"""Does the face stay the same face while the arms move?

Face, jaw and the floor of the mouth under the chin hang on the skull. Nothing in an arm exercise opens the jaw, so these points may turn and travel with the
head, but not against it. Skin that is pushed up under the chin by rising shoulders swallows the jaw line: the chin gets short and the face looks smaller,
although the head has not moved at all. No check of strain sees that, because the skin is hardly stretched.

The place is found on the standing body: walking down the middle of the profile, the chin ends where the outline has gone half the way back from the nose to
the throat. Judged is everything in front of the throat from ``BELOW`` under that level upwards.
"""
from __future__ import annotations

import numpy as np

from .checks import CheckList
from .coverage import FULL, Coverage, frame_list

LIMITS = (3.0, 6.0)                                              # mm against the skull
BELOW, STRIP, STEP, COUNT = 0.02, 0.012, 0.005, 10


def find_face(P, sk):
    """(points of face, jaw and the floor under the chin; height of the lower edge of the chin; how far forward the throat lies) while standing."""
    P, rest = np.asarray(P, float), sk.fk({})
    ahead = P @ np.asarray(sk.forward, float)
    IJ = np.asarray(sk.landmark_world(rest, "IJ"))
    mid = np.abs((P - IJ) @ np.cross([0.0, 0.0, 1.0], np.asarray(sk.forward, float))) < STRIP
    z = np.arange(P[:, 2].max(), IJ[2] + 0.02, -STEP)
    out = np.array([ahead[m].max() if (m := mid & (np.abs(P[:, 2] - h) <= STEP)).any() else np.nan for h in z])
    nose = int(np.nanargmax(np.where(z > IJ[2] + 0.6 * (z[0] - IJ[2]) * 0.8, out, np.nan)))
    throat = nose + int(np.nanargmin(out[nose:]))
    half = (out[nose] + out[throat]) / 2
    k = nose
    while k < throat and not out[k] < half:
        k += 1
    chin = z[k - 1]
    return np.where((ahead > out[throat]) & (P[:, 2] > chin - BELOW))[0], float(chin), float(out[throat])


def check_face(stage, mode=FULL, model="", version="", layer_hint=""):
    I, chin, _ = find_face(stage.rest(), stage.sk)
    cl = CheckList("face", model, version)
    if len(I) < COUNT or "head" not in stage.pkg.bones:
        return cl, {}
    rest, back = stage.rest()[I], np.linalg.inv(stage.pkg.bones["head"].rest)
    frames = frame_list(stage.n, mode)
    v, at = [], []
    for f in frames:
        M = np.asarray(stage.pose(float(f))["head"]) @ back
        d = np.linalg.norm(np.asarray(stage.positions(float(f)), float)[I] - rest @ M[:3, :3].T - M[:3, 3], axis=1) * 1000
        j = np.argpartition(d, -COUNT)[-COUNT:]
        j = j[np.argmin(d[j])]
        v.append(float(d[j]))
        at.append(int(I[j]))
    k = int(np.argmax(v))
    cov = Coverage(mode, {"frames": (len(frames), stage.n), "vertices": (len(I), len(I))}, subframes=0, includes=["face, jaw and the floor under the chin"])
    cl.series("face.follows_the_skull", "Face, jaw and chin stay as they are", v, *LIMITS, cov, frames=frames, region="face and chin", unit="mm against the skull, tenth largest",
              problem="skin under the chin is pushed or pulled: the chin gets shorter and the face looks smaller", layer=layer_hint, provisional=True,
              note=f"lower edge of the chin {chin * 1000:.0f} mm above the ground while standing", highlight={"points": [np.round(np.asarray(stage.positions(float(frames[k])), float)[at[k]], 5).tolist()]})
    return cl, {"frames": list(frames), "face": [round(x, 3) for x in v]}
