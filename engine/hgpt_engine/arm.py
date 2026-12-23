"""Arm chain (v2): shoulder girdle, humerus, hinge elbow, forearm rotation, wrist and hand.

Built round the calibrated joint centres of the model adapter, not round bone origins. Differences to v0.2:

* the elbow is one hinge with a fixed axis in the humerus. It cannot bend sideways by construction, and
  because the axis is tilted anatomically the carrying angle falls with flexion the way it does in people;
* the chain is driven by the forearm: in a press the load is balanced over the elbow, so the forearm's
  direction, the elbow angle and the flare of the elbow define the pose. The upper-arm angle, the
  shoulder-girdle position and the dumbbell's path are results, not inputs;
* forearm rotation is measured from true neutral (thumb towards the shoulder at 90 deg of flexion).

All vectors inside are in ISB space of one side (x anterior, y up, z lateral; the left side is mirrored).
"""
from __future__ import annotations

import math

import numpy as np

from .isb import Frames, isb_basis
from .rotations import axis_angle, unit

FINGER_JOINTS = [f"{f}_{j}" for f in ("thumb", "index", "middle", "ring", "pinky") for j in ("01", "02", "03")]


def frame(a, b):
    """Right-handed frame with first axis a and second axis as close as possible to b."""
    a = unit(a)
    b = unit(np.asarray(b, float) - (np.asarray(b, float) @ a) * a)
    return np.column_stack([a, b, np.cross(a, b)])


