"""Layer 8 - verification engine and validation-status levels.

``verify_motion`` checks every frame of a motion against the skeleton, the
biomechanics tables, the exercise's own constraints and its equipment, and
returns a JSON-ready report: one row per check with a level (ok / warn / fail),
the worst frame, the measured value and the bound.

Mesh checks run in Blender (``engine/tools/mesh_verify_blender.py``) and GLB
fidelity in ``engine/tools/glb_fidelity_blender.py``; their reports are merged
by ``status_from_reports``.

Status levels (the engine assigns at most REVIEW_CANDIDATE)::

    0 DRAFT              generated, not checked
    1 SKELETON_VERIFIED  no failing skeletal / temporal / equipment check
    2 MESH_VERIFIED      level 1 + no failing mesh check on the target model
    3 EXPORT_VERIFIED    level 2 + GLB matches Blender within tolerance
    4 REVIEW_CANDIDATE   level 3 + muscle trends pass; ready for the owner
    5 APPROVED           owner only. Never set by software.
"""
from __future__ import annotations

import math

import numpy as np

from .biomech import GirdleRules, JointLimits
from .contact import depths
from .equipment import Dumbbell, cylinder_point_distance, plate_plate_distance
from .exercise import poses_from_motion
from .isb import Frames, clavicle_axial_rotation
from .muscles import MuscleMap, check_trends
from .rotations import angle_between, rotation_angle, unit

STATUS_LEVELS = ["DRAFT", "SKELETON_VERIFIED", "MESH_VERIFIED", "EXPORT_VERIFIED", "REVIEW_CANDIDATE", "APPROVED"]


class Report:
    def __init__(self):
        self.rows = []

    def add(self, check, level, value=None, bound=None, frame=None, side=None, detail=""):
        self.rows.append({"check": check, "level": level, "value": _num(value), "bound": bound,
                          "frame": frame, "side": side, "detail": detail})

    def worst(self, check, values, bound_fn, side=None, detail="", higher_is_worse=True):
        """Add one row for a per-frame series: the worst frame decides the level."""
        values = np.asarray(values, float)
        idx = int(np.nanargmax(values) if higher_is_worse else np.nanargmin(values))
        level, bound = bound_fn(values[idx])
        self.add(check, level, values[idx], bound, idx, side, detail)
        return level

    def counts(self):
        c = {"ok": 0, "warn": 0, "fail": 0}
        for r in self.rows:
            c[r["level"]] += 1
        return c


def _num(v):
    if v is None:
        return None
    if isinstance(v, (list, tuple, np.ndarray)):
        return [_num(x) for x in v]
    return float(v)


def _thresh(warn, fail):
    def f(v):
        if v > fail:
            return "fail", {"warn": warn, "fail": fail}
        if v > warn:
            return "warn", {"warn": warn, "fail": fail}
        return "ok", {"warn": warn, "fail": fail}
    return f


def angles_per_frame(skel, poses):
    rest = skel.fk({})
    out = {}
    for s in ("R", "L"):
        Fr = Frames(skel, rest, s)
        r_ang = Fr.all_angles()
        rows = []
        for P in poses:
            F = Frames(skel, P, s)
            a = F.all_angles()
            a["SC"]["posterior_axial_rotation"] = clavicle_axial_rotation(Fr, F)
            a["delta"] = {
                "SC_elevation": a["SC"]["elevation"] - r_ang["SC"]["elevation"],
                "SC_retraction": a["SC"]["retraction"] - r_ang["SC"]["retraction"],
                "SC_posterior_axial_rotation": a["SC"]["posterior_axial_rotation"],
                "ST_upward_rotation": a["ST"]["upward_rotation"] - r_ang["ST"]["upward_rotation"],
                "ST_posterior_tilt": a["ST"]["posterior_tilt"] - r_ang["ST"]["posterior_tilt"],
                "ST_internal_rotation": a["ST"]["internal_rotation"] - r_ang["ST"]["internal_rotation"],
                "GH_elevation": a["GH"]["elevation"] - r_ang["GH"]["elevation"],
            }
            a["points"] = {k: (F.M.T @ v).tolist() for k, v in F.p.items()
                           if k in ("GH", "AC", "SC", "AI", "TS", "AA")}
            a["thorax_local"] = {k: (F.thorax.T @ (F.p[k] - Fr.thorax_origin)).tolist()
                                 for k in ("AI", "TS", "AA", "GH")}
            rows.append(a)
        out[s] = {"rest": r_ang, "frames": rows}
    return out


