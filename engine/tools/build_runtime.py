"""Turn a finished case into the form a phone plays: four bone weights per vertex and a few shapes with one curve each.

    python3 tools/build_runtime.py CASE.json OUT.npz [--only BODY|OTHERS|NAME,NAME] [--shapes 20] [--sigma 1.1] [--as-it-is] [--weights FILE.npz]

``--only BODY`` writes the skin alone, so that clothes can be fitted to the skin that is really played; ``--only OTHERS`` (or the
names of single meshes) adds those meshes to an existing OUT.npz. A mesh is always built from its solved surface: an older played
form of the same mesh that the case may name is set aside first. ``--as-it-is`` neither steadies the surface over time nor parts
crossing skin: for playing an older version beside the new one with all its faults. ``--weights`` takes bone weights that were made for
this movement (``tools/compact_movement.py``) instead of the strongest four of the model. Private data: never committed.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.case import Case                # noqa: E402
from hgpt_engine.reference_clip import refuse    # noqa: E402
from hgpt_engine.runtime import Runtime          # noqa: E402


AS_IT_IS = {"sigma": 0.0, "rounds": 0}


def own_weights(path, order):
    """{mesh name: (bones, weights)} from a file written by ``compact_movement.py``; the bones are looked up by name."""
    z = np.load(path, allow_pickle=False)
    at = np.array([order.index(str(b)) for b in z["bone_names"]])
    return {str(z["mesh"]): (at[z["bones"]], z["weights"])}


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    t, case = time.time(), Case.load(a[0])
    refuse(case.motion, "build_runtime.py")
    st, body = case.stage, case.stage.body.name
    only, all_names = opt.get("only"), [body] + [m.name for m in case.others]
    known = {None: all_names, "BODY": [body], "OTHERS": all_names[1:]}
    names = known[only] if only in known else only.split(",")
    o = {"max_shapes": int(opt.get("shapes", 20)), "sigma": float(opt.get("sigma", 1.1)), **(AS_IT_IS if "--as-it-is" in a else {})}
    old = Runtime.load(a[1]) if only not in (None, "BODY") else None
    if st.runtime is not None:
        for n in names:
            st.runtime.meshes.pop(n, None)
    R = Runtime.build(st, names, o, own_weights(opt["weights"], list(st.pkg.order)) if "weights" in opt else None)
    if old:
        R.meshes = {**old.meshes, **R.meshes}
    R.save(a[1])
    for n in names:
        print(json.dumps(R.meshes[n].report))
    print("saved", a[1], round(Path(a[1]).stat().st_size / 1e6, 1), "MB, %.0f s" % (time.time() - t))


if __name__ == "__main__":
    main(sys.argv[1:])
