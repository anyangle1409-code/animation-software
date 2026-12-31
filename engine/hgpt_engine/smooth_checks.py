"""Does the surface move evenly, or does it jump, flicker or snap?

A pop of a few millimetres between two frames is easy to see and hides in every check that looks at single frames. Each point is followed in the
frame of the bone that holds it most, so that the movement of the limb itself does not count. Judged is the change of its speed from one frame to
the next (second difference); for the normals, which show a flicker of the shading before the shape moves visibly, the same. The tenth largest
value of an area counts: ten points that jump are a visible spot, a single point is not.

A smooth glide of 60 mm within 29 frames has 0.4 mm per frame and frame at most; the limits are 1 and 3. They hold for 20 frames per second and
are scaled for other rates. Moments between two frames are blended evenly by the player and cannot jump by themselves.

One place is looked at more closely: where a repetition ends and the next one begins, and where the player goes from the last frame back to the
first. Every pose there is solved from another neighbour than its follower, so a fault shows as a snap that comes back with every repetition. It may
be a small one, in the crook of the elbow for instance; therefore the single largest point counts there, not the tenth largest.
"""
from __future__ import annotations

import numpy as np

from .checks import CheckList
from .coverage import FULL, Coverage
from .meshops import vertex_normals

AREAS = {
    "shoulder": ("shoulder, chest and armpit", ("chest", "front_shoulder", "side_shoulder", "back_shoulder", "front_fold", "back_fold", "armpit_hollow", "armpit_inner_wall", "armpit_outer_wall",
                                                "lat", "teres", "side_ribs", "shoulder_blade", "upper_back", "neck_shoulder")),
    "arm": ("upper arm, elbow and forearm", ("upper_arm_front", "upper_arm_back", "elbow", "forearm")),
    "hand": ("hand and fingers", ("hand",)),
    "rest": ("belly, lower back, head and legs", ("belly", "lower_back", "head", "legs", "other")),
}
LIMITS = {"skin": (1.0, 3.0), "normal": (3.0, 8.0)}              # mm and degrees per frame and frame at 20 frames per second
COUNT = 10
RESTART = (2.0, 3.0)                                             # the same for the single largest point where a repetition begins again. 3 mm is also the most that ``tools/close_loop.py`` may spread
SAME_POSE = 1e-4                                                 # two poses are the same when no number of their bone matrices differs by more (metres and shares of a turn)


