"""Do the modelled muscles behave like muscles? Their lines go round the bones, never jump, and pull the arm the right way.

Geometry only. Nothing here says whether a muscle is working, how hard, or what force it makes.

The third check is independent of how the muscles were laid out: it lifts the upper arm straight up in the plane of the shoulder blade, blade and
collarbone at rest, and looks at which lines get shorter. A line that gets shorter would lift the arm if it pulled, one that gets longer would lower
it; the change of length per angle is its lever arm. Which muscles must do which is taken from measurements on eight arms
(evidence record ``ackland_2008_lever_arms``): the side and the front of the shoulder muscle lift, teres major, the broad back muscle and the lower
part of the chest muscle lower. Only the direction is judged. The sizes were not available to this project and are reported without a verdict.
"""
from __future__ import annotations

import numpy as np

from .checks import CheckList
from .coverage import FULL, Coverage, frame_list
from .muscle_layer import MuscleLayer, _length
from .parallel import Workers
from .rotations import axis_angle, unit

CUT_MM = (1.0, 5.0)                          # warn, fail; the ribs of the skeleton checks use the same 5 mm. PROVISIONAL
JUMP_MM = (5.0, 12.0)                        # warn, fail: distance from an even movement between three neighbouring moments. PROVISIONAL
LEVER_MM = 3.0                               # smaller than this a line pulls neither up nor down clearly. PROVISIONAL
PLANE_DEG = 35.0                             # plane of the shoulder blade, forward of straight sideways
LIFT, LOWER = ("deltoid_middle", "deltoid_anterior"), ("teres_major", "latissimus_dorsi", "pectoralis_major_sternal")
SOURCE = "ackland_2008_lever_arms"
_JOB = None


def lever_arms(M, start=30.0, end=80.0, step=10.0):
    """{muscle: mean lever arm in mm over a straight lift in the plane of the blade}; positive = shortens while the arm goes up."""
    sk, s = M.sk, M.s
    lat, fwd, up = M.dirs["lat"], M.dirs["fwd"], M.dirs["up"]
    a = np.radians(PLANE_DEG)
    out = np.cos(a) * lat + np.sin(a) * fwd
    axis = unit(np.cross(-up, out))                              # turns the hanging arm towards ``out``
    b = M._bone("upperarm")
    R0 = sk.bones[b].rest[:3, :3]
    u = unit(M.ejc - M.gh)
    u = unit(u - (u @ axis) * axis)
    now = np.degrees(np.arctan2(u @ out, -(u @ up)))             # where the standing arm already is in that plane
    names = LIFT + LOWER
    A, L = np.arange(start, end + 1e-6, step), []
    for deg in A:
        P = M.paths(sk.fk({b: R0.T @ axis_angle(axis, deg - now) @ R0}), only=names)
        L.append([_length(P[n]).mean() for n in names])
    slope = np.polyfit(np.radians(A), np.array(L) * 1000, 1)[0]
    return {n: round(float(-v), 1) for n, v in zip(names, slope)}


def _moment(pose):
    out = {}
    for s, M in _JOB.items():
        S = M.state(pose)
        out[s] = {"cut": M.penetration(pose, S), "path": np.vstack([S[n]["path"] for n in M.names]), "relative": [float(S[n]["relative"].mean()) for n in M.names],
                  "ends": [float(S[n]["relative"].min()) for n in M.names] + [float(S[n]["relative"].max()) for n in M.names]}
    return out


