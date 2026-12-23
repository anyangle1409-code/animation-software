"""Rib cage as its own surface, independent of the deforming skin.

A stack of superellipses along a gently curved axis. The *shape* (how width and depth change
from the first to the tenth rib) is a generic adult profile; the *size* is calibrated once, on
the approved rest body, from published whole-cage dimensions scaled to stature and limited so
that a plausible thickness of soft tissue always remains outside the ribs. After that the
surface only ever moves with the thorax bone. It never follows the posed skin, so a gap measured
against it is a scapula-to-rib gap of the *model*, not a skin artefact.

It is a calibrated approximation, not a segmented rib cage: a negative gap means "deeper than the
modelled rib surface", not proven bone penetration.
"""
from __future__ import annotations

import numpy as np

# fraction of the cage height below the first rib -> relative half-width / front / back depth.
# Generic adult profile (narrow inlet, widest near ribs 7-8); shape only, sizes are calibrated.
LEVEL = np.array([0.00, 0.08, 0.17, 0.28, 0.40, 0.52, 0.64, 0.76, 0.88, 1.00])
F_WIDTH = np.array([0.36, 0.55, 0.70, 0.83, 0.92, 0.975, 1.00, 0.985, 0.94, 0.87])
F_FRONT = np.array([0.34, 0.45, 0.57, 0.70, 0.82, 0.91, 0.97, 1.00, 0.98, 0.93])
F_BACK = np.array([0.60, 0.74, 0.85, 0.93, 0.98, 1.00, 1.00, 0.98, 0.95, 0.91])
N_FRONT, N_BACK = 2.2, 2.7           # superellipse exponents: the back is fuller at the rib angles than the front


