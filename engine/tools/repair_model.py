"""Find digits that a source model stores inside out and turn them right side out, beside the package (needs scipy).

    python3 tools/repair_model.py PACKAGE PROFILE ADAPTER [--write]

The source file and the package itself are not changed: with ``--write`` the repair is saved as ``repairs.npz`` next
to them and loaded as one more static shape. Bone weights that jump from vertex to vertex where a part was turned out are evened out as
well, in the same file. Without ``--write`` the tool only reports. What cannot be repaired by moving
vertices (skin that is wired to the wrong place) is reported as crossings that remain: a defect of the source mesh.
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import repair as rp                              # noqa: E402
from hgpt_engine.adapter import load_config                       # noqa: E402
from hgpt_engine.deform import ModelPackage                       # noqa: E402
from hgpt_engine.grip import DIGITS, HandModel                    # noqa: E402
from hgpt_engine.ownership import make_evaluator                  # noqa: E402
from hgpt_engine.skeleton import Skeleton                         # noqa: E402

REACH = 0.085            # metres around the digit's base that are examined


def hand(args):
    pkg_dir, profile, adapter, side = args
    pkg, sk = ModelPackage(pkg_dir), Skeleton.from_profile(profile)
    ev, me = make_evaluator(pkg, load_config(adapter)), pkg.body
    rest = me.with_keys(ev.key_values(me, ev.pose({})))
    from hgpt_engine.adapter import thorax_of
    from hgpt_engine.arm import ArmChain
    from hgpt_engine.girdle import GirdleSolver
    ch = ArmChain(sk, GirdleSolver(sk, thorax_of(sk)))
    h = HandModel(pkg, sk, side, ch.side[side], rest, me.tris)
    P = h.to_hand(rest)
    T = me.tris[:, ::-1] if np.linalg.det(h.H.T @ h.M) < 0 else me.tris
    out, Y, refit = {}, P, np.zeros(me.n, bool)
    for d in DIGITS:
        mid = 0.5 * (h.head[f"{d}_2"] + h.head[f"{d}_3"])
        w = float(rp.winding(P, T, mid[None])[0])
        out[d] = {"winding": round(w, 2)}
        if w < -0.5:
            Y, out[d] = rp.turn_out(Y, T, me.edges, h.head[f"{d}_2"], h.head[f"{d}_tip"], h.axis[f"{d}_2"], REACH)
            refit[out[d].pop("_refitted", [])] = True
    return side, (Y @ h.H.T + h.wjc) @ h.M - (P @ h.H.T + h.wjc) @ h.M, out, refit


def main(a):
    with ProcessPoolExecutor(2) as ex:
        res = list(ex.map(hand, [(*a[:3], s) for s in "RL"]))
    delta, rec = sum(r[1] for r in res), {r[0]: r[2] for r in res}
    pkg = ModelPackage(a[0])
    me = pkg.body
    i, b, w, q = rp.even_weights(me.w_bone, me.w, me.edges, res[0][3] | res[1][3], len(pkg.order))
    rec["bone_weights"] = q
    print(json.dumps(rec, indent=1))
    if "--write" in a and np.abs(delta).max() > 1e-6:
        print("saved", rp.write_repairs(a[0], me.name, "HGPT_ENGINE_REPAIR_INSIDE_OUT", delta, rec, weights=(i, b, w)))


if __name__ == "__main__":
    main(sys.argv[1:])
