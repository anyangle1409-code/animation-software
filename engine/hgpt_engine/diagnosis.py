"""Which layer makes the skin invalid? The same measurement after every layer that shapes a frame.

The layers act one after another: stored mesh, fixed shapes, skeleton pose, skin weights, helper bones, corrective shapes, the engine's solved
flesh and skin, the played form, Blender's evaluation, the exported file, the viewer. Each is measured with the rules of ``mesh_checks`` in
every frame, so a defect can be traced to the layer in which it first appears, the layer that repairs it, and the layer that leaves it.

``origin_tests`` changes one thing at a time to tell causes from coincidences, and ``least_stretch`` gives the stretch that no deformation
method can avoid with the given standing surface.
"""
from __future__ import annotations

import copy
import os

import numpy as np

from . import mesh_checks as mc
from . import meshops as mo
from .lattice import polar
from .parallel import Workers
from .regions import AXILLA, NAMES, SHOULDER
from .stage import Stage

FORMAT = "hgpt.layers/1"
ZONES = {"upper arm": ("upper_arm_front", "upper_arm_back"), "shoulder cap": ("front_shoulder", "side_shoulder", "back_shoulder"), "armpit": AXILLA,
         "chest": ("chest",), "back and flank": ("lat", "teres", "shoulder_blade", "upper_back", "side_ribs"), "whole shoulder": SHOULDER,
         "elbow": ("elbow",), "forearm": ("forearm",), "hand": ("hand",)}
SAME_M = 2e-6                              # surfaces closer than this everywhere count as the same geometry


class Layer:
    """One step of the chain. ``surface(t)`` gives the vertices of the body, or is None when the version has no such layer."""

    def __init__(self, number, key, title, surface=None, note=""):
        self.number, self.key, self.title, self.surface, self.note = number, key, title, surface, note

    def to_json(self):
        return {"number": self.number, "key": self.key, "title": self.title, "used": self.surface is not None, "note": self.note}


def shown_surface(player, name, fill, fps):
    """Vertices of one mesh as a player shows them, put back into the order of the source mesh. What the file leaves out (skin that is
    always covered) is taken from ``fill``."""
    def f(t):
        X = np.array(fill(t))
        for d in player.surfaces(t / fps):
            if d["name"] == name and d["vid"] is not None:
                X[d["vid"]] = d["P"]
        return X
    return f


def carried(stage):
    """The rig's skin with trunk, neck and head carried by the trunk, before the solved flesh is laid over it."""
    return lambda t: stage.carrier.positions(stage.body, stage.pose(t), stage.keys == "model")


