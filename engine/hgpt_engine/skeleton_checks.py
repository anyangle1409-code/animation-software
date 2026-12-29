"""Skeletal verification, v0.3: every frame, every joint, calibrated landmarks, rib cage instead of skin.

Used unchanged on v0.2 and v0.3 motions, so the two can be compared with one ruler. The generator's
prior is not consulted; published values come from ``reference.py`` (validator sources only).
"""
from __future__ import annotations

import math

import numpy as np

from .biomech import DATA, JointLimits
from .checks import CheckList
from .coverage import FULL, Coverage, frame_list
from .exercise import poses_from_motion
from .isb import Frames
from .reference import girdle_series, validate_carrying, validate_girdle
from .rotations import rotation_angle, slerp, unit

CONTACT = ("TS", "MB1", "MB2", "AI", "SB", "LB2", "SA")
INNER = ("TS", "MB1", "MB2", "AI")
CONTACT_NAME = {"TS": "inner end of the spine of the shoulder blade", "MB1": "inner border, upper part", "MB2": "inner border, lower part",
                "AI": "lower tip", "SB": "middle of the blade", "LB2": "outer border, lower part", "SA": "upper inner corner"}
JOINTS = {"SC": ("SC", "SCT", "collarbone and breastbone"), "AC": ("AC", "ACC", "collarbone and shoulder blade"),
          "GH": ("GH", "GHS", "upper arm and shoulder blade"), "EJ": ("EJC", "EJCF", "upper arm and forearm"),
          "WJ": ("WJC", "WJCF", "forearm and hand")}
LIMITS = {"HT.elevation": ("HT_elevation", "Arm is raised within the normal range", "shoulders"), "EL.flexion": ("flexion", "Elbow bends within the normal range", "elbows"),
          "ST.upward_rotation": ("ST_upward_rotation", "Shoulder blade turns up within the normal range", "shoulders"),
          "SC.retraction": ("SC_retraction", "Collarbone moves back within the normal range", "shoulders"), "SC.elevation": ("SC_elevation", "Collarbone rises within the normal range", "shoulders"),
          "FA.rotation": ("rotation", "Forearm turns within the normal range", "elbows"), "WR.back": ("wrist_back", "Wrist bends back and forward within the normal range", "hands"),
          "WR.side": ("wrist_side", "Wrist bends sideways within the normal range", "hands")}
REGION = {"SC": "chest", "AC": "shoulders", "GH": "shoulders", "EJ": "elbows", "WJ": "hands"}


def interpolate_basis(b0, b1, t):
    """What a runtime does between two keyframes: slerp the rotations, lerp the translations."""
    out = {}
    for n in set(b0) | set(b1):
        A, B = b0.get(n, np.eye(4)), b1.get(n, np.eye(4))
        M = np.eye(4)
        M[:3, :3] = slerp(A[:3, :3], B[:3, :3], t)
        M[:3, 3] = (1 - t) * A[:3, 3] + t * B[:3, 3]
        out[n] = M
    return out


def motion_bases(motion):
    from .ownership import basis_from_frame
    return [basis_from_frame(f) for f in motion["frames"]]


