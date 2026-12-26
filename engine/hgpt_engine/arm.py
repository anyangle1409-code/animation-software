"""Arm chain (v2): shoulder girdle, humerus, hinge elbow, forearm rotation, wrist and hand.

Built round the calibrated joint centres of the model adapter, not round bone origins. Differences to v0.2:

* the elbow is one hinge with a fixed axis in the humerus. It cannot bend sideways by construction, and
  because the axis is tilted anatomically the carrying angle falls with flexion the way it does in people;
* in a press (:meth:`ArmChain.pose`) the chain is driven by the forearm: the load is balanced over the elbow, so the forearm's
  direction, the elbow angle and the flare of the elbow define the pose. The upper-arm angle, the
  shoulder-girdle position and the dumbbell's path are results, not inputs. Curls, raises, hanging and reaching arms are driven by the
  upper arm (:meth:`ArmChain.reach`); everything after elbow and upper arm is the same code;
* forearm rotation is measured from true neutral (thumb towards the shoulder at 90 deg of flexion).

All vectors inside are in ISB space of one side (x anterior, y up, z lateral; the left side is mirrored).
"""
from __future__ import annotations

import math

import numpy as np

from .isb import Frames, isb_basis
from .rotations import axis_angle, unit

EVEN_TURN = {"forearm_tw0": 0.5, "forearm_tw1": 1.0}        # v0.4: the bone at half length turns half as far as the hand, the one at the wrist just as far
FINGER_JOINTS = [f"{f}_{j}" for f in ("thumb", "index", "middle", "ring", "pinky") for j in ("01", "02", "03")]


def frame(a, b):
    """Right-handed frame with first axis a and second axis as close as possible to b."""
    a = unit(a)
    b = unit(np.asarray(b, float) - (np.asarray(b, float) @ a) * a)
    return np.column_stack([a, b, np.cross(a, b)])


def carried(world, heads, info, D):
    """An arm solved on the standing trunk, taken along by the trunk's movement ``D`` (4x4): (world rotations, heads, report in the room)."""
    R, t = np.asarray(D)[:3, :3], np.asarray(D)[:3, 3]
    out = dict(info)
    for k in ("gh", "ejc", "wjc", "handle"):
        if k in out:
            out[k] = (R @ np.asarray(out[k]) + t).tolist()
    if "handle_axis" in out:
        out["handle_axis"] = (R @ np.asarray(out["handle_axis"])).tolist()
    return {b: R @ Q for b, Q in world.items()}, {b: R @ p + t for b, p in heads.items()}, out


