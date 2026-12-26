"""Two movements of the same exercise on the same skeleton, side by side: a *reference* made elsewhere and the engine's own.

Compared is what means the same in both: joint angles after the recommendation of the International Society of Biomechanics, the way of hands, elbows and weights
against the standing body, and timing. The two need not have the same tempo, so apart from the timing everything is compared at the same share of the lift
(0 = lowest, 1 = highest place of the weights), going up and coming down.

A difference is not an error by itself, of either side. Where measurements of living people exist (``data/evidence_v*.json``, only sources whose role is to judge), both movements
are put against the same published range; where none exist, the table says so.
"""
from __future__ import annotations

import numpy as np

from .equipment_checks import equipment_pose
from .exercise import poses_from_motion
from .isb import Frames
from .reference import FULL_ELEVATION, band_at, girdle_series, load_evidence
from .skeleton_checks import elbow_series

SHARES = (0.0, 0.25, 0.5, 0.75, 1.0)
HOLD = 0.02                          # within this share of the way the weight counts as resting at the bottom or the top
# key, title, unit, column of the published ranges
MEASURES = [("arm_raised", "Arm raised against the chest", "deg", None), ("arm_plane", "Direction of the raised arm (0 sideways, 90 forwards)", "deg", None),
            ("arm_in_socket", "Arm raised in the shoulder joint, change from standing", "deg", None),
            ("blade_up", "Shoulder blade turns up, change from standing", "deg", "ST_upward_rotation"), ("blade_back", "Shoulder blade tips back, change from standing", "deg", "ST_posterior_tilt"),
            ("blade_out", "Shoulder blade turns out, change from standing", "deg", "ST_external_rotation"), ("collar_back", "Collarbone goes back, change from standing", "deg", "SC_retraction"),
            ("collar_up", "Collarbone rises, change from standing", "deg", "SC_elevation"), ("collar_roll", "Collarbone rolls back, change from standing", "deg", "SC_posterior_rotation"),
            ("elbow_bend", "Elbow bend", "deg", None), ("elbow_sideways", "Elbow bends sideways, change from standing", "deg", None), ("forearm_turn", "Forearm turned, palm inwards positive", "deg", None),
            ("forearm_in", "Forearm leans to the middle", "deg", None), ("forearm_forward", "Forearm leans forward", "deg", None),
            ("wrist_back", "Wrist bent back", "deg", None), ("wrist_side", "Wrist bent to the thumb side", "deg", None),
            ("shoulder_lift", "Centre of the shoulder joint, height against the chest above standing", "mm", None), ("chest_back", "Chest tipped back, change from standing", "deg", None), ("elbow_out", "Elbow, distance from the middle of the body", "mm", None),
            ("elbow_front", "Elbow in front of the standing shoulder joint", "mm", None),
            ("weight_height", "Weight, height above the standing shoulder joint", "mm", None), ("weight_out", "Weight, distance from the middle of the body", "mm", None),
            ("weight_front", "Weight in front of the standing shoulder joint", "mm", None), ("weight_tilt", "Handle, slope against level", "deg", None),
            ("weight_turn", "Handle, turned away from straight across", "deg", None)]
TITLE = {k: t for k, t, _, _ in MEASURES}


