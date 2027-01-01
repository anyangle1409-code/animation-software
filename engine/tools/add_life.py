#!/usr/bin/env python3
"""Add small signs of life to a finished exercise: blinking, breathing, a hint of head movement, the lift of a supported chest, the swing of tied-back hair.

    python3 tools/add_life.py CASE_play.json PERSON_life.json OUT_FOLDER TAG [--shapes FIRST_shapes.npz]

The exercise stays as it was solved. Everything new is written beside the old files, never over them: a copy of the model package whose eyes have
real upper lids, the playable form with the additional named shapes, the movement with the unrest of the head, and a play case that joins them.

PERSON_life.json (format hgpt.life/1) belongs to one person and is private model data: where the lid lines run, where the chest lifts and the
ribs widen. The time courses come from the movement itself (elevation of the upper arms), so the same file serves every exercise of that person.
The shapes themselves are made once, with the first exercise (TAG_shapes.npz). Every further exercise of this person is given that file and only gets
time courses of its own: the person stays the same in all of them (docs/SHARED_MODEL.md).
Before anything is written the tool proves that, with the lids open and nothing added, the surface is the old one.
"""
import json
import shutil
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hgpt_engine import eyelids, life                                  # noqa: E402
from hgpt_engine.case import Case                                      # noqa: E402
from hgpt_engine.deform import skin_matrices                           # noqa: E402
from hgpt_engine.life_checks import check_life                         # noqa: E402
from hgpt_engine.rotations import axis_angle, from_quat_wxyz, to_quat_wxyz      # noqa: E402
from hgpt_engine.skeleton_checks import motion_bases                   # noqa: E402

AXES = {"yaw": (0, 0, 1), "pitch": (1, 0, 0), "roll": (0, 1, 0)}
HAIR_M = 0.010                                                                  # the shapes of the hair hold this swing of its free end; the time course says how much of it


def arm_elevation(st, trunk="spine_03", poses=None):
    """(frames, 2) degrees between each upper arm and the downward direction of the trunk, right and left. ``poses``: other poses than those of the exercise."""
    poses = [st.pose(f) for f in range(st.n)] if poses is None else poses
    out = np.zeros((len(poses), 2))
    down0 = np.array([0.0, 0.0, -1.0])
    R0 = st.pkg.bones[trunk].rest[:3, :3]
    for f, P in enumerate(poses):
        down = P[trunk][:3, :3] @ R0.T @ down0
        for k, s in enumerate("RL"):
            a = np.asarray(st.sk.landmark_world(P, f"EJC_{s}")) - np.asarray(st.sk.landmark_world(P, f"GH_{s}"))
            out[f, k] = np.degrees(np.arccos(np.clip(a @ down / np.linalg.norm(a), -1, 1)))
    return out


def trunk_axis(X, heights, half=0.03):
    """[[height, depth]] middle between front and back of the trunk near the middle plane."""
    out = []
    for z in heights:
        q = (np.abs(X[:, 0]) < half) & (np.abs(X[:, 2] - z) < 0.01)
        if q.sum() > 8:
            out.append([float(z), float((X[q, 1].min() + X[q, 1].max()) / 2)])
    return out