def restarts(stage, tolerance=SAME_POSE):
    """(frames per repetition, [first frame of every repetition], whether the film closes) from the movement of the bones alone.

    The film closes when the step from its last frame to its first is not larger than twice the largest step inside it: it may then be played round and round."""
    B = np.array([[np.asarray(stage.pose(float(f))[b], float) for b in stage.pkg.order] for f in range(stage.n)]).reshape(stage.n, -1)
    n = len(B)
    if n < 3:
        return n, [0], False
    step = np.abs(np.diff(B, axis=0)).max(1)
    closes = bool(np.abs(B[-1] - B[0]).max() <= 2 * max(step.max(), tolerance))
    if step.max() < tolerance:                                   # nothing moves
        return n, [0], closes
    for p in range(2, n // 2 + 1):
        if n % p == 0 and np.abs(B[p:] - B[:-p]).max() < tolerance:
            return p, list(range(0, n, p)), closes
    return n, [0], closes


def follow(X, pose, dominant, order):
    """Points in the frame of the bone that holds them most."""
    out = np.array(X, float)
    for b in np.unique(dominant):
        if b >= 0:
            i, M = np.where(dominant == b)[0], pose[order[b]]
            out[i] = (X[i] - M[:3, 3]) @ M[:3, :3]
    return out


def turned(N, pose, dominant, order):
    out = np.array(N, float)
    for b in np.unique(dominant):
        if b >= 0:
            i = np.where(dominant == b)[0]
            out[i] = N[i] @ pose[order[b]][:3, :3]
    return out


def check_smooth(stage, mode=FULL, model="", version="", layer_hint="", fps=None):
    """Always examines every frame: a jump cannot be found in a sample."""
    import hashlib
    me, order = stage.body, stage.pkg.order
    R, dom = stage.regions(), stage.body.dominant_bone()
    fps = float(fps or (stage.motion or {}).get("fps", 20))
    k = (fps / 20.0) ** 2                                        # the same movement at more frames per second changes less from frame to frame
    seen, index, Y, N = {}, [], [], []
    for f in range(stage.n):
        X = np.asarray(stage.positions(float(f)), float)
        h = hashlib.blake2b(np.round(X * 1e6).astype(np.int64).tobytes(), digest_size=16).digest()
        if h not in seen:
            seen[h] = len(Y)
            P = stage.pose(float(f))
            Y.append(follow(X, P, dom, order).astype(np.float32))
            N.append(turned(vertex_normals(X, me.tris), P, dom, order).astype(np.float32))
        index.append(seen[h])
    own = {a: np.where(R.mask(*names))[0] for a, (_, names) in AREAS.items()}
    done = {}

    def second(i):
        key = (index[i - 1], index[i], index[i + 1])
        if key not in done:
            a, b, c = key
            dy = np.linalg.norm(Y[a] - 2 * Y[b] + Y[c], axis=1) * 1000 * k
            dn = np.degrees(np.linalg.norm(N[a] - 2 * N[b] + N[c], axis=1)) * k
            r = {}
            for area, I in own.items():
                for name, d in (("skin", dy), ("normal", dn)):
                    if len(I) < COUNT:
                        continue
                    j = np.argpartition(d[I], -COUNT)[-COUNT:]
                    j = int(I[j[np.argmin(d[I[j]])]])
                    r[area, name] = (float(d[j]), j, int((d[I] > LIMITS[name][0]).sum()))
            done[key] = r
        return done[key]
    frames = list(range(1, stage.n - 1))
    rec = [second(i) for i in frames]
    cl = CheckList("smooth", model, version)
    cov = Coverage(FULL, {"frames": (stage.n, stage.n), "vertices": (me.n, me.n)}, subframes=0, includes=[f"{len(done)} different steps among {len(frames)}", "moments between frames are even blends of two frames"])
    series = {"frames": frames}
    for area, (what, _) in AREAS.items():
        for name, title, unit, prob in (("skin", "Skin moves evenly", "mm per frame and frame, tenth largest", "a patch of skin jumps from one frame to the next"),
                                        ("normal", "Shading moves evenly", "degrees per frame and frame, tenth largest", "the shading of a patch flickers")):
            if (area, name) not in rec[0]:
                continue
            v = [r[area, name][0] for r in rec]
            i = int(np.argmax(v))
            p = rec[i][area, name][1]
            cl.series(f"smooth.{name}.{area}", f"{title}: {what}", v, *LIMITS[name], cov, frames=frames, side=R.side[p] or None, region=what, unit=unit, problem=prob, layer=layer_hint, provisional=True,
                      note=f"{rec[i][area, name][2]} points above {LIMITS[name][0]:g}", highlight={"points": [np.round(np.asarray(stage.positions(float(frames[i]))[p], float), 5).tolist()]})
            series[f"{name}.{area}"] = [round(x, 4) for x in v]
    _check_restart(cl, stage, Y, index, own, R, k, me, layer_hint)
    return cl, series


def _check_restart(cl, stage, Y, index, own, R, k, me, layer_hint):
    """The single largest change of speed where a repetition, or the film, begins again."""
    per, starts, closes = restarts(stage)
    n = stage.n
    joints = [(s, "the next repetition begins") for s in starts if s] + ([(0, "the film starts again")] if closes else [])
    if not joints or n < 4:
        return
    cov = Coverage(FULL, {"places": (len(joints), len(joints)), "vertices": (me.n, me.n)}, subframes=0, includes=[f"{len(starts)} repetition(s) of {per} frames found from the bones", "the film closes" if closes else "the film does not close: its end is not judged"])
    for area, (what, _) in AREAS.items():
        I = own[area]
        if not len(I):
            continue
        best = None
        for s, why in joints:
            for i in (s - 1, s):                                 # a jump shows in the frame before it and in the frame after it
                a, b, c = (index[(i + j) % n] for j in (-1, 0, 1))
                d = np.linalg.norm(Y[a][I] - 2 * Y[b][I] + Y[c][I], axis=1) * 1000 * k
                j = int(np.argmax(d))
                if best is None or d[j] > best[0]:
                    best = float(d[j]), int(I[j]), i % n, why, int((d > RESTART[0]).sum())
        v, p, f, why, many = best
        cl.series(f"smooth.restart.{area}", f"No snap where the movement begins again: {what}", [v], *RESTART, cov, unit="mm per frame and frame, largest single point", frames=[int(f)], side=R.side[p] or None, region=what,
                 problem="a spot of skin snaps each time the movement starts again", layer=layer_hint, provisional=True, note=f"{why}; {many} points above {RESTART[0]:g}",
                 highlight={"points": [np.round(np.asarray(stage.positions(float(f))[p], float), 5).tolist()]})
