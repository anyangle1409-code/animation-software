"""Where does the depth of the shoulder blade's lower corner that v0.2 reported come from? Four suspects are exchanged one by one, in every combination.

    python3 tools/attribute_girdle.py OLD_PROFILE.json NEW_PROFILE.json OLD_MOTION.json OUT.json [--workers 4]

    landmarks   v0.2: fixed offsets from the bones          v0.3: calibrated on the model's surface, independent of the bones
    reference   v0.2: the back SKIN of the standing model   v0.3: rib-cage model that does not follow the skin
    rules       v0.2: remembered table                      v0.3: guide curves with recorded sources
    solver      v0.2: table plus a bounded correction       v0.3: contact of the whole blade solved together

The arm movement is always the one of v0.2; where the solver, its landmarks or its rules change, the blade is solved again for it. The report also measures the
delivered movement as it is with each set of landmarks and each surface ("measured again"). Every value is "how far the corner moved towards the reference surface, compared with standing". It is a distance
in a model. Towards the skin it says nothing about bones going through ribs. Each suspect's share is the average over all orders of exchanging the four
(Shapley), so the shares add up to the whole difference. The report holds no coordinates.
"""
from __future__ import annotations

import copy
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hgpt_engine import ik                                          # noqa: E402
from hgpt_engine.adapter import thorax_of                           # noqa: E402
from hgpt_engine.biomech import GirdleRules                         # noqa: E402
from hgpt_engine.contact import landmark_in_thorax_rest, surface_depth   # noqa: E402
from hgpt_engine.correctives import shares                          # noqa: E402
from hgpt_engine.exercise import poses_from_motion                  # noqa: E402
from hgpt_engine.girdle import CONTACT, DATA, PARAMS, GirdleSolver  # noqa: E402
from hgpt_engine.isb import Frames                                  # noqa: E402
from hgpt_engine.parallel import Workers                            # noqa: E402
from hgpt_engine.skeleton import Skeleton                           # noqa: E402

SUSPECTS = ("landmarks", "reference", "rules", "solver")
OLD_NAMES = {"SC_retraction": "SC_retraction", "SC_elevation": "SC_elevation", "SC_posterior_rotation": "SC_posterior_axial_rotation", "ST_upward_rotation": "ST_upward_rotation"}


