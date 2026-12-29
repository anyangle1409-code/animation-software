"""Skin round hip and knee: it turns about the joint, instead of being the average of two bones.

Averaging the positions that two bones give a point pulls it towards the joint: at a knee bent by 108 degrees the front of the knee would sink from 50 to
29 mm in front of the axis. Here a point that belongs to both bones in the shares 1 - q and q makes q of the turn between them, about the joint's centre, so
that its distance from the joint stays.

The rigs of both fixtures hand the skin of the leg over at their own knee joint, which lies some 60 mm below the knee (:mod:`legs`). When the profile knows the
knee, the hand-over is moved there: over half a :data:`KNEE_ZONE` to either side, by the level along the leg.

Hip: on all three fixtures the thighs also hold skin and cloth of the waist, up to a quarter of a metre above the joint. When the hips bend, belly and lower back are
dragged towards the legs although pelvis and spine turn as one. So the largest share a thigh may have falls from all to nothing between two heights that follow the
body (:data:`HIP_BAND`): low at the groin, where the crease runs, higher at the outside and behind, where the skin over trochanter and buttock moves with the leg. What
a thigh loses goes to the bones of the trunk that hold the point already, or to the pelvis; a thigh never gains any. Everything else keeps the model's own shares.

Hollow of the knee: from about 60 degrees on the back of the thigh and the calf would pass through each other. They meet instead: neither crosses the plane half-way
between thigh and shin (:func:`meet`), so a crease with two faces lying against each other forms. Flesh does not bulge out sideways there. Belly and thigh meet in the same way in the groin."""
from __future__ import annotations

import math

import numpy as np

KNEE_ZONE = 0.055                                                # length along the leg over which the knee hands over, share of the stature

# metres above the hip joint (stature 1.75 m) where the thigh's largest share is 1 and where it is 0. Judged from where the crease of the groin, the trochanter and the
# crest of the pelvis lie; no measured source for how the skin shares the movement was found.
HIP_BAND = {"front": (-0.060, 0.050), "outside": (-0.100, 0.100), "back": (-0.130, 0.095), "inside": (-0.110, 0.010)}


MEET_GAP = 0.0015                                                # metres each face keeps from the plane


def hip_band(P, hip, up, forward, outward, scale=1.0, band=HIP_BAND):
    """(height of the points over the hip joint, lower and upper end of the band at each point's side of the leg)"""
    d = np.asarray(P, float) - hip
    u = d - np.outer(d @ up, up)
    u /= np.maximum(np.linalg.norm(u, axis=1), 1e-9)[:, None]
    f, o = u @ forward, u @ outward
    part = {"front": np.clip(f, 0, None) ** 2, "back": np.clip(-f, 0, None) ** 2, "outside": np.clip(o, 0, None) ** 2, "inside": np.clip(-o, 0, None) ** 2}
    lo, hi = (sum(w * band[k][i] for k, w in part.items()) * scale for i in (0, 1))
    return d @ up, lo, hi


def thigh_limit(P, hip, up, forward, outward, scale=1.0, band=HIP_BAND):
    """The largest share a thigh may have at the points ``P``: 0 above the fold of the hip, 1 on the leg."""
    z, lo, hi = hip_band(P, hip, up, forward, outward, scale, band)
    t = np.clip((z - lo) / np.maximum(hi - lo, 1e-6), 0, 1)
    return 1 - t * t * (3 - 2 * t)


def rotation_vector(R):
    """Axis times angle (radians) of a rotation below 180 degrees."""
    w = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]]) / 2
    s, c = np.linalg.norm(w), np.clip((np.trace(R) - 1) / 2, -1, 1)
    a = math.atan2(s, c)
    if a < 1e-9:
        return np.zeros(3)
    if math.pi - a < 1e-3:
        raise ValueError("half a turn between two bones has no single axis")
    return w / s * a