class ArmChain:
    """``twist_share``: how much of the hand's turn about the forearm the forearm's skin bones take. A number (v0.3): only the lower one, counted from the
    line between the styloids. A table such as :data:`EVEN_TURN` (v0.4): each bone its share of the turn the hand itself makes from the resting posture, so
    that nothing is twisted at the wrist, where a real hand cannot turn; the skin has to be spread over these bones evenly (:mod:`carrier`)."""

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
        k_p = k - (k @ f) * f
        knuckles = _wrap(math.degrees(math.atan2(-(k_p @ hp), k_p @ r0)) - rho0)      # the knuckle line at rest, seen along the forearm from the styloid line
        hand = frame(a, k)                                       # finger direction, thumb side, back of the hand
        return {"M": M, "F": Frames(sk, self.rest, s), "gh": gh, "ejc": ejc, "wjc": wjc, "u": u, "f": f, "h": h, "d": d,
                "psi": psi, "flex0": th0, "Lu": float(np.linalg.norm(ejc - gh)), "Lf": float(np.linalg.norm(wjc - ejc)),
                "rho0": rho0, "knuckles": knuckles, "hand": hand, "bone": {b: sk.side_bone(b, s) for b in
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
             level_handle=True, handle_yaw=None, way=0.0, room=None):
        """World rotations and head positions for one arm.

        ``flexion`` elbow flexion about the hinge; ``lean_in``/``lean_forward`` tilt of the forearm from vertical
        (hand towards the midline / forward of the elbow); ``flare`` how far the elbow's flexion plane is turned
        forward from the frontal plane; ``palm_yaw`` turns a forward-facing palm inward. Degrees.
        ``handle_yaw`` replaces ``palm_yaw`` where something is held: the direction of the handle seen from above (0 = straight across,
        positive: thumb end back, as the palms turn towards each other). How the hand lies on the handle differs from hand to hand; the handle is what the
        exercise prescribes, and the forearm turns as far as this hand needs.
        ``way``: 0 while the arm is raised ... 1 while it is lowered; only a girdle that was given a load tells them apart.
        ``room``: turn of the trunk from standing (3x3, armature space). All directions are the room's (a load is balanced against gravity, not against the chest); the
        result is in the frame of the trunk as it stands, see :func:`carried`.
        """
        Qh, f_t = self.press_turn(s, flexion, lean_in, lean_forward, flare)
        if room is None:
            return self._finish(s, Qh, f_t, flexion, palm_yaw, wrist_extension, level_handle, handle_yaw, way)
        M = self.side[s]["M"]
        R = M @ np.asarray(room, float) @ M.T
        return self._finish(s, R.T @ Qh, R.T @ f_t, flexion, palm_yaw, wrist_extension, level_handle, handle_yaw, way, R)

    def press_turn(self, s, flexion, lean_in=0.0, lean_forward=0.0, flare=30.0):
        """(turn of the upper arm from standing, direction of the forearm) in the room, space of the side, for the values of :meth:`pose`."""
        ti, tf = math.tan(math.radians(lean_in)), math.tan(math.radians(lean_forward))
        f_t = unit(np.array([tf, 1.0, -ti]))
        q = math.radians(flare)
        g = np.array([-math.cos(q), 0.0, math.sin(q)])           # direction of the lateral epicondyle
        return frame(f_t, g) @ frame(self.forearm_rest_dir(s, flexion), self.side[s]["h"]).T, f_t      # keeps the hinge-to-forearm angle exactly

    def elevation_of(self, s, Qh):
        """Elevation of the upper arm from hanging, degrees, for its turn ``Qh``."""
        return math.degrees(math.acos(float(np.clip(-(Qh @ self.side[s]["u"])[1], -1, 1))))

    # ------------------------------------------------------------------ upper-arm-led pose
    def reach(self, s, flexion, elevation, plane=0.0, crease=0.0, palm=None, palm_yaw=0.0, wrist_extension=0.0, level_handle=True, handle_yaw=None, way=0.0,
              room=None, directions="trunk"):
        """The upper arm's direction and the bend of the elbow define the pose (curls, raises, hanging or reaching arms).

        ``elevation`` of the upper arm from hanging, ``plane`` 0 = to the side, 90 = forward; ``crease`` turns the crease of the elbow outward from where a
        plain swing out of the hanging arm (crease forward) leaves it. The hand: ``handle_yaw`` or ``palm_yaw`` as in :meth:`pose`, or ``palm`` = turn of the
        forearm from neutral (+ palm down or inward). A handle can be level and point where one likes only while the forearm is steep (press, hanging arm):
        there the turn of the forearm sets the direction and the wrist the level. With the forearm lying (curl, raise) the two change places, and the wrist cannot
        do what is left; so give ``palm`` there, and the handle follows from the hand as it does in life. ``handle_off_level`` in the result says how it lies.
        ``room``: turn of the trunk from standing (3x3, armature space). The result is always in the frame of the trunk as it stands; the hand's level and yaw
        are the room's. ``directions``: whether ``elevation``, ``plane`` and ``crease`` are counted in the "trunk" or in the "room"."""
        d = self.side[s]
        Qh = self.upper_arm(s, elevation, plane, crease)
        if directions == "room":
            if room is not None:
                Qh = (d["M"] @ np.asarray(room, float) @ d["M"].T).T @ Qh
        elif directions != "trunk":
            raise ValueError(directions)
        return self.follow(s, Qh, flexion, palm, palm_yaw, wrist_extension, level_handle, handle_yaw, way, room)

    def upper_arm(self, s, elevation, plane=0.0, crease=0.0):
        """Turn of the upper arm from standing (3x3, space of the side) for a direction and a place of the elbow's crease, see :meth:`reach`."""
        d = self.side[s]
        p, k = math.radians(plane), math.radians(crease)
        e = math.radians(elevation)
        down, aside = np.array([0, -1.0, 0]), np.array([math.sin(p), 0.0, math.cos(p)])
        swing = axis_angle(np.cross(down, aside), elevation)
        return frame(math.cos(e) * down + math.sin(e) * aside, swing @ np.array([-math.sin(k), 0.0, math.cos(k)])) @ frame(d["u"], d["h"]).T

    def standing(self, s):
        """The arm of the standing model in the words of :meth:`reach` (the hand's small bend to the side is left out)."""
        d = self.side[s]
        u = d["u"]
        elevation, plane = math.degrees(math.acos(float(np.clip(-u[1], -1, 1)))), math.degrees(math.atan2(u[0], u[2]))
        down, aside = np.array([0, -1.0, 0]), np.array([math.sin(math.radians(plane)), 0.0, math.cos(math.radians(plane))])
        g = axis_angle(np.cross(down, aside), -elevation) @ d["h"]
        palm = np.cross(d["hand"][:, 1], d["f"])
        a = d["hand"][:, 0]
        return {"elbow_flexion": d["flex0"], "elevation": elevation, "plane": plane, "crease": math.degrees(math.atan2(-g[0], g[2])), "palm": d["rho0"],
                "wrist_extension": -math.degrees(math.atan2(a @ unit(palm), a @ d["f"]))}

    def follow(self, s, Qh, flexion, palm=None, palm_yaw=0.0, wrist_extension=0.0, level_handle=True, handle_yaw=None, way=0.0, room=None):
        """Forearm, hand and shoulder girdle for a given turn ``Qh`` of the upper arm (space of the side, frame of the standing trunk); the rest as in :meth:`reach`."""
        d = self.side[s]
        R = np.eye(3) if room is None else d["M"] @ np.asarray(room, float) @ d["M"].T
        f_t = Qh @ self.forearm_rest_dir(s, flexion)
        thumb = None
        if palm is not None:                                     # the thumb side that belongs to this turn of the forearm
            level_handle, handle_yaw, thumb = False, None, R @ self._thumb_side(s, Qh, f_t, palm)
        world, heads, info = self._finish(s, Qh, f_t, flexion, palm_yaw, wrist_extension, level_handle, handle_yaw, way, R, thumb)
        if "handle_axis" in info:
            info["handle_off_level"] = math.degrees(math.asin(float(np.clip((R @ d["M"] @ np.array(info["handle_axis"]))[1], -1, 1))))
        return world, heads, info

    def _thumb_side(self, s, Qh, f_t, turn):
        """Direction of the hand's thumb side (frame of the trunk) when the forearm is turned by ``turn`` degrees from neutral."""
        d = self.side[s]
        h_t = Qh @ d["h"]
        hp = unit(h_t - (h_t @ f_t) * f_t)
        a = math.radians(turn + d["knuckles"])
        return math.cos(a) * unit(np.cross(h_t, f_t)) - math.sin(a) * hp

    # ------------------------------------------------------------------ what follows from the upper arm and the elbow
    def _finish(self, s, Qh, f_t, flexion, palm_yaw, wrist_extension, level_handle, handle_yaw, way=0.0, R=None, thumb=None):
        """``R``: turn of the trunk in the room, space of the side (None: standing); hand and handle are set up in the room. ``thumb``: direction of the thumb
        side in the room, instead of ``palm_yaw``."""
        sk, d = self.sk, self.side[s]
        M, b = d["M"], d["bone"]
        u_t = Qh @ d["u"]
        f_h = f_t if R is None else R @ f_t                      # forearm as the room sees it
        T = d["F"].thorax
        elev = math.degrees(math.acos(float(np.clip(-(u_t @ T[:, 1]), -1, 1))))
        gp = self.girdle.pose(s, elev, way) if way else self.girdle.pose(s, elev)
        gh = M @ gp["GH"]
        ejc = gh + Qh @ (d["ejc"] - d["gh"])
        wjc = ejc + f_t * d["Lf"]
        Qf = Qh @ axis_angle(d["h"], flexion - d["flex0"])
        # hand: palm yaw from "facing forward", then wrist extension, then levelling by wrist deviation
        axis = self.grip.get(s, {}).get("handle_axis_hand")      # handle direction in hand-frame coordinates
        axis = None if axis is None else np.asarray(axis, float)
        H_t, r, dev = self._hand(f_h, palm_yaw if thumb is None else thumb, wrist_extension, axis if level_handle else None)
        if handle_yaw is not None:
            if axis is None:
                raise ValueError("handle_yaw needs a grip")
            for _ in range(30):
                e = H_t @ axis
                off = _wrap(handle_yaw - math.degrees(math.atan2(-e[0], -e[2])))
                if abs(off) < 1e-6:
                    break
                palm_yaw += off
                H_t, r, dev = self._hand(f_h, palm_yaw, wrist_extension, axis if level_handle else None)
        if R is not None:                                        # back into the frame of the trunk
            H_t, r = R.T @ H_t, R.T @ r
        Qp = H_t @ d["hand"].T
        # forearm rotation from neutral, for reporting and for the distal twist bone
        h_t = Qh @ d["h"]
        hp = unit(h_t - (h_t @ f_t) * f_t)
        r0 = unit(np.cross(h_t, f_t))
        rho = math.degrees(math.atan2(-(r @ hp), r @ r0))
        even = isinstance(self.twist_share, dict)
        tw = _wrap(rho - d["rho0"] - (d["knuckles"] if even else 0.0))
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
        for n, share in (self.twist_share if even else {"forearm_tw1": self.twist_share}).items():
            if b[n] in sk.bones:
                # share of the axial rotation about the forearm's own axis; the hinge pose is the zero
                Qt = axis_angle(f_t, _twist_sign(f_t, hp, r0) * tw * share) @ Qf
                world[b[n]] = conj(Qt) @ rest[b[n]][:3, :3]
                heads[b[n]] = head(b[n], conj(Qt), A @ d["ejc"], A @ ejc)
        for n, B in self.grip.get(s, {}).get("finger_basis", {}).items():
            world[n] = None                                      # filled by the caller from the hand pose
        info = {"elevation": elev, "flexion": flexion, "pronation": rho - (d["knuckles"] if even else 0.0), "wrist_deviation": dev, "girdle": gp["x"].tolist(),
                "gh": (A @ gh).tolist(), "ejc": (A @ ejc).tolist(), "wjc": (A @ wjc).tolist(),
                "plane": math.degrees(math.atan2((T.T @ u_t)[0], (T.T @ u_t)[2]))}
        handle = self.grip.get(s, {}).get("handle_centre_hand")
        if handle is not None:
            info["handle"] = (A @ (wjc + H_t @ np.asarray(handle, float))).tolist()
            info["handle_axis"] = (A @ (H_t @ np.asarray(axis, float))).tolist()
        if even:
            info["turn_of_the_hand"] = tw
            if thumb is None:
                info["palm_yaw"] = palm_yaw
        return {k: v for k, v in world.items() if v is not None}, heads, info

    @staticmethod
    def _hand(f_t, palm_yaw, wrist_extension, axis):
        """(hand frame, thumb side before levelling, bend of the wrist towards the thumb) for a forearm direction; ``axis``: handle to be held level, or None.
        ``palm_yaw``: degrees, or the direction of the thumb side itself."""
        if np.ndim(palm_yaw):
            r = np.asarray(palm_yaw, float)
        else:
            y = math.radians(palm_yaw)
            r = np.array([-math.sin(y), 0.0, -math.cos(y)])      # thumb side
        r = unit(r - (r @ f_t) * f_t)
        palm = np.cross(r, f_t)                                  # palm normal of a right hand
        x = math.radians(wrist_extension)
        a_t = math.cos(x) * f_t - math.sin(x) * palm
        H_t = np.column_stack([a_t, r, np.cross(a_t, r)])
        dev = 0.0
        if axis is not None:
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
        return H_t, r, dev


def _wrap(a):
    return (a + 180.0) % 360.0 - 180.0


def _twist_sign(f, hp, r0):
    """+1 when a positive rotation about f moves the thumb side towards pronation."""
    return 1.0 if np.cross(f, r0) @ (-hp) > 0 else -1.0
