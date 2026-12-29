"""Hands, body and dumbbells against each other in every frame.

Distances are taken from the whole skin surface of the frame, not only from its points, to the exact solid of the equipment. Four different things are kept
apart: the hand on the handle (contact is wanted), the hand on the heads, any other part of the body in either
dumbbell, and the two dumbbells against each other. A small tolerance stands for skin that gives way; it is
reported as such and never as a pass for deeper penetration.
"""
from __future__ import annotations

import numpy as np

from .checks import CheckList, grade
from .coverage import FULL, Coverage, frame_list
from .meshops import gap
from .rotations import from_quat_wxyz
from .solids import CONTACT, DumbbellSolid, surface_distance

FINGERS = ("thumb", "index", "middle", "ring", "pinky")


def equipment_pose(eq, t):
    """(centre, rotation with columns = the dumbbell's local axes) at a fractional frame, as a runtime interpolates it."""
    from .press import dumbbell_axes
    from .rotations import slerp
    a = int(np.floor(t))
    u = t - a

    def at(f):
        q = eq["frames"][f]
        return np.array(q["centre"], float), (from_quat_wxyz(q["rotation"]) if "rotation" in q else dumbbell_axes(q["axis"], (0, 0, 1.0)))
    if u < 1e-9:
        return at(a)
    (c0, R0), (c1, R1) = at(a), at(a + 1)
    return c0 * (1 - u) + c1 * u, slerp(R0, R1, u)


def open_part(L, hand, tris, solid, near=0.005):
    """Largest part of the handle, in degrees round its axis, that no skin of the hand is near to. ``L``: skin in the dumbbell's own axes."""
    Q = [L[hand]]
    if tris is not None and len(tris):                           # hands with few points: the middles of edges and triangles count as well
        a, b, c = L[tris[:, 0]], L[tris[:, 1]], L[tris[:, 2]]
        Q += [(a + b) / 2, (b + c) / 2, (c + a) / 2, (a + b + c) / 3]
    Q = np.concatenate(Q)
    Q = Q[(np.abs(Q[:, 2]) < solid.half) & (np.hypot(Q[:, 0], Q[:, 1]) < solid.r + near)]
    if len(Q) < 2:
        return 360.0
    w = np.sort(np.degrees(np.arctan2(Q[:, 1], Q[:, 0])))
    return float(np.append(np.diff(w), w[0] + 360 - w[-1]).max())


def nearest(sdf, L, tris, d, known, reach=0.04):
    """Nearest distance of a skin to the solid, over its whole surface. ``known``: the nearest of its points; triangles up to 69 mm long are covered."""
    if not len(tris):
        return known
    t = tris[(d[tris] < known + reach).any(axis=1)]
    return min(known, float(surface_distance(sdf, L, t, d, below=known).min(initial=known)))