class Surface:
    """A reference surface as both solvers want to see it: signed distance of points (metres, larger = further out)."""

    def __init__(self, kind, owner, thorax):
        self.kind, self.owner, self.thorax, self.shift = kind, owner, thorax, None

    def gap(self, X):
        X = np.atleast_2d(X)
        return self.thorax.gap_rest(X)[0] if self.kind == "ribs" else np.array([surface_depth(self.owner, p) for p in X])

    def gap_rest(self, X):
        g = self.gap(X)
        if self.shift is not None and len(g) % len(self.shift) == 0:         # a point under the skin has a negative distance; the new solver keeps a share of the
            g = g + np.tile(self.shift, len(g) // len(self.shift))           # resting distance, so the skin is taken as if it lay where the ribs are
        return g, None


def complete(old, new):
    """The old landmark set with the points only the new solver uses, carried over by the triangle they share."""
    for s in "RL":
        P0, P1 = new.rest_pose(), old.rest_pose()
        tri = lambda sk, P: np.array([sk.landmark_world(P, f"{k}_{s}") for k in ("AA", "TS", "AI")])

        def frame(t):
            n = np.cross(t[1] - t[0], t[2] - t[0])
            return np.column_stack([t[1] - t[0], t[2] - t[0], n / np.linalg.norm(n)]), t[0]
        A0, a0 = frame(tri(new, P0))
        A1, a1 = frame(tri(old, P1))
        for k in ("MB1", "MB2", "SB", "LB2", "SA", "GC"):
            p = a1 + A1 @ np.linalg.solve(A0, new.landmark_world(P0, f"{k}_{s}") - a0)
            old.landmark_local_from_world(f"{k}_{s}", old.side_bone("scapula", s), p, True, "carried over")
        old.landmark_local_from_world(f"GHS_{s}", old.side_bone("scapula", s), old.landmark_world(P1, f"GH_{s}"), True, "carried over")
    return old


def only_the_shoulders(sk):
    """The skeleton without legs, head and the fingers nobody asks about: same numbers, a third of the bones to turn."""
    keep = {sk.side_bone(b, s) for s in "RL" for b in ("clavicle", "scapula", "upperarm", "forearm", "hand", "index_01", "pinky_01", "middle_01", "middle_02", "middle_03")} | {"spine_03"}
    for n in list(keep):
        while sk.bones[n].parent is not None:
            n = sk.bones[n].parent
            keep.add(n)
    out = copy.copy(sk)
    out.bones = {n: b for n, b in sk.bones.items() if n in keep}
    out.landmarks = {n: q for n, q in sk.landmarks.items() if q.bone in keep}
    if hasattr(sk, "order"):
        out.order = [n for n in sk.order if n in keep]
    return out


def tables(new):
    """Each solver with each set of rules."""
    old_rules, prior = GirdleRules(), json.loads((DATA / "girdle_prior_v2.json").read_text())
    as_guide = {**prior, "table": {q: {"at": list(map(float, old_rules.knots)), "value": list(map(float, old_rules.rules[OLD_NAMES[q]]))} for q in PARAMS[:4]}}
    g = GirdleSolver(new, thorax_of(new))
    as_rules = GirdleRules()
    as_rules.rules = {k: np.zeros(len(as_rules.knots)) for k in as_rules.rules}                  # the new guide has no values for tilt and internal rotation
    for i, q in enumerate(PARAMS[:4]):
        as_rules.rules[OLD_NAMES[q]] = np.array([g._own_curves(0.0, float(e))[i] for e in as_rules.knots])
    return {("rules", 0, "solver", 0): old_rules, ("rules", 1, "solver", 0): as_rules, ("rules", 0, "solver", 1): as_guide, ("rules", 1, "solver", 1): prior}


_G = {}


def one(job):
    s, on = job
    c = {k: int(k in on) for k in SUSPECTS}
    sk = _G["sk"][c["landmarks"]]
    surf = Surface("ribs" if c["reference"] else "skin", _G["sk"][0], _G["thorax"])
    rule = _G["tables"][("rules", c["rules"], "solver", c["solver"])]
    e = _G["elevation"][(c["landmarks"], s)]
    at = np.unique(np.round(e, 2))
    if c["solver"]:
        rest = np.array([sk.landmark_world(sk.rest_pose(), f"{k}_{s}") for k in CONTACT])
        if not c["reference"]:
            surf.shift = _G["thorax"].gap_rest(rest)[0] - surf.gap(rest)
        g = GirdleSolver(sk, surf, rule)
        P = np.array([g.points(s, g.params(s, v), ["TS", "AI"]) for v in at])
        x = np.array([g.params(s, v) for v in at])
        ur = x[:, 3]
    else:
        ik.depths = lambda skel, pose, side: dict(zip(("TS", "AI"), surf.gap(np.array([landmark_in_thorax_rest(skel, pose, f"{k}_{side}") for k in ("TS", "AI")])).tolist()))
        a = ik.ArmSolver(sk, rule)
        poses = [a.girdle_pose(s, float(v)) for v in at]
        P = np.array([[landmark_in_thorax_rest(sk, q[2], f"{k}_{s}") for k in ("TS", "AI")] for q in poses])
        ur = np.array([q[3]["ST_upward_rotation"] for q in poses])
    r = np.array([sk.landmark_world(sk.rest_pose(), f"{k}_{s}") for k in ("TS", "AI")])
    into = (surf.gap(r)[None] - np.array([surf.gap(p) for p in P])) * 1000
    i = int(into[:, 1].argmax())
    return s, on, {"AI_mm": float(into[i, 1]), "at_elevation_deg": float(at[i]), "TS_mm": float(into[:, 0].max()), "AI_away_mm": float(-into[:, 1].min()), "upward_rotation_deg": float(np.max(ur))}


def measured_again(sks, thorax, motion):
    """The delivered movement itself, not solved again, looked at with each set of landmarks and each reference surface."""
    out = {s: {} for s in "RL"}
    for lm, sk in zip(("v0.2 landmarks", "v0.3 landmarks"), sks):
        poses, rest = poses_from_motion(sk, motion), sk.rest_pose()
        for s in "RL":
            r = np.array([sk.landmark_world(rest, f"{k}_{s}") for k in CONTACT])
            X = np.array([[landmark_in_thorax_rest(sk, P, f"{k}_{s}") for k in CONTACT] for P in poses])
            for ref in ("skin", "ribs"):
                surf = Surface(ref, sks[0], thorax)
                d = (surf.gap(r)[None] - surf.gap(X.reshape(-1, 3)).reshape(len(X), -1)) * 1000
                use = CONTACT if lm == "v0.3 landmarks" else ("TS", "AI")                   # the other points did not exist in v0.2
                out[s][f"{lm}, {ref}"] = {k: {"into_mm": round(float(d[:, i].max()), 2), "frame": int(d[:, i].argmax()), "away_mm": round(float(-d[:, i].min()), 2)} for i, k in enumerate(CONTACT) if k in use}
    return out


def main(a):
    opt, t0 = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}, time.time()
    old, new = Skeleton.from_profile(a[0]), Skeleton.from_profile(a[1])
    motion = json.loads(Path(a[2]).read_text())
    complete(old, new)
    fr = {"sk": (only_the_shoulders(old), only_the_shoulders(new)), "thorax": thorax_of(new), "tables": tables(new), "elevation": {}}
    measured = {}
    for k, sk in enumerate(fr["sk"]):
        poses = poses_from_motion(sk, motion)
        for s in "RL":
            fr["elevation"][(k, s)] = np.array([Frames(sk, P, s).humerothoracic()["elevation"] for P in poses])
            if not k:
                r = surface_depth(sk, landmark_in_thorax_rest(sk, sk.rest_pose(), f"AI_{s}"))
                d = np.array([r - surface_depth(sk, landmark_in_thorax_rest(sk, P, f"AI_{s}")) for P in poses]) * 1000
                measured[s] = {"mm": round(float(d.max()), 2), "frame": int(d.argmax())}
    again = measured_again((old, new), fr["thorax"], motion)
    _G.update(fr)
    sets = [frozenset(k for i, k in enumerate(SUSPECTS) if n >> i & 1) for n in range(16)]
    with Workers(int(opt.get("workers", 4))) as w:
        val = {(s, on): r for s, on, r in w.map(one, [(s, on) for s in "RL" for on in sets])}
    out = {"format": "hgpt.girdle_attribution/1", "question": "how far the lower corner of the shoulder blade moves towards the reference surface, change from standing, mm, worst moment of the v0.2 press",
           "suspects": list(SUSPECTS), "frames": len(motion["frames"]), "sides": {}}
    for s in "RL":
        r = shares(SUSPECTS, lambda on: val[(s, on)]["AI_mm"])
        out["sides"][s] = {"v0.2_as_reported": measured[s], "delivered_movement_measured_again": again[s], "all_v0.2": round(r["without_any"], 2), "all_v0.3": round(r["with_all"], 2), "share_of_the_change_mm": {k: round(v, 2) for k, v in r["share"].items()},
                           "only_this_exchanged_mm": {k: round(r["without_any"] + v, 2) for k, v in r["alone"].items()}, "everything_but_this_exchanged_mm": {k: round(r["with_all"] - v, 2) for k, v in r["removed_last"].items()},
                           "elevation_range_deg": {n: [round(float(np.min(fr["elevation"][(k, s)])), 1), round(float(np.max(fr["elevation"][(k, s)])), 1)] for k, n in enumerate(("v0.2 landmarks", "v0.3 landmarks"))},
                           "all_combinations": {" + ".join(k for k in SUSPECTS if k in on) or "none": {k: round(v, 2) for k, v in val[(s, on)].items()} for on in sets}}
    out["seconds"] = round(time.time() - t0, 1)
    Path(a[3]).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({s: {k: v for k, v in q.items() if k not in ("all_combinations", "delivered_movement_measured_again")} for s, q in out["sides"].items()}, indent=1), out["seconds"])


if __name__ == "__main__":
    main(sys.argv[1:])
