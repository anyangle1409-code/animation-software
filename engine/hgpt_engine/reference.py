"""Independent reference validation of the shoulder girdle and elbow.

The generator is guided by ``girdle_prior_v2.json``. This module never reads that file, nor the v0.2
rule table: it only uses evidence records whose role starts with ``validator``. If a study is used to
generate the motion it cannot be used here, and :func:`assert_disjoint` (and a test) enforce that.

Every quantity is compared as a *change from the model's own rest pose*, because the published zero
positions depend on each study's landmarks. Studies report the change between the hanging arm and
maximum elevation; at a lower elevation the band is scaled linearly. That scaling is an assumption,
so every row carries ``provisional: true`` until the full papers have been read. A provisional row
that lies outside its band is still reported as outside: nothing is widened to make a motion pass.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from .isb import Frames, clavicle_axial_rotation

DATA = Path(__file__).resolve().parent.parent / "data"
RATIO_FROM = 120.0                          # share of upper arm to shoulder blade: only compared when the arm is raised at least this far
FULL_ELEVATION = 174.0                      # evidence: humeral_elevation_max, the end of the published range
NO_SD_BAND = {"SC_retraction": 15.0, "SC_elevation": 10.0, "SC_posterior_rotation": 15.0,
              "AC_protraction": 15.0, "AC_upward_rotation": 15.0, "AC_posterior_tilt": 15.0}

PLAIN = {
    "ST_upward_rotation": "Shoulder blade turning upward",
    "ST_posterior_tilt": "Shoulder blade tipping backward",
    "ST_external_rotation": "Shoulder blade turning outward",
    "SC_retraction": "Collarbone moving backward",
    "SC_elevation": "Collarbone lifting",
    "SC_posterior_rotation": "Collarbone rolling backward",
    "AC_protraction": "Shoulder blade turning forward on the collarbone",
    "AC_upward_rotation": "Shoulder blade turning upward on the collarbone",
    "AC_posterior_tilt": "Shoulder blade tipping backward on the collarbone",
    "GH_per_ST": "Share of upper-arm movement to shoulder-blade movement",
    "carrying": "Sideways angle of the elbow",
}


def load_evidence(path=None) -> dict:
    """One file of sources, or all of them together (``data/evidence_v*.json``; a later file adds records and never replaces one)."""
    if path:
        return json.loads(Path(path).read_text())
    parts = [json.loads(p.read_text()) for p in sorted(DATA.glob("evidence_v*.json"))]
    records = [r for q in parts for r in q["records"]]
    if len({r["id"] for r in records}) != len(records):
        raise ValueError("a source is listed twice")
    return {**parts[0], "id": "+".join(q["id"] for q in parts), "records": records}


def assert_disjoint(evidence: dict, prior: dict) -> None:
    """The generator's sources and the validator's sources may not overlap."""
    role = {r["id"]: r["role"] for r in evidence["records"]}
    used = set(prior.get("sources", []))
    wrong = sorted(i for i in used if role.get(i, "").startswith("validator"))
    if wrong:
        raise ValueError(f"generator uses validation sources: {wrong}")
    missing = sorted(i for i in used if i not in role)
    if missing:
        raise ValueError(f"generator names unknown sources: {missing}")


def girdle_series(sk, poses) -> dict:
    """Per side and frame: elevation and every girdle angle as a change from the rest pose."""
    rest = sk.fk({})
    out = {}
    for s in ("R", "L"):
        F0 = Frames(sk, rest, s)
        a0 = F0.all_angles()
        rel0 = F0.clavicle.T @ F0.scapula
        rows = []
        for P in poses:
            F = Frames(sk, P, s)
            a = F.all_angles()
            Fc = F.clavicle @ _about_z(clavicle_axial_rotation(F0, F))     # clavicle frame incl. axial roll
            D = F0.scapula.T @ (F0.clavicle @ (Fc.T @ F.scapula) @ rel0.T @ F0.clavicle.T) @ F0.scapula
            r = _rotvec(D)
            rows.append({
                "HT_elevation": a["HT"]["elevation"], "HT_plane": a["HT"]["plane_of_elevation"],
                "ST_upward_rotation": a["ST"]["upward_rotation"] - a0["ST"]["upward_rotation"],
                "ST_posterior_tilt": a["ST"]["posterior_tilt"] - a0["ST"]["posterior_tilt"],
                "ST_external_rotation": a0["ST"]["internal_rotation"] - a["ST"]["internal_rotation"],
                "SC_retraction": a["SC"]["retraction"] - a0["SC"]["retraction"],
                "SC_elevation": a["SC"]["elevation"] - a0["SC"]["elevation"],
                "SC_posterior_rotation": clavicle_axial_rotation(F0, F),
                "AC_protraction": r[1], "AC_upward_rotation": -r[0], "AC_posterior_tilt": r[2],
                "GH_elevation": a["GH"]["elevation"] - a0["GH"]["elevation"]})
        out[s] = {"rest_elevation": a0["HT"]["elevation"], "frames": rows}
    return out


def _about_z(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def _rotvec(R):
    c = float(np.clip((np.trace(R) - 1) / 2, -1, 1))
    v = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]])
    n = np.linalg.norm(v)
    return np.zeros(3) if n < 1e-12 else math.degrees(math.acos(c)) * v / n


def _band(rec, key, sex):
    v = rec["values"][key]
    if isinstance(v, dict):
        v = v[sex]
    if isinstance(v, (list, tuple)):
        return float(v[0]), 2 * float(v[1]), "mean +/- 2 SD"
    return float(v), NO_SD_BAND[key], f"mean +/- {NO_SD_BAND[key]:.0f} deg (no deviation published in the excerpt)"


def band_at(rec, key, sex, elevation, rest_elevation):
    """(lowest, highest) change from standing that a judging study allows when the arm is raised so far. Studies give the raised arm; below it the range grows in
    proportion, which is an assumption."""
    mean, half, _ = _band(rec, key, sex)
    u = np.clip((np.asarray(elevation, float) - rest_elevation) / (FULL_ELEVATION - rest_elevation), 0, 1)
    centre, width = mean * u, np.maximum(half * u, 3.0)          # 3 deg: landmark reading error
    return centre - width, centre + width


def validate_girdle(sk, poses, evidence=None, min_elevation=30.0) -> list[dict]:
    """Rows comparing the motion with each validating study; the worst frame decides."""
    ev = evidence or load_evidence()
    recs = {r["id"]: r for r in ev["records"] if r["role"].startswith("validator")}
    ser = girdle_series(sk, poses)
    sex = sk.meta.get("sex", "male")
    rows = []
    for rid in ("mcclure_2001_scapula", "sahara_2007_clavicle_ac"):
        rec = recs.get(rid)
        if not rec:
            continue
        for key in rec["values"]:
            if key == "GH_per_ST":
                continue
            _, _, how = _band(rec, key, sex)
            for s in ("R", "L"):
                e0 = ser[s]["rest_elevation"]
                e = np.array([f["HT_elevation"] for f in ser[s]["frames"]])
                if e.max() < min_elevation:                      # the arm hangs all the time: nothing to compare with these studies
                    continue
                v = np.array([f[key] for f in ser[s]["frames"]])
                lo, hi = band_at(rec, key, sex, e, e0)
                centre, width = (lo + hi) / 2, (hi - lo) / 2
                dev = np.where(e >= min_elevation, (v - centre) / width, 0.0)
                i = int(np.argmax(np.abs(dev)))
                rows.append({"check": f"reference.{key}", "title": PLAIN[key], "side": s, "source": rid,
                             "frame": i, "elevation": round(float(e[i]), 1), "value": round(float(v[i]), 2),
                             "expected": [round(float(centre[i] - width[i]), 1), round(float(centre[i] + width[i]), 1)],
                             "deviation_in_bands": round(float(dev[i]), 2), "inside": bool(abs(dev[i]) <= 1),
                             "band": how, "provisional": True, "unit": "deg", "frames_examined": len(poses)})
    ratios = [r["values"]["GH_per_ST"] for r in recs.values() if "GH_per_ST" in r["values"]]
    if ratios:
        lo, hi = min(ratios), max(ratios)
        for s in ("R", "L"):
            f = ser[s]["frames"]
            i = int(np.argmax([q["HT_elevation"] for q in f]))
            if f[i]["HT_elevation"] < RATIO_FROM:                # the published ratios hold for the whole way up, not for its first part
                continue
            st = f[i]["ST_upward_rotation"]
            r = (f[i]["HT_elevation"] - ser[s]["rest_elevation"] - st) / max(st, 1e-6)
            rows.append({"check": "reference.GH_per_ST", "title": PLAIN["GH_per_ST"], "side": s,
                         "source": "+".join(k for k, q in recs.items() if "GH_per_ST" in q["values"]),
                         "frame": i, "elevation": round(f[i]["HT_elevation"], 1), "value": round(float(r), 2),
                         "expected": [round(lo * 0.8, 2), round(hi * 1.2, 2)], "inside": bool(lo * 0.8 <= r <= hi * 1.2),
                         "deviation_in_bands": round(float((r - (lo + hi) / 2) / ((hi * 1.2 - lo * 0.8) / 2)), 2),
                         "band": "published means 1.70-2.34, widened by 20 % for differences between people",
                         "provisional": True, "unit": "", "frames_examined": len(poses)})
    return rows


def validate_carrying(sk, angles: dict, evidence=None) -> list[dict]:
    """``angles[side]`` = list of {"flexion", "carrying"} per frame. The elbow must open sideways only as people's do."""
    ev = evidence or load_evidence()
    recs = {r["id"]: r for r in ev["records"] if r["role"].startswith("validator")}
    sex = sk.meta.get("sex", "male")
    ext, flexed = (recs["vanroy_2005_carrying"]["values"][k][sex] for k in ("carrying_extension", "carrying_full_flexion"))
    mean, sd = recs["paraskevas_2004_carrying"]["values"]["carrying_extension"][sex]
    rows = []
    for s, a in angles.items():
        fl = np.array([q["flexion"] for q in a])
        ca = np.array([q["carrying"] for q in a])
        u = np.clip(fl / 140.0, 0, 1)
        centre = flexed + (ext - flexed) * (1 + np.cos(np.pi * u)) / 2
        half = 2 * sd
        dev = (ca - centre) / half
        i = int(np.argmax(np.abs(dev)))
        rows.append({"check": "reference.elbow_carrying", "title": PLAIN["carrying"], "side": s,
                     "source": "vanroy_2005_carrying+paraskevas_2004_carrying", "frame": i, "value": round(float(ca[i]), 2),
                     "at_flexion": round(float(fl[i]), 1),
                     "expected": [round(float(centre[i] - half), 1), round(float(centre[i] + half), 1)],
                     "deviation_in_bands": round(float(dev[i]), 2), "inside": bool(abs(dev[i]) <= 1),
                     "band": "mean course with flexion +/- 2 SD (the deviations are recalled, not confirmed)",
                     "provisional": True, "unit": "deg", "frames_examined": len(a)})
    return rows
