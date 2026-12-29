"""Hips, knees, ankles, spine, feet and balance of an exercise, and the points of technique its file asks for.

Everything is measured from the landmarks and bones of the finished poses, with formulas of its own: neither the solver's report nor its
targets are used, so a mistake of the solver shows here. Joint limits come from ``data/joint_limits_v3.json``. What is asked of one exercise only
("the upper arm stays beside the body", "the back keeps its shape") stands in the exercise's own file under ``checks.technique``; such rows are rules of
good practice chosen for the test, not measurements of people, and say so.
"""
from __future__ import annotations

import math

import numpy as np

from .biomech import DATA, JointLimits
from .checks import CheckList
from .coverage import FULL, Coverage, frame_list
from .equipment_checks import equipment_pose
from .isb import Frames, isb_basis
from .legs import knee_series
from .rotations import rotation_angle, unit
from .skeleton_checks import elbow_series, interpolate_basis, motion_bases

GAPS = {"HIP": ("hip_gap", "thigh bone and hip socket", "legs"), "KNEE": ("knee_gap", "thigh and shin", "legs"), "ANKLE": ("ankle_gap", "shin and foot", "legs")}
LIMITS = {"HIP.flexion": ("hip_flexion", "Hip bends within the normal range"), "HIP.abduction": ("hip_abduction", "Thigh stays within the normal range sideways"),
          "KNEE.flexion": ("knee_flexion", "Knee bends within the normal range"), "ANKLE.dorsiflexion": ("ankle_dorsiflexion", "Ankle bends within the normal range"),
          "SPINE.flexion": ("spine_flexion", "Back bends within the normal range")}
BODY_KG = 75.0                                                   # the weight a dumbbell's mass is compared with when an exercise file names none


