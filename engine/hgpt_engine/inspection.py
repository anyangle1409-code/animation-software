"""What a person needs to look *into* an exported exercise: joints, landmarks, axes, rib cage, muscles, regions, contacts and the checks.

The viewer shows a GLB file on its own. This private companion file adds everything that is not part of a model file. Points that belong to
a bone are stored in the axes of that bone, so the viewer places them with the bones it really plays; points in the room use the
axes of the file (+Y up, facing +Z). Nothing in here changes the animation.
"""
from __future__ import annotations

import base64

import numpy as np

from .adapter import thorax_of
from .equipment_checks import equipment_pose
from .gltf import C
from .isb import Frames, isb_basis
from .layers import distinct_frames
from .muscle_layer import MuscleLayer
from .regions import NAMES

FORMAT = "hgpt.inspection/1"
WHERE = {"R": "right", "L": "left", "": ""}
LANDMARKS = {
    "IJ": "notch above the breastbone", "PX": "lower end of the breastbone", "C7": "base of the neck", "T8": "middle of the back", "SC": "inner end of the collarbone", "AC": "joint between collarbone and shoulder blade",
    "AA": "back corner of the shoulder tip", "TS": "inner end of the blade's ridge", "AI": "lower tip of the shoulder blade", "SA": "upper corner of the shoulder blade", "GC": "centre of the shoulder socket", "CP": "coracoid (front hook of the blade)",
    "MB1": "inner edge of the blade, upper", "MB2": "inner edge of the blade, lower", "LB1": "outer edge of the blade, upper", "LB2": "outer edge of the blade, lower", "GH": "centre of the shoulder ball",
    "EL": "outer elbow knob", "EM": "inner elbow knob", "EJC": "centre of the elbow", "RS": "wrist, thumb side", "US": "wrist, little-finger side", "WJC": "centre of the wrist", "HJC": "centre of the hip",
}
OUTLINES = {
    "blade": ("shoulder blade", [["AC", "AA", "TS", "SA"], ["TS", "MB1", "MB2", "AI", "LB2", "LB1", "GC"], ["GC", "CP"], ["AA", "GC"]]),
    "collarbone": ("collarbone", [["SC", "ACC"]]), "upper_arm": ("upper-arm bone", [["GH", "EJC"], ["EL", "EM"]]), "forearm": ("forearm bones", [["EJCF", "WJCF"]]), "wrist": ("wrist", [["RS", "US"]]),
}
PHASES = {"rack_hold": "at the shoulders", "press": "pressing up", "lockout": "at the top", "lower": "lowering"}
AXES = (("thorax", "chest", None, ("forward", "up", "right")), ("clavicle", "collarbone", "clavicle", ("forward", "up", "along the bone")), ("scapula", "shoulder blade", "scapula", ("forward", "up", "along the ridge")),
        ("humerus", "upper arm", "upperarm", ("forward", "along the bone", "elbow hinge side")), ("forearm", "forearm", "forearm", ("forward", "along the bone", "thumb side")))


def pack(a, dtype):
    return base64.b64encode(np.ascontiguousarray(np.asarray(a, dtype)).tobytes()).decode()


def _r(p, n=6):
    return [round(float(x), n) for x in p]


class _Local:
    """Points and directions of the standing model in the axes of their bone."""

    def __init__(self, sk):
        self.sk, self.rest = sk, sk.fk({})

    def point(self, bone, X):
        T = np.linalg.inv(self.rest[bone])
        return _r(T[:3, :3] @ X + T[:3, 3])

    def direction(self, bone, d):
        return _r(self.rest[bone][:3, :3].T @ d)


