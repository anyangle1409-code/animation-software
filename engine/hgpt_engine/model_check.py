"""The gate every model passes before the engine works with it: the same questions for a man and a woman, for a first import and for a later version.

Input is a model package (tools/extract_model_blender.py) and its adapter, optionally the calibrated skeleton, the standing surface as Blender shows it, and an
earlier package to compare with. Nothing is changed. A finding is a statement about the file, not a judgement of how the model looks.

Three kinds of answers: ``fail`` = the engine would work with something wrong (sides swapped, another scale, a bone missing); ``warn`` = somebody has to know
or decide it; ``ok``. The proportions of a model belong to its owner: they can never fail here.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from . import meshops as mo
from .adapter import RestSurface, validate_landmarks
from .checks import CheckList, grade
from .coverage import FULL, Coverage
from .deform import apply, blend_matrices, skin_matrices
from .ownership import make_evaluator

MIDDLE = ("root", "pelvis", "spine_01", "spine_02", "spine_03", "neck", "head")
CHAIN = {"clavicle": "spine_03", "scapula": "clavicle", "upperarm": "scapula", "forearm": "upperarm", "hand": "forearm", "thigh": "pelvis", "shin": "thigh", "foot": "shin", "toe": "foot"}
FINGERS = [f"{f}_0{i}" for f in ("thumb", "index", "middle", "ring", "pinky") for i in (1, 2, 3)]
LENGTHS = {"upper arm": ("upperarm", "forearm"), "forearm": ("forearm", "hand"), "thigh": ("thigh", "shin"), "shin": ("shin", "foot")}
# shares of the stature, from memory after de Leva 1996 (100 men, 15 women); her thigh ends at another hip point, so legs are compared as a whole
SHARE = {"male": {"upper arm": 0.162, "forearm": 0.154, "leg": 0.492}, "female": {"upper arm": 0.159, "forearm": 0.152, "leg": 0.462}}
LIMITS = {"stature_m": (1.4, 2.1), "floor_mm": (30, 200), "faces_deg": (35, 70), "pair_pct": (5, 20), "share_pct": 15, "far_m": 0.30, "shown_mm": (1.0, None), "same_bone_mm": (0.01, 1.0), "same_turn_deg": (0.01, 0.5), "web_mm": (12, 25)}
HAND_POINTS = 200                             # a hand with fewer points has no fingers that could be followed


def _seg(P, a, b):
    d = b - a
    t = np.clip((P - a) @ d / max(float(d @ d), 1e-12), 0, 1)
    return np.linalg.norm(P - a - t[:, None] * d, axis=1)


def _tail(pkg, n):
    M = pkg.bones[n].rest
    return M[:3, 3] + M[:3, 1] * pkg.bones[n].length


def _above(pkg, n):
    while pkg.bones[n].parent:
        n = pkg.bones[n].parent
        yield n


def _names(x, most=6):
    x = list(x)
    return ", ".join(map(str, x[:most])) + (f" and {len(x) - most} more" if len(x) > most else "")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def surface_facts(P, T):
    """Open and overused edges, triangles without area or stored twice, and closed pieces that are inside out."""
    E = mo.EdgeFaces(T)
    lab = mo.pieces(np.bincount(T.ravel(), minlength=len(P)) > 0, mo.edges_of(T))
    tl, open_piece = lab[T[:, 0]], set(lab[np.asarray(E.boundary_edges, int).reshape(-1, 2)[:, 0]].tolist())
    d = np.einsum("ij,ij->i", P[T[:, 0]], np.cross(P[T[:, 1]], P[T[:, 2]])) / 6
    vol = dict(zip(*(q.tolist() for q in (lambda u, i: (u, np.bincount(i, d)))(*np.unique(tl, return_inverse=True)))))
    size = dict(zip(*(q.tolist() for q in np.unique(tl, return_counts=True))))
    area = np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1) / 2
    inside_out = [k for k, v in vol.items() if v < 0 and k not in open_piece and size[k] > 3]
    return {"pieces": len(vol), "open_edges": len(E.boundary_edges), "shared_by_three": E.nonmanifold_edges, "without_area": int((area < 1e-12).sum()),
            "twice": int(len(T) - len(np.unique(np.sort(T, axis=1), axis=0))), "inside_out": [(k, size[k]) for k in inside_out], "piece_of": lab}


def standing_surfaces(pkg, cfg):
    """({mesh: standing surface as the engine shows it}, {mesh: values of its shapes})."""
    ev = make_evaluator(pkg, cfg)
    pose = ev.pose({})
    keys = {m.name: ev.key_values(m, pose) for m in pkg.meshes}
    S = skin_matrices(pkg, pose)
    return {m.name: apply(blend_matrices(m, S), m.with_keys(keys[m.name])) for m in pkg.meshes}, keys


def _fingers(cl, pkg, cfg, sk, X, whole):
    """Neighbouring fingers must be separate down to where a real web begins, otherwise they cannot close round a handle one by one."""
    from . import finger_webs as fw
    from .adapter import _skeleton_from_package
    sk, me, lim = sk or _skeleton_from_package(pkg, cfg), pkg.body, LIMITS["web_mm"]
    if not all(sk.side_bone(f"{f}_0{j}", s) in pkg.bone_index for f in fw.FINGERS for j in (1, 2, 3) for s in "RL"):
        return                                                   # model.bones has said so already
    for s, side in (("R", "right"), ("L", "left")):
        own, tris = fw.hand_part(sk, s, pkg.bone_index, me.w_bone, me.w, me.tris)
        if own.sum() < HAND_POINTS:
            continue
        what = dict(side=side, region="hand", unit="mm", expected=f"joined at most {lim[0]} mm beyond a real web", layer="mesh")
        fr = fw.frame(sk, s)
        try:
            rows = fw.measure((X - fr["o"]) @ fr["R"].T, tris, own, fr)[0]
        except ValueError as e:
            cl.add("model.fingers", "Neighbouring fingers are separate down to the web", "warn", whole(vertices=int(own.sum())), problem=f"the fingers could not be followed: {e}", **what)
            continue
        k = max(rows, key=lambda q: rows[q]["beyond_the_web_mm"])
        cl.add("model.fingers", "Neighbouring fingers are separate down to the web", grade(rows[k]["beyond_the_web_mm"], *lim), whole(vertices=int(own.sum())), value=rows[k]["beyond_the_web_mm"],
               problem=f"{k} joined by skin almost to the tip; part them on a copy: adapt_copy.py --fingers yes", limits=lim, provisional=True, **what)


def check_model(pkg, cfg, sk=None, shown=None, against=None, source=None, version=""):
    """``sk``: the calibrated skeleton; ``shown``: {mesh name: standing surface as Blender shows it}; ``against``: an earlier package; ``source``: the .blend itself."""
    cl = CheckList("model", cfg.get("model", pkg.meta["name"]), version)
    body, nb = pkg.body, len(pkg.order)
    whole = lambda **q: Coverage(FULL, {k: (v, v) for k, v in q.items()}, includes=["the standing model"])
    bones = whole(bones=nb)
    fwd, up = (np.asarray(cfg["axes"][k], float) for k in ("forward", "up"))
    right = np.cross(fwd, up)
    suf = {"R": cfg["side_mapping"]["right"], "L": cfg["side_mapping"]["left"]}
    head = {n: pkg.bones[n].rest[:3, 3] for n in pkg.order}

    # ---- which file
    got = sha256(source) if source else pkg.meta["source_sha256"]
    same = got == cfg["source_sha256"]
    cl.add("model.source", "The file is the one the adapter was written for", "ok" if same else "warn", whole(files=1), region="file", expected="the same fingerprint",
           problem="another file or a later version: the landmark rules and the decisions about helpers and shapes in the adapter have to be confirmed for it", layer="file")
    if source and got != pkg.meta["source_sha256"]:
        cl.add("model.package", "The package was made from this file", "fail", whole(files=1), region="file", problem="the package belongs to another version of the file: extract it again", layer="file")
    straight = pkg.meta.get("armature_matrix_identity", True) and all(m.get("object_matrix_identity", True) for m in pkg.meta["meshes"])
    cl.add("model.transforms", "Rig and meshes have no scale or turn of their own", "ok" if straight else "warn", whole(objects=1 + len(pkg.meshes)), region="file", problem="an object carries a transform; the package holds it applied", layer="file")

    # ---- size and directions
    h = body.co @ up
    tall, low = float(np.ptp(h)), float(h.min())
    a, b = LIMITS["stature_m"]
    cl.add("model.size", "The model is as tall as an adult, in metres", "ok" if a <= tall <= b else "warn" if a * .85 <= tall <= b * 1.1 else "fail", whole(vertices=body.n), region="whole body", value=tall, unit="m",
           expected=f"{a:g} to {b:g}", problem="other units or another scale", layer="file")
    cl.add("model.floor", "The feet stand at height zero", grade(abs(low) * 1000, *LIMITS["floor_mm"]), whole(vertices=body.n), region="feet", value=low * 1000, unit="mm", expected=f"within {LIMITS['floor_mm'][0]} mm", problem="the floor is somewhere else",
           layer="file")
    side_bones = {s: [n for n in pkg.order if n.endswith(suf[s]) and n not in MIDDLE] for s in "RL"}
    missing = [n for n in MIDDLE[1:] if n not in head] + [q + suf[s] for s in "RL" for q in [*CHAIN, *FINGERS] if q + suf[s] not in head]
    cl.add("model.bones", "Every bone the engine poses is there", "fail" if missing else "ok", bones, region="skeleton", value=len(missing), unit="missing", expected="none", problem="missing: " + _names(missing), layer="skeleton")
    if missing:
        return cl                                                                    # the rest would only repeat the same gap in other words
    stand, keys = standing_surfaces(pkg, cfg)
    wrong = [n for s, q in (("R", 1), ("L", -1)) for n in side_bones[s] if head[n] @ right * q < -0.002]
    cl.add("model.sides", "Right is the model's own right", "fail" if wrong else "ok", bones, region="skeleton", value=len(wrong), unit="bones", expected=f"names ending in {suf['R']} lie on the anatomical right",
           problem="on the other side: " + _names(wrong), layer="skeleton")
    off = []
    for s in "RL":
        d = head["toe" + suf[s]] - head["foot" + suf[s]]
        off.append(float(np.degrees(np.arctan2(np.linalg.norm(np.cross(d - (d @ up) * up, fwd)), d @ fwd))))
    cl.add("model.faces", "The model looks forward and stands upright", "fail" if (head["head"] - head["pelvis"]) @ up < 0.2 * tall else grade(max(off), *LIMITS["faces_deg"]), bones, region="skeleton", value=max(off), unit="deg",
           expected="feet within 35 degrees of the direction the adapter calls forward", problem="forward or up is another direction than the adapter says", layer="skeleton")
    broken = [q + suf[s] for s in "RL" for q, p in CHAIN.items() if (p if p in MIDDLE else p + suf[s]) not in _above(pkg, q + suf[s])]
    cl.add("model.chains", "Bones hang together from trunk to hand and foot", "fail" if broken else "ok", bones, region="skeleton", value=len(broken), unit="bones", expected="every bone below the one that carries it",
           problem="not carried by the bone above: " + _names(broken), layer="skeleton")

    # ---- proportions: the owner's, only reported
    ln = {s: {k: float(np.linalg.norm(head[b1 + suf[s]] - head[a1 + suf[s]])) for k, (a1, b1) in LENGTHS.items()} for s in "RL"}
    k, d = max(((k, abs(ln["R"][k] / ln["L"][k] - 1) * 100) for k in LENGTHS), key=lambda q: q[1])
    cl.add("model.pairs", "Right and left limbs are equally long", "ok" if d <= LIMITS["pair_pct"][0] else "warn", bones, region="skeleton", value=d, unit="%", expected=f"up to {LIMITS['pair_pct'][0]} %", problem=f"{k}: the two sides differ",
           layer="skeleton", limits=LIMITS["pair_pct"])
    share = {"upper arm": ln["R"]["upper arm"] + ln["L"]["upper arm"], "forearm": ln["R"]["forearm"] + ln["L"]["forearm"], "leg": sum(ln[s][q] for s in "RL" for q in ("thigh", "shin"))}
    dev = {k: (v / 2 / tall / SHARE[cfg["sex"]][k] - 1) * 100 for k, v in share.items()}
    k = max(dev, key=lambda q: abs(dev[q]))
    cl.add("model.proportions", "Limbs of the rig are as long as those of most people", "ok" if abs(dev[k]) <= LIMITS["share_pct"] else "warn", bones, region="skeleton", value=dev[k], unit="%", expected=f"within {LIMITS['share_pct']} % of the average share of the stature",
           problem=f"{k}: " + ("longer" if dev[k] > 0 else "shorter") + " than average", provisional=True, layer="skeleton", note="averages from memory; the rig's bone ends are not joint centres; proportions are the owner's decision", source="deleva_1996_segments")

    # ---- skin weights
    for me in pkg.meshes:
        n = int(me.unweighted.sum())
        cl.add("model.weights", "Every point is carried by a bone", "ok" if n == 0 else "fail" if me.role == "body" else "warn", whole(vertices=me.n), region=me.name, value=n, unit="points", expected="none",
               problem="points that stay behind when the model moves" + ("; a garment can be bound to the skin with tools/dress_copy.py" if me.role == "garment" else ""), layer="skin weights")
        far, worst = np.zeros(me.n, bool), 0.0
        for j in np.unique(me.w_bone[me.w > 0]):
            on = np.where(((me.w_bone == j) & (me.w > 0.05)).any(1))[0]
            if len(on):
                q = _seg(me.co[on], head[pkg.order[j]], _tail(pkg, pkg.order[j]))
                far[on] |= q > LIMITS["far_m"]
                worst = max(worst, float(q.max()))
        cl.add("model.weights_near", "Points follow bones that are near them", "ok" if not far.any() else "warn", whole(vertices=me.n), region=me.name, value=worst * 1000, unit="mm", expected=f"no bone farther than {LIMITS['far_m'] * 1000:.0f} mm",
               problem=f"{int(far.sum())} points follow a distant bone", layer="skin weights", highlight={"vertices": np.where(far)[0][:200].tolist()} if far.any() else None)

    # ---- surfaces
    for me in pkg.meshes:
        X = stand[me.name]
        f, c = surface_facts(X, me.tris), whole(triangles=len(me.tris))
        bad = [f"{f['shared_by_three']} edges shared by three or more triangles"] * (f["shared_by_three"] > 0) + [f"{f['twice']} triangles stored twice"] * (f["twice"] > 0) + [f"{f['without_area']} triangles without area"] * (f["without_area"] > 0) \
            + [f"{f['open_edges']} open edges"] * (f["open_edges"] > 0 and me.role == "body")
        cl.add("model.surface", "The surface is whole", "ok" if not bad else "warn", c, region=me.name, value=f["open_edges"], unit="open edges", expected="closed skin, no doubled or empty triangles", problem="; ".join(bad), layer="mesh")
        n = sum(q for _, q in f["inside_out"])
        cl.add("model.inside_out", "No part is stored inside out", "ok" if n == 0 else "warn", c, region=me.name, value=len(f["inside_out"]), unit="parts", expected="none", problem=f"{n} vertices or triangles belong to parts whose outside points inwards", layer="mesh")
        p, _ = mo.intersecting_triangles(X, me.tris)
        cl.add("model.crossings", "The standing surface does not pass through itself", "ok" if not len(p) else "warn", c, region=me.name, value=len(p), unit="triangle pairs", expected="none", problem="skin or cloth cuts through itself before anything moves",
               layer="mesh", highlight={"vertices": np.unique(me.tris[p.ravel()])[:200].tolist()} if len(p) else None)

    _fingers(cl, pkg, cfg, sk, stand[body.name], whole)

    # ---- what else moves the surface
    helpers = sorted({n for n, r in pkg.bone_rec.items() if r["constraints"]} | {q["data_path"].split('"')[1] for q in pkg.meta.get("bone_drivers", []) if '"' in q["data_path"]})
    owned = {n for d in cfg["ownership"].values() for n in d.get("bones", [])}
    open_ = [n for n in pkg.order if n not in owned]
    cl.add("model.owners", "It is decided for every bone who moves it", "ok" if not open_ else "fail", bones, region="skeleton", value=len(open_), unit="bones", expected="every bone has one owner in the adapter", problem="nobody owns " + _names(open_), layer="adapter",
           note=f"{len(helpers)} bones move by themselves in the source: {_names(helpers, 12)}" if helpers else "no bone moves by itself in the source")
    known = str(cfg.get("deformation", ""))
    for me, rec in zip(pkg.meshes, pkg.meta["meshes"]):
        extra = [q["type"] for q in rec.get("modifiers", []) if q["type"] != "ARMATURE" and q.get("show_render", True)]
        left = [k["name"] for k in me.keys if not k.get("mute")]
        cl.add("model.extras", "Shapes and modifiers of the source are known", "ok" if not extra or "modifier" in known.lower() else "warn", whole(meshes=1), region=me.name, value=len(extra), unit="modifiers",
               expected="described in the adapter", problem="modifiers the adapter does not mention: " + _names(extra), layer="adapter", note=f"{len(left)} shapes, {len(extra)} modifiers besides the skeleton's")
    if shown:
        for me in pkg.meshes:
            if me.name not in shown:
                continue
            X, S = np.asarray(shown[me.name], float), stand[me.name]
            if len(X) == len(S):
                d = np.linalg.norm(X - S, axis=1) * 1000
            else:
                d = np.abs(mo.SurfaceDistance(S, me.tris).query(X, max_dist=0.2)[0]) * 1000
            i = int(np.nanargmax(d))
            cl.add("model.shown", "The engine stands the model the way its own file shows it", "ok" if d[i] <= LIMITS["shown_mm"][0] else "warn", whole(vertices=len(X)), region=me.name, value=float(d[i]), unit="mm", expected=f"within {LIMITS['shown_mm'][0]:g} mm",
                   problem=f"{int((d > 1).sum())} points differ by more than 1 mm: modifiers or shapes of the source act on the standing model. The owner has to say which of the two surfaces is the approved one", layer="source")

    # ---- landmarks
    if sk is not None:
        rows = validate_landmarks(RestSurface(pkg, cfg, keys), sk, cfg.get("landmark_depth_exceptions_mm"))
        bad = [r for r in rows if not r["ok"]]
        cl.add("model.landmarks", "Joint centres and bony points lie at a believable depth", "ok" if not bad else "warn", whole(landmarks=len(rows)), region="skeleton", value=len(bad), unit="landmarks", expected="all inside the body, at their usual depth under the skin",
               problem="; ".join(f"{r['landmark']} {r['depth_mm']:.0f} mm ({r['problem']})" for r in bad[:8]), layer="landmarks", provisional=True, note=f"{sum(bool(q.estimated) for q in sk.landmarks.values())} of {len(sk.landmarks)} landmarks are placed by rule")

    if against is not None:
        compare(cl, pkg, against, whole)
    return cl


def compare(cl, pkg, old, whole):
    """What a later version changed: bones (which every stored movement depends on) and the points of the skin."""
    gone, new = [n for n in old.order if n not in pkg.bones], [n for n in pkg.order if n not in old.bones]
    both = [n for n in pkg.order if n in old.bones]
    par = [n for n in both if pkg.bones[n].parent != old.bones[n].parent]
    D = [np.linalg.inv(old.bones[n].rest) @ pkg.bones[n].rest for n in both]
    way = np.array([np.linalg.norm(pkg.bones[n].rest[:3, 3] - old.bones[n].rest[:3, 3]) for n in both]) * 1000
    turn = np.array([np.degrees(np.arccos(np.clip((np.trace(d[:3, :3]) - 1) / 2, -1, 1))) for d in D])
    i, c = int(np.argmax(way)), whole(bones=len(pkg.order))
    lv = "fail" if gone or par else max(grade(way.max(), *LIMITS["same_bone_mm"]), grade(turn.max(), *LIMITS["same_turn_deg"]), "warn" if new else "ok", key=("ok", "warn", "fail").index)
    cl.add("model.same_rig", f"Same skeleton as {old.meta['name']}", lv, c, region="skeleton", value=float(way.max()), unit="mm", expected="same bones in the same places: stored movements stay valid",
           problem="; ".join(q for q in ("missing " + _names(gone) if gone else "", "new " + _names(new) if new else "", "other parents " + _names(par) if par else "", f"largest shift at {both[i]}, largest turn {turn.max():.3f} deg" if way.max() > LIMITS["same_bone_mm"][0] or turn.max() > LIMITS["same_turn_deg"][0] else "") if q),
           layer="skeleton")
    a, b = pkg.body, old.body
    if a.n == b.n and len(a.tris) == len(b.tris) and np.array_equal(a.tris, b.tris):
        d = np.linalg.norm(a.co - b.co, axis=1) * 1000
        cl.add("model.same_skin", f"Same skin as {old.meta['name']}", "ok" if d.max() < 0.01 else "warn", whole(vertices=a.n), region="whole body", value=float(d.max()), unit="mm", expected="unchanged standing surface", problem=f"{int((d > 0.01).sum())} points were moved", layer="mesh")
        nr = {n: j for j, n in enumerate(sorted({*pkg.order, *old.order}))}
        key, val = [], []
        for m, order, sign in ((a, pkg.order, 1.0), (b, old.order, -1.0)):
            v, j = np.nonzero(m.w)
            key.append(v * len(nr) + np.array([nr[n] for n in order])[m.w_bone[v, j]])
            val.append(sign * m.w[v, j])
        k, i = np.unique(np.concatenate(key), return_inverse=True)
        n = len(np.unique(k[np.abs(np.bincount(i, np.concatenate(val))) > 1e-4] // len(nr)))
        cl.add("model.same_weights", f"Same skin weights as {old.meta['name']}", "ok" if n == 0 else "warn", whole(vertices=a.n), region="whole body", value=n, unit="points", expected="unchanged", problem="points that follow the bones differently now", layer="skin weights")
    else:
        d = np.abs(mo.SurfaceDistance(b.co, b.tris).query(a.co, max_dist=0.2)[0]) * 1000
        cl.add("model.same_skin", f"Same skin as {old.meta['name']}", "warn", whole(vertices=a.n), region="whole body", value=float(np.nanmax(d)), unit="mm", expected="the same points", problem=f"other points and triangles ({a.n} instead of {b.n}): anything stored point by point has to be made again", layer="mesh")


def table(cl, title):
    """The findings as a page of text."""
    mark = {"ok": "yes", "warn": "**look**", "fail": "**no**"}
    out = [f"# {title}", "", f"{sum(r['level'] == 'ok' for r in cl.rows)} yes, {sum(r['level'] == 'warn' for r in cl.rows)} to look at, {sum(r['level'] == 'fail' for r in cl.rows)} no. Status: DRAFT.", "", "| Question | Answer | Where | Measured | Expected | Finding |", "|---|---|---|---|---|---|"]
    for r in cl.rows:
        v = "" if r["value"] is None else f"{r['value']:.4g} {r['unit']}"
        out.append(f"| {r['title']} | {mark[r['level']]} | {r['region']} | {v} | {r['expected'] or ''} | {'; '.join(q for q in (r['problem'], r['note']) if q)} |")
    return "\n".join(out) + "\n"


def shown_by_blender(folder):
    """Standing surfaces written by tools/record_animation_blender.py."""
    return {f.stem[5:]: np.load(f) for f in sorted(Path(folder).glob("rest_*.npy"))}
