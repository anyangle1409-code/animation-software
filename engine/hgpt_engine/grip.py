"""Surface-aware power grip: how a particular hand closes round a particular handle.

The skin of the hand is measured against the solid of the equipment; bones only carry it. Unknown are where
the handle lies in the hand and how far each finger and thumb joint turns. The handle is never resized or
moved out of the hand to look right, and the result is expressed in the hand's own frame, so it is the same
grip whatever the arm does.

Hand frame of one side: x = finger direction, y = thumb side, z = back of the hand; origin = wrist centre.
The left hand is mirrored into the same frame, so both hands are solved by the same code.
"""
from __future__ import annotations

import math

import numpy as np

from .isb import isb_basis
from .rotations import axis_angle, unit
from .solids import CONTACT, classify, surface_distance

FINGERS = ("index", "middle", "ring", "pinky")
DIGITS = ("thumb",) + FINGERS
LIMITS = {"mcp": (-10, 95), "pip": (0, 112), "dip": (0, 82), "spread": (-12, 12),
          "thumb_flex": (-40, 50), "thumb_out": (-50, 50), "thumb_roll": (-15, 40), "thumb_mcp": (-5, 60), "thumb_ip": (-10, 80)}

BESIDE_M = 0.0005                                       # fingers that lie side by side leave this much air (option ``beside``)
PULL = {"mcp": 1.0, "pip": 0.8, "dip": 0.45}            # share of the closing pull at each joint: roughly the lever arms of the finger flexors


def _seg(p, a, b):
    d = b - a
    t = (p - a) @ d / (d @ d)
    return t, p - a - np.outer(t, d)


