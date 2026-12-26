"""The course of every joint angle over an exercise, for the curves in the viewer: measured by the same functions as the checks, never read from the solver.

Every entry says in plain words which way counts as positive, and carries the range it is judged by: a published one (as change from standing, scaled with the height
of the arm like in :mod:`reference`), or the comfortable range of the joint. Where neither exists the entry has none, and the page says so.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .reference import PLAIN, band_at, girdle_series, load_evidence
from .skeleton_checks import elbow_series

JUDGES = ("mcclure_2001_scapula", "sahara_2007_clavicle_ac")
LIMITS = Path(__file__).resolve().parent.parent / "data" / "joint_limits_v3.json"
# source of the numbers, key, name, what counts as positive, key of the joint's comfortable range
ARM = (("Shoulder", "girdle", "HT_elevation", "Arm raised, seen from the chest", "0 = hanging, 180 = straight up", "HT.elevation"),
       ("Shoulder", "girdle", "HT_plane", "Direction of the raised arm", "0 = to the side, 90 = to the front", None),
       ("Shoulder blade", "girdle", "ST_upward_rotation", "Blade turns upwards", "change from standing", None),
       ("Shoulder blade", "girdle", "ST_posterior_tilt", "Blade tips backwards", "change from standing", None),
       ("Shoulder blade", "girdle", "ST_external_rotation", "Blade turns outwards", "change from standing", None),
       ("Collarbone", "girdle", "SC_retraction", "Collarbone drawn back", "change from standing", None),
       ("Collarbone", "girdle", "SC_elevation", "Collarbone raised", "change from standing", None),
       ("Collarbone", "girdle", "SC_posterior_rotation", "Collarbone rolls backwards", "change from standing", None),
       ("Elbow and hand", "elbow", "flexion", "Elbow bent", "0 = straight", "EL.flexion"),
       ("Elbow and hand", "elbow", "sideways", "Elbow bent sideways", "must stay near 0: the elbow is a hinge", (-2, 2)),
       ("Elbow and hand", "elbow", "rotation", "Forearm turned", "0 = thumb up, + palm down, \u2212 palm up", "FA.rotation"),
       ("Elbow and hand", "elbow", "wrist_back", "Wrist bent back", "+ back of the hand towards the forearm", "WR.back"),
       ("Elbow and hand", "elbow", "wrist_side", "Wrist bent sideways", "+ towards the thumb", "WR.side"))
LEG = (("Legs", "body", "hip_flexion", "Hip bent", "0 = standing", "HIP.flexion"), ("Legs", "body", "knee_flexion", "Knee bent", "0 = straight", "KNEE.flexion"),
       ("Legs", "body", "ankle_dorsiflexion", "Shin leans over the foot", "+ forwards", "ANKLE.dorsiflexion"))
TRUNK = (("Trunk", "trunk_lean", "Trunk leans forwards", "change from standing", None), ("Trunk", "chest_back", "Upper back bent backwards", "against hips and standing", None),
         ("Trunk", "head_tilt", "Head tipped", "0 = level as standing", None), ("Trunk", "weight_on_foot", "Weight over the foot", "0 = heel, 1 = toes", (0.2, 0.8)))


def joint_graphs(sk, poses, evidence=None, balance=None):
    """List of curves: {id, group, title, meaning, unit, values {side: [per pose]}, range {side: [lowest, highest]} or None, range_name}."""
    lim = json.loads(LIMITS.read_text())["limits"]
    recs = {r["id"]: r for r in (evidence or load_evidence())["records"]}
    sex, G = sk.meta.get("sex", "male"), girdle_series(sk, poses)
    rows = {"girdle": {s: G[s]["frames"] for s in "RL"}, "elbow": {s: elbow_series(sk, poses, s)[0] for s in "RL"}}
    legs = "HJC_R" in sk.landmarks
    if legs:
        from .body_checks import measures
        rows["body"] = measures(sk, poses, balance=balance)
    r1 = lambda v: [None if x is None else round(float(x), 2) for x in v]
    out = []

    def add(group, key, title, meaning, values, rng, name, unit="\u00b0"):
        out.append({"id": key, "group": group, "title": title, "meaning": meaning, "unit": unit, "values": {k: r1(v) for k, v in values.items()}, "range": None if rng is None else {k: [r1(a), r1(b)] for k, (a, b) in rng.items()}, "range_name": name if rng else ""})
    for group, src, key, title, meaning, limit in ARM + (LEG if legs else ()):
        if any(key not in q for s in "RL" for q in rows[src][s]):
            continue
        v = {s: [q[key] for q in rows[src][s]] for s in "RL"}
        judge = next((recs[j] for j in JUDGES if j in recs and key in recs[j]["values"] and key in PLAIN), None) if src == "girdle" else None
        rng, name = None, ""
        if judge is not None:
            rng = {s: band_at(judge, key, sex, [q["HT_elevation"] for q in rows["girdle"][s]], G[s]["rest_elevation"]) for s in "RL"}
            name = f"published range ({judge['authors'].split(',')[0].split(' ')[0]} {judge['year']})"
        elif limit is not None:
            lo, hi = limit if isinstance(limit, tuple) else lim[limit]["comfortable"]
            rng = {s: ([lo] * len(poses), [hi] * len(poses)) for s in "RL"}
            name = "expected range" if isinstance(limit, tuple) else "comfortable range"
        add(group, key, title, meaning, v, rng, name)
    for group, key, title, meaning, limit in TRUNK if legs else ():
        b = rows["body"]["body"]
        if any(q.get(key) is None for q in b):
            continue
        rng = None if limit is None else {"": ([limit[0]] * len(poses), [limit[1]] * len(poses))}
        add(group, key, title, meaning, {"": [q[key] for q in b]}, rng, "expected range", "" if key == "weight_on_foot" else "\u00b0")
    return out
