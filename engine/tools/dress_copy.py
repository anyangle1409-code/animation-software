"""Change the clothes of a working copy: put on a garment that another file of the same body wears. See hgpt_engine/dressing.py.

    python3 tools/dress_copy.py COPY OUT_COPY --from PACKAGE --garment NAME [--instead-of NAME] [--fits BODY.npy,GARMENT.npy]

``--fits``: standing body and standing garment as they fit each other (``rest_*.npy`` of a recording), needed when the file bends the garment by modifiers; without it the
garment is taken as it lies in PACKAGE. The body of COPY must begin with the points of the body in PACKAGE (a copy only adds points behind them).
Prints how the garment lies on the new standing body. COPY and PACKAGE stay untouched, an existing OUT_COPY is refused.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import meshops as mo                            # noqa: E402
from hgpt_engine.deform import ModelPackage                      # noqa: E402
from hgpt_engine.dressing import Binding, change_clothes         # noqa: E402


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    copy, src = ModelPackage(a[0]), ModelPackage(opt["from"])
    g, body, here = src.mesh(opt["garment"]), src.body, copy.body
    B, G = (np.load(p).astype(float) for p in opt["fits"].split(",")) if "fits" in opt else (body.co, g.co)
    if len(B) != body.n or len(G) != g.n or here.n < body.n:
        raise SystemExit("the files do not belong together: numbers of points differ")
    b = Binding(G, B, body.tris)
    X = b.carry(here.co[:body.n])
    bone, w = b.weights(here.w_bone[:body.n], here.w[:body.n])
    change_clothes(a[0], a[1], opt["from"], g.name, X, bone, w, opt.get("instead-of"), "bound to the skin under it, carried onto the standing body of this copy; bone weights from that skin")
    gap = lambda P, S, T: [round(float(v) * 1000, 2) for v in np.percentile(mo.SurfaceDistance(S, T).query(P)[0], [0, 1, 50, 99, 100])]
    s, ok = mo.edge_stretch(G, X, g.edges)
    r = {"garment": g.name, "points": g.n, "distance_from_the_skin_mm_least_1_50_99_most": {"where it came from": gap(G, B, body.tris), "on this copy": gap(X, here.co, here.tris)},
         "threads_longer_by_factor_1_50_99": [round(float(v), 2) for v in np.percentile(s[ok], [1, 50, 99])]}
    print(json.dumps(r, indent=1))
    return r


if __name__ == "__main__":
    main(sys.argv[1:])
