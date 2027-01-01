"""Do the signs of life look like life, and do they leave the exercise alone?

A blink is the fastest thing in the whole clip: the lid skin runs down over the eye in a tenth of a second and is stretched to three times its length on
the way, as real lids are. The checks of skin, evenness and face would rightly call that a fault anywhere else. So those parts are measured without the
named shapes in ``LIDS`` (``Stage.without``), with their own limits untouched, and the blink is measured here by rules of its own: the eye closes, the
lid stays in front of it, nothing else moves. Breathing and the lift of the chest stay in all other checks; here only their size is noted.

What the checks need to know about the lids (edge, points left behind at the eye, line of the lower lid) is written into the played form by
``tools/add_life.py``.
"""
from __future__ import annotations

import numpy as np

from .checks import CheckList
from .coverage import FAST, FULL, Coverage
from .meshops import intersecting_triangles, same_place

LIDS = ("life_lid_half", "life_lid_closed")
WITHOUT_LIDS = ("skin", "contours", "transfer", "smooth", "face")         # parts of a verification that look at the skin without the blink
OPEN = (0.1, 0.5)                                                        # mm that stay open in the closed eye
IN_FRONT = (0.02, 0.0)                                                   # mm in front of the eye at the nearest place
COVERED_S = (0.20, 0.40)                                                 # the eye is more than half covered for at most ...
SHORT_S = (0.04, 0.02)                                                   # ... and at least
ELSEWHERE, IDLE = (0.02, 0.10), (0.01, 0.05)                             # mm outside the reach of the lids; mm between the blinks
BREATH, LIFT = (6.0, 10.0), (20.0, 30.0)                                 # mm
REACH_M, MIDDLE = 0.013, 0.8


def to_head(places, standing):
    """Rotation and shift that lay the head of a frame back onto the standing head, from points that do not belong to the lids."""
    a, b = places.mean(0), standing.mean(0)
    U, _, Vt = np.linalg.svd((places - a).T @ (standing - b))
    D = np.diag([1, 1, np.sign(np.linalg.det(U @ Vt))])
    Q = U @ D @ Vt
    return lambda V: (V - a) @ Q + b


def still_open(edge, lower, middle=MIDDLE):
    """Largest way (mm) by which the lowered edge of the lid stays above the line of the lower lid, over the middle part of the eye; negative: it overlaps."""
    lower = np.asarray(lower, float)
    x0, x1 = edge[:, 0].min(), edge[:, 0].max()
    m = np.abs(edge[:, 0] - (x0 + x1) / 2) <= middle * (x1 - x0) / 2
    return float((edge[m, 2] - np.interp(edge[m, 0], lower[:, 0], lower[:, 1])).max() * 1000)


def in_front(lid, eye, top, side_m=0.002, near_edge_m=3e-4):
    """Least distance (mm) of lid points in front of the eye's surface behind them. All seen from the front, the person looks towards -y."""
    from scipy.interpolate import LinearNDInterpolator
    top = top[np.argsort(top[:, 0])]
    m = (lid[:, 0] > top[0, 0] + side_m) & (lid[:, 0] < top[-1, 0] - side_m)
    m &= lid[:, 2] < np.interp(lid[:, 0], top[:, 0], top[:, 2]) - near_edge_m                       # below the open lid line, where the eye is
    if not m.any():
        return np.inf
    gap = (LinearNDInterpolator(eye[:, [0, 2]], eye[:, 1])(lid[m][:, 0], lid[m][:, 2]) - lid[m][:, 1]) * 1000
    gap = gap[np.isfinite(gap)]
    return float(gap.min()) if len(gap) else np.inf


def covered(closure, fps):
    """[(frame of the largest closure, seconds for which the eye is more than half covered), ...] of a closure course that runs round."""
    c = np.asarray(closure, float)
    n = len(c)
    start = int(np.argmin(c))
    c = np.r_[np.roll(c, -start), c[start]]
    out, f = [], 0
    while f < n:
        if c[f] <= 0:
            f += 1
            continue
        g = f
        while g < n and c[g] > 0:
            g += 1
        fine = np.linspace(f - 1, g, (g - f + 1) * 200 + 1)
        out.append(((f + int(np.argmax(c[f:g])) + start) % n, float((np.interp(fine, np.arange(n + 1), c) > 0.5).mean() * (g - f + 1) / fps)))
        f = g
    return out


