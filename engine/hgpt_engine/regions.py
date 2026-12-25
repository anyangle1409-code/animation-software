"""Anatomical regions of the skin, worked out from landmarks and the muscle layer.

The same rules serve every model: a vertex belongs to the muscle that lies nearest under it, and the
parts of the armpit are defined by what surrounds them (the pectoral fold in front, the latissimus and
teres fold behind, the chest wall inside, the arm outside, the hollow between). Nothing is painted.
"""
from __future__ import annotations

import numpy as np

from .muscle_layer import MuscleLayer, _resample

NAMES = {
    "chest": "chest (pectoralis)", "front_shoulder": "front of the shoulder (front deltoid)",
    "side_shoulder": "side of the shoulder (middle deltoid)", "back_shoulder": "back of the shoulder (rear deltoid)",
    "upper_arm_front": "front of the upper arm (biceps)", "upper_arm_back": "back of the upper arm (triceps)",
    "elbow": "elbow", "forearm": "forearm", "hand": "hand and fingers",
    "front_fold": "front armpit fold", "back_fold": "back armpit fold", "armpit_hollow": "armpit hollow",
    "armpit_inner_wall": "armpit, chest-wall side", "armpit_outer_wall": "armpit, arm side",
    "lat": "broad back muscle (latissimus)", "teres": "below the shoulder blade (teres major)", "side_ribs": "side of the rib cage",
    "shoulder_blade": "shoulder-blade area", "upper_back": "upper back", "neck_shoulder": "neck to shoulder (upper trapezius)",
    "belly": "belly and waist", "lower_back": "lower back", "head": "head and neck", "legs": "hips and legs", "other": "elsewhere",
}
MUSCLE_REGION = {
    "deltoid_anterior": "front_shoulder", "deltoid_middle": "side_shoulder", "deltoid_posterior": "back_shoulder",
    "pectoralis_major_clavicular": "chest", "pectoralis_major_sternal": "chest", "latissimus_dorsi": "lat", "teres_major": "teres",
    "infraspinatus": "shoulder_blade", "trapezius_upper": "neck_shoulder", "trapezius_middle": "upper_back", "trapezius_lower": "upper_back",
    "serratus_anterior": "side_ribs", "biceps": "upper_arm_front", "triceps_long": "upper_arm_back", "triceps_lateral": "upper_arm_back",
}
AXILLA = ("front_fold", "back_fold", "armpit_hollow", "armpit_inner_wall", "armpit_outer_wall")
SHOULDER = ("chest", "front_shoulder", "side_shoulder", "back_shoulder", "upper_arm_front", "upper_arm_back", *AXILLA, "lat", "teres",
            "side_ribs", "shoulder_blade", "upper_back", "neck_shoulder")


def _seg(X, a, b):
    d = b - a
    t = ((X - a) @ d) / (d @ d)
    return t, np.linalg.norm(X - a - np.clip(t, 0, 1)[:, None] * d, axis=1)


