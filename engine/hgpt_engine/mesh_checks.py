"""Full-frame verification of a skinned surface.

One definition for every version and every stage: the same function measures the v0.2 bake, each
deformation layer on its own, the new flesh solver, the exported file and what the viewer draws.
Frames whose geometry is identical (to a thousandth of a millimetre) to one already measured are recognised by a hash and share its result;
the coverage still counts every frame, because every frame was evaluated and compared.
"""
from __future__ import annotations

import hashlib
import os

import numpy as np

from . import meshops as mo
from .checks import CheckList
from .coverage import FULL, Coverage, frame_list
from .parallel import Workers
from .regions import NAMES, SHOULDER

STRETCH = (1.6, 2.2)          # 99.9th percentile, warn / fail - unchanged from v0.2
SQUEEZE = (2.0, 4.0)          # reciprocal of the 0.1st percentile, warn / fail - unchanged from v0.2
PATCH = 0.005                 # radius of the patch for "over one centimetre", metres
VOLUME = (0.02, 0.04)         # change of the whole body's volume
LEAK_MM = (0.01, 0.1)


class SurfaceContext:
    """Everything about the resting surface that the per-frame measurement needs."""

    def __init__(self, rest, tris, edges, regions, name="body"):
        self.rest, self.tris, self.edges, self.regions, self.name = np.asarray(rest, float), np.asarray(tris), np.asarray(edges), regions, name
        self.volume = mo.signed_volume(self.rest, self.tris)
        self.same = mo.same_place(self.rest)
        self.base, self.defect = mo.source_crossings(self.rest, self.tris, self.edges, same=self.same)
        self.n0 = mo.vertex_normals(self.rest, self.tris)
        self.patch = mo.PatchStrain(self.rest, self.tris, PATCH)
        group_by_region(self)


def group_by_region(ctx):
    """Which edges and triangles belong to which region."""
    R, ctx.groups, ctx.points = ctx.regions, {}, {}
    if R is not None:
        for i, k in enumerate(R.keys):
            for s in ("R", "L", ""):
                m = (R.label == i) & (R.side == s)
                if m.sum() >= 12:
                    ctx.groups[(k, s)] = np.where(m[ctx.edges[:, 0]] | m[ctx.edges[:, 1]])[0]
                    ctx.points[(k, s)] = np.where(m)[0]
        ctx.v02 = np.where(R.v02_shoulder[ctx.edges[:, 0]])[0]
        ctx.tri_label = R.label[ctx.tris]
    else:
        ctx.groups[("other", "")], ctx.points[("other", "")] = np.arange(len(ctx.edges)), np.arange(len(ctx.rest))
        ctx.v02 = np.arange(len(ctx.edges))
        ctx.tri_label = np.zeros(ctx.tris.shape, int)


def crossing_class(ctx, a, b):
    """'hand', 'elbow', 'shoulder' or 'other' for a pair of triangles, plus the regions that touch."""
    R = ctx.regions
    if R is None:
        return "other", ("other", "other")
    ka, kb = R.keys[ctx.tri_label[a, 0]], R.keys[ctx.tri_label[b, 0]]
    ks = {ka, kb}
    if "hand" in ks:
        c = "hand"
    elif ks & {"elbow", "forearm"}:
        c = "elbow"
    elif ks & set(SHOULDER):
        c = "shoulder"
    else:
        c = "other"
    return c, tuple(sorted((ka, kb)))