def course(sk, motion, poses=None):
    """{side: {measure: value per frame}}. Places in the room are counted from where the model stands in this clip: a clip may put the whole model higher, lower or
    beside its standing place, and that must not be taken for a movement."""
    poses = poses or poses_from_motion(sk, motion)
    rest = sk.fk({})
    stands = poses[0]["pelvis"][:3, 3] - rest["pelvis"][:3, 3]
    chest = [P["spine_03"] @ np.linalg.inv(rest["spine_03"]) for P in poses]
    up, fwd, right = (np.asarray(v, float) for v in (sk.up, sk.forward, sk.anatomical_right))
    girdle = girdle_series(sk, poses)
    out = {}
    for s in "RL":
        at = lambda P, n: np.asarray(sk.landmark_world(P, f"{n}_{s}"))
        lateral = right if s == "R" else -right
        g0 = at(rest, "GH")
        arm, _ = elbow_series(sk, poses, s)
        G = girdle[s]["frames"]
        col = lambda rows, k: np.array([q.get(k, np.nan) for q in rows], float)
        q = {"arm_raised": col(G, "HT_elevation"), "arm_plane": col(G, "HT_plane"), "arm_in_socket": col(G, "GH_elevation"), "blade_up": col(G, "ST_upward_rotation"),
             "blade_back": col(G, "ST_posterior_tilt"), "blade_out": col(G, "ST_external_rotation"), "collar_back": col(G, "SC_retraction"), "collar_up": col(G, "SC_elevation"),
             "collar_roll": col(G, "SC_posterior_rotation"), "elbow_bend": col(arm, "flexion"), "elbow_sideways": col(arm, "sideways"), "forearm_turn": col(arm, "rotation"),
             "forearm_in": col(arm, "lean_in"), "forearm_forward": col(arm, "lean_forward"), "wrist_back": col(arm, "wrist_back"), "wrist_side": col(arm, "wrist_side")}
        middle = 0.5 * (np.asarray(sk.landmark_world(rest, "GH_R")) + np.asarray(sk.landmark_world(rest, "GH_L")))
        el = np.array([at(P, "EJC") for P in poses]) - stands
        gh = np.array([D[:3, :3].T @ (at(P, "GH") - D[:3, 3]) for P, D in zip(poses, chest)])       # as seen from the chest
        q |= {"shoulder_lift": (gh - g0) @ up * 1000, "chest_back": np.degrees([np.arctan2(-(D[:3, :3] @ up) @ fwd, (D[:3, :3] @ up) @ up) for D in chest]), "elbow_out": (el - middle) @ lateral * 1000, "elbow_front": (el - g0) @ fwd * 1000}
        if s in motion.get("equipment", {}):
            eq = [equipment_pose(motion["equipment"][s], f) for f in range(len(poses))]
            c, z = np.array([e[0] for e in eq]) - stands, np.array([e[1][:, 2] for e in eq])
            z = z * np.sign(-(z @ lateral))[:, None]                 # towards the middle of the body
            q |= {"weight_height": (c - g0) @ up * 1000, "weight_out": (c - middle) @ lateral * 1000, "weight_front": (c - g0) @ fwd * 1000,
                  "weight_tilt": np.degrees(np.arcsin(np.clip(z @ up, -1, 1))), "weight_turn": np.degrees(np.arctan2(-(z @ fwd), -(z @ lateral)))}
        out[s] = {"rest_elevation": girdle[s]["rest_elevation"], **q}
    return out


def lifts(height):
    """[(leaves the bottom, reaches the top, leaves the top, reaches the bottom)] in frames, one per repetition; the last value is None when the clip ends before."""
    h = np.asarray(height, float)
    lo, span = h.min(), np.ptp(h)
    if span < 1e-6:
        return []
    u = (h - lo) / span
    out, n, i = [], len(u), 0
    while i < n:
        up = next((k for k in range(i, n) if u[k] > HOLD), None)
        top = next((k for k in range(up, n) if u[k] >= 1 - HOLD), None) if up is not None else None
        if top is None:
            break
        off = next((k for k in range(top, n) if u[k] < 1 - HOLD), None)
        low = next((k for k in range(off, n) if u[k] <= HOLD), None) if off is not None else None
        out.append((max(up - 1, 0), top, off - 1 if off is not None else None, low))
        if low is None:
            break
        i = low
    return out


def at_shares(values, height, a, b, shares=SHARES):
    """Values where the weight has done the given shares of its way between frames a and b (rising or falling)."""
    h, v = np.asarray(height, float)[a:b + 1], np.asarray(values, float)[a:b + 1]
    if h[0] > h[-1]:
        h, v = h[::-1], v[::-1]
    u = np.maximum.accumulate((h - h[0]) / (h[-1] - h[0]))
    k = np.r_[True, np.diff(u) > 1e-9]                               # held places give the first of their frames
    return np.interp(shares, u[k], v[k])


def timing(height, fps):
    """Seconds of each part of every repetition."""
    out = []
    for a, b, c, d in lifts(height):
        r = {"raising_s": (b - a) / fps, "at_the_top_s": (c - b) / fps if c is not None else None, "lowering_s": (d - c) / fps if d is not None else None}
        v = np.abs(np.gradient(np.asarray(height, float))) * fps / 1000
        r |= {"fastest_raising_m_per_s": float(v[a:b + 1].max()), "fastest_lowering_m_per_s": float(v[c:d + 1].max()) if d is not None else None}
        out.append({k: None if x is None else round(x, 3) for k, x in r.items()})
    return out