def chain(case, blender=None, export=None, viewer=None):
    """The layers of one case in the order in which they act (7b only where the trunk's skin is carried by the trunk)."""
    st, body = case.stage, case.stage.body
    fps = float(case.motion.get("fps", 20))
    make = lambda keys, followers, **kw: Stage(st.pkg, st.motion, st.cfg, st.sk, keys=keys, followers=followers, **kw)
    stored, standing = body.with_keys({}), make("none", st.followers).rest()
    engine = st.followers == "engine"
    own = st.tissue is not None or st.hands is not None
    trunk = st.carrier is not None
    solved = make(st.keys, st.followers, tissue=st.tissue, hands=st.hands, carrier=trunk)
    drivers = [q for q in st.ev.driven] or (["followers driven by the engine"] if st.ev.overrides or engine else [])
    played = make(st.keys, st.followers, tissue=st.tissue, hands=st.hands, carrier=trunk, runtime=st.runtime).positions if st.runtime else None
    recorded = body.name in st.recorded
    ref = st.positions
    show = lambda p: shown_surface(p, body.name, ref, fps) if p is not None else None
    return [
        Layer("1", "stored_mesh", "resting mesh as it is stored", lambda t: stored, "measured against the standing shape"),
        Layer("2", "standing", "resting mesh with its fixed shapes", lambda t: standing, "the reference for all later layers"),
        Layer("3", "skeleton", "skeleton pose", None, "bones only, no surface: see the skeleton report and 'origin'"),
        Layer("4", "weights", "bones and skin weights alone", make("none", "rest").positions),
        Layer("5", "constraints", "helper bones moved by constraints", make("none", "constraints").positions if st.ev.constrained else None,
              "" if st.ev.constrained else "the model has none"),
        Layer("6", "helpers", "helper bones moved by drivers", make("none", st.followers).positions if drivers else None, "driven once, by the engine" if engine else ("their turning is lost, as in the v0.2 bake" if st.followers == "v02" else "")),
        Layer("7", "correctives", "corrective shapes of the model", make("model", st.followers).positions if body.key_drivers else None, "" if body.key_drivers else "the model has no driven shapes"),
        *([Layer("7b", "trunk_skin", "trunk skin carried by the trunk", carried(make(st.keys, st.followers, tissue=st.tissue, carrier=True)))] if trunk else []),
        Layer("8", "engine_flesh", "the engine's flesh, skin and hands", solved.positions if own else None, "" if own else "not part of this version"),
        Layer("8b", "played", "played form: four weights and a few shapes", played, "" if played else "not part of this version"),
        Layer("9", "smoothing", "Blender smoothing modifiers", None, "not used: the engine does not need them" if engine or not recorded else "contained in layer 10; taken apart in the smoothing study"),
        Layer("10", "blender", "complete surface evaluated by Blender", show(blender) or ((lambda t: np.asarray(st.recorded[body.name][int(t)], float)) if recorded else None), "" if blender or recorded else "not recorded"),
        Layer("11", "export", "exported GLB file", show(export), "" if export else "not checked in this run"),
        Layer("12", "viewer", "picture in the viewer", show(viewer), "" if viewer else "not checked in this run"),
    ]


LEAST_SHARE = 0.1          # of the volume of a ball with the same skin: a flatter patch encloses nothing of its own, and a percentage of it says nothing


class Zones:
    """Closed volumes of anatomical zones; the closing caps are the same at rest and posed. Patches that enclose next to no volume are left out."""

    def __init__(self, ctx):
        R, self.z = ctx.regions, {}
        for n, names in ZONES.items():
            for s in "RL":
                T = ctx.tris[R.mask(*names, side=s)[ctx.tris].all(1)]
                if len(T) >= 40:
                    L = mo.boundary_loops(T)
                    v, P = mo.capped_region_volume(ctx.rest, T, L), ctx.rest[T]
                    area = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1).sum() / 2
                    if abs(v) >= LEAST_SHARE * area ** 1.5 / (6 * np.pi ** 0.5):
                        self.z[(n, s)] = (T, L, v)

    def ratios(self, X):
        return {k: mo.capped_region_volume(X, T, L) / v for k, (T, L, v) in self.z.items()}


def measure_layer(ctx, zones, X, before, rotation):
    """All numbers of one layer in one frame."""
    m = mc.measure(ctx, X)
    carried = np.einsum("vij,vj->vi", rotation, ctx.n0)
    carried /= np.maximum(np.linalg.norm(carried, axis=1), 1e-30)[:, None]
    turn = mo.angle_deg(carried, mo.vertex_normals(X, ctx.tris))
    strain = mo.triangle_strain(ctx.rest, X, ctx.tris)
    lab, sd = ctx.regions.label[ctx.tris[:, 0]], ctx.regions.side[ctx.tris[:, 0]]
    d = None if before is None else np.linalg.norm(X - before, axis=1) * 1000
    reg = {}
    for (k, s), v in m["regions"].items():
        i = ctx.regions.keys.index(k)
        vm = (ctx.regions.label == i) & (ctx.regions.side == s)
        ar = strain["area_ratio"][(lab == i) & (sd == s) & strain["valid"]]
        reg[(k, s)] = {"stretch": v[1], "stretch_max": v[0], "squeeze": 1 / max(v[4], 1e-6), "squeeze_max": 1 / max(v[3], 1e-6), "area_up": float(np.percentile(ar, 99.9)) if len(ar) else 1.0,
                       "area_down": 1 / max(float(np.percentile(ar, 0.1)), 1e-6) if len(ar) else 1.0, "normal_deg": float(np.percentile(turn[vm], 99)), "moved_mm": 0.0 if d is None else float(d[vm].max())}
    w = m["v02_region"]
    out = {"regions": reg, "shoulder": {"stretch": w["p99_9"], "stretch_max": w["max"], "squeeze": 1 / max(w["p0_1"], 1e-6), "squeeze_max": 1 / max(w["min"], 1e-6), "over_1_6": w["over_1_6"], "under_0_5": w["under_0_5"]},
           "zones": zones.ratios(X), "volume": m["volume_ratio"], "crossings": {k: v["count"] for k, v in m["crossings"].items()},
           "moved": None if d is None else {"max": float(d.max()), "mean": float(d.mean()), "rms": float(np.sqrt((d ** 2).mean())), "p95": float(np.percentile(d, 95)), "p99": float(np.percentile(d, 99))}}
    return out


