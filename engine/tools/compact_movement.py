"""Bone weights made for one movement, so that a phone needs only a few corrective shapes for it (see ``hgpt_engine/compact.py``).

    python3 tools/compact_movement.py CASE.json OUT.npz [--shapes 10] [--emphasis 38-50:2.5,0-10:1.6] [--positions OUT.npy]

Reads the solved skin of every different pose of the case, gives each moving point the bones it really moves with, and says how far
the movement written with that many shapes is from the solved one. The model's own weights are not touched: OUT.npz goes to
``build_runtime.py --weights OUT.npz --shapes N``. ``--emphasis`` counts the poses of a frame range more (reference positions);
``--positions`` also writes the rewritten places (different poses, points, 3). Hands keep the weights of the closed hand.
Private data: never committed.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import compact                                     # noqa: E402
from hgpt_engine.case import Case                                   # noqa: E402
from hgpt_engine.deform import skin_matrices                        # noqa: E402
from hgpt_engine.reference_clip import refuse                       # noqa: E402
from hgpt_engine.runtime import distinct_frames                     # noqa: E402

STILL_M = 2e-4                                                      # a point that never leaves its resting place keeps its weights


def emphasis(text, frames):
    """Weight of every pose from ``from-to:weight,…`` (1 elsewhere)."""
    e = np.ones(len(frames))
    for part in filter(None, (text or "").split(",")):
        span, w = part.split(":")
        a, b = (int(x) for x in span.split("-"))
        e[(np.array(frames) >= a) & (np.array(frames) <= b)] = float(w)
    return e


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(2, len(a) - 1) if a[i].startswith("--")}
    t, case = time.time(), Case.load(a[0])
    refuse(case.motion, "compact_movement.py")
    st, body, order = case.stage, case.stage.body, list(case.stage.pkg.order)
    st.runtime = None
    reps, _ = distinct_frames([np.concatenate([np.asarray(b[k])[:3].ravel() for k in sorted(b)]) for b in st.bases])
    P = np.stack([st.positions(f).astype(np.float32) for f in reps])
    S = np.stack([skin_matrices(st.pkg, st.pose(f)) for f in reps])
    rest, hand = st.rest(body), np.zeros(body.n, bool)
    for h in (st.hands.side.values() if st.hands is not None else ()):
        hand[h["idx"][h["w"] > 0]] = True
    points = np.where((np.linalg.norm(P - rest, axis=2).max(0) > STILL_M) & ~hand)[0]
    r = compact.compact(rest, body.tris, compact.dense_weights(st.weighted(body), len(order)), S, P, int(opt.get("shapes", 10)), points, emphasis=emphasis(opt.get("emphasis"), reps))
    off = r["off_mm"]
    report = {"mesh": body.name, "different_poses": len(reps), "shapes": len(r["shapes"]), "points_with_new_weights": len(points), "points_with_shapes": len(r["moved"]),
              "off_the_solved_skin_mm": {"median": round(float(np.median(off[points])), 3), "p99": round(float(np.percentile(off[points], 99)), 3), "most": round(float(off.max()), 3)},
              "most_on_hands_mm": round(float(off[hand].max()), 3) if hand.any() else None}
    np.savez_compressed(a[1], mesh=body.name, bone_names=np.array(order), bones=r["bones"], weights=r["weights"], report=json.dumps(report))
    if "positions" in opt:
        np.save(opt["positions"], r["positions"])
    print(json.dumps(report), "%.0f s" % (time.time() - t))


if __name__ == "__main__":
    main(sys.argv[1:])
