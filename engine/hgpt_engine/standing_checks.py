"""Is the standing model still the one it was copied from?

The engine works on experimental copies: skin between arm and trunk is opened, the mesh of hands and armpits is made finer, weights at the wrists are
changed, the base of a thumb may be rebuilt. None of this may change how the model stands. Points of the source keep their numbers in a copy, so that every one
of them can be compared; new points have to lie on the old skin or inside the hidden fold.

A change that was made on purpose is listed as such, with its size, and never counts as passed: only the owner can accept it.
"""
from __future__ import annotations

import numpy as np

from . import meshops as mo
from .checks import CheckList
from .coverage import FULL, Coverage
from .deform import ModelPackage, apply, blend_matrices, skin_matrices
from .ownership import make_evaluator

LIMITS = {"shape": (0.01, 0.1), "new": (0.05, 0.3), "bones": (0.001, 0.1), "volume": (0.1, 0.5)}         # mm, mm, mm, %
REPAIR = "HGPT_ENGINE_REPAIR"


def standing(pkg, cfg, repairs=False):
    """The standing surface of a package; without ``repairs`` as the source shows it."""
    ev, me = make_evaluator(pkg, cfg), pkg.body
    P = ev.pose({})
    v = ev.key_values(me, P)
    if not repairs:
        v = {k: (0.0 if k.startswith(REPAIR) else x) for k, x in v.items()}
    return apply(blend_matrices(me, skin_matrices(pkg, P)), me.with_keys(v)), P


def volume(P, T):
    return float(np.einsum("ij,ij->", P[T[:, 0]], np.cross(P[T[:, 1]], P[T[:, 2]])) / 6)