_G = {}


def _rotation(t):
    st = _G["case"].stage
    return polar(st.matrices(st.body, t)[:, :, :3])[0]


def _same(a):
    """Which frames of one pose need their own measurement, per layer (float noise of a player can make equal poses differ)."""
    frames, out = a, []
    for j, q in enumerate(_G["layers"]):
        if q.surface is None:
            continue
        X = np.asarray(q.surface(frames[0]), float)
        out.append((j, frames[0], [frames[0]]))
        for t in frames[1:]:
            if np.abs(np.asarray(q.surface(t), float) - X).max() < SAME_M:
                out[-1][2].append(t)
            else:
                out.append((j, t, [t]))
    # frames that were not equal to the first one start a list of their own; join them back to the right group
    return out


def _measure(a):
    """One layer in one frame; None when its surface is the same as that of the layer before (then so are its numbers)."""
    j, t = a
    L = _G["layers"]
    prev = next((q for q in reversed(L[:j]) if q.surface is not None), None)
    X, B = np.asarray(L[j].surface(t), float), None if prev is None else np.asarray(prev.surface(t), float)
    if B is not None and np.abs(X - B).max() < SAME_M:
        return None
    return measure_layer(_G["ctx"], _G["zones"], X, B, _rotation(t))


def run(case, layers, frames=None, workers=None):
    """Measure every layer in every frame. Returns the table as a JSON-ready dict (no coordinates in it)."""
    st = case.stage
    fr = list(range(st.n)) if frames is None else [int(f) for f in frames]
    ref = next(q for q in layers if q.key == "standing").surface(0)
    ctx = mc.SurfaceContext(ref, st.body.tris, st.body.edges, st.regions(), st.body.name)
    _G.update(case=case, layers=layers, ctx=ctx, zones=Zones(ctx))
    groups = {}
    for f in fr:
        k = np.round(np.concatenate([st.bases[f][n].ravel() for n in sorted(st.bases[f])]) * 1e8).astype(np.int64).tobytes()
        groups.setdefault(k, []).append(f)
    w = workers or min(4, os.cpu_count() or 1)
    with Workers(w) as ex:
        jobs = [q for r in ex.map(_same, groups.values()) for q in r]
        res = list(ex.map(_measure, [(j, t) for j, t, _ in jobs]))
    table = [dict() for _ in layers]                                     # layer -> frame -> record
    used = [j for j, q in enumerate(layers) if q.surface is not None]
    for (j, _, ts), r in sorted(zip(jobs, res), key=lambda q: q[0][0]):
        for t in ts:
            table[j][t] = r if r is not None else {**table[used[used.index(j) - 1]][t], "moved": dict.fromkeys(("max", "mean", "rms", "p95", "p99"), 0.0)}
    return summarise(case, layers, table, fr, sum(r is not None for r in res), ctx)


def _worst(table, frames, get):
    """Per layer: (worst value, frame)."""
    out = []
    for T in table:
        if not T:
            out.append((None, None))
            continue
        v = [get(T[f]) for f in frames]
        i = int(np.argmax(v))
        out.append((round(float(v[i]), 4), int(frames[i])))
    return out