def measures(sk, poses, motion=None, times=None, balance=None, body_kg=BODY_KG):
    """{"R": [...], "L": [...], "body": [...]}: one dict per pose. Degrees and millimetres; + is bent, forward, outward.

    Angles of thigh, shin and trunk are measured from the bones' directions, those of the trunk as the change from standing."""
    rest = sk.fk({})
    out = {}
    spine = [b for b in ("spine_03", "spine_02", "spine_01") if b in sk.bones][0]
    pelvis = sk.bones[sk.side_bone("thigh", "R")].parent
    for s in "RL":
        M = isb_basis(sk, s)
        b = {n: sk.side_bone(n, s) for n in ("thigh", "shin", "foot", "toe")}
        W = lambda P, n: M @ sk.landmark_world(P, f"{n}_{s}")
        turn = lambda P, bone: M @ P[bone][:3, :3] @ rest[bone][:3, :3].T @ M.T
        ahead = M @ (rest[b["toe"]][:3, 3] - rest[b["foot"]][:3, 3])
        ahead = unit(ahead * [1, 0, 1])                          # the foot's direction from ankle to toes, level
        outward = np.array([-ahead[2], 0, ahead[0]])
        knee, _ = knee_series(sk, poses, s)
        elbow, _ = elbow_series(sk, poses, s)
        rows = []
        for k, P in enumerate(poses):
            H, K, A = W(P, "HJC"), W(P, "KJC"), W(P, "AJC")
            t = turn(P, pelvis).T @ (K - H)
            v = K - A
            f = turn(P, b["foot"]).T @ v
            line = A + (H - A) * float(np.clip((K[1] - A[1]) / max(H[1] - A[1], 1e-6), 0, 1))      # the straight line from ankle to hip at the height of the knee
            q = {"hip_flexion": math.degrees(math.atan2(t[0], -t[1])), "hip_abduction": math.degrees(math.asin(float(np.clip(unit(t)[2], -1, 1)))),
                 "knee_flexion": knee[k]["flexion"], "knee_sideways": knee[k]["sideways"], **{g: knee[k][g] for g in ("hip_gap", "knee_gap", "ankle_gap")},
                 "ankle_dorsiflexion": math.degrees(math.atan2(f @ ahead, f[1])), "shin_forward": math.degrees(math.atan2(v[0], v[1])),
                 "thigh_above_level": math.degrees(math.asin(float(np.clip(unit(H - K)[1], -1, 1)))), "knee_inward_mm": float((line - K)[2] * 1000),
                 "knee_outside_foot_mm": float((K - A) @ outward * 1000), "foot_moved_mm": float(max(np.linalg.norm(P[b[j]][:3, 3] - poses[0][b[j]][:3, 3]) for j in ("foot", "toe")) * 1000),
                 "foot_tilt": max(rotation_angle(P[b[j]][:3, :3] @ poses[0][b[j]][:3, :3].T) for j in ("foot", "toe")), "elbow_flexion": elbow[k]["flexion"]}
            F = Frames(sk, P, s)
            q["arm_elevation"] = F.all_angles()["HT"]["elevation"]
            u = W(P, "EJC") - W(P, "GH")
            q["arm_from_plumb"] = math.degrees(math.acos(float(np.clip(-unit(u)[1], -1, 1))))
            if motion is not None and s in motion.get("equipment", {}):
                c = M @ equipment_pose(motion["equipment"][s], k if times is None else times[k])[0]
                q["hand_above_shoulder_mm"] = float((c - W(P, "GH"))[1] * 1000)
                q["weight_from_leg_mm"] = 1000 * min(_to_segment(c, H, K), _to_segment(c, K, A))
            rows.append(q)
        out[s] = rows
    M = isb_basis(sk, "R")
    up, body = np.array([0, 1.0, 0]), []
    for k, P in enumerate(poses):
        turn = lambda bone: M @ P[bone][:3, :3] @ rest[bone][:3, :3].T @ M.T
        c, p, h = turn(spine), turn(pelvis), turn("head") if "head" in sk.bones else np.eye(3)
        loins = turn("spine_01") if "spine_01" in sk.bones else p
        fwd = lambda R: math.degrees(math.atan2((R @ up)[0], (R @ up)[1]))
        q = {"trunk_lean": fwd(c), "pelvis_tilt": fwd(p), "spine_flexion": fwd(p.T @ c), "neck_extension": -fwd(c.T @ h), "head_tilt": fwd(h), "lower_back": fwd(p.T @ loins), "chest_back": -fwd(p.T @ c),
             "trunk_sideways": math.degrees(math.asin(float(np.clip((c @ up)[2], -1, 1)))), "trunk_twist": math.degrees(math.atan2(-c[2, 0], math.hypot(c[0, 0], c[1, 0])))}
        if balance is not None:
            loads = []
            for s, e in (motion or {}).get("equipment", {}).items():
                loads.append((float(e["definition"].get("mass_kg", 0)) / body_kg, equipment_pose(e, k if times is None else times[k])[0]))
            g = balance.centre(P, loads)
            lo, hi = balance.support()
            feet = [np.mean(balance.foot[s], 0) for s in "RL"]
            across = unit(np.cross(sk.up, sk.forward))
            q["weight_on_foot"] = float((g @ sk.forward - lo) / (hi - lo))
            q["weight_sideways_mm"] = float((g - (feet[0] + feet[1]) / 2) @ across * 1000)
        body.append(q)
    out["body"] = body
    return out