def part_turn(w, q, V):
    """Every row of V turned by its share q of the rotation vector w."""
    a = np.linalg.norm(w)
    if a < 1e-12:
        return V.copy()
    u, t = w / a, (q * a)[:, None]
    return V * np.cos(t) + np.cross(u, V) * np.sin(t) + u * (V @ u)[:, None] * (1 - np.cos(t))


MEET_SOFT, MEET_FROM = 0.003, (math.radians(25), math.radians(70))    # metres over which the skin comes to rest on the plane; bend over which the contact sets in


def meet(Y, c, axis, R, along, soft=MEET_SOFT, share=1.0):
    """Points ``Y`` of a bent leg, thigh at rest: in the hollow none crosses the plane half-way between thigh and shin. ``axis``: from the joint to the hip,
    ``R``: turn of the shin, ``along``: height over the joint while standing, which says to which side a point belongs. ``share``: how much of the rule each point obeys."""
    bend = math.acos(float(np.clip(axis @ (R @ axis), -1, 1)))
    k = np.clip((bend - MEET_FROM[0]) / (MEET_FROM[1] - MEET_FROM[0]), 0, 1)
    k = k * k * (3 - 2 * k)
    if k <= 0:
        return Y
    n, h = axis + R @ axis, axis - R @ axis                      # across the plane, towards the thigh; along the plane, into the hollow
    n, h = n / np.linalg.norm(n), h / np.linalg.norm(h)
    d, side = (Y - c) @ n, np.where(along >= 0, 1.0, -1.0)
    e = soft * np.clip(np.abs(along) / 0.02, 0, 1)                # at the crease itself both faces join
    g = np.minimum(np.abs(along) / 0.02, 1) * MEET_GAP + 0.02 * np.abs(along)      # a thin wedge, so that the faces never lie in each other
    own = side * d - g
    free = np.where(own >= e, own, np.where(own <= -e, 0.0, (own + e) ** 2 / np.maximum(4 * e, 1e-12)))      # untouched from ``e`` on, on the plane from -``e`` on
    deep = share * np.clip((Y - c) @ h / 0.02, 0, 1)
    return Y + (k * deep * side * (free - own))[:, None] * n


