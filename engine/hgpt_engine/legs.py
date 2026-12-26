"""Legs under a moving pelvis: feet planted, the knee a hinge, the hip a ball.

The rigs of both fixtures bend the knee about 60 mm too low (the kneecap is modelled at 0.32 of the stature, the rig's joint sits at 0.28 or lower, where
the shin bone's front knob is). No bone is moved for that: like the elbow, the knee gets a landmark of its own, found from the model's skin, and the bones
are turned about it. The skin has to be handed over from thigh to shin at the same level (:mod:`carrier`).

Everything is computed in the space of one side: x forward, y up, z outward (the left side is mirrored), so that both legs share one set of signs:

* knee flexion: + the shin goes back. Absolute: 0 = hip, knee and ankle on one line, seen from the side. While it bends, the shin turns inward against the
  thigh (measured in squats); without that the foot would have to give way by the same amount;
* hip flexion / abduction / outward turn of the thigh against the pelvis, from the standing pose;
* ankle: inclination of the shin from the vertical seen from the side, + knee in front of the ankle; on a flat foot this is the ankle's bend. ``shin_turn``: turn of the shin over the
  standing foot about the vertical, + outward.

The knee points along the foot (over the toes) as soon as it is bent; in the standing pose it stays where the model has it.
"""
from __future__ import annotations

import math

import numpy as np

from .arm import frame
from .isb import isb_basis
from .meshops import enclosing_loop, section_loops
from .rotations import axis_angle, unit
from .skeleton import Landmark

# shares of the stature. "bulge": half-length of the chord used to find where the front of the knee stands out most. "behind_skin": the axis lies behind the
# skin in front of the kneecap by skin and bursa (about 5 mm), kneecap with cartilage (about 23 mm) and the groove's distance from the axis (about 23 mm),
# together 50 mm for a man of 1.82 m (derived, +-8 mm; the parts are textbook values)
KNEE = {"from": 0.24, "to": 0.36, "step": 0.0011, "bulge": 0.0137, "least_mm": 1.0, "behind_skin": 0.0275, "faces_foot": 0.5}
BENT = 80.0                                                      # degrees of bend after which the knee points exactly over the foot
# inward turn of the shin against the thigh from the straight knee, degrees of bend -> degrees: means of eight normal knees squatting (Kono 2018, excerpt)
SHIN_TURN = ((0.0, 0.0), (40.0, 13.8), (130.0, 22.4), (160.0, 22.4))


def smooth(u):
    u = np.clip(u, 0.0, 1.0)
    return u * u * (3 - 2 * u)


def root(f, lo, hi, tol=1e-11):
    """Where f changes its sign between lo and hi (Ridders' method; f(lo) and f(hi) must have different signs)."""
    a, b, fa, fb = lo, hi, f(lo), f(hi)
    if fa == 0 or fb == 0:
        return a if fa == 0 else b
    x = a
    for _ in range(60):
        m = (a + b) / 2
        fm = f(m)
        r = math.sqrt(fm * fm - fa * fb)
        if r == 0:
            return m
        new = m + (m - a) * math.copysign(1.0, fa - fb) * fm / r
        fn = f(new)
        if fn == 0 or abs(new - x) < tol:
            return new
        x = new
        if (fm > 0) != (fn > 0):
            a, b, fa, fb = (m, new, fm, fn)
        elif (fa > 0) != (fn > 0):
            b, fb = new, fn
        else:
            a, fa = new, fn
        if abs(b - a) < tol:
            return (a + b) / 2
    return x


def shin_turn(bend):
    """:data:`SHIN_TURN` without its corners: the mean of the broken line over 20 degrees to either side."""
    x, y = np.array(SHIN_TURN).T
    y = np.r_[-y[1] / x[1] * 40, y]                              # straight on below zero, so that the start is not bent by the averaging
    x = np.r_[-40.0, x]
    q = np.linspace(-20, 20, 41)
    return float(np.interp(bend + q, x, y).mean())


def foot_yaw(sk, pose, s):
    """How far the foot points outward, degrees, from ankle to the toe joint."""
    M = isb_basis(sk, s)
    v = M @ (pose[sk.side_bone("toe", s)][:3, 3] - pose[sk.side_bone("foot", s)][:3, 3])
    return math.degrees(math.atan2(v[2], v[0]))


