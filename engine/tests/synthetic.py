"""A synthetic 1.82 m skeleton with the canonical bone names (no private model data).

Used by the regression tests. Proportions are rounded adult-male values; the
layout mirrors the project convention (Blender, +Z up, anterior -Y). The
suffix on the anatomical right is configurable so the side-label audit can be
tested both ways.
"""
import numpy as np


def _bone_matrix(head, tail, z_hint):
    y = np.asarray(tail, float) - np.asarray(head, float)
    length = float(np.linalg.norm(y))
    y /= length
    x = np.cross(y, z_hint)
    if np.linalg.norm(x) < 1e-6:
        x = np.cross(y, [0, 0, 1.0]) if abs(y[2]) < 0.9 else np.cross(y, [1.0, 0, 0])
    x /= np.linalg.norm(x)
    z = np.cross(x, y)
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = x, y, z, head
    return M, length


def build(right_suffix="_l", arm_abduction_deg=25.0, carrying_deg=0.0, half_bone=False):
    left_suffix = "_r" if right_suffix == "_l" else "_l"
    fwd = np.array([0, -1.0, 0])
    bones = []

    def add(name, parent, head, tail, z_hint=(0, -1.0, 0), deform=True):
        M, L = _bone_matrix(head, tail, np.asarray(z_hint, float))
        bones.append({"name": name, "parent": parent, "deform": deform, "length": L, "matrix_local": M.tolist()})

    add("root", None, (0, 0, 0), (0, 0, 0.1), deform=False)
    add("pelvis", "root", (0, 0, 0.97), (0, 0, 1.05))
    add("spine_01", "pelvis", (0, 0, 1.05), (0, 0, 1.17))
    add("spine_02", "spine_01", (0, 0, 1.17), (0, 0, 1.30))
    add("spine_03", "spine_02", (0, 0, 1.30), (0, 0.02, 1.47))
    add("neck", "spine_03", (0, 0.02, 1.47), (0, 0.02, 1.58))
    add("head", "neck", (0, 0.02, 1.58), (0, 0.02, 1.80))
    a = np.radians(arm_abduction_deg)
    for side, suf in (("R", right_suffix), ("L", left_suffix)):
        s = -1.0 if side == "R" else 1.0          # anatomical right is -X (anterior -Y, up +Z)
        add("clavicle" + suf, "spine_03", (s * 0.02, 0.0, 1.47), (s * 0.19, 0.03, 1.49))
        add("scapula" + suf, "clavicle" + suf, (s * 0.17, 0.06, 1.42), (s * 0.13, 0.09, 1.33))
        gh = np.array([s * 0.215, 0.03, 1.44])
        d = np.array([s * np.sin(a), 0, -np.cos(a)])
        el = gh + d * 0.29
        c = a + np.radians(carrying_deg)                          # forearm turned outward by the carrying angle
        wr = el + np.array([s * np.sin(c), 0, -np.cos(c)]) * 0.26 + np.array([0, -0.02, 0])
        add("upperarm" + suf, "scapula" + suf, gh, el)
        add("forearm" + suf, "upperarm" + suf, el, wr)
        if half_bone:                                             # a second skin bone, as the real rigs have it
            add("forearm_tw0" + suf, "forearm" + suf, el + (wr - el) * 0.25, (el + wr) / 2)
        add("forearm_tw1" + suf, "forearm" + suf, (el + wr) / 2, wr)
        hand_end = wr + d * 0.09
        add("hand" + suf, "forearm" + suf, wr, hand_end)
        for k, (f, off) in enumerate((("index", -0.022), ("middle", -0.008), ("ring", 0.006), ("pinky", 0.02))):
            base = wr + np.array([0, off, 0]) + d * 0.01
            mcp = wr + np.array([0, off, 0]) + d * 0.085
            add(f"metacarpal_{f}" + suf, "hand" + suf, base, mcp)
            p = mcp
            for j, L in (("01", 0.045), ("02", 0.028), ("03", 0.022)):
                q = p + d * L
                add(f"{f}_{j}" + suf, (f"metacarpal_{f}" if j == "01" else f"{f}_{int(j) - 1:02d}") + suf, p, q,
                    z_hint=(0, 0, 1.0))
                p = q
        t0 = wr + np.array([0, -0.03, 0]) + d * 0.02
        t1 = t0 + np.array([0, -0.03, 0]) + d * 0.02
        t2 = t1 + np.array([0, -0.02, 0]) + d * 0.02
        add("thumb_01" + suf, "hand" + suf, t0, t1)
        add("thumb_02" + suf, "thumb_01" + suf, t1, t2)
        add("thumb_03" + suf, "thumb_02" + suf, t2, t2 + np.array([0, -0.015, 0]) + d * 0.015)
        add("scap_glide" + suf, "spine_03", (s * 0.07, 0.135, 1.43), (s * 0.05, 0.10, 1.43))
        hjc = np.array([s * 0.085, -0.01, 0.91])
        kn = np.array([s * 0.10, 0.0, 0.50])
        an = np.array([s * 0.11, 0.03, 0.09])
        add("thigh" + suf, "pelvis", hjc, kn)
        add("shin" + suf, "thigh" + suf, kn, an)
        add("foot" + suf, "shin" + suf, an, an + np.array([0, -0.13, -0.06]))
        add("toe" + suf, "foot" + suf, an + np.array([0, -0.13, -0.06]), an + np.array([0, -0.19, -0.065]))
    return {
        "name": f"synthetic_1.82_{right_suffix}_is_right",
        "conventions": {"forward": fwd.tolist(), "up": [0, 0, 1.0], "right_suffix": right_suffix, "left_suffix": left_suffix},
        "bones": bones,
        "meta": {"mesh_height_m": 1.82, "head_sphere": {"centre": [0, 0.0, 1.69], "radius": 0.10}},
    }


