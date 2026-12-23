"""Constrained inverse kinematics for the arm chain, coupled to the shoulder girdle.

Per side, in ISB space (left side mirrored so one code path serves both):

1. guess the humerothoracic elevation (previous frame or 0);
2. drive clavicle and scapula from the girdle rules at that elevation;
3. read the glenohumeral centre from forward kinematics;
4. place the elbow on the circle of reachable elbows (two-bone IK), nearest the
   exercise's forearm preference (e.g. forearm vertical in a press);
5. orient the humerus so its epicondylar axis is the elbow's hinge axis (no
   varus/valgus), then the forearm about that hinge only;
6. pronate/supinate about the forearm axis to the requested palm direction,
   carried by the hand and half by the distal twist bone;
7. recompute the elevation and repeat until it settles (girdle coupling).

The grip point (dumbbell handle centre) is found from the curled fingers, so
the hand is placed by where the handle must be, not by the wrist.
"""
from __future__ import annotations

import math

import numpy as np

from .biomech import GirdleRules
from .contact import depths
from .isb import Frames, isb_basis
from .rotations import axis_angle, compose, euler_yxz, rotation_between, unit
from .skeleton import Skeleton

FINGERS = ("index", "middle", "ring", "pinky")
GRIP_CURL = {"01": 70.0, "02": 95.0, "03": 55.0}
THUMB_CURL = {"01": 15.0, "02": 35.0, "03": 30.0}


