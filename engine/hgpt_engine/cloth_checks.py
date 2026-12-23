"""Clothes, shoes and hair in every frame: does skin show through, does cloth pass through itself, is it pulled too far?

Only skin that is really shown counts as showing through; skin that is left out under cloth is reported in the note.
What already crosses in the model's own standing pose is counted separately, never hidden.
"""
from __future__ import annotations

import hashlib
import multiprocessing as mp
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import meshops as mo
from .checks import CheckList
from .coverage import FULL, Coverage, frame_list
from .mesh_checks import SQUEEZE, STRETCH

_J = {}


def _measure(k):
    X, Y, t = _J["poses"][k]
    c = _J["cloth"][t]
    lo, hi = Y.min(0) - 0.01, Y.max(0) + 0.01
    vis, hid = _J["visible"], _J["hidden"]
    BT = _J["tris"]
    near = lambda q: q[((X[BT[q]].max(1) > lo) & (X[BT[q]].min(1) < hi)).all(1)]
    v, h = near(vis), near(hid)
    p, at = mo.cross_intersections(X, BT[v], Y, c["tris"]) if len(v) else (np.zeros((0, 2), int), np.zeros((0, 3)))
    q = mo.cross_intersections(X, BT[h], Y, c["tris"])[0] if len(h) else []
    s, ok = mo.edge_stretch(c["rest"], Y, c["edges"])
    s = s[ok]
    own, own_at = mo.intersecting_triangles(Y, c["tris"])
    new = [i for i, z in enumerate(own.tolist()) if tuple(sorted(z)) not in c["base"]]
    hem = c["defect"][c["tris"]].any(1)                                             # beside threads that already cross in the source, such as rolled hems
    beside = [i for i in new if hem[own[i, 0]] and hem[own[i, 1]]]
    new = [i for i in new if not (hem[own[i, 0]] and hem[own[i, 1]])]
    return {"through": len(p), "through_at": np.round(at[:40], 4).tolist(), "through_tris": [int(v[i]) for i in p[:40, 0]] if len(p) else [], "under": len(q), "stretch": float(np.percentile(s, 99.9)), "stretch_max": float(s.max()),
            "squeeze": float(np.percentile(s, 0.1)), "self": len(new), "beside": len(beside), "self_at": np.round(own_at[new][:40], 4).tolist() if new else []}


def check_clothes(stage, mode=FULL, step=4, subframes=1, version="", workers=None):
    """Returns (CheckList, series). Meshes with the roles garment, footwear and hair are examined."""
    body = stage.body
    meshes = [m for m in stage.pkg.meshes if m is not body and m.role in ("garment", "footwear", "hair")]
    cl = CheckList("clothes", stage.pkg.meta["name"], version)
    times = [float(t) for t in frame_list(stage.n, mode, step)]
    if mode == FULL and subframes:
        times = sorted(times + [f + (k + 1) / (subframes + 1) for f in range(stage.n - 1) for k in range(subframes)])
    vis = stage.visible_tris()
    hid = np.setdiff1d(np.arange(len(body.tris)), vis)
    cloth = []
    for m in meshes:
        R = stage.rest(m)
        base, defect = mo.source_crossings(R, m.tris, m.edges)
        cloth.append({"tris": np.asarray(m.tris), "edges": m.edges, "rest": R, "base": base, "defect": defect})
    poses, seen, index = [], {}, []
    b0 = stage.rest()
    for i, m in enumerate(meshes):                                                  # the model's own standing pose first, for comparison
        poses.append((b0, cloth[i]["rest"], i))
    for t in times:
        X = stage.positions(t)
        hb = np.round(X * 1e6).astype(np.int64).tobytes()
        row = []
        for i, m in enumerate(meshes):
            Y = np.asarray(stage.positions(t, m), float)
            k = hashlib.blake2b(hb + np.round(Y * 1e6).astype(np.int64).tobytes(), digest_size=16, person=b"%d" % i).digest()
            if k not in seen:
                seen[k] = len(poses)
                poses.append((X, Y, i))
            row.append(seen[k])
        index.append(row)
    _J.update(poses=poses, cloth=cloth, visible=vis, hidden=hid, tris=np.asarray(body.tris))
    w = workers if workers is not None else min(4, os.cpu_count() or 1)
    if w > 1 and len(poses) > 3:
        with ProcessPoolExecutor(w, mp_context=mp.get_context("fork")) as ex:
            res = list(ex.map(_measure, range(len(poses)), chunksize=1))
    else:
        res = [_measure(k) for k in range(len(poses))]
    _J.clear()
    whole = sum(t.is_integer() for t in times)
    series = {"times": times}
    for i, m in enumerate(meshes):
        r0, rr = res[i], [res[row[i]] for row in index]
        cov = Coverage(mode, {"frames": (whole, stage.n), "garment triangles": (len(m.tris), len(m.tris)), "body triangles": (len(body.tris), len(body.tris))}, subframes=len(times) - whole,
                       includes=[f"{len({row[i] for row in index})} distinct pairs of surfaces among {len(times)} evaluated moments"])
        a = {k: np.array([r[k] for r in rr], float) for k in ("through", "under", "stretch", "stretch_max", "squeeze", "self", "beside")}
        name = {"garment": "clothing", "footwear": "shoes", "hair": "hair"}[m.role]
        j = int(a["through"].argmax())
        cl.add("clothes.skin_through", f"Skin showing through: {m.name}", "ok" if a["through"].max() == 0 else ("warn" if a["through"].max() <= r0["through"] else "fail"), cov, region=name,
               frame=times[j], value=a["through"][j], unit="crossing triangle pairs", expected="none", problem="skin and cloth pass through each other where it can be seen", layer="garment",
               highlight={"points": rr[j]["through_at"]}, note=f"{r0['through']} already cross in the model's own standing pose; {int(a['under'].max())} more under the cloth, on skin that is left out")
        j = int(a["self"].argmax())
        cl.add("clothes.cuts_through_itself", f"Cloth cutting through itself: {m.name}", "fail" if a["self"].max() else "ok", cov, region=name, frame=times[j], value=a["self"][j],
               unit="crossing triangle pairs", expected="none", problem="the cloth passes through itself", layer="garment", highlight={"points": rr[j]["self_at"]}, note=f"beside threads that already cross in the source model (rolled hems): {len(cloth[i]['base'])} pairs standing, up to {int(a['beside'].max())} more in motion" if cloth[i]["base"] else "")
        cl.series("clothes.stretch", f"Cloth stretch: {m.name}", a["stretch"], *STRETCH, cov, frames=times, region=name, unit="x", problem="the cloth is stretched too far", layer="garment", provisional=True,
                  note=f"99.9th percentile; single worst edge {a['stretch_max'].max():.2f}x")
        cl.series("clothes.squeeze", f"Cloth squeezing: {m.name}", 1 / np.maximum(a["squeeze"], 1e-6), *SQUEEZE, cov, frames=times, region=name, unit="x", problem="the cloth is pushed together too much", layer="garment", provisional=True)
        series[m.name] = {k: v.tolist() for k, v in a.items()}
    return cl, series