def calibrated(right_suffix="_l", arm_abduction_deg=20.0, carrying_deg=12.0, half_bone=False):
    """The synthetic skeleton with the v0.3 landmark set and a rib cage, consistent on both sides."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from hgpt_engine import adapter as ad, thorax as tx
    from hgpt_engine.rotations import compose, unit
    from hgpt_engine.skeleton import Skeleton
    sk = Skeleton.from_profile(build(right_suffix, arm_abduction_deg, carrying_deg, half_bone))
    fwd, up, right = sk.forward, sk.up, sk.anatomical_right
    lm = {"IJ": (0, -.03, 1.49), "PX": (0, -.115, 1.30), "C7": (0, .075, 1.55), "T8": (0, .125, 1.35)}
    for n, p in lm.items():
        sk.landmark_local_from_world(n, "spine_03", np.array(p, float), True, "synthetic")
    lm = {k: np.array(v, float) for k, v in lm.items()}
    for s in ("R", "L"):
        lat = right if s == "R" else -right
        B = lambda b: sk.side_bone(b, s)
        M = np.vstack([fwd, up, lat])
        R = M.T @ compose("yxz", [32.0, -3.0, -10.0])
        gh, el, wr = (sk.bones[B(b)].head for b in ("upperarm", "forearm", "hand"))
        T = {k: np.asarray(v, float) / 1000 for k, v in ad.SCAPULA_TEMPLATE.items()}
        o = gh - R @ T["GH"]
        P = {k: o + R @ v for k, v in T.items()}
        put = lambda n, b, p: sk.landmark_local_from_world(f"{n}_{s}", b, np.asarray(p, float), True, "synthetic")
        for k, p in P.items():
            if k not in ("GH", "AC"):
                put(k, B("scapula"), p)
        sc = lm["IJ"] + lat * .025 + fwd * -.008
        for n, b, p in (("AC", "scapula", P["AC"]), ("ACC", "clavicle", P["AC"]), ("SC", "clavicle", sc), ("SCT", None, sc),
                        ("CLAVSUP", "clavicle", (sc + P["AC"]) / 2 + up * .02), ("GH", "upperarm", gh), ("GHS", "scapula", gh)):
            put(n, "spine_03" if b is None else B(b), p)
        u = unit(el - gh)
        h, _ = ad.oblique_hinge(u, unit(wr - el), unit(lat - (lat @ u) * u))
        for n, b, p in (("EL", "upperarm", el + h * .03), ("EM", "upperarm", el - h * .03), ("EJC", "upperarm", el), ("EJCF", "forearm", el),
                        ("WJC", "hand", wr), ("WJCF", "forearm", wr), ("HJC", "thigh", None), ("TOE", None, None)):
            if p is not None:
                put(n, B(b), p)
        # palm faces the thigh: thumb side forward, as in relaxed standing
        put("RS", B("hand"), wr + fwd * .026)
        put("US", B("hand"), wr - fwd * .026)
    skin = lambda z: (-.13, .15, lambda cy, th: np.full(len(th), .20))
    sk.meta["thorax"] = tx.calibrate(skin, lm, 1.82, "male", fwd)
    sk.meta["sex"] = "male"
    return sk


# ------------------------------------------------------------------ simple surfaces
def tube(rings=24, seg=20, radius=0.05, length=0.5):
    """A closed tube along +Z (positions, outward triangles)."""
    a = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    z = np.linspace(0, length, rings)
    co = np.array([[radius * np.cos(t), radius * np.sin(t), h] for h in z for t in a] + [[0, 0, 0], [0, 0, length]])
    tris = []
    for r in range(rings - 1):
        for s in range(seg):
            p, q = r * seg + s, r * seg + (s + 1) % seg
            tris += [[p, q, q + seg], [p, q + seg, p + seg]]
    lo, hi = rings * seg, rings * seg + 1
    for s in range(seg):
        tris += [[lo, (s + 1) % seg, s], [hi, (rings - 1) * seg + s, (rings - 1) * seg + (s + 1) % seg]]
    return co, np.array(tris)


def edges_of(tris):
    e = np.sort(np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1)
    return np.unique(e, axis=0)


# ------------------------------------------------------------------ a small model package
def write_package(path, driver=True, static=0.004, helper=True, sleeve=True):
    """A tube along +X (trunk bone, then an arm bone that starts in its middle) as a model package on disk.

    Keys: ``shape`` (static, no driver, moves the tip outwards) and ``bulge`` (driven by the arm's turn). ``helper_l`` is a rig bone the
    model's own driver turns with the arm. ``sleeve`` adds a wider open tube as a garment. Returns the path.
    """
    import json
    from pathlib import Path
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    M = lambda x, y=0.0, z=0.0: [[0, 1, 0, x], [-1, 0, 0, y], [0, 0, 1, z], [0, 0, 0, 1]]             # bone +Y = armature... +X is the bone's X; kept simple
    bone = lambda n, p, x, L=0.25: {"name": n, "parent": p, "deform": True, "length": L, "matrix_local": M(x), "inherit_rotation": True, "inherit_scale": "FULL",
                                    "use_local_location": True, "use_connect": False, "rotation_mode": "XYZ", "constraints": []}
    bones = [bone("trunk", None, 0.0), bone("arm", "trunk", 0.25), bone("ref", "trunk", 0.25)] + ([bone("helper", "trunk", 0.25)] if helper else [])
    diff = {"name": "e", "type": "ROTATION_DIFF", "targets": [{"object": "R", "bone": b, "transform_type": "LOC_X", "transform_space": "WORLD_SPACE", "rotation_mode": "AUTO", "data_path": ""} for b in ("arm", "ref")]}
    drv = lambda path_, i, ex: {"data_path": path_, "array_index": i, "type": "SCRIPTED", "expression": ex, "variables": [diff], "keyframes": [], "modifiers": []}
    arrays, meshes = {}, []

    def add(i, name, role, co, tris, w, keys=(), drivers=()):
        p = f"m{i}_"
        groups = ["trunk", "arm"] + (["helper"] if helper else [])
        W = np.column_stack([w, np.zeros(len(co))]) if helper else w
        r, g = np.nonzero(W > 0)
        arrays.update({p + "co": co.astype(np.float64), p + "loop_v": tris.ravel(), p + "poly_start": np.arange(len(tris)) * 3, p + "poly_total": np.full(len(tris), 3), p + "poly_smooth": np.zeros(len(tris), bool),
                       p + "poly_mat": np.zeros(len(tris), int), p + "w_start": np.concatenate([[0], np.cumsum(np.bincount(r, minlength=len(co)))]), p + "w_group": g, p + "w_val": W[r, g]})
        blocks = [{"name": "Basis", "value": 1.0, "mute": False, "min": 0.0, "max": 1.0, "vertex_group": ""}]
        for j, (n, v, idx, d) in enumerate(keys, 1):
            blocks.append({"name": n, "value": v, "mute": False, "min": 0.0, "max": 1.0, "vertex_group": ""})
            arrays[f"{p}k{j}_i"], arrays[f"{p}k{j}_d"] = idx, d
        meshes.append({"index": i, "name": name, "role": role, "vertices": len(co), "polygons": len(tris), "vertex_groups": groups, "smooth_polygons": 0, "custom_normals": False, "modifiers": [],
                       "materials": [], "shape_keys": {"blocks": blocks, "drivers": list(drivers), "action": None} if keys else None, "uv": False})
    co, tris = tube(rings=41, seg=24, radius=0.05, length=0.5)
    co = co[:, [2, 0, 1]]                                                              # along +X, still outward
    t = np.clip((co[:, 0] - 0.20) / 0.10, 0, 1)
    w = np.column_stack([1 - t, t])
    out = co * [0, 1, 1] / 0.05
    tip, mid = np.where(co[:, 0] > 0.42)[0], np.where(np.abs(co[:, 0] - 0.35) < 0.03)[0]
    add(0, "skin", "body", co, tris, w, [("shape", 1.0, tip, out[tip] * static), ("bulge", 0.0, mid, out[mid] * 0.010)], [drv('key_blocks["bulge"].value', 0, "min(1.0, e / 1.0)")] if driver else [])
    if sleeve:
        c2, t2 = tube(rings=17, seg=24, radius=0.053, length=0.16)
        keep = np.arange(len(c2) - 2)
        t2 = t2[(t2 < len(keep)).all(1)]                                                # open ends
        c2 = c2[keep][:, [2, 0, 1]] + [0.17, 0, 0]
        t = np.clip((c2[:, 0] - 0.20) / 0.10, 0, 1)
        add(1, "sleeve", "garment", c2, t2, np.column_stack([1 - t, t]))
    meta = {"format": "hgpt.model_package/1", "name": "synthetic arm", "source_file": "", "source_sha256": "", "blender": "", "armature": "R", "armature_matrix_identity": True, "armature_action": None, "bones": bones,
            "bone_drivers": [drv('pose.bones["helper"].rotation_euler', 2, "e")] if helper else [], "meshes": meshes, "privacy": "synthetic"}
    (path / "package.json").write_text(json.dumps(meta))
    np.savez(path / "package.npz", **arrays)
    return path


def two_walls(n=21, gap=0.004, push=0.005):
    """A RuntimeMesh folded like a skin crease: two facing walls ``gap`` apart, and one shape that drives them through each other."""
    from hgpt_engine import meshops as mo
    from hgpt_engine.runtime import RuntimeMesh
    u, v = np.meshgrid(np.linspace(0, 1, 2 * n), np.linspace(-0.03, 0.03, n), indexing="ij")
    s = (u - 0.5) * 0.08                                                      # along the fold: down one wall, round the bottom, up the other
    x, z = np.sign(s) * np.minimum(np.abs(s), 0.5 * gap * np.pi / 2) / (np.pi / 2), np.maximum(np.abs(s) - 0.5 * gap * np.pi / 2, 0)
    P = np.stack([x, v, z], -1).reshape(-1, 3)
    i = np.arange(2 * n * n).reshape(2 * n, n)
    a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    T = np.vstack([np.column_stack([a, b, c]), np.column_stack([a, c, d])])
    one = np.zeros((len(P), 4))
    one[:, 0] = 1
    r = RuntimeMesh("fold", "body", P, T, np.zeros((len(P), 4), int), one, mo.vertex_normals(P, T))
    hill = np.exp(-(P[:, 1] / 0.012) ** 2 - ((P[:, 2] - 0.022) / 0.008) ** 2) * (np.abs(x.ravel()) > 0.0005)
    r.vertices, r.shapes = np.arange(len(P)), np.column_stack([-np.sign(P[:, 0]) * push * hill, 0 * hill, 0 * hill])[None]
    r.curve = np.ones((1, 1))
    return r


def played_case(path, n=13, options=None):
    """A complete small case in its played form: the synthetic arm bends and straightens, wears a sleeve and carries a dumbbell."""
    from types import SimpleNamespace

    from hgpt_engine.deform import ModelPackage
    from hgpt_engine.rotations import to_quat_wxyz
    from hgpt_engine.runtime import Runtime
    from hgpt_engine.solids import DumbbellSolid
    from hgpt_engine.stage import Stage
    pkg = ModelPackage(write_package(path))
    a = np.radians(70 * (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n) / (n - 1))))
    Z = lambda x: np.array([[np.cos(x), -np.sin(x), 0], [np.sin(x), np.cos(x), 0], [0, 0, 1.0]])
    st = Stage(pkg, {"frames": [{"rot": {"arm": to_quat_wxyz(Z(x))}} for x in a]}, {"static_keys": ["shape"]}, None)
    shape = {"shape": "hex", "handle_radius": 0.016, "clear_length": 0.135, "head_length": 0.083, "head_circumradius": 0.0694}
    eq = []
    for f in range(n):
        M, R0 = st.pose(f)["arm"], pkg.bones["arm"].rest
        T = M @ np.linalg.inv(R0)
        eq.append({"centre": (T[:3, :3] @ [0.5, 0, 0.12] + T[:3, 3]).tolist(), "axis": T[:3, 1].tolist(), "rotation": list(to_quat_wxyz(T[:3, :3]))})
    motion = {"fps": 20, "frames": st.motion["frames"], "equipment": {"R": {"definition": shape, "frames": eq}}}
    st.runtime = Runtime.build(st, None, {"sigma": 0, "tolerance_mm": 0.02, "workers": 2, "rounds": 0, **(options or {})})
    others = [m for m in pkg.meshes if m is not st.body]
    return SimpleNamespace(stage=st, others=others, solids={"R": DumbbellSolid(shape)}, motion=motion, label="synthetic arm", version="test", spec={})


# ------------------------------------------------------------------ a whole upper body in one piece
def surface_net(f, lo, hi, h):
    """Closed triangle surface of f(points) = 0, outward where f is positive (one point per crossed cell, one quad per crossed grid edge)."""
    ax = [np.arange(a, b + h, h) for a, b in zip(lo, hi)]
    n = [len(a) for a in ax]
    F = f(np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)).reshape(n)
    acc, cnt, quads = np.zeros((*[k - 1 for k in n], 3)), np.zeros([k - 1 for k in n]), []
    for d in range(3):
        u, v = (d + 1) % 3, (d + 2) % 3
        a, b = np.moveaxis(F, d, 0)[:-1], np.moveaxis(F, d, 0)[1:]
        idx = np.argwhere((a < 0) != (b < 0))
        g = np.zeros((len(idx), 3), int)
        rest = [k for k in range(3) if k != d]
        g[:, d], g[:, rest[0]], g[:, rest[1]] = idx.T
        fa, fb = a[tuple(idx.T)], b[tuple(idx.T)]
        X = np.column_stack([ax[k][g[:, k]] for k in range(3)])
        X[:, d] += fa / (fa - fb) * h
        c = []
        for s, t in ((-1, -1), (0, -1), (0, 0), (-1, 0)):
            q = g.copy()
            q[:, u] += s
            q[:, v] += t
            np.add.at(acc, tuple(q.T), X)
            np.add.at(cnt, tuple(q.T), 1)
            c.append(q)
        out = (fa < 0)[:, None, None]                            # inside at the lower end: the quad looks along the edge
        Q = np.stack(c, 1)
        quads.append(np.where(out, Q, Q[:, ::-1]))
    ids = np.full(cnt.shape, -1)
    ids[cnt > 0] = np.arange(int((cnt > 0).sum()))
    P = acc[cnt > 0] / cnt[cnt > 0][:, None]
    q = np.concatenate(quads)
    q = ids[q[..., 0], q[..., 1], q[..., 2]]
    return P, np.vstack([q[:, [0, 1, 2]], q[:, [0, 2, 3]]])


def write_skin(path, sk, P, T, W, name):
    """One skin with bone weights ``W`` (points x bones in the skeleton's order) as a model package without shape keys."""
    import json
    from pathlib import Path
    W = np.maximum(W, 0)
    W /= W.sum(1, keepdims=True)
    r, g = np.nonzero(W > 1e-4)
    w = W[r, g] / np.bincount(r, W[r, g])[r]
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    bones = [{"name": n, "parent": b.parent, "deform": True, "length": 0.1, "matrix_local": b.rest.tolist(), "inherit_rotation": True, "inherit_scale": "FULL", "use_local_location": True,
              "use_connect": False, "rotation_mode": "XYZ", "constraints": []} for n, b in sk.bones.items()]
    p = "m0_"
    np.savez(path / "package.npz", **{p + "co": P, p + "loop_v": T.ravel(), p + "poly_start": np.arange(len(T)) * 3, p + "poly_total": np.full(len(T), 3), p + "poly_smooth": np.zeros(len(T), bool),
                                      p + "poly_mat": np.zeros(len(T), int), p + "w_start": np.concatenate([[0], np.cumsum(np.bincount(r, minlength=len(P)))]), p + "w_group": g, p + "w_val": w})
    meta = {"format": "hgpt.model_package/1", "name": name, "source_file": "", "source_sha256": "", "blender": "", "armature": "R", "armature_matrix_identity": True, "armature_action": None,
            "bones": bones, "bone_drivers": [], "privacy": "synthetic",
            "meshes": [{"index": 0, "name": "skin", "role": "body", "vertices": len(P), "polygons": len(T), "vertex_groups": list(sk.bones), "smooth_polygons": 0, "custom_normals": False, "modifiers": [], "materials": [],
                        "shape_keys": None, "uv": False}]}
    (path / "package.json").write_text(json.dumps(meta))


def upper_body(path=None, h=0.011, web=0.045, sk=None):
    """Trunk and both arms of the ``calibrated`` skeleton as one skin whose arms are joined to the trunk by a web down to well below the armpit, as standing
    models usually have it. Returns (skeleton, points, triangles) and, with ``path``, writes it as a model package with plain bone weights whose shoulder bones
    also reach over the trunk (as on a real rig)."""
    sk = sk or calibrated()
    pose = sk.fk({})
    J = {(n, s): sk.landmark_world(pose, f"{n}_{s}") for n in ("GH", "EJC", "WJC") for s in "RL"}

    def rod(X, a, b, ra, rb):
        d = b - a
        t = np.clip((X - a) @ d / (d @ d), 0, 1)
        return np.linalg.norm(X - a - t[:, None] * d, axis=1) - (ra + t * (rb - ra)), t

    def join(a, b, k):
        q = np.maximum(k - np.abs(a - b), 0) / k
        return np.minimum(a, b) - q * q * k / 4

    def trunk(X):
        z = np.clip((X[:, 2] - 1.40) / 0.13, 0, 1)
        r = np.sqrt((X[:, 0] / (0.185 - 0.10 * z * z)) ** 2 + ((X[:, 1] - 0.005) / (0.118 - 0.045 * z * z)) ** 2)
        return np.maximum((r - 1) * 0.11, np.abs(X[:, 2] - 1.265) - 0.265)

    def f(X):
        d = trunk(X)
        for s in "RL":
            a = rod(X, J["GH", s], J["EJC", s], 0.056, 0.043)[0]
            a = join(a, rod(X, J["EJC", s], J["WJC", s], 0.042, 0.030)[0], 0.02)
            girdle = rod(X, np.array([0, 0.02, 1.45]), J["GH", s], 0.05, 0.052)[0]
            d = join(d, join(a, girdle, 0.03), web)
        return d
    P, T = surface_net(f, (-0.53, -0.16, 0.86), (0.53, 0.17, 1.58), h)
    if path is None:
        return sk, P, T
    ix = {n: i for i, n in enumerate(sk.bones)}
    W = np.zeros((len(P), len(ix)))
    tr = np.maximum(trunk(P), 0)
    W[:, ix["spine_03"]] = 1
    for s in "RL":
        lat = 1 if J["GH", s][0] > 0 else -1
        du, tu = rod(P, J["GH", s], J["EJC", s], 0.056, 0.043)
        df, tf = rod(P, J["EJC", s], J["WJC", s], 0.042, 0.030)
        near = np.clip((P[:, 0] * lat - 0.10) / 0.10, 0, 1)
        limb = np.clip((tr - np.minimum(du, df)) / 0.02 + 0.4, 0, 1) * near
        fore = np.clip((J["EJC", s][2] + 0.02 - P[:, 2]) / 0.04, 0, 1)
        blade = 0.5 * near * np.clip((P[:, 2] - 1.10) / 0.20, 0, 1) * (1 - limb)                       # the shoulder blade also pulls at the flank
        for n, w in (("upperarm", limb * (1 - fore)), ("forearm", limb * fore), ("scapula", blade)):
            W[:, ix[sk.side_bone(n, s)]] += w
        W[:, ix["spine_03"]] -= limb + blade
    write_skin(path, sk, P, T, W, "synthetic upper body")
    return sk, P, T