def elbow_series(sk, poses, s):
    """Landmark-based elbow, forearm and wrist angles (no arm solver involved), one dict per frame.

    ``rotation``: forearm from neutral, + palm inwards; ``wrist_back``: + back of the hand towards the forearm; ``wrist_side``: + towards the thumb.
    """
    rest = sk.fk({})
    out = []
    knuckles = [sk.side_bone(f"{f}_01", s) for f in ("middle", "index", "pinky")]
    hand = sk.side_bone("hand", s)
    if hand in rest and all(k in rest for k in knuckles):
        M0 = Frames(sk, rest, s).M
        a, b, c = (M0 @ rest[k][:3, 3] for k in knuckles)
        long = unit(a - M0 @ sk.landmark_world(rest, f"WJC_{s}"))
        thumb = unit((b - c) - ((b - c) @ long) * long)
        back = np.cross(long, thumb)
        B0 = M0 @ rest[hand][:3, :3]
        own = [B0.T @ v for v in (long, back)]                   # directions of the hand, carried by the hand bone
    else:
        own = None

    def measure(P):
        F = Frames(sk, P, s)
        M = F.M
        W = lambda n: M @ sk.landmark_world(P, f"{n}_{s}")
        H = F.humerus
        f = unit(W("WJCF") - W("EJCF"))
        h = unit(W("EL") - W("EM"))
        hp, r = unit(h - (h @ f) * f), W("RS") - W("US")
        r = unit(r - (r @ f) * f)                                # thumb side of the forearm
        more = {"rotation": math.degrees(math.atan2(-(r @ hp), r @ unit(np.cross(h, f))))}
        if own is not None:
            long, back = (M @ P[hand][:3, :3] @ v for v in own)
            more.update(wrist_back=math.degrees(math.atan2(-(f @ back), f @ long)), wrist_side=math.degrees(math.asin(float(np.clip(long @ r, -1, 1)))))
        u = unit(W("EJC") - W("GH"))
        return {**more, "upper_forward": math.degrees(math.atan2(u[0], u[1])), "flexion": math.degrees(math.atan2(f @ H[:, 0], -(f @ H[:, 1]))),
                "carrying": math.degrees(math.asin(float(np.clip(f @ H[:, 2], -1, 1)))),
                "to_hinge": math.degrees(math.asin(float(np.clip(f @ h, -1, 1)))),
                "forearm_vertical": math.degrees(math.acos(float(np.clip(f[1], -1, 1)))),
                "lean_in": math.degrees(math.atan2(-f[2], f[1])), "lean_forward": math.degrees(math.atan2(f[0], f[1]))}
    r = measure(rest)
    for P in poses:
        m = measure(P)
        m["sideways"] = m["to_hinge"] - r["to_hinge"]           # a hinge keeps this constant
        out.append(m)
    return out, r