def measure(ctx, X, rotation=None, crossings=True) -> dict:
    """All numbers for one posed surface."""
    st, ok = mo.edge_stretch(ctx.rest, X, ctx.edges)
    out = {"regions": {}}
    for g, e in ctx.groups.items():
        v = st[e][ok[e]]
        i, j = int(np.argmax(v)), int(np.argmin(v))
        ee = e[ok[e]]
        out["regions"][g] = (float(v.max()), float(np.percentile(v, 99.9)), float(np.percentile(v, 99)), float(v.min()), float(np.percentile(v, 0.1)),
                             int((v > 1.6).sum()), int((v < 0.5).sum()), int(ctx.edges[ee[i], 0]), int(ctx.edges[ee[j], 0]), len(v))
    big, small = ctx.patch(X)
    out["patch"] = {}
    for g, q in ctx.points.items():
        i, j = q[int(np.argmax(big[q]))], q[int(np.argmin(small[q]))]
        out["patch"][g] = float(big[i]), int(i), float(small[j]), int(j)
    v = st[ctx.v02][ok[ctx.v02]]
    out["v02_region"] = {"max": float(v.max()), "p99_9": float(np.percentile(v, 99.9)), "p99": float(np.percentile(v, 99)), "min": float(v.min()),
                         "p0_1": float(np.percentile(v, 0.1)), "over_1_6": int((v > 1.6).sum()), "over_2_5": int((v > 2.5).sum()), "under_0_5": int((v < 0.5).sum())}
    a = st[ok]
    out["all"] = {"max": float(a.max()), "min": float(a.min()), "over_1_6": int((a > 1.6).sum()), "over_2_5": int((a > 2.5).sum()), "under_0_5": int((a < 0.5).sum())}
    t = mo.triangle_strain(ctx.rest, X, ctx.tris)
    ar = t["area_ratio"][t["valid"]]
    out["area"] = {"max": float(ar.max()), "min": float(ar.min()), "p99_9": float(np.percentile(ar, 99.9)), "p0_1": float(np.percentile(ar, 0.1))}
    out["volume_ratio"] = mo.signed_volume(X, ctx.tris) / ctx.volume if abs(ctx.volume) > 1e-9 else 1.0
    if rotation is not None:
        n1 = mo.vertex_normals(X, ctx.tris)
        c = np.einsum("vij,vj->vi", rotation, ctx.n0)
        c /= np.maximum(np.linalg.norm(c, axis=1), 1e-30)[:, None]
        d = mo.angle_deg(c, n1)
        out["normal_change_deg"] = {"p99": float(np.percentile(d, 99)), "max": float(d.max())}
    if crossings:
        p, pt = mo.intersecting_triangles(X, ctx.tris, same=ctx.same)
        new = [(i, j, q) for (i, j), q in zip(p.tolist(), pt) if tuple(sorted((i, j))) not in ctx.base]
        by = {}
        for i, j, q in new:
            c, ks = crossing_class(ctx, i, j)
            if ctx.defect[ctx.tris[i]].any() and ctx.defect[ctx.tris[j]].any():
                c = "source"
            r = by.setdefault(c, {"count": 0, "pairs": {}, "at": [], "tris": []})
            r["count"] += 1
            r["pairs"]["/".join(ks)] = r["pairs"].get("/".join(ks), 0) + 1
            if len(r["at"]) < 60:
                r["at"].append(np.round(q, 4).tolist())
                r["tris"].append([int(i), int(j)])
        out["crossings"] = by
        out["crossing_total"] = len(new)
    return out


_CTX = None


def _work(a):
    X, R = a
    return measure(_CTX, X, R)


def measure_series(ctx, positions, times, workers=None, rotations=None):
    """Measure ``positions(t)`` at every time; identical geometry is measured once.

    Returns (list of records per time, number of distinct geometries).
    """
    global _CTX
    seen, index, todo = {}, [], []
    for t in times:
        X = np.asarray(positions(t), float)
        k = hashlib.blake2b(np.round(X * 1e6).astype(np.int64).tobytes(), digest_size=16).digest()
        if k not in seen:
            seen[k] = len(todo)
            todo.append((X, None if rotations is None else rotations(t)))
        index.append(seen[k])
    _CTX = ctx
    w = workers if workers is not None else min(4, os.cpu_count() or 1)
    if w > 1 and len(todo) > 3:
        with Workers(w) as ex:
            res = list(ex.map(_work, todo))
    else:
        res = [_work(q) for q in todo]
    return [res[i] for i in index], len(todo)


