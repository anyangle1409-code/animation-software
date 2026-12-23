"""Layer 2 - ISB anatomical coordinate systems and joint angles.

Frames follow the ISB recommendations (Wu et al. 2002 lower limb / spine,
Wu et al. 2005 upper limb), built from the landmarks a profile carries:

* global ISB axes: X anterior, Y superior, Z right. A left-side quantity is
  computed after mirroring the points across the sagittal plane, so the
  right-side definitions and sign conventions apply to both sides;
* thorax: Y from mid(PX,T8) to mid(IJ,C7); Z normal to the IJ-C7-mid(PX,T8)
  plane pointing right; X = Y x Z;
* clavicle: Z from SC to AC; X normal to Z and thorax Y; Y = Z x X. Axial
  rotation, which the ISB landmarks cannot see, uses a clavicle-fixed superior
  marker (CLAVSUP) and is reported relative to rest;
* scapula: Z from TS to AA; X normal to the AI-AA-TS plane, anterior; Y = Z x X;
* humerus (option 1): Y from mid(EL,EM) to GH; X normal to the EL-EM-GH plane,
  anterior; Z = X x Y;
* forearm: Y from US to mid(EL,EM); X normal to the US-RS-mid(EL,EM) plane,
  anterior; Z = X x Y.

Angle conventions (right side, after mirroring; tests pin every sign):

* humerothoracic Y-X-Y: plane of elevation (0 = abduction in the frontal plane,
  90 = forward flexion), elevation (0 = hanging), axial rotation;
* sternoclavicular Y-X-Z: retraction (+ = acromion backward), elevation
  (+ = acromion up), posterior axial rotation (+, from CLAVSUP, rest-relative);
* scapulothoracic Y-X-Z: internal rotation (+), upward rotation (+ = inferior
  angle moves laterally), posterior tilt (+ = superior border moves back);
* glenohumeral: elevation of the humerus relative to the scapula frame;
* elbow Z-X-Y: flexion (+), carrying angle, pronation (rest-relative).
"""
from __future__ import annotations

import math

import numpy as np

from .rotations import angle_between, euler_yxz, euler_yxy, euler_zxy, unit
from .skeleton import Skeleton


def isb_basis(skel: Skeleton, side: str = "R") -> np.ndarray:
    """3x3 map from armature space into ISB global space for ``side`` (mirror for L)."""
    lat = skel.anatomical_right if side == "R" else -skel.anatomical_right
    return np.vstack([unit(skel.forward), unit(skel.up), lat])