def knee_from_skin(sk, X, tris, s):
    """Centre and axis of the knee read from the standing skin.

    Level: the first place above the rig's joint where the front outline of the leg stands out, i.e. the lower part of the kneecap. The bone's axis lies
    there when the leg is straight: it is 24 mm above the gap of the joint, the kneecap's lower end 10 to 20 mm. Depth: a fixed distance behind the skin.
    Sideways: the middle of the leg."""
    P, M = sk.fk({}), isb_basis(sk, s)
    Y = np.asarray(X, float) @ M.T
    H, K, A = (M @ P[sk.side_bone(b, s)][:3, 3] for b in ("thigh", "shin", "foot"))
    h = float(np.ptp(np.asarray(X, float) @ np.asarray(sk.up, float)))
    lv = np.arange(KNEE["from"], KNEE["to"], KNEE["step"]) * h + Y[:, 1].min()
    rows = []
    for y in lv:
        a, b = (H, K) if y > K[1] else (K, A)
        p = a + (b - a) * (y - a[1]) / (b[1] - a[1])
        q = enclosing_loop(section_loops(Y, tris, p, np.array([0, 1.0, 0])), p, np.array([0, 1.0, 0]))
        rows.append([np.nan] * 3 if q is None else [q[:, 0].max(), q[:, 2].min(), q[:, 2].max()])
    F = np.array(rows)
    ok = np.isfinite(F[:, 0])
    F = np.column_stack([np.interp(lv, lv[ok], F[ok, i]) for i in range(3)])
    n = max(int(round(0.0033 / KNEE["step"])), 1)                # 6 mm running mean: sculpted veins and tendons are not the kneecap
    f = np.convolve(np.pad(F[:, 0], n, mode="edge"), np.ones(2 * n + 1) / (2 * n + 1), "valid")
    c = int(round(KNEE["bulge"] / KNEE["step"]))
    stand_out = f[c:-c] - (f[2 * c:] + f[:-2 * c]) / 2
    up = np.arange(1, len(stand_out) - 1)
    tops = up[(stand_out[up] >= stand_out[up - 1]) & (stand_out[up] > stand_out[up + 1]) & (stand_out[up] * 1000 >= KNEE["least_mm"]) & (lv[up + c] > K[1])]
    if not len(tops):
        raise ValueError(f"no kneecap found on the {'right' if s == 'R' else 'left'} leg")
    i = int(tops[0]) + c
    centre = np.array([f[i] - KNEE["behind_skin"] * h, lv[i], (F[i, 1] + F[i, 2]) / 2])
    yaw = math.radians(KNEE["faces_foot"] * foot_yaw(sk, P, s))
    along = unit(A - H)
    out = np.array([-math.sin(yaw), 0.0, math.cos(yaw)])         # towards the outer side of the knee
    axis = unit(out - (out @ along) * along)
    return {"centre": M.T @ centre, "axis": M.T @ axis, "level_of_stature": float((lv[i] - Y[:, 1].min()) / h), "half_width": float((F[i, 2] - F[i, 1]) / 2),
            "stands_out_mm": float(stand_out[i - c] * 1000), "rig_joint_below_mm": float((lv[i] - K[1]) * 1000)}


def add_leg_landmarks(sk, X, tris):
    """Give a skeleton the landmarks of hip, knee and ankle (both sides). Returns what was found per side; existing landmarks of other joints stay as they are."""
    P, out = sk.fk({}), {}

    def add(name, bone, p, note):
        sk.landmarks[name] = Landmark(name, bone, np.linalg.inv(sk.bones[bone].rest)[:3, :3] @ (np.asarray(p, float) - sk.bones[bone].rest[:3, 3]), True, note)
    for s in "RL":
        b = {n: sk.side_bone(n, s) for n in ("thigh", "shin", "foot")}
        q = knee_from_skin(sk, X, tris, s)
        w = q["half_width"]
        for n, bone in (("KJC", b["thigh"]), ("KJCS", b["shin"])):
            add(f"{n}_{s}", bone, q["centre"], "knee axis: level where the front of the knee stands out most, a fixed share of the stature behind the skin")
        for n, k in (("KL", w), ("KM", -w)):
            add(f"{n}_{s}", b["thigh"], q["centre"] + q["axis"] * k, "end of the knee's axis at the skin, " + ("outer" if k > 0 else "inner") + " side")
        hip, ankle = P[b["thigh"]][:3, 3], P[b["foot"]][:3, 3]
        add(f"HJC_{s}", b["thigh"], hip, "thigh bone head")
        add(f"HJCP_{s}", sk.bones[b["thigh"]].parent, hip, "hip socket, where the thigh bone head is at rest")
        add(f"AJC_{s}", b["shin"], ankle, "ankle: foot bone head")
        add(f"AJCF_{s}", b["foot"], ankle, "ankle: foot bone head, seen from the foot")
        out[s] = {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in q.items()}
    return out


