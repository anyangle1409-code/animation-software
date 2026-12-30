"""Soft tissue of the shoulder region, solved from bones, ribs and muscles (offline authoring).

For one side of the body this module fills the flesh between the midline and the mid-forearm with a
:class:`~hgpt_engine.lattice.Lattice`, fastens it to the bones the way tissue is fastened, and solves
its shape for any pose:

* bones are rigid. Flesh is tied to them only where it attaches in life: the deltoid slides over the
  upper humerus, the blade slides over the ribs, skin and latissimus slide over the ribs;
* muscles carry fibre directions; a muscle that gets shorter thickens, one that gets longer thins, at
  constant volume, and only its belly does so, not its tendons;
* the hollow of the armpit is loose tissue. It is never sculpted: it appears because the folds in front
  (pectoralis) and behind (latissimus, teres major) are stiff and what lies between them is not.

In the resting pose nothing moves, exactly. The result fades into the model's own skinning along the
upper forearm. No vertex of any model is named here; everything follows from landmarks.
"""
from __future__ import annotations

import math

import numpy as np

from . import meshops as mo
from . import timeline
from .lattice import ElasticSolver, Lattice
from .rotations import unit

DEFAULTS = {
    "cell_mm": 11.0, "subdivision": 4,
    "volume_stiffness": 4.0,
    "glide_ribs": 0.06, "glide_scapula": 0.02, "bursa": 0.10, "axilla": 0.12, "joint": 0.03,
    "attach": 40.0, "attach_soft": 1.5,
    "trapezius_glide": 1.0, "trapezius_glide_mm": (5.0, 20.0),   # share of the ordinary stiffness in the layer between the upper trapezius and the blade (1 = grown together), and
                                           # how far above the blade's upper face that layer lies. The muscle runs from the neck to the collarbone and passes over the turning blade
    "deltoid_insertion": 0.42,             # share of the humerus above which flesh glides on the bone
    "septa": 0.0,                          # how firmly the two sheets between the muscles of the arm (septum intermusculare mediale and laterale) tie the flesh to the shaft (0 = none, as up to v10:
    "septa_share": (0.50, 0.95),           # then the raised arm drags the flesh of its inner side along the bone and thins it). Where they run, as shares of the humerus: from below the insertion
    "septa_mm": (12.0, 32.0),              # of the deltoid to the condyles; and how far from the axis of the bone, for a humerus of 295 mm
    "origins_mm": (10.0, 24.0),            # the same for the two muscles that grow from the front and the back of the lower shaft (brachialis, inner head of the triceps)
    "tendon": 0.0,                         # how firmly the tendon of the biceps holds the lower end of its belly (0 = not, as up to v10). A tendon does not stretch: at a given bend of the elbow
    "tendon_share": (0.68, 0.90),          # the belly ends at a given place, wherever the arm is raised to. Part of the humerus whose flesh in front of the bone counts as that end,
    "tendon_mm": (24.0, 6.0, 30.0),        # half its width, the depth below the skin at which it begins and its thickness, for a humerus of 295 mm
    "tuberosity_mm": 28.0,                 # where it is fixed: so far from the axis of the elbow on the radius
    "ligament_mm": 20.0, "ligament": 3.0,  # how far the ligament from the coracoid lifts the armpit floor, and how firmly it holds
    "ligament_width_mm": 22.0,             # half its width from front to back
    "ligament_deg": (50.0, 95.0),          # it tightens while the arm rises from the first to the second angle from the trunk
    "fade": (0.28, 0.46),                  # share of the forearm over which the result hands over to the rig's skinning (v0.3: 0.20-0.36, still within reach of the bent elbow's crease)
    "forearm_cut": 0.50,                   # the lattice ends here and follows the forearm
    "below_px_m": 0.20, "above_gh_m": 0.15, "trunk_fade_m": 0.06,
    "spine_lower_m": 0.0,                  # over the spine the solved flesh hands over to the neck this much lower than beside it: there the skin is tied to the bones of the
    "spine_width_m": (0.020, 0.050),       # neck and does not ride on the gliding trapezius. Fully up to the first, not at all beyond the second distance from the middle
    "throat_lower_m": 0.0,                 # at the front of the neck the solved flesh hands over this much lower than at its sides: throat, chin and jaw hang on the skull. Flesh that
    "throat_deg": (60.0, 110.0),           # reaches the chin pushes it up into the face when the shoulders rise. Fully up to the first, not at all beyond the second angle round the
    "throat_width_m": (0.070, 0.110),      # neck, counted from straight ahead, and only so far from the middle: the collarbones and the top of the shoulder stay solved
    "bursa_side_deg": 70.0,                # the gliding layer on the upper humerus lies under the deltoid only: up to this angle from lateral
    "taut": 0.5,                           # share of a muscle's lengthening its flesh follows freely; the rest is tension that keeps a stretched muscle flat
    "cut_fade_m": (0.015, 0.105),          # muscles fade out over this distance from the planes where the solved flesh ends: held flesh cannot change its length
    "settle": 90, "settle_tol_mm": 0.02,   # at most this many plain steps after the fast ones, until the points that carry the skin rest
    "steady": 2.5, "steady_weight": 20.0,   # every pose is solved once more near its own path evened out over this many frames, held this many times as strongly as by the flesh around (0: no)
    "crook_deg": (25.0, 70.0),             # the creases of the nearly straight elbow fade in its crook while the joint closes from the first to the second angle beyond standing (None: they stay)
    "crook_reach": (0.25, 0.44),           # so far round the joint, as shares of the upper arm's length: fully within the first, not at all beyond the second
    "relief": 2.5, "relief_floor": 0.35,   # how fast the relief on the skin fades as the muscle below is pulled long, and the least share that also counts over tendons
}
V03 = {"fade": (0.20, 0.36), "bursa_side_deg": 360.0, "taut": 1.0, "cut_fade_m": None, "crook_deg": None, "relief": 0.0, "settle": 0, "steady": 0.0, "neighbours_vote": False}      # what v0.3 did: gliding all round the shaft, no tension, muscles active up to the cut


