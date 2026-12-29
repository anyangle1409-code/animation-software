"""Even out crumpled slivers along the seams of a model copy, in a solved surface (tools/solve_tissue.py). See hgpt_engine/seams.py.

    python3 tools/even_seams.py CASE.json SOLVED.npz OUT.npz

Only points of slivers and the short edges round them move, by the same rule at every moment. The record is kept in the new file and printed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import meshops as mo, seams          # noqa: E402
from hgpt_engine.case import Case                      # noqa: E402


def main(a):
    case, src, out = Case.load(a[0]), a[1], a[2]
    if Path(out).exists():
        sys.exit(f"{out} exists already")
    z = dict(np.load(src, allow_pickle=False))
    meta = json.loads(str(z["meta"]))
    if "slivers" in meta:
        sys.exit("this surface was evened already")
    st = case.stage
    T, idx = st.body.tris, z["idx"]
    at = np.full(st.body.n, -1)
    at[idx] = np.arange(len(idx))
    t = at[T[(at[T] >= 0).all(1)]]
    rest, E = st.rest()[idx], mo.edges_of(t)
    P = z["P"].astype(float)
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), 1)
    u, c = np.unique(e, axis=0, return_counts=True)
    edge = np.isin(np.arange(len(idx)), u[c == 1])
    allowed = ~mo.grow(edge | (z["w"] < 0.999), E, 3)
    frames = [p.copy() for p in P]
    before = [len(mo.intersecting_triangles(p, t)[0]) for p in (P[0], P[-1])]
    rec = seams.settle(rest, t, frames, allowed)
    rec["crossings_first_last"] = [before, [len(mo.intersecting_triangles(p, t)[0]) for p in (frames[0], frames[-1])]]
    meta["slivers"] = rec
    z["P"], z["meta"] = np.stack(frames).astype(np.float32), json.dumps(meta)
    np.savez_compressed(out, **z)
    print(json.dumps(rec))


if __name__ == "__main__":
    main(sys.argv[1:])
