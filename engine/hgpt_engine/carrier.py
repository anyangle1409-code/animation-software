"""What carries the skin of trunk, neck and head: the bones underneath it, not the shoulder's. And how the forearm's skin turns with the hand.

Skin weights that reach from the shoulder bones far over back, belly and neck drag that skin along whenever an arm goes up. On the male fixture the
whole back down to the waist moves by more than 15 mm (51 mm at most) although nothing under it moves. That is where the stretch "in parts that
have nothing to do with the exercise" came from: not from the solved flesh, but from the rig skin it was handed over to.

The engine solves the flesh of shoulder and upper trunk itself and lets the skin slide there. Below and above that region the skin lies on belly,
loins and neck, so it follows spine, pelvis and head only. Without solved flesh there would be nothing between the still trunk and the moving arm, so the
carrier needs both sides solved.

Forearm: when the palm turns, the radius turns round the ulna and takes the skin along, hardly at the elbow, completely at the wrist. Both fixtures squeeze
most of that turn into a quarter of the forearm and leave the rest to the wrist, which cannot turn in people. With ``turn`` (the shares the movement gives
the forearm's skin bones, see :data:`arm.EVEN_TURN`) the skin between the solved flesh and the wrist is spread evenly over those bones. The hand keeps the
model's own weights and shapes.

Hip and knee: when the profile knows the knee, the skin of the leg is handed over there and turns about the joints (:mod:`joints`).

Nothing is named here: which bones and which shapes belong to the arms is found by moving the arms of the model and looking at what follows.
The model's file is never changed; the new weights exist in the engine's copy and in the exported file only.
"""
from __future__ import annotations

import copy

import numpy as np

from .deform import apply, blend_matrices, skin_matrices
from .joints import LegSkin
from .ownership import followers
from .rotations import axis_angle

DEFAULTS = {"spread": 0.35, "rounds": 200, "keep": 6, "arm_share": 0.5, "turn_from": 0.30, "turn_to": 0.98, "turn_round": 0.06}     # turn_*: shares of the forearm's length
PROBES = ((20, 35, 70, 60), (25, 45, 150, 10), (10, 15, -40, 120))          # turns in degrees of collarbone, blade, upper arm and forearm, tried about every axis


def arm_bones(pkg, ev, sk, config=None):
    """(all bones that an arm movement moves, those from the upper arm on, the tried poses), found by moving the arms of the model."""
    names = [[sk.side_bone(b, s) for s in "RL"] for b in ("clavicle", "scapula", "upperarm", "forearm")]
    rest, moved = ev.pose({}), set()
    probes = []
    for turns in PROBES:
        for axis in np.eye(3):
            probes.append({n: axis_angle(axis, a) for pair, a in zip(names, turns) for n in pair if n in pkg.bones})
    values = []
    for basis in probes:
        P = ev.pose(basis)
        values.append(P)
        moved |= {n for n in pkg.order if np.abs(P[n] - rest[n]).max() > 1e-7}
    for h, e in followers(config or {}).items():                 # helpers the engine moves together with a bone of the arm
        if e in moved and h in pkg.bones:
            moved.add(h)
    for n in pkg.order:                                          # and everything that hangs on them
        if pkg.bones[n].parent in moved:
            moved.add(n)
    limb = set()
    for n in pkg.order:
        if n in names[2] or pkg.bones[n].parent in limb:
            limb.add(n)
    return moved, limb, [rest] + values


def arm_keys(mesh, ev, poses):
    """Names of the shapes whose strength changes when only the arms move."""
    V = [ev.key_values(mesh, P) for P in poses]
    return sorted(k for k in V[0] if max(abs(v.get(k, 0.0) - V[0][k]) for v in V[1:]) > 1e-6)