class HandModel:
    """One hand of one model: skin vertices, digit joints and axes in the hand frame."""

    def __init__(self, pkg, sk, side, chain_side, rest_co, tris, joints="rig", joints_from=None):
        """``joints``: "rig" = the finger bones turn about their own heads (v0.3); "skin" = about joint centres measured in the hand's skin (``finger_chain``)."""
        self.side, self.sk, self.joints = side, sk, joints
        self.M, self.H, self.wjc = isb_basis(sk, side), chain_side["hand"], chain_side["wjc"]
        me = pkg.body
        self.to_hand = lambda X: (np.asarray(X, float) @ self.M.T - self.wjc) @ self.H
        b = lambda n: sk.side_bone(n, side)
        self.bone = {f"{d}_{j}": b(f"{d}_0{j}") for d in DIGITS for j in (1, 2, 3)}
        rigid = [b("hand")] + [b(f"metacarpal_{f}") for f in FINGERS if b(f"metacarpal_{f}") in pkg.bone_index]
        gid = np.full(len(pkg.order) + 1, -1)
        for n in rigid:
            gid[pkg.bone_index[n]] = 0
        self.names = [f"{d}_{j}" for d in DIGITS for j in (1, 2, 3)]
        for k, n in enumerate(self.names):
            gid[pkg.bone_index[self.bone[n]]] = k + 1
        g = gid[me.w_bone]
        own = np.where(g >= 0, me.w, 0).sum(1)
        self.index = np.where(own > 0.5)[0]
        P = self.to_hand(rest_co[self.index])
        W = np.zeros((len(self.index), len(self.names) + 1))
        for c in range(g.shape[1]):
            k = g[self.index, c]
            W[np.arange(len(W)), np.maximum(k, 0)] += me.w[self.index, c]        # forearm share counts as hand
        self.P, self.W, self.dom = P, W, W.argmax(1)
        # skin shared between bones is carried badly by plain weights; the elastic flesh corrects it later, so it counts less here
        self.trust = np.clip((W.max(1) - 0.55) / 0.35, 0.15, 1.0)
        self.used = [np.where(W[:, k + 1] > 0)[0] for k in range(len(self.names))]
        back = np.full(len(rest_co), -1)
        back[self.index] = np.arange(len(self.index))
        t = back[tris]
        self.tris = t[(t >= 0).all(1)]
        from .meshops import vertex_normals
        turned = self.tris if np.linalg.det(self.H.T @ self.M) > 0 else self.tris[:, ::-1]
        self.N = vertex_normals(self.P, turned)
        self.chain_record = None
        if joints == "skin":
            from . import finger_chain as fc
            rig = {n: self.to_hand(sk.bones[b].rest[:3, 3][None])[0] for n, b in self.bone.items()}
            # ``joints_from``: the same skin before its fingertips were reshaped; a joint does not move because the skin over it was made fuller
            old = self.P if joints_from is None else self.to_hand(joints_from[self.index])
            self.centres, lines, self.chain_record = fc.find(old, turned, self.dom, self.names, rig)
            self.W = fc.weights(self.P, self.W, self.centres, lines, self.names)
            self.dom = self.W.argmax(1)
            self.trust = np.clip((self.W.max(1) - 0.55) / 0.35, 0.15, 1.0)
            self.used = [np.where(self.W[:, k + 1] > 0)[0] for k in range(len(self.names))]
        elif joints != "rig":
            raise ValueError(f"joints must be 'rig' or 'skin', not {joints!r}")
        self._joints()
        self._pads()

    def _joints(self):
        R = self.sk.bones
        th = lambda x: self.to_hand(np.asarray(x)[None])[0]
        self.rig_head = {n: th(R[b].rest[:3, 3]) for n, b in self.bone.items()}
        self.head = dict(self.rig_head) if self.joints == "rig" else dict(self.centres)
        self.dir, self.axis, self.length, self.pal = {}, {}, {}, {}
        for d in DIGITS:
            h = [self.head[f"{d}_{j}"] for j in (1, 2, 3)]
            m = self.dom == self.names.index(f"{d}_3") + 1
            if self.joints == "rig":
                f3 = unit(th(R[self.bone[f"{d}_3"]].rest[:3, 3] + R[self.bone[f"{d}_3"]].rest[:3, 1] * R[self.bone[f"{d}_3"]].length) - h[2])
            else:
                f3 = unit(self.P[m].mean(0) - h[2])
            tip = h[2] + f3 * float(((self.P[m] - h[2]) @ f3).max())             # the skin's own fingertip, not the bone tail
            f = [unit(h[1] - h[0]), unit(h[2] - h[1]), f3]
            if d != "thumb":
                n0 = unit(np.array([0, 1.0, 0]) - f[0][1] * f[0])
                c = np.cross(f[0], f[2])
                n = unit(c) if np.linalg.norm(c) > math.sin(math.radians(8)) and unit(c) @ n0 > 0.9 else n0
            else:                                                               # nail side to side: the wide direction of the thumb's end
                q = self.P[m] - h[2]
                q = q - np.outer(q @ f3, f3)
                w, V = np.linalg.eigh(np.cov(q.T))
                n = V[:, 2]
                n = unit(n - (n @ f3) * f3)
                if np.cross(n, f3) @ np.array([0, -1.0, -0.5]) < 0:             # the pad faces the fingers and the palm
                    n = -n
            for j in range(3):
                k = f"{d}_{j + 1}"
                nn = unit(n - (n @ f[j]) * f[j])
                self.dir[k], self.axis[k], self.pal[k] = f[j], nn, np.cross(nn, f[j])
                self.length[k] = float(np.linalg.norm((h + [tip])[j + 1] - h[j]))
            self.head[f"{d}_tip"] = tip
        ang = lambda u, v, n: math.degrees(math.atan2(np.cross(u, v) @ n, u @ v))
        x = np.array([1.0, 0, 0])
        self.rest_angle = {}
        for d in DIGITS:
            a, b2, c = (self.dir[f"{d}_{j}"] for j in (1, 2, 3))
            n = self.axis[f"{d}_2"]
            self.rest_angle[f"{d}_1"] = ang(unit(x - (x @ n) * n), unit(a - (a @ n) * n), n) if d != "thumb" else 0.0
            self.rest_angle[f"{d}_2"], self.rest_angle[f"{d}_3"] = ang(a, b2, n), ang(b2, c, n)

    def _pads(self):
        """Palm-side skin of every segment, sizes of the segments, and the palm."""
        self.pad, self.half_width, self.half_depth = {}, {}, {}
        for k, n in enumerate(self.names):
            i = np.where(self.dom == k + 1)[0]
            t, o = _seg(self.P[i], self.head[n], self.head[n] + self.dir[n] * self.length[n])
            r = np.linalg.norm(o, axis=1)
            u, s = o @ self.pal[n], o @ self.axis[n]
            mid = (t > 0.1) & (t < 0.95)
            self.pad[n] = i[mid & (u > 0.75 * r)]
            # sizes from the free half of the segment; near the hand the web between the digits would count as thickness
            free = (t > (0.45 if n.endswith("_1") or n == "thumb_2" else 0.15)) & (t < 0.95)
            self.half_width[n] = float(np.percentile(np.abs(s[free]), 80)) if free.sum() > 4 else 0.009
            self.half_depth[n] = float(np.percentile(np.abs(u[free]), 80)) if free.sum() > 4 else 0.008
        L = self.head["middle_1"][0]
        i = np.where((self.dom == 0) & (self.N[:, 2] < -0.45) & (self.P[:, 0] > 0.35 * L) & (self.P[:, 0] < 1.02 * L))[0]
        self.palm = i
        self.palm_depth = float(-np.percentile(self.P[i, 2], 30))

    def sections(self, n, at):
        """Cross-sections of the resting digit at the shares ``at`` of segment ``n``: middle points and half sizes (side to side, nail to pad)."""
        j, L = int(n[-1]), self.length[n]
        own = np.where(np.isin(self.dom, [self.names.index(f"{n[:-1]}{q}") + 1 for q in (1, 2, 3)]))[0]
        v = self.P[own] - self.head[n]
        x, s, u = v @ self.dir[n], v @ self.axis[n], v @ self.pal[n]
        C, H = [], []
        for a in at:
            b = max(a, 0.45) if j == 1 else a                    # nearer to the hand the web between the digits would count as thickness
            for w in (0.0045, 0.007, 0.010, 0.02):
                m = np.abs(x - b * L) < w
                if m.sum() >= 8:
                    break
            e = [(np.percentile(q[m], 2), np.percentile(q[m], 98)) for q in (s, u)] if m.sum() >= 4 else [(-self.half_width[n], self.half_width[n]), (-self.half_depth[n], self.half_depth[n])]
            C.append(self.head[n] + self.dir[n] * a * L + self.axis[n] * sum(e[0]) / 2 + self.pal[n] * sum(e[1]) / 2)
            H.append([(q[1] - q[0]) / 2 for q in e])
        return np.array(C), np.array(H)

    # ------------------------------------------------------------------ posing
    def motions(self, ang):
        """(rotation, translation) of every digit bone from rest. ``ang`` {joint: degrees from rest; thumb_1: 3-vector}."""
        out = {}
        for d in DIGITS:
            R, t = np.eye(3), np.zeros(3)
            for j in (1, 2, 3):
                k = f"{d}_{j}"
                if j == 1:
                    v = ang[k]
                    Q = axis_angle(self.axis[k], v[0]) @ axis_angle(self.pal[k], v[1])
                    if d == "thumb":
                        Q = Q @ axis_angle(self.dir[k], v[2])
                else:
                    Q = axis_angle(self.axis[k], ang[k])
                h = self.head[k]
                t = R @ (h - Q @ h) + t
                R = R @ Q
                out[k] = (R, t)
        return out

    def positions(self, D):
        X = self.W[:, :1] * self.P
        for k, n in enumerate(self.names):
            i = self.used[k]
            R, t = D[n]
            X[i] += self.W[i, k + 1, None] * (self.P[i] @ R.T + t)
        return X

    def basis(self, ang):
        """Pose-bone turns for the motion file: 3x3, or 4x4 with the shift that makes a bone turn about a joint centre beside its own head."""
        out = {}
        A = self.H.T @ self.M                                                   # armature -> hand frame directions
        for d in DIGITS:
            for j in (1, 2, 3):
                k = f"{d}_{j}"
                if j == 1:
                    v = ang[k]
                    Q = axis_angle(self.axis[k], v[0]) @ axis_angle(self.pal[k], v[1])
                    if d == "thumb":
                        Q = Q @ axis_angle(self.dir[k], v[2])
                else:
                    Q = axis_angle(self.axis[k], ang[k])
                r = self.sk.bones[self.bone[k]].rest[:3, :3]
                B = r.T @ (A.T @ Q @ A) @ r
                if self.joints != "rig":
                    d0 = self.rig_head[k] - self.head[k]                        # from the joint to the bone's head
                    B = np.block([[B, (r.T @ A.T @ (Q @ d0 - d0))[:, None]], [np.zeros((1, 3)), np.ones((1, 1))]])
                out[self.bone[k]] = B
        return out