class ThoraxModel:
    """Implicit rib-cage surface in armature space at rest; ``bone`` carries it.

    Parameters (metres): ``top`` z of the first rib, ``height`` of the modelled cage,
    ``half_width`` at the widest level, ``axis_y`` (anteroposterior coordinate of the section
    centre at each level), ``front`` / ``back`` half-depths at each level.
    """

    def __init__(self, params, rest_bone, forward, bone="spine_03"):
        self.p = params
        self.bone = bone
        self.rest_inv = np.linalg.inv(rest_bone)
        self.fs = float(np.sign(forward[1]))                     # +1 when anterior is +Y
        z = params["top"] - LEVEL * params["height"]
        self.z = z[::-1]
        self.w = np.asarray(params["half_width_by_level"], float)[::-1]
        self.f = np.asarray(params["front_by_level"], float)[::-1]
        self.b = np.asarray(params["back_by_level"], float)[::-1]
        self.c = np.asarray(params["axis_y_by_level"], float)[::-1]
        self.x0 = params.get("x0", 0.0)

    # ---- geometry at rest -------------------------------------------------------------
    def _section(self, z):
        k = lambda v: np.interp(z, self.z, v)
        return k(self.w), k(self.f), k(self.b), k(self.c)

    def _phi(self, X):
        """Implicit radius: 1 on the surface, < 1 inside."""
        X = np.atleast_2d(np.asarray(X, float))
        w, f, b, c = self._section(X[:, 2])
        a = (X[:, 1] - c) * self.fs                              # + anterior
        d = np.where(a >= 0, f, b)
        n = np.where(a >= 0, N_FRONT, N_BACK)
        return (np.abs((X[:, 0] - self.x0) / w) ** n + np.abs(a / d) ** n) ** (1 / n)

    def _phi_grad(self, X):
        """Implicit radius and its gradient (analytic)."""
        z = X[:, 2]
        w, f, b, c = self._section(z)
        i = np.clip(np.searchsorted(self.z, z) - 1, 0, len(self.z) - 2)
        inr = (z >= self.z[0]) & (z <= self.z[-1])
        slope = lambda v: np.where(inr, (v[i + 1] - v[i]) / (self.z[i + 1] - self.z[i]), 0.0)
        a = (X[:, 1] - c) * self.fs
        ant = a >= 0
        d, n = np.where(ant, f, b), np.where(ant, N_FRONT, N_BACK)
        dd = np.where(ant, slope(self.f), slope(self.b))
        u, v = np.abs(X[:, 0] - self.x0) / w, np.abs(a) / d
        phi = np.maximum((u ** n + v ** n) ** (1 / n), 1e-6)
        k = phi ** (1 - n)
        gx = k * u ** (n - 1) * np.sign(X[:, 0] - self.x0) / w
        ga = k * v ** (n - 1) * np.sign(a) / d
        gz = -k * (u ** n * slope(self.w) / w + v ** n * dd / d) - ga * self.fs * slope(self.c)
        return phi, np.column_stack([gx, ga * self.fs, gz])

    def gap_rest(self, X, iterations=18):
        """Signed distance (m) to the rib surface and the outward direction at the nearest point, rest space.

        Walks the foot point along the surface until it lies straight below X. The cage ends at the
        first rib: a point above it is measured to the rim, it is never "inside".
        """
        X = np.atleast_2d(np.asarray(X, float))
        top = self.z[-1]
        c = self._section(X[:, 2])[3]
        phi = self._phi(X)
        inside = (phi < 1) & (X[:, 2] < top)
        A = np.column_stack([np.full(len(X), self.x0), c, X[:, 2]])
        Y = A + (X - A) / np.maximum(phi, 1e-3)[:, None]        # sections are star-shaped: this is on the surface
        Y[:, 2] = np.minimum(Y[:, 2], top)
        n = None
        for _ in range(iterations):
            p, g = self._phi_grad(Y)
            gn = np.maximum(np.linalg.norm(g, axis=1), 1e-9)
            n = g / gn[:, None]
            d = X - Y
            t = 0.5 * (d - np.sum(d * n, axis=1)[:, None] * n)
            m = np.linalg.norm(t, axis=1)
            Y = Y + t * np.minimum(1.0, 0.02 / np.maximum(m, 1e-12))[:, None]
            Y[:, 2] = np.minimum(Y[:, 2], top)
            for _ in range(2):
                p, g = self._phi_grad(Y)
                Y = Y - g * ((p - 1) / np.maximum(np.sum(g * g, axis=1), 1e-12))[:, None]
                Y[:, 2] = np.minimum(Y[:, 2], top)
        d = X - Y
        dist = np.linalg.norm(d, axis=1)
        p, g = self._phi_grad(Y)
        n = g / np.maximum(np.linalg.norm(g, axis=1), 1e-9)[:, None]
        rim = ~inside & (X[:, 2] > top) & (dist > 1e-6)
        n = np.where(rim[:, None], d / np.maximum(dist, 1e-9)[:, None], n)
        return np.where(inside, -dist, dist), n

    # ---- posed --------------------------------------------------------------------------
    def to_rest(self, pose, X):
        T = np.linalg.inv(self.rest_inv) @ np.linalg.inv(pose[self.bone])
        return np.atleast_2d(X) @ T[:3, :3].T + T[:3, 3]

    def gap(self, pose, X):
        """Signed gap (m) of armature-space points to the rib surface in this pose."""
        return self.gap_rest(self.to_rest(pose, X))[0]

    def mesh(self, nz=28, na=56):
        """Rest-space triangle mesh, for overlays only."""
        zz = np.linspace(self.z[0], self.z[-1], nz)
        th = np.linspace(0, 2 * np.pi, na, endpoint=False)
        V = []
        for z in zz:
            w, f, b, c = (float(v) for v in self._section(np.array(z)))
            cs, sn = np.cos(th), np.sin(th)
            n = np.where(sn >= 0, N_FRONT, N_BACK)
            r = (np.abs(cs) ** n + np.abs(sn) ** n) ** (-1 / n)
            d = np.where(sn >= 0, f, b)
            V.append(np.column_stack([self.x0 + w * r * cs, c + self.fs * d * r * sn, np.full(na, z)]))
        V = np.vstack(V)
        T = []
        for i in range(nz - 1):
            for j in range(na):
                a, b_, c_, d_ = i * na + j, i * na + (j + 1) % na, (i + 1) * na + j, (i + 1) * na + (j + 1) % na
                T += [[a, b_, d_], [a, d_, c_]]
        return V, np.array(T)