class ArmSolver:
    CONTACT_PARAMS = ("ST_internal_rotation", "ST_posterior_tilt", "SC_retraction")

    def __init__(self, skel: Skeleton, rules: GirdleRules | None = None, scapulothoracic_contact=True):
        self.skel = skel
        self.rules = rules or GirdleRules()
        self.contact = scapulothoracic_contact
        self._contact_tables = {}
        self.rest_pose = skel.fk({})
        self.side = {}
        for s in ("R", "L"):
            self.side[s] = self._prep(s)

    # ----------------------------------------------------------- set-up
    def _prep(self, s):
        sk, P = self.skel, self.rest_pose
        M = isb_basis(sk, s)
        F = Frames(sk, P, s)
        b = lambda base: sk.side_bone(base, s)
        H = lambda n: M @ P[n][:3, 3]
        gh, el, wr = H(b("upperarm")), H(b("forearm")), H(b("hand"))
        d = dict(M=M, F=F, Lu=float(np.linalg.norm(el - gh)), Lf=float(np.linalg.norm(wr - el)),
                 u_rest=unit(el - gh), f_rest=unit(wr - el),
                 epi_rest=unit(F.p["EL"] - F.p["EM"]), rad_rest=unit(F.p["RS"] - F.p["US"]),
                 sc0=euler_yxz(F.thorax.T @ F.clavicle), st0=euler_yxz(F.thorax.T @ F.scapula),
                 elev_rest=F.humerothoracic()["elevation"])
        # knuckle (flexion) axis of the fingers, ISB space, rest
        d["knuckle_axis"] = unit(H(b("index_01")) - H(b("pinky_01")))
        # grip point: centre of the curled middle finger's arc, in hand-rest coordinates
        curled = sk.fk(self._finger_basis(s, np.eye(3), P))
        pts = [M @ curled[n][:3, 3] for n in (b("middle_01"), b("middle_02"), b("middle_03"))]
        tip = M @ (curled[b("middle_03")][:3, 3] + curled[b("middle_03")][:3, 1] * sk.bones[b("middle_03")].length)
        centre, radius = _circle_centre(pts + [tip])
        d["grip_off_rest"] = centre - wr          # hand-rest offset, ISB space
        d["grip_radius"] = radius
        return d

    def _finger_basis(self, s, Qhand_isb, pose_now):
        """Basis for a cylindrical power grip: finger joints flexed toward the palm.

        Built in ISB space (left side mirrored) so both hands curl palm-ward: the palmar
        direction is finger direction x knuckle axis (index -> little finger) in that space.
        """
        sk = self.skel
        M = isb_basis(sk, s)
        b = lambda base: sk.side_bone(base, s)
        P = self.rest_pose
        H = lambda n: M @ P[n][:3, 3]
        k_isb = unit(H(b("index_01")) - H(b("pinky_01")))
        d_isb = unit(H(b("middle_01")) - H(b("hand")))
        palmar = unit(np.cross(d_isb, -k_isb))
        flex_axis = unit(np.cross(d_isb, palmar))             # rotating d about it moves d toward palmar
        thumb_axis = unit(flex_axis + 0.6 * d_isb)

        def basis_for(n, axis_isb, ang):
            Rw = M.T @ axis_angle(axis_isb, ang) @ M           # proper rotation in armature space
            rr = sk.bones[n].rest[:3, :3]
            return rr.T @ Rw @ rr

        basis = {}
        for f in FINGERS:
            for j, ang in GRIP_CURL.items():
                n = b(f"{f}_{j}")
                if n in sk.bones:
                    basis[n] = basis_for(n, flex_axis, ang)
        for j, ang in THUMB_CURL.items():
            n = b(f"thumb_{j}")
            if n in sk.bones:
                basis[n] = basis_for(n, thumb_axis, ang)
        return basis

    # ----------------------------------------------------------- girdle
    def girdle_rotations(self, s, elevation, correction=None):
        """World (armature) rotation deltas for clavicle and scapula at an HT elevation.

        ``correction``: optional small changes (deg) added to the rule values, keys as in
        the rule table (used by the scapulothoracic contact solver).
        """
        d = self.side[s]
        F, M = d["F"], d["M"]
        g1, g0 = self.rules.at(elevation), self.rules.at(d["elev_rest"])
        g = {k: g1[k] - g0[k] for k in g1}      # change from the model's own rest girdle
        if correction:
            for k, v in correction.items():
                g[k] += v
        a0, b0, c0 = d["sc0"]
        Rc = compose("yxz", [a0 - g["SC_retraction"], b0 - g["SC_elevation"], c0]) @ \
            axis_angle((0, 0, 1), g["SC_posterior_axial_rotation"])
        Qc = F.thorax @ Rc @ F.clavicle.T
        a0, b0, c0 = d["st0"]
        Rs = compose("yxz", [a0 + g["ST_internal_rotation"], b0 - g["ST_upward_rotation"],
                             c0 + g["ST_posterior_tilt"]])
        Qs = F.thorax @ Rs @ F.scapula.T
        return M.T @ Qc @ M, M.T @ Qs @ M, g

    # ------------------------------------------------- scapulothoracic contact
    def contact_correction(self, s, elevation):
        """Rule-table corrections that keep TS and AI on the thorax surface at this elevation.

        Solved once per model and side on a 2-degree elevation grid (the girdle depends on
        elevation only), each correction bounded to 90 % of the rule's tolerance, then
        interpolated. Returns {} when contact solving is off.
        """
        if not self.contact:
            return {}
        if s not in self._contact_tables:
            self._contact_tables[s] = self._build_contact_table(s)
        grid, table, _ = self._contact_tables[s]
        return {k: float(np.interp(elevation, grid, table[:, i])) for i, k in enumerate(self.CONTACT_PARAMS)}

    def _build_contact_table(self, s):
        d0 = depths(self.skel, self.girdle_pose(s, self.side[s]["elev_rest"], {})[2], s)
        target = np.array([d0["TS"], d0["AI"]])
        tol = np.array([self.rules.tol[k] for k in self.CONTACT_PARAMS]) * 0.9
        reg = 0.004 / tol                      # 4 mm of contact error ~ one tolerance of change
        grid = np.arange(0.0, 182.0, 2.0)
        k = len(self.CONTACT_PARAMS)
        table = np.zeros((len(grid), k))
        resid_out = np.zeros((len(grid), 2))
        c = np.zeros(k)

        def resid(cv, e):
            corr = dict(zip(self.CONTACT_PARAMS, cv))
            dd = depths(self.skel, self.girdle_pose(s, e, corr)[2], s)
            return np.array([dd["TS"], dd["AI"]]) - target

        for i, e in enumerate(grid):
            for _ in range(8):
                r = resid(c, e)
                J = np.zeros((2, k))
                for j in range(k):
                    h = np.zeros(k)
                    h[j] = 0.5
                    J[:, j] = (resid(c + h, e) - r) / 0.5
                Ja = np.vstack([J, np.diag(reg)])
                ra = np.concatenate([r, reg * c])
                step, *_ = np.linalg.lstsq(Ja, -ra, rcond=None)
                c = np.clip(c + step, -tol, tol)
                if np.linalg.norm(step) < 0.01:
                    break
            table[i] = c
        # smooth the table (the per-elevation solves are independent and can jitter),
        # then record the residual contact error of the smoothed corrections
        kern = np.array([1, 2, 3, 2, 1], float) / 9
        for j in range(k):
            padded = np.pad(table[:, j], 2, mode="edge")
            table[:, j] = np.convolve(padded, kern, mode="valid")
        for i, e in enumerate(grid):
            resid_out[i] = resid(table[i], e)
        return grid, table, resid_out

    def girdle_pose(self, s, elevation, correction=None):
        """World rotations + scapula head target (AC kept congruent) and the resulting pose.

        ``correction`` None: use the scapulothoracic contact solution; {} : rules only.
        """
        if correction is None:
            correction = self.contact_correction(s, elevation)
        sk = self.skel
        rest = self.rest_pose
        b = lambda base: sk.side_bone(base, s)
        Qc, Qs, g = self.girdle_rotations(s, elevation, correction)
        world = {b("clavicle"): Qc @ rest[b("clavicle")][:3, :3],
                 b("scapula"): Qs @ rest[b("scapula")][:3, :3]}
        pose_c = solve_pose(sk, {b("clavicle"): world[b("clavicle")]}, {})[1]
        acc = sk.landmark_world(pose_c, f"ACC_{s}")
        ac_local = sk.landmarks[f"AC_{s}"].local
        heads = {b("scapula"): acc - world[b("scapula")] @ ac_local}
        _, pose = solve_pose(sk, world, heads)
        return world, heads, pose, g

    # ----------------------------------------------------------- solve
    def solve_side(self, s, grip_target, forearm_pref, palm_radial_target=None,
                   elevation_guess=0.0, iterations=12, fixed_girdle=False, elbow_pole=None,
                   girdle_correction=None):
        """Pose one arm so the handle centre is at ``grip_target`` (armature space).

        ``forearm_pref``: preferred forearm direction (armature space), used for the
        elbow when no ``elbow_pole`` (armature point) is given.
        ``palm_radial_target``: direction (armature) the thumb side should face;
        defaults to medial (palms forward when the forearm is vertical).
        Returns (world rotations by bone, head targets by bone, info dict).
        """
        sk, d = self.skel, self.side[s]
        M = d["M"]
        b = lambda base: sk.side_bone(base, s)
        rest = self.rest_pose
        g_t = M @ np.asarray(grip_target, float)
        pref = unit(M @ np.asarray(forearm_pref, float))
        pole_isb = None if elbow_pole is None else M @ np.asarray(elbow_pole, float)
        rad_t = unit(M @ np.asarray(palm_radial_target, float)) if palm_radial_target is not None \
            else np.array([0.0, 0.0, -1.0])
        Yt = d["F"].thorax[:, 1]
        elev = elevation_guess
        info = {}
        for it in range(iterations):
            if fixed_girdle:
                world, heads = {}, {}
                pose, g = rest, {}
            else:
                world, heads, pose, g = self.girdle_pose(s, elev, girdle_correction)
            gh = M @ pose[b("upperarm")][:3, 3]
            # hand orientation depends on the forearm; iterate wrist <- grip
            # damped fixed point: near a straight arm the undamped update oscillates
            f_t = pref
            for _ in range(200):
                Qp = self._hand_delta(d, f_t, rad_t, None)
                wrist = g_t - Qp @ d["grip_off_rest"]
                pole = pole_isb if pole_isb is not None else wrist - pref * d["Lf"]
                elbow, reach = _two_bone(gh, wrist, d["Lu"], d["Lf"], pole)
                f_new = unit(wrist - elbow)
                if np.linalg.norm(f_new - f_t) < 1e-8:
                    f_t = f_new
                    break
                f_t = unit(0.5 * f_t + 0.5 * f_new)
            Qp = self._hand_delta(d, f_t, rad_t, None)
            wrist = g_t - Qp @ d["grip_off_rest"]
            elbow, reach = _two_bone(gh, wrist, d["Lu"], d["Lf"], pole)
            f_t = unit(wrist - elbow)
            u_t = unit(elbow - gh)
            k = np.cross(u_t, f_t)
            if np.linalg.norm(k) < 1e-6:      # straight arm: hinge axis from the preference plane
                k = np.cross(u_t, pref) if np.linalg.norm(np.cross(u_t, pref)) > 1e-6 else d["epi_rest"]
            k = unit(k)
            e_r = unit(d["epi_rest"] - (d["epi_rest"] @ d["u_rest"]) * d["u_rest"])
            Qh = np.column_stack([u_t, k, np.cross(u_t, k)]) @ \
                np.column_stack([d["u_rest"], e_r, np.cross(d["u_rest"], e_r)]).T
            Qf = rotation_between(Qh @ d["f_rest"], f_t) @ Qh
            Qp = self._hand_delta(d, f_t, rad_t, Qf)
            new_elev = math.degrees(math.acos(float(np.clip(-(u_t @ Yt), -1, 1))))
            info = dict(elevation=new_elev, reach=reach, gh=gh, elbow=elbow, wrist=wrist,
                        girdle=g, iterations=it + 1)
            if abs(new_elev - elev) < 0.005:
                elev = new_elev
                break
            elev = new_elev
        twist = _twist_angle(Qp @ np.linalg.inv(Qf), f_t)
        conj = lambda Q: M.T @ Q @ M
        world = dict(world)
        world.update({
            b("upperarm"): conj(Qh) @ rest[b("upperarm")][:3, :3],
            b("forearm"): conj(Qf) @ rest[b("forearm")][:3, :3],
            b("hand"): conj(Qp) @ rest[b("hand")][:3, :3],
        })
        tw1 = b("forearm_tw1")
        if tw1 in sk.bones:
            world[tw1] = conj(axis_angle(f_t, twist * 0.5) @ Qf) @ rest[tw1][:3, :3]
        info["pronation_from_rest"] = twist
        info["elbow_armature"] = M.T @ elbow
        return world, heads, info

    def _hand_delta(self, d, f_t, rad_t, Qf):
        if Qf is None:
            Qf = rotation_between(d["f_rest"], f_t)
        r0 = Qf @ d["rad_rest"]
        r0 = unit(r0 - (r0 @ f_t) * f_t)
        rt = rad_t - (rad_t @ f_t) * f_t
        if np.linalg.norm(rt) < 1e-6:
            return Qf
        rt = unit(rt)
        ang = math.degrees(math.atan2(np.cross(r0, rt) @ f_t, r0 @ rt))
        return axis_angle(f_t, ang) @ Qf

    def finger_world(self, s, hand_world_rot, pose_partial):
        """World rotations of the finger bones for the grip, given the hand's world rotation."""
        sk = self.skel
        rest = self.rest_pose
        b = lambda base: sk.side_bone(base, s)
        hand_delta = hand_world_rot @ rest[b("hand")][:3, :3].T
        basis = self._finger_basis(s, None, None)
        out = {}
        # finger world = hand delta @ (rest-chain finger world with curl)
        curled = sk.fk(basis)
        for n in basis:
            out[n] = hand_delta @ curled[n][:3, :3]
        for f in FINGERS:
            n = b(f"metacarpal_{f}")
            if n in sk.bones:
                out[n] = hand_delta @ rest[n][:3, :3]
        return out


