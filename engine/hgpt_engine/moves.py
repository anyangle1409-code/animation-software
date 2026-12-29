"""Exercise generation, schema 3: movements put together from modules, for any exercise done standing.

A key pose says what matters about the arms (direction of the upper arm or of the line from shoulder to hand, bend of the elbow, turn of the forearm, wrist),
about the body (:mod:`body`), or both. Everything else is solved: collarbone and shoulder blade (:mod:`girdle`), feet, knees and hips (:mod:`legs`), and where the pelvis has
to be so that nobody falls over (:mod:`balance`). There are no stored pose sequences: an exercise is a handful of numbers per key pose.

Between two key poses the upper arm takes the shortest turn from one direction to the other, all other values change evenly, and the timing is that of the
hand (or of the hips): half by the height it travels, half by the change of the joints, as in the press.

The press itself stays with :mod:`press` (its forearm is balanced under the load, which is another rule); the format of the result is the same.
"""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import numpy as np

from . import __version__, press
from .arm import carried
from .clearance import swing
from .body import FIELDS as BODY, BodyChain
from .exercise import EASINGS, ExerciseError
from .ik import solve_pose
from .press import ExerciseGenerator2, dumbbell_axes
from .rotations import axis_angle, to_quat_wxyz, unit
from .support import LyingBody
from .two_hands import BOTH
from .upper_back import UpperBack

SCHEMA = "hgpt.exercise/3"
ARM = ("elbow_flexion", "crease", "wrist_extension")
DIRECTION = (("elevation", "plane"), ("hand_elevation", "hand_plane"))    # of the upper arm, or of the line from the shoulder to the hand: one of the two,
FOREARM = ("lean_in", "lean_forward", "flare")                    # or, for a weight balanced over the elbow (every press), the forearm in the room as in :mod:`press`
HAND = ("palm", "handle_yaw")                                     # one of them


def validate(d):
    errs = []
    if d.get("schema") != SCHEMA:
        return [f"schema must be {SCHEMA!r}"]
    for k in ("id", "fps", "frame_count", "keyposes", "timeline", "modules"):
        if k not in d:
            errs.append(f"missing {k}")
    if errs:
        return errs
    m = d["modules"]
    if m.get("arms") not in ("trunk", "room"):
        errs.append("modules.arms must be 'trunk' or 'room': what the direction of the upper arm is counted from")
    if m.get("legs") not in ("fixed", "planted"):
        errs.append("modules.legs must be 'fixed' or 'planted'")
    if m.get("timing", "hand") not in ("hand", "hips"):
        errs.append("modules.timing must be 'hand' or 'hips'")
    if m.get("upper_back", "still") not in ("still", "with_arms"):
        errs.append("modules.upper_back must be 'still' or 'with_arms': whether the thoracic spine follows raised arms")
    hands = set()
    for n, k in d["keyposes"].items():
        for s in "RL":
            q = k.get("arms")
            q = q if isinstance(q, str) else (q or {}).get(s, (q or {}).get("both"))
            if q == "standing" or q == "hold" and d.get("hold") and m.get("arms") == "trunk":
                hands.add("palm")
                continue
            q = q if isinstance(q, dict) else {}
            pressed = any(f in q for f in FOREARM)
            miss = [f for f in ARM + (FOREARM if pressed else ()) if f not in q and not (pressed and f == "crease")]
            if pressed and m.get("arms") != "room":
                miss.append("modules.arms 'room': a balanced forearm is upright in the room")
            one = [f for f in HAND if f in q]
            hands |= set(one)
            if len(one) != 1:
                miss.append("either palm or handle_yaw")
            if sum(all(f in q for f in pair) for pair in DIRECTION) + pressed != 1:
                miss.append("either elevation and plane or hand_elevation and hand_plane")
            unknown = sorted(set(q) - set(ARM) - set(HAND) - set(FOREARM) - {f for pair in DIRECTION for f in pair})
            if miss or unknown:
                errs.append(f"keypose {n}.{s}: missing {miss}, unknown {unknown}")
        b = k.get("body", {})
        unknown = sorted(set(b) - set(BODY))
        if unknown:
            errs.append(f"keypose {n}.body: unknown {unknown}")
        if b and m.get("legs") != "planted":
            errs.append(f"keypose {n} moves the body, but modules.legs is 'fixed'")
    if len(hands) > 1:
        errs.append("all key poses must describe the hand the same way (palm or handle_yaw)")
    frame_ = 0
    for i, ph in enumerate(d["timeline"]):
        if ph["from"] != frame_:
            errs.append(f"timeline[{i}] starts at {ph['from']}, expected {frame_}")
        for key in ("start", "end"):
            if ph[key] not in d["keyposes"]:
                errs.append(f"timeline[{i}].{key} names unknown keypose {ph[key]!r}")
        frame_ = ph["to"] + 1
    if frame_ != d["frame_count"]:
        errs.append(f"timeline covers {frame_} frames, frame_count is {d['frame_count']}")
    return errs