def check_life(stage, mode=FULL, model="", version="", fps=20.0, layer_hint=""):
    cl, series = CheckList("signs of life", model, version), {}
    r = stage.runtime.meshes.get(stage.body.name) if stage.runtime is not None else None
    names = list((r.report or {}).get("life_shapes", [])) if r is not None else []
    if not names:
        return cl, series
    K, n = r.curve.shape[1], stage.n
    col = {q: K - len(names) + i for i, q in enumerate(names)}
    full = lambda frames, points, what: Coverage(FULL, {"frames": (frames, frames), "vertices": (points, points)}, subframes=0, includes=[what])
    add = dict(layer=layer_hint or "signs of life (tools/add_life.py)", provisional=True)

    if "life_lid_closed" in col and (r.report or {}).get("lids"):
        half, shut = r.curve[:n, col["life_lid_half"]], r.curve[:n, col["life_lid_closed"]]
        closure = 0.5 * half + shut
        blinks = covered(closure, fps)
        busy = np.unique([q % n for f in np.where(closure > 0)[0] for q in (f - 1, f)])
        times = [f + u for f in busy for u in ((0.0, 0.5) if mode != FAST else (0.0,)) if f + u <= n - 1]
        rest = np.asarray(stage.rest(stage.body), float)
        eyes = r.report["lids"]
        lid_of = [np.asarray(e["lid"], int) for e in eyes]
        every = np.unique(np.concatenate(lid_of))
        from scipy.spatial import cKDTree
        far = cKDTree(np.concatenate([rest[np.asarray(e["edge"], int)] for e in eyes])).query(rest)[0]
        head = np.where((far < 0.05) & (far > 0.02))[0]                  # the face round the eyes, not the lids
        near = np.zeros(len(rest), bool)
        near[far < 0.018] = True
        tri = np.where(near[r.tris].any(1))[0]
        same = same_place(rest)
        known = {tuple(sorted(q)) for q in intersecting_triangles(rest, r.tris, subset=tri, same=same)[0].tolist()}
        open_mm, front_mm, crossing, outside = {}, [], [], []
        for t in times:
            P = np.asarray(stage.positions(float(t)), float)
            with stage.without(LIDS):
                P0 = np.asarray(stage.positions(float(t)), float)
            outside.append(float(np.linalg.norm(P - P0, axis=1)[far > REACH_M].max() * 1000))
            back = to_head(P0[head], rest[head])
            H = back(P)
            least = np.inf
            for e, lid in zip(eyes, lid_of):
                left = np.asarray(e["left_behind"], int)
                top = rest[left]
                q = (rest[:, 0] > top[:, 0].min() - 0.003) & (rest[:, 0] < top[:, 0].max() + 0.003) & (np.abs(rest[:, 2] - top[:, 2].mean()) < 0.02) & (np.abs(rest[:, 1] - np.median(top[:, 1])) < 0.02)
                q[every] = False
                q &= rest[:, 2] < np.interp(rest[:, 0], *top[np.argsort(top[:, 0])][:, [0, 2]].T) + 5e-4
                least = min(least, in_front(H[lid], H[q], H[left]))
            front_mm.append(least)
            pairs, at = intersecting_triangles(P, r.tris, subset=tri, same=same)
            new = [k for k, q in enumerate(pairs.tolist()) if tuple(sorted(q)) not in known]
            crossing.append((len(new), [np.round(at[k], 5).tolist() for k in new[:40]]))
            if float(t).is_integer() and any(int(t) == f for f, _ in blinks):
                open_mm[int(t)] = max(still_open(H[np.asarray(e["edge"], int)], e["lower"]) for e in eyes)
        cov = Coverage(mode, {"frames": (len(times), len(times)), "vertices": (len(every), len(every))}, subframes=0, includes=["both eyes, every frame and half frame of every blink"])
        fr = sorted(open_mm)
        cl.series("life.eyes_close", "The eyes really close", [open_mm[f] for f in fr], *OPEN, cov, frames=fr, region="eyelids", unit="mm open at the closed eye",
                  problem="the lid stops before it reaches the lower lid", note=f"{len(blinks)} blinks", **add)
        cl.series("life.lid_in_front", "The lid stays in front of the eye", front_mm, *IN_FRONT, cov, frames=times, higher_is_worse=False, region="eyelids", unit="mm in front of the eye at the nearest place",
                  problem="the eye shows through the lid", **add)
        k = int(np.argmax([c[0] for c in crossing]))
        cl.add("life.lids_cross", "Lids and eyes do not cut into each other", "fail" if crossing[k][0] else "ok", cov, region="eyelids", frame=times[k], value=crossing[k][0], unit="crossing triangle pairs",
               expected="none", problem="lid skin and eye cross during the blink", highlight={"points": crossing[k][1]}, limits=(0, 0), **add)
        f, s = max(blinks, key=lambda q: q[1])
        cl.add("life.blink_time.longest", "A blink is short", "fail" if s > COVERED_S[1] else "warn" if s > COVERED_S[0] + 1e-9 else "ok", cov, region="eyelids", frame=f, value=s, unit="seconds more than half covered",
               expected=f"up to {COVERED_S[0]:g}", problem="the person seems to fall asleep", limits=COVERED_S, **add)
        f, s = min(blinks, key=lambda q: q[1])
        cl.add("life.blink_time.shortest", "A blink can be seen", "fail" if s < SHORT_S[1] else "warn" if s < SHORT_S[0] - 1e-9 else "ok", cov, region="eyelids", frame=f, value=s, unit="seconds more than half covered",
               expected=f"at least {SHORT_S[0]:g}", problem="the blink is a flicker", limits=SHORT_S, **add)
        cl.series("life.only_lids_move", "A blink moves the lids and nothing else", outside, *ELSEWHERE, cov, frames=times, region="face", unit="mm outside the reach of the lids", problem="the blink pulls at the face", **add)
        calm = np.setdiff1d(np.arange(n), busy)
        idle = np.abs(half[calm, None, None] * r.shapes[col["life_lid_half"]][None] + shut[calm, None, None] * r.shapes[col["life_lid_closed"]][None]).max(axis=(1, 2)) * 1000 if len(calm) else np.zeros(1)
        cl.series("life.eyes_open", "Between the blinks the face is the approved face", idle, *IDLE, full(len(calm), len(every), "every frame outside the blinks"), frames=calm if len(calm) else [0], region="eyelids",
                  unit="mm by the lids", problem="the lids are never quite open", **add)
        series["blinks"] = [{"frame": int(f), "covered_s": s} for f, s in blinks]
        series["in_front_mm"] = [round(float(x), 4) for x in front_mm]

    def largest(prefix):
        k = [c for q, c in col.items() if q.startswith(prefix)]
        D = np.stack([np.linalg.norm(np.tensordot(r.at(f)[k], r.shapes[k], axes=(0, 0)), axis=1).max() * 1000 for f in range(n)]) if k else None
        return D
    for prefix, id, title, limits, unit, problem in (("life_breath", "life.breath", "Breathing stays small", BREATH, "mm by breathing alone", "the trunk pumps"),
                                                     ("life_chest_lift", "life.chest_lift", "The chest rises with the arms and no further", LIFT, "mm with the raised arms", "the chest jumps")):
        v = largest(prefix)
        if v is not None:
            cl.series(id, title, v, *limits, full(n, len(r.vertices), "every frame"), frames=range(n), region="chest" if "chest" in prefix else "trunk", unit=unit, problem=problem,
                      note="size chosen, not measured on people", **add)
            series[prefix] = [round(float(x), 3) for x in v]
    return cl, series