def skeleton(sk, chain=None):
    """Landmarks, bone outlines and joint axes, all tied to bones."""
    loc, have = _Local(sk), set(sk.landmarks)
    at = lambda n: {"bone": sk.landmarks[n].bone, "at": _r(sk.landmarks[n].local)}
    marks = [{"id": n, "plain": LANDMARKS[n.rsplit("_", 1)[0] if n[-2:] in ("_R", "_L") else n], "side": WHERE[n[-1] if n[-2:] in ("_R", "_L") else ""], **at(n)}
             for n in sk.landmarks if (n.rsplit("_", 1)[0] if n[-2:] in ("_R", "_L") else n) in LANDMARKS]
    lines = [{"id": "spine", "plain": "breastbone and spine", "side": "", "lines": [[at("IJ"), at("PX")], [at("C7"), at("T8")]]}]
    for s in "RL":
        for k, (plain, L) in OUTLINES.items():
            q = [[at(f"{n}_{s}") for n in row if f"{n}_{s}" in have] for row in L]
            lines.append({"id": f"{k}_{s}", "plain": plain, "side": WHERE[s], "lines": [r for r in q if len(r) > 1]})
    axes = []
    for s in "RL":
        F, M = Frames(sk, loc.rest, s), isb_basis(sk, s)
        for k, plain, bone, names in AXES:
            if bone is None and s == "L":
                continue
            b = sk.landmarks["IJ"].bone if bone is None else sk.side_bone(bone, s)
            o = sk.landmark_world(loc.rest, {"thorax": "IJ", "clavicle": f"SC_{s}", "scapula": f"AC_{s}", "humerus": f"GH_{s}", "forearm": f"EJCF_{s}"}[k])
            R = M.T @ getattr(F, k)
            axes.append({"id": f"{k}_{s}", "plain": plain, "side": WHERE[s] if bone else "", "bone": b, "at": loc.point(b, o), "dirs": [loc.direction(b, R[:, i]) for i in range(3)], "names": list(names)})
        if chain is not None:
            d = chain.side[s]
            for k, plain, bone, o, v in (("hinge", "elbow hinge", "upperarm", f"EJC_{s}", d["h"]), ("turn", "forearm turning line", "forearm", f"EJCF_{s}", d["f"])):
                b = sk.side_bone(bone, s)
                axes.append({"id": f"{k}_{s}", "plain": plain, "side": WHERE[s], "bone": b, "at": loc.point(b, sk.landmark_world(loc.rest, o)), "line": loc.direction(b, M.T @ v)})
    return {"landmarks": marks, "outlines": lines, "axes": axes}


def rib_cage(thorax, nz=11, na=40):
    V, _ = thorax.mesh(nz, na)
    V = V.reshape(nz, na, 3)
    Ti = thorax.rest_inv
    L = V @ Ti[:3, :3].T + Ti[:3, 3]
    return {"bone": thorax.bone, "plain": "modelled rib cage (a calculated surface, not a scan)", "rings": [[_r(p, 4) for p in ring] for ring in L]}


def muscles(sk, thorax, poses, fibres=3, points=9, spec=None):
    """Muscle paths in every distinct pose, in file axes, tenths of a millimetre."""
    items, data, rel = [], [], []
    layers = {s: MuscleLayer(sk, thorax, s, spec) for s in "RL"}
    for s, m in layers.items():
        for q in m.m:
            n = len(m.rest_paths[q["name"]])
            items.append({"id": f"{q['name']}_{s}", "plain": q["plain"], "side": WHERE[s], "fibres": min(fibres, n), "points": points})
    for P in poses:
        row, r = [], []
        for s, m in layers.items():
            st = m.state(P)
            for q in m.m:
                X = st[q["name"]]["path"]
                f = np.unique(np.linspace(0, len(X) - 1, min(fibres, len(X))).round().astype(int))
                k = np.linspace(0, X.shape[1] - 1, points).round().astype(int)
                row.append((X[f][:, k] @ C.T).reshape(-1, 3))
                r.append(round(float(np.mean(st[q["name"]]["relative"])), 3))
        data.append(np.vstack(row))
        rel.append(r)
    return {"unit": 1e-4, "items": items, "count": len(data[0]), "relative_length": rel, "data": pack(np.round(np.stack(data) * 1e4), np.int16),
            "note": "length of the path compared with standing; this is geometry, not how hard the muscle works"}


def regions(stage):
    """One label per source vertex of the body."""
    R = stage.regions()
    pairs = sorted({(int(a), str(b)) for a, b in zip(R.label, R.side)})
    look = {p: i for i, p in enumerate(pairs)}
    return {"mesh": stage.body.name, "names": [{"id": R.keys[a], "plain": NAMES[R.keys[a]], "side": WHERE.get(b, "")} for a, b in pairs],
            "label": pack([look[int(a), str(b)] for a, b in zip(R.label, R.side)], np.uint8)}