def _turned(A, B, v):
    """The turn that lies ``v`` (0..1) of the shortest way from A to B."""
    R = B @ A.T
    c = float(np.clip((np.trace(R) - 1) / 2, -1, 1))
    w = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]])
    a = math.degrees(math.atan2(np.linalg.norm(w) / 2, c))
    return A if a < 1e-9 else axis_angle(unit(w), a * v) @ A


class ExerciseGenerator3(ExerciseGenerator2):
    def __init__(self, sk, definition, chain, followers=None, legs=None, balance=None, back=None, hold=None):
        """``legs``, ``balance``: only needed when the body moves; ``back``: skin of the trunk, for a body that lies on something (:mod:`support`)."""
        errs = validate(definition)
        if errs:
            raise ExerciseError("; ".join(errs))
        self.sk, self.d, self.chain, self.followers = sk, definition, chain, followers or {}
        self.m = {"timing": "hand", **definition["modules"]}
        self.body = None
        if self.m["legs"] == "planted":
            if legs is None or balance is None:
                raise ExerciseError("this exercise moves the legs: the generator needs the leg chain and the balance")
            if definition.get("support"):
                if back is None:
                    raise ExerciseError("this exercise is done lying: the generator needs the skin of the back")
                self.body = LyingBody(sk, legs, balance, definition["support"], back)
            else:
                self.body = BodyChain(sk, legs, balance)
        self.back = UpperBack(sk) if self.m.get("upper_back") == "with_arms" else None
        self.mass = {s: float(e.get("mass_kg", 0.0)) / (2 if e["hand"] == BOTH else 1) for e in definition.get("equipment", []) for s in ("RL" if e["hand"] == BOTH else e["hand"])}
        self.hold = hold
        if definition.get("hold"):
            if hold is None:
                raise ExerciseError("both hands carry one weight: the generator needs the solved hold (two_hands.GobletHold)")
            self.held = hold.solve()
            self.chain = copy.copy(chain)                        # the caller's chain keeps its own grip
            self.chain.grip = hold.grip
        self.body_mass = float(definition.get("body_mass_kg", 75.0))
        self.keys = {n: self._key(k) for n, k in definition["keyposes"].items()}
        self.paths, self._known = {}, {}
        self.swing = None                                        # (direction, degrees per frame) that keeps the dumbbells off the body (:mod:`clearance`)

    # ------------------------------------------------------------------ key poses
    def _key(self, k):
        body = {}
        if self.body:
            b = k.get("body", {})
            body = {f: self.body.standing[f] if b.get(f, "standing") == "standing" else float(b[f]) for f in BODY}
        arms = {}
        for _ in range(8 if self.back else 1):                   # the chest follows the arms, and the arms are set up from the chest: they settle within a few rounds
            lean = self._lean({"arms": arms, "body": body})
            for s in "RL":
                q = k["arms"] if isinstance(k["arms"], str) else k["arms"].get(s, k["arms"].get("both"))
                q = self.chain.standing(s) if q == "standing" else self.held[s] if q == "hold" else {f: float(v) for f, v in q.items()}
                hand = next(f for f in HAND if f in q)
                a = {"elbow_flexion": q["elbow_flexion"], hand: q[hand], "wrist_extension": q["wrist_extension"]}
                if "flare" in q:
                    arms[s] = self._balanced(s, {**a, **{f: q[f] for f in FOREARM}})
                    continue
                a["Q"] = self.chain.upper_arm(s, q["elevation"], q["plane"], q["crease"]) if "elevation" in q else self._hand_towards(s, a, q["hand_elevation"], q["hand_plane"], q["crease"], lean)
                arms[s] = a
        return {"arms": arms, "body": body}

    def _balanced(self, s, a):
        """The upper arm that belongs to a forearm balanced under its load."""
        return {**a, "Q": self.chain.press_turn(s, a["elbow_flexion"], a["lean_in"], a["lean_forward"], a["flare"])[0]} if "flare" in a else a

    def _bend(self, state):
        """Backward bend of the upper back that goes with the arms of this state, degrees."""
        return self.back.bend([self.chain.elevation_of(s, a["Q"]) for s, a in state["arms"].items()]) if self.back and state["arms"] else 0.0

    def _trunk(self, state):
        """Movement of trunk, neck and head from standing: {bone: 4x4}; the legs' part is left out."""
        body, bend = state["body"], self._bend(state)
        if body:
            return self.body.trunk(body["trunk_lean"], body["lumbar_flexion"], body["neck_extension"], extra=self.back.joints(bend) if bend else None)
        return self.back.movement(bend) if bend else {}

    def _lean(self, state):
        """Turn of the chest from standing."""
        return self._trunk(state).get("spine_03", np.eye(4))[:3, :3]

    def _hand_towards(self, s, a, elevation, plane, crease, lean):
        """The upper arm's turn for which the line from the shoulder to the hand (to what it holds) has the given direction; a loaded arm that hangs has it plumb."""
        M = self.chain.side[s]["M"]
        way = lambda e, p: np.array([math.sin(math.radians(e)) * math.sin(math.radians(p)), -math.cos(math.radians(e)), math.sin(math.radians(e)) * math.cos(math.radians(p))])
        want = way(elevation, plane)
        v = want.copy()
        for _ in range(60):
            v = unit(v)
            Q = self.chain.upper_arm(s, math.degrees(math.acos(float(np.clip(-v[1], -1, 1)))), math.degrees(math.atan2(v[0], v[2])), crease)
            info = self._arm(s, {**a, "Q": Q}, lean)[2]
            line = M @ (np.asarray(info.get("handle", info["wjc"])) - info["gh"])
            off = want - unit(line if self.m["arms"] == "trunk" else M @ lean @ M.T @ line)
            if np.linalg.norm(off) < 1e-9:
                break
            v = v + off
        else:
            raise ExerciseError(f"no upper arm found for a hand at elevation {elevation}, plane {plane} ({s})")
        return Q

    def _arm(self, s, q, lean, way=0.0):
        M = self.chain.side[s]["M"]
        Qh = (M @ lean @ M.T).T @ q["Q"] if self.m["arms"] == "room" else q["Q"]
        return self.chain.follow(s, Qh, q["elbow_flexion"], wrist_extension=q["wrist_extension"], way=way, room=lean, **{k: q[k] for k in HAND if k in q})

    def _to_weight(self, s, a, lean):
        """From the shoulder to what the hand holds, in the axes in which the upper arm's turn is written."""
        i, M = self._arm(s, a, lean)[2], self.chain.side[s]["M"]
        line = np.asarray(i.get("handle", i["wjc"])) - i["gh"]
        return M @ (line if self.m["arms"] == "trunk" else lean @ line)

    def arm_axes(self, s):
        """Leads a direction of the room into those axes, for the frame solved last."""
        return self.chain.side[s]["M"] @ (self._chest.T if self.m["arms"] == "trunk" else np.eye(3))

    def between(self, a, b, v):
        A, B = self.keys[a], self.keys[b]
        mix = lambda p, q: {f: _turned(p[f], q[f], v) if f == "Q" else p[f] + (q[f] - p[f]) * v for f in p}
        return {"arms": {s: self._balanced(s, mix(A["arms"][s], B["arms"][s])) for s in "RL"}, "body": mix(A["body"], B["body"])}

    # ------------------------------------------------------------------ one pose
    def assemble(self, state, way=0.0):
        """(world rotations, heads, report, trunk's movement) of the complete body for one state."""
        lean = self._lean(state)
        arms = {s: self._arm(s, state["arms"][s], lean, way) for s in "RL"}
        info = {s: arms[s][2] for s in "RL"}

        def with_arms(world, heads, D):
            world, heads = dict(world), dict(heads)
            for a in arms.values():
                w, h, _ = carried(*a, D)
                world.update(w)
                heads.update(h)
            return world, heads
        D, report = np.eye(4), None
        if self.body:
            loads = [(self.mass[s] / self.body_mass, lambda T, s=s: T[:3, :3] @ np.asarray(info[s].get("handle", info[s]["wjc"]), float) + T[:3, 3]) for s in self.mass if self.mass[s]]
            bend = self._bend(state)
            world, heads, B, report = self.body.solve(state["body"], lambda w, h, T: solve_pose(self.sk, *with_arms(w, h, T))[1], loads, extra=self.back.joints(bend) if bend else None)
            D = B["spine_03"]
        else:
            B = self._trunk(state)
            world, heads, D = {b: T[:3, :3] @ self.chain.rest[b][:3, :3] for b, T in B.items()}, {}, B.get("spine_03", D)
        if self.back:
            report = {**(report or {}), "upper_back": self._bend(state)}
        world, heads = with_arms(world, heads, D)
        for s in "RL":                                           # points and directions of the report belong to the room
            info[s] = {**carried({}, {}, info[s], D)[2], "spec": {k: float(v) for k, v in state["arms"][s].items() if k != "Q"}}
        return world, heads, info, D, report

    # ------------------------------------------------------------------ timing
    def _travel(self, a, b, v):
        _, _, info, _, report = self.assemble(self.between(a, b, v))
        up = np.asarray(self.sk.up, float)
        if self.m["timing"] == "hips":
            return -report["hips_down_mm"] / 1000
        return float(np.mean([np.asarray(info[s].get("handle", info[s]["wjc"])) @ up for s in "RL"]))

    def progress(self, a, b, tau, n=41):
        """From the share of the time to the share of the way between two key poses."""
        if (b, a) in self.paths:                                 # the way back is the same path
            t, u = self.paths[b, a]
            return 1 - float(np.interp(1 - tau, t, u))
        if (a, b) not in self.paths:
            u = np.linspace(0, 1, n)
            h = np.array([self._travel(a, b, v) for v in u])
            if abs(h[-1] - h[0]) < 1e-4:
                t = u
            else:
                t = (h - h[0]) / (h[-1] - h[0])
                if np.any(np.diff(t) <= 0):
                    raise ExerciseError(f"the {'hips do' if self.m['timing'] == 'hips' else 'hand does'} not travel steadily from {a} to {b}")
            self.paths[a, b] = (0.5 * t + 0.5 * u, u)
        t, u = self.paths[a, b]
        return float(np.interp(tau, t, u))

    def way_at(self, frame):
        if not getattr(self.chain.girdle, "load", 0):
            return 0.0
        tl = self.d["timeline"]
        ph, _ = self.phase_at(frame)
        i = tl.index(ph)

        def direction(q):
            return 0 if q["start"] == q["end"] else (1 if self._travel(q["start"], q["end"], 1.0) > self._travel(q["start"], q["end"], 0.0) else -1)
        d = direction(ph)
        if d:
            return 0.0 if d > 0 else 1.0
        before = next(x for x in (direction(tl[(i - k) % len(tl)]) for k in range(1, len(tl) + 1)) if x)
        after = next(x for x in (direction(tl[(i + k) % len(tl)]) for k in range(1, len(tl) + 1)) if x)
        a, b = (0.0 if x > 0 else 1.0 for x in (before, after))
        return a + (b - a) * EASINGS["minimum_jerk"]((frame - ph["from"] + 1) / (ph["to"] - ph["from"] + 2))

    # ------------------------------------------------------------------ frames
    def solve_frame(self, frame_no):
        ph, tau = self.phase_at(frame_no)
        a, b = ph["start"], ph["end"]
        v, way = 0.0 if a == b else self.progress(a, b, tau), self.way_at(frame_no)
        if (b, a) in self.paths or v == 1:                       # one name for the same moment, whether the way there or back leads through it
            a, b, v = b, a, 1 - v
        out = (self.swing[0], float(self.swing[1][frame_no])) if self.swing else (0, 0.0)
        key = (a, None if v == 0 else b, round(v, 12), round(way, 12), out)
        if key not in self._known:
            state = self.between(a, b, v)
            if out[1] > 0:
                state["arms"] = {s: {**q, "Q": swing(q["Q"], self._to_weight(s, q, self._lean(state)), *out)} for s, q in state["arms"].items()}
            self._known[key] = self._solved(state, way)
        basis, info, self._chest = self._known[key]
        return dict(basis), {"frame": frame_no, "phase": ph.get("name", ""), **info}

    def _solved(self, state, way):
        world, heads, info, D, report = self.assemble(state, way)
        basis, _ = solve_pose(self.sk, world, heads)
        for s in "RL":
            if s in self.mass:                                   # an empty hand stays as the model holds it
                for n, B in self.chain.grip.get(s, {}).get("finger_basis", {}).items():
                    basis[n] = np.asarray(B, float)
        if self.followers:
            pose, inv, rest = self.sk.fk(basis), np.linalg.inv, self.chain.rest
            for h, e in self.followers.items():
                bone = self.sk.bones[h]
                A = pose[bone.parent] @ inv(self.sk.bones[bone.parent].rest) @ bone.rest
                basis[h] = inv(A) @ (pose[e] @ inv(rest[e]) @ rest[h])
        return basis, {**info, **({"body": report} if report else {})}, D[:3, :3]

    def generate(self):
        m = super().generate()
        m["modules"], m["checks"] = self.m, self.d.get("checks", {})
        if self.d.get("hold"):
            e = next(q for q in self.d["equipment"] if q["hand"] == BOTH)
            m["equipment"] = {BOTH: {"definition": e, "frames": self.hold.track([self.sk.fk(self.solve_frame(f)[0]) for f in range(self.d["frame_count"])])}}
            m["hold"] = {**self.d["hold"], "solved": self.hold.record}
        if self.d.get("support"):
            o, R = self.body.place()
            m["support"] = {"definition": self.d["support"], "origin": o.tolist(), "rotation": to_quat_wxyz(R), "how_it_lies": self.body.contact}
        return m


def load_definition(path):
    """An exercise file of any schema, read and checked."""
    d = json.loads(Path(path).read_text())
    if d.get("schema") != SCHEMA:
        return press.load_definition(path)
    errs = validate(d)
    if errs:
        raise ExerciseError(f"{path}: " + "; ".join(errs))
    return d


def generator(sk, definition, chain, followers=None, legs=None, balance=None, back=None, hold=None):
    """The generator that an exercise file asks for."""
    if definition.get("schema") == SCHEMA:
        return ExerciseGenerator3(sk, definition, chain, followers, legs, balance, back, hold)
    return ExerciseGenerator2(sk, definition, chain, followers)