def check_muscles(stage, mode=FULL, step=4, subframes=1, model="", version="", workers=None, spec=None):
    """The muscle rows of one movement. ``stage`` needs ``sk``, ``n`` and ``pose(t)``. Returns (CheckList, series)."""
    global _JOB
    from .adapter import thorax_of
    sk, th = stage.sk, thorax_of(stage.sk)
    fr = frame_list(stage.n, mode, step)
    halves = [f + (k + 1) / (subframes + 1) for f in range(stage.n - 1) for k in range(subframes)] if mode == FULL else []
    times = sorted([float(f) for f in fr] + halves)
    M = {s: MuscleLayer(sk, th, s, spec=spec) for s in ("R", "L")}
    seen, index, todo = {}, [], []
    bones = sorted({m[k] for q in M.values() for m in q.m for k in ("ob", "ib")} | {th.bone})
    for t in times:
        P = stage.pose(t)
        k = np.round(np.stack([P[b][:3] for b in bones]) * 1e7).astype(np.int64).tobytes()
        if k not in seen:
            seen[k] = len(todo)
            todo.append(P)
        index.append(seen[k])
    _JOB = M
    w = workers if workers is not None else 4
    if w > 1 and len(todo) > 3:
        with Workers(w) as ex:
            res = list(ex.map(_moment, todo))
    else:
        res = [_moment(p) for p in todo]
    names = M["R"].names
    whole = sum(t.is_integer() for t in times)
    dims = {"frames": (whole, stage.n), "muscles": (len(names), len(names)), "fibres": (sum(m["fibres"] for m in M["R"].m),) * 2}
    cov = Coverage(mode, dims, subframes=len(times) - whole, includes=[f"{len(todo)} distinct poses among {len(times)} moments", "ribs, ball of the joint and shaft of the upper arm"])
    cl, series = CheckList("muscles", model, version), {"times": [round(t, 4) for t in times], "muscles": names}
    plain = {m["name"]: m["plain"] for m in M["R"].m}
    for s in ("R", "L"):
        q = [res[i][s] for i in index]
        cut = np.array([[r["cut"][n]["depth_mm"] for n in names] for r in q])
        i, j = np.unravel_index(int(cut.argmax()), cut.shape)
        cl.add("muscle.bone", "Muscle lines go round the bones", "fail" if cut[i, j] > CUT_MM[1] else ("warn" if cut[i, j] > CUT_MM[0] else "ok"), cov, side=s, region=plain[names[j]], frame=times[i], value=cut[i, j], unit="mm inside",
               expected=f"up to {CUT_MM[0]:g} (fails above {CUT_MM[1]:g})", problem=f"the line of this muscle runs through the {q[i]['cut'][names[j]]['bone']}", layer="muscle layer", provisional=True)
        X = np.array([r["path"] for r in q])                     # moments, fibres, points, 3
        if mode == FULL and len(times) > 2:
            jump = np.linalg.norm(X[2:] - 2 * X[1:-1] + X[:-2], axis=3).max(2) * 1000
            own = np.repeat(np.arange(len(names)), [m["fibres"] for m in M[s].m])
            i, j = np.unravel_index(int(jump.argmax()), jump.shape)
            cl.add("muscle.jump", "Muscle lines move steadily", "fail" if jump[i, j] > JUMP_MM[1] else ("warn" if jump[i, j] > JUMP_MM[0] else "ok"), cov, side=s, region=plain[names[own[j]]], frame=times[i + 1], value=jump[i, j], unit="mm",
                   expected=f"up to {JUMP_MM[0]:g} (fails above {JUMP_MM[1]:g})", problem="the line of this muscle jumps from one side of the joint to the other", layer="muscle layer", provisional=True,
                   note="distance from an even movement between three neighbouring moments")
        lever = lever_arms(M[s])
        good = {n: v if n in LIFT else -v for n, v in lever.items()}
        n = min(good, key=good.get)
        cl.add("muscle.pull", "Muscles pull the arm the right way", "fail" if good[n] < 0 else ("warn" if good[n] < LEVER_MM else "ok"),
               Coverage(mode, {"named muscles": (len(good), len(good))}, includes=["a straight lift from 30 to 80 degrees with the blade at rest, not the exercise itself"]), side=s, region=plain[n], value=good[n], unit="mm lever arm",
               expected=f"at least {LEVER_MM:g} in the published direction", problem=f"this muscle would {'lower' if n in LIFT else 'lift'} the arm", layer="muscle layer", provisional=True, source=SOURCE,
               note="; ".join(f"{plain[k]} {v:+.0f}" for k, v in lever.items()) + " (mm, + lifts)")
        rel = np.array([r["relative"] for r in q])
        series[s] = {"relative_length": {n: np.round(rel[:, k], 4).tolist() for k, n in enumerate(names)}, "lever_arm_mm": lever,
                     "shortest_longest": {n: [round(min(r["ends"][k] for r in q), 3), round(max(r["ends"][k + len(names)] for r in q), 3)] for k, n in enumerate(names)}}
    return cl, series