def check_standing(stage, source=None, model="", version=""):
    """``source``: package (or its folder) of the model the copy was made from; None = the package in use is the source itself."""
    me, X = stage.body, np.asarray(stage.rest(), float)
    cl = CheckList("standing", model, version)
    copied = any(k.startswith("adapted") for k in stage.pkg.meta)
    whole = lambda **q: Coverage(FULL, {"frames": (1, 1), "vertices": (me.n, me.n), **q}, includes=["the standing model"])
    kw = {"layer": "experimental copy"}
    if source is None and copied:
        cl.add("standing.shape", "The standing shape is that of the source model", "warn", whole(), region="whole body", problem="could not be compared: this is a copy, and its source was not named", **kw)
        return cl, {}
    src = stage.pkg if source is None else source if isinstance(source, ModelPackage) else ModelPackage(source)
    b = src.body
    P, pose = standing(src, stage.cfg)
    n = b.n
    if n > len(X):
        raise ValueError("the copy has fewer points than its source")
    hand = stage.regions().mask("hand").copy()                   # up to 3 cm above the wrist: the base of the thumb is anchored there
    for s in "RL":
        w, e = (np.asarray(stage.sk.landmark_world(stage.ev.pose({}), f"{q}_{s}")) for q in ("WJC", "EJC"))
        f = (w - e) / np.linalg.norm(w - e)
        hand |= (np.linalg.norm(X - w, axis=1) < 0.06) & ((X - w) @ f > -0.03)
    changed = {k for k in stage.pkg.meta if k.startswith("adapted") and k != "adapted"}
    repaired = any(k["name"].startswith(REPAIR) for k in me.keys)
    declared = hand[:n] if changed or repaired else np.zeros(n, bool)
    d = np.linalg.norm(X[:n] - P, axis=1) * 1000
    free = np.where(~declared)[0]
    i = int(free[d[free].argmax()])
    at = lambda p: {"points": [np.round(np.asarray(p, float), 5).tolist()]}
    cl.series("standing.shape", "The standing shape is that of the source model", [d[i]], *LIMITS["shape"], whole(**{"points of the source": (n, n)}), frames=[None], region="whole body" + (" except the hands" if declared.any() else ""),
              unit="mm, the point that moved furthest", problem="the copy stands differently from its source", highlight=at(X[i]), note=f"{int((d[free] > LIMITS['shape'][0]).sum())} points moved", **kw)
    if declared.any() and (d[declared] > LIMITS["shape"][0]).any():
        j = int(np.where(declared)[0][d[declared].argmax()])
        what = "; ".join(str(stage.pkg.meta[k].get("what", k)) for k in sorted(changed)) or "a fault of the source mesh repaired by the engine"
        cl.add("standing.declared.hand", "Hands changed on purpose on this copy", "warn", whole(), side=stage.regions().side[j] or None, region="hand", value=d[j], unit="mm, the point that moved furthest",
               problem=f"differs from the source by intention: {what}. Only the owner can accept it", highlight=at(X[j]), note=f"{int((d[declared] > LIMITS['shape'][0]).sum())} points moved", **kw)
    parted = (stage.pkg.meta.get("adapted") or {}).get("also") or {}
    if me.n > n:
        inner = np.zeros(me.n, bool)
        from .hidden_fold import load_fold
        for f in (load_fold(stage.pkg.path) or {}).values():
            inner[np.asarray(f["arm"])] = inner[np.asarray(f["trunk"])] = True
        new = np.where((np.arange(me.n) >= n) & ~inner & ~(hand if declared.any() or parted else np.zeros(me.n, bool)))[0]
        if parted:
            pairs = [f"{s} {k}" for s, q in parted.items() if s in ("R", "L") for k, v in q.items() if "-" in k]
            cl.add("standing.declared.fingers", "Fingers parted on purpose on this copy", "warn", whole(), region="hand", value=len(pairs), unit="pairs of fingers whose joined skin was opened",
                   problem="the source model's fingers are joined by skin beyond a natural web; only the owner can accept the change", note=", ".join(pairs) + "; the walls between them are new, the points of the source did not move", **kw)
        if len(new):
            g = np.abs(mo.SurfaceDistance(P, b.tris).query(X[new])[0]) * 1000
            k = int(g.argmax())
            cl.series("standing.new_points", "New points of the copy lie on the old skin", [g[k]], *LIMITS["new"], whole(**{"new points": (len(new), len(new))}), frames=[None], region="whole body",
                      unit="mm beside the old skin", problem="the finer mesh bulges or dents the skin", highlight=at(X[new[k]]), note=f"{int(inner[n:].sum())} further points lie inside the hidden folds", **kw)
    names = [q for q in src.order if q in pose]
    own = stage.ev.pose({})
    e = [(np.abs(own[q] - pose[q]).max() * 1000 if q in own else np.inf) for q in names]
    cl.series("standing.bones", "No bone of the rig was moved", [max(e)], *LIMITS["bones"], Coverage(FULL, {"bones": (len(names), len(names))}), frames=[None], region="skeleton", unit="mm (or thousandths of a turn)",
              problem=f"{names[int(np.argmax(e))]} stands differently", **kw)
    a, c = volume(P, b.tris) * 1000, volume(X, me.tris) * 1000
    cl.series("standing.volume", "The standing body keeps its volume", [abs(c / a - 1) * 100], *LIMITS["volume"], whole(), frames=[None], region="whole body", unit="% change", problem="the copy is larger or smaller than its source",
              note=f"{a:.3f} litres before, {c:.3f} after", **kw)
    old, new = len(mo.intersecting_triangles(P, b.tris)[0]), len(mo.intersecting_triangles(X, me.tris)[0])
    cl.add("standing.crossings", "The copy does not cut through itself where the source does not", "fail" if new > old else "ok", whole(**{"triangles": (len(me.tris), len(me.tris))}), region="whole body", value=new - old,
           unit="more crossing pairs than in the source", expected="0 or fewer", problem="skin of the standing copy crosses itself", note=f"{old} in the source, {new} in the copy", **kw)
    return cl, {}