def verify_motion(skel, motion, definition, rules: GirdleRules | None = None,
                  limits: JointLimits | None = None, with_muscles=True):
    rules = rules or GirdleRules()
    limits = limits or JointLimits()
    rep = Report()
    poses = poses_from_motion(skel, motion)
    n, fps = len(poses), motion["fps"]
    checks = definition.get("checks", {})
    overrides = definition.get("limits_override", {})
    rest = skel.fk({})

    # ---- 1. skeleton integrity: rigid bones, no stray translation ----------
    glide = {skel.side_bone("scapula", s_) for s_ in ("R", "L")}   # joint model allows translation
    err, glide_mm = [], []
    for P in poses:
        e, g_ = 0.0, 0.0
        for name in skel.order:
            b = skel.bones[name]
            if b.parent is None:
                continue
            if name in glide:
                off_rest = np.linalg.inv(rest[b.parent]) @ rest[name]
                off_now = np.linalg.inv(P[b.parent]) @ P[name]
                g_ = max(g_, float(np.linalg.norm(off_rest[:3, 3] - off_now[:3, 3])))
                continue
            off_rest = np.linalg.inv(rest[b.parent]) @ rest[name]
            off_now = np.linalg.inv(P[b.parent]) @ P[name]
            e = max(e, float(np.linalg.norm(off_rest[:3, 3] - off_now[:3, 3])))
        err.append(e * 1000)
        glide_mm.append(g_ * 1000)
    rep.worst("skeleton.joint_offset_drift_mm", err, _thresh(0.01, 0.1),
              detail="bones other than the scapula must not translate relative to their parent")
    rep.add("skeleton.scapula_pivot_translation_mm_max", "ok", max(glide_mm), None, int(np.argmax(glide_mm)),
            detail="informational: scapula head translation that keeps the AC joint congruent")
    for s_ in ("R", "L"):
        if f"AC_{s_}" in skel.landmarks and f"ACC_{s_}" in skel.landmarks:
            gap = [float(np.linalg.norm(skel.landmark_world(P, f"AC_{s_}") - skel.landmark_world(P, f"ACC_{s_}"))) * 1000
                   for P in poses]
            rep.worst("skeleton.acromioclavicular_gap_mm", gap, _thresh(1, 3), s_,
                      "acromion point on the scapula vs lateral clavicle end")
    side = skel.check_side_labels()
    rep.add("skeleton.side_labels_consistent_with_profile", "ok" if side["consistent"] else "fail",
            detail=skel.meta.get("side_label_note", ""))

    # ---- 2. joint angles, limits, girdle rhythm -----------------------------
    A = angles_per_frame(skel, poses)
    for s in ("R", "L"):
        fr = A[s]["frames"]
        series = {
            "HT.elevation": [a["HT"]["elevation"] for a in fr],
            "EL.flexion": [a["EL"]["flexion"] for a in fr],
            "GH.elevation": [a["GH"]["elevation"] for a in fr],
            "SC.elevation": [a["delta"]["SC_elevation"] for a in fr],
            "SC.retraction": [a["delta"]["SC_retraction"] for a in fr],
            "SC.posterior_axial_rotation": [a["delta"]["SC_posterior_axial_rotation"] for a in fr],
            "ST.upward_rotation": [a["delta"]["ST_upward_rotation"] for a in fr],
            "ST.posterior_tilt": [a["delta"]["ST_posterior_tilt"] for a in fr],
            "ST.internal_rotation": [a["delta"]["ST_internal_rotation"] for a in fr],
        }
        for key, vals in series.items():
            worst_level, worst = "ok", None
            for f, v in enumerate(vals):
                lv, bd = limits.check(key, v, overrides)
                if (lv == "fail") or (lv == "warn" and worst_level == "ok"):
                    worst_level, worst = lv, (f, v, bd)
                    if lv == "fail":
                        break
            if worst:
                rep.add(f"limits.{key}", worst_level, worst[1], worst[2], worst[0], s,
                        "girdle keys are changes from rest" if key[:2] in ("SC", "ST") else "")
            else:
                rep.add(f"limits.{key}", "ok", max(vals, key=abs), None, None, s)
        # rhythm: measured change vs rule change at the measured elevation
        e_rest = A[s]["rest"]["HT"]["elevation"]
        r0 = rules.at(e_rest)
        for rk in rules.rules:
            dev = []
            for a in fr:
                target = rules.at(a["HT"]["elevation"])[rk] - r0[rk]
                dev.append(abs(a["delta"][rk] - target))
            tol = rules.tol[rk]
            rep.worst(f"girdle.{rk}.deviation_deg", dev, _thresh(tol * 0.5, tol), s,
                      f"rule table {rules.table['id']} ({rules.status})")
        gh = np.array(series["GH.elevation"])
        rep.worst("girdle.GH_elevation_max_deg", gh, _thresh(rules.table["derived_checks"]["GH_elevation_max_deg"] - 5,
                                                              rules.table["derived_checks"]["GH_elevation_max_deg"]), s)
        ht = np.array(series["HT.elevation"])
        ur = np.array(series["ST.upward_rotation"])
        mask = ht > 30
        if mask.sum() > 5 and np.ptp(ur[mask]) > 1:
            ratio = np.polyfit(ur[mask], ht[mask] - ur[mask], 1)[0]
            lo, hi = rules.table["derived_checks"]["scapulohumeral_ratio_above_30deg"]["range"]
            rep.add("girdle.scapulohumeral_ratio", "ok" if lo <= ratio <= hi else "warn", ratio, [lo, hi], None, s,
                    "slope of GH elevation against ST upward rotation, HT > 30 deg")
        # scapulothoracic contact: depth of TS and AI below the model's own back surface
        d_rest = depths(skel, rest, s)
        dser = [depths(skel, P, s) for P in poses]
        for lm in ("AI", "TS"):
            dd = np.array([x[lm] - d_rest[lm] for x in dser]) * 1000
            src = "model back-skin surface" if skel.meta.get("back_surface") else "generic ellipse"
            rep.worst(f"scapulothoracic.{lm}_into_thorax_mm", -dd, _thresh(5, 12), s,
                      f"change from rest, {src}; positive = moved into the ribcage")
            rep.worst(f"scapulothoracic.{lm}_away_from_thorax_mm", dd, _thresh(8, 20), s,
                      "change from rest; positive = lifting off the ribcage (winging)")
        # GH centre rise
        gh_pts = np.array([a["points"]["GH"] for a in fr])
        rise = (gh_pts - _rest_point(skel, s, "GH")) @ skel.up * 1000
        rep.add("girdle.GH_centre_rise_mm_max", "ok", float(rise.max()), None, int(rise.argmax()), s,
                "informational: shoulder-joint elevation from girdle motion")

    # symmetry
    tol = checks.get("symmetry_tolerance_deg", 3)
    for key in ("HT.elevation", "EL.flexion"):
        a, b = key.split(".")
        dR = np.array([x[a][b] for x in A["R"]["frames"]])
        dL = np.array([x[a][b] for x in A["L"]["frames"]])
        rep.worst(f"symmetry.{key}_R_minus_L_deg", np.abs(dR - dL), _thresh(tol, tol * 3))

    # exercise constraints
    if "elbow_min_flexion_deg" in checks:
        for s in ("R", "L"):
            fl = np.array([x["EL"]["flexion"] for x in A[s]["frames"]])
            rep.worst("exercise.elbow_min_flexion_deg", fl,
                      lambda v: ("fail", checks["elbow_min_flexion_deg"]) if v < checks["elbow_min_flexion_deg"]
                      else ("ok", checks["elbow_min_flexion_deg"]), s, "no hyperextension / hard lock", False)
    if "forearm_vertical_tolerance_deg" in checks:
        tolv = checks["forearm_vertical_tolerance_deg"]
        for s in ("R", "L"):
            dev = []
            for P in poses:
                el = P[skel.side_bone("forearm", s)][:3, 3]
                wr = P[skel.side_bone("hand", s)][:3, 3]
                dev.append(angle_between(wr - el, skel.up))
            rep.worst("exercise.forearm_from_vertical_deg", dev, _thresh(tolv * 0.6, tolv), s)

    # ---- 3. temporal --------------------------------------------------------
    names = [nm for nm in skel.order if skel.bones[nm].parent is not None]
    vel = np.zeros((n, len(names)))
    for f in range(1, n):
        for j, nm in enumerate(names):
            R0, R1 = poses[f - 1][nm][:3, :3], poses[f][nm][:3, :3]
            vel[f, j] = rotation_angle(R1 @ R0.T) * fps
    acc = np.abs(np.diff(vel, axis=0)) * fps if n > 2 else np.zeros((1, len(names)))
    jv = int(np.unravel_index(vel.argmax(), vel.shape)[1])
    rep.worst("temporal.max_bone_angular_velocity_deg_s", vel.max(axis=1), _thresh(300, 600),
              detail=f"worst bone {names[jv]}")
    # spikes: frame-to-frame acceleration jumps relative to the motion's own scale
    a_all = acc.max(axis=1)
    jerk = np.abs(np.diff(a_all)) if len(a_all) > 1 else np.zeros(1)
    scale = np.percentile(a_all, 90) + 1e-6
    rep.worst("temporal.acceleration_spike_ratio", jerk / scale, _thresh(1.5, 3.0),
              detail="max change of peak bone acceleration between frames / 90th percentile acceleration")
    if checks.get("loop", False):
        d = max(rotation_angle(poses[0][nm][:3, :3] @ poses[-1][nm][:3, :3].T) for nm in names)
        rep.add("temporal.loop_closure_deg", "ok" if d < 0.5 else ("warn" if d < 2 else "fail"), d, 0.5, n - 1)
    for s in ("R", "L"):
        foot = skel.side_bone("foot", s)
        slide = [float(np.linalg.norm(P[foot][:3, 3] - poses[0][foot][:3, 3])) * 1000 for P in poses]
        rep.worst("temporal.foot_slide_mm", slide, _thresh(1, 5), s)
    # repetition consistency
    tl = definition["timeline"]
    reps = [p for p in tl if p["name"].startswith("press_")]
    if len(reps) >= 2:
        L0 = reps[0]["to"] - reps[0]["from"]
        diffs = []
        for k in range(L0 + 1):
            f0, f1 = reps[0]["from"] + k, reps[1]["from"] + k
            diffs.append(abs(A["R"]["frames"][f0]["HT"]["elevation"] - A["R"]["frames"][f1]["HT"]["elevation"]))
        rep.worst("temporal.repetition_consistency_deg", diffs, _thresh(1, 5))

    # ---- 4. equipment -------------------------------------------------------
    eq = motion.get("equipment", {})
    dbs = {s: Dumbbell.from_def(v["definition"]) for s, v in eq.items()}
    head = skel.meta.get("head_sphere")
    for s, v in eq.items():
        grip_err = []
        for f, fr in enumerate(v["frames"]):
            tgt = np.array(motion["solver"][f][s]["grip_target"])
            grip_err.append(float(np.linalg.norm(np.array(fr["centre"]) - tgt)) * 1000)
        rep.worst("equipment.grip_error_mm", grip_err, _thresh(2, 10), s, "handle centre vs requested path")
        tilt = [abs(90 - angle_between(fr["axis"], skel.up)) for fr in v["frames"]]
        rep.worst("equipment.handle_tilt_from_horizontal_deg", tilt, _thresh(20, 40), s)
        if head:
            hc, hr = np.array(head["centre"]), head["radius"]
            db = dbs[s]
            clear = []
            head_frames = [P["head"] for P in poses]
            for f, fr in enumerate(v["frames"]):
                Hm = head_frames[f] @ np.linalg.inv(rest["head"])
                c_now = Hm[:3, :3] @ hc + Hm[:3, 3]
                c, ax = np.array(fr["centre"]), np.array(fr["axis"])
                pl, a = db.plates(c, ax)
                dmin = min(cylinder_point_distance(pc, a, db.plate_radius, db.plate_width / 2, c_now) for pc in pl)
                dmin = min(dmin, cylinder_point_distance(c, a, db.handle_radius, db.handle_length / 2, c_now))
                clear.append(dmin - hr)
            need = checks.get("head_clearance_m", 0.03)
            rep.worst("equipment.head_clearance_m", clear,
                      lambda x: ("fail", need) if x < 0 else (("warn", need) if x < need else ("ok", need)),
                      s, "head approximated by a sphere from the mesh", higher_is_worse=False)
    if "R" in eq and "L" in eq:
        need = checks.get("dumbbell_clearance_m", 0.01)
        dd = []
        for fR, fL in zip(eq["R"]["frames"], eq["L"]["frames"]):
            dd.append(plate_plate_distance(dbs["R"], np.array(fR["centre"]), np.array(fR["axis"]),
                                           dbs["L"], np.array(fL["centre"]), np.array(fL["axis"]), 16))
        rep.worst("equipment.dumbbell_to_dumbbell_m", dd,
                  lambda x: ("fail", need) if x < 0 else (("warn", need) if x < need else ("ok", need)),
                  higher_is_worse=False)
    reach = [motion["solver"][f][s]["reach"] for f in range(n) for s in ("R", "L")]
    bad = [i // 2 for i, r in enumerate(reach) if r != "ok"]
    rep.add("ik.reach", "ok" if not bad else "fail", len(bad), 0, bad[0] if bad else None,
            detail="frames where the handle path was out of reach")

    # ---- 5. muscles -----------------------------------------------------------
    musc = None
    if with_muscles:
        mm = MuscleMap(skel, stature=skel.meta.get("mesh_height_m", 1.82))
        res = mm.evaluate(poses, fps)
        rel = res["relative"]
        rep.worst("muscles.max_relative_length", rel.max(axis=1), _thresh(1.45, 1.7),
                  detail=f"worst {res['names'][int(rel.max(axis=0).argmax())]}")
        rep.worst("muscles.min_relative_length", rel.min(axis=1),
                  lambda v: ("fail", 0.45) if v < 0.45 else (("warn", 0.55) if v < 0.55 else ("ok", 0.55)),
                  detail=f"worst {res['names'][int(rel.min(axis=0).argmin())]}", higher_is_worse=False)
        trends = check_trends(res, definition["timeline"], definition.get("muscle_expectations", {}))
        bad_t = [t for t in trends if not t["ok"]]
        if trends:
            rep.add("muscles.expected_trends", "ok" if not bad_t else "warn", len(bad_t), 0,
                    detail="; ".join(f"{t['phase']}:{t['muscle']} {t.get('relative_change', 0):+.3f}" for t in bad_t[:8]))
        musc = {"names": res["names"], "relative": rel.round(4).tolist(), "trends": trends,
                "paths_every_5th": {f: mm.paths(poses[f]) for f in range(0, n, 5)}}

    counts = rep.counts()
    level = 1 if counts["fail"] == 0 else 0
    return {
        "format": "hgpt.verification/1",
        "exercise": motion["exercise"],
        "skeleton": skel.name,
        "frame_count": n,
        "summary": counts,
        "status": STATUS_LEVELS[level],
        "rows": rep.rows,
        "angles": {s: [{k: v for k, v in a.items() if k in ("HT", "SC", "ST", "GH", "EL", "delta")}
                       for a in A[s]["frames"]] for s in A},
        "muscles": musc,
        "notes": [
            "ISB landmarks are rule-estimated (hgpt_engine.adapt); absolute girdle angles depend on them, "
            "so girdle limits and rhythm are checked as changes from the rest pose.",
            f"girdle rule table status: {rules.status}",
        ],
    }


def _rest_point(skel, s, key):
    F = Frames(skel, skel.fk({}), s)
    return F.M.T @ F.p[key]


def _rest_thorax_local(skel, s, key):
    F = Frames(skel, skel.fk({}), s)
    return F.thorax.T @ (F.p[key] - F.thorax_origin)


def status_from_reports(skeletal: dict, mesh: dict | None = None, export: dict | None = None,
                        require_muscle_trends=True) -> dict:
    """Highest automatic level reached. Never returns APPROVED."""
    reasons = []
    lvl = 0
    if skeletal["summary"]["fail"] == 0:
        lvl = 1
    else:
        reasons.append("skeletal/temporal/equipment failures")
    if lvl == 1:
        if mesh and mesh.get("summary", {}).get("fail", 1) == 0:
            lvl = 2
        else:
            reasons.append("mesh report missing or failing")
    if lvl == 2:
        if export and export.get("summary", {}).get("fail", 1) == 0:
            lvl = 3
        else:
            reasons.append("export fidelity report missing or failing")
    if lvl == 3:
        t = [r for r in skeletal["rows"] if r["check"] == "muscles.expected_trends"]
        if (not require_muscle_trends) or (t and t[0]["level"] == "ok"):
            lvl = 4
        else:
            reasons.append("muscle trend expectations not met")
    return {"status": STATUS_LEVELS[lvl], "level": lvl, "blocked_by": reasons,
            "approval": "APPROVED can only be recorded by the owner (engine/APPROVALS.md); software never sets it"}