def _to_segment(p, a, b):
    u = float(np.clip((p - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1))
    return float(np.linalg.norm(p - a - u * (b - a)))


def check_body(sk, motion, definition, balance=None, mode=FULL, step=4, subframes=True, version="", limits=None):
    """Rows for joints, limits, feet, balance and technique; needs a profile with leg landmarks."""
    out = CheckList("skeleton", sk.name, version)
    n, fps = motion["frame_count"], motion["fps"]
    fr = frame_list(n, mode, step)
    B = motion_bases(motion)
    poses = [sk.fk(B[f]) for f in fr]
    kg = definition.get("body_mass_kg", BODY_KG)
    m = measures(sk, poses, motion, fr, balance, kg)
    between = [f + 0.5 for f in fr if f + 1 < n] if subframes else []
    half = measures(sk, [sk.fk(interpolate_basis(B[int(f)], B[int(f) + 1], 0.5)) for f in between], motion, between, balance, kg) if between else None
    cov = lambda **k: Coverage(mode, {"frames": (len(fr), n)}, **k)
    both = lambda s, key: ([q[key] for q in m[s]] + ([q[key] for q in half[s]] if half else []), list(fr) + between)
    c2 = cov(subframes=len(between))
    for s in "RL":
        for j, (key, names, region) in GAPS.items():
            v, t = both(s, key)
            out.series(f"joint.gap.{j}", f"Joint between {names} stays together", v, 1.0, 3.0, c2, frames=t, side=s, region=region, unit="mm", problem=f"{names} come apart", layer="bone transforms / joint centres")
        v, t = both(s, "knee_sideways")
        out.series("knee.sideways", "Knee bends like a hinge, not sideways", np.abs(v), 2.0, 5.0, c2, frames=t, side=s, region="legs", unit="deg", problem="the shin leaves the plane of the knee's hinge", layer="leg solver")
        v, t = both(s, "knee_inward_mm")
        out.series("knee.inward", "Knee does not fall inward", v, 10.0, 30.0, c2, frames=t, side=s, region="legs", unit="mm inside the line from ankle to hip, seen from the front",
                   problem="the knee gives way to the inside", layer="leg solver", provisional=True)
        v, t = both(s, "foot_moved_mm")
        out.series("foot.planted", "Foot stays where it stands", v, 1.0, 5.0, c2, frames=t, side=s, region="legs", unit="mm", problem="the foot slides or lifts", layer="leg solver")
        v, t = both(s, "foot_tilt")
        out.series("foot.flat", "Heel and toes stay on the floor", v, 0.5, 2.0, c2, frames=t, side=s, region="legs", unit="deg", problem="the foot tips", layer="leg solver")
    d = [abs(a["knee_flexion"] - b["knee_flexion"]) for a, b in zip(m["R"], m["L"])]
    out.series("symmetry.knees", "Both knees bend equally", d, 5.0, 10.0, cov(), frames=fr, region="legs", unit="deg", problem="left and right leg differ", layer="exercise definition / model asymmetry")
    if balance is not None and not motion.get("support"):        # lying, the bench carries the weight
        x = np.array([q["weight_on_foot"] for q in m["body"]])
        out.series("balance.over_feet", "The weight stays over the feet", np.minimum(x, 1 - x), 0.2, 0.0, cov(), frames=fr, region="full body", higher_is_worse=False,
                   unit="of the foot's length to its nearer end", problem="a person would fall over in this pose", layer="exercise definition / body solver", provisional=True,
                   note=f"centre of mass of body and dumbbells between {x.min():.2f} and {x.max():.2f} of the foot, heel = 0, toes = 1; a moving body may leave this range for a moment, a still one may not")
        out.series("balance.sideways", "The weight stays in the middle between the feet", np.abs([q["weight_sideways_mm"] for q in m["body"]]), 15.0, 60.0, cov(), frames=fr, region="full body",
                   unit="mm to one side", problem="the body leans to one side", layer="exercise definition / body solver", provisional=True)
    for key, title, name in (("trunk_sideways", "The trunk does not lean to one side", "trunk.sideways"), ("trunk_twist", "The trunk does not twist", "trunk.twist")):
        out.series(name, title, np.abs([q[key] for q in m["body"]]), 2.0, 6.0, cov(), frames=fr, region="full body", unit="deg", problem="the exercise is meant to be the same on both sides", layer="body solver")
    if definition.get("modules", {}).get("upper_back") == "with_arms":
        _upper_back(out, m, fr, cov())
    lim, over = JointLimits(limits or DATA / "joint_limits_v3.json"), definition.get("limits_override", {})
    rank = {"ok": 0, "warn": 1, "fail": 2}
    for key, (name, title) in LIMITS.items():
        for s in ("R", "L") if name in m["R"][0] else ("body",):
            vals = [q[name] for q in m[s]]
            lv = [rank[lim.check(key, v, over)[0]] for v in vals]
            lo, hi = lim.limits[key]["comfortable"]
            i = max(range(len(vals)), key=lambda k: (lv[k], max(lo - vals[k], vals[k] - hi)))
            out.add(f"limits.{key}", title, ("ok", "warn", "fail")[lv[i]], cov(), side="both" if s == "body" else s, region="legs" if s != "body" else "full body", frame=fr[i], value=vals[i], unit="deg",
                    expected="{:g} to {:g} (never beyond {:g} to {:g})".format(lo, hi, *(over.get(key) or lim.limits[key]["hard"])), problem="outside the normal joint range", layer="exercise definition",
                    note=lim.limits[key].get("note", ""))
    _technique(out, m, fr, definition, cov())
    if mode == FULL:
        X = np.array([[sk.landmark_world(P, f"{k}_{s}") for s in ("R", "L") for k in ("HJC", "KJC", "GH")] for P in poses])
        acc = np.linalg.norm(np.diff(X, 2, axis=0), axis=2) * fps ** 2
        out.series("motion.jerk_body", "Hips and knees speed up and slow down smoothly", np.abs(np.diff(acc, axis=0)).max(1) / max(np.percentile(acc.max(1), 95), 0.001 * fps ** 2), 0.6, 1.5,
                   cov(), region="legs", unit="ratio", problem="a joint jerks between two frames", layer="timing",
                   note="largest change of acceleration from one frame to the next, relative to the movement's own acceleration (counted as at least 1 mm per frame and frame, below which nobody sees it)")
    series = {"frames": fr, **{f"body.{k}": [{a: round(b, 2) for a, b in q.items()} for q in v] for k, v in m.items()}}
    return out, series


def _upper_back(out, m, fr, cov):
    """How far the chest bends back against the hips when the arms go overhead, held against a study that the movement was not made from."""
    from .reference import load_evidence
    lo, hi = next(r for r in load_evidence()["records"] if r["id"] == "mckean_2015_overhead_press")["values"]["thoracic_extension_range"]
    up = np.array([min(m["R"][k]["arm_from_plumb"], m["L"][k]["arm_from_plumb"]) for k in range(len(fr))])
    back = np.array([q["chest_back"] for q in m["body"]])
    if up.max() >= 140:                                          # both arms overhead: the published figures are about this only
        k = int(up.argmax())
        change = float(back[k] - back[int(up.argmin())])
        off = max(lo - change, change - hi, 0.0)
        out.add("trunk.upper_back", "The upper back bends backwards with the raised arms, as in people", "ok" if off <= 5 else "warn" if off <= 10 else "fail", cov, side="both", region="full body", frame=fr[k],
                value=change, unit="deg from the lowest to the highest arm", expected=f"{lo:g} to {hi:g} in people, up to 5 beside it accepted (fails beyond 10)", problem="the chest stays rigid or leans back too far", layer="upper back rule",
                provisional=True, source="mckean_2015_overhead_press",
                note="mean values of a seated overhead press with a barbell, 33 men and women; the spread between people is not in the excerpt. The rib cage of the rig is one piece: the part of the bend between its "
                     "upper ribs shows at the neck and is not counted here")
    out.series("trunk.lower_back", "The lower back keeps its shape", np.abs([q["lower_back"] for q in m["body"]]), 3.0, 8.0, cov, frames=fr, side="both", region="full body", unit="deg", provisional=True,
               problem="the lower back gives way (hollow back) while the arms go up", layer="upper back rule", source="mckean_2015_overhead_press")


def _technique(out, m, fr, definition, cov):
    """Rows of ``checks.technique``: {"id", "title", "measure", "problem", "warn", "fail", ["of": "largest" | "smallest"], ["from_start": true], ["phases": [names]]}.

    ``largest`` (default): the largest value has to stay below warn / fail; ``smallest``: the smallest has to stay above them. ``from_start``: the change from
    the first frame counts, whatever its direction. ``phases``: only the frames of the timeline's phases whose names begin so."""
    for r in definition.get("checks", {}).get("technique", []):
        use = [k for k, f in enumerate(fr) if not r.get("phases") or any(p["from"] <= f <= p["to"] and p["name"].startswith(tuple(r["phases"])) for p in definition["timeline"])]
        if not use:
            raise ValueError(f"technique row {r['id']!r}: no phase begins with {r['phases']}")
        where = ("R", "L") if r["measure"] in m["R"][0] else ("body",)
        if r["measure"] not in m[where[0]][0]:
            raise ValueError(f"technique row {r['id']!r}: unknown measure {r['measure']!r}; known: {', '.join(sorted({*m['R'][0], *m['body'][0]}))}")
        for s in where:
            v = np.array([m[s][k][r["measure"]] for k in use], float)
            v = np.abs(v - m[s][0][r["measure"]]) if r.get("from_start") else v
            out.series(f"technique.{r['id']}", r["title"], v, r["warn"], r["fail"], cov, frames=[fr[k] for k in use], side="both" if s == "body" else s, region=r.get("region", "full body"), unit=r.get("unit", "deg"),
                       higher_is_worse=r.get("of", "largest") == "largest", problem=r["problem"], layer="exercise definition", provisional=True, note="a rule of good practice chosen for this test, not a measurement of people")
