"""Constrained shoulder-girdle solver (v2): clavicle and scapula for a given arm elevation.

What is *solved* rather than looked up:

* the clavicle turns about the calibrated sternoclavicular point; the scapula turns about the AC
  joint, which stays closed exactly (the scapula is placed by the clavicle's end);
* the whole costal side of the scapula (superior angle, spine root, medial border, inferior angle,
  body centre, lateral border) keeps its resting distance to the rib-cage model. Posterior tilt and
  internal rotation come out of this contact and of the AC joint's range; there is no table for them;
* the literature prior only guides upward rotation and the clavicle, as a soft pull;
* all elevations are solved together with a smoothness term, so the result is one smooth motion and
  not a set of independent frames.

Measured against ribs that never follow the skin. A gap is a model quantity, see ``thorax.py``.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from .isb import Frames, isb_basis
from .rotations import euler_yxz

DATA = Path(__file__).resolve().parent.parent / "data"
PARAMS = ("SC_retraction", "SC_elevation", "SC_posterior_rotation",
          "ST_upward_rotation", "ST_posterior_tilt", "ST_internal_rotation")
CONTACT = ("TS", "MB1", "MB2", "AI", "SB", "LB2", "SA")


def rotvec(R):
    """Rotation vector(s) in degrees; R (..., 3, 3)."""
    R = np.asarray(R, float)
    c = np.clip((np.trace(R, axis1=-2, axis2=-1) - 1) / 2, -1, 1)
    v = np.stack([R[..., 2, 1] - R[..., 1, 2], R[..., 0, 2] - R[..., 2, 0], R[..., 1, 0] - R[..., 0, 1]], -1)
    n = np.linalg.norm(v, axis=-1)
    return np.degrees(np.arccos(c) / np.where(n < 1e-12, 1, n))[..., None] * v


def _yxz(a, b, c):
    """Batch of Ry(a) Rx(b) Rz(c), degrees."""
    a, b, c = (np.radians(np.asarray(q, float)) for q in (a, b, c))
    ca, sa, cb, sb, cc, sc = np.cos(a), np.sin(a), np.cos(b), np.sin(b), np.cos(c), np.sin(c)
    return np.stack([np.stack([ca * cc + sa * sb * sc, -ca * sc + sa * sb * cc, sa * cb], -1),
                     np.stack([cb * sc, cb * cc, -sb], -1),
                     np.stack([-sa * cc + ca * sb * sc, sa * sc + ca * sb * cc, ca * cb], -1)], -2)


WAYS = ("raising", "lowering")


SOFT_START = 30.0                                                # degrees of elevation above the standing arm

class GirdleSolver:
    """``load``: 0 (default) = the arm as measured with an empty hand; up to 1 = with the published change for a heavy hand-held load
    (``girdle_load_v1.json``, an option: see there why it is off). Raising and lowering then differ; ``way`` says where between them a pose lies."""

    def __init__(self, sk, thorax, prior=None, options=None, load=0.0):
        self.sk, self.thorax = sk, thorax
        self.load = float(load)
        self.load_data = json.loads((DATA / "girdle_load_v1.json").read_text()) if load else None
        self.prior = prior or json.loads((DATA / "girdle_prior_v2.json").read_text())
        self.opt = {"contact": True, "prior": True, "ac_limits": True, **(options or {})}
        self.rest = sk.fk({})
        self.side = {s: self._prep(s) for s in ("R", "L")}
        self.table = {}

    def _prep(self, s):
        sk = self.sk
        F = Frames(sk, self.rest, s)
        M = isb_basis(sk, s)
        W = lambda n: sk.landmark_world(self.rest, n)
        pts = {k: W(f"{k}_{s}") for k in CONTACT + ("AC", "GHS", "AA", "GC")}
        P = np.array([pts[k] for k in CONTACT])
        return {"F": F, "M": M, "SC": W(f"SC_{s}"), "ACC": W(f"ACC_{s}"), "AC": pts["AC"], "pts": pts, "P": P,
                "gap0": self.thorax.gap_rest(P)[0], "sc0": euler_yxz(F.thorax.T @ F.clavicle),
                "st0": euler_yxz(F.thorax.T @ F.scapula), "elev_rest": F.humerothoracic()["elevation"]}

    # ------------------------------------------------------------ kinematics (thorax at rest)
    def rotations(self, s, x):
        """Armature-space rotation of clavicle and scapula from rest for the six parameters (deg); batched."""
        d = self.side[s]
        F, M = d["F"], d["M"]
        x = np.moveaxis(np.asarray(x, float), -1, 0)
        a, b, c = d["sc0"]
        zero = np.zeros_like(x[0])
        Rc = _yxz(a - x[0], b - x[1], c + zero) @ _yxz(zero, zero, x[2])
        a, b, c = d["st0"]
        Rs = _yxz(a + x[5], b - x[3], c + x[4])
        return M.T @ F.thorax @ Rc @ F.clavicle.T @ M, M.T @ F.thorax @ Rs @ F.scapula.T @ M

    def place(self, s, x):
        """(Qc, Qs, AC position); a scapula point p moves to ``AC + Qs (p - AC_rest)``."""
        d = self.side[s]
        Qc, Qs = self.rotations(s, x)
        return Qc, Qs, d["SC"] + Qc @ (d["ACC"] - d["SC"])

    def points(self, s, x, names):
        d = self.side[s]
        _, Qs, ac = self.place(s, x)
        return ac + (np.array([d["pts"][n] for n in names]) - d["AC"]) @ Qs.T

    def ac_relative(self, s, Qc, Qs):
        """Scapula relative to clavicle, change from rest, about the scapula's axes: (protraction, upward, tilt)."""
        d = self.side[s]
        S = d["M"].T @ d["F"].scapula
        r = rotvec(S.T @ (np.swapaxes(Qc, -1, -2) @ Qs) @ S)
        return np.stack([r[..., 1], -r[..., 0], r[..., 2]], -1)

    # ------------------------------------------------------------ prior
    def prior_at(self, s, e):
        """Where the guide curves would like the six girdle angles to be at elevation ``e`` (change from rest, deg)."""
        p, e0 = self.prior, self.side[s]["elev_rest"]
        x = self._own_curves(e0, e)
        for i, q in enumerate(PARAMS[:4]):                       # an imported table (see a41.py) replaces the curve of that angle
            t = p.get("table", {}).get(q)
            if t is None:
                continue
            lo, hi = t["at"][0], t["at"][-1]

            def curve(v):                                        # beyond its ends the engine's own curve goes on from the last value
                c = min(max(v, lo), hi)
                return float(np.interp(c, t["at"], t["value"])) + self._own_curves(e0, v)[i] - self._own_curves(e0, c)[i]
            x[i] = curve(e) - curve(e0)
        return np.array(x + [0.0, 0.0])

    def loaded(self, s, e, way):
        """What the load adds to the guide at elevation ``e``."""
        out = np.zeros(len(PARAMS))
        if self.load:
            d = self.load_data
            u = np.clip((e - self.side[s]["elev_rest"] - d["from_deg"]) / (d["full_deg"] - d["from_deg"]), 0, 1)
            for k, v in d[way].items():
                out[PARAMS.index(k)] = self.load * v * u * u * (3 - 2 * u)
        return out

    def _own_curves(self, e0, e):
        """(retraction, elevation, posterior rotation of the clavicle, upward rotation of the scapula), change from rest."""
        p = self.prior
        em = p["max_elevation_deg"]

        def ur(v):
            q = p["upward_rotation"]
            k = q["setting_phase_to_deg"]
            # the published ratio is an average over the whole raise, so the rate after the slow start is a little higher
            mean, v0 = 1 / (1 + q["gh_per_st"]), min(e0, k)
            rate = (mean * (em - v0) - q["setting_rate"] * (k - v0)) / (em - k)
            # smooth change of rate round the end of the setting phase
            w = 8.0
            ramp = w * np.log1p(np.exp((v - k) / w))
            return q["setting_rate"] * v + (rate - q["setting_rate"]) * ramp

        u = float(np.clip((e - e0) / (em - e0), 0, 1.1))
        c = p["clavicle"]
        f = lambda k: c[f"{k}_at_max"] * u ** c["shape_power"][k]
        return [f("retraction"), f("elevation"), f("posterior_rotation"), float(ur(e) - ur(e0))]

    # ------------------------------------------------------------ residuals, one row per elevation
    def residual(self, s, X, x0):
        d, p, o = self.side[s], self.prior, self.opt
        Qc, Qs, ac = self.place(s, X)
        P = ac[:, None, :] + (d["P"] - d["AC"]) @ np.swapaxes(Qs, -1, -2)
        g = self.thorax.gap_rest(P.reshape(-1, 3))[0].reshape(len(X), -1) * 1000
        g0 = d["gap0"] * 1000
        c = p["contact"]
        on = 1.0 if o["contact"] else 0.0
        out = [on * (g - g0) / np.array([c["sigma_mm"][k] for k in CONTACT]),
               on * np.minimum(g - c["minimum_fraction_of_rest_gap"] * g0, 0) / c["minimum_sigma_mm"]]
        sg = p["clavicle"]["sigma_deg"]
        w = 1.0 if o["prior"] else 0.05
        out.append(w * (X[:, :4] - x0[:, :4]) / np.array([sg["retraction"], sg["elevation"], sg["posterior_rotation"],
                                                          p["upward_rotation"]["sigma_deg"]]))
        r = p["weak_regularisation_deg"]
        out.append(X[:, 4:6] / np.array([r["posterior_tilt"], r["internal_rotation"]]))
        a = self.ac_relative(s, Qc, Qs)
        lim = np.array(p["ac_joint"]["soft_limit_deg"], float)
        out.append((1.0 if o["ac_limits"] else 0.0) * np.maximum(np.abs(a) - lim, 0) / p["ac_joint"]["sigma_deg"])
        return np.concatenate(out, 1)

    # ------------------------------------------------------------ all elevations together
    def solve(self, s, iterations=25, way="raising"):
        p = self.prior
        e0 = self.side[s]["elev_rest"]
        n = int(math.ceil((178 - e0) / p["grid_step_deg"])) + 1
        grid = np.linspace(e0, 178, n)
        x0 = np.array([self.prior_at(s, e) + self.loaded(s, e, way) for e in grid])
        X, k = x0.copy(), len(PARAMS)
        X[0] = 0.0                                                # the rest position itself is exact
        D = (np.eye(n)[:-2] - 2 * np.eye(n)[1:-1] + np.eye(n)[2:]) / p["smoothness_deg_per_step2"]
        S = np.kron(D, np.eye(k))
        nr = self.residual(s, X[:1], x0[:1]).shape[1]
        rows = np.arange(n * nr).reshape(n, nr)
        full = lambda Y: np.concatenate([self.residual(s, Y, x0).ravel(), S @ Y.ravel()])
        f = full(X)
        lam = 1e-3
        for _ in range(iterations):
            J = np.zeros((n * nr, n * k))
            for j in range(k):
                h = np.zeros(k)
                h[j] = 0.2
                dj = (self.residual(s, X + h, x0) - self.residual(s, X - h, x0)) / 0.4
                J[rows, (np.arange(n) * k + j)[:, None]] = dj
            A = np.vstack([J, S])[:, k:]
            H, gr = A.T @ A, A.T @ f
            c0 = float(f @ f)
            for _ in range(12):
                step = np.linalg.solve(H + lam * np.diag(np.diag(H)), -gr).reshape(n - 1, k)
                Y = X.copy()
                Y[1:] += np.clip(step, -8, 8)
                f1 = full(Y)
                if f1 @ f1 <= c0:
                    break
                lam *= 8
            else:
                break
            X, f, lam = Y, f1, max(lam / 5, 1e-7)
            if c0 - float(f @ f) < 1e-7 * max(c0, 1):
                break
        key = s if way == "raising" else (s, way)
        self.table[key] = {"grid": grid, "X": X, "M": _spline_moments(grid, X), "cost": float(f @ f)}
        return self.table[key]

    def params(self, s, e, way=0.0):
        """The six parameters (deg, change from rest) at an elevation, C2-smooth in between. ``way``: 0 raising ... 1 lowering (the same without a load)."""
        if self.load and way > 0:
            up = self._at(s, "raising", e) if way < 1 else 0.0
            return up * (1 - way) + self._at(s, "lowering", e) * way
        return self._at(s, "raising", e)

    def _at(self, s, way, e):
        key = s if way == "raising" else (s, way)
        if key not in self.table:
            self.solve(s, way=way)
        t = self.table[key]
        x, xs, Y, m = float(np.clip(self.eased(s, e), t["grid"][0], t["grid"][-1])), t["grid"], t["X"], t["M"]
        i = int(np.clip(np.searchsorted(xs, x) - 1, 0, len(xs) - 2))
        h = xs[i + 1] - xs[i]
        a, b = (xs[i + 1] - x) / h, (x - xs[i]) / h
        return a * Y[i] + b * Y[i + 1] + ((a ** 3 - a) * m[i] + (b ** 3 - b) * m[i + 1]) * h ** 2 / 6

    def eased(self, s, e):
        """The blade does not start with a jerk when the arm leaves its resting place: over the first :data:`SOFT_START` degrees it catches up with the guide
        (the "setting phase": in people it moves little and unevenly during the first 30 degrees of raising the arm sideways, Inman 1944, read in secondary
        sources only; the shape of this start is an assumption). Above that the guide holds unchanged."""
        u = (e - self.side[s]["elev_rest"]) / SOFT_START
        return e if u <= 0 or u >= 1 else e + (e - self.side[s]["elev_rest"]) * (u * u * (3 - 2 * u) - 1)

    def pose(self, s, e, way=0.0):
        x = self.params(s, e, way)
        Qc, Qs, ac = self.place(s, x)
        d = self.side[s]
        return {"x": x, "Qc": Qc, "Qs": Qs, "AC": ac, "GH": ac + Qs @ (d["pts"]["GHS"] - d["AC"])}

    def report(self, s, step=5.0, way=0.0):
        d = self.side[s]
        rows = []
        for e in np.arange(math.ceil(d["elev_rest"] / step) * step, 176, step):
            q = self.pose(s, e, way)
            P = q["AC"] + (d["P"] - d["AC"]) @ q["Qs"].T
            g = self.thorax.gap_rest(P)[0]
            rows.append({"elevation": float(e), **{k: float(v) for k, v in zip(PARAMS, q["x"])},
                         "gap_mm": {k: float(v * 1000) for k, v in zip(CONTACT, g)},
                         "gap_change_mm": {k: float(v * 1000) for k, v in zip(CONTACT, g - d["gap0"])},
                         "AC_relative_deg": self.ac_relative(s, q["Qc"], q["Qs"]).tolist(),
                         "GH_move_mm": ((q["GH"] - d["pts"]["GHS"]) @ d["M"].T * 1000).tolist()})
        return rows


def _spline_moments(xs, Y):
    """Second derivatives of the natural cubic spline through (xs, Y)."""
    n, h = len(xs), np.diff(xs)
    A, rhs = np.zeros((n, n)), np.zeros_like(Y)
    A[0, 0] = A[-1, -1] = 1
    for i in range(1, n - 1):
        A[i, i - 1], A[i, i], A[i, i + 1] = h[i - 1], 2 * (h[i - 1] + h[i]), h[i]
        rhs[i] = 6 * ((Y[i + 1] - Y[i]) / h[i] - (Y[i] - Y[i - 1]) / h[i - 1])
    return np.linalg.solve(A, rhs)
