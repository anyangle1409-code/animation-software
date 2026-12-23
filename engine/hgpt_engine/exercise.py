"""Layer 5 - exercise motion: JSON definitions -> per-frame skeleton poses.

An exercise definition is model independent. Key poses are given in joint
terms (humerothoracic plane/elevation, elbow flexion, forearm preference); the
engine turns each key pose into a handle position *on the current model*, then
moves the handle between key poses along a path with minimum-jerk timing and
solves the arm chain at every frame with the girdle-coupled IK. So a taller
or shorter model gets the same joint pattern, not the same coordinates.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from . import __version__
from .equipment import Dumbbell
from .ik import ArmSolver, solve_pose
from .isb import isb_basis
from .rotations import axis_angle, to_quat_wxyz, unit

SCHEMA_VERSION = "hgpt.exercise/1"
EASINGS = {
    "minimum_jerk": lambda t: 10 * t ** 3 - 15 * t ** 4 + 6 * t ** 5,
    "linear": lambda t: t,
    "hold": lambda t: 0.0,
}


class ExerciseError(ValueError):
    pass


def validate_definition(d: dict) -> list[str]:
    """Structural validation; returns a list of problems (empty = valid)."""
    errs = []
    if d.get("schema") != SCHEMA_VERSION:
        errs.append(f"schema must be {SCHEMA_VERSION!r}")
    for k in ("id", "fps", "frame_count", "keyposes", "timeline"):
        if k not in d:
            errs.append(f"missing {k}")
    if errs:
        return errs
    if not (1 <= d["fps"] <= 120):
        errs.append("fps out of range")
    kp = d["keyposes"]
    for name, k in kp.items():
        for side in ("R", "L"):
            if side not in k:
                errs.append(f"keypose {name} missing side {side}")
                continue
            for f in ("plane_of_elevation", "elevation", "elbow_flexion"):
                if f not in k[side]:
                    errs.append(f"keypose {name}.{side} missing {f}")
    frame = 0
    for i, ph in enumerate(d["timeline"]):
        if ph.get("from") != frame:
            errs.append(f"timeline[{i}] starts at {ph.get('from')}, expected {frame}")
        if ph.get("to", -1) < ph.get("from", 0):
            errs.append(f"timeline[{i}] ends before it starts")
        for key in ("start", "end"):
            if ph.get(key) not in kp:
                errs.append(f"timeline[{i}].{key} names unknown keypose {ph.get(key)!r}")
        if ph.get("easing", "minimum_jerk") not in EASINGS:
            errs.append(f"timeline[{i}] unknown easing")
        frame = ph.get("to", frame) + 1
    if frame != d["frame_count"]:
        errs.append(f"timeline covers {frame} frames, frame_count is {d['frame_count']}")
    return errs


def load_definition(path) -> dict:
    d = json.loads(Path(path).read_text())
    errs = validate_definition(d)
    if errs:
        raise ExerciseError("; ".join(errs))
    return d


class ExerciseGenerator:
    def __init__(self, skel, definition: dict, solver: ArmSolver | None = None):
        self.skel = skel
        self.d = definition
        self.solver = solver or ArmSolver(skel)
        self.dumbbells = {e["hand"]: Dumbbell.from_def(e) for e in definition.get("equipment", [])
                          if e.get("type") == "dumbbell"}
        self.grips = {name: {s: self.keypose_grip(s, k[s]) for s in ("R", "L")}
                      for name, k in definition["keyposes"].items()}

    # ---- key pose (joint terms) -> handle position on this model -------------
    def keypose_grip(self, s, k):
        sv = self.solver
        d = sv.side[s]
        M = d["M"]
        F = d["F"]
        elev, plane = float(k["elevation"]), float(k["plane_of_elevation"])
        sk = self.skel
        b = lambda base: sk.side_bone(base, s)
        _, _, pose, _ = sv.girdle_pose(s, elev)
        gh = M @ pose[b("upperarm")][:3, 3]
        T = F.thorax
        e, p = math.radians(elev), math.radians(plane)
        u = T @ np.array([math.sin(e) * math.sin(p), -math.cos(e), math.sin(e) * math.cos(p)])
        elbow = gh + u * d["Lu"]
        pref = unit(M @ self._pref_vector(k))
        # forearm in the plane of (u, pref), at the requested flexion from u
        w = pref - (pref @ u) * u
        w = unit(w) if np.linalg.norm(w) > 1e-6 else unit(np.cross(u, T[:, 0]))
        fl = math.radians(float(k["elbow_flexion"]))
        f = unit(math.cos(fl) * u + math.sin(fl) * w)
        wrist = elbow + f * d["Lf"]
        rad = self._radial_target(s, k)
        Qp = sv._hand_delta(d, f, unit(M @ rad), None)
        return {"grip": M.T @ (wrist + Qp @ d["grip_off_rest"]), "elbow": M.T @ elbow}

    def _pref_vector(self, k):
        pref = k.get("forearm_preference", "vertical_up")
        if pref == "vertical_up":
            return self.skel.up
        if pref == "vertical_down":
            return -self.skel.up
        return np.asarray(pref, float)

    def _radial_target(self, s, k):
        palm = k.get("palm", "forward")
        lat = self.skel.anatomical_right if s == "R" else -self.skel.anatomical_right
        if palm == "forward":       # palms forward: thumbs medial
            return -lat
        if palm == "neutral":       # palms facing each other: thumbs forward
            return self.skel.forward
        if palm == "backward":
            return lat
        return np.asarray(palm, float)

    # ---- timeline -------------------------------------------------------------
    def phase_at(self, frame):
        for ph in self.d["timeline"]:
            if ph["from"] <= frame <= ph["to"]:
                n = ph["to"] - ph["from"]
                t = 1.0 if n == 0 else (frame - ph["from"]) / n
                if ph["start"] == ph["end"]:
                    t = 0.0
                return ph, EASINGS[ph.get("easing", "minimum_jerk")](t)
        raise ExerciseError(f"frame {frame} outside the timeline")

    def generate(self):
        sk, sv = self.skel, self.solver
        frames, eq, info_all = [], {s: [] for s in self.dumbbells}, []
        elev_prev = {"R": 0.0, "L": 0.0}
        for f in range(self.d["frame_count"]):
            ph, t = self.phase_at(f)
            world, heads, finfo = {}, {}, {"frame": f, "phase": ph.get("name", "")}
            for s in ("R", "L"):
                k0, k1 = self.d["keyposes"][ph["start"]][s], self.d["keyposes"][ph["end"]][s]
                G0, G1 = self.grips[ph["start"]][s], self.grips[ph["end"]][s]
                g = (1 - t) * G0["grip"] + t * G1["grip"]
                pole = (1 - t) * G0["elbow"] + t * G1["elbow"]
                pref = unit((1 - t) * self._pref_vector(k0) + t * self._pref_vector(k1))
                rad = unit((1 - t) * self._radial_target(s, k0) + t * self._radial_target(s, k1))
                w, hd, info = sv.solve_side(s, g, pref, rad, elevation_guess=elev_prev[s], elbow_pole=pole)
                elev_prev[s] = info["elevation"]
                world.update(w)
                heads.update(hd)
                if self.d.get("grip", "power") == "power":
                    world.update(sv.finger_world(s, w[sk.side_bone("hand", s)], None))
                finfo[s] = {"elevation": info["elevation"], "reach": info["reach"],
                            "pronation_from_rest": info["pronation_from_rest"],
                            "iterations": info["iterations"], "grip_target": g.tolist()}
            basis, pose = solve_pose(sk, world, heads)
            frames.append({"rot": {n: to_quat_wxyz(B[:3, :3]) for n, B in basis.items()},
                           "loc": {n: B[:3, 3].tolist() for n, B in basis.items()
                                   if np.linalg.norm(B[:3, 3]) > 1e-9}})
            for s, db in self.dumbbells.items():
                c, axis = self.handle(s, pose)
                eq[s].append({"centre": c.tolist(), "axis": axis.tolist()})
            info_all.append(finfo)
        return {
            "format": "hgpt.motion/1",
            "engine_version": __version__,
            "exercise": self.d["id"],
            "exercise_version": self.d.get("version"),
            "skeleton": sk.name,
            "fps": self.d["fps"],
            "frame_count": self.d["frame_count"],
            "basis_convention": "Blender pose-bone matrix_basis: rot = rotation_quaternion (w,x,y,z), loc = location (bone-local, metres); bones not listed are at rest",
            "frames": frames,
            "equipment": {s: {"definition": vars(db), "frames": eq[s]} for s, db in self.dumbbells.items()},
            "solver": info_all,
        }

    def handle(self, s, pose):
        """Handle centre and axis (armature space) from the posed hand."""
        sv, sk = self.solver, self.skel
        d = sv.side[s]
        M = d["M"]
        hand = sk.side_bone("hand", s)
        Q = pose[hand][:3, :3] @ sv.rest_pose[hand][:3, :3].T
        wr = pose[hand][:3, 3]
        c = wr + Q @ (M.T @ d["grip_off_rest"])
        axis = Q @ (M.T @ d["knuckle_axis"])
        return c, unit(axis)


def poses_from_motion(skel, motion) -> list[dict]:
    from .rotations import from_quat_wxyz
    out = []
    for fr in motion["frames"]:
        basis = {}
        for n, q in fr["rot"].items():
            B = np.eye(4)
            B[:3, :3] = from_quat_wxyz(q)
            basis[n] = B
        for n, t in fr.get("loc", {}).items():
            basis.setdefault(n, np.eye(4))[:3, 3] = t
        out.append(skel.fk(basis))
    return out