class Carrier:
    """The rig's skin with trunk, neck and head handed back to the bones under them.

    ``owned``: function of a mesh, 0..1 per vertex, how much of it the solved flesh carries. Where it is 1 nothing is changed."""

    def __init__(self, pkg, ev, sk, config, owned, options=None, turn=None):
        self.pkg, self.ev, self.sk, self.owned, self.o, self.turn = pkg, ev, sk, owned, {**DEFAULTS, **(options or {})}, turn
        self.arm, self.limb, self._poses = arm_bones(pkg, ev, sk, config)
        self._mesh = {}

    def of(self, mesh):
        """{"mesh": copy with the new weights, "trunk": skin of trunk, neck and head beside the solved flesh, "moved": vertices with new weights,
        "turned": vertices whose forearm weights were spread evenly, "legs": the skin round hip and knee (or None), "keys": arm shapes that no longer act on the trunk} (kept per mesh)."""
        if mesh.name not in self._mesh:
            self._mesh[mesh.name] = self._build(mesh)
        return self._mesh[mesh.name]

    def _build(self, m):
        i = self.pkg.bone_index
        is_arm = np.zeros(len(self.pkg.order), bool)
        is_arm[[i[n] for n in self.arm]] = True
        is_limb = np.zeros(len(self.pkg.order), bool)
        is_limb[[i[n] for n in self.limb]] = True
        arm, limb = (m.w * is_arm[m.w_bone]).sum(1), (m.w * is_limb[m.w_bone]).sum(1)
        body = (limb < self.o["arm_share"]) & ~m.unweighted
        trunk = body & (self.owned(m) < 1)
        todo = trunk & (arm > 1e-6)
        out = copy.copy(m)
        if todo.any():
            keep = np.where(~is_arm)[0]
            col = np.full(len(is_arm), -1)
            col[keep] = np.arange(len(keep))
            c = col[m.w_bone]
            W = np.zeros((m.n, len(keep)))
            r, k = np.nonzero(c >= 0)
            np.add.at(W, (r, c[r, k]), m.w[r, k])
            sure = W.sum(1)
            W /= np.maximum(sure, 1e-9)[:, None]
            W[~body] = 0
            W = self._spread(m, W, np.where(body, sure, 0.0), body, todo)
            out.w_bone, out.w = self._pack(m, W, keep, todo)
        turned = np.zeros(m.n, bool)
        for s in "RL" if self.turn else "":
            turned |= self._even_turn(m, out, s)
        legs = None
        if "KJC_R" in self.sk.landmarks and "HJC_R" in self.sk.landmarks:
            legs = LegSkin(self.pkg, self.sk, out, m.with_keys(self.ev.static_values(m)))
            out.w_bone, out.w = legs.w_bone, legs.w
        return {"mesh": out, "trunk": trunk, "moved": todo, "turned": turned, "legs": legs, "keys": arm_keys(m, self.ev, self._poses)}

    def share_of_turn(self, t):
        """How far the skin turns with the hand at a level of the forearm (0 elbow .. 1 wrist): nothing, then evenly, then all of it, with rounded corners."""
        a, b, r = self.o["turn_from"], self.o["turn_to"], self.o["turn_round"]
        ramp = lambda x: np.where(x < -r, 0.0, np.where(x > r, x, (x + r) ** 2 / (4 * r)))
        return np.clip((ramp(t - a) - ramp(t - b)) / (b - a), 0, 1)

    def _even_turn(self, m, out, s):
        """Give the forearm's skin of one side new shares of the forearm and its skin bones; what hangs on elbow or hand keeps those weights."""
        i, sk = self.pkg.bone_index, self.sk
        bones = [(0.0, sk.side_bone("forearm", s))] + sorted((v, sk.side_bone(n, s)) for n, v in self.turn.items() if sk.side_bone(n, s) in i)
        share, col = np.array([v for v, _ in bones]), np.array([i[n] for _, n in bones])
        has = np.isin(m.w_bone, col) & (m.w > 0)
        F = (m.w * has).sum(1)
        P = sk.fk({})
        e, w = sk.landmark_world(P, f"EJC_{s}"), sk.landmark_world(P, f"WJC_{s}")
        d = w - e
        t = (m.with_keys(self.ev.static_values(m)) - e) @ d / (d @ d)
        todo = (F > 1e-6) & (self.owned(m) < 1)
        k = np.where(todo)[0]
        if not len(k) or len(bones) < 2:
            return np.zeros(m.n, bool)
        q = np.clip(self.share_of_turn(t[k]), 0, share[-1])
        j = np.clip(np.searchsorted(share, q, side="right") - 1, 0, len(share) - 2)
        u = (q - share[j]) / (share[j + 1] - share[j])
        if out.w_bone is m.w_bone:
            out.w_bone, out.w = m.w_bone.copy(), m.w.copy()
        rest = np.where(has[k], 0.0, m.w[k])                     # weights of upper arm and hand stay
        width = max(int((rest > 0).sum(1).max()) + 2, out.w.shape[1])
        if width > out.w.shape[1]:
            pad = width - out.w.shape[1]
            out.w_bone, out.w = np.pad(out.w_bone, ((0, 0), (0, pad))), np.pad(out.w, ((0, 0), (0, pad)))
        B, V = np.zeros((len(k), width), out.w_bone.dtype), np.zeros((len(k), width))
        n = m.w.shape[1]
        order = np.argsort(-rest, axis=1, kind="stable")[:, :width - 2]
        B[:, 2:2 + order.shape[1]], V[:, 2:2 + order.shape[1]] = np.take_along_axis(m.w_bone[k], order, 1), np.take_along_axis(rest, order, 1)
        B[:, 0], V[:, 0] = col[j], F[k] * (1 - u)
        B[:, 1], V[:, 1] = col[j + 1], F[k] * u
        B[V == 0] = 0
        out.w_bone[k], out.w[k] = B, V
        return todo

    def _spread(self, m, W, sure, body, todo):
        """Weights left without a trunk bone take those of the skin around them; the more of a vertex already hung on the trunk, the less it changes."""
        E = m.edges[body[m.edges].all(1)]
        a, b = np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]]
        near = todo[a]
        a, b = a[near], b[near]
        n = np.maximum(np.bincount(a, minlength=m.n), 1)
        i = np.where(todo)[0]
        W0, s = W[i].copy(), sure[i][:, None]
        known = W.sum(1) > 1e-9
        for _ in range(self.o["rounds"]):
            S = np.column_stack([np.bincount(a, W[b, k] * known[b], m.n) for k in range(W.shape[1])])
            k = np.bincount(a, known[b], m.n)
            A = S[i] / np.maximum(k[i], 1)[:, None]
            new = np.where((k[i] > 0)[:, None], (s * W0 + self.o["spread"] * A) / (s + self.o["spread"]), W[i])
            new /= np.maximum(new.sum(1), 1e-9)[:, None]
            step = np.abs(new - W[i]).max()
            W[i] = new
            known[i] |= k[i] > 0
            if step < 1e-3 and known[i].all():
                break
        self.left_alone = int((~known[i]).sum())
        return W

    def _pack(self, m, W, keep, todo):
        k = min(self.o["keep"], W.shape[1])
        i = np.where(todo & (W.sum(1) > 1e-9))[0]
        o = np.argsort(-W[i], axis=1, kind="stable")[:, :k]
        w = np.take_along_axis(W[i], o, 1)
        w /= w.sum(1, keepdims=True)
        width = max(m.w.shape[1], k)
        B, V = np.zeros((m.n, width), np.int32), np.zeros((m.n, width))
        B[:, :m.w.shape[1]], V[:, :m.w.shape[1]] = m.w_bone, m.w
        B[i], V[i] = 0, 0
        B[i, :k], V[i, :k] = keep[o], w
        return B, V

    def positions(self, mesh, pose, keys=True):
        """Skin of one pose. ``keys``: the model's own driven shapes act (on arm and leg skin as before, on the trunk without those of the arms)."""
        q = self.of(mesh)
        v = self.ev.key_values(mesh, pose) if keys else self.ev.static_values(mesh)
        X = mesh.with_keys(v)
        if keys and q["keys"]:
            rest = self.ev.key_values(mesh, self._poses[0])
            still = {**v, **{k: rest[k] for k in q["keys"]}}
            X = np.where(q["trunk"][:, None], mesh.with_keys(still), X)
        S = skin_matrices(self.pkg, pose)
        Y = apply(blend_matrices(q["mesh"], S), X)
        return Y if q["legs"] is None else q["legs"].positions(S, X, Y)
