"""Layer 4 - model-specific adaptation.

Places the ISB landmarks on a model's skeleton from its rest pose, by explicit,
documented rules. Every landmark made here is flagged ``estimated=True``: it is
placed from joint centres and typical offsets, not palpated or measured on
imaging. Owner-measured or reference-fitted landmarks can replace them in the
profile (set ``estimated`` false and record the source in ``note``).

The rules read only joint centres (bone heads), the profile's anatomical axes
and fixed offsets in metres. Nothing here changes a bone.
"""
from __future__ import annotations

import numpy as np

from .rotations import unit
from .skeleton import Skeleton

# Offsets in metres for a 1.82 m adult male. ``scale`` multiplies them for other
# statures (stature / 1.82).
OFFSETS = {
    "IJ_fwd": 0.11, "IJ_down": 0.045,
    "PX_fwd": 0.17, "PX_down": 0.02,
    "AA_lat": 0.030, "AA_back": 0.030, "AA_down": 0.010,
    "TS_lat": 0.075, "TS_down": 0.050,
    "AI_lat": 0.090, "AI_down_from_TS": 0.125,
    "epicondyle_half": 0.032,
    "styloid_half": 0.025,
    "ASIS_lat_from_HJC": 0.030, "ASIS_fwd": 0.055, "ASIS_up_from_HJC": 0.075,
    "PSIS_lat": 0.045, "PSIS_back": 0.085, "PSIS_up_from_HJC": 0.090,
    "condyle_half": 0.045,
    "malleolus_half": 0.035,
    "clavicle_sup": 0.02,
}


def _perp(v, axis):
    axis = unit(axis)
    v = np.asarray(v, float)
    return unit(v - np.dot(v, axis) * axis)


def back_posterior(surface, x, z):
    """Bilinear sample of the posterior skin coordinate and its gradient at (x, z)."""
    g = np.asarray(surface["posterior"], float)
    fx = np.clip((x - surface["x0"]) / surface["d"], 0, surface["nx"] - 1.001)
    fz = np.clip((z - surface["z0"]) / surface["d"], 0, surface["nz"] - 1.001)
    i, j = int(fz), int(fx)
    tz, tx = fz - i, fx - j
    v00, v01, v10, v11 = g[i, j], g[i, j + 1], g[i + 1, j], g[i + 1, j + 1]
    val = (v00 * (1 - tx) + v01 * tx) * (1 - tz) + (v10 * (1 - tx) + v11 * tx) * tz
    gx = ((v01 - v00) * (1 - tz) + (v11 - v10) * tz) / surface["d"]
    gz = ((v10 - v00) * (1 - tx) + (v11 - v01) * tx) / surface["d"]
    return float(val), float(gx), float(gz)


def on_back_surface(p, surface, inset, forward):
    """Point p moved along the anteroposterior axis onto the back skin, ``inset`` m inside."""
    post, gx, gz = back_posterior(surface, p[0], p[2])
    q = np.array(p, float)
    q[1] = surface["back_sign"] * (post - inset * np.sqrt(1 + gx * gx + gz * gz))
    return q


SOFT_TISSUE_OVER_SCAPULA_M = 0.015   # skin + trapezius/latissimus over TS and AI (typical, lean adult)


