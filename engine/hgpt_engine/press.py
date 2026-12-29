"""Exercise generation, schema 2: forearm-led movements solved through the calibrated arm chain.

``ExerciseGenerator2`` turns a definition into the same motion format as v0.2 (``hgpt.motion/1``), so every
later stage (evaluation, verification, export) reads v0.2 and v0.3 motions alike.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import __version__
from .arm import carried
from .exercise import EASINGS, ExerciseError
from .ik import solve_pose
from .rotations import to_quat_wxyz, unit
from .upper_back import UpperBack

SCHEMA = "hgpt.exercise/2"
FIELDS = ("elbow_flexion", "forearm_lean_in", "forearm_lean_forward", "elbow_flare", "palm_yaw", "wrist_extension")


def fields_of(d):
    """What a key pose says about an arm. Since v0.4 it may give the direction of the handle seen from above instead of the palm's."""
    held = any("handle_yaw" in q for k in d.get("keyposes", {}).values() for q in k.values() if isinstance(q, dict))
    return tuple("handle_yaw" if f == "palm_yaw" and held else f for f in FIELDS)


def validate_definition(d):
    errs = []
    if d.get("schema") != SCHEMA:
        return [f"schema must be {SCHEMA!r}"]
    for k in ("id", "fps", "frame_count", "keyposes", "timeline", "drive"):
        if k not in d:
            errs.append(f"missing {k}")
    if errs:
        return errs
    if d["drive"] != "forearm_led":
        errs.append(f"drive {d['drive']!r} is not implemented")
    if d.get("modules", {}).get("upper_back", "still") not in ("still", "with_arms"):
        errs.append("modules.upper_back must be 'still' or 'with_arms'")
    for n, k in d["keyposes"].items():
        for s in ("R", "L"):
            q = k.get(s, k.get("both"))
            miss = [f for f in fields_of(d) if q is None or f not in q]
            if miss:
                errs.append(f"keypose {n}.{s} missing {miss}")
    frame = 0
    for i, ph in enumerate(d["timeline"]):
        if ph["from"] != frame:
            errs.append(f"timeline[{i}] starts at {ph['from']}, expected {frame}")
        for key in ("start", "end"):
            if ph[key] not in d["keyposes"]:
                errs.append(f"timeline[{i}].{key} names unknown keypose {ph[key]!r}")
        frame = ph["to"] + 1
    if frame != d["frame_count"]:
        errs.append(f"timeline covers {frame} frames, frame_count is {d['frame_count']}")
    return errs


def load_definition(path):
    d = json.loads(Path(path).read_text())
    errs = validate_definition(d)
    if errs:
        raise ExerciseError("; ".join(errs))
    return d


def dumbbell_axes(axis, up):
    """Orientation of a dumbbell whose heads stand level: columns are its local x, y (up) and z (along the handle)."""
    z = unit(np.asarray(axis, float))
    y = np.asarray(up, float) - (np.asarray(up, float) @ z) * z
    y = unit(y)
    return np.column_stack([np.cross(y, z), y, z])