class LegChain:
    """Hip and ankle given, the rest follows. Needs the landmarks of :func:`add_leg_landmarks`."""

    def __init__(self, sk):
        missing = [n for n in ("KJC_R", "KJC_L", "KL_R", "HJC_R", "AJC_R") if n not in sk.landmarks]
        if missing:
            raise ValueError(f"the profile has no leg landmarks ({', '.join(missing)}); run tools/add_leg_landmarks.py")
        self.sk, self.rest = sk, sk.fk({})
        self.side = {s: self._prep(s) for s in "RL"}

    def _prep(self, s):
        sk, M = self.sk, isb_basis(self.sk, s)
        W = lambda n: M @ sk.landmark_world(self.rest, f"{n}_{s}")
        H, K, A = W("HJC"), W("KJC"), W("AJC")
        h = unit(W("KL") - W("KM"))
        d = {"M": M, "H": H, "K": K, "A": A, "h": h, "u": K - H, "v": A - K, "yaw": foot_yaw(sk, self.rest, s),
             "bone": {b: sk.side_bone(b, s) for b in ("thigh", "shin", "foot", "toe")}}
        d["bend0"] = self._bend(d["u"], d["v"], h)
        d["aside0"] = self._aside(d, K, A)
        return d

    @staticmethod
    def _bend(u, v, h):
        """Angle of the knee about its axis: 0 = straight."""
        a, b = u - (u @ h) * h, v - (v @ h) * h
        return -math.degrees(math.atan2(np.cross(a, b) @ h, a @ b))

    @staticmethod
    def _aside(d, K, A):
        """How far the knee lies outside the line of the foot (heel to toes, through the ankle), seen from above."""
        y = math.radians(d["yaw"])
        return float((K - A) @ np.array([-math.sin(y), 0, math.cos(y)]))

    def reach(self, s, bend):
        """Distance from hip to ankle at a bend of the knee."""
        d = self.side[s]
        return float(np.linalg.norm(d["u"] + axis_angle(d["h"], -(bend - d["bend0"])) @ d["v"]))

    def bend_for(self, s, distance):
        """Bend of the knee at which hip and ankle are this far apart (clipped to 0..160; the second value says by how much the leg is too short, metres)."""
        lo, hi = 0.0, 160.0
        if distance >= self.reach(s, lo):
            return lo, distance - self.reach(s, lo)
        if distance <= self.reach(s, hi):
            return hi, 0.0
        return root(lambda x: self.reach(s, x) - distance, lo, hi), 0.0

    def solve(self, s, hip, pelvis_turn=np.eye(3)):
        """World rotations and heads of thigh and shin for a hip centre (armature space); the foot stays where it stands.

        ``pelvis_turn``: turn of the pelvis from standing, only used to report the hip's angles."""
        d = self.side[s]
        M, b, rest = d["M"], d["bone"], self.rest
        H, A = M @ np.asarray(hip, float), d["A"]
        w_t = A - H
        dist = float(np.linalg.norm(w_t))
        bend, short = self.bend_for(s, dist)
        Rk = axis_angle(d["h"], -(bend - d["bend0"]))
        w = d["u"] + Rk @ d["v"]
        base = frame(w, d["h"])
        line = unit(w_t)

        def thigh(psi):                                          # psi: how far the knee points outward from straight ahead
            y = math.radians(psi)
            return frame(line, np.array([-math.sin(y), 0.0, math.cos(y)])) @ base.T

        def aside(psi):
            return self._aside(d, H + thigh(psi) @ d["u"], A)
        r = d["h"] - (d["h"] @ line) * line
        r = r - r[1] / line[1] * line                            # the level direction with the same projection
        psi0 = math.degrees(math.atan2(-r[0], r[2]))             # the axis as it stands at rest, seen from the present line hip to ankle
        k = float(smooth((bend - d["bend0"]) / (BENT - d["bend0"])))
        psi = psi0
        if k > 0:
            lo, hi = psi0 - 60.0, psi0 + 60.0
            if aside(lo) < 0 < aside(hi):
                psi = psi0 + k * (root(aside, lo, hi) - psi0)
            else:
                psi = psi0 + k * (math.copysign(60.0, -aside(psi0)))
        Qt = thigh(psi)
        turn = shin_turn(bend) - shin_turn(d["bend0"])
        Qs = Qt @ Rk @ axis_angle(unit(d["v"]), -turn)           # about its own long axis, which points down: the front goes inward
        K = H + Qt @ d["u"]
        ankle = K + Qs @ d["v"]
        C = lambda Q: M.T @ Q @ M
        world = {b["thigh"]: C(Qt) @ rest[b["thigh"]][:3, :3], b["shin"]: C(Qs) @ rest[b["shin"]][:3, :3],
                 b["foot"]: rest[b["foot"]][:3, :3].copy(), b["toe"]: rest[b["toe"]][:3, :3].copy()}
        head = lambda bone, Q, p_rest, p_t: p_t + C(Q) @ (rest[bone][:3, 3] - p_rest)
        heads = {b["thigh"]: head(b["thigh"], Qt, M.T @ d["H"], M.T @ H), b["shin"]: head(b["shin"], Qs, M.T @ d["K"], M.T @ K),
                 b["foot"]: rest[b["foot"]][:3, 3].copy(), b["toe"]: rest[b["toe"]][:3, 3].copy()}
        return world, heads, {**self.angles(s, Qt, Qs, M @ np.asarray(pelvis_turn, float) @ M.T), "knee_flexion": bend, "short_mm": short * 1000,
                              "knee": (M.T @ K).tolist(), "shin_turn_at_knee": turn, "ankle_error_mm": float(np.linalg.norm(ankle - A) * 1000), "knee_outside_foot_mm": self._aside(d, K, A) * 1000}

    def angles(self, s, Qt, Qs, Qp):
        """Angles from the turns of thigh, shin and pelvis from standing (space of the side)."""
        d = self.side[s]
        R = Qp.T @ Qt                                            # thigh against pelvis, order flexion (z), abduction (x), turn (y)
        flex, ab, turn = math.degrees(math.atan2(-R[0, 1], R[1, 1])), math.degrees(math.asin(float(np.clip(R[2, 1], -1, 1)))), math.degrees(math.atan2(-R[2, 0], R[2, 2]))
        v = -(Qs @ d["v"])                                       # ankle to knee
        e = Qs @ np.array([0, 0, 1.0])
        return {"hip_flexion": flex, "hip_abduction": -ab, "hip_outward_turn": -turn, "shin_forward": math.degrees(math.atan2(v[0], v[1])),
                "shin_outward": math.degrees(math.atan2(v[2], v[1])), "shin_turn": -math.degrees(math.atan2(e[0], e[2]))}


def knee_series(sk, poses, s):
    """Measured from landmarks alone (no solver): bend, sideways bend against standing, gaps of the joints; one dict per pose."""
    M, rest = isb_basis(sk, s), sk.fk({})

    def one(P):
        W = lambda n: M @ sk.landmark_world(P, f"{n}_{s}")
        u, v, h = W("KJC") - W("HJC"), W("AJC") - W("KJCS"), unit(W("KL") - W("KM"))
        gap = lambda a, b: float(np.linalg.norm(W(a) - W(b)) * 1000)
        return {"flexion": LegChain._bend(u, v, h), "to_hinge": math.degrees(math.asin(float(np.clip(unit(v) @ h, -1, 1)))),
                "hip_gap": gap("HJC", "HJCP"), "knee_gap": gap("KJC", "KJCS"), "ankle_gap": gap("AJC", "AJCF")}
    r = one(rest)
    out = []
    for P in poses:
        q = one(P)
        q["sideways"] = q["to_hinge"] - r["to_hinge"]
        out.append(q)
    return out, r