def contacts(case, frames, limit=60):
    """Where the hands touch, and where anything goes too deep, in every distinct pose (exact distance to the dumbbell)."""
    from .deform import bone_share
    from .grip import DIGITS
    st, out = case.stage, []
    b = st.body
    hand = {s: bone_share(b, st.pkg, [n for n in st.pkg.order if n == st.sk.side_bone("hand", s) or any(n == st.sk.side_bone(f"{d}_0{j}", s) for d in DIGITS for j in (1, 2, 3)) or n.startswith("metacarpal") and n == st.sk.side_bone(n[:-2], s)]) > 0.5
            for s in case.solids}
    for f in frames:
        X, row = st.positions(f), []
        for s, solid in case.solids.items():
            c, R = equipment_pose(case.motion["equipment"][s], f)
            near = np.where(np.linalg.norm(X - c, axis=1) < 0.22)[0]
            d = solid.sdf((X[near] - c) @ R) * 1000
            for kind, m in (("touching the handle", hand[s][near] & (np.abs(d) <= 2)), ("pressed in 2 to 4 mm", hand[s][near] & (d < -2) & (d >= -4)), ("too deep", (d < -4) | (~hand[s][near] & (d < 0)))):
                i = near[m]
                i = i[np.linspace(0, len(i) - 1, min(limit, len(i))).round().astype(int)] if len(i) else i
                if len(i):
                    row.append({"kind": kind, "side": WHERE[s], "count": int(m.sum()), "vertices": [int(q) for q in i]})
        out.append(row)
    return out