def smoothstep(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def segment(X, a, b):
    """(parameter 0..1 unclamped, distance) of points to the axis a-b; distance uses the clamped foot."""
    d = b - a
    t = ((X - a) @ d) / (d @ d)
    tc = np.clip(t, 0, 1)
    return t, np.linalg.norm(X - a - tc[:, None] * d, axis=1)


def rod(a, b, r, step):
    """Sample points on a round bar (axis plus one ring)."""
    n = max(int(np.linalg.norm(b - a) / step), 2)
    ax = unit(b - a)
    u = unit(np.cross(ax, [1.0, 0, 0]) if abs(ax[0]) < .9 else np.cross(ax, [0, 1.0, 0]))
    v = np.cross(ax, u)
    P = []
    for t in np.linspace(0, 1, n):
        c = a + t * (b - a)
        P.append(c)
        P += [c + r * (math.cos(q) * u + math.sin(q) * v) for q in np.linspace(0, 2 * np.pi, 6, endpoint=False)]
    return np.array(P)


def ball(c, r, step):
    g = np.arange(-r, r + 1e-9, step)
    P = np.array(np.meshgrid(g, g, g, indexing="ij")).reshape(3, -1).T
    return c + P[np.linalg.norm(P, axis=1) <= r]


def patch(tri, step):
    """Points on a triangle."""
    a, b, c = (np.asarray(p, float) for p in tri)
    n = max(int(max(np.linalg.norm(b - a), np.linalg.norm(c - a)) / step), 2)
    return np.array([a + i / n * (b - a) + j / n * (c - a) for i in range(n + 1) for j in range(n + 1 - i)])


class Owned:
    """The part of a surface (body or garment) that one side's flesh carries."""

    def __init__(self, idx, w, W, B, seam, P):
        self.idx, self.w, self.W, self.B, self.seam, self.P = idx, w, W, B, seam, P

    def posed(self, x, trunk):
        """Positions for the lattice state x. Towards the midline they join the trunk exactly, so left and right meet."""
        X, T = self.W @ x, self.P @ trunk[:3, :3].T + trunk[:3, 3]
        return T + self.seam[:, None] * (X - T)

    def gradient(self, F):
        return (self.B @ F.reshape(len(F), 9)).reshape(-1, 3, 3)


class ShoulderTissue:
    """One side. ``rest_co`` is the approved standing surface of the body mesh."""

    def __init__(self, sk, thorax, s, rest_co, tris, muscles=None, options=None, fold=None):
        """``fold``: the hidden fold between arm and trunk of an adapted model (``hidden_fold.load_fold``), or None."""
        self.sk, self.thorax, self.s, self.opt = sk, thorax, s, {**DEFAULTS, **(options or {})}
        self.fold = fold
        o = self.opt
        self.rest = sk.fk({})
        W = lambda n: sk.landmark_world(self.rest, n)
        L = {n: W(f"{n}_{s}") for n in ("GH", "EJC", "WJC", "TS", "AI", "SA", "AA", "AC", "GC", "CP", "MB1", "MB2", "LB1", "LB2", "ACL", "SC", "EL", "EM")}
        L.update({n: W(n) for n in ("IJ", "PX", "C7", "T8")})
        self.L = L
        self.lat = sk.anatomical_right if s == "R" else -sk.anatomical_right
        self.bone = {b: sk.side_bone(b, s) for b in ("clavicle", "scapula", "upperarm", "forearm")}
        self.hum = float(np.linalg.norm(L["EJC"] - L["GH"]))
        h = o["cell_mm"] / 1000
        x0 = thorax.x0
        lo_z, hi_z = L["PX"][2] - o["below_px_m"], L["GH"][2] + o["above_gh_m"]
        self.z_range = (lo_z, hi_z)
        P = np.asarray(rest_co, float)
        inside = (P[:, 2] > lo_z) & (P[:, 2] < hi_z)
        lateral = (P - [x0, 0, 0]) @ self.lat
        t_arm, _ = segment(P, L["GH"], L["EJC"])
        cut = L["EJC"] + (o["forearm_cut"] + 0.10) * (L["WJC"] - L["EJC"])
        far = max(float((q - [x0, 0, 0]) @ self.lat) for q in (L["EJC"], cut)) + 0.09
        box_lo = min(lo_z, cut[2] - 0.03)
        a = np.array([x0, P[inside, 1].min() - h, box_lo]) - self.lat * 2 * h
        b = np.array([x0, P[inside, 1].max() + h, hi_z]) + self.lat * far
        lo, hi = np.minimum(a, b), np.maximum(a, b)

        def keep(C):
            tf, df = segment(C, L["EJC"], L["WJC"])
            th, dh = segment(C, L["GH"], L["EJC"])
            arm = (np.minimum(df, dh) < 0.085) & (tf < o["forearm_cut"] + 0.06) & (th > 0.3)
            return arm | (C[:, 2] > lo_z)
        cuts = [(fold["sheet"], fold["sheet_tris"])] if fold is not None else []
        self.skin_rest = P
        self.lattice = Lattice(P, tris, lo, hi, h, o["subdivision"], keep, cuts)
        self._tag()
        self._bones()
        self.muscles = muscles
        self._assemble()
        self._skin(P, tris)

    # ------------------------------------------------------------------- tissue classes
    def _tag(self):
        o, L, lat = self.opt, self.L, self.lattice
        C, h = lat.centre, lat.h
        n = len(lat)
        self.rib = self.thorax.gap_rest(C)[0]
        self.t, self.dh = segment(C, L["GH"], L["EJC"])
        k = np.ones(n)
        # skin, latissimus and serratus glide on the ribs
        k = np.where((self.rib > -h) & (self.rib < 0.9 * h), o["glide_ribs"], k)
        # the blade glides on the ribs: everything between its costal face and the cage
        V = np.array([L[q] for q in ("TS", "SA", "GC", "LB1", "LB2", "AI", "MB2", "MB1")])
        T = np.array([[0, 1, 2], [0, 2, 3], [0, 3, 7], [7, 3, 4], [7, 4, 6], [6, 4, 5]])
        self.blade = (V, T)
        nrm = unit(np.cross(L["AA"] - L["TS"], L["AI"] - L["TS"]))
        nrm = nrm if nrm @ self.sk.forward > 0 else -nrm         # towards the ribs
        d = np.abs(mo.SurfaceDistance(V, T).query(C)[0])
        side = (C - L["TS"]) @ nrm
        under = (side > 0.2 * h) & (d < 0.045) & (self.rib > -h) & (self.rib < 0.05) & (d < 1.3 * np.abs(side) + 0.004)
        k = np.where(under, o["glide_scapula"], k)
        # the upper trapezius glides over the blade: a layer above the hollow between the blade's upper edge and its spine; at the spine itself the middle part is grown on
        if o["trapezius_glide"] < 1:
            a, b = o["trapezius_glide_mm"]
            ends = L["AA"] - L["TS"]
            u = ((C - L["TS"]) @ ends) / (ends @ ends)
            height = self._above_the_blade(C)
            back = (C - L["TS"] - u[:, None] * ends) @ -unit(nrm)
            over = (height > a / 1000) & (height < b / 1000) & (u > -0.15) & (u < 0.95) & (back < 0.006) & (back > -0.055)
            k = np.where(over, np.minimum(k, o["trapezius_glide"]), k)
            self.over_the_blade = over
        # deltoid over the humeral head and upper shaft
        up = (self.t < o["deltoid_insertion"]) & (self.t > -0.12)
        if o["bursa_side_deg"] < 180:
            rad = C - L["GH"] - self.t[:, None] * (L["EJC"] - L["GH"])
            cap = (C - L["GH"]) @ unit(L["GH"] - L["EJC"]) > 0       # above the joint the layer lies under the acromion, all round
            up &= cap | (rad @ self.lat > math.cos(math.radians(o["bursa_side_deg"])) * np.maximum(np.linalg.norm(rad, axis=1), 1e-9))
        k = np.where(up & (self.dh > 0.011) & (self.dh < 0.011 + h), np.minimum(k, o["bursa"]), k)
        # armpit: between chest wall and arm, below the joint, behind the pectoral and in front of the latissimus fold
        y = (C - L["GH"]) @ self.sk.forward
        ax = (self.rib > h) & (self.dh > 0.030) & (C[:, 2] < L["GH"][2] - 0.02) & (self.t < 0.75) & (np.abs(y) < 0.028) \
            & ((C - L["GH"]) @ self.lat < 0.0)
        self.axilla = ax
        k = np.where(ax, np.minimum(k, o["axilla"]), k)
        self.k = k
        self.under = under

    def _above_the_blade(self, C):
        """Height of points over the hollow above the blade's spine (its floor runs from the spine to the upper edge), metres along the body's upright."""
        L = self.L
        P = np.array([L[q] for q in ("TS", "AA", "GC", "SA")])
        X = np.column_stack([P[:, :2] - P[:, :2].mean(0), np.ones(4)])
        q = np.linalg.lstsq(X, P[:, 2], rcond=None)[0]           # the floor as one tilted plane
        return C[:, 2] - np.column_stack([C[:, :2] - P[:, :2].mean(0), np.ones(len(C))]) @ q

    # --------------------------------------------------------------------------- bones
    def _bones(self):
        o, L, lat = self.opt, self.L, self.lattice
        q, h = lat.q, lat.h
        st = 0.8 * h
        gap = self.thorax.gap_rest(q)[0]
        x = (q - [self.thorax.x0, 0, 0]) @ self.lat
        zlo, zhi = self.z_range
        # nodes that never move relative to the trunk: rib cage and spine, midline, cut planes
        neck = np.linalg.norm((q - self.sk.bones["neck"].head)[:, :2], axis=1) < 0.045
        t, d = segment(q, L["GH"], L["EJC"])
        gx = (L["GH"] - [self.thorax.x0, 0, 0]) @ self.lat
        arm = (x > 0.75 * gx) & (t > 0.30) & (gap > 2 * h)       # arm and forearm, never the trunk
        tf, _ = segment(q, L["EJC"], L["WJC"])
        belly = (q[:, 2] < L["PX"][2] - 0.02) & (np.linalg.norm((q - [self.thorax.x0, self.thorax.c.mean(), 0])[:, :2] / [0.085, 0.07], axis=1) < 1)
        fixed = ~arm & ((gap < -0.8 * h) | (x < 1.6 * h) | (q[:, 2] < zlo + 1.6 * h) | (q[:, 2] > zhi - 1.6 * h) | (neck & (q[:, 2] > L["C7"][2] - 0.03)) | belly)
        # cut plane of the arm: follows the forearm rigidly
        armcut = arm & (tf > o["forearm_cut"])
        self.fixed = fixed | armcut
        self.fixed_bone = np.where(armcut, 1, 0)[self.fixed]     # 0 trunk, 1 forearm
        self.att = []

        def attach(bone, P, w, name):
            c = lat.locate(P)
            c0 = lat.lo + (lat.ijk[np.maximum(c, 0)] + 0.5) * h
            ok = np.linalg.norm(P - c0, axis=1) < h              # inside the flesh
            P, c = P[ok], c[ok]
            if len(P):
                self.att.append({"bone": bone, "P": P, "W": lat.embed_point(P, c), "w": np.full(len(P), w), "name": name})
        b = self.bone
        shaft0 = L["GH"] + o["deltoid_insertion"] * (L["EJC"] - L["GH"])
        hinge = unit(L["EL"] - L["EM"])
        fd = unit(L["WJC"] - L["EJC"])
        front = np.cross(hinge, fd)
        front = unit(front if front @ self.sk.forward > 0 else -front)
        sc = self.scale = self.hum / 0.295
        attach(b["upperarm"], rod(shaft0, L["GH"] + 0.88 * (L["EJC"] - L["GH"]), 0.010, st), o["attach"], "humerus shaft")
        attach(b["upperarm"], rod(L["EL"] - 0.012 * sc * hinge, L["EM"] + 0.012 * sc * hinge, 0.007 * sc, st), o["attach"], "elbow condyles")
        if o["septa"]:
            a = L["EJC"] - L["GH"]
            side = unit(hinge - (hinge @ unit(a)) * unit(a))
            u = np.arange(o["septa_share"][0], o["septa_share"][1], st / np.linalg.norm(a))
            ahead = np.cross(unit(a), side)
            ahead *= 1 if ahead @ front > 0 else -1
            for way, reach, name in ((side, "septa_mm", "outer septum of the arm"), (-side, "septa_mm", "inner septum of the arm"), (ahead, "origins_mm", "origin of the brachialis"),
                                     (-ahead, "origins_mm", "origin of the inner triceps head")):
                v = np.arange(o[reach][0], o[reach][1] + 0.1, st * 1000) * sc / 1000
                attach(b["upperarm"], (L["GH"] + u[:, None, None] * a + v[None, :, None] * way).reshape(-1, 3), o["septa"], name)
        end = L["EJC"] + 0.5 * (L["WJC"] - L["EJC"])
        attach(b["forearm"], rod(L["EJC"] - 0.013 * sc * fd - 0.021 * sc * front, L["EJC"] + 0.030 * sc * fd - 0.016 * sc * front, 0.005 * sc, st), o["attach"], "elbow tip")
        attach(b["forearm"], rod(L["EJC"] + 0.030 * sc * fd - 0.014 * sc * front, end - 0.008 * sc * hinge, 0.006 * sc, st), o["attach"], "ulna")
        attach(b["forearm"], rod(L["EJC"] + 0.028 * sc * fd + 0.016 * sc * hinge, end + 0.012 * sc * hinge, 0.006 * sc, st), o["attach"], "radius")
        attach(b["upperarm"], rod(L["GH"], shaft0, 0.008, st), o["attach"], "upper humerus")
        attach(b["upperarm"], ball(L["GH"], 0.019, st), o["attach"], "humeral head")
        attach(b["clavicle"], rod(L["SC"], L["AC"], 0.005, st), o["attach"], "collarbone")
        V, T = self.blade
        attach(b["scapula"], np.vstack([patch(V[f], st) for f in T]), o["attach"], "shoulder blade")
        attach(b["scapula"], rod(L["TS"], L["AA"], 0.004, st), o["attach"], "spine of the blade")
        attach(b["scapula"], np.vstack([rod(L["AA"], L["ACL"], 0.004, st), rod(L["ACL"], L["AC"], 0.004, st)]), o["attach"], "acromion")
        attach(b["scapula"], rod(L["GC"], L["CP"], 0.005, st), o["attach"], "coracoid")
        self._ligament(lat)
        if o["tendon"]:
            self._tendon(lat, fd, hinge)
        # tissue squeezed between two bones that move against each other is joint space, not flesh
        node_bone = np.zeros((len(q), 4), bool)
        for a in self.att:
            if "cord" in a:
                continue
            node_bone[np.unique(a["W"].indices), {b["upperarm"]: 0, b["scapula"]: 1, b["clavicle"]: 2, b["forearm"]: 3}[a["bone"]]] = True
        nb = node_bone[lat.cells].any(1)
        joint = (nb.sum(1) > 1) | (nb.any(1) & self.fixed[lat.cells].any(1) & (self.t < 0.9))
        joint |= (np.linalg.norm(lat.centre - L["GH"], axis=1) < 0.030) & ~nb[:, 0]
        self.joint = joint
        self.k = np.where(joint, np.minimum(self.k, o["joint"]), self.k)

    def _ligament(self, lat):
        """The suspensory ligament of the armpit: a sheet from the coracoid to the armpit's floor.

        It tightens when the arm is raised and lifts the floor between the two folds; that is what opens the hollow in life. A standing model
        whose armpit is closed shows the skin over the closed fold, not the floor above it, so how far the floor is lifted cannot be read off
        the model. ``ligament_mm`` states it and is experimental.
        """
        L, o = self.L, self.opt
        if o["ligament_mm"] <= 0:
            return
        sc = self.hum / 0.295
        c = lat.centre
        y = (c - L["GH"]) @ self.sk.forward
        x = (c - L["GH"]) @ self.lat
        down = L["GH"][2] - c[:, 2]
        # soft tissue under the joint, between chest wall and arm, in the middle between the front and the back fold
        m = (self.rib > 0.010 * sc) & (self.dh > 0.034 * sc) & (down > 0.030 * sc) & (down < 0.105 * sc) & (np.abs(y) < o["ligament_width_mm"] / 1000 * sc) & (x < 0.0) & (x > -0.075 * sc)
        P = c[m]
        if len(P):
            self.att.append({"bone": self.bone["scapula"], "P": P, "W": lat.embed_point(P, np.where(m)[0]), "w": np.full(len(P), o["ligament"]), "name": "armpit ligament",
                             "cord": self._ligament_cord, "anchor": L["CP"], "rest": np.linalg.norm(P - L["CP"], axis=1)})

    def _ligament_cord(self, a, pose, D):
        top = (a["anchor"][None] @ D[:3, :3].T + D[:3, 3])[0]
        lift = self.opt["ligament_mm"] / 1000 * self.hum / 0.295 * float(smoothstep(self.raised_deg(pose), *self.opt["ligament_deg"]))
        reach = np.maximum(a["rest"] - lift, 0.010) if lift > 0 else np.full(len(a["rest"]), np.inf)

        def cord(Y):                                             # pulls only where the sheet would be longer than it is
            v = Y - top
            n = np.maximum(np.linalg.norm(v, axis=1), 1e-9)
            return top + v * np.minimum(1.0, reach / n)[:, None]
        return cord

    def _tendon(self, lat, fd, hinge):
        """The lower end of the biceps, tied to the radius by a cord of the length it has while standing."""
        L, o, sc = self.L, self.opt, self.hum / 0.295
        half, deep, thick = np.array(o["tendon_mm"]) * sc / 1000
        down = unit(L["EJC"] - L["GH"])
        side = unit(hinge - (hinge @ down) * down)
        ahead = np.cross(side, down)
        ahead *= 1 if ahead @ self.sk.forward > 0 else -1
        q, S = lat.centre, self.skin_rest

        def frame(X):
            v = X - L["GH"]
            return v @ down / self.hum, v @ side, v @ ahead
        u, v, f = frame(S)
        skin = (u > 0.5) & (u < 1.0) & (f > 0) & (np.abs(v) < 0.06 * sc) & (f < 0.09 * sc)
        cu, cv, cf = frame(q)
        a, b = o["tendon_share"]
        P = [i for i in np.where((cu > a) & (cu < b) & (np.abs(cv) < half) & (cf > 0.012 * sc) & (self.t > 0.5))[0]
             if (near := skin & (np.abs(u - cu[i]) < 0.03) & (np.abs(v - cv[i]) < 0.008 * sc)).any() and deep <= f[near].max() - cf[i] < deep + thick]
        if P:
            root = L["EJC"] + o["tuberosity_mm"] / 1000 * sc * fd
            self.att.append({"bone": self.bone["forearm"], "P": q[P], "W": lat.embed_point(q[P], np.array(P)), "w": np.full(len(P), o["tendon"]), "name": "biceps tendon",
                             "cord": self._tendon_cord, "anchor": root, "rest": np.linalg.norm(q[P] - root, axis=1)})

    def _tendon_cord(self, a, pose, D):
        root = (a["anchor"][None] @ D[:3, :3].T + D[:3, 3])[0]

        def cord(Y):                                             # pulls when it would have to be longer, never pushes
            v = Y - root
            n = np.maximum(np.linalg.norm(v, axis=1), 1e-9)
            return root + v * np.minimum(1.0, a["rest"] / n)[:, None]
        return cord

    def raised_deg(self, pose):
        """Angle between the upper arm and the trunk line."""
        W = lambda n: self.sk.landmark_world(pose, n)
        a, d = W(f"EJC_{self.s}") - W(f"GH_{self.s}"), W("PX") + W("T8") - W("IJ") - W("C7")
        return math.degrees(math.acos(np.clip(a @ d / (np.linalg.norm(a) * np.linalg.norm(d)), -1, 1)))

    # ---------------------------------------------------------------------- solver set-up
    def _assemble(self):
        o = self.opt
        kv = self.k * o["volume_stiffness"]
        self.solver = ElasticSolver(self.lattice, self.k, kv, self.fixed, [(a["W"], a["w"]) for a in self.att])

    def _skin(self, P, tris):
        self.body = self.own(P, tris)
        self.idx, self.w = self.body.idx, self.body.w

    def own(self, P, tris):
        """Which vertices of a surface this side owns, how strongly (0..1), and their embedding.

        Used for the body and for garments worn on it: the same flesh carries both."""
        o, L, lat = self.opt, self.L, self.lattice
        P = np.asarray(P, float)
        t, d = segment(P, L["GH"], L["EJC"])
        x = (P - [self.thorax.x0, 0, 0]) @ self.lat
        zlo, zhi = self.z_range
        h = lat.h
        w = (x >= 0).astype(float)
        n = mo.vertex_normals(P, tris)
        lower = o["spine_lower_m"] * (1 - smoothstep(x, *o["spine_width_m"])) * smoothstep(n[:, 1], 0.0, 0.4) if o["spine_lower_m"] else 0.0
        if o["throat_lower_m"]:
            ahead = (L["C7"][1] + L["IJ"][1]) / 2 - P[:, 1]
            front = 1 - smoothstep(np.degrees(np.arctan2(np.abs(x), ahead)), *o["throat_deg"])
            lower = lower + o["throat_lower_m"] * front * (1 - smoothstep(x, *o["throat_width_m"]))
        w = w * smoothstep(P[:, 2], zlo + 2 * h, zlo + 2 * h + o["trunk_fade_m"]) * (1 - smoothstep(P[:, 2] + lower, zhi - 5 * h, zhi - 2 * h))
        # arm vertices are owned fully down to the upper forearm, where the rig's skinning is rigid anyway
        tf, df = segment(P, L["EJC"], L["WJC"])
        onarm = (x > ((L["GH"] - [self.thorax.x0, 0, 0]) @ self.lat) * 0.75) & (np.minimum(d, df) < 0.12)
        w = np.where(onarm, (1 - smoothstep(tf, *o["fade"])) * np.maximum(w, smoothstep(t, 0.15, 0.4)), w)
        idx = np.where(w > 0)[0]
        cell = lat.locate(P[idx], -n[idx])
        near = np.linalg.norm(P[idx] - lat.centre[cell], axis=1) < 2.5 * h
        idx, cell = idx[near], cell[near]
        if not len(idx):                                         # a shoe, for example
            return Owned(idx, w[idx], None, lat.blend, np.zeros(0), P[idx])
        if self.opt.get("neighbours_vote", True):
            at = np.full(len(P), -1)
            at[idx] = np.arange(len(idx))
            E = at[mo.edges_of(np.asarray(tris))]
            cell, self.reattached = lat.agree(P[idx], cell, E[(E >= 0).all(1)])
        W = lat.embed(P[idx], cell)
        return Owned(idx, w[idx], W, lat.blend, smoothstep(x[idx], 0, 2.0 * h), P[idx])

    # ------------------------------------------------------------------------------ pose
    def targets(self, pose):
        M = {}

        def D(b):
            if b not in M:
                M[b] = pose[b] @ np.linalg.inv(self.sk.bones[b].rest)
            return M[b]
        ap = lambda T, X: X @ T[:3, :3].T + T[:3, 3]
        q = self.lattice.q[self.fixed]
        xf = ap(D(self.thorax.bone), q)
        m = self.fixed_bone == 1
        xf[m] = ap(D(self.bone["forearm"]), q[m])
        out = []
        for a in self.att:
            if "cord" in a:
                out.append(a["cord"](a, pose, D(a["bone"])))
            else:
                out.append(ap(D(a["bone"]), a["P"]))
        return xf, out

    def activity(self):
        """0..1 per cell: muscles act fully inside and not at all beside the planes where the solved flesh is cut off and held."""
        if not self.opt["cut_fade_m"]:
            return None
        if not hasattr(self, "_activity"):
            z, h, (lo, hi) = self.lattice.centre[:, 2], self.lattice.h, self.z_range
            self._activity = smoothstep(z - lo - 1.6 * h, *self.opt["cut_fade_m"]) * smoothstep(hi - 1.6 * h - z, *self.opt["cut_fade_m"])
        return self._activity

    def solve(self, pose, x=None, **kw):
        xf, tg = self.targets(pose)
        stretch = self.muscles.cell_stretch(pose, taut=self.opt["taut"], active=self.activity()) if self.muscles is not None else None
        if self.opt["settle"]:
            if not hasattr(self, "_watch"):
                self._watch = np.asarray(self.body.W.sum(0)).ravel() > 1e-9
            kw = {"settle": self.opt["settle"], "tol": self.opt["settle_tol_mm"] / 1000, "watch": self._watch, **kw}
        return self.solver.solve(self.lattice.q if x is None else x, xf, tg, stretch=stretch, **kw)

    def moves(self, poses):
        """Movement of trunk, collarbone, blade, upper arm and forearm from the standing pose: (poses, 5, 4, 4)."""
        bones = [self.thorax.bone, *(self.bone[b] for b in ("clavicle", "scapula", "upperarm", "forearm"))]
        inv = [np.linalg.inv(self.sk.bones[b].rest) for b in bones]
        return np.array([[np.asarray(P[b]) @ i for b, i in zip(bones, inv)] for P in poses])

    def evened(self, xs, poses, index, loop=True):
        """The solved states of a run of poses, evened out along the exercise's own timeline (:mod:`timeline`)."""
        return timeline.evened(np.asarray(xs), self.moves(poses), timeline.weights(index, len(xs), self.opt["steady"], loop))

    def relief(self, pose, state=None):
        """1 = the skin keeps the relief of the standing model, towards 0 = flat, for every owned body vertex (None: not used).

        A muscle that is pulled long gets thin and its borders flatten; the standing relief above it has lost its cause."""
        if self.muscles is None or not self.opt["relief"]:
            return None
        M = self.muscles
        L = M.cell_log_length(pose, state, self.opt["relief_floor"])
        d = np.maximum(np.asarray(M.adj.sum(1)).ravel(), 1)
        for _ in range(2):
            L = 0.5 * L + 0.5 * (M.adj @ L) / d
        return np.exp(-self.opt["relief"] * np.maximum(self.body.B @ L, 0)) * (1 - self.crook(pose))

    def crook(self, pose):
        """0..1 for every owned body vertex: how far the closing elbow has folded this skin. What the standing model shows in the crook are the creases of a
        nearly straight joint; once the joint has closed the skin lies in new folds, and the old ones, pushed together to a third of their length, would stand up as a rough edge."""
        if not self.opt["crook_deg"]:
            return np.zeros(len(self.idx))
        sk, s, L = self.sk, self.s, self.L
        at = {k: sk.landmark_world(pose, f"{k}_{s}") for k in ("GH", "EJC", "WJC")}
        bend = lambda q: math.degrees(math.acos(float(np.clip(unit(q["EJC"] - q["GH"]) @ unit(q["WJC"] - q["EJC"]), -1, 1))))
        shut = smoothstep(bend(at) - bend(L), *self.opt["crook_deg"])
        if shut <= 0:
            return np.zeros(len(self.idx))
        b = self.bone["upperarm"]
        D = (pose[b] @ np.linalg.inv(sk.bones[b].rest))[:3, :3]
        a, d = unit(L["EJC"] - L["GH"]), D.T @ unit(at["WJC"] - at["EJC"])
        inner = unit(d - (d @ a) * a)                            # the side the forearm closes towards, seen from the standing arm
        v = self.body.P - L["EJC"]
        r = np.linalg.norm(v, axis=1)
        near = 1 - smoothstep(r / self.hum, *self.opt["crook_reach"])
        return shut * near * smoothstep(v @ inner / np.maximum(r, 1e-9), -0.35, 0.15)

    def trunk(self, pose):
        b = self.thorax.bone
        return pose[b] @ np.linalg.inv(self.sk.bones[b].rest)

    def skin(self, x, pose, owned=None):
        """Posed positions of the owned vertices (body by default, or a garment from :meth:`own`)."""
        return (owned or self.body).posed(x, self.trunk(pose))

    def skin_gradient(self, x):
        """Deformation gradient at each owned body vertex (blend of the cells around it)."""
        return self.body.gradient(self.lattice.deformation(x))