class ArmChain:
    def __init__(self, sk, girdle, grip=None, twist_share=0.6):
        self.sk, self.girdle, self.grip, self.twist_share = sk, girdle, grip or {}, twist_share
        self.rest = sk.fk({})
        self.side = {s: self._prep(s) for s in ("R", "L")}

    def _prep(self, s):
        sk = self.sk
        M = isb_basis(sk, s)
        W = lambda n: M @ sk.landmark_world(self.rest, f"{n}_{s}")
        J = lambda b: M @ self.rest[sk.side_bone(b, s)][:3, 3]
        gh, ejc, wjc = W("GH"), W("EJC"), W("WJC")
        h = unit(W("EL") - W("EM"))
        u, f = unit(ejc - gh), unit(wjc - ejc)
        d = unit(u - (u @ h) * h)
        psi = math.asin(float(np.clip(f @ h, -1, 1)))
        fp = unit(f - (f @ h) * h)
        th0 = math.degrees(math.atan2(np.cross(h, d) @ fp, d @ fp))
        k = J("index_01") - J("pinky_01")
        a = unit(J("middle_01") - wjc)
        r_rest = unit(W("RS") - W("US"))
        r0 = unit(np.cross(h, f))
        hp = unit(h - (h @ f) * f)
        r_p = r_rest - (r_rest @ f) * f
        rho0 = math.degrees(math.atan2(-(r_p @ hp), r_p @ r0))
        hand = frame(a, k)                                       # finger direction, thumb side, back of the hand
        return {"M": M, "F": Frames(sk, self.rest, s), "gh": gh, "ejc": ejc, "wjc": wjc, "u": u, "f": f, "h": h, "d": d,
                "psi": psi, "flex0": th0, "Lu": float(np.linalg.norm(ejc - gh)), "Lf": float(np.linalg.norm(wjc - ejc)),
                "rho0": rho0, "hand": hand, "bone": {b: sk.side_bone(b, s) for b in
                                                    ("clavicle", "scapula", "upperarm", "forearm", "forearm_tw0", "forearm_tw1", "hand")}}

    # ------------------------------------------------------------------ elbow
    def forearm_rest_dir(self, s, flexion):
        d = self.side[s]
        return axis_angle(d["h"], flexion - d["flex0"]) @ d["f"]

    def elbow_angles(self, s, pose):
        """Measured from landmarks: flexion, carrying angle (valgus +), forearm rotation from neutral, joint gap."""
        sk, d = self.sk, self.side[s]
        P = lambda n: d["M"] @ sk.landmark_world(pose, f"{n}_{s}")
        F = Frames(sk, pose, s)
        f = unit(P("WJCF") - P("EJCF"))
        H = F.humerus
        flex = math.degrees(math.atan2(f @ H[:, 0], -(f @ H[:, 1])))
        carry = math.degrees(math.asin(float(np.clip(f @ H[:, 2], -1, 1))))
        h = unit(P("EL") - P("EM"))
        r = P("RS") - P("US")
        r = r - (r @ f) * f
        rho = math.degrees(math.atan2(-(r @ unit(h - (h @ f) * f)), r @ unit(np.cross(h, f))))
        return {"flexion": flex, "carrying": carry, "pronation": rho,
                "hinge_dot": float(f @ h), "elbow_gap_mm": float(np.linalg.norm(P("EJC") - P("EJCF")) * 1000),
                "wrist_gap_mm": float(np.linalg.norm(P("WJC") - P("WJCF")) * 1000)}

    # ------------------------------------------------------------------ forearm-led pose
    def pose(self, s, flexion, lean_in=0.0, lean_forward=0.0, flare=30.0, palm_yaw=0.0, wrist_extension=0.0,
             level_handle=True):
        """World rotations and head positions for one arm.

        ``flexion`` elbow flexion about the hinge; ``lean_in``/``lean_forward`` tilt of the forearm from vertical
        (hand towards the midline / forward of the elbow); ``flare`` how far the elbow's flexion plane is turned
        forward from the frontal plane; ``palm_yaw`` turns a forward-facing palm inward. Degrees.
        """
        sk, d = self.sk, self.side[s]
        M, b = d["M"], d["bone"]
        ti, tf = math.tan(math.radians(lean_in)), math.tan(math.radians(lean_forward))
        f_t = unit(np.array([tf, 1.0, -ti]))
        q = math.radians(flare)
        g = np.array([-math.cos(q), 0.0, math.sin(q)])           # direction of the lateral epicondyle
        f_r = self.forearm_rest_dir(s, flexion)
        Qh = frame(f_t, g) @ frame(f_r, d["h"]).T                # keeps the hinge-to-forearm angle exactly
        u_t = Qh @ d["u"]
        T = d["F"].thorax
        elev = math.degrees(math.acos(float(np.clip(-(u_t @ T[:, 1]), -1, 1))))
        gp = self.girdle.pose(s, elev)
        gh = M @ gp["GH"]
        ejc = gh + Qh @ (d["ejc"] - d["gh"])
        wjc = ejc + f_t * d["Lf"]
        Qf = Qh @ axis_angle(d["h"], flexion - d["flex0"])
        # hand: palm yaw from "facing forward", then wrist extension, then levelling by wrist deviation
        y = math.radians(palm_yaw)
        r = np.array([-math.sin(y), 0.0, -math.cos(y)])          # thumb side
        r = unit(r - (r @ f_t) * f_t)
        palm = np.cross(r, f_t)                                  # palm normal of a right hand
        x = math.radians(wrist_extension)
        a_t = math.cos(x) * f_t - math.sin(x) * palm
        H_t = np.column_stack([a_t, r, np.cross(a_t, r)])
        dev = 0.0
        axis = self.grip.get(s, {}).get("handle_axis_hand")      # handle direction in hand-frame coordinates
        if axis is not None and level_handle:
            axis = np.asarray(axis, float)
            p = H_t[:, 2]
            up = lambda ang: (axis_angle(p, ang) @ H_t @ axis)[1]
            lo, hi = -15.0, 15.0
            if up(lo) * up(hi) < 0:
                for _ in range(50):
                    m = (lo + hi) / 2
                    lo, hi = (m, hi) if (up(lo) > 0) == (up(m) > 0) else (lo, m)
                dev = (lo + hi) / 2
            else:
                dev = lo if abs(up(lo)) < abs(up(hi)) else hi
            H_t = axis_angle(p, dev) @ H_t
        Qp = H_t @ d["hand"].T
        # forearm rotation from neutral, for reporting and for the distal twist bone
        h_t = Qh @ d["h"]
        hp = unit(h_t - (h_t @ f_t) * f_t)
        r0 = unit(np.cross(h_t, f_t))
        rho = math.degrees(math.atan2(-(r @ hp), r @ r0))
        tw = _wrap(rho - d["rho0"])
        conj = lambda Q: M.T @ Q @ M
        rest = self.rest
        world = {b["clavicle"]: gp["Qc"] @ rest[b["clavicle"]][:3, :3], b["scapula"]: gp["Qs"] @ rest[b["scapula"]][:3, :3],
                 b["upperarm"]: conj(Qh) @ rest[b["upperarm"]][:3, :3], b["forearm"]: conj(Qf) @ rest[b["forearm"]][:3, :3],
                 b["hand"]: conj(Qp) @ rest[b["hand"]][:3, :3]}
        gd = self.girdle.side[s]
        head = lambda bone, Q, p_rest, p_t: p_t + Q @ (rest[bone][:3, 3] - p_rest)
        A = M.T
        heads = {b["clavicle"]: head(b["clavicle"], gp["Qc"], gd["SC"], gd["SC"]),
                 b["scapula"]: head(b["scapula"], gp["Qs"], gd["AC"], gp["AC"]),
                 b["upperarm"]: A @ gh,
                 b["forearm"]: head(b["forearm"], conj(Qf), A @ d["ejc"], A @ ejc),
                 b["hand"]: head(b["hand"], conj(Qp), A @ d["wjc"], A @ wjc)}
        if b["forearm_tw1"] in sk.bones:
            # share of the axial rotation about the forearm's own axis; the hinge pose is the zero
            Qt = axis_angle(f_t, _twist_sign(f_t, hp, r0) * tw * self.twist_share) @ Qf
            world[b["forearm_tw1"]] = conj(Qt) @ rest[b["forearm_tw1"]][:3, :3]
            mid = d["ejc"]
            heads[b["forearm_tw1"]] = head(b["forearm_tw1"], conj(Qt), A @ mid, A @ ejc)
        for n, B in self.grip.get(s, {}).get("finger_basis", {}).items():
            world[n] = None                                      # filled by the caller from the hand pose
        info = {"elevation": elev, "flexion": flexion, "pronation": rho, "wrist_deviation": dev, "girdle": gp["x"].tolist(),
                "gh": (A @ gh).tolist(), "ejc": (A @ ejc).tolist(), "wjc": (A @ wjc).tolist(),
                "plane": math.degrees(math.atan2((T.T @ u_t)[0], (T.T @ u_t)[2]))}
        handle = self.grip.get(s, {}).get("handle_centre_hand")
        if handle is not None:
            info["handle"] = (A @ (wjc + H_t @ np.asarray(handle, float))).tolist()
            info["handle_axis"] = (A @ (H_t @ np.asarray(axis, float))).tolist()
        return {k: v for k, v in world.items() if v is not None}, heads, info


def _wrap(a):
    return (a + 180.0) % 360.0 - 180.0


def _twist_sign(f, hp, r0):
    """+1 when a positive rotation about f moves the thumb side towards pronation."""
    return 1.0 if np.cross(f, r0) @ (-hp) > 0 else -1.0