def source_sample(stage, frames, solved=None, count=1000, seed=5):
    """Exact positions of some source vertices: as exported, and as solved before the shapes were made (when that case is given)."""
    n = stage.body.n
    moved = np.linalg.norm(stage.positions(frames[len(frames) // 2]) - stage.rest(), axis=1) > 1e-4
    rng = np.random.default_rng(seed)
    pool = np.unique(stage.body.tris[stage.visible_tris()])
    a, b = pool[moved[pool]], pool[~moved[pool]]
    i = np.sort(np.r_[rng.choice(a, min(len(a), int(count * 0.85)), False), rng.choice(b, min(len(b), count - int(count * 0.85)), False)])
    out = {"mesh": stage.body.name, "of": n, "vertices": [int(q) for q in i], "exported": pack(np.stack([stage.positions(f)[i] @ C.T for f in frames]), np.float32)}
    if solved is not None:
        out["solved"] = pack(np.stack([solved.positions(f)[i] @ C.T for f in frames]), np.float32)
    return out


SHOW = (("armpit", "armpit"), ("front armpit", "armpit"), ("hand", "hand"), ("dumbbell", "hand"), ("elbow", "elbow"), ("forearm", "elbow"), ("upper arm", "elbow"), ("shoulder blade", "back"), ("shoulder-blade", "back"), ("back-shoulder", "back"),
        ("back muscle", "back"), ("upper back", "back"), ("teres", "back"), ("lower back", "body"), ("back of the shoulder", "back"), ("shoulder", "shoulders"), ("chest", "shoulders"), ("neck", "shoulders"), ("rib", "armpit"))


def view_for(region, side):
    """Camera area and angle that show a finding best."""
    r, s = (region or "").lower(), {"right": "R", "left": "L"}.get(side, "")
    area = next((v for k, v in SHOW if k in r), "body")
    if area in ("armpit", "hand", "elbow"):
        area += s or "R"
    back = area == "back" or "back" in r
    return {"area": area, "angle": "front" if area.startswith("hand") else ("back34" if back else "front34") + (s or "R")}


PARTS = ("skeleton", "muscles", "skin", "armpit", "clothes", "equipment", "export", "viewer", "blender", "viewer_blender")      # every report a finding can come from
COMPARED = {"export": "exported file", "viewer": "viewer page", "blender": "copy in Blender", "viewer_blender": "viewer page against Blender"}
WORDS = (("bra", "sports bra"), ("short", "shorts"), ("shoe", "shoe"), ("trainer", "shoe"), ("ponytail", "ponytail"), ("hair", "hair"))
ROLES = {"garment": "clothing", "footwear": "shoe", "hair": "hair"}


def plain_names(case):
    """What a reader calls the parts of the model, instead of the names inside the model file."""
    out = {case.stage.body.name: "skin"}
    for m in case.others:
        w = next((b for a, b in WORDS if a in m.name.lower()), ROLES.get(m.role, m.name))
        x = float(m.co[:, 0].mean())                                                        # the model faces -Y, so its right side is -X
        out[m.name] = (("right " if x < 0 else "left ") if w == "shoe" else "") + w
    return dict(sorted(out.items(), key=lambda a: -len(a[0])))


def side_shown(r, rest=None):
    """The side a finding opens on: its own, or for a finding on both sides the one where most of its marked places are (the right side is -X)."""
    h = r.get("highlight") or {}
    x = [p[0] for p in h["points"]] if h.get("points") is not None else rest[np.asarray(h["vertices"], int), 0] if rest is not None and h.get("vertices") is not None else []
    return r["side"] if r["side"] in ("right", "left") or not len(x) else "right" if 2 * sum(v < 0 for v in x) >= len(x) else "left"


def rows_for_viewer(rows, names=None, rest=None):
    out = []
    for r in rows:
        h, q = r.get("highlight") or {}, {k: v for k, v in r.items() if k not in ("highlight", "source")}
        for k in ("title", "problem", "note", "region"):
            for a, b in (names or {}).items():
                if isinstance(q.get(k), str):
                    q[k] = q[k].replace(a, b)
        q["coverage"] = {"label": r["coverage"]["label"], "complete": r["coverage"]["complete"], "between": r["coverage"].get("subframes", 0)}
        q["view"] = view_for(r["region"], side_shown(r, rest))
        some = lambda k: h.get(k) is not None and len(h[k])
        if some("vertices"):
            q["vertices"] = [int(v) for v in h["vertices"]]
        if h.get("landmark"):
            q["landmark"] = h["landmark"]
        if some("points"):
            q["points"] = [_r(C @ np.asarray(p, float), 4) for p in h["points"][:40]]
        out.append(q)
    return out


def build(case, reports=(), solved=None, fps=20.0, spec=None, timeline=()):
    """The whole companion file as a dictionary. ``reports``: finished report dictionaries; ``solved``: the case before the played form."""
    from .arm import ArmChain
    from .girdle import GirdleSolver
    st = case.stage
    th = thorax_of(st.sk)
    reps, index = distinct_frames([np.concatenate([np.asarray(b[k])[:3].ravel() for k in sorted(b)]) for b in st.bases])
    poses = [st.pose(f) for f in reps]
    ph = []
    for p in timeline:
        name = p["phase"] if "phase" in p else p["name"]
        base, rep = name.rsplit("_", 1) if name[-1].isdigit() else (name, "")
        ph.append({"id": name, "plain": PHASES.get(base, base) + (f", repetition {rep}" if rep else ""), "from": int(p["from"]), "to": int(p["to"])})
    rows = rows_for_viewer([{**r, **({"where": COMPARED[q["part"]]} if q.get("part") in COMPARED else {})} for q in reports for r in q["rows"]], plain_names(case), case.stage.body.co)
    order = {"fail": 0, "warn": 1, "ok": 2}
    rows.sort(key=lambda r: order[r["level"]])
    count = {k: sum(r["level"] == k for r in rows) for k in order}
    return {"format": FORMAT, "title": case.label, "version": case.version, "status": "DRAFT", "approval": "Not approved. Only the owner can approve a model or an exercise.", "frames": st.n, "fps": fps,
            "pose_of_frame": [int(i) for i in index], "pose_frames": [int(f) for f in reps], "phases": ph, **skeleton(st.sk, ArmChain(st.sk, GirdleSolver(st.sk, th))), "ribs": rib_cage(th),
            "muscles": muscles(st.sk, th, poses, spec=spec), "regions": regions(st), "contacts": contacts(case, reps), "source": source_sample(st, reps, solved.stage if solved else None),
            "checks": rows, "summary": {**count, "checks": len(rows), "coverage": "COMPLETE" if all(r["coverage"]["complete"] for r in rows) else "INCOMPLETE"}}