class ExerciseGenerator2:
    def __init__(self, sk, definition, chain, followers=None):
        """``followers``: {helper bone: engine bone} from the adapter; each helper gets the engine bone's rigid motion once."""
        self.sk, self.d, self.chain = sk, definition, chain
        self.fields = fields_of(definition)
        self.followers = followers or {}
        self.back = UpperBack(sk) if definition.get("modules", {}).get("upper_back") == "with_arms" else None
        self.paths, self._lines = {}, {}

    def _spec(self, name, s):
        k = self.d["keyposes"][name]
        q = np.array([float(k.get(s, k.get("both"))[f]) for f in self.fields])
        return q if "upper_arm_forward_max" not in k else self._in_line(name, s, q, float(k["upper_arm_forward_max"]))

    def _in_line(self, name, s, q, most, reach=45.0):
        """The key pose with the elbow brought over the shoulder: the upper arm leans at most ``most`` degrees forward of upright, seen from the side.

        Elbows differ: with a larger carrying angle or a hinge set at a slant the same bend and the same turn push one person's elbow centimetres in front of the
        shoulder and leave another's above it. The arm is turned outwards about its length (``elbow_flare``) as far as this person needs; the forearm keeps its direction."""
        if (name, s) not in self._lines:
            flare = self.fields.index("elbow_flare")

            def lean(turn):
                p = q.copy()
                p[flare] -= turn
                u = self.chain.press_turn(s, *p[:4])[0] @ self.chain.side[s]["u"]
                return float(np.degrees(np.arctan2(u[0], u[1])))
            turn = 0.0
            if lean(0.0) > most:
                a, b = 0.0, next((t for t in np.arange(1.0, reach + 1) if lean(t) <= most), None)
                if b is None:
                    raise ExerciseError(f"{name}.{s}: the upper arm leans {lean(0.0):.1f} deg forward and no turn up to {reach:g} deg brings it to {most:g}")
                a = b - 1
                for _ in range(30):
                    m = 0.5 * (a + b)
                    a, b = (a, m) if lean(m) <= most else (m, b)
                turn = b
            self._lines[name, s] = turn
        p = q.copy()
        p[self.fields.index("elbow_flare")] -= self._lines[name, s]
        return p

    def _pose(self, s, q, way=0.0, room=None):
        kw = dict(zip(("flexion", "lean_in", "lean_forward", "flare", "handle_yaw" if "handle_yaw" in self.fields else "palm_yaw", "wrist_extension"), q))
        return self.chain.pose(s, **kw, **({"way": way} if way else {}), **({} if room is None else {"room": room}))

    def _both(self, q, way=0.0):
        """Both arms for the values ``q`` ({side: values}) on a chest that follows them: (world rotations, heads, report); everything as the room sees it."""
        bend, B = 0.0, {}
        if self.back:
            bend = self.back.bend([self.chain.elevation_of(s, self.chain.press_turn(s, *q[s][:4])[0]) for s in "RL"])
            B = self.back.movement(bend)
        D = B.get("spine_03")
        world, heads, info = {b: T[:3, :3] @ self.chain.rest[b][:3, :3] for b, T in B.items()}, {}, {}
        for s in "RL":
            a = self._pose(s, q[s], way, None if D is None else D[:3, :3])
            w, h, i = a if D is None else carried(*a, D)
            world.update(w)
            heads.update(h)
            info[s] = {**i, "spec": dict(zip(self.fields, np.asarray(q[s], float).tolist()))}
        if self.back:
            info["body"] = {"upper_back": bend}
        return world, heads, info

    def _height(self, info):
        return (info.get("handle") or info["wjc"])[int(np.argmax(np.abs(self.sk.up)))]

    def _path(self, a, b, s, n=81):
        """Monotone map from progress to key-pose fraction for one side.

        Progress is half dumbbell height, half joint angle: near a straight elbow the height hardly changes with
        the joint, so timing by height alone makes the elbow snap; timing by joint alone makes the weight stall.
        """
        key = (a, b, s)
        if key not in self.paths:
            u = np.linspace(0, 1, n)
            q0, q1 = ({r: self._spec(k, r) for r in "RL"} for k in (a, b))
            h = np.array([self._height(self._both({r: q0[r] + (q1[r] - q0[r]) * v for r in "RL"})[2][s]) for v in u])
            t = (h - h[0]) / (h[-1] - h[0])
            if np.any(np.diff(t) <= 0):
                raise ExerciseError(f"the hand does not travel monotonically from {a} to {b} ({s})")
            t = 0.5 * t + 0.5 * u
            self.paths[key] = (t, u)
        return self.paths[key]

    def phase_at(self, frame):
        for ph in self.d["timeline"]:
            if ph["from"] - 1e-9 <= frame <= ph["to"] + 1e-9:
                n = ph["to"] - ph["from"]
                t = 0.0 if n == 0 or ph["start"] == ph["end"] else (frame - ph["from"]) / n
                return ph, EASINGS[ph.get("easing", "minimum_jerk")](t)
        # between two phases (sub-frame sampling): the hold value of the nearer end
        for a, b in zip(self.d["timeline"][:-1], self.d["timeline"][1:]):
            if a["to"] < frame < b["from"]:
                return (a, 1.0 if a["start"] != a["end"] else 0.0)
        raise ExerciseError(f"frame {frame} outside the timeline")

    def way_at(self, frame):
        """0 while the weight is raised, 1 while it is lowered, and softly from one to the other while it is held. A loop: the last phase leads to the first."""
        if not getattr(self.chain.girdle, "load", 0):
            return 0.0
        tl = self.d["timeline"]
        ph, tau = self.phase_at(frame)
        i = tl.index(ph)

        def direction(q):                                        # +1 up, -1 down, 0 held
            if q["start"] == q["end"]:
                return 0
            a, b = (self._height(self._pose("R", self._spec(q[k], "R"))[2]) for k in ("start", "end"))
            return 1 if b > a else -1
        d = direction(ph)
        if d:
            return 0.0 if d > 0 else 1.0
        before = next(x for x in (direction(tl[(i - k) % len(tl)]) for k in range(1, len(tl) + 1)) if x)
        after = next(x for x in (direction(tl[(i + k) % len(tl)]) for k in range(1, len(tl) + 1)) if x)
        a, b = (0.0 if x > 0 else 1.0 for x in (before, after))
        n = ph["to"] - ph["from"] + 2                            # the hold with its two neighbours
        return a + (b - a) * EASINGS["minimum_jerk"]((frame - ph["from"] + 1) / n)

    def solve_frame(self, frame):
        ph, tau = self.phase_at(frame)
        way = self.way_at(frame)
        values = {}
        for s in ("R", "L"):
            a, b = ph["start"], ph["end"]
            if a == b:
                q = self._spec(a, s)
            else:
                key = (a, b) if (b, a, s) not in self.paths else None
                if key:
                    t, u = self._path(a, b, s)
                    v = float(np.interp(tau, t, u))
                else:                                            # the way back is the same path
                    t, u = self.paths[(b, a, s)]
                    v = 1 - float(np.interp(1 - tau, t, u))
                q = self._spec(a, s) + (self._spec(b, s) - self._spec(a, s)) * v
            values[s] = q
        world, heads, info = self._both(values, way)
        info = {"frame": frame, "phase": ph.get("name", ""), **info}
        basis, pose = solve_pose(self.sk, world, heads)
        rest = self.chain.rest
        for s in ("R", "L"):
            for n, B in self.chain.grip.get(s, {}).get("finger_basis", {}).items():
                basis[n] = np.asarray(B, float)
        if self.followers:
            from numpy.linalg import inv
            pose = self.sk.fk(basis)
            for h, e in self.followers.items():
                D = pose[e] @ inv(rest[e])                       # rigid motion of the engine bone from rest
                bone = self.sk.bones[h]
                A = pose[bone.parent] @ inv(self.sk.bones[bone.parent].rest) @ bone.rest
                basis[h] = inv(A) @ (D @ rest[h])
        return basis, info

    def generate(self):
        frames, infos, eq = [], [], {e["hand"]: [] for e in self.d.get("equipment", []) if e["hand"] in ("R", "L")}
        cache = {}                                               # orientation of each dumbbell in its hand, fixed at the first frame
        for f in range(self.d["frame_count"]):
            basis, info = self.solve_frame(f)
            frames.append({"rot": {n: to_quat_wxyz(B[:3, :3]) for n, B in basis.items()},
                           "loc": {n: B[:3, 3].tolist() for n, B in basis.items()
                                   if B.shape == (4, 4) and np.linalg.norm(B[:3, 3]) > 1e-9}})
            pose = self.sk.fk(basis)
            for s in eq:                                         # the dumbbell is held: it turns with the hand, never inside it
                i = info[s]
                c, a = i.get("handle", i["wjc"]), i.get("handle_axis", [1.0, 0, 0])
                H = pose[self.sk.side_bone("hand", s)][:3, :3]
                if s not in cache:
                    cache[s] = H.T @ dumbbell_axes(a, self.sk.up)
                eq[s].append({"centre": c, "axis": a, "rotation": to_quat_wxyz(H @ cache[s])})
            infos.append(info)
        turn = {"forearm_turn": dict(self.chain.twist_share)} if isinstance(self.chain.twist_share, dict) else {}
        more = {"modules": self.d["modules"], "checks": self.d.get("checks", {})} if "modules" in self.d else {}
        return {"format": "hgpt.motion/1", "engine_version": __version__, **turn, **more, "exercise": self.d["id"],
                "exercise_version": self.d.get("version"), "skeleton": self.sk.name, "fps": self.d["fps"],
                "frame_count": self.d["frame_count"],
                "basis_convention": "Blender pose-bone matrix_basis: rot = rotation_quaternion (w,x,y,z), loc = location (bone-local, metres); bones not listed are at rest",
                "frames": frames,
                "equipment": {e["hand"]: {"definition": e, "frames": eq[e["hand"]]} for e in self.d.get("equipment", []) if e["hand"] in eq},
                "solver": infos}