def finer_package(src: Path, out: Path, net, mesh=0, points=None, note="upper lids cut free along the painted line; same surface, colours and weights"):
    """The package ``src`` with the body (mesh ``mesh``) in the finer net: same surface, colours, light and weights; only the split triangles are new.
    ``points``: other places for the points of the finer net (hgpt_engine/rounding.py); the light there is worked out anew."""
    from scipy.sparse import csr_matrix
    p, j = dict(np.load(src / "package.npz")), json.loads((src / "package.json").read_text())
    k = lambda q: f"m{mesh}_{q}"
    if (p[k("poly_total")] != 3).any() or any(q.startswith(k("k")) for q in p):
        raise ValueError("the body must consist of triangles and carry no shape keys of its own")
    M, n0 = net.mixture(), len(p[k("co")])
    L0 = p[k("poly_start")][:, None] + np.arange(3)                    # corners of the old triangles in file order
    if not (p[k("loop_v")][L0] == net.T0).all():
        raise ValueError("the triangles of the package are in another order")
    mix = lambda a: net.corners(a[L0]).reshape(-1, a.shape[1])
    whole = net.whole()
    for q in ("uv", "corner_normals"):
        if k(q) in p:
            a = mix(p[k(q)])
            if q == "corner_normals":
                a /= np.maximum(np.linalg.norm(a, axis=1), 1e-30)[:, None]
            a = a.astype(p[k(q)].dtype).reshape(-1, 3, a.shape[1])
            a[whole] = p[k(q)][L0][net.up[whole]]                      # untouched corners stay bit for bit
            p[k(q)] = a.reshape(-1, a.shape[2])
    W = csr_matrix((p[k("w_val")], p[k("w_group")].astype(int), p[k("w_start")]), (n0, len(j["meshes"][mesh]["vertex_groups"])))
    W = (M @ W).tocsr()
    W.sort_indices()
    co = np.asarray(M @ p[k("co")])
    co[:n0] = p[k("co")]
    T = net.T
    if points is not None:
        old = co.copy()
        co = np.asarray(points, co.dtype)
        if k("corner_normals") in p:
            moved = np.zeros(len(co), bool)
            moved[n0:] = True
            moved |= np.abs(co - old).max(1) > 0
            c = moved[T.ravel()]
            p[k("corner_normals")][c] = eyelids.point_normals(co, T)[T.ravel()[c]]
    for q in ("poly_mat", "poly_smooth"):
        p[k(q)] = p[k(q)][net.up]
    p.update({k("co"): co, k("loop_v"): T.ravel().astype(np.int32), k("poly_start"): (3 * np.arange(len(T))).astype(np.int32), k("poly_total"): np.full(len(T), 3, np.int32),
              k("w_start"): W.indptr.astype(np.int32), k("w_group"): W.indices.astype(np.int16), k("w_val"): W.data})
    r = j["meshes"][mesh]
    r.update(vertices=len(co), polygons=len(T), smooth_polygons=int(p[k("poly_smooth")].sum()))
    j["history"] = j.get("history", []) + [{"tool": "add_life", "source_package": src.name, "status": "DRAFT, not approved",
                                            "what": note, "points": [n0, len(co)]}]
    out.mkdir(parents=True)
    for f in src.iterdir():
        if f.name not in ("package.npz", "package.json") and f.is_file():
            shutil.copy(f, out / f.name)
    np.savez_compressed(out / "package.npz", **p)
    (out / "package.json").write_text(json.dumps(j))


def finer_form(r, net):
    """The playable body in the finer net: every new point takes the mixture of its neighbours, in place, bones, light and shapes alike."""
    M, n0, n = net.mixture(), len(r.base), len(net.X)
    bones, weights = np.zeros((n - n0, 4), r.bones.dtype), np.zeros((n - n0, 4), r.weights.dtype)
    for i in range(n0, n):
        q = {}
        for v, share in net.mix[i].items():
            for b, w in zip(r.bones[v].tolist(), r.weights[v].tolist()):
                q[b] = q.get(b, 0.0) + share * w
        q = sorted(((w, b) for b, w in q.items() if w > 0), reverse=True)[:4]
        total = sum(w for w, _ in q)
        for k, (w, b) in enumerate(q):
            bones[i - n0, k], weights[i - n0, k] = b, w / total
    for points, which in (("vertices", "shapes"), ("normal_vertices", "turns")):
        have, S = getattr(r, points), getattr(r, which)
        if not len(have):
            continue
        rows = M[n0:][:, have]                                          # shares of the points that have shapes
        hit = np.where(rows.getnnz(1) > 0)[0]
        more = np.stack([np.asarray(rows[hit] @ S[k]) for k in range(len(S))]) if len(hit) else np.zeros((len(S), 0, 3))
        setattr(r, points, np.r_[have, n0 + hit]), setattr(r, which, np.concatenate([S, more], 1))
    N = np.asarray(M @ r.n0)
    N[:n0] = r.n0
    N[n0:] /= np.linalg.norm(N[n0:], axis=1)[:, None]
    base = np.asarray(M @ r.base)
    base[:n0] = r.base
    r.base, r.n0, r.tris, r.bones, r.weights = base, N, net.T.copy(), np.vstack([r.bones, bones]), np.vstack([r.weights, weights])
    return r