def trace(values, warn, fail):
    """Where a value first breaks its limit, what repaired it and what leaves it broken. ``values``: one per layer, None where unused."""
    used = [i for i, v in enumerate(values) if v is not None]
    bad = [i for i in used if values[i] > fail]
    first = bad[0] if bad else None
    first_warn = next((i for i in used if values[i] > warn), None)
    last = used[-1]
    left = None
    if values[last] > fail:                                              # walk back while it stays broken
        left = last
        for i in reversed(used[:-1]):
            if values[i] <= fail:
                break
            left = i
    better = [(values[a] - values[b], b) for a, b in zip(used, used[1:])]
    worse = [(values[b] - values[a], b) for a, b in zip(used, used[1:])]
    return {"first_fail": first, "first_warn": first_warn, "still_failing": left is not None, "failing_since": left, "last": values[last],
            "biggest_worsening": max(worse)[1] if worse and max(worse)[0] > 1e-6 else None, "biggest_improvement": max(better)[1] if better and max(better)[0] > 1e-6 else None}


def rebuilt_share(case, ctx):
    """How much of each region the engine's own flesh and skin replaces (0..1). There the layers before it leave no trace."""
    st, w = case.stage, np.zeros(len(ctx.rest))
    if st.tissue is not None:
        for _, i, q, _ in st.tissue.owned(st.body.name, st.body.name):
            w[i] = np.maximum(w[i], q)
    if st.hands is not None:
        w[ctx.regions.mask("hand")] = 1.0
    R = ctx.regions
    return {f"{k}:{s}": round(float(w[(R.label == R.keys.index(k)) & (R.side == s)].mean()), 3) for (k, s) in ctx.groups}


def blame(values, limit, start=0):
    """The layer since which the value has been over its limit without a break (None when it ends within it)."""
    used = [i for i, v in enumerate(values) if v is not None and i >= start]
    if not used or values[used[-1]] <= limit:
        return None
    left = used[-1]
    for i in reversed(used[:-1]):
        if values[i] <= limit:
            break
        left = i
    return left


def attribute(rows, rep):
    """Fill in the probable layer of every skin check that is not in order, with the values layer by layer. Changes ``rows`` in place."""
    side = {"right": "R", "left": "L", "both": ""}
    L = rep["layers"]
    flesh = next(i for i, q in enumerate(L) if q["key"] == "engine_flesh")
    at = {(r["region"], r["side"], r["measure"]): r for r in rep["rows"]}
    n = 0
    for r in rows:
        kind, _, rest = r["id"].partition(".")
        if kind != "skin" or r["level"] == "ok":
            continue
        what, _, region = rest.partition(".")
        if what in ("stretch", "squeeze"):
            q, lim = at.get((region, side[r["side"]], what)), rep["limits"][what]
        elif what in ("stretch_v02_region", "squeeze_v02_region"):
            q, lim = at[("v02_shoulder", "", what.split("_")[0])], rep["limits"][what.split("_")[0]]
        elif what == "cuts_through_itself" and region != "source":
            q, lim = at[(f"crossings_{region}", "", "crossings")], (0, 0)
        else:
            continue
        if q is None:
            continue
        rebuilt = rep["rebuilt_by_the_engine"].get(f"{q['region']}:{q['side']}", 1.0 if q["region"] == "v02_shoulder" else 0.0)
        i = blame(q["values"], lim[1] if r["level"] == "fail" else lim[0], flesh if rebuilt > 0.5 and L[flesh]["used"] else 0)
        if i is None:
            continue
        _name(r, L, i, q["values"])
        n += 1
    return n


def _name(r, layers, i, values):
    """Write the layer and the reading after every layer into one row."""
    r["layer"] = f"layer {layers[i]['number']}: {layers[i]['title']}"
    steps = ", ".join(f"{layers[j]['number']}: {v:.4g}" for j, v in enumerate(values) if v is not None and j >= 3)
    r["note"] = (r["note"].split(" | layers ")[0] + f" | layers {steps}").strip(" |")