def solve_pose(skel: Skeleton, world: dict, heads: dict):
    """Bases (4x4) and armature-space pose from target world rotations / head positions.

    Bones absent from ``world`` keep their rest-relative orientation (identity basis);
    bones in ``heads`` get a basis translation so their head lands on the target.
    """
    basis, pose = {}, {}
    for n in skel.order:
        bone = skel.bones[n]
        A = bone.rest.copy() if bone.parent is None else \
            pose[bone.parent] @ np.linalg.inv(skel.bones[bone.parent].rest) @ bone.rest
        B = np.eye(4)
        if n in world:
            B[:3, :3] = A[:3, :3].T @ world[n]
        if n in heads:
            B[:3, 3] = A[:3, :3].T @ (np.asarray(heads[n], float) - A[:3, 3])
        if n in world or n in heads:
            basis[n] = B
        pose[n] = A @ B
    return basis, pose


def _pose_from_world(skel: Skeleton, world: dict) -> dict:
    return solve_pose(skel, world, {})[1]


def bases_from_world(skel: Skeleton, world: dict, heads: dict | None = None) -> dict:
    return solve_pose(skel, world, heads or {})[0]


def _two_bone(a, target, l1, l2, pole):
    """Elbow position for a two-bone chain from ``a`` to ``target`` nearest ``pole``."""
    v = target - a
    D = float(np.linalg.norm(v))
    reach = "ok"
    lo, hi = abs(l1 - l2) + 1e-6, l1 + l2 - 1e-6
    if D > hi:
        reach = "clamped_far" if D > hi + 0.002 else "ok"
        D = hi
    elif D < lo:
        D, reach = lo, "clamped_near"
    dv = unit(v)
    x = (D * D + l1 * l1 - l2 * l2) / (2 * D)
    r = math.sqrt(max(l1 * l1 - x * x, 0.0))
    c = a + dv * x
    w = pole - c
    w = w - (w @ dv) * dv
    if np.linalg.norm(w) < 1e-9:
        w = np.cross(dv, [0, 0, 1.0])
    return c + unit(w) * r, reach


def _twist_angle(Q, axis):
    """Rotation angle of Q about ``axis`` (Q assumed a pure twist about it)."""
    axis = unit(axis)
    perp = np.cross(axis, [1.0, 0, 0])
    if np.linalg.norm(perp) < 1e-6:
        perp = np.cross(axis, [0, 1.0, 0])
    perp = unit(perp)
    q = Q @ perp
    q = q - (q @ axis) * axis
    return math.degrees(math.atan2(np.cross(perp, q) @ axis, perp @ q))


def _circle_centre(pts):
    """Least-squares circle centre/radius of points in their best-fit plane."""
    P = np.asarray(pts, float)
    c0 = P.mean(axis=0)
    _, _, vt = np.linalg.svd(P - c0)
    e1, e2 = vt[0], vt[1]
    xy = np.column_stack([(P - c0) @ e1, (P - c0) @ e2])
    A = np.column_stack([2 * xy, np.ones(len(xy))])
    bb = (xy ** 2).sum(axis=1)
    sol, *_ = np.linalg.lstsq(A, bb, rcond=None)
    cx, cy, k = sol
    r = math.sqrt(max(k + cx * cx + cy * cy, 0.0))
    return c0 + cx * e1 + cy * e2, r
