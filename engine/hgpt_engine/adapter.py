"""Model adaptation layer: everything that is specific to one character, in one place.

Two parts, kept apart on purpose:

* an adapter **config** (``engine/adapters/<model>.json``): names, roles, bone ownership, rules
  and tissue allowances, known limitations. No coordinates, so it can live in the public repo;
* the **calibration** computed from a private model package: landmark positions, anatomical joint
  centres and axes, the thorax. It is written next to the private model files, never committed.

Anatomical landmarks are independent of bone origins. A rig bone is only a carrier: where its
origin is not where the anatomical point is (male elbow, clavicle end, scapula), the calibration
records the offset and the solvers use the landmark. No rig bone is ever moved.

Every landmark is checked against the approved rest surface: its depth under the skin must fall in
the range that is anatomically plausible for that point. A landmark outside the body, or buried
where bone is subcutaneous, is reported as invalid (v0.2 had several; see ``validate_landmarks``).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from . import meshops as mo
from .rotations import axis_angle, unit
from .skeleton import Skeleton
from .thorax import ThoraxModel, calibrate

ADAPTERS = Path(__file__).resolve().parent.parent / "adapters"
CONFIG_FORMAT, CALIBRATION_FORMAT = "hgpt.model_adapter/1", "hgpt.model_calibration/1"

# Right scapula in its ISB frame (x anterior, y superior, z lateral), origin at the acromial angle,
# millimetres for a 1.77 m adult. Lengths follow the published ranges in data/evidence_v1.json
# (spine 134 +/- 12, length 136-155, breadth 95 +/- 8); the arrangement is a typical adult shape.
SCAPULA_TEMPLATE = {
    "AA": (0, 0, 0), "TS": (0, 0, -121), "AI": (0, -104, -110), "SA": (12, 38, -107),
    "AC": (24, 9, -20), "GH": (20, -29, -5), "GC": (16, -30, -29), "CP": (52, -14, -27),
    "MB1": (3, -34, -120), "MB2": (3, -70, -116), "LB1": (10, -62, -52), "LB2": (4, -86, -84),
    "SB": (7, -48, -84), "ACL": (16, 3, 10),
}
SCAPULA_NAMES = {
    "AA": "acromial angle", "TS": "trigonum spinae", "AI": "inferior angle", "SA": "superior angle",
    "AC": "acromioclavicular joint", "GC": "glenoid centre", "CP": "coracoid process",
    "MB1": "medial border, upper", "MB2": "medial border, lower", "LB1": "lateral border, upper",
    "LB2": "lateral border, lower", "SB": "scapular body centre", "ACL": "lateral acromion edge",
}
# published size, mm (mean, sd); male: von Schroeder 2001 (as quoted in search excerpts, mixed-sex cadavers);
# female: the same values times the published female/male length ratio 0.88
PUBLISHED_SCAPULA = {"male": {"spine_length_mm": [134, 12], "height_mm": [155, 16]},
                     "female": {"spine_length_mm": [118, 11], "height_mm": [136, 14]}}
# costal (rib-facing) contact points and the tissue between bone and ribs is what the solver keeps
CONTACT_POINTS = ("TS", "SA", "MB1", "MB2", "AI", "LB2", "SB")

# plausible depth of each landmark under the skin at rest, mm: (minimum, maximum)
DEPTH_RANGE_MM = {
    "IJ": (2, 20), "PX": (3, 35), "C7": (4, 30), "T8": (4, 45), "SC": (4, 30), "AC": (3, 20), "AA": (3, 32),
    "TS": (6, 45), "AI": (6, 45), "SA": (10, 60), "GH": (28, 75), "GC": (35, 95), "EL": (3, 22), "EM": (3, 22),
    "EJC": (25, 70), "RS": (2, 14), "US": (2, 14), "WJC": (12, 40),
}

# Rules that came after v0.3. They are added to a model's own ``landmark_rules`` only when they are asked for, so that every earlier calibration can be repeated.
RULES = {
    "v3": {},
    "v4": {
        # The point of the elbow has only skin over it, so the hinge lies a known distance in front of the skin at the back of the elbow: thickness of the ulna
        # behind its notch (17.8 mm) + depth of the notch (10.2 to 11.5 mm), both measured on dry bones, at 1.77 m stature, + skin (an assumption).
        # A rig whose forearm bone starts far too close to the bend swings the forearm round the wrong point: the bent elbow grows long and round.
        "elbow_axis_to_ulna_back_mm": 28.6, "elbow_skin_mm": 5.0,
        "elbow_tolerance_mm": 8.0,     # the rule is no better than this; a joint that is closer is left where the rig has it
    },
}


def load_config(name_or_path) -> dict:
    p = Path(name_or_path)
    if not p.exists():
        p = ADAPTERS / f"{name_or_path}.json"
    c = json.loads(p.read_text())
    errs = validate_config(c)
    if errs:
        raise ValueError(f"{p.name}: " + "; ".join(errs))
    return c


def validate_config(c: dict) -> list[str]:
    errs = []
    if c.get("format") != CONFIG_FORMAT:
        errs.append(f"format must be {CONFIG_FORMAT!r}")
    for k in ("model", "sex", "source_sha256", "side_mapping", "ownership", "landmark_rules", "limitations"):
        if k not in c:
            errs.append(f"missing {k}")
    own = c.get("ownership", {})
    seen = {}
    for owner, d in own.items():
        for b in d.get("bones", []):
            if b in seen:
                errs.append(f"bone {b} is owned twice: {seen[b]} and {owner}")
            seen[b] = owner
    return errs


# ------------------------------------------------------------------ surface helpers (rest space)
def ray_hits(P, tris, x, z, axis=1):
    """Coordinates along ``axis`` where the line at (x, z) crosses the surface."""
    o = [i for i in range(3) if i != axis]
    A = P[tris][:, :, o]
    a, b, c = A[:, 0], A[:, 1], A[:, 2]
    p = np.array([x, z])
    lo, hi = A.min(1), A.max(1)
    m = ((lo <= p) & (hi >= p)).all(1)
    a, b, c, t = a[m], b[m], c[m], tris[m]
    v0, v1, v2 = b - a, c - a, p - a
    den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
    ok = np.abs(den) > 1e-14
    v = np.where(ok, (v2[:, 0] * v1[:, 1] - v1[:, 0] * v2[:, 1]) / np.where(ok, den, 1), -1)
    w = np.where(ok, (v0[:, 0] * v2[:, 1] - v2[:, 0] * v0[:, 1]) / np.where(ok, den, 1), -1)
    h = ok & (v >= -1e-9) & (w >= -1e-9) & (v + w <= 1 + 1e-9)
    q = P[t[h]][:, :, axis]
    return np.sort((1 - v[h] - w[h]) * q[:, 0] + v[h] * q[:, 1] + w[h] * q[:, 2])


def _open_radius(xy, th):
    r = mo.ray_radius(np.vstack([xy, xy[::-1]]), th)             # a chain walked there and back is closed
    return r


class RestSurface:
    """The approved rest surface of body plus garments, with the queries the calibration needs."""

    def __init__(self, pkg, config, key_values=None):
        parts, tr, off, arm_vert = [], [], 0, []
        roles = set(config.get("surface_roles", ["body"]))
        for m in sorted(pkg.meshes, key=lambda q: q.role != "body"):   # body first, so its indices are unchanged
            if m.role not in roles:
                continue
            co = m.with_keys(key_values.get(m.name, {})) if key_values else m.co
            dom = m.dominant_bone()
            isarm = np.array([any(k in n for k in ("upperarm", "forearm", "hand", "thumb", "index", "middle",
                                                   "ring", "pinky", "metacarpal", "arm_ref")) for n in pkg.order] + [False])
            parts.append(co)
            tr.append(m.tris + off)
            arm_vert.append(isarm[dom])
            off += len(co)
        self.P, self.T, self.arm = np.vstack(parts), np.vstack(tr), np.concatenate(arm_vert)
        self.trunkT = self.T[~self.arm[self.T].any(1)]
        self.bodyT = pkg.body.tris
        self.sd = mo.SurfaceDistance(self.P, self.T)

    def depth(self, X):
        return -self.sd.query(np.atleast_2d(X))[0]

    def midline(self, z, forward_y, x=0.0):
        """(front, back) skin coordinate along Y at the midline, tolerant of small gaps."""
        ys = []
        for dx in (0.0, 0.006, -0.006, 0.014, -0.014, 0.03, -0.03, 0.05, -0.05):
            h = ray_hits(self.P, self.T, x + dx, z)
            if len(h) >= 2 and np.ptp(h) > 0.08:
                ys.append((h[0], h[-1]))
                if len(ys) >= 3:
                    break
        if not ys:
            raise ValueError(f"no midline section at z={z:.3f}")
        lo, hi = np.median([y[0] for y in ys]), np.median([y[1] for y in ys])
        return (hi, lo) if forward_y > 0 else (lo, hi)

    def trunk_half_width(self, z, y=None, x0=0.0):
        S = [L for L, _ in mo.section_loops(self.P, self.trunkT, [0, 0, z], [0, 0, 1.0])]
        S = np.vstack(S) if S else np.zeros((0, 3))
        return float(min(S[:, 0].max() - x0, x0 - S[:, 0].min())) if len(S) else 0.0

    def trunk_radius(self, z, x0=0.0):
        """``radius(centre_y, angles)``: outermost trunk skin (arms and garments' far edges excluded)."""
        loops = mo.section_loops(self.P, self.trunkT, [0, 0, z], [0, 0, 1.0])

        def radius(cy, th):
            r = np.full(len(th), np.nan)
            for L, closed in loops:
                xy = L[:, :2] - [x0, cy]
                rr = mo.ray_radius(xy, th) if closed else _open_radius(xy, th)
                r = np.fmax(r, rr)
            return r
        return radius

    def limb_section(self, point, normal, xdir, ydir, max_radius):
        """Outline of the limb round ``point`` as (x along ``xdir``, y along ``ydir``), metres."""
        loops = mo.section_loops(self.P, self.bodyT, point, normal)
        L = mo.enclosing_loop(loops, point, normal)
        if L is None:                                            # joint centre outside every loop: nearest loop
            L = min((q for q, c in loops if len(q) > 6), key=lambda q: np.linalg.norm(q - point, axis=1).min())
        q = L - point
        keep = np.linalg.norm(q, axis=1) < max_radius
        return np.column_stack([q @ xdir, q @ ydir])[keep]


def _chord(q, y):
    """(least, largest) x of the outline ``q`` (points in order, x and y) at the height ``y``."""
    a, b = q, np.roll(q, -1, axis=0)
    cut = (a[:, 1] > y) != (b[:, 1] > y)
    if not cut.any():
        raise ValueError("the outline does not reach this height")
    x = a[cut, 0] + (y - a[cut, 1]) / (b[cut, 1] - a[cut, 1]) * (b[cut, 0] - a[cut, 0])
    return float(x.min()), float(x.max())


def elbow_place(q, s77, r):
    """Where the hinge crosses the elbow. ``q``: outline of the elbow, x across it, y towards the front, origin at the rig's forearm bone; ``s77``: stature / 1.77 m.

    Returns (metres in front of the rig's bone, (least, largest) x of the outline there). Without the rule, or closer than its tolerance, the rig is right.
    """
    whole = float(q[:, 0].min()), float(q[:, 0].max())
    if "elbow_axis_to_ulna_back_mm" not in r:
        return 0.0, whole
    off = float(q[:, 1].min()) + (r["elbow_axis_to_ulna_back_mm"] * s77 + r["elbow_skin_mm"]) / 1000
    if abs(off) * 1000 <= r["elbow_tolerance_mm"]:
        return 0.0, whole
    return off, _chord(q, off)                                   # nearer to the back the elbow is narrower, and its middle is not that of the whole section


# ------------------------------------------------------------------------------ calibration
def _bone(sk, base, s):
    return sk.side_bone(base, s)


def calibrate_model(pkg, config, rest_keys=None, rules="v3") -> tuple[Skeleton, dict]:
    """Skeleton with calibrated landmarks, plus the numeric calibration record. ``rules``: which generation of :data:`RULES` is added to the model's own.

    No bone of the rig is moved: a corrected joint centre is a landmark, and the movement turns the bones round the landmarks."""
    sk = _skeleton_from_package(pkg, config)
    srf = RestSurface(pkg, config, rest_keys)
    r = {**config["landmark_rules"], **RULES[rules]}
    H = float(srf.P[:, 2].max() - srf.P[:, 2].min()) if "stature_m" not in config else config["stature_m"]
    floor = float(srf.P[:, 2].min())
    fwd, up, right = sk.forward, sk.up, sk.anatomical_right
    fy = fwd[1]
    B = sk.bones
    s77 = H / 1.77
    lms, notes = {}, {}

    def add(name, bone, p, rule):
        sk.landmark_local_from_world(name, bone, np.asarray(p, float), True, rule)
        lms[name] = np.asarray(p, float)
        notes[name] = rule

    x0 = float(np.mean([B["pelvis"].head[0], B["neck"].head[0]]))
    th = config["bone_roles"]["thorax"]

    def mid(z):
        return srf.midline(z, fy, x0)

    back = -np.sign(fy)
    z = floor + r["IJ_height_ratio"] * H
    add("IJ", th, [x0, mid(z)[0] + back * r["IJ_depth_mm"] / 1000, z],
        f"front midline skin at {r['IJ_height_ratio']} of stature, {r['IJ_depth_mm']} mm deep")
    z = z - r["IJ_to_PX_ratio"] * H
    add("PX", th, [x0, mid(z)[0] + back * r["PX_depth_mm"] / 1000, z],
        f"front midline skin {r['IJ_to_PX_ratio']} of stature below IJ, {r['PX_depth_mm']} mm deep")
    z = floor + r["C7_height_ratio"] * H
    add("C7", th, [x0, mid(z)[1] - back * r["C7_depth_mm"] / 1000, z],
        f"back midline skin at {r['C7_height_ratio']} of stature, {r['C7_depth_mm']} mm deep")
    z = z - r["C7_to_T8_ratio"] * H
    add("T8", th, [x0, mid(z)[1] - back * r["T8_depth_mm"] / 1000, z],
        f"back midline skin {r['C7_to_T8_ratio']} of stature below C7, {r['T8_depth_mm']} mm deep")

    thorax = calibrate(lambda zz: _trunk_section(srf, zz, fy, x0), lms, H, config["sex"], fwd, x0,
                       **r.get("thorax_tissue", {}))
    tm = ThoraxModel(thorax, B[th].rest, fwd, th)

    joints, fits = {}, {}
    for s in ("R", "L"):
        lat = right if s == "R" else -right
        clav, scap, ua, fa, hand = (_bone(sk, b, s) for b in ("clavicle", "scapula", "upperarm", "forearm", "hand"))
        gh, el, wr = B[ua].head, B[fa].head, B[hand].head
        # sternoclavicular joint: beside the notch, behind the manubrium's front face
        ij = lms["IJ"]
        sc = ij + lat * r["SC_lateral_mm"] / 1000 * s77 - fwd * r["SC_behind_IJ_mm"] / 1000 * s77 \
            + up * r["SC_above_IJ_mm"] / 1000 * s77
        add(f"SC_{s}", clav, sc, "medial clavicle: IJ + typical offset (independent of the clavicle bone's head)")
        add(f"SCT_{s}", th, sc, "same point carried by the sternum")

        fit = fit_scapula(srf, tm, sk, s, gh, B[clav].tail, lat, s77, r, config["sex"])
        fits[s] = {k: v for k, v in fit.items() if k != "points"}
        for k, p in fit["points"].items():
            if k in ("GH", "AC"):
                continue
            add(f"{k}_{s}", scap, p, f"{SCAPULA_NAMES[k]}: scapula template fitted to GH centre, AC and rest-skin depth")
        ac = fit["points"]["AC"]
        add(f"AC_{s}", scap, ac, "AC joint, acromion side (template fit)")
        add(f"ACC_{s}", clav, ac, "AC joint, clavicle side")
        add(f"CLAVSUP_{s}", clav, (sc + ac) / 2 + up * 0.02, "superior marker for clavicle axial rotation")
        add(f"GH_{s}", ua, gh, "humeral head centre = upperarm bone head")
        add(f"GHS_{s}", scap, gh, "humeral head centre carried by the scapula (glenoid side)")

        # elbow: hinge axis from the sculpted elbow, joint centre = middle of the arm section on that axis
        u0 = unit(el - gh)
        h_dir = unit(lat - (lat @ u0) * u0)
        hinge = axis_angle(u0, 0) @ h_dir
        f_dir = unit(fwd - (fwd @ u0) * u0)
        a = math.radians(r["elbow_hinge_toward_front_deg"])
        hinge = unit(math.cos(a) * h_dir + math.sin(a) * f_dir)
        ap = unit(np.cross(hinge, u0))
        ap = ap if ap @ fwd > 0 else -ap
        q = srf.limb_section(el, unit(u0 + unit(wr - el)), hinge, ap, 0.12 * s77)
        forearm = unit(wr - el - hinge * (q[:, 0].min() + q[:, 0].max()) / 2)        # the wrist is measured across the line from the rig's own elbow, whatever the rule says
        depth = float(q[:, 1].max() - q[:, 1].min())
        rig_share = float(-q[:, 1].min() / depth)
        off, hw = elbow_place(q, s77, r)
        ejc = el + hinge * (hw[0] + hw[1]) / 2 + ap * off
        half = (hw[1] - hw[0]) / 2
        half_bone = min(half - r["epicondyle_depth_mm"] / 1000, r["epicondyle_half_width_mm"] / 1000 * s77)
        hinge, elbow = oblique_hinge(unit(ejc - gh), unit(wr - ejc), hinge)
        add(f"EL_{s}", ua, ejc + hinge * half_bone, "lateral epicondyle: hinge axis, inside the elbow section")
        add(f"EM_{s}", ua, ejc - hinge * half_bone, "medial epicondyle: hinge axis, inside the elbow section")
        add(f"EJC_{s}", ua, ejc, "elbow joint centre: middle of the arm section on the hinge axis" + (", one ulna and the skin in front of the back of the elbow" if "elbow_axis_to_ulna_back_mm" in r else ""))
        add(f"EJCF_{s}", fa, ejc, "elbow joint centre carried by the forearm")

        # wrist: styloids inside the wrist section, along the knuckle direction
        f0 = forearm
        kn = B[_bone(sk, "index_01", s)].head - B[_bone(sk, "pinky_01", s)].head
        kn = unit(kn - (kn @ f0) * f0)
        pal = unit(np.cross(f0, kn))
        k0, k1 = srf.limb_section(wr, f0, kn, pal, 0.07 * s77).T
        cen = wr + kn * (k0.max() + k0.min()) / 2 + pal * (k1.max() + k1.min()) / 2
        for lm, i, what in (("RS", int(np.argmax(k0)), "radial styloid: thumb-side edge of the wrist section"),
                            ("US", int(np.argmin(k0)), "ulnar styloid: little-finger edge of the wrist section")):
            edge = wr + kn * k0[i] + pal * k1[i]
            add(f"{lm}_{s}", hand, edge + unit(cen - edge) * r["styloid_depth_mm"] / 1000, what + ", moved inward")
        add(f"WJC_{s}", hand, cen, "wrist joint centre: middle of the wrist section")
        add(f"WJCF_{s}", fa, cen, "wrist joint centre carried by the forearm")
        for lm, b in (("HJC", "thigh"),):
            add(f"{lm}_{s}", _bone(sk, b, s), B[_bone(sk, b, s)].head, "thigh bone head")
        add(f"TOE_{s}", _bone(sk, "foot", s), B[_bone(sk, "toe", s)].head, "toe joint")
        joints[s] = {
            "elbow_centre_offset_from_bone_mm": round(float(np.linalg.norm(ejc - el)) * 1000, 1),
            "elbow_depth_mm": round(depth * 1000, 1), "rig_elbow_share_from_back": round(rig_share, 3), "elbow_moved_mm": round(float((ejc - el) @ ap) * 1000, 1),
            "elbow_offset_across_hinge_mm": round(float(np.linalg.norm((ejc - el) - ((ejc - el) @ hinge) * hinge)) * 1000, 2),
            "wrist_centre_offset_from_bone_mm": round(float(np.linalg.norm(cen - wr)) * 1000, 1),
            "clavicle_tail_to_AC_mm": round(float(np.linalg.norm(B[clav].tail - ac)) * 1000, 1),
            "clavicle_head_to_SC_mm": round(float(np.linalg.norm(B[clav].head - sc)) * 1000, 1),
            "hinge_axis_rest": hinge.tolist(), "elbow_rest": elbow,
        }
    sk.meta.update({"mesh_height_m": H, "adapter": config["model"], "sex": config["sex"], "thorax": thorax,
                    "right_side_label_note": config["side_mapping"].get("note", "")})
    hp = srf.P[srf.P[:, 2] > B["head"].head[2]]
    hc = (hp.max(0) + hp.min(0)) / 2
    sk.meta["head_sphere"] = {"centre": hc.tolist(), "radius": float(np.max(np.linalg.norm(hp - hc, axis=1)) * 0.92)}
    val = validate_landmarks(srf, sk, config.get("landmark_depth_exceptions_mm"))
    calib = {"format": CALIBRATION_FORMAT, "model": config["model"], "source_sha256": config["source_sha256"],
             "stature_m": H, "landmark_rules": notes, "joint_centres": joints, "scapula_fit": fits,
             "thorax": thorax, "landmark_validation": val}
    return sk, calib


# share of the resting carrying angle that belongs to the humerus (tilt of the hinge) and to the ulna.
# With 6.7 + 4.9 deg a plain hinge reproduces the published fall from 11.6 deg valgus in extension to
# about 2 deg varus in full flexion (vanroy_2005_carrying), so no extra sideways joint is needed.
HINGE_SHARE = 6.7 / 11.6


def oblique_hinge(u, f, h_guess):
    """Tilt the flexion axis in the plane of the arm so that carrying is shared between humerus and ulna.

    ``u``/``f``: rest directions shoulder->elbow and elbow->wrist; ``h_guess``: medial-to-lateral axis.
    Returns the axis and the resting elbow angles (deg).
    """
    h0 = unit(h_guess - (h_guess @ u) * u)
    k = (1 - HINGE_SHARE) / HINGE_SHARE

    def axis(b):                                                 # b: tilt towards u, rad (negative = lateral side up)
        return math.cos(b) * h0 + math.sin(b) * u

    lo, hi = math.radians(-25), math.radians(25)
    g = lambda b: math.asin(float(np.clip(f @ axis(b), -1, 1))) + k * b
    for _ in range(60):
        m = (lo + hi) / 2
        if (g(lo) > 0) == (g(m) > 0):
            lo = m
        else:
            hi = m
    b = (lo + hi) / 2
    h = axis(b)
    psi = math.asin(float(np.clip(f @ h, -1, 1)))
    d = unit(u - (u @ h) * h)
    fp = unit(f - (f @ h) * h)
    flex = math.degrees(math.acos(float(np.clip(d @ fp, -1, 1))))
    return h, {"carrying_deg": round(math.degrees(psi - b), 2), "humeral_share_deg": round(-math.degrees(b), 2),
               "ulnar_share_deg": round(math.degrees(psi), 2), "flexion_deg": round(flex, 2)}


def _skeleton_from_package(pkg, config):
    sm = config["side_mapping"]
    fwd = config["axes"]["forward"]
    prof = {"name": config["model"], "conventions": {"forward": fwd, "up": config["axes"]["up"],
                                                     "right_suffix": sm["right"], "left_suffix": sm["left"]},
            "bones": [{"name": b.name, "parent": b.parent, "deform": b.deform, "length": b.length,
                       "matrix_local": b.rest.tolist()} for b in (pkg.bones[n] for n in pkg.order)],
            "meta": {"source_sha256": config["source_sha256"],
                     "side_label_note": sm.get("note", "")}}
    return Skeleton.from_profile(prof)


def _trunk_section(srf, z, fy, x0):
    try:
        f, b = srf.midline(z, fy, x0)
    except ValueError:
        f, b = srf.midline(z - 0.03, fy, x0)
    return f, b, srf.trunk_radius(z, x0)


def fit_scapula(srf, thorax, sk, s, gh, clav_tail, lat, s77, r, sex):
    """Rigid fit of the scapula template: GH centre and AC position, rest-skin depth of the medial
    border, clearance to the rib surface, and weak priors on the resting orientation.
    Returns points and the fit residuals."""
    k = r["scapula_scale"]                                       # breadth / height on top of stature
    ax = np.array([math.sqrt(k["breadth"] * k["height"]), k["height"], k["breadth"]]) * s77 / 1000
    T = {n: np.asarray(v, float) * ax for n, v in SCAPULA_TEMPLATE.items()}
    gap_t = r["scapula_rib_gap_mm"]
    M = np.vstack([sk.forward, sk.up, lat])                      # armature -> ISB (right-side) space
    pr = r["scapula_rest_prior_deg"]
    depth = r["scapula_depth_mm"]
    ac_t = clav_tail
    side = np.array([lat, sk.forward])                           # AC is matched in plan; its depth is set by the skin

    from .rotations import compose

    def points(q):
        R = M.T @ compose("yxz", [q[0], -q[1], q[2]])            # scapula ISB axes in armature space
        return {k: R @ v + q[3:6] for k, v in T.items()}

    def resid(q):
        p = points(q)
        d = srf.depth(np.array([p["TS"], p["AI"], p["AA"], p["MB2"], p["AC"], p["SA"]])) * 1000
        g = thorax.gap_rest(np.array([p["TS"], p["AI"], p["SB"], p["SA"]]))[0] * 1000
        res = [*((p["GH"] - gh) * 1000 / r.get("GH_sigma_mm", 2.0)), *(side @ (p["AC"] - ac_t) * 1000 / 9.0),
               (d[4] - r["AC_depth_mm"]) / 4.0, min(d[5] - 14.0, 0.0) / 3.0,
               (g[0] - gap_t["TS"]) / 9.0, (g[1] - gap_t["AI"]) / 9.0, (g[2] - gap_t["SB"]) / 9.0, min(g[3] - 8.0, 0.0) / 4.0,
               (d[0] - depth["TS"]) / 6.0, (d[1] - depth["AI"]) / 6.0, (d[2] - depth["AA"]) / 6.0,
               (d[3] - (depth["TS"] + depth["AI"]) / 2) / 8.0,
               (q[0] - pr["internal_rotation"]) / 6.0, (q[1] - pr["upward_rotation"]) / 4.0,
               (q[2] + pr["anterior_tilt"]) / 5.0]
        return np.array(res)

    q = np.array([pr["internal_rotation"], pr["upward_rotation"], -pr["anterior_tilt"], 0, 0, 0], float)
    q[3:6] = gh - (points(q)["GH"])
    for _ in range(25):
        f0 = resid(q)
        J = np.zeros((len(f0), 6))
        for j in range(6):
            h = 0.25 if j < 3 else 5e-4
            e = np.zeros(6)
            e[j] = h
            J[:, j] = (resid(q + e) - resid(q - e)) / (2 * h)
        step = np.linalg.lstsq(np.vstack([J, 1e-3 * np.eye(6)]), np.concatenate([-f0, np.zeros(6)]), rcond=None)[0]
        q = q + np.clip(step, [-6, -6, -6, -.02, -.02, -.02], [6, 6, 6, .02, .02, .02])
        if np.linalg.norm(step[:3]) < 1e-3 and np.linalg.norm(step[3:]) < 1e-6:
            break
    p = points(q)
    d = srf.depth(np.array([p[k] for k in ("TS", "AI", "AA", "MB2")])) * 1000
    names = list(CONTACT_POINTS)
    g = thorax.gap_rest(np.array([p[k] for k in names]))[0] * 1000
    size = {"spine_length_mm": float(np.linalg.norm(p["AA"] - p["TS"]) * 1000),
            "height_mm": float(np.linalg.norm(p["SA"] - p["AI"]) * 1000)}
    pub = PUBLISHED_SCAPULA[sex]
    size["published_mean_sd_mm"] = pub
    size["z_scores"] = {n: round((size[n] - pub[n][0]) / pub[n][1], 2) for n in ("spine_length_mm", "height_mm")}
    return {"points": p, "size": size, "rest_orientation_deg": {"internal_rotation": float(q[0]), "upward_rotation": float(q[1]),
                                                  "posterior_tilt": float(q[2])},
            "scale_breadth_height": [round(k["breadth"] * s77, 3), round(k["height"] * s77, 3)], "GH_residual_mm": float(np.linalg.norm(p["GH"] - gh) * 1000),
            "AC_residual_mm": float(np.linalg.norm(p["AC"] - ac_t) * 1000),
            "depth_under_skin_mm": dict(zip(("TS", "AI", "AA", "MB2"), np.round(d, 1).tolist())),
            "rest_gap_to_ribs_mm": dict(zip(names, np.round(g, 1).tolist())),
            "medial_border_from_midline_mm": round(abs(float((p["MB1"]) @ sk.anatomical_right)) * 1000, 1)}


def validate_landmarks(srf, sk, exceptions=None) -> list[dict]:
    """Depth of every landmark under the approved rest surface against its plausible range."""
    rest = sk.fk({})
    rows = []
    for n in sk.landmarks:
        key = n[:-2] if n[-2:] in ("_R", "_L") else n
        if key not in DEPTH_RANGE_MM:
            continue
        d = float(srf.depth(sk.landmark_world(rest, n))[0]) * 1000
        lo, hi = (exceptions or {}).get(key, DEPTH_RANGE_MM[key])[:2]
        rows.append({"landmark": n, "depth_mm": round(d, 1), "expected_mm": [lo, hi], "ok": bool(lo <= d <= hi),
                     "problem": "" if lo <= d <= hi else ("outside the body" if d < 0 else
                                                          ("too close to the skin" if d < lo else "too deep"))})
    return rows


def carry_calibration(pkg, config, known, rest_keys=None) -> tuple[Skeleton, list[dict]]:
    """Calibration for a later version of a model whose skeleton did not change: joint centres, rib cage and landmarks of ``known`` are taken over as they are.

    The skeleton is the source of truth: when only the skin was edited, bones and ribs have not moved, and fitting them again to the new skin would move
    them. Every bone that carries a landmark (and every bone both versions have) must rest in the same place, otherwise :class:`ValueError`.
    Returns the skeleton and the depth of the landmarks under the new skin."""
    sk = _skeleton_from_package(pkg, config)
    moved = [n for n, b in known.bones.items() if n in sk.bones and not np.allclose(sk.bones[n].rest, b.rest, atol=2e-6)]
    lost = sorted({m.bone for m in known.landmarks.values()} - set(sk.bones))
    if moved or lost:
        raise ValueError("the skeleton is not the same: " + "; ".join(q for q in (f"moved: {', '.join(moved[:8])}" if moved else "", f"missing: {', '.join(lost[:8])}" if lost else "") if q))
    if known.right_suffix != sk.right_suffix or known.meta.get("sex", config["sex"]) != config["sex"]:
        raise ValueError("sides or sex of the two models differ")
    sk.landmarks = dict(known.landmarks)
    sk.meta = {**known.meta, "source_sha256": pkg.meta["source_sha256"], "adapter": config["model"], "calibration_from": known.meta.get("calibration_from", known.meta.get("adapter", known.name))}
    return sk, validate_landmarks(RestSurface(pkg, config, rest_keys), sk, config.get("landmark_depth_exceptions_mm"))


def thorax_of(sk) -> ThoraxModel:
    return ThoraxModel(sk.meta["thorax"], sk.bones["spine_03"].rest, sk.forward, "spine_03")