def attribute_volume(rows, rep):
    """The same for the volume of the whole body (its limits are those of the check, in per cent)."""
    v = [None if q is None else abs(q) for q in rep["body_volume_change_percent"]]
    n = 0
    for r in rows:
        if r["id"] == "skin.volume" and r["level"] != "ok":
            i = blame(v, mc.VOLUME[r["level"] == "fail"] * 100)
            if i is not None:
                _name(r, rep["layers"], i, v)
                n += 1
    return n


def attribute_armpit(case, layers, rows, workers=None):
    """Armpit rows: every reading that is not in order is taken again on every layer at the moment where it is worst. Changes ``rows`` in place.

    Where the engine builds the armpit anew (its flesh layer), earlier layers cannot be the cause; their readings are listed all the same.
    """
    from . import axilla as ax
    st, L = case.stage, [q.to_json() for q in layers]
    bad = [r for r in rows if r["id"].startswith("armpit.") and r["level"] != "ok" and r["frame"] is not None]
    if not bad:
        return 0
    job = ax.prepare(st)
    use = [i for i, q in enumerate(layers) if q.surface is not None and i >= 3]
    times = sorted({t for r in bad for t in ([r["frame"], _before(r)] if r["id"] == "armpit.jump" else [r["frame"]])})
    at, todo = {}, []
    for i in use:
        for t in times:
            try:
                X = st.positions(t) if layers[i].key == "blender" and st.body.name in st.recorded else layers[i].surface(t)
            except KeyError:                                     # this moment was not recorded
                continue
            at[i, t] = len(todo)
            todo.append((np.asarray(X, float), st.pose(t)))
    res = ax.readings(job, todo, workers)
    of, limit, n = {k: (key, lim) for k, key, lim in ax.KEYS}, lambda lim, r: ax.LIMITS[lim][r["level"] == "fail"], 0
    flesh = next(i for i, q in enumerate(layers) if q.key == "engine_flesh")
    start = flesh if st.tissue is not None else 0
    for r in bad:
        s, what, sub = {"right": "R", "left": "L"}[r["side"]], *(r["id"].split(".") + [""])[1:3]
        values, up = [None] * len(layers), True
        for i in use:
            if (i, r["frame"]) not in at:
                continue
            q = res[at[i, r["frame"]]][s]
            if what in ("stretch", "squeeze"):
                v, lim = q["strain"][sub][what == "squeeze"], {"stretch": mc.STRETCH, "squeeze": mc.SQUEEZE}[what][r["level"] == "fail"]
            elif what == "jump":
                if (i, _before(r)) not in at:
                    continue
                v, lim = float(ax.rate_of_opening(res[at[i, _before(r)]][s]["volume_ml"], q["volume_ml"], r["frame"] - _before(r))), limit("jump", r)
            else:
                v, lim, up = q.get(of[what][0], np.nan), limit(of[what][1], r), ax.LIMITS[of[what][1]][2]
            values[i] = float(v) if np.isfinite(v) else None
        i = blame([v if v is None or up else -v for v in values], lim if up else -lim, start)
        if i is not None:
            _name(r, L, i, values)
            n += 1
    return n


def _before(row):
    """The moment before a jump: checks look at every frame and half-way between two frames."""
    return row["frame"] - (0.5 if row["coverage"]["complete"] else 4.0)


