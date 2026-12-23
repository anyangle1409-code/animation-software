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


def build(right_suffix="_l", arm_abduction_deg=25.0):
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
        wr = el + d * 0.26 + np.array([0, -0.02, 0])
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
