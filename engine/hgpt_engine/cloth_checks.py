"""Clothes, shoes and hair in every frame: does skin show through, does cloth pass through itself, is it pulled too far?

Only skin that is really shown counts as showing through; skin that is left out under cloth is reported in the note.
What already crosses in the model's own standing pose is counted separately, never hidden.
"""
from __future__ import annotations

import hashlib
import os

import numpy as np

from . import meshops as mo
from .checks import CheckList
from .garment import seams_between
from .coverage import FULL, Coverage, frame_list
from .mesh_checks import SQUEEZE, STRETCH
from .parallel import Workers

_J = {}
SEWN_MM = 4.0            # separate pieces of a garment that lie so close when standing belong together


HEIGHTS = (0.0, 0.002, 0.005, 0.010, 0.018, 0.030, -0.005, -0.012, -0.020)       # metres above (below) the skin at which cloth is looked for


def bare(C, N, Y, T, near=20):
    """For skin places ``C`` with outward directions ``N``: is there no cloth (``Y``, ``T``) on the line straight through, up to 35 mm above? One bool each.
    Cloth up to 25 mm below counts too: a toe that is left out because it reaches through the shoe leaves no hole, the shoe itself closes the view."""
    from scipy.spatial import cKDTree
    A, U, V = Y[T[:, 0]], Y[T[:, 1]] - Y[T[:, 0]], Y[T[:, 2]] - Y[T[:, 0]]
    tree, open_ = cKDTree(A + (U + V) / 3), np.ones(len(C), bool)
    for h in HEIGHTS:
        i = np.where(open_)[0]
        if not len(i):
            break
        c = tree.query(C[i] + h * N[i], k=min(near, len(T)))[1].reshape(len(i), -1)
        k = np.repeat(i, c.shape[1])
        c = c.ravel()
        q = np.cross(N[k], V[c])
        d = np.sum(U[c] * q, 1)
        with np.errstate(divide="ignore", invalid="ignore"):
            f = 1 / d
            t = C[k] - A[c]
            u = np.sum(t * q, 1) * f
            w = np.cross(t, U[c])
            v, x = np.sum(N[k] * w, 1) * f, np.sum(V[c] * w, 1) * f
        hit = (np.abs(d) > 1e-16) & (u >= -1e-3) & (v >= -1e-3) & (u + v <= 1.001) & (x > -0.025) & (x < 0.035)
        open_[k[hit]] = False
    return open_


def _holes(k):
    """Area of left-out skin that no cloth covers in one pose, square millimetres, and where."""
    X, Ys = _J["bodies"][k]
    T = _J["tris"][_J["hidden"]]
    n = np.cross(X[T[:, 1]] - X[T[:, 0]], X[T[:, 2]] - X[T[:, 0]])
    a = np.linalg.norm(n, axis=1)
    C, N = X[T].mean(1), n / np.maximum(a, 1e-18)[:, None]
    Y = np.vstack(Ys)
    o = np.cumsum([0] + [len(y) for y in Ys[:-1]])
    b = bare(C, N, Y, np.vstack([c["tris"] + j for c, j in zip(_J["cloth"], o)]))
    own = _J["own_holes"]
    if own is None:
        return b
    b, was = b & ~own, b & own
    return float(a[b].sum() / 2 * 1e6), np.round(C[b][:40], 4).tolist(), float(a[was].sum() / 2 * 1e6)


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
        cloth[-1]["sewn"] = seams_between(R, m.edges, SEWN_MM / 1000) if m.role == "garment" else (np.zeros(0, int),) * 2
    poses, seen, index, bodies, body_of = [], {}, [], [], {}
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
        if tuple(row) not in body_of:
            body_of[tuple(row)] = len(bodies)
            bodies.append((X, [poses[j][1] for j in row]))
    _J.update(own_holes=None, poses=poses, bodies=[(b0, [c["rest"] for c in cloth])] + bodies, cloth=cloth, visible=vis, hidden=hid, tris=np.asarray(body.tris))
    if len(hid) and meshes:                                                         # what the model's own groups leave out without cover while it stands is a fault of the source
        by_model = np.setdiff1d(hid, stage.visible_tris(fitted_too=False)) if stage.__class__.__name__ == "Stage" else hid[:0]
        _J["own_holes"] = _holes(0) & np.isin(hid, by_model)
    _J["bodies"] = bodies
    w = workers if workers is not None else min(4, os.cpu_count() or 1)
    if w > 1 and len(poses) > 3:
        with Workers(w) as ex:
            res = list(ex.map(_measure, range(len(poses))))
            gone = list(ex.map(_holes, range(len(bodies)))) if len(hid) and meshes else []
    else:
        res = [_measure(k) for k in range(len(poses))]
        gone = [_holes(k) for k in range(len(bodies))] if len(hid) and meshes else []
    _J.clear()
    whole = sum(t.is_integer() for t in times)
    series = {"times": times}
    if gone:
        v = [gone[body_of[tuple(row)]] for row in index]
        a = np.array([q[0] for q in v])
        cl.series("clothes.hole", "No hole in the body beside the clothes", a, 5.0, 40.0, Coverage(mode, {"frames": (whole, stage.n), "body triangles left out": (len(hid), len(hid))}, subframes=len(times) - whole),
                  frames=times, region="clothing", unit="square mm of left-out skin with nothing above it", problem="one can look through the body where skin was left out under cloth that is not there", layer="garment",
                  provisional=True, highlight={"points": v[int(a.argmax())][1]}, note=f"{v[0][2]:.0f} square mm more are left out by the model's own file without cloth above them while it stands")
        series["hole_mm2"] = a.tolist()
    for i, m in enumerate(meshes):
        r0, rr = res[i], [res[row[i]] for row in index]
        cov = Coverage(mode, {"frames": (whole, stage.n), "garment triangles": (len(m.tris), len(m.tris)), "body triangles": (len(body.tris), len(body.tris))}, subframes=len(times) - whole,
                       includes=[f"{len({row[i] for row in index})} distinct pairs of surfaces among {len(times)} evaluated moments"])
        a = {k: np.array([r[k] for r in rr], float) for k in ("through", "under", "stretch", "stretch_max", "squeeze", "self", "beside")}
        A, B = cloth[i]["sewn"]
        if len(A):
            rest = np.linalg.norm(cloth[i]["rest"][A] - cloth[i]["rest"][B], axis=1)
            slide = [float((np.linalg.norm(poses[row[i]][1][A] - poses[row[i]][1][B], axis=1) - rest).max() * 1000) for row in index]
            cl.series("clothes.seam", f"The pieces stay sewn together: {m.name}", slide, 3.0, 10.0, cov, frames=times, region="clothing", unit="mm further apart than standing", problem="a strap comes off the piece it belongs to",
                      layer="garment", provisional=True)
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