def summarise(case, layers, table, frames, measured, ctx):
    from .coverage import FAST, FULL, Coverage
    lim = {"stretch": mc.STRETCH, "squeeze": mc.SQUEEZE}
    rows = []
    for (k, s) in ctx.groups:
        for q, (w, f) in lim.items():
            v = _worst(table, frames, lambda r: r["regions"][(k, s)][q])
            rows.append({"region": k, "name": NAMES[k], "side": s, "measure": q, "values": [a for a, _ in v], "frames": [b for _, b in v], **trace([a for a, _ in v], w, f)})
    for q, (w, f) in lim.items():
        v = _worst(table, frames, lambda r: r["shoulder"][q])
        rows.append({"region": "v02_shoulder", "name": "whole shoulder (area as defined in v0.2)", "side": "", "measure": q, "values": [a for a, _ in v], "frames": [b for _, b in v], **trace([a for a, _ in v], w, f)})
    for c in ("shoulder", "elbow", "hand", "other", "source"):
        v = _worst(table, frames, lambda r: r["crossings"].get(c, 0))
        rows.append({"region": f"crossings_{c}", "name": f"skin crossing skin: {c}", "side": "", "measure": "crossings", "values": [a for a, _ in v], "frames": [b for _, b in v], **trace([a for a, _ in v], 0, 0)})
    each = lambda get: [None if not T else get(T) for T in table]
    big = lambda T, g: round(float(max(g(T[f]) for f in frames)), 4)
    extra = {
        "whole_shoulder": {q: [a for a, _ in _worst(table, frames, lambda r: r["shoulder"][q])] for q in ("stretch", "stretch_max", "squeeze", "squeeze_max", "over_1_6", "under_0_5")},
        "body_volume_change_percent": each(lambda T: round(float(max((T[f]["volume"] - 1 for f in frames), key=abs)) * 100, 3)),
        "zone_volume_change_percent": {f"{n}:{s}": each(lambda T: round(float(max((T[f]["zones"][(n, s)] - 1 for f in frames), key=abs)) * 100, 2)) for n, s in _G["zones"].z},
        "moved_from_the_layer_before_mm": {q: each(lambda T: None if T[frames[0]]["moved"] is None else big(T, lambda r: r["moved"][q])) for q in ("max", "mean", "rms", "p95", "p99")},
        "normal_change_deg_p99": {f"{k}:{s}": each(lambda T: big(T, lambda r: r["regions"][(k, s)]["normal_deg"])) for (k, s) in ctx.groups if k in SHOULDER or k in ("elbow", "forearm", "hand")},
        "area_growth": {f"{k}:{s}": each(lambda T: big(T, lambda r: r["regions"][(k, s)]["area_up"])) for (k, s) in ctx.groups if k in SHOULDER or k == "elbow"},
        "area_loss": {f"{k}:{s}": each(lambda T: big(T, lambda r: r["regions"][(k, s)]["area_down"])) for (k, s) in ctx.groups if k in SHOULDER or k == "elbow"},
    }
    cov = Coverage(FULL if len(frames) == case.stage.n else FAST, {"frames": (len(frames), case.stage.n), "vertices": (len(ctx.rest), len(ctx.rest)), "triangles": (len(ctx.tris), len(ctx.tris))}, subframes=0,
                   includes=[f"{measured} different surfaces measured for {len(frames)} frames in {sum(q.surface is not None for q in layers)} layers; surfaces that agree within {SAME_M * 1000:g} mm share a result"])
    return {"format": FORMAT, "label": case.label, "version": case.version, "model": case.stage.pkg.meta["name"], "layers": [q.to_json() for q in layers],
            "limits": {"stretch": mc.STRETCH, "squeeze": mc.SQUEEZE, "crossings": 0, "status": "provisional, unchanged from v0.2"}, "coverage": cov.to_json(), "rebuilt_by_the_engine": rebuilt_share(case, ctx), "rows": rows, **extra}


# ------------------------------------------------------------------ telling causes from coincidences
def _weights(mesh):
    n = mesh.n
    k = int(mesh.w_bone.max()) + 1
    W = np.zeros((n, k))
    np.add.at(W, (np.repeat(np.arange(n), mesh.w.shape[1]), mesh.w_bone.ravel()), mesh.w.ravel())
    return W