def calibrate(section, landmarks, stature, sex, forward, x0=0.0, front_tissue=0.011, back_tissue=0.025,
              side_tissue=0.012, side_tissue_upper=0.030, min_tissue=0.008):
    """Thorax parameters for one model.

    ``section(z)`` describes the trunk skin at rest: ``(front y, back y, radius(centre_y, angles))`` where
    ``radius`` returns the outermost trunk-skin distance from the point (x0, centre_y) along each angle
    (0 = model's lateral +X, 90 deg = +Y), nan where the arm root interrupts the trunk.

    Depth comes from the midline skin less soft tissue. Width comes from published whole-cage means
    (data/evidence_v1.json: cage_dimensions) scaled by stature and by how much deeper this model's chest
    is than average, then limited so that the stated soft tissue stays outside the ribs all round.
    """
    fs = float(np.sign(forward[1]))
    ref = {"male": dict(height=0.3659, width=0.3028, depth=0.1953, stature=1.76),
           "female": dict(height=0.3343, width=0.2754, depth=0.1777, stature=1.63)}[sex]
    s = stature / ref["stature"]
    top = landmarks["C7"][2] - 0.018 * s
    height = ref["height"] * s
    z = top - LEVEL * height
    sec = [section(v) for v in z]
    fy = np.array([q[0] for q in sec]) - fs * front_tissue * s
    by = np.array([q[1] for q in sec]) + fs * back_tissue * s
    half_depth = np.abs(fy - by) / 2
    k = int(np.argmax(half_depth[3:8]) + 3)
    D = half_depth[k] / ((F_FRONT[k] + F_BACK[k]) / 2)
    b = np.minimum(half_depth * 1.05, F_BACK * D)
    axis = by + fs * b                                           # the back is exact, the centre follows
    f = np.minimum(np.abs(fy - axis), F_FRONT * D * 1.05)
    build = float(np.clip(2 * D / (ref["depth"] * s), 0.9, 1.3))
    w = F_WIDTH * ref["width"] * s / 2 * build
    th = np.radians(np.arange(0, 360, 5))
    cs, sn = np.cos(th), np.sin(th)
    limited = []
    for i, v in enumerate(z):
        u = float(np.clip((LEVEL[i] - 0.45) / 0.25, 0, 1))
        t_side = (side_tissue_upper * (1 - u) + side_tissue * u) * s
        r_skin = sec[i][2](axis[i], th)
        ok = np.isfinite(r_skin)
        need = np.where(np.abs(cs) > 0.6, t_side, min_tissue * s)
        w0 = w[i]
        for _ in range(60):
            dd = np.where(sn * fs >= 0, f[i], b[i])
            n = np.where(sn * fs >= 0, N_FRONT, N_BACK)
            r = (np.abs(cs / w[i]) ** n + np.abs(sn / dd) ** n) ** (-1 / n)
            over = np.where(ok, r - (r_skin - need), -1)
            if over.max() <= 1e-4:
                break
            j = int(np.argmax(over))
            if abs(cs[j]) > 0.35:
                w[i] *= 0.985
            elif sn[j] * fs > 0:
                f[i] *= 0.985
            else:
                b[i] *= 0.985
        limited.append(bool(w[i] < w0 - 1e-6))
    # a rib cage is smooth from level to level: blend single awkward skin sections (armpit creases)
    sm = lambda q: np.convolve(np.pad(q, 1, mode="edge"), [0.25, 0.5, 0.25], mode="valid")
    for _ in range(2):
        w, f, b, axis = sm(w), sm(f), sm(b), sm(axis)
    for i in range(len(z)):                                      # ... and make sure it is still under the skin
        r_skin = sec[i][2](axis[i], th)
        for _ in range(60):
            dd, n = np.where(sn * fs >= 0, f[i], b[i]), np.where(sn * fs >= 0, N_FRONT, N_BACK)
            over = np.where(np.isfinite(r_skin), (np.abs(cs / w[i]) ** n + np.abs(sn / dd) ** n) ** (-1 / n) - (r_skin - 0.005), -1)
            if over.max() <= 1e-4:
                break
            w[i] *= 0.99
            f[i] *= 0.995
            b[i] *= 0.995
    return {"top": float(top), "height": float(height), "x0": float(x0),
            "half_width_by_level": w.tolist(), "front_by_level": f.tolist(), "back_by_level": b.tolist(),
            "axis_y_by_level": axis.tolist(),
            "calibration": {"stature_scale": round(s, 4), "chest_build_factor": round(build, 3),
                            "front_tissue_mm": round(front_tissue * s * 1000, 1), "back_tissue_mm": round(back_tissue * s * 1000, 1),
                            "side_tissue_mm": [round(side_tissue_upper * s * 1000, 1), round(side_tissue * s * 1000, 1)],
                            "max_width_mm": round(float(2 * w.max()) * 1000, 1), "max_depth_mm": round(float((f + b).max()) * 1000, 1),
                            "reference_width_depth_mm": [round(ref["width"] * s * 1000, 1), round(ref["depth"] * s * 1000, 1)],
                            "levels_limited_by_skin": limited}}