def check_skeleton(sk, motion, definition, thorax, mode=FULL, step=4, subframes=True, audit=None, evidence=None,
                   version="") -> tuple[CheckList, dict]:
    """Returns the rows and the per-frame series the viewer and the report use."""
    out = CheckList("skeleton", sk.name, version)
    n, fps = motion["frame_count"], motion["fps"]
    fr = frame_list(n, mode, step)
    allp = poses_from_motion(sk, motion)
    poses = [allp[f] for f in fr]
    rest = sk.fk({})
    chk, series = definition.get("checks", {}), {"frames": fr}
    cov = lambda **k: Coverage(mode, {"frames": (len(fr), n), **k.pop("dims", {})}, **k)
    half = []
    if subframes:
        B = motion_bases(motion)
        half = [sk.fk(interpolate_basis(B[f], B[f + 1], 0.5)) for f in fr if f + 1 < n]

    # ---- joints stay closed, at every frame and between frames
    for s in ("R", "L"):
        for j, (a, b, names) in JOINTS.items():
            if f"{a}_{s}" not in sk.landmarks or f"{b}_{s}" not in sk.landmarks:
                continue
            g = lambda P: float(np.linalg.norm(sk.landmark_world(P, f"{a}_{s}") - sk.landmark_world(P, f"{b}_{s}")) * 1000)
            v = [g(P) for P in poses]
            series[f"joint_gap.{j}.{s}"] = np.round(v, 3).tolist()
            out.series(f"joint.gap.{j}", f"Joint between {names} stays together", v, 1.0, 3.0,
                       cov(dims={"joint sides": (1, 1)}), frames=fr, side=s, region=REGION[j], unit="mm",
                       problem=f"the {names} come apart", layer="bone transforms / joint centres")
            if half:
                h = [g(P) for P in half]
                out.series(f"joint.gap_between_frames.{j}", f"Joint between {names} stays together between frames", h, 1.0, 3.0,
                           cov(subframes=len(half)), frames=[f + 0.5 for f in fr if f + 1 < n], side=s, region=REGION[j], unit="mm",
                           problem=f"the {names} come apart while the player blends two frames", layer="runtime interpolation")

    # ---- shoulder blade on the rib cage: whole contact region
    P0 = {s: np.array([sk.landmark_world(rest, f"{k}_{s}") for k in CONTACT]) for s in ("R", "L")}
    for s in ("R", "L"):
        g0 = thorax.gap(rest, P0[s]) * 1000
        G = np.array([thorax.gap(P, np.array([sk.landmark_world(P, f"{k}_{s}") for k in CONTACT])) * 1000 for P in poses])
        D = G - g0
        series[f"scapula_gap_change.{s}"] = np.round(D, 2).tolist()
        c = cov(dims={"contact points": (len(CONTACT), len(CONTACT))})
        i, k = np.unravel_index(D.argmin(), D.shape)
        out.series("scapula.into_ribs", "Shoulder blade does not press into the ribs", (-D).max(1), 5.0, 12.0, c, frames=fr, side=s,
                   region="upper back", unit="mm", problem=f"the {CONTACT_NAME[CONTACT[k]]} sinks towards the rib model",
                   layer="scapular solver", note=f"worst point {CONTACT[k]}; change from standing, measured against the modelled rib cage "
                   "(a model surface, so this is not proof of bone penetration)", highlight={"landmark": f"{CONTACT[k]}_{s}"})
        i, k = np.unravel_index(D.argmax(), D.shape)
        out.series("scapula.off_ribs", "Shoulder blade stays on the ribs (no winging)", D.max(1), 8.0, 20.0, c, frames=fr, side=s,
                   region="upper back", unit="mm", problem=f"the {CONTACT_NAME[CONTACT[k]]} lifts off the rib model",
                   layer="scapular solver", note=f"worst point {CONTACT[k]}", highlight={"landmark": f"{CONTACT[k]}_{s}"})
        # winging in the clinical sense: the inner border or the lower tip stands off; the outer border may tip up as the arm rises
        E = D[:, [CONTACT.index(q) for q in INNER]]
        i, k = np.unravel_index(E.argmax(), E.shape)
        out.series("scapula.winging", "Inner border and lower tip of the shoulder blade stay on the ribs", E.max(1), 8.0, 20.0,
                   cov(dims={"contact points": (len(INNER), len(INNER))}), frames=fr, side=s, region="upper back", unit="mm",
                   problem=f"the {CONTACT_NAME[INNER[k]]} lifts off the rib model like a winged shoulder blade", layer="scapular solver",
                   note=f"worst point {INNER[k]}; the outer border is judged with the whole blade in 'stays on the ribs'", highlight={"landmark": f"{INNER[k]}_{s}"})
        depth = G.min(1)
        out.series("scapula.absolute_gap", "Shoulder blade is outside the rib model", depth, 1.0, -3.0, c, frames=fr, side=s,
                   region="upper back", unit="mm", higher_is_worse=False, problem="part of the blade is inside the rib model",
                   layer="scapular solver / landmarks")

    # ---- elbow: one hinge, no sideways bending, no hyperextension
    E = {}
    for s in ("R", "L"):
        E[s], e0 = elbow_series(sk, poses, s)
        c = cov()
        series[f"elbow.{s}"] = [{k: round(v, 2) for k, v in q.items()} for q in E[s]]
        out.series("elbow.sideways", "Elbow bends like a hinge, not sideways", [abs(q["sideways"]) for q in E[s]], 2.0, 5.0, c,
                   frames=fr, side=s, region="elbows", unit="deg", problem="the forearm leaves the plane of the elbow hinge",
                   layer="bone transforms (elbow)")
        lim = chk.get("elbow_min_flexion_deg", 3)
        out.series("elbow.soft_lockout", "Elbow is never forced straight", [q["flexion"] for q in E[s]], lim, lim, c, frames=fr, side=s,
                   region="elbows", unit="deg", higher_is_worse=False, problem="the elbow is locked or over-stretched", layer="exercise definition")
        if "forearm_vertical_tolerance_deg" in chk or "modules" not in definition:      # asked of presses only
            tol = chk.get("forearm_vertical_tolerance_deg", 15)
            out.series("press.forearm_vertical", "Forearm stays close to vertical under the weight", [q["forearm_vertical"] for q in E[s]],
                       tol * 0.6, tol, c, frames=fr, side=s, region="elbows", unit="deg", problem="the forearm leans away from the weight",
                       layer="exercise path")
            low = min(q["flexion"] for q in E[s])                                      # the top of the press: where the elbow is straightest
            top = [i for i, q in enumerate(E[s]) if q["flexion"] <= low + 0.5]
            out.series("press.arm_in_line", "At the top the elbow is over the shoulder", [abs(E[s][i]["upper_forward"]) for i in top], 6.0, 9.0,
                       c, frames=[fr[i] for i in top], side=s, region="shoulders", unit="deg",
                       problem="seen from the side the upper arm leans out of line with the shoulder", layer="exercise definition")
        if half:
            h, _ = elbow_series(sk, half, s)
            out.series("elbow.sideways_between_frames", "Elbow stays a hinge between frames", [abs(q["sideways"]) for q in h], 2.0, 5.0,
                       cov(subframes=len(half)), frames=[f + 0.5 for f in fr if f + 1 < n], side=s, region="elbows", unit="deg",
                       problem="the elbow bends sideways while the player blends two frames", layer="runtime interpolation")
        if mode == FULL:
            reps = {}
            for p in definition["timeline"]:
                if p["name"].rsplit("_", 1)[-1].isdigit():
                    reps.setdefault(p["name"].rsplit("_", 1)[-1], []).extend(range(p["from"], p["to"] + 1))
            if len(reps) > 1:
                w = {k: max(v, key=lambda f: abs(E[s][f]["sideways"])) for k, v in reps.items()}
                b = max(w.values(), key=lambda f: abs(E[s][f]["sideways"]))
                x = abs(E[s][b]["sideways"])
                out.add("elbow.each_repetition", "Elbow stays a hinge in each repetition on its own", "ok" if x <= 2 else ("warn" if x <= 5 else "fail"),
                        cov(dims={"repetitions": (len(reps), len(reps))}), side=s, region="elbows", frame=b, value=x, unit="deg", expected="up to 2 in every repetition",
                        problem="the forearm leaves the plane of the elbow hinge", layer="bone transforms (elbow)",
                        note="; ".join(f"repetition {k}: {abs(E[s][f]['sideways']):.2f} deg at frame {f}" for k, f in sorted(w.items())))
            hinge = np.array([unit(sk.landmark_world(P, f"EL_{s}") - sk.landmark_world(P, f"EM_{s}")) for P in allp])
            out.series("elbow.plane_smooth", "The plane of the elbow turns smoothly", np.degrees(np.linalg.norm(np.diff(hinge, 2, axis=0), axis=1)), 2.0, 5.0, cov(),
                       frames=list(range(1, n - 1)), side=s, region="elbows", unit="deg from frame to frame", problem="the upper arm twists with a jerk", layer="timing / bone transforms (upper arm)",
                       provisional=True, note="change of the turning of the elbow's hinge axis from one frame to the next")

    # ---- published measurements, independent of the generator
    for r in validate_girdle(sk, poses, evidence) + validate_carrying(sk, E, evidence):
        d = abs(r["deviation_in_bands"])
        out.add(r["check"], r["title"] + " matches published measurements", "ok" if d <= 1 else ("warn" if d <= 1.5 else "fail"),
                cov(), side=r["side"], region="elbows" if "elbow" in r["check"] else "shoulders", frame=fr[r["frame"]], value=r["value"],
                unit=r["unit"], expected=r["expected"], problem="outside the range measured in people", layer="elbow solver" if "elbow" in r["check"] else "shoulder-girdle solver",
                provisional=True, note=r["band"] + "; the paper itself has not been read, only its abstract or excerpt", source=r["source"])
    G = girdle_series(sk, poses)
    for s in ("R", "L"):
        series[f"girdle.{s}"] = [{k: round(v, 2) for k, v in q.items()} for q in G[s]["frames"]]

    # ---- limits
    lim, over = JointLimits(DATA / "joint_limits_v2.json"), definition.get("limits_override", {})
    rank = {"ok": 0, "warn": 1, "fail": 2}
    for s in ("R", "L"):
        for key, (name, title, region) in LIMITS.items():
            vals = [q[name] for q in (G[s]["frames"] if name in G[s]["frames"][0] else E[s]) if name in q]
            if not vals:
                continue
            lv = [rank[lim.check(key, v, over)[0]] for v in vals]
            lo, hi = lim.limits[key]["comfortable"]
            i = int(np.argmax(lv)) if not max(lv) else max((k for k in range(len(vals)) if lv[k] == max(lv)), key=lambda k: max(lo - vals[k], vals[k] - hi))
            i = i if max(lv) else int(np.argmax(np.abs(vals)))
            out.add(f"limits.{key}", title, ("ok", "warn", "fail")[lv[i]], cov(), side=s, region=region, frame=fr[i], value=vals[i], unit="deg",
                    expected="{:g} to {:g} (never beyond {:g} to {:g})".format(lo, hi, *(over.get(key) or lim.limits[key]["hard"])), problem="outside the normal joint range",
                    layer="exercise definition", provisional=key[:2] in ("FA", "WR"),
                    note="measured with wrist landmarks that are estimates riding on the hand bone, so it is only certain to about 10 degrees" if key == "FA.rotation" else "")

    # ---- symmetry, smoothness, repetitions
    tol = chk.get("symmetry_tolerance_deg", 3)
    out.series("symmetry.arm_height", "Both arms are raised equally", [abs(a["HT_elevation"] - b["HT_elevation"]) for a, b in
               zip(G["R"]["frames"], G["L"]["frames"])], tol, 3 * tol, cov(), frames=fr, region="shoulders", unit="deg",
               problem="left and right arm differ", layer="exercise definition / model asymmetry")
    if mode == FULL:
        names = [b for b in sk.order if sk.bones[b].parent]
        R = np.array([[P[b][:3, :3] for b in names] for P in allp])
        rel = np.einsum("fbji,fbjk->fbik", R[:-1], R[1:])
        ang = np.degrees(np.arccos(np.clip((np.trace(rel, axis1=2, axis2=3) - 1) / 2, -1, 1))) * fps
        w = int(np.unravel_index(ang.argmax(), ang.shape)[1])
        out.series("motion.speed", "No bone moves unnaturally fast", ang.max(1), 300, 600, cov(dims={"bones": (len(names), len(names))}),
                   region="full body", unit="deg/s", problem=f"{names[w]} turns too fast", layer="timing")
        X = np.array([[sk.landmark_world(P, f"{k}_{s}") for s in ("R", "L") for k in ("GH", "EJC", "WJC") if f"{k}_{s}" in sk.landmarks] for P in allp])
        acc = np.linalg.norm(np.diff(X, 2, axis=0), axis=2) * fps ** 2
        jerk = np.abs(np.diff(acc, axis=0)).max(1)
        out.series("motion.jerk", "Movement speeds up and slows down smoothly", jerk / max(np.percentile(acc.max(1), 95), 1e-6), 0.6, 1.5,
                   cov(dims={"joints": (X.shape[1], X.shape[1])}), region="full body", unit="ratio",
                   problem="a joint jerks between two frames", layer="timing",
                   note="largest change of acceleration from one frame to the next, relative to the movement's own acceleration")
        d = max(rotation_angle(allp[0][b][:3, :3] @ allp[-1][b][:3, :3].T) for b in names)
        out.add("motion.loop", "Last frame meets the first", "ok" if d < 0.5 else ("warn" if d < 2 else "fail"), cov(), frame=n - 1, value=d,
                unit="deg", region="full body", expected="up to 0.5", problem="the loop jumps", layer="timing")
        kinds = {}
        for p in definition["timeline"]:                         # phases of the same name in which something moves: press_1 and press_2, hinge_1 and hinge_2
            name, _, k = p["name"].rpartition("_")
            if k.isdigit() and (p.get("start") != p.get("end") or "start" not in p):
                kinds.setdefault(name, []).append(p)
        for kind, ph in kinds.items():
            if len(ph) >= 2:
                L = ph[0]["to"] - ph[0]["from"]
                e = [max(rotation_angle(allp[ph[0]["from"] + k][b][:3, :3] @ allp[ph[1]["from"] + k][b][:3, :3].T) for b in names) for k in range(L + 1)]
                i = int(np.argmax(e))
                out.add(f"motion.repetitions.{kind}", f"Second repetition matches the first ({ {'press': 'lifting', 'lower': 'lowering'}.get(kind, kind.replace('_', ' ')) })",
                        "ok" if e[i] < 1 else ("warn" if e[i] < 5 else "fail"), Coverage(mode, {"frames": (2 * (L + 1), 2 * (L + 1))}),
                        frame=ph[1]["from"] + i, value=e[i], unit="deg", region="full body", expected="up to 1",
                        problem="the two repetitions differ", layer="timing")
        for s in ("R", "L"):
            foot = sk.side_bone("foot", s)
            if foot in sk.bones:
                out.series("motion.foot_slide", "Feet stay planted", [float(np.linalg.norm(P[foot][:3, 3] - allp[0][foot][:3, 3]) * 1000) for P in allp],
                           1, 5, cov(), side=s, region="full body", unit="mm", problem="the foot slides", layer="bone transforms")

    # ---- shoulder-blade motion applied exactly once, helpers included
    if audit is not None:
        for h, q in audit["followers"].items():
            bad = [p for p in audit["problems"] if p.startswith(h + ":")]
            out.add("ownership.shoulder_blade_once", "Shoulder-blade movement reaches the skin exactly once", "fail" if bad else "ok",
                    cov(dims={"helper bones": (len(audit["followers"]), len(audit["followers"]))}), region="upper back",
                    side="R" if h.endswith(sk.right_suffix) else "L", value=q["rotation_ratio"], unit="x the shoulder blade",
                    expected="1.0", problem=bad[0].split(": ", 1)[1] if bad else "", layer="rig-driven helper bones",
                    note=f"{h} carries skin weight {q['skin_weight']}; moved by {', '.join(q['applied_by']) or 'nothing'}; "
                         f"largest skin mismatch {q['surface_mismatch_mm_max']} mm")
    return out, series