def place_landmarks(skel: Skeleton, stature_m: float = 1.82, back_surface=None) -> list[str]:
    s = stature_m / 1.82
    o = {k: v * s for k, v in OFFSETS.items()}
    fwd, up, right = skel.forward, skel.up, skel.anatomical_right
    B = skel.bones
    H = lambda n: B[n].head.copy()
    put = skel.landmark_local_from_world
    made = []

    def add(name, bone, p, note):
        put(name, bone, p, True, note)
        made.append(name)

    c7 = H("neck")
    t8 = H("spine_03")
    add("C7", "spine_03", c7, "neck joint centre")
    add("T8", "spine_03", t8, "spine_03 joint centre")
    add("IJ", "spine_03", c7 + fwd * o["IJ_fwd"] - up * o["IJ_down"], "C7 + typical offset")
    add("PX", "spine_03", t8 + fwd * o["PX_fwd"] - up * o["PX_down"], "T8 + typical offset")

    for side in ("R", "L"):
        lat = right if side == "R" else -right
        sb = lambda base: skel.side_bone(base, side)
        clav, scap, ua, fa, hand = sb("clavicle"), sb("scapula"), sb("upperarm"), sb("forearm"), sb("hand")
        sc = H(clav)
        # the AC joint is the lateral end of the clavicle (bone tail). The scapula bone's head
        # is not necessarily there (Male 07c: 3.8 cm medial, 7.8 cm lower), so the acromial
        # point is stored twice: on the scapula (AC) and on the clavicle (ACC) for congruence.
        ac = B[clav].tail.copy()
        add(f"SC_{side}", clav, sc, "clavicle head")
        add(f"AC_{side}", scap, ac, "clavicle tail, carried by the scapula (acromion side)")
        add(f"ACC_{side}", clav, ac, "clavicle tail, carried by the clavicle")
        add(f"CLAVSUP_{side}", clav, (sc + ac) / 2 + up * o["clavicle_sup"],
            "superior marker for clavicle axial rotation")
        add(f"AA_{side}", scap, ac + lat * o["AA_lat"] - fwd * o["AA_back"] - up * o["AA_down"],
            "acromial angle from AC")
        mid = np.dot(c7, right) * right            # midline point on the right axis
        glide = sb("scap_glide")
        if glide in B:
            depth_pt = H(glide)
            note = "medial border depth from scap_glide helper"
        else:
            depth_pt = ac - fwd * 0.05
            note = "medial border depth from AC"
        ts = (depth_pt - np.dot(depth_pt, right) * right) + mid + lat * o["TS_lat"]
        ts = ts - np.dot(ts - ac, up) * up - up * o["TS_down"]
        ai = ts + lat * (o["AI_lat"] - o["TS_lat"]) - up * o["AI_down_from_TS"]
        if back_surface:
            inset = SOFT_TISSUE_OVER_SCAPULA_M * s
            ts = on_back_surface(ts, back_surface, inset, fwd)
            ai = on_back_surface(ai, back_surface, inset, fwd)
            note = f"on the fitted back skin surface, {inset * 1000:.0f} mm inside"
        add(f"TS_{side}", scap, ts, note)
        add(f"AI_{side}", scap, ai, "inferior angle below TS; " + note)

        gh, el = H(ua), H(fa)
        add(f"GH_{side}", ua, gh, "upperarm head (glenohumeral centre)")
        lat_h = _perp(lat, gh - el)
        add(f"EL_{side}", ua, el + lat_h * o["epicondyle_half"], "elbow centre + lateral")
        add(f"EM_{side}", ua, el - lat_h * o["epicondyle_half"], "elbow centre - lateral")
        wr = H(hand)
        thumb = sb("thumb_01")
        radial = _perp((H(thumb) if thumb in B else wr + lat) - wr, wr - el)
        add(f"RS_{side}", hand, wr + radial * o["styloid_half"], "wrist centre toward thumb")
        add(f"US_{side}", hand, wr - radial * o["styloid_half"], "wrist centre away from thumb")

        hjc = H(sb("thigh"))
        add(f"HJC_{side}", sb("thigh"), hjc, "thigh head")
        add(f"ASIS_{side}", "pelvis", hjc + lat * o["ASIS_lat_from_HJC"] + fwd * o["ASIS_fwd"] + up * o["ASIS_up_from_HJC"],
            "from hip centre")
        p0 = H("pelvis")
        base = p0 + up * np.dot(hjc - p0, up)          # pelvis centre at hip-centre height
        add(f"PSIS_{side}", "pelvis", base + lat * o["PSIS_lat"] - fwd * o["PSIS_back"] + up * o["PSIS_up_from_HJC"],
            "from pelvis centre")
        kn = H(sb("shin"))
        lat_k = _perp(lat, hjc - kn)
        add(f"FE_L_{side}", sb("thigh"), kn + lat_k * o["condyle_half"], "knee centre + lateral")
        add(f"FE_M_{side}", sb("thigh"), kn - lat_k * o["condyle_half"], "knee centre - lateral")
        an = H(sb("foot"))
        lat_a = _perp(lat, kn - an)
        add(f"LM_{side}", sb("shin"), an + lat_a * o["malleolus_half"], "ankle centre + lateral")
        add(f"MM_{side}", sb("shin"), an - lat_a * o["malleolus_half"], "ankle centre - lateral")
        add(f"TOE_{side}", sb("foot"), H(sb("toe")), "toe joint")
    skel.meta.setdefault("landmark_rules", {"offsets_m_at_1.82": OFFSETS, "stature_m": stature_m})
    return made
