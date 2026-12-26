"""Skin round hip and knee: it turns about the joint, instead of being the average of two bones.

Averaging the positions that two bones give a point pulls it towards the joint: at a knee bent by 108 degrees the front of the knee would sink from 50 to
29 mm in front of the axis. Here a point that belongs to both bones in the shares 1 - q and q makes q of the turn between them, about the joint's centre, so
that its distance from the joint stays.

The rigs of both fixtures hand the skin of the leg over at their own knee joint, which lies some 60 mm below the knee (:mod:`legs`). When the profile knows the
knee, the hand-over is moved there: over half a :data:`KNEE_ZONE` to either side, by the level along the leg. Everything else keeps the model's own shares.

This gives the bones' part of the shape only. Flesh that is squeezed in the hollow of the knee or in the groin is not solved here (a known limit)."""
from __future__ import annotations

import math

import numpy as np

KNEE_ZONE = 0.055                                                # length along the leg over which the knee hands over, share of the stature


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


class LegSkin:
    """For one mesh. ``mesh`` holds the weights to start from; :attr:`w_bone`, :attr:`w` are the new ones (hand-over moved to the knee)."""

    def __init__(self, pkg, sk, mesh, still, zone=KNEE_ZONE):
        """``still``: the mesh's points in the standing pose (they decide the level at the knee)."""
        i, rest = pkg.bone_index, sk.fk({})
        up = np.asarray(sk.up, float)
        h = float(np.ptp(np.array([rest[n][:3, 3] for n in rest]) @ up)) / 0.93           # the head bone starts well below the crown; only a scale
        self.w_bone, self.w = mesh.w_bone.copy(), mesh.w.copy()
        self.at, self.bone = {}, {}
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
            along = (still[k] - self.at[s]["knee"]) @ ((self.at[s]["hip"] - A) / np.linalg.norm(self.at[s]["hip"] - A))
            q = np.clip(0.5 - along / (zone * h), 0, 1)
            q = q * q * (3 - 2 * q)
            old = share(b["shin"])[k] / both[k]
            self.moved[k] |= np.abs(q - old) > 1e-6
            self._set(k, i[b["thigh"]], both[k] * (1 - q), i[b["shin"]], both[k] * q)
        self.pelvis = sk.bones[self.bone["R"]["thigh"]].parent
        W = {n: np.where(self.w_bone == i[n], self.w, 0).sum(1) for n in [self.pelvis] + [b for s in "RL" for b in self.bone[s].values()]}
        thighs = W[self.bone["R"]["thigh"]] + W[self.bone["L"]["thigh"]]
        self.hip = np.where((thighs > 1e-6) & (W[self.pelvis] > 1e-6))[0]                # pelvis and thigh share these points
        self.knee = {s: np.where((W[self.bone[s]["thigh"]] > 1e-6) & (W[self.bone[s]["shin"]] > 1e-6))[0] for s in "RL"}
        self.W, self.index = W, i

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
        return X