class RegionMap:
    """``label[i]`` index into ``keys``; ``side[i]`` 'R', 'L' or ''."""

    def __init__(self, sk, thorax, P, tris, dominant=None):
        from .meshops import nearest_index, vertex_normals
        P = np.asarray(P, float)
        N = vertex_normals(P, tris)
        n = len(P)
        self.keys = list(NAMES)
        lab = np.full(n, self.keys.index("other"))
        k = self.keys.index
        rest = sk.fk({})
        W = lambda q: sk.landmark_world(rest, q)
        side = np.full(n, "", dtype="<U1")
        h = sk.meta.get("mesh_height_m", 1.77) / 1.77
        px, c7, gh = W("PX"), W("C7"), W("GH_R")
        # The belly begins below the rib arch, which falls from the end of the breastbone at about 45 degrees to both sides, the lower back below the last rib.
        # Skin on the ribs above these lines works with the shoulder: the arm, the breast and the lower end of the blade take it along.
        below, aside = px[2] - P[:, 2], np.abs(P[:, 0] - thorax.x0)
        arch = 0.012 * h + np.minimum(aside, 0.10 * h)
        fwd = (P - [thorax.x0, float(np.mean(thorax.c)), 0]) @ sk.forward
        lab[(below > 0.012 * h) & (fwd >= 0)] = k("side_ribs")
        lab[(below > 0.05 * h) & (fwd < 0)] = k("lat")
        lab[(below > arch) & (fwd >= 0)] = k("belly")
        lab[(below > 0.112 * h) & (fwd < 0)] = k("lower_back")
        lab[P[:, 2] < px[2] - 0.30 * h] = k("legs")
        lab[P[:, 2] > c7[2] + 0.035 * h] = k("head")
        dom = np.array([str(d) for d in dominant]) if dominant is not None else None
        self.fibre_s = np.zeros(n)
        for s in ("R", "L"):
            lat = sk.anatomical_right if s == "R" else -sk.anatomical_right
            x = (P - [thorax.x0, 0, 0]) @ lat
            GH, EJ, WJ = W(f"GH_{s}"), W(f"EJC_{s}"), W(f"WJC_{s}")
            t, d = _seg(P, GH, EJ)
            tf, df = _seg(P, EJ, WJ)
            M = MuscleLayer(sk, thorax, s)
            here = (x > 0) & (P[:, 2] > px[2] - 0.24 * h) & (P[:, 2] < c7[2] + 0.06 * h) & (tf < 0.3)
            I = np.where(here)[0]
            best, mus, par, low = np.full(len(I), 9.0), np.full(len(I), -1), np.zeros(len(I)), np.zeros(len(I))
            for j, m in enumerate(M.m):
                Q = M.rest_paths[m["name"]]
                F, K = Q.shape[:2]
                fu, su = np.linspace(0, F - 1, 4 * F), np.linspace(0, K - 1, 3 * K)
                G = _resample(Q, fu, su).reshape(-1, 3)
                dd, i = nearest_index(G).query(P[I], k=1)
                dd, i = np.asarray(dd).ravel(), np.asarray(i).ravel()
                sc = dd - 0.5 * m["t"] - 0.004 * m["priority"] * h
                a, b = np.unravel_index(i, (len(fu), len(su)))
                w = (sc < best) & (dd < 0.060 * h)
                best[w], mus[w], par[w], low[w] = sc[w], j, (su[b] / (K - 1))[w], (fu[a] / max(F - 1, 1))[w]
            nm = np.array(M.names + [""])[mus]
            L = lab[I].copy()
            hit = mus >= 0
            L[hit] = [k(MUSCLE_REGION[q]) for q in nm[hit]]
            pec = np.isin(nm, ["pectoralis_major_sternal", "pectoralis_major_clavicular"])
            p, nn = P[I], N[I]
            gap = thorax.gap_rest(p)[0]
            nl, nf = nn @ lat, nn @ sk.forward
            onarm = (t[I] > 0.12) & (d[I] < 0.075 * h) & (x[I] > 0.72 * ((GH - [thorax.x0, 0, 0]) @ lat))
            L[pec & (below[I] > arch[I])] = k("belly")
            L[pec & (par > 0.62) & (low > 0.35)] = k("front_fold")
            L[pec & onarm & (nl < -0.2)] = k("armpit_outer_wall")
            back = np.isin(nm, ["latissimus_dorsi", "teres_major"])
            under = (p[:, 2] < GH[2] - 0.03 * h) & (p[:, 2] > px[2] - 0.06 * h) & (t[I] < 0.72) & (gap > 0.004) & (gap < 0.12 * h) \
                & (x[I] < (GH - [thorax.x0, 0, 0]) @ lat + 0.05 * h) & (np.abs((p - GH) @ sk.forward) < 0.060 * h)
            inside = under & (nf > -0.45) & ~((nf > 0.75) & (nl > 0.2))
            L[back & (par > 0.45) & ~inside] = k("back_fold")
            arm_w = inside & (nl < -0.35)
            rib_w = inside & (nl > 0.35) & (gap < 0.045 * h) & ~onarm
            L[inside & ~arm_w & ~rib_w & (np.abs(nl) < 0.75) & (nn[:, 2] < 0.35)] = k("armpit_hollow")
            L[rib_w] = k("armpit_inner_wall")
            L[arm_w] = k("armpit_outer_wall")
            lab[I] = L
            side[x > 0] = s
            arm = (x > 0.6 * ((GH - [thorax.x0, 0, 0]) @ lat)) & (np.minimum(d, df) < 0.12)
            # skin of the upper arm that no muscle is near enough to name: a strong arm hangs beside the trunk and would otherwise get the trunk's name
            unnamed = np.isin(lab, [k("belly"), k("lower_back"), k("legs"), k("other")]) | (np.isin(lab, [k("side_ribs"), k("lat")]) & ~np.isin(np.arange(n), I[hit]))
            loose = arm & (t > 0.45) & (tf < 0.14) & (d < 0.085 * h) & unnamed
            if dom is not None:                                  # and what the upper arm's bone leads is never the trunk's, however thick the arm
                hs = sk.side_bone("upperarm", s)[len("upperarm"):]
                led = np.array([q.startswith("upperarm") and q.endswith(hs) for q in dom])
                loose |= led & (t > 0.25) & (tf < 0.14) & (d < 0.11 * h) & unnamed
                led = unnamed & np.array([q.startswith("forearm") and q.endswith(hs) for q in dom])
                lab[led] = np.where(tf[led] < 0.14, k("elbow"), k("forearm"))
            ahead = (P - GH - np.clip(t, 0, 1)[:, None] * (EJ - GH)) @ sk.forward > 0
            lab[loose & ahead], lab[loose & ~ahead] = k("upper_arm_front"), k("upper_arm_back")
            lab[arm & (tf >= 0.14)] = k("forearm")
            # a strong forearm is thicker than the ball around the joint: everything on the arm between the two bones' ends belongs to the elbow
            around = (t > 0.88) & (tf < 0.14) & (np.minimum(d, df) < 0.085 * h)
            lab[arm & ((np.linalg.norm(P - EJ, axis=1) < 0.062 * h) | around)] = k("elbow")
            if dom is not None:
                hs = sk.side_bone("hand", s)[4:]
                hand = np.array([q.endswith(hs) and any(w in q for w in ("hand", "thumb", "index", "middle", "ring", "pinky", "metacarpal")) for q in dom])
            else:
                hand = arm & (tf > 1.02)
            lab[hand] = k("hand")
        self.label, self.side = lab, side
        # the v0.2 definition, kept so that numbers stay comparable
        if dom is not None:
            self.v02_shoulder = np.array([any(w in q for w in ("clavicle", "scapula", "upperarm", "scap_glide")) for q in dom])
            self.v02_hand = np.array([any(w in q for w in ("hand", "thumb", "index", "middle", "ring", "pinky", "metacarpal")) for q in dom])
        else:
            self.v02_shoulder = np.isin(lab, [k(q) for q in SHOULDER])
            self.v02_hand = lab == k("hand")

    def mask(self, *names, side=None):
        m = np.isin(self.label, [self.keys.index(q) for q in names])
        return m if side is None else m & (self.side == side)

    def name(self, i):
        return NAMES[self.keys[self.label[i]]]

    def counts(self):
        return {q: int((self.label == i).sum()) for i, q in enumerate(self.keys)}
