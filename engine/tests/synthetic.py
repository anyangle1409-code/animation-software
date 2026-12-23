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


def build(right_suffix="_l", arm_abduction_deg=25.0, carrying_deg=0.0):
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


def calibrated(right_suffix="_l", arm_abduction_deg=20.0, carrying_deg=12.0):
    """The synthetic skeleton with the v0.3 landmark set and a rib cage, consistent on both sides."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from hgpt_engine import adapter as ad, thorax as tx
    from hgpt_engine.rotations import compose, unit
    from hgpt_engine.skeleton import Skeleton
    sk = Skeleton.from_profile(build(right_suffix, arm_abduction_deg, carrying_deg))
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
