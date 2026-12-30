"""Close the small step between the last and the first pose of a looping exercise, in a solved surface (tools/solve_tissue.py).

    python3 tools/close_loop.py CASE.json SOLVED.npz OUT.npz [--poses 5]

Every pose is solved from its neighbour, the first one from the standing body, so where a repetition starts again the skin can lie a little differently although the
bones move on evenly. What the step has more than its neighbours is shared out over a few poses on both sides and fades to nothing. Refused where the poses there are
not one slow, even movement, where a point would move further than a small limit, or where skin would pass through skin.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import meshops as mo          # noqa: E402

LIMIT_MM = 3.0


def close(P, poses=5):
    """(evened copy, record) of positions ``P`` (poses, points, 3) whose last pose is followed by the first."""
    n = len(P)
    if n < 2 * poses + 2:
        raise ValueError("too few poses to share the step out")
    P = np.asarray(P, float)
    extra = (P[0] - P[-1]) - ((P[-1] - P[-2]) + (P[1] - P[0])) / 2
    t = (np.arange(poses) + 0.5) / poses
    share = 0.5 * (1 - t * t * (3 - 2 * t))
    out = P.copy()
    for k in range(poses):
        out[k] -= share[k] * extra
        out[n - 1 - k] += share[k] * extra
    size = lambda v: float(np.sort(np.linalg.norm(v, axis=1))[-10:].min() * 1000)
    after = (out[0] - out[-1]) - ((out[-1] - out[-2]) + (out[1] - out[0])) / 2
    return out, {"poses": poses, "extra_step_mm": [round(size(extra), 3), round(size(after), 3)], "moved_mm_max": round(float(np.linalg.norm(out - P, axis=2).max() * 1000), 3)}


def main(a):
    from hgpt_engine.case import Case
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    src, out = a[1], a[2]
    if Path(out).exists():
        sys.exit(f"{out} exists already")
    z = dict(np.load(src, allow_pickle=False))
    meta = json.loads(str(z["meta"]))
    if "loop_closed" in meta:
        sys.exit("this surface was closed already")
    index = z["rep_of_frame"]
    if index[0] != z["frames"][0] or not any(p == z["frames"][-1] and q == z["frames"][0] for p, q in zip(index, np.roll(index, -1))):
        sys.exit("the last pose is not followed by the first in this movement")
    k = int(opt.get("poses", 5))
    new, rec = close(z["P"], k)
    if rec["moved_mm_max"] > LIMIT_MM:
        sys.exit(f"not a small step: a point would move {rec['moved_mm_max']} mm")
    T = Case.load(a[0]).stage.body.tris
    at = np.full(T.max() + 1, -1)
    at[z["idx"]] = np.arange(len(z["idx"]))
    t = at[T[(at[T] >= 0).all(1)]]
    rec["crossings"] = [[len(mo.intersecting_triangles(q[i], t)[0]) for i in [*range(-k, 0), *range(k)]] for q in (z["P"].astype(float), new)]
    if any(b > a for a, b in zip(*rec["crossings"])):
        sys.exit(f"skin would pass through skin: {rec['crossings']}")
    meta["loop_closed"] = rec
    z["P"], z["meta"] = new.astype(np.float32), json.dumps(meta)
    np.savez_compressed(out, **z)
    print(json.dumps(rec))


if __name__ == "__main__":
    main(sys.argv[1:])