def compare(sk, reference, own, evidence=None, shares=SHARES):
    """The whole comparison as plain data: timing, range of every measure, and its values at equal shares of the lift for both movements."""
    ev = evidence or load_evidence()
    judge = {k: r for r in ev["records"] if r["role"] == "validator" for k in r["values"]}
    sex = sk.meta.get("sex", "male")
    A, B = course(sk, reference), course(sk, own)
    out = {"format": "hgpt.reference_comparison/1", "shares_of_the_lift": list(shares), "hold": HOLD, "timing": {}, "rows": [],
           "note": "a difference is not an error by itself; 'published' is the range of living people at that height of the arm, where a study was found"}
    for s in "RL":
        out["timing"][s] = {"reference": timing(A[s]["weight_height"], reference["fps"]), "own": timing(B[s]["weight_height"], own["fps"])}
        way = {n: lifts(Q[s]["weight_height"]) for n, Q in (("reference", A), ("own", B))}
        for direction, cut in (("up", (0, 1)), ("down", (2, 3))):
            ends = {n: (w[0][cut[0]], w[0][cut[1]]) if w and w[0][cut[1]] is not None else None for n, w in way.items()}
            if None in ends.values():
                continue
            for key, title, unit, column in MEASURES:
                if key not in A[s] or key not in B[s]:
                    continue
                v = {n: at_shares(Q[s][key], Q[s]["weight_height"], *ends[n], shares) for n, Q in (("reference", A), ("own", B))}
                row = {"measure": key, "title": title, "unit": unit, "side": s, "direction": direction, **{n: [round(float(x), 1) for x in q] for n, q in v.items()},
                       "difference": [round(float(x), 1) for x in v["own"] - v["reference"]]}
                row["largest_difference"] = max(row["difference"], key=abs)
                if column in judge:
                    row["published"] = {"source": judge[column]["id"]}
                    for n, Q in (("reference", A), ("own", B)):
                        e = at_shares(Q[s]["arm_raised"], Q[s]["weight_height"], *ends[n], shares)
                        lo, hi = band_at(judge[column], column, sex, e, Q[s]["rest_elevation"])
                        row["published"][n] = [[round(float(a), 1), round(float(b), 1)] for a, b in zip(lo, hi)]
                        row["published"][f"{n}_inside"] = [bool(a <= x <= b) for a, x, b in zip(lo, v[n], hi)]
                out["rows"].append(row)
    out["repetitions_differ"] = {n: _uneven(Q) for n, Q in (("reference", A), ("own", B))}
    out["sides_differ"] = {n: {k: round(float(np.abs(Q["R"][k] - Q["L"][k]).max()), 1) for k in ("arm_raised", "elbow_bend", "weight_height")} for n, Q in (("reference", A), ("own", B))}
    return out


def _uneven(Q):
    """Largest difference between the first and the second repetition at equal shares of the lift."""
    out = {}
    for k in ("arm_raised", "elbow_bend", "weight_out"):
        worst = 0.0
        for s in "RL":
            w = lifts(Q[s]["weight_height"])
            if len(w) > 1:
                p = [at_shares(Q[s][k], Q[s]["weight_height"], a, b) for a, b, _, _ in w[:2]]
                worst = max(worst, float(np.abs(p[0] - p[1]).max()))
        out[k] = round(worst, 1)
    return out


def table(c, sides="R", direction="up"):
    """Markdown rows of a comparison for people: value of the reference / of the engine at every share."""
    head = ["| | " + " | ".join(f"{100 * u:.0f} %" for u in c["shares_of_the_lift"]) + " | published range at the top |", "|---" * (len(c["shares_of_the_lift"]) + 2) + "|"]
    for r in c["rows"]:
        if r["side"] != sides or r["direction"] != direction:
            continue
        p = r.get("published")
        cells = " | ".join(f"{a:.0f} / {b:.0f}" for a, b in zip(r["reference"], r["own"]))
        band = f"{p['own'][-1][0]:.0f} to {p['own'][-1][1]:.0f}" if p else "–"
        head.append(f"| {r['title']} ({r['unit'].replace('deg', '°')}) | {cells} | {band} |")
    return "\n".join(head)