POWER_GRIP = {"close": 0.06, "skin_give": 0.0025, "palm_give": 0.0035, "palm_press": 0.003, "touch": 0.0022, "place_weight": 0.0, "habit": 0.0,
              "oval": True, "thumb_last": True, "tilt_prior": 4.0, "tilt_weight": 0.6}
# Closing hand of v0.4: the flexors pull every joint shut until the flesh on the handle stops it; the depths are assumptions. ``tilt``: the handle may lie
# across the palm at any slant, but under a level weight and an upright forearm every degree of slant is a degree of side bend in the wrist.


def _softmin(d, tau=0.0008):
    m = d.min()
    return m - tau * math.log(np.exp(-(d - m) / tau).mean())


class GripSolver:
    """Finds handle position and joint angles for a power grip."""

    def __init__(self, hand: HandModel, solid, options=None):
        self.h, self.solid = hand, solid
        self.o = {"skin_give": 0.0008, "palm_give": 0.0015, "palm_press": 0.0008, "head_clearance": 0.004, "handle_place": 0.70, "tilt_prior": 8.0, "tilt_weight": 0.15,
                  "inflate": {}, "thumb_over": "index", "oval": False, "thumb_last": False, "close": 0.0, "touch": 0.0003, "place_weight": 0.10, "habit": 1.0,
                  "beside": 0.0, "spread_limit": LIMITS["spread"][1], "fixed": {}, **(options or {})}
        f = hand
        self.keys = ["c0", "c1", "c2", "e_x", "e_z"] + [f"{d}_{q}" for d in FINGERS for q in ("mcp", "spread", "pip", "dip")] + \
                    ["thumb_flex", "thumb_out", "thumb_roll", "thumb_mcp", "thumb_ip"]
        c = np.array([self.o["handle_place"] * f.head["middle_1"][0], f.P[:, 1][f.dom == 0].mean(), -(f.palm_depth + solid.r)])
        q = dict.fromkeys(self.keys, 0.0)
        q.update(c0=c[0] * 1000, c1=c[1] * 1000, c2=c[2] * 1000, e_x=self.o["tilt_prior"])
        for d in FINGERS:
            q.update({f"{d}_mcp": 62.0, f"{d}_pip": 72.0, f"{d}_dip": 42.0})
        q.update(thumb_flex=10.0, thumb_out=20.0, thumb_mcp=20.0, thumb_ip=25.0)
        q.update(self.o["fixed"])
        self.q0 = np.array([q[k] for k in self.keys])
        self.scale = np.array([1.0, 1.0, 1.0, 1.5, 1.5] + [3.0] * (len(self.keys) - 5))
        self.at = {k: i for i, k in enumerate(self.keys)}

    @staticmethod
    def angles(h, a):
        """Joint angles by name -> turn of every digit bone from the rest pose."""
        ang = {}
        for d in FINGERS:                                       # absolute flexion -> turn from the rest pose
            ang[f"{d}_1"] = (a[f"{d}_mcp"] - h.rest_angle[f"{d}_1"], a[f"{d}_spread"])
            ang[f"{d}_2"] = a[f"{d}_pip"] - h.rest_angle[f"{d}_2"]
            ang[f"{d}_3"] = a[f"{d}_dip"] - h.rest_angle[f"{d}_3"]
        ang["thumb_1"] = (a["thumb_flex"], a["thumb_out"], a["thumb_roll"])
        ang["thumb_2"], ang["thumb_3"] = a["thumb_mcp"], a["thumb_ip"]
        return ang

    def decode(self, q):
        ang = self.angles(self.h, {k: q[i] for k, i in self.at.items()})
        c = q[:3] / 1000
        e = unit(np.array([math.tan(math.radians(q[3])), 1.0, math.tan(math.radians(q[4]))]))
        return c, e, ang

    def bounds(self, q):
        q = q.copy()
        for d in FINGERS:
            for k in ("mcp", "pip", "dip", "spread"):
                i = self.at[f"{d}_{k}"]
                lim = (-self.o["spread_limit"], self.o["spread_limit"]) if k == "spread" else LIMITS[k]
                q[i] = np.clip(q[i], *lim)
        for k in ("thumb_flex", "thumb_out", "thumb_roll", "thumb_mcp", "thumb_ip"):
            q[self.at[k]] = np.clip(q[self.at[k]], *LIMITS[k])
        for k, v in self.o["fixed"].items():                     # a hand closed anew under a movement that exists: the handle stays where that movement holds it
            q[self.at[k]] = v
        return q

    def _spheres(self, D, d, js=(1, 2, 3), step=4):
        """Centres and radii along a digit's segments."""
        h = self.h
        C, r = [], []
        for j in js:
            k = f"{d}_{j}"
            R, t = D[k]
            n = max(2, int(round(h.length[k] / 0.007)))
            for u in np.linspace(0.1 if j > 1 else 0.35, 0.93 if j < 3 else 1 - h.half_depth[k] / h.length[k], n):
                C.append(R @ (h.head[k] + h.dir[k] * h.length[k] * u) + t)
                r.append(0.5 * (h.half_width[k] + h.half_depth[k]))
        return np.array(C), np.array(r)

    def _shapes(self, D, d):
        """A digit as the solver sees it: a row of balls (centres, radii), or with ``oval`` a row of ovals measured on the skin
        (centres, mean half sizes, half sizes with their directions); a thumb is about a third wider than thick."""
        if not self.o["oval"]:
            return (*self._spheres(D, d), None)
        h = self.h
        if not hasattr(self, "_oval"):
            self._oval = {}
            for k in h.names:
                j, L = int(k[-1]), h.length[k]
                at = np.linspace(0.1 if j > 1 else 0.35, 0.93 if j < 3 else 1 - h.half_depth[k] / L, max(2, int(round(L / 0.007))))
                C, s = h.sections(k, at)
                self._oval[k] = C, s.mean(1), s[:, :, None] * np.stack([h.axis[k], h.pal[k]])[None], s.mean(1)[:, None] * h.dir[k]
        C, r, H = [], [], []
        for j in (1, 2, 3):
            (R, t), (c, m, across, along) = D[f"{d}_{j}"], self._oval[f"{d}_{j}"]
            C.append(c @ R.T + t)
            r.append(m)
            H.append(np.concatenate([along[:, None], across], 1) @ R.T)
        return np.vstack(C), np.concatenate(r), np.vstack(H)

    def _free(self, d):
        """Number of the first piece of a finger (see ``_shapes``) beyond its first segment; the first one still hangs together with its neighbour."""
        return max(2, int(round(self.h.length[f"{d}_1"] / 0.007)))

    @staticmethod
    def _apart(A, B):
        """Free space between the shapes of two digits, every piece of A against every piece of B (negative = overlap)."""
        v = A[0][:, None] - B[0][None]
        L = np.linalg.norm(v, axis=2)
        if A[2] is None:
            return L - A[1][:, None] - B[1][None]
        n = v / np.maximum(L, 1e-9)[..., None]                   # how far an oval reaches in the direction of the other one
        return L - np.linalg.norm(np.einsum("iab,ijb->ija", A[2], n), axis=2) - np.linalg.norm(np.einsum("jab,ijb->ija", B[2], n), axis=2)

    def residual(self, q, stage):
        h, S, o = self.h, self.solid, self.o
        c, e, ang = self.decode(q)
        D = h.motions(ang)
        X = h.positions(D)
        L = S.local(X, c, e, up=(0, 0, 1.0))
        dh, dp = S.sdf_parts(L)
        r = []
        give = np.where(h.dom == 0, o["palm_give"], o["skin_give"])
        trust = h.trust if stage >= 0 else h.trust * ~np.isin(h.dom, [1, 2, 3])      # stage -1: the fingers close first, the thumb waits
        r.append(np.minimum(dh + give, 0) * 1000 * 0.9 * trust)
        r.append(np.minimum(dp - o["head_clearance"], 0) * 1000 * 0.7 * trust)
        # the hand closes: every finger segment and the palm touch the handle
        for d in FINGERS:
            for j, w in ((1, 0.8), (2, 1.6), (3, 2.0)):
                i = h.pad[f"{d}_{j}"]
                if len(i):
                    r.append([w * (_softmin(dh[i]) + o["touch"]) * 1000])
        r.append([3.0 * (_softmin(dh[h.palm]) + o["palm_press"]) * 1000])
        # neighbours do not overlap
        sp = {d: self._shapes(D, d) for d in DIGITS}
        rest = getattr(self, "_rest_gap", None)
        if rest is None:
            D0 = h.motions({k: ((0, 0, 0) if k == "thumb_1" else (0, 0)) if k.endswith("_1") else 0.0 for k in h.names})
            s0 = {d: self._shapes(D0, d) for d in DIGITS}
            rest = self._rest_gap = {(a, b): min(0.0, float(self._apart(s0[a], s0[b]).min())) for a, b in zip(FINGERS[:-1], FINGERS[1:])}
        for a, b in zip(FINGERS[:-1], FINGERS[1:]):
            g = self._apart(sp[a], sp[b]) - o["inflate"].get(f"{a}/{b}", 0.0)
            r.append(np.minimum(g.min(1) - rest[(a, b)], 0) * 1000 * 1.0)
            if o["beside"]:                                      # a firm fist: the free parts of the fingers lie side by side, none stands off
                r.append(o["beside"] * np.maximum(g[:, self._free(b):].min(0) - BESIDE_M, 0) * 1000)
        # finger ends stay out of the palm and the ball of the thumb
        soft = X[h.dom <= 1]
        for d in FINGERS:
            C, rad = sp[d][:2]
            g = np.sqrt(((C[-3:, None] - soft[None]) ** 2).sum(2)).min(1) - rad[-3:] - o["inflate"].get(f"{d}/palm", 0.0)
            r.append(np.minimum(g, 0) * 1000 * 0.8)
        if stage >= 0:                                           # thumb: pad lies on the handle or on the fingers, never in them
            m = len(sp["thumb"][0]) - 7
            gaps = []
            for d in ("index", "middle", "ring"):
                g = self._apart(sp["thumb"], sp[d]).min(1) - o["inflate"].get(f"thumb/{d}", 0.0)
                r.append(np.minimum(g[max(m, 2):], 0) * 1000 * 1.4)
                gaps.append(g[-4:])
            i = np.concatenate([h.pad["thumb_3"], h.pad["thumb_2"]])
            near = min(_softmin(dh[i]) + 0.0003, float(np.min(gaps)) + 0.0002)
            r.append([1.5 * near * 1000])
            goal, out = self._thumb_goal(D, c, e)
            R, t = D["thumb_3"]
            tip = R @ (h.head["thumb_3"] + h.dir["thumb_3"] * h.length["thumb_3"] * 0.6) + t
            padn = R @ h.pal["thumb_3"]
            r.append((tip - goal) * 1000 * (0.12 if stage == 0 else 0.03))
            r.append([(1 + padn @ out) * (6 if stage == 0 else 3)])                   # the pad, not the nail, faces the handle
        # habits of a relaxed fist; weak, they only decide what contact leaves open
        for d in FINGERS:
            a = {k: q[self.at[f"{d}_{k}"]] for k in ("mcp", "pip", "dip", "spread")}
            r.append([0.05 * (a["dip"] - 0.6 * a["pip"]), 0.02 * o["habit"] * (a["mcp"] - 62), 0.12 * a["spread"]])
            if o["close"]:                                       # the flexors pull every joint shut until the flesh on the handle stops it
                r.append([o["close"] * PULL[k] * (LIMITS[k][1] - a[k]) for k in PULL])
        for a, b in zip(FINGERS[:-1], FINGERS[1:]):
            r.append([0.05 * o["habit"] * (q[self.at[f"{a}_{k}"]] - q[self.at[f"{b}_{k}"]]) for k in ("mcp", "pip")])
        if stage >= 0:
            r.append([0.03 * q[self.at["thumb_flex"]], 0.02 * (q[self.at["thumb_out"]] - 15), 0.05 * (q[self.at["thumb_roll"]] - 8),
                      0.03 * (q[self.at["thumb_mcp"]] - 20), 0.03 * (q[self.at["thumb_ip"]] - 25)])
        lo, hi = X[:, :] @ e - c @ e, None
        r.append([0.25 * (lo.max() + lo.min()) / 2 * 1000, o["place_weight"] * (q[0] - 1000 * o["handle_place"] * h.head["middle_1"][0]),
                  o["tilt_weight"] * (q[3] - o["tilt_prior"]), 0.20 * q[4]])
        return np.concatenate([np.atleast_1d(np.asarray(v, float)) for v in r])

    THUMB = ("thumb_flex", "thumb_out", "thumb_roll", "thumb_mcp", "thumb_ip")

    def search_thumb(self, q, levels=(5, 7, 3, 4, 4), keep=4):
        """Coarse search over the thumb's whole range with the fingers fixed; returns the best few starting points.

        A thumb has two very different ways to lie (beside the handle or round it); a local solver cannot cross over."""
        grid = [np.linspace(*LIMITS[k], n) for k, n in zip(self.THUMB, levels)]
        idx = [self.at[k] for k in self.THUMB]
        best = []
        for v in np.stack(np.meshgrid(*grid, indexing="ij"), -1).reshape(-1, 5):
            p = q.copy()
            p[idx] = v
            c = self._thumb_cost(p)
            best.append((c, tuple(v)))
        best.sort()
        out = []
        for c, v in best:
            if all(np.abs(np.array(v) - np.array(w)).max() > 16 for w in out):
                out.append(v)
            if len(out) == keep:
                break
        return [np.array(v) for v in out]

    def _thumb_cost(self, q):
        """Same terms as in the full residual, for the thumb alone and on a few of its vertices."""
        h, S = self.h, self.solid
        c, e, ang = self.decode(q)
        D = h.motions(ang)
        if not hasattr(self, "_tv"):
            i = np.where(np.isin(h.dom, [1, 2, 3]))[0]
            self._tv = i[:: max(1, len(i) // 160)]
        i = self._tv
        X = h.W[i, :1] * h.P[i]
        for k in range(3):
            R, t = D[h.names[k]]
            X = X + h.W[i, k + 1, None] * (h.P[i] @ R.T + t)
        dh, dp = S.sdf_parts(S.local(X, c, e))
        u = h.trust[i] ** 2
        cost = (u * np.minimum(dh + 0.0008, 0) ** 2).sum() * 1e6 * 4 + (u * np.minimum(dp - 0.004, 0) ** 2).sum() * 1e6 * 4
        near, thumb = 1.0, self._shapes(D, "thumb")
        for d in ("index", "middle", "ring"):
            g = self._apart(thumb, self._shapes(D, d)).min(1)
            cost += (np.minimum(g[2:], 0) ** 2).sum() * 1e6 * 2
            near = min(near, float(g[-4:].min()))
        cost += (1.5 * min(max(near, 0), max(float(dh[h.dom[i] == 3].min()), 0)) * 1000) ** 2
        goal, out = self._thumb_goal(D, c, e)
        R, t = D["thumb_3"]
        tip = R @ (h.head["thumb_3"] + h.dir["thumb_3"] * h.length["thumb_3"] * 0.6) + t
        cost += ((tip - goal) ** 2).sum() * 1e6 * 0.05 + (1 + R @ h.pal["thumb_3"] @ out) ** 2 * 60
        v = q[[self.at[k] for k in self.THUMB]]
        return float(cost + ((v - [0, 10, 8, 20, 25]) ** 2 * [0.004, 0.004, 0.01, 0.003, 0.003]).sum())

    def _thumb_goal(self, D, c, e):
        """Where the thumb's end should lie: across the front of the handle, over the chosen finger's middle segment."""
        h = self.h
        k = f"{self.o['thumb_over']}_2"
        R, t = D[k]
        over = R @ (h.head[k] + h.dir[k] * h.length[k] * 0.75) + t
        out = unit(over - (c + e * ((over - c) @ e)))
        return over + out * (h.half_depth[k] + h.half_depth["thumb_3"]), out

    def solve(self, iterations=45):
        """Joint angles and handle place with the lowest cost. With ``thumb_last`` the fingers are also closed without the thumb first
        (with the thumb in the way a finger can end up on its wrong side); the better of the two ways counts."""
        idx, best = [self.at[k] for k in self.THUMB], None
        rest = [i for i in range(len(self.keys)) if i not in idx]
        for stage, free in ([(-1, rest), (0, None)] if self.o["thumb_last"] else [(0, None)]):
            q = self._descend(self.bounds(self.q0), (stage,), iterations, free)
            for v in self.search_thumb(q):
                p = q.copy()
                p[idx] = v
                p = self._descend(p, (0, 1), iterations)
                if best is None or self.cost < best[0]:
                    best = (self.cost, p)
        self.cost = best[0]
        return best[1]

    def close_thumb(self, rep, gap, iterations=25):
        """The same grip with only the thumb closed further by ``gap`` (m): the distance that was left between the real skins.

        The solver takes digits for round; a flat or irregular thumb then stops too early."""
        q = np.array([float(rep["joint_angles"][k]) for k in self.keys])
        old = self.o
        self.o = {**old, "inflate": {**old["inflate"], **{f"thumb/{d}": old["inflate"].get(f"thumb/{d}", 0.0) - gap for d in ("index", "middle", "ring")}}}
        q = self._descend(q, (1,), iterations, [self.at[k] for k in self.THUMB])
        self.o = old
        new = self.result(q)[0]
        return {**new, "handle_centre_hand": rep["handle_centre_hand"], "handle_axis_hand": rep["handle_axis_hand"],
                "finger_basis": {n: (B if "thumb" in n else rep["finger_basis"][n]) for n, B in new["finger_basis"].items()}, "thumb_closed_by_mm": round(1000 * gap, 2)}

    def _descend(self, q, stages, iterations, only=None):
        lam = 1e-2
        free = np.arange(len(q)) if only is None else np.asarray(only)
        free = free[[self.keys[i] not in self.o["fixed"] for i in free]]
        for stage in stages:
            r = self.residual(q, stage)
            f = r @ r
            for _ in range(iterations):
                J = np.empty((len(r), len(free)))
                for j, i in enumerate(free):
                    st = 0.02 * self.scale[i]
                    p = q.copy()
                    p[i] += st
                    J[:, j] = (self.residual(p, stage) - r) / st
                A, g = J.T @ J, J.T @ r
                for _ in range(7):
                    s = np.linalg.solve(A + lam * np.diag(np.diag(A) + 1e-3), -g)
                    p = q.copy()
                    p[free] += np.clip(s, -6 * self.scale[free], 6 * self.scale[free])
                    p = self.bounds(p)
                    rp = self.residual(p, stage)
                    fp = rp @ rp
                    if fp < f:
                        break
                    lam *= 4
                else:
                    break
                gain, q, r, f = f - fp, p, rp, fp
                lam = max(lam / 3, 1e-6)
                if gain < 1e-4 * max(f, 1):
                    break
        self.cost = float(f)
        return q

    def result(self, q):
        c, e, ang = self.decode(q)
        h = self.h
        X = h.positions(h.motions(ang))
        L = self.solid.local(X, c, e, up=(0, 0, 1.0))
        dh, dp = self.solid.sdf_parts(L)
        rep = {"handle_centre_hand": c.tolist(), "handle_axis_hand": e.tolist(), "finger_basis": {n: B.tolist() for n, B in h.basis(ang).items()},
               "joint_angles": {k: round(float(v), 2) for k, v in zip(self.keys, q)}, "cost": round(self.cost, 3)}
        return rep, X, dh, dp


HAND_SKIN = {"bend_mm": 1.6, "bend_open_mm": 3.0, "membrane_mm": 1.5, "slide_mm": 14.0, "fold_reach_m": 0.010, "fold_open_m": (0.003, 0.012),
             "smooth_field": 3, "limit_mm": 2.5, "limit": (0.60, 1.60), "contact_reach_mm": 9.0, "contact_gap_mm": 0.15,
             "contact_rounds": 16, "crease_mm": 4.0, "crease_max_mm": 5.0, "iterations": 40}
COLLAPSED = 0.6                         # a finger section with less than this share of its standing skin has collapsed: that answer is not used when there is a better one
CLOSED_HAND = {"fold_reach_m": 0.0}     # v0.4: neighbouring fingers that part keep their own relief (the rule for opened folds is made for the armpit)
SURFACE_GIVE = 0.0017                   # m, how far soft skin may lie in the metal between its points
FLESH = ("weights", "elastic")          # how the hand's flesh follows its bones: the rig's skin weights, or solid cells around the bones


class HandSkin:
    """Skin of the closed hand, constant during an exercise: creases press flat, digits do not enter each other,
    and the skin lies on the equipment. Works in the model's rest space with only the fingers closed."""

    def __init__(self, pkg, evaluator, hand: HandModel, solid, rest_co, options=None):
        from .deform import bone_share
        self.pkg, self.ev, self.hand, self.solid, self.rest = pkg, evaluator, hand, solid, rest_co
        me = pkg.body
        self.w = bone_share(me, pkg, [hand.sk.side_bone("hand", hand.side)] + [b for b in hand.bone.values()] +
                            [hand.sk.side_bone(f"metacarpal_{f}", hand.side) for f in FINGERS if hand.sk.side_bone(f"metacarpal_{f}", hand.side) in hand.sk.bones])
        self.idx = np.where(self.w > 0.02)[0]
        x = hand.to_hand(rest_co[self.idx])[:, 0] / hand.head["middle_1"][0]
        t = np.clip((x - 0.05) / 0.30, 0, 1)                                     # hands over to the arm across the wrist
        self.w = t * t * (3 - 2 * t)
        from .skin_layer import SkinLayer
        self.layer = SkinLayer(rest_co, me.tris, self.idx, self.w, {**HAND_SKIN, **(options or {})})
        self._flesh = None

    def flesh(self):
        """Elastic cells around the hand's bones (built on first use)."""
        if self._flesh is None:
            from .deform import bone_share
            from .hand_tissue import HandFlesh
            from .meshops import vertex_normals
            hand, pkg, me = self.hand, self.pkg, self.pkg.body
            arm = [hand.sk.side_bone("forearm", hand.side), hand.sk.side_bone("hand", hand.side)] + list(hand.bone.values()) + \
                [b for b in pkg.bone_index if b.startswith(("forearm_tw", "metacarpal_", "hand_")) and b.endswith(hand.sk.side_bone("hand", hand.side)[-2:])]
            tris = me.tris[:, ::-1] if np.linalg.det(hand.H.T @ hand.M) < 0 else me.tris          # left hands live in a mirrored frame
            self._flesh = HandFlesh(hand, self.rest, tris, bone_share(me, pkg, arm) > 0.5, self.idx, self._normals(vertex_normals(self.rest, me.tris)))
        return self._flesh

    def _normals(self, N):
        return N @ (self.hand.H.T @ self.hand.M).T

    def _carried(self, grip, how):
        """Flesh under the skin with the fingers closed: positions, gradients, record."""
        h = self.hand
        if how == "elastic":
            X, F, info = self.flesh().solve(GripSolver.angles(h, grip["joint_angles"]))
            A = h.H.T @ h.M                                                      # rest space -> hand frame directions
            return (X @ h.H.T + h.wjc) @ h.M, np.einsum("ji,cjk,kl->cil", A, F, A), info
        from .deform import blend_matrices, skin_matrices
        full = lambda B: B if B.shape == (4, 4) else np.block([[B, np.zeros((3, 1))], [np.zeros((1, 3)), np.ones((1, 1))]])
        basis = {n: full(np.array(B, float)) for n, B in grip["finger_basis"].items()}
        M = blend_matrices(self.pkg.body, skin_matrices(self.pkg, self.ev.pose(basis)))[self.idx]
        return np.einsum("cij,cj->ci", M[:, :3, :3], self.rest[self.idx]) + M[:, :3, 3], M[:, :3, :3], {}

    def thumb_gap(self, y, grip):
        """How far the real skin of the thumb stays away from the handle and from the fingers, whichever is nearer (m)."""
        from .meshops import gap
        h = self.hand
        back = np.full(len(self.rest), 0)
        back[h.index] = h.dom
        dom, T = back[self.idx], self.layer.T
        at = lambda *n: np.isin(dom, [h.names.index(k) + 1 for k in n])
        end, fingers = at("thumb_3"), at(*(f"{d}_{j}" for d in FINGERS for j in (1, 2, 3)))
        c, e = np.array(grip["handle_centre_hand"]), np.array(grip["handle_axis_hand"])
        L = self.solid.local(h.to_hand(y), c, e)
        m = at("thumb_2", "thumb_3")
        metal = surface_distance(self.solid.handle.sdf, L, T[m[T].any(1)], below=0.02).min()
        return max(0.0, min(float(metal), gap(y, np.where(end)[0], T[end[T].all(1)], np.where(fingers)[0], T[fingers[T].all(1)])))

    def solve(self, grip, how="auto"):
        """(posed positions of ``idx`` with the arm at rest, hand-over weights, record). ``grip`` from GripSolver.result.

        ``how``: one of FLESH, or 'auto' = try the simple one, and the elastic one when crossings are left; keep the cleaner result."""
        out = None
        for m in (FLESH if how == "auto" else (how,)):
            y, w, rec = self._solve(grip, m)
            faults = lambda r: (max(COLLAPSED - r["least_area_share"], 0), r["crossings"], r["too_deep"], max(r["deepest_between_points_mm"] - 1000 * CONTACT["touch"], 0))
            if out is None or faults(rec) < faults(out[2]):
                out = y, w, rec
            if not any(faults(rec)):
                break
        return out

    def _solve(self, grip, how):
        h = self.hand
        X, F, info = self._carried(grip, how)
        c, e = np.array(grip["handle_centre_hand"]), np.array(grip["handle_axis_hand"])
        R, o = self.solid.frame(c, e, (0, 0, 1.0))
        A = R @ h.H.T @ h.M                                                      # rest space -> dumbbell
        b = R @ (-h.H.T @ h.wjc - o)
        dist = lambda y: self.solid.sdf(y @ A.T + b)
        palm = h.to_hand(self.rest[self.idx])[:, 0] < 1.02 * h.head["middle_1"][0]
        give = np.where(palm, 0.0015, 0.0010)

        def obstacle(y):
            d = dist(y)
            g = np.zeros_like(y)
            near = d < 0.003
            if near.any():
                q = y[near]
                for k in range(3):
                    s = np.zeros(3)
                    s[k] = 2e-5
                    g[near, k] = dist(q + s) - dist(q - s)
                g[near] /= np.maximum(np.linalg.norm(g[near], axis=1), 1e-12)[:, None]
            return d, g, give
        T, best, state = self.layer.T, None, None
        for k in range(14):                                      # the points stay out of the metal by themselves; between them a coarse skin can still cut through it
            y, rec = self.layer.relax(X, F, state, obstacle=obstacle)
            state = rec.pop("state")
            far, at = surface_distance(self.solid.sdf, y @ A.T + b, T, below=-SURFACE_GIVE, place=True)
            rec["deepest_between_points_mm"], rec["rounds_for_the_surface"] = round(float(-min(far.min(), 0) * 1000), 2), k
            score = rec["crossings"], max(float(-far.min()), SURFACE_GIVE + 1e-4)
            if best is None or score < best[0]:
                best = score, y, rec
            over = np.maximum(-far - SURFACE_GIVE, 0)
            if over.max() < 1e-4:
                break
            lift = np.zeros(len(y))
            np.maximum.at(lift, T.ravel(), (over[:, None] * at / np.sum(at ** 2, 1)[:, None]).ravel())
            give = give - 0.5 * lift                             # the corners nearest to the spot are held a little further out, from the present shape on
        _, y, rec = best
        rec["flesh"], rec["flesh_from"] = info, how
        d = dist(y)
        k = classify(d)
        rec.update({"crossings_flesh": len(self.layer.crossings(X)), "touching": int((k == 1).sum()), "pressed_in_2_to_4_mm": int((k == 2).sum()),
                    "too_deep": int((k == 3).sum()), "deepest_mm": round(float(-min(d.min(), 0) * 1000), 2), "moved_mm": round(float(np.linalg.norm(y - X, axis=1).max() * 1000), 2)})
        rec["least_area_share"], rec["least_area_at"] = self.area_share(y)
        return y, self.w, rec

    def area_share(self, y):
        """(smallest skin area of a finger section, closed over standing, its name). Crossings and depth do not notice a finger that shrivelled to a blade."""
        back = np.zeros(len(self.rest), int)
        back[self.hand.index] = self.hand.dom
        lead, T = back[self.idx][self.layer.T], self.layer.T
        size = lambda P, t: np.linalg.norm(np.cross(P[t[:, 1]] - P[t[:, 0]], P[t[:, 2]] - P[t[:, 0]]), axis=1).sum()
        out = []
        for k, n in enumerate(self.hand.names):
            t = T[(lead == k + 1).all(1)]
            if len(t):
                out.append((round(float(size(y, t) / size(self.rest[self.idx], t)), 3), n))
        return min(out, default=(1.0, ""))


def contact_report(hand, dh, dp):
    """Plain numbers per part of the hand: how it touches the handle and whether anything is inside the equipment."""
    k = classify(np.minimum(dh, dp))
    out = {"touching_vertices": int((k == 1).sum()), "pressed_in_2_to_4_mm": int((k == 2).sum()), "too_deep": int((k == 3).sum()),
           "deepest_mm": round(float(-min(dh.min(), 0) * 1000), 2), "deepest_in_heads_mm": round(float(-min(dp.min(), 0) * 1000), 2),
           "nearest_head_mm": round(float(dp.min() * 1000), 1), "segments": {}}
    for n in hand.names:
        i = hand.pad[n]
        if len(i):
            out["segments"][n] = round(float(dh[i].min() * 1000), 2)
    out["segments"]["palm"] = round(float(dh[hand.palm].min() * 1000), 2)
    return out