class Frames:
    """All ISB segment frames for one pose and one side (ISB space)."""

    def __init__(self, skel: Skeleton, pose: dict, side: str = "R"):
        self.side = side
        M = isb_basis(skel, side)
        self.M = M
        self.p = {}
        for n in skel.landmarks:
            if n.endswith("_R") or n.endswith("_L"):
                if not n.endswith("_" + side):
                    continue
                key = n[:-2]
            else:
                key = n
            self.p[key] = M @ skel.landmark_world(pose, n)
        p = self.p
        lower = (p["PX"] + p["T8"]) / 2
        upper = (p["IJ"] + p["C7"]) / 2
        yt = unit(upper - lower)
        zt = unit(np.cross(p["IJ"] - p["C7"], lower - p["C7"]))
        if zt[2] < 0:
            zt = -zt
        xt = unit(np.cross(yt, zt))
        zt = np.cross(xt, yt)
        self.thorax = np.column_stack([xt, yt, zt])
        self.thorax_origin = p["IJ"]

        zc = unit(p["ACC"] - p["SC"])
        xc = unit(np.cross(yt, zc))
        self.clavicle = np.column_stack([xc, np.cross(zc, xc), zc])

        zs = unit(p["AA"] - p["TS"])
        xs = unit(np.cross(p["AA"] - p["TS"], p["AI"] - p["TS"]))   # anterior for a right scapula
        if xs @ xt < 0:
            xs = -xs
        xs = unit(xs - (xs @ zs) * zs)
        self.scapula = np.column_stack([xs, np.cross(zs, xs), zs])

        e_mid = (p["EL"] + p["EM"]) / 2
        yh = unit(p["GH"] - e_mid)
        xh = unit(np.cross(yh, p["EL"] - p["EM"]))
        self.humerus = np.column_stack([xh, yh, np.cross(xh, yh)])

        yf = unit(e_mid - p["US"])
        xf = unit(np.cross(yf, p["RS"] - p["US"]))
        self.forearm = np.column_stack([xf, yf, np.cross(xf, yf)])

    # ---- joint angles ----------------------------------------------------
    def humerothoracic(self):
        d = -(self.thorax.T @ self.humerus[:, 1])          # distal humeral direction in thorax
        elevation = math.degrees(math.acos(float(np.clip(-d[1], -1, 1))))
        plane = math.degrees(math.atan2(d[0], d[2])) if elevation > 1e-3 else 0.0
        _, _, axial = euler_yxy(self.thorax.T @ self.humerus)
        return {"plane_of_elevation": plane, "elevation": elevation, "axial_rotation": axial}

    def sternoclavicular(self):
        a, b, _ = euler_yxz(self.thorax.T @ self.clavicle)
        return {"retraction": -a, "elevation": -b}

    def clavicle_superior_dir(self):
        """Unit vector, SC->AC-perpendicular, towards CLAVSUP (for axial rotation)."""
        z = self.clavicle[:, 2]
        mid = (self.p["SC"] + self.p["ACC"]) / 2
        v = self.p["CLAVSUP"] - mid
        return unit(v - (v @ z) * z)

    def scapulothoracic(self):
        a, b, c = euler_yxz(self.thorax.T @ self.scapula)
        return {"internal_rotation": a, "upward_rotation": -b, "posterior_tilt": c}

    def glenohumeral(self):
        return {"elevation": angle_between(self.humerus[:, 1], self.scapula[:, 1])}

    def elbow(self):
        a, b, c = euler_zxy(self.humerus.T @ self.forearm)
        e_mid = (self.p["EL"] + self.p["EM"]) / 2
        w_mid = (self.p["RS"] + self.p["US"]) / 2           # wrist centre, not a styloid
        up = unit(e_mid - self.p["GH"])                     # upper-arm long axis, distal
        fo = unit(w_mid - e_mid)                            # forearm long axis, distal
        # signed about the humeral flexion axis (ISB z): negative = hyperextension
        flex = math.degrees(math.atan2(float(np.dot(np.cross(up, fo), self.humerus[:, 2])),
                                       float(np.dot(up, fo))))
        return {"flexion": flex, "flexion_zxy": a, "carrying": b, "pronation": c}

    def all_angles(self):
        return {"HT": self.humerothoracic(), "SC": self.sternoclavicular(),
                "ST": self.scapulothoracic(), "GH": self.glenohumeral(), "EL": self.elbow()}


def clavicle_axial_rotation(rest: Frames, cur: Frames) -> float:
    """Posterior (+) axial rotation of the clavicle, relative to rest, about SC->AC."""
    z = cur.clavicle[:, 2]
    # carry the rest superior marker into the current frame by the swing of the clavicle
    r_dir = rest.clavicle_superior_dir()
    Rswing = cur.clavicle @ rest.clavicle.T
    ref = Rswing @ r_dir
    now = cur.clavicle_superior_dir()
    s = float(np.dot(np.cross(ref, now), z))
    c = float(np.dot(ref, now))
    ang = math.degrees(math.atan2(s, c))
    # positive about +Z (lateral) moves the superior marker backward (-X): posterior rotation
    return ang


def thorax_angles(frames_cur: Frames, frames_rest: Frames):
    """Thorax orientation change relative to rest (Z-X-Y: flexion, lateral bend, axial)."""
    a, b, c = euler_zxy(frames_rest.thorax.T @ frames_cur.thorax)
    return {"flexion": -a, "lateral_bend": b, "axial_rotation": c}