def softened(mesh, steps, where=None, keep=12):
    """A copy of the mesh whose skin weights are spread over their neighbours ``steps`` times (None: as gradual as they can be, i.e. every
    marked vertex has the average weights of its neighbours). For experiments only."""
    from scipy import sparse
    from scipy.sparse.linalg import splu
    n, e = mesh.n, mesh.edges
    W = _weights(mesh)
    A = sparse.csr_matrix((np.ones(2 * len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n))
    m = np.ones(n, bool) if where is None else np.asarray(where, bool)
    deg = np.maximum(np.asarray(A.sum(1)).ravel(), 1)
    if steps is None:
        i, o_ = np.where(m)[0], np.where(~m)[0]
        L = sparse.diags(deg) - A
        W[i] = splu(L[i][:, i].tocsc()).solve(np.asarray(A[i][:, o_] @ W[o_]))
    else:
        A = sparse.diags(1 / deg) @ A
        for _ in range(steps):
            W[m] = (0.5 * W + 0.5 * (A @ W))[m]
    o = np.argsort(-W, axis=1)[:, :keep]
    w = np.take_along_axis(W, o, 1)
    out = copy.copy(mesh)
    out.w_bone, out.w = o.astype(np.int32), w / np.maximum(w.sum(1), 1e-12)[:, None]
    out.unweighted = mesh.unweighted & (w.sum(1) <= 1e-4)
    return out


def hand_over(mesh, pkg, sk, rest, path, side):
    """Along a line of skin from the arm to the waist: over what length does the skin change from following the arm to following the trunk?"""
    from .deform import bone_share
    down, todo = set(), [sk.side_bone("upperarm", side)]
    while todo:
        q = todo.pop()
        down.add(q)
        todo += [n for n, b in pkg.bones.items() if b.parent == q]
    w = bone_share(mesh, pkg, down)[path]
    x = np.r_[0, np.cumsum(np.linalg.norm(np.diff(rest[path], axis=0), axis=1))]
    top, low = np.where(w >= 0.9)[0], np.where(w <= 0.1)[0]
    i = top[top < low[0]].max() if len(low) and (top < low[0]).any() else 0
    j = low[low > i].min() if (low > i).any() else len(path) - 1
    return {"changes_over_mm": round(float(x[j] - x[i]) * 1000, 1), "skin_available_mm": round(float(x[-1]) * 1000, 1)}


def least_stretch(rest, edges, a, b, posed, slide_m=0.0, most=48):
    """The stretch no method can avoid between two parts whose skin is held by the bones.

    Along any chain of edges from ``a`` to ``b`` the posed length is at least the straight distance, so the average stretch of that chain, and
    therefore its largest edge stretch, is at least (straight distance posed) / (shortest edge path at rest). ``slide_m``: how far the skin may
    slip towards the gap at each end. Returns the pair with the largest value: ratio, rest path and posed distance in metres, and the path.
    """
    from scipy import sparse
    from scipy.sparse.csgraph import dijkstra
    a, b = np.asarray(a), np.asarray(b)
    a = a[np.linspace(0, len(a) - 1, min(most, len(a))).round().astype(int)]
    L = np.linalg.norm(rest[edges[:, 0]] - rest[edges[:, 1]], axis=1)
    G = sparse.csr_matrix((L, (edges[:, 0], edges[:, 1])), shape=(len(rest),) * 2)
    D, before = dijkstra(G, directed=False, indices=a, return_predecessors=True)
    gap = np.linalg.norm(posed[a][:, None] - posed[b][None], axis=2)
    r = np.maximum(gap - 2 * slide_m, 0) / np.maximum(D[:, b], 1e-9)
    i, j = np.unravel_index(int(np.argmax(r)), r.shape)
    path, v = [int(b[j])], int(b[j])
    while v != a[i] and before[i, v] >= 0:
        v = int(before[i, v])
        path.append(v)
    return {"ratio": float(r[i, j]), "rest_path_m": float(D[i, b[j]]), "posed_distance_m": float(gap[i, j]), "path": path[::-1]}


def held_skin(stage, side):
    """(vertices of the lower quarter of the upper arm, vertices of the waist) of one side: skin that no arm movement can shift much."""
    sk, P = stage.sk, stage.rest()
    rest = sk.fk({})
    W = lambda n: sk.landmark_world(rest, n)
    g, e = W(f"GH_{side}"), W(f"EJC_{side}")
    lat = sk.anatomical_right if side == "R" else -sk.anatomical_right
    u = (P - g) @ (e - g) / ((e - g) @ (e - g))
    d = np.linalg.norm(P - g - u[:, None] * (e - g), axis=1)
    h = sk.meta.get("mesh_height_m", 1.77) / 1.77
    R = stage.regions()
    arm = (u > 0.75) & (u < 1.0) & (d < 0.075 * h) & (((P - g) @ lat) > -0.02 * h) & R.mask("upper_arm_front", "upper_arm_back", "elbow", side=side)
    px = W("PX")[2]
    f = W(f"WJC_{side}")
    v = np.clip((P - e) @ (f - e) / ((f - e) @ (f - e)), 0, 1)
    far = np.minimum(d, np.linalg.norm(P - e - v[:, None] * (f - e), axis=1)) > 0.10 * h                # the hanging forearm is not the waist
    waist = (P[:, 2] < px - 0.16 * h) & (P[:, 2] > px - 0.24 * h) & R.mask("belly", "lower_back", side=side) & far
    return np.where(arm)[0], np.where(waist)[0]


def shoulder_numbers(ctx, X, crossings=True):
    m = mc.measure(ctx, X, crossings=crossings)
    w = m["v02_region"]
    out = {"stretch_p99_9": round(w["p99_9"], 3), "stretch_max": round(w["max"], 3), "squeeze_p99_9": round(1 / max(w["p0_1"], 1e-6), 3), "volume_change_percent": round(100 * (m["volume_ratio"] - 1), 2)}
    if crossings:
        out["crossings"] = m["crossing_total"]
    return out


def origin_tests(case, frames=(0, 20, 45), soften=(0, 40, None)):
    """One change at a time, always from "bones and skin weights alone". Answers which part of the pipeline causes the strain."""
    st, b = case.stage, case.stage.body
    make = lambda keys, followers: Stage(st.pkg, st.motion, st.cfg, st.sk, keys=keys, followers=followers)
    plain = make("none", "rest")
    ref = plain.rest()
    ctx = mc.SurfaceContext(ref, b.tris, b.edges, st.regions(), b.name)
    out = {}
    # the ruler itself, on this very mesh
    A = np.diag([2.0, 1.0, 0.5])
    s, ok = mo.edge_stretch(ref, ref @ A.T, b.edges)
    q, _ = mo.edge_stretch(ref, ref @ st.pose(frames[-1])[st.sk.side_bone("upperarm", "R")][:3, :3].T + 0.3, b.edges)
    out["ruler"] = {"question": "Is the strain measurement itself right on this mesh?", "stretched_2_1_half": {"expected_max": 2.0, "measured_max": round(float(s[ok].max()), 5), "expected_min": 0.5, "measured_min": round(float(s[ok].min()), 5)},
                    "turned_and_moved": {"expected": 1.0, "measured_largest_error": float(np.abs(q[ok] - 1).max())}, "same_vertices": bool(mo.correspondence_check(ref, plain.positions(frames[-1]), b.edges)[0]),
                    "degenerate_edges_left_out": int((~ok).sum())}
    # do bones stretch?
    worst = max(float(np.abs(M[:3, :3].T @ M[:3, :3] - np.eye(3)).max()) for f in range(st.n) for M in st.pose(f).values())
    out["stretching_bones"] = {"question": "Does any bone change its size?", "largest_scale_error": worst, "answer": "no" if worst < 1e-4 else "yes",
                               "note": "0.0001 is 0.03 mm on a 30 cm bone; smaller values are rounding in the stored matrices"}
    P = {f: plain.positions(f) for f in frames}
    out["weights_alone"] = {str(f): shoulder_numbers(ctx, P[f]) for f in frames}
    out["with_helpers"] = {str(f): shoulder_numbers(ctx, make("none", st.followers).positions(f)) for f in frames}
    if b.key_drivers:
        out["with_correctives"] = {str(f): shoulder_numbers(ctx, make("model", st.followers).positions(f)) for f in frames}
    f = frames[-1]
    where = st.regions().mask(*SHOULDER)
    S = plain.ev.pose(plain.basis(f))
    from .deform import apply, blend_matrices, skin_matrices
    M, co = skin_matrices(st.pkg, S), b.with_keys(plain.ev.static_values(b))
    out["softer_weights"] = {"question": "Does the strain go away when the skin weights change more gradually?", "frame": f,
                             "steps": {"as gradual as possible" if k is None else str(k): shoulder_numbers(ctx, apply(blend_matrices(softened(b, k, where), M), co)) for k in soften}}
    return out