class LegSkin:
    """For one mesh. ``mesh`` holds the weights to start from; :attr:`w_bone`, :attr:`w` are the new ones (hand-over moved to the knee)."""

    def __init__(self, pkg, sk, mesh, still, zone=KNEE_ZONE):
        """``still``: the mesh's points in the standing pose (they decide the level at the knee)."""
        i, rest = pkg.bone_index, sk.fk({})
        up = np.asarray(sk.up, float)
        h = float(np.ptp(np.array([rest[n][:3, 3] for n in rest]) @ up)) / 0.93           # the head bone starts well below the crown; only a scale
        self.index = i
        self.w_bone, self.w = mesh.w_bone.copy(), mesh.w.copy()
        self.at, self.bone, self.axis, self.along = {}, {}, {}, np.zeros(mesh.n)
        share = lambda n: np.where(self.w_bone == i[n], self.w, 0).sum(1)
        self.moved = np.zeros(mesh.n, bool)
        for s in "RL":
            b = self.bone[s] = {n: sk.side_bone(n, s) for n in ("thigh", "shin")}
            self.at[s] = {"hip": np.asarray(sk.landmark_world(rest, f"HJC_{s}")), "knee": np.asarray(sk.landmark_world(rest, f"KJC_{s}"))}
            A = np.asarray(sk.landmark_world(rest, f"AJC_{s}"))
            both = share(b["thigh"]) + share(b["shin"])
            k = np.where(both > 0)[0]
            if not len(k):                                       # hair, a bra: nothing of it lies on this leg
                continue
            self.axis[s] = (self.at[s]["hip"] - A) / np.linalg.norm(self.at[s]["hip"] - A)
            along = self.along[k] = (still[k] - self.at[s]["knee"]) @ ((self.at[s]["hip"] - A) / np.linalg.norm(self.at[s]["hip"] - A))
            q = np.clip(0.5 - along / (zone * h), 0, 1)
            q = q * q * (3 - 2 * q)
            old = share(b["shin"])[k] / both[k]
            self.moved[k] |= np.abs(q - old) > 1e-6
            self._set(k, i[b["thigh"]], both[k] * (1 - q), i[b["shin"]], both[k] * q)
        self.pelvis = sk.bones[self.bone["R"]["thigh"]].parent
        b = sk.side_bone("clavicle", "R")                        # the trunk: from the collarbone down to the pelvis
        self.trunk = {self.pelvis}
        while b is not None and sk.bones[b].parent not in (None, self.pelvis):
            b = sk.bones[b].parent
            self.trunk.add(b)
        self._clear_waist(still, up, np.asarray(sk.forward, float), h / 1.75)
        W = {n: np.where(self.w_bone == i[n], self.w, 0).sum(1) for n in [self.pelvis] + [b for s in "RL" for b in self.bone[s].values()]}
        thighs = W[self.bone["R"]["thigh"]] + W[self.bone["L"]["thigh"]]
        self.hip = np.where((thighs > 1e-6) & (W[self.pelvis] > 1e-6))[0]                # pelvis and thigh share these points
        self.knee = {s: np.where((W[self.bone[s]["thigh"]] > 1e-6) & (W[self.bone[s]["shin"]] > 1e-6))[0] for s in "RL"}
        self.W = W
        self._groin(still, up, np.asarray(sk.forward, float), h / 1.75)
        self.back = {s: np.where((W[self.bone[s]["thigh"]] + W[self.bone[s]["shin"]] > 1e-6) & (np.abs(self.along) < 0.16 * h))[0] if s in self.axis else np.zeros(0, int) for s in "RL"}

    def _clear_waist(self, still, up, forward, scale):
        """No thigh holds more than :func:`thigh_limit` allows; the rest goes to the bones of the trunk."""
        i = self.index
        leg = {s: [i[b] for b in self.bone[s].values()] for s in "RL"}
        hip = {s: self.at[s]["hip"] for s in "RL"}
        V, lost = self.w.copy(), np.zeros(len(self.w))
        for s, o in (("R", "L"), ("L", "R")):
            on = np.isin(self.w_bone, leg[s])
            have = (V * on).sum(1)
            k = np.where(have > 1e-6)[0]
            if not len(k):
                continue
            out = hip[s] - hip[o]
            out = out - (out @ up) * up
            most = thigh_limit(still[k], hip[s], up, forward, out / np.linalg.norm(out), scale) * np.maximum(self.w[k].sum(1), 1e-9)
            keep = np.minimum(1, most / have[k])
            V[k] = np.where(on[k], V[k] * keep[:, None], V[k])
            lost[k] += have[k] * (1 - keep)
        trunk = ~np.isin(self.w_bone, leg["R"] + leg["L"])
        rest = (V * trunk).sum(1)
        grow = (lost > 1e-6) & (rest > 0.02)                      # a trace of a bone is no reason to hand it the whole point
        V[grow] = np.where(trunk[grow], V[grow] * (1 + lost[grow] / rest[grow])[:, None], V[grow])
        self.w = V
        k = np.where((lost > 1e-6) & (rest <= 0.02))[0]
        if len(k):
            p = i[self.pelvis]
            self._set(k, p, np.where(self.w_bone[k] == p, V[k], 0).sum(1) + lost[k], p, np.zeros(len(k)))
        self.waist = lost
        self.moved |= lost > 1e-6

    def _groin(self, still, up, forward, scale):
        """Which points lie at the fold between belly and thigh, and on which side of it. The belly gives way over its whole width, so no tongue stays behind
        between the legs; the pubis lies under the fold and is not reached by the rule."""
        self.up, self.groin = up, {}
        trunk = [self.index[b] for b in self.trunk]
        for s, o in (("R", "L"), ("L", "R")):
            c = self.at[s]["hip"]
            out = c - self.at[o]["hip"]
            out = (out - (out @ up) * up) / np.linalg.norm(out - (out @ up) * up)
            z, lo, hi = hip_band(still, c, up, forward, out, scale)
            belongs = np.where(np.isin(self.w_bone, trunk + [self.index[b] for b in self.bone[s].values()]), self.w, 0).sum(1) if s in self.axis else np.zeros(len(still))
            part = np.clip((0.16 * scale - np.abs(z)) / (0.04 * scale), 0, 1) * ((still - c) @ forward > 0)
            k = np.where((belongs > 0.5) & (part > 0))[0]
            self.groin[s] = (k, (z - (lo + hi) / 2)[k], part[k])

    def _set(self, k, a, wa, b, wb):
        """Give the points k the weights wa, wb for two bones; their other weights stay."""
        B, V = self.w_bone[k], self.w[k]
        gone = (B == a) | (B == b)
        V = np.where(gone, 0.0, V)
        order = np.argsort(-V, axis=1, kind="stable")
        B, V = np.take_along_axis(B, order, 1), np.take_along_axis(V, order, 1)
        n = max(int((V > 0).sum(1).max()) + 2, self.w.shape[1])
        if n > self.w.shape[1]:
            pad = n - self.w.shape[1]
            self.w_bone, self.w = np.pad(self.w_bone, ((0, 0), (0, pad))), np.pad(self.w, ((0, 0), (0, pad)))
            B, V = np.pad(B, ((0, 0), (0, pad))), np.pad(V, ((0, 0), (0, pad)))
        B[:, -2], V[:, -2], B[:, -1], V[:, -1] = a, wa, b, wb
        B[V == 0] = 0
        self.w_bone[k], self.w[k] = B, V

    def positions(self, S, shape, X):
        """``S``: skin matrices (bones, 3, 4) of the pose, ``shape``: the mesh before posing, ``X``: its plainly averaged skin; returns X corrected round hip and knee."""
        X, i = X.copy(), self.index
        go = lambda M, V: V @ M[:, :3].T + M[:, 3]
        for s in "RL":
            k = self.knee[s]
            a, b = S[i[self.bone[s]["thigh"]]], S[i[self.bone[s]["shin"]]]
            w = rotation_vector(a[:, :3].T @ b[:, :3])
            if len(k) and np.linalg.norm(w) > 1e-9:
                wa, wb = self.W[self.bone[s]["thigh"]][k], self.W[self.bone[s]["shin"]][k]
                c, V = self.at[s]["knee"], shape[k]
                Y = go(a, c + part_turn(w, wb / (wa + wb), V - c))
                X[k] += (wa + wb)[:, None] * Y - wa[:, None] * go(a, V) - wb[:, None] * go(b, V)
                k = self.back[s]
                both = self.W[self.bone[s]["thigh"]][k] + self.W[self.bone[s]["shin"]][k]
                Y = (X[k] - a[:, 3]) @ a[:, :3]                   # as if the thigh stood still
                X[k] += both[:, None] * (go(a, meet(Y, c, self.axis[s], a[:, :3].T @ b[:, :3], self.along[k])) - X[k])
        k, P = self.hip, S[i[self.pelvis]]
        if len(k):
            t = {s: self.W[self.bone[s]["thigh"]][k] for s in "RL"}
            total = t["R"] + t["L"]
            p, V = self.W[self.pelvis][k], shape[k]
            new, old = np.zeros_like(V), p[:, None] * go(P, V)
            for s in "RL":
                T = S[i[self.bone[s]["thigh"]]]
                c = self.at[s]["hip"]
                Y = go(P, c + part_turn(rotation_vector(P[:, :3].T @ T[:, :3]), total / (p + total), V - c))
                new += (t[s] / total)[:, None] * Y
                old += t[s][:, None] * go(T, V)
            X[k] += (p + total)[:, None] * new - old
        for s in "RL":
            k, along, part = self.groin[s]
            if len(k):
                Y, T = (X[k] - P[:, 3]) @ P[:, :3], S[i[self.bone[s]["thigh"]]]      # as if the pelvis stood still
                X[k] += (meet(Y, self.at[s]["hip"], self.up, P[:, :3].T @ T[:, :3], along, share=part) - Y) @ P[:, :3].T
        return X