def check_equipment(stage, motion, definition=None, mode=FULL, step=4, subframes=1, version="", extra=(), hand_vertices=None):
    """``extra``: other visible meshes (hair, clothes) that must stay clear of the dumbbells."""
    body, sk = stage.body, stage.sk
    eqs = {s: e for s, e in motion["equipment"].items() if s in ("R", "L")}      # one weight in both hands: two_hands.check_hold
    solids = {s: DumbbellSolid({**e["definition"], **(definition or {})}) for s, e in eqs.items()}
    from .deform import bone_share, led_by
    from .grip import DIGITS
    hand = {}
    for s in eqs:
        b = lambda n: sk.side_bone(n, s)
        own = [b("hand")] + [b(f"{d}_0{j}") for d in DIGITS for j in (1, 2, 3)] + [b(f"metacarpal_{f}") for f in FINGERS[1:] if b(f"metacarpal_{f}") in stage.pkg.bone_index]
        hand[s] = bone_share(body, stage.pkg, own) > 0.5
        for d in DIGITS:
            hand[s, d] = bone_share(body, stage.pkg, [b(f"{d}_0{j}") for j in (1, 2, 3)]) > 0.5
        hand[s, "thumb_free"] = bone_share(body, stage.pkg, [b("thumb_02"), b("thumb_03")]) > 0.5      # the part of the thumb that can close; its base belongs to the palm
        # by the strongest bone, not by "more than half": on one source hand three bones share the skin of the thumb and none has half of it
        hand[s, "thumb_end"] = led_by(body, stage.pkg, [b("thumb_03")])
        hand[s, "fingers"] = led_by(body, stage.pkg, [b(f"{d}_0{j}") for d in DIGITS[1:] for j in (1, 2, 3)])
        tris = np.asarray(getattr(body, "tris", np.zeros((0, 3), int)))
        m = hand[s][tris].any(axis=1) if len(tris) else np.zeros(0, bool)
        hand[s, "tris"], hand[s, "rest"] = tris[m], tris[~m]
        for k in ("thumb_free", "thumb_end", "fingers"):
            hand[s, k, "tris"] = tris[hand[s, k][tris].all(axis=1)] if len(tris) else tris
    n = stage.n
    times = list(frame_list(n, mode, step))
    if mode == FULL and subframes:
        times = sorted(times + [f + (k + 1) / (subframes + 1) for f in range(n - 1) for k in range(subframes)])
    rows = {s: {k: [] for k in ("deep", "soft", "touch", "worst", "head_worst", "body_n", "body_worst", "tilt", "slip", "digits", "thumb", "open", "surface")} for s in eqs}
    bench = None
    if motion.get("support"):
        from .support import RestCheck
        bench = RestCheck(stage, motion, extra)
    both, at_body, at_hand, at_thumb, seen = [], {s: {} for s in eqs}, {s: {} for s in eqs}, {s: {} for s in eqs}, {}
    first = {}
    mesh = {s: q.mesh(48)[0] for s, q in solids.items()}
    for t in times:
        key = stage_key(stage, eqs, t)
        if key in seen:                                          # same skeleton and equipment pose as a frame already measured
            for s in eqs:
                for k in rows[s]:
                    rows[s][k].append(rows[s][k][seen[key]])
            both.append(both[seen[key]])
            if bench:
                bench.repeat(seen[key])
            continue
        seen[key] = len(both)
        X = stage.positions(t)
        Z = [stage.positions(t, m) for m in extra]
        P = stage.pose(t)
        frame = {}
        for s, e in eqs.items():
            c, R = equipment_pose(e, t)
            frame[s] = c, R
            dh, dp = solids[s].sdf_parts((X - c) @ R)
            d = np.minimum(dh, dp)
            h = hand[s]
            r = rows[s]
            r["deep"].append(int((d[h] < -CONTACT["tolerance"]).sum()))
            r["soft"].append(int(((d[h] >= -CONTACT["tolerance"]) & (d[h] < -CONTACT["touch"])).sum()))
            r["touch"].append(int((np.abs(dh[h]) <= CONTACT["touch"]).sum()))
            r["worst"].append(float(-min(dh[h].min(), 0) * 1000))
            q = hand[s, "tris"]                                  # the whole skin surface, also between its points
            low = surface_distance(solids[s].sdf, (X - c) @ R, q, d, below=-CONTACT["touch"]) if len(q) else np.zeros(0)
            r["surface"].append(float(-min(d[h].min(), low.min(initial=0), 0) * 1000))
            r["head_worst"].append(float(dp[h].min() * 1000))
            o = np.where(~h)[0]
            r["body_n"].append(int((d[o] < 0).sum() + sum((solids[s].sdf((q - c) @ R) < 0).sum() for q in Z)))
            i = o[int(d[o].argmin())]
            w = 1000 * nearest(solids[s].sdf, (X - c) @ R, hand[s, "rest"], d, float(d[i]))
            for m, q in zip(extra, Z):
                L = (q - c) @ R
                dq = solids[s].sdf(L)
                w = min(w, 1000 * nearest(solids[s].sdf, L, np.asarray(getattr(m, "tris", np.zeros((0, 3), int))), dq, float(dq.min())))
            r["body_worst"].append(w)
            at_body[s][t] = int(i)
            at_hand[s][t] = int(np.where(h)[0][int(d[h].argmin())])
            if len(low) and low.min() < d[at_hand[s][t]]:
                q = hand[s, "tris"][int(low.argmin())]
                at_hand[s][t] = int(q[d[q].argmin()])
            r["tilt"].append(float(np.degrees(np.arcsin(min(1, abs(R[2, 2]))))))
            H = P[sk.side_bone("hand", s)]
            rel = H[:3, :3].T @ (c - H[:3, 3]), H[:3, :3].T @ R
            first.setdefault(s, rel)
            r["slip"].append(float(np.linalg.norm(rel[0] - first[s][0]) * 1000 + 16 * np.arccos(np.clip((np.trace(first[s][1].T @ rel[1]) - 1) / 2, -1, 1))))
            r["digits"].append(sum(bool((np.abs(dh[hand[s, g]]) <= CONTACT["touch"]).any()) for g in DIGITS[1:]))
            q = np.where(hand[s, "thumb_free"])[0]
            at_thumb[s][t] = int(q[dh[q].argmin()])
            w = nearest(solids[s].handle.sdf, (X - c) @ R, hand[s, "thumb_free", "tris"], dh, float(dh[at_thumb[s][t]]))
            if w > CONTACT["touch"]:                             # not on the handle: then it should lie on a finger, as in a closed fist
                w = min(w, gap(X, np.where(hand[s, "thumb_end"])[0], hand[s, "thumb_end", "tris"], np.where(hand[s, "fingers"])[0], hand[s, "fingers", "tris"]))
            r["thumb"].append(float(max(w, 0) * 1000))
            r["open"].append(open_part((X - c) @ R, h, hand[s, "tris"], solids[s]))
        if bench:
            bench.add(X, Z, [mesh[s] @ frame[s][1].T + frame[s][0] for s in eqs])
        if len(eqs) == 2:
            (c0, R0), (c1, R1) = frame["R"], frame["L"]
            both.append(float(min(solids["L"].sdf((mesh["R"] @ R0.T + c0 - c1) @ R1).min(), solids["R"].sdf((mesh["L"] @ R1.T + c1 - c0) @ R0).min()) * 1000))
        else:
            both.append(float("inf"))
    whole = sum(float(t).is_integer() for t in times)
    cov = Coverage(mode, {"frames": (whole, n), "body vertices": (body.n, body.n)}, subframes=len(times) - whole,
                   includes=[m.name for m in extra] + ["exact handle and head solids", f"{len(seen)} distinct poses among {len(times)} evaluated moments"])
    cl = CheckList("equipment", stage.pkg.meta["name"], version)
    lim = motion.get("checks", {})
    path = "press path" if motion.get("modules", {}).get("arms", "forearm") == "forearm" else "exercise path"
    for s, r in rows.items():
        a = {k: np.array(v, float) for k, v in r.items()}
        i = int(a["surface"].argmax())
        w = a["surface"][i]
        cl.add("grip.too_deep", "Hand sinking into the dumbbell", grade(w, 1000 * CONTACT["touch"], 1000 * CONTACT["tolerance"]), cov, side=s, region="hand",
               frame=times[i], value=w, unit="mm inside at the deepest place", expected="up to 2, soft skin gives (fails above 4)", problem="the hand passes into the metal",
               layer="grip", highlight={"vertices": [at_hand[s].get(times[i], 0)]},
               note=f"whole skin surface, also between its points; {int(a['deep'].max())} skin points more than 4 mm inside, {int(a['soft'].max())} points 2-4 mm; "
                    f"{int(a['touch'].min())}-{int(a['touch'].max())} points in contact (within 2 mm)")
        j = int(a["digits"].argmin())
        cl.add("grip.contact", "Fingers lie on the handle", "ok" if a["digits"][j] == 4 else ("warn" if a["digits"][j] >= 3 else "fail"), cov, side=s, region="hand", frame=times[j],
               value=a["digits"][j], unit="of 4 fingers touching", expected="4", problem="a finger does not touch the handle", layer="grip")
        cl.series("grip.thumb", "Thumb rests on the handle or on a finger", a["thumb"], 1000 * CONTACT["touch"], 15.0, cov, frames=times, side=s, region="hand", unit="mm away from both",
                  problem="the thumb hangs in the air", layer="grip", provisional=True, highlight={"vertices": [at_thumb[s].get(times[int(a["thumb"].argmax())], 0)]})
        cl.series("grip.closed", "The hand closes round the handle", a["open"], 120, 180, cov, frames=times, side=s, region="hand", unit="degrees of the handle left open",
                  problem="the handle is not enclosed; from 180 degrees on it could be pulled out without opening the hand", layer="grip", provisional=True)
        j = int(a["head_worst"].argmin())
        w = a["head_worst"][j]
        cl.add("grip.heads", "Hand against the dumbbell heads", "fail" if w < -2 else ("warn" if w < 0 else "ok"), cov, side=s, region="hand", frame=times[j], value=w, unit="mm clearance",
               expected="0 mm or more", problem="the hand cuts into a dumbbell head", layer="grip", highlight={"vertices": [at_hand[s].get(times[j], 0)]})
        j = int(np.lexsort((a["body_worst"], -a["body_n"]))[0])
        w = a["body_worst"].min()
        need = 1000 * lim.get("body_clearance_m", 0.01)
        cl.add("equipment.body", "Dumbbell against the body", "fail" if a["body_n"].max() or w < 0 else ("warn" if w < need else "ok"), cov, side=s, region="body, other arm, hair and clothes",
               frame=times[j if a["body_n"].max() else int(a["body_worst"].argmin())], value=a["body_n"].max() if a["body_n"].max() else w,
               unit="skin points inside the dumbbell" if a["body_n"].max() else "mm clearance", expected=f"none inside, {need:g} mm clearance", problem="the dumbbell passes into the body" if a["body_n"].max() else "the dumbbell passes very close to the body",
               layer=path, highlight={"vertices": [at_body[s].get(times[j], 0)]}, note=f"nearest {w:.1f} mm")
        if lim.get("handle_level", True):                        # an exercise in which the hand turns over (a curl) says that its handle is not meant to stay level
            cl.series("equipment.level", "Handle is held level", a["tilt"], 8, 15, cov, frames=times, side=s, region="hand", unit="degrees from level", problem="the dumbbell hangs at an angle",
                      layer="wrist", provisional=True)
        cl.series("equipment.slip", "Handle does not slip in the hand", a["slip"], 0.5, 2.0, cov, frames=times, side=s, region="hand", unit="mm",
                  problem="the handle moves inside the closed hand", layer="equipment animation")
    if len(eqs) == 2:
        need = 1000 * lim.get("dumbbell_clearance_m", 0.01)
        cl.series("equipment.pair", "The two dumbbells stay apart", both, need, 0.0, cov, frames=times, higher_is_worse=False, region="dumbbells", unit="mm between them",
                  problem="the dumbbells touch or pass through each other", layer=path)
    if bench:
        bench.report(cl, times, cov)
    if "both" in motion["equipment"]:
        from .two_hands import check_hold
        check_hold(cl, stage, motion, times, extra, cov, 1000 * lim.get("body_clearance_m", 0.01))
    series = {"times": [float(t) for t in times], "between_dumbbells_mm": both, **{f"{k}_{s}": v for s, r in rows.items() for k, v in r.items()}}
    return cl, series


def stage_key(stage, eqs, t):
    if stage.recorded:
        return float(t)                                          # recorded geometry: every frame is measured on its own
    b = stage.basis(t)
    v = [np.round(np.asarray(b[k], float)[:3] * 1e7).astype(np.int64).tobytes() for k in sorted(b)]
    for s in sorted(eqs):
        c, R = equipment_pose(eqs[s], t)
        v.append(np.round(np.concatenate([c, R.ravel()]) * 1e7).astype(np.int64).tobytes())
    return b"".join(v)