def check_surface(ctx, positions, frame_count, timeline, mode=FULL, step=4, subframes=1, model="", version="", workers=None,
                  rotations=None, rest_positions=None, layer_hint="", subject="skin"):
    """The complete list of surface checks for one mesh. Returns (CheckList, series for plots and heat maps)."""
    fr = frame_list(frame_count, mode, step)
    times = list(fr)
    if mode == FULL and subframes:
        times += [f + (k + 1) / (subframes + 1) for f in range(frame_count - 1) for k in range(subframes)]
        times += [frame_count - 1 + 0.0]
        times = sorted(set(times))
    rec, distinct = measure_series(ctx, positions, times, workers, rotations)
    whole = [i for i, t in enumerate(times) if float(t).is_integer()]
    n_sub = len(times) - len(whole)
    full = Coverage(mode, {"frames": (len(whole), frame_count), "vertices": (len(ctx.rest), len(ctx.rest)), "triangles": (len(ctx.tris), len(ctx.tris))},
                    subframes=n_sub, includes=[f"{distinct} distinct geometries among {len(times)} evaluated moments"])
    cl = CheckList(subject, model, version)
    side = {"R": "R", "L": "L", "": None}
    for (k, s) in ctx.groups:
        hi = np.array([r["regions"][(k, s)][1] for r in rec])
        lo = np.array([1 / max(r["regions"][(k, s)][4], 1e-6) for r in rec])
        i, j = int(hi.argmax()), int(lo.argmax())
        for q, val, w, title, prob, idn, unit in (
                (i, hi[i], STRETCH, "Skin stretch", "the skin is stretched too far here", "stretch", "x"),
                (j, lo[j], SQUEEZE, "Skin squeezing", "the skin is squeezed together too much here", "squeeze", "x")):
            r = rec[q]["regions"][(k, s)]
            lv = "fail" if val > w[1] else ("warn" if val > w[0] else "ok")
            cl.add(f"skin.{idn}.{k}", f"{title}: {NAMES[k]}", lv, full, side=side[s], region=NAMES[k], frame=times[q], value=val, unit=unit,
                   expected=f"up to {w[0]:g}x (fails above {w[1]:g}x)", problem=prob, layer=layer_hint, provisional=True,
                   highlight={"vertices": [r[7] if idn == "stretch" else r[8]], "region": k},
                   note="99.9th percentile of the edges of the region" if idn == "stretch" else "0.1st percentile of the edges, as a factor")
    for (k, s) in ctx.points:                                    # the same limits on a patch of fixed size: independent of how short the edges of the mesh are
        for idn, a, w, title, prob in (("stretch_1cm", 0, STRETCH, "Skin stretch over one centimetre", "the skin is stretched too far here"),
                                       ("squeeze_1cm", 2, SQUEEZE, "Skin squeezing over one centimetre", "the skin is squeezed together too much here")):
            val = np.array([r["patch"][(k, s)][a] for r in rec])
            val = val if a == 0 else 1 / np.maximum(val, 1e-6)
            q = int(val.argmax())
            cl.add(f"skin.{idn}.{k}", f"{title}: {NAMES[k]}", "fail" if val[q] > w[1] else ("warn" if val[q] > w[0] else "ok"), full, side=side[s], region=NAMES[k], frame=times[q], value=val[q], unit="x",
                   expected=f"up to {w[0]:g}x (fails above {w[1]:g}x)", problem=prob, layer=layer_hint, provisional=True, highlight={"vertices": [rec[q]["patch"][(k, s)][a + 1]], "region": k},
                   note="worst patch of the region, 10 mm across; does not depend on how finely the mesh is built")
    v = [r["v02_region"] for r in rec]
    cl.series("skin.stretch_v02_region", "Skin stretch, whole shoulder (area as defined in v0.2)", [q["p99_9"] for q in v], *STRETCH, full, frames=times,
              unit="x", region="shoulder and upper arm", problem="the skin is stretched too far", layer=layer_hint, provisional=True)
    cl.series("skin.squeeze_v02_region", "Skin squeezing, whole shoulder (area as defined in v0.2)", [1 / max(q["p0_1"], 1e-6) for q in v], *SQUEEZE, full,
              frames=times, unit="x", region="shoulder and upper arm", problem="the skin is squeezed together too much", layer=layer_hint, provisional=True)
    for c, name in (("shoulder", "shoulder, chest, back or armpit"), ("elbow", "elbow and forearm"), ("hand", "hand and fingers"), ("other", "rest of the body")):
        cnt = np.array([r["crossings"].get(c, {"count": 0})["count"] for r in rec])
        q = int(cnt.argmax())
        d = rec[q]["crossings"].get(c, {"pairs": {}, "at": [], "tris": []})
        cl.add(f"skin.cuts_through_itself.{c}", f"Skin cutting through itself: {name}", "fail" if cnt[q] else "ok", full, region=name, frame=times[q],
               value=int(cnt[q]), unit="crossing triangle pairs", expected="none", problem="two parts of the skin pass through each other", layer=layer_hint,
               highlight={"points": d["at"][:40], "triangles": d["tris"][:40]}, note="; ".join(f"{a}: {b}" for a, b in sorted(d["pairs"].items(), key=lambda z: -z[1])[:4]))
    cnt = np.array([r["crossings"].get("source", {"count": 0})["count"] for r in rec])
    q = int(cnt.argmax())
    d = rec[q]["crossings"].get("source", {"pairs": {}, "at": [], "tris": []})
    at = sorted({NAMES[ctx.regions.keys[k]] for k in np.unique(ctx.regions.label[ctx.defect])}) if ctx.regions is not None and ctx.defect.any() else []
    cl.add("skin.cuts_through_itself.source", "Skin that already crosses in the source model", "fail" if ctx.base else "ok", full, region=", ".join(at) or None, frame=times[q],
           value=len(ctx.base) + int(cnt[q]), unit="crossing triangle pairs", expected="none", problem="the source mesh is wired so that skin runs through skin before anything moves", layer="source mesh",
           highlight={"points": d["at"][:40], "triangles": d["tris"][:40]},
           note=f"{len(ctx.base)} pairs cross in the standing model, {int(cnt[q])} more beside them in this frame; only new mesh connectivity can cure it" if ctx.base else "")
    if ctx.volume > 1e-4:
        cl.series("skin.volume", "Body volume stays the same", [abs(r["volume_ratio"] - 1) * 100 for r in rec], VOLUME[0] * 100, VOLUME[1] * 100, full, frames=times,
                  unit="% change", region="whole body", problem="the body grows or shrinks", layer=layer_hint, provisional=True)
    if rest_positions is not None:
        e = float(np.abs(np.asarray(rest_positions) - ctx.rest).max() * 1000)
        cl.add("skin.standing_unchanged", "The approved standing shape is untouched", "fail" if e > LEAK_MM[1] else ("warn" if e > LEAK_MM[0] else "ok"),
               Coverage(mode, {"vertices": (len(ctx.rest), len(ctx.rest))}), region="whole body", value=e, unit="mm", expected=f"up to {LEAK_MM[0]} mm",
               problem="a movement layer already changes the standing pose", layer=layer_hint)
    series = {"times": [round(float(t), 4) for t in times], "distinct_geometries": distinct,
              "stretch_p99_9": [q["p99_9"] for q in v], "stretch_max": [q["max"] for q in v], "squeeze_p0_1": [q["p0_1"] for q in v],
              "stretch_min": [q["min"] for q in v], "over_1_6": [q["over_1_6"] for q in v], "over_2_5": [q["over_2_5"] for q in v], "under_0_5": [q["under_0_5"] for q in v],
              "volume_ratio": [r["volume_ratio"] for r in rec], "area_max": [r["area"]["max"] for r in rec], "area_min": [r["area"]["min"] for r in rec],
              "crossings": {c: [r["crossings"].get(c, {"count": 0})["count"] for r in rec] for c in ("shoulder", "elbow", "hand", "other", "source")},
              "normal_change_p99": [r.get("normal_change_deg", {}).get("p99") for r in rec]}
    return cl, series


def motion_smoothness(positions, frame_count, rig_positions, mask=None, coverage=None):
    """Largest frame-to-frame jerkiness of the skin compared with that of the plain rig, in mm per frame squared."""
    def acc(fn):
        a, b, out = np.asarray(fn(0), float), np.asarray(fn(1), float), []
        for f in range(2, frame_count):
            c = np.asarray(fn(f), float)
            d = np.linalg.norm(c - 2 * b + a, axis=1) * 1000
            out.append(d if mask is None else d[mask])
            a, b = b, c
        return np.stack(out)
    A, B = acc(positions), acc(rig_positions)
    return {"skin_max": float(A.max()), "skin_frame": int(A.max(1).argmax()) + 1, "skin_p99_9": float(np.percentile(A, 99.9)),
            "rig_max": float(B.max()), "rig_p99_9": float(np.percentile(B, 99.9)), "ratio": float(A.max() / max(B.max(), 1e-9))}
