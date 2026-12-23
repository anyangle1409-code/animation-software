"""Elastic flesh of a hand around its bones (offline authoring; needs scipy).

A rig's skin weights carry the ball of the thumb badly once the thumb swings round a handle. Here the hand is
filled with small cells, the digit bones move, and the flesh follows; the palm's own bones stay where they are.
Works in the hand frame of :class:`~hgpt_engine.grip.HandModel` with the arm at rest, for any hand and any grip.
"""
from __future__ import annotations

import numpy as np

from .lattice import ElasticSolver, Lattice
from .tissue import rod, segment

DIGITS = ("thumb", "index", "middle", "ring", "pinky")
DEFAULTS = {"cells_across_finger": 3.4, "volume_stiffness": 4.0, "joint": 0.02, "attach": 30.0, "steps": 14, "step_iterations": 10, "iterations": 60}


class HandFlesh:
    def __init__(self, hand, rest_co, tris, arm_mask, idx, normals, options=None):
        """``arm_mask``: vertices of this hand and forearm (keeps the thigh out); ``idx``: skin vertices to carry."""
        from scipy.spatial import cKDTree
        o = self.o = {**DEFAULTS, **(options or {})}
        self.hand = hand
        P = hand.to_hand(rest_co)
        own = P[hand.index]
        fw = np.median([hand.half_width[f"{d}_2"] for d in DIGITS[1:]])
        h = self.h = 2 * fw / o["cells_across_finger"]
        lo, hi = own.min(0) - 2 * h, own.max(0) + 2 * h
        lo[0] = min(lo[0], -5 * h)
        box = ((P > lo - 0.03) & (P < hi + 0.03)).all(1)
        near = np.where(box)[0]
        tree = cKDTree(P[near])
        keep = lambda C: arm_mask[near[tree.query(C)[1]]]
        lat = self.lat = Lattice(P, tris, lo, hi, h, 4, keep)
        q = lat.q
        fixed = q[:, 0] < -1.5 * h
        for d in DIGITS[1:]:                                                     # palm bones II-V and the wrist
            a, b = np.array([0.0, 0.45 * hand.head[f"{d}_1"][1], 0.0]), hand.head[f"{d}_1"]
            t, r = segment(q, a, b)
            fixed |= (r < 0.95 * h) & (t > -0.2) & (t < 0.94)
        self.fixed = fixed
        self.att, node_bone = [], np.zeros((len(q), len(hand.names)), bool)
        for k, n in enumerate(hand.names):
            j, L = int(n[-1]), hand.length[n]
            end = 0.90 if j < 3 else max(0.3, 1 - 0.8 * hand.half_depth[n] / L)
            Q = rod(hand.head[n] + hand.dir[n] * L * 0.12, hand.head[n] + hand.dir[n] * L * end, 0.25 * hand.half_depth[n], 0.7 * h)
            c = lat.locate(Q)
            ok = np.linalg.norm(Q - lat.centre[np.maximum(c, 0)], axis=1) < h
            Q, c = Q[ok], c[ok]
            if not len(Q):
                continue
            W = lat.embed_point(Q, c)
            node_bone[np.unique(W.indices), k] = True
            self.att.append((n, Q, W, np.full(len(Q), o["attach"])))
        nb = node_bone[lat.cells].any(1)
        joint = (nb.sum(1) > 1) | (nb.any(1) & fixed[lat.cells].any(1))
        k = np.where(joint, o["joint"], 1.0)
        self.solver = ElasticSolver(lat, k, k * o["volume_stiffness"], fixed, [(W, w) for _, _, W, w in self.att])
        self.idx = np.asarray(idx)
        c = lat.locate(P[self.idx], -normals[self.idx])
        self.W = lat.embed(P[self.idx], c)
        self.B = lat.blend

    def solve(self, ang):
        """Flesh for joint angles ``ang`` (as for HandModel.motions): positions and gradients of the skin vertices
        in the hand frame, plus the solver's record."""
        o, x = self.o, self.lat.q.copy()
        part = lambda u: {k: (tuple(np.asarray(v, float) * u) if np.ndim(v) else v * u) for k, v in ang.items()}
        info = {}
        for s in range(1, o["steps"] + 1):
            D = self.hand.motions(part(s / o["steps"]))
            tg = [Q @ D[n][0].T + D[n][1] for n, Q, _, _ in self.att]
            x, info = self.solver.solve(x, self.lat.q[self.fixed], tg, iterations=o["step_iterations"] if s < o["steps"] else o["iterations"])
        F = self.lat.deformation(x)
        return self.W @ x, (self.B @ F.reshape(len(F), 9)).reshape(-1, 3, 3), {**info, "cells": len(self.lat)}