def head_unrest(motion, pkg, spec):
    """The movement with a very small turn of the neck and head bones on top (degrees, whole rounds per clip)."""
    fr = motion["frames"]
    n, fps = len(fr), motion.get("fps", 20)
    turns = {a: life.sway(n, fps, spec.get(a, [])) for a in AXES}
    most = 0.0
    for f in range(n):
        for b, share in spec["bones"].items():
            Q = np.eye(3)
            for a, v in AXES.items():
                Q = Q @ axis_angle(v, share * turns[a][f])[:3, :3]
            R0 = pkg.bones[b].rest[:3, :3]
            old = from_quat_wxyz(fr[f]["rot"][b])[:3, :3] if b in fr[f]["rot"] else np.eye(3)
            fr[f]["rot"][b] = [float(q) for q in to_quat_wxyz(old @ R0.T @ Q @ R0)]
            fr[f]["loc"].setdefault(b, [0.0, 0.0, 0.0])
        most = max(most, np.sqrt(sum(turns[a][f] ** 2 for a in AXES)))
    motion.setdefault("notes", []).append("very small unrest of the head added afterwards; a design choice, not measured")
    return motion, float(most)


def hangs_below(X, T, height):
    """Points of the loose parts of a mesh that reach below ``height``: the tail, not the hair that lies on the head."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    _, g = np.unique(np.round(X, 7), axis=0, return_inverse=True)
    g = g.ravel()
    e = g[np.concatenate([T[:, [0, 1]], T[:, [1, 2]]])]
    part = connected_components(coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), (g.max() + 1,) * 2), directed=False)[1][g]
    low = np.full(part.max() + 1, np.inf)
    np.minimum.at(low, part, X[:, 2])
    return (low < height)[part]


def write_shapes(path, shapes, person):
    """The signs of life of a person: {(surface, name): (shift, turn)} in full length, only the points that move."""
    out = {"names": np.array(json.dumps({"format": "hgpt.life_shapes/1", "person": person, "status": "DRAFT, not approved", "shapes": [list(k) for k in shapes]}))}
    for i, (D, turn) in enumerate(shapes.values()):
        D, turn = np.asarray(D, float), np.asarray(turn, float)
        for q, v in (("shift", D), ("turn", turn)):
            at = np.flatnonzero(v.any(1))
            out.update({f"{q}{i}_at": at, f"{q}{i}": v[at], f"{q}{i}_n": np.array(len(v))})
    np.savez_compressed(path, **out)


def read_shapes(path):
    z = np.load(path)
    head = json.loads(str(z["names"]))
    if head.get("format") != "hgpt.life_shapes/1":
        raise ValueError("this is not a file with the signs of life of a person")
    out = {}
    for i, k in enumerate(head["shapes"]):
        out[tuple(k)] = tuple(np.zeros((int(z[f"{q}{i}_n"]), 3)) for q in ("shift", "turn"))
        for q, v in zip(("shift", "turn"), out[tuple(k)]):
            v[z[f"{q}{i}_at"]] = z[f"{q}{i}"]
    return out


def main(case, person, folder, tag, shapes=None):
    case, folder = Path(case), Path(folder)
    spec, d = json.loads(case.read_text()), json.loads(Path(person).read_text())
    if d.get("format") != "hgpt.life/1":
        raise ValueError("the file of the person must have the format hgpt.life/1")
    at = lambda p: Path(p) if Path(p).is_absolute() else case.parent / p
    out = {q: folder / f"{tag}_{q}" for q in ("package", "run.npz", "motion.json", "play.json", "life.json", *(() if shapes else ("shapes.npz",)))}
    own, kept = read_shapes(shapes) if shapes else None, {}
    if any(p.exists() for p in out.values()):
        raise ValueError("one of the files exists already; nothing is overwritten")
    folder.mkdir(parents=True, exist_ok=True)
    c = Case.load(case)
    st = c.stage
    if st.runtime is None:
        raise ValueError("build the playable form first (tools/build_runtime.py)")
    fps, n, body = 20.0, st.n, st.body
    e = arm_elevation(st)
    told = {"case": tag, "status": "DRAFT, not approved", "arm_elevation_deg": [float(e.min()), float(e.max())]}
    X, T = np.asarray(st.rest(body), float), np.asarray(body.tris)
    r = st.runtime.meshes[body.name]
    probe = [0, n // 8, n // 4, n // 2 - 7]
    before = {f: r.positions(f, skin_matrices(st.pkg, st.pose(f))) for f in probe}
    new_shapes = {m: [] for m in st.runtime.meshes}

    def add(m, name, course, make):
        """One sign of life of the surface ``m``. Its shape is made once for the person (``make``: shift, turn); the time course belongs to the exercise."""
        if own is not None and (m, name) not in own:
            raise ValueError(f"the file with the person's shapes has no {name} for {m}")
        D, turn = own[m, name] if own is not None else make()
        if len(D) != len(rest[m]):
            raise ValueError(f"{name} of {m} was made for {len(D)} points, the surface has {len(rest[m])}")
        kept[m, name] = D, turn
        new_shapes[m].append((name, D, turn, course))

    # ------------------------------------------------------------------ lids
    if d.get("lids"):
        net, L = eyelids.make(X, T, d["lids"]["eyes"], **d["lids"].get("look", {}))
        old_corner = X[T][net.up]
        off = np.abs(np.einsum("kij,kjl->kil", net.C, old_corner) - net.X[net.T]).max()
        if off > 1e-9:
            raise ValueError(f"the finer net leaves the old surface by {off * 1000:.6f} mm")
        finer_form(r, net)
        closure = life.blink(n, fps, d["blinks_s"])
        w = eyelids.weights(closure)
        r.report = {**(r.report or {}), "lids": [{"edge": np.asarray(g).tolist(), "left_behind": np.asarray(h).tolist(), "lid": np.asarray(k).tolist(), "lower": q["lower"]}
                                                 for g, h, k, q in zip(L["edges"], L["left_behind"], L["lid"], d["lids"]["eyes"])]}
        told["lids"] = {"points_added": len(net.X) - net.n_old, "finer_net_off_old_surface_mm": float(off * 1000), "eyes": L["report"], "blinks_s": d["blinks_s"]}
        rest = {body.name: net.X}
        tris = {body.name: net.T}
        for k, q in enumerate(("half", "closed")):
            add(body.name, f"life_lid_{q}", w[:, k], lambda q=q: (L[q], L[f"{q}_turn"]))
    else:
        rest, tris = {body.name: X}, {body.name: T}
    for m in st.runtime.meshes:
        if m != body.name:
            q = st.pkg.mesh(m)
            rest[m], tris[m] = np.asarray(st.rest(q), float), np.asarray(q.tris)

    def worn(m, D, f):
        """Shift and turn of the normals of a garment for the shift ``D`` of the standing skin, taken over from the skin under it in frame ``f``."""
        M, g = skin_matrices(st.pkg, st.pose(f)), st.runtime.meshes[m]
        X, P = r.positions(f, M), g.positions(f, M)
        R = g.matrices(M)[:, :, :3]
        S = life.on_cloth(P, tris[m], X, np.einsum("vij,vj->vi", r.matrices(M)[:, :, :3], D))
        return np.linalg.solve(R, S[:, :, None])[:, :, 0], np.linalg.solve(R, life.turned(P, tris[m], S)[:, :, None])[:, :, 0]

    # ------------------------------------------------------------------ chest, one shape for each side so that one-armed exercises work too
    if d.get("chest_lift"):
        q = d["chest_lift"]
        hs = np.array(q["height"])[:, 0]
        axis = trunk_axis(X, np.linspace(hs.min(), hs.max(), 15))
        P = rest[body.name]
        depth = eyelids.smooth01((life.nodes(P[:, 2], axis) - P[:, 1] - q["depth"][0]) / (q["depth"][1] - q["depth"][0]))
        k = life.nodes(P[:, 2], q["height"]) * life.nodes(np.abs(P[:, 0]), q["width"]["skin"]) * depth
        S = q["amount_m"] * k[:, None] * np.array([0.0, -q.get("front", 0.12), 1.0])
        pos = float(np.asarray(st.sk.landmark_world(st.sk.fk({}), "GH_L"))[0]) > 0
        left = eyelids.smooth01(((P[:, 0] if pos else -P[:, 0]) / 0.03 + 1) / 2)
        hangs = arm_elevation(st, poses=[st.sk.fk({})])[0]
        told["chest_lift"] = {"largest_mm": 0.0, "arm_elevation_standing_deg": hangs.tolist()}
        for side, share, a in (("R", 1 - left, 0), ("L", left, 1)):
            v = np.clip(life.chest_lift(e[:, a], fps, **{"standing_deg": float(hangs[a]), **q.get("course", {})}), 0, None)
            D = S * share[:, None]
            add(body.name, f"life_chest_lift_{side}", v, lambda D=D: (D, life.turned(P, tris[body.name], D)))
            for m in q.get("meshes", []):
                add(m, f"life_chest_lift_{side}", v, lambda m=m, D=D, f=int(v.argmax()): worn(m, D, f))
            told["chest_lift"][f"share_least_most_{side}"] = [float(v.min()), float(v.max())]
            told["chest_lift"]["largest_mm"] = max(told["chest_lift"]["largest_mm"], float(np.linalg.norm(S, axis=1).max() * 1000 * v.max()))
    if d.get("breath"):
        q = d["breath"]
        hs = np.array(q["height"])[:, 0]
        axis = trunk_axis(X, np.linspace(hs.min(), hs.max(), 15))
        p = e.mean(1)
        if np.ptp(p) < 5.0:                                             # nothing is lifted: no rhythm to follow
            v = life.calm_breath(n, fps, **q.get("calm", {}))
        else:
            v = life.breath((p - p.min()) / np.ptp(p), fps, **q.get("course", {}))
        S = life.breath_shape(rest[body.name], q["height"], axis, q["amount_m"], **{k: q[k] for k in ("sides", "back", "up", "rise", "half_width") if k in q})
        add(body.name, "life_breath", v, lambda: (S, life.turned(rest[body.name], tris[body.name], S)))
        for m in q.get("meshes", []):
            add(m, "life_breath", v, lambda m=m: worn(m, S, int(v.argmax())))
        told["breath"] = {m: {"largest_mm": float(np.linalg.norm(kept[m, "life_breath"][0], axis=1).max() * 1000)} for m in (body.name, *q.get("meshes", []))}

    # ------------------------------------------------------------------ head, and the hair that hangs from it
    motion = json.loads(at(spec["motion"]).read_text())
    if d.get("head"):
        motion, told["head_unrest_most_deg"] = head_unrest(motion, st.pkg, d["head"])
    if d.get("hair"):
        q = d["hair"]
        m, bone = q["mesh"], q.get("bone", "head")
        P, top = rest[m], np.asarray(q["top"], float)
        loose = hangs_below(P, tris[m], q["below"])
        end = P[loose][P[loose][:, 2].argmin()]
        k = life.rope((top[2] - P[:, 2]) / (top[2] - end[2])) * loose
        M = np.stack([np.asarray(st.ev.pose(b)[bone]) for b in motion_bases(motion)]) @ np.linalg.inv(st.pkg.bones[bone].rest)
        swing = life.hang(np.einsum("nij,j->ni", M[:, :3, :3], top) + M[:, :3, 3], M[:, :3, :3], [0, 0, end[2] - top[2]], fps, **q.get("course", {}))
        for name, axis in (("life_hair_side", 0), ("life_hair_fore", 1)):
            D = HAIR_M * k[:, None] * np.eye(3)[axis]
            add(m, name, swing[:, axis] / HAIR_M, lambda D=D: (D, life.turned(P, tris[m], D)))
        told["hair"] = {"points": int(loose.sum()), "length_mm": float((top[2] - end[2]) * 1000), "free_end_side_mm": [float(swing[:, 0].min() * 1000), float(swing[:, 0].max() * 1000)],
                        "free_end_fore_mm": [float(swing[:, 1].min() * 1000), float(swing[:, 1].max() * 1000)]}

    for m, q in new_shapes.items():
        if q:
            k = st.runtime.meshes[m].curve.shape[1]
            life.add_shapes(st.runtime.meshes[m], q)
            told.setdefault("shapes", {})[m] = [k, st.runtime.meshes[m].curve.shape[1]]
    # ------------------------------------------------------------------ proof: without the new shapes the surface is the old one
    worst = 0.0
    K = told.get("shapes", {}).get(body.name, [r.curve.shape[1]] * 2)[0]
    keep = r.curve.copy()
    r.curve = keep.copy()
    r.curve[:, K:] = 0
    for f in probe:
        now = r.positions(f, skin_matrices(st.pkg, st.pose(f)))
        worst = max(worst, float(np.abs(now[:len(before[f])] - before[f]).max()))
        if d.get("lids"):                                               # the new points: between their old neighbours
            away = np.linalg.norm(now[net.n_old:] - (net.mixture() @ before[f])[net.n_old:], axis=1).max() * 1000
            told["new_points_off_old_surface_mm"] = max(told.get("new_points_off_old_surface_mm", 0.0), float(away))
    r.curve = keep
    told["surface_without_life_off_old_mm"] = worst * 1000
    if worst > 1e-7:
        raise ValueError(f"without the signs of life the surface differs by {worst * 1000:.6f} mm")
    if d.get("lids"):
        finer_package(at(spec["package"]), out["package"], net)
    st.runtime.save(out["run.npz"])
    if own is None:
        write_shapes(out["shapes.npz"], kept, d.get("person", ""))
    out["motion.json"].write_text(json.dumps(motion))
    spec.update(motion=str(out["motion.json"].resolve()), runtime=str(out["run.npz"].resolve()), label=spec["label"] + ", with signs of life")
    if d.get("lids"):
        spec["package"] = str(out["package"].resolve())
    out["play.json"].write_text(json.dumps(spec, indent=1))
    told["checks"] = [{q: row[q] for q in ("id", "level", "frame", "value", "unit")} for row in check_life(Case.load(out["play.json"]).stage, fps=fps)[0].rows]      # on the files as written
    out["life.json"].write_text(json.dumps(told, indent=1))
    print(json.dumps(told, indent=1))
    print("written", out["play.json"])


if __name__ == "__main__":
    if len(sys.argv) not in (5, 7) or len(sys.argv) == 7 and sys.argv[5] != "--shapes":
        sys.exit(__doc__)
    main(*sys.argv[1:5], *sys.argv[6:])
