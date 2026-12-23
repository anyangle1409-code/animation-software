"""Keep the clothes on the outside of the solved skin, and find the skin that may be left out of an export.

    python3 tools/fit_garments.py PACKAGE PROFILE ADAPTER MOTION OUT.npz --tissue R.npz L.npz [--hands R.npz L.npz]

Needs scipy (offline authoring). Every garment the arms move is worn as elastic fabric (hgpt_engine/garment.py) from the standing pose
through the whole exercise. OUT holds its positions in every distinct pose, and one mask over the body: skin that is safely covered in
every pose and may therefore be left out of an export.
"""
from __future__ import annotations

import json
import multiprocessing as mp
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import meshops as mo                                     # noqa: E402
from hgpt_engine.deform import apply, blend_matrices, rest_delta, skin_matrices   # noqa: E402
from hgpt_engine.garment import ClothSheet, GarmentFit, erode, wear         # noqa: E402
from hgpt_engine.layers import HandShapes, TissueResult, distinct_frames, smooth_in_time   # noqa: E402
from hgpt_engine.skeleton_checks import interpolate_basis                   # noqa: E402
from hgpt_engine.stage import Stage                                         # noqa: E402

_G = {}
ENTER = 10                                       # steps from standing to the first pose of the exercise


def _body(k):
    """Body surface number k of the run: first from standing into the exercise, then its distinct poses."""
    st, reps = _G["stage"], _G["reps"]
    if k >= ENTER - 1:
        return st.positions(reps[k - ENTER + 1])
    m, b1, u = st.body, st.bases[reps[0]], (k + 1) / ENTER
    B1 = blend_matrices(m, skin_matrices(st.pkg, st.ev.pose(b1)))
    co = m.with_keys(st.ev.static_values(m))
    D = rest_delta(B1, st.positions(reps[0]), co)[0]
    P = st.ev.pose(interpolate_basis({n: np.eye(4) for n in b1}, b1, u))
    return apply(blend_matrices(m, skin_matrices(st.pkg, P)), co + u * D)


def _half(a):
    """One side of a garment through the whole run (``side`` 0 = the whole garment)."""
    name, side = a
    st, g = _G["stage"], _G["stage"].pkg.mesh(name)
    fit, G0 = _G["fit"], _G["fit"].G0
    x = G0 @ st.sk.anatomical_right
    fixed = np.zeros(len(G0), bool) if side == 0 else x * side < 0.012
    sheet = ClothSheet(G0, g.tris, fit, fixed)
    X, rec = wear(sheet, _G["bodies"])
    X, rec = X[ENTER - 1:], rec[ENTER - 1:]
    # steady over the poses: even out the movement, then let the fabric settle on the body again
    U = smooth_in_time(np.stack(X) - G0, len(X))
    sheet.o["iterations"] = 12
    out = []
    for u, B, r in zip(U, _G["bodies"][ENTER - 1:], rec):
        Y, r2 = sheet.step(G0 + u, B, fit.prepare(B))
        out.append(Y)
        r["least_gap_mm"] = r2["least_gap_mm"]
    return np.stack(out), rec


def _measure(k):
    name, G, f = _G["name"], _G["result"], _G["fit"]
    st, B, X = _G["stage"], _G["bodies"][ENTER - 1 + k], G[k]
    s = mo.edge_stretch(f.G0, X, st.pkg.mesh(name).edges)[0]
    return f.covered(X, B, st.body.n), float(np.percentile(s, 99.9)), float(np.percentile(s, 0.1))


def main(a):
    i = a.index("--tissue")
    st = Stage(a[0], json.loads(Path(a[3]).read_text()), a[2], a[1], tissue=TissueResult({"R": a[i + 1], "L": a[i + 2]}))
    if "--hands" in a:
        j = a.index("--hands")
        st.hands = HandShapes({"R": a[j + 1], "L": a[j + 2]}, st.sk)
    t0 = time.time()
    reps, index = distinct_frames([np.concatenate([np.asarray(b[k])[:3].ravel() for k in sorted(b)]) for b in st.bases])
    _G.update(stage=st, reps=reps)
    fork = mp.get_context("fork")
    with ProcessPoolExecutor(4, mp_context=fork) as ex:
        _G["bodies"] = list(ex.map(_body, range(ENTER - 1 + len(reps))))
    print("body surfaces ready, %.0f s" % (time.time() - t0), flush=True)
    owned = {str(s[k]) for s in st.tissue.side.values() for k in s if k.endswith("_name")}
    B0, out, hide = st.rest(), {}, np.ones(st.body.n, bool)
    moving = 0
    for name in sorted(owned):
        g = st.pkg.mesh(name)
        far = st.positions(reps[-1], g) - st.rest(g)
        if np.linalg.norm(far, axis=1).max() < 0.001:                       # clothes the arms do not move stay exactly as the model wears them
            continue
        fit = _G["fit"] = GarmentFit(st.rest(g), g.tris, B0, st.body.tris)
        mid = np.abs(fit.G0 @ st.sk.anatomical_right) < 0.012
        sides = (1, -1) if np.linalg.norm(far[mid], axis=1).max() < 0.004 else (0,)
        with ProcessPoolExecutor(2, mp_context=fork) as ex:
            res = list(ex.map(_half, [(name, s) for s in sides]))
        X = res[0][0].copy()
        for (Y, _), s in zip(res[1:], sides[1:]):
            m = (fit.G0 @ st.sk.anatomical_right) * s >= 0.012
            X[:, m] = Y[:, m]
        rec = [r for _, q in res for r in q]
        _G.update(name=name, result=X)
        with ProcessPoolExecutor(4, mp_context=fork) as ex:
            ms = list(ex.map(_measure, range(len(reps))))
        hide &= np.all([q[0] for q in ms] + [fit.covered(fit.G0, B0, st.body.n)], axis=0)
        acc = np.linalg.norm(X[2:] - 2 * X[1:-1] + X[:-2], axis=2).max() * 1000
        info = {"garment": name, "poses": len(reps), "largest_move_mm": round(float(np.linalg.norm(X - fit.G0, axis=2).max() * 1000), 1), "least_gap_mm": min(r["least_gap_mm"] for r in rec),
                "stretch_p99_9": round(max(q[1] for q in ms), 2), "squeeze_p0_1": round(min(q[2] for q in ms), 2), "jerk_mm_per_frame2": round(float(acc), 2), "seconds": round(time.time() - t0)}
        print(info, flush=True)
        out.update({f"g{moving}_name": name, f"g{moving}_P": X.astype(np.float32), f"g{moving}_info": json.dumps(info)})
        moving += 1
    if not moving:
        sys.exit("no garment moves with this exercise")
    hide = erode(hide, st.body.edges, 2)
    np.savez_compressed(a[4], **out, hide=np.where(hide)[0], reps=np.array(reps), rep_of_frame=np.array([reps[i] for i in index]))
    print("saved", a[4], "skin that is covered in every pose:", int(hide.sum()), "vertices")


if __name__ == "__main__":
    main(sys.argv[1:])
