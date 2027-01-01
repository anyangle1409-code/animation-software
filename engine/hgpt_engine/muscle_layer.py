"""Muscle layer: attachment lines, fibre paths, bellies and tendons as shape drivers for the soft tissue.

Every muscle is a fan of fibres from an origin line to an insertion line, each fixed to its bone. A
fibre takes the shortest way that does not cut through the rib cage, the humeral head or the shaft.
From its length in a pose the belly's stretch follows; tendons keep their length. The tissue solver
receives, per cell, a volume-keeping stretch: shorter means thicker, longer means thinner.

A muscle that is pulled long is tight, not slack: the flesh is asked to follow only a part of its lengthening (``taut``), and the rest acts as
tension that pulls its surface smooth. A muscle that gets shorter has to bulge by the full amount.

This is geometry. A short muscle is not claimed to be active and a long one not to be relaxed, and no
force is computed.

Two definitions exist. ``v2`` (15 muscles) is the yardstick of the regions and armpit measurements, the same for every version of the engine;
``v3`` (27 muscles) shapes the flesh from v0.4 on.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from .meshops import nearest_index
from .rotations import unit

DATA = Path(__file__).resolve().parent.parent / "data"
DIRS = ("fwd", "back", "up", "down", "lat", "med")
WRIST_DIRS = ("palm", "dorsal", "radial", "ulnar")
SPECS = {"v2": "muscle_layer_v2.json", "v3": "muscle_layer_v3.json"}
TIP_FLESH, TIP_ROUND, TIP_WIDE = 0.006, 0.035, 3.0               # lower tip of the shoulder blade under a muscle: flesh over it; how far beside it the muscle still lies higher, at least (metres on a man) and in heights of the rise


def load_spec(path=None):
    """``path``: "v2" (default), "v3" or a file."""
    d = json.loads((DATA / SPECS[path or "v2"] if (path or "v2") in SPECS else Path(path)).read_text())
    names = [m["name"] for m in d["muscles"]]
    if len(set(names)) != len(names):
        raise ValueError("duplicate muscle names")
    for m in d["muscles"]:
        for k in ("plain", "shape", "fibres", "thickness", "tendon", "origin", "insertion", "neighbours"):
            if k not in m:
                raise ValueError(f"{m['name']}: missing {k}")
        if sum(m["tendon"]) >= 0.9:
            raise ValueError(f"{m['name']}: no belly left between the tendons")
        for n in m["neighbours"]:
            if n not in names:
                raise ValueError(f"{m['name']}: unknown neighbour {n}")
        if m.get("layer", "surface") not in ("surface", "deep"):
            raise ValueError(f"{m['name']}: layer must be surface or deep")
        q = m.get("side")
        if q and not (set(q) == {"head", "shaft"} and q["head"] and set(q["head"]) <= set(DIRS) and q["shaft"] in ("lat", "med") and {"head", "shaft"} <= set(m["wrap"])):
            raise ValueError(f"{m['name']}: a side needs both the ball and the shaft, and both must be in its list of obstacles")
    return d


class MuscleLayer:
    K = 17                                                       # points per fibre

    def __init__(self, sk, thorax, s, spec=None, stature=None):
        self.sk, self.thorax, self.s = sk, thorax, s
        self.spec = load_spec(spec) if spec is None or isinstance(spec, str) else spec
        self.scale = (stature or sk.meta.get("mesh_height_m", 1.77)) / self.spec["reference_stature_m"]
        self.rest = sk.fk({})
        lat = sk.anatomical_right if s == "R" else -sk.anatomical_right
        self.dirs = {"fwd": sk.forward, "back": -sk.forward, "up": sk.up, "down": -sk.up, "lat": lat, "med": -lat}
        self._wrist = None
        W = lambda n: sk.landmark_world(self.rest, n if n in sk.landmarks else f"{n}_{s}")
        self.W = W
        gh, ejc, wjc = W("GH"), W("EJC"), W("WJC")
        self.gh, self.ejc = gh, ejc
        h = unit(W("EL") - W("EM"))
        u = unit(ejc - gh)
        hz = unit(h - (h @ u) * u)
        hx = np.cross(hz, u)
        hx = hx if hx @ sk.forward > 0 else -hx
        f = unit(wjc - ejc)
        fz = unit(h - (h @ f) * f)
        fx = np.cross(fz, f)
        fx = fx if fx @ hx > 0 else -fx
        self.hframe = (gh, ejc, hz, hx)
        self.fframe = (ejc, wjc, fz, fx)
        self.head_r, self.shaft_r = 0.0240 * self.scale, 0.0110 * self.scale
        self.m = []
        for q in self.spec["muscles"]:
            o, i = (self._line(q[k], q["fibres"]) for k in ("origin", "insertion"))
            self.m.append({**q, "O": o, "I": i, "ob": self._bone(q["origin"]["bone"]), "ib": self._bone(q["insertion"]["bone"]),
                           "t": q["thickness"] * self.scale})
        self.names = [q["name"] for q in self.m]
        self.rest_paths = self.paths(self.rest)
        self.rest_len = {n: _length(p) for n, p in self.rest_paths.items()}
        self.cells = None

    def _bone(self, b):
        n = self.sk.side_bone(b, self.s)
        return n if n in self.sk.bones else b

    def wrist_dirs(self):
        """Directions at the wrist of the standing model: towards palm, back of the hand, thumb side and little-finger side."""
        if self._wrist is None:
            rs, us, wj, ej = (self.W(n) for n in ("RS", "US", "WJC", "EJC"))
            f = unit(wj - ej)
            r = unit((rs - us) - ((rs - us) @ f) * f)
            # fingers down the axis, thumb side = r: the palm lies towards r x f on the anatomical right, f x r on the left
            right = self.dirs["lat"] @ self.sk.anatomical_right > 0
            p = np.cross(r, f) if right else np.cross(f, r)
            self._wrist = {"palm": p, "dorsal": -p, "radial": r, "ulnar": -r}
        return self._wrist

    def _point(self, p):
        if "hum" in p or "fore" in p:
            a, b, z, x = self.hframe if "hum" in p else self.fframe
            t, az, r = p.get("hum", p.get("fore"))
            az = math.radians(az)
            return a + t * (b - a) + r * self.scale * (math.cos(az) * z + math.sin(az) * x)
        w = sum(c for c, _ in p["at"])
        if abs(w - 1) > 1e-6:
            raise ValueError(f"point weights must sum to 1: {p}")
        X = sum(c * self.W(n) for c, n in p["at"])
        for d in DIRS:
            if d in p:
                X = X + self.dirs[d] * p[d] * self.scale
        for d in WRIST_DIRS:
            if d in p:
                X = X + self.wrist_dirs()[d] * p[d] * self.scale
        if "rib" in p:                                           # sit on the ribs at this distance
            for _ in range(4):
                g, n = self.thorax.gap_rest(X[None])
                X = X + n[0] * (p["rib"] * self.scale - g[0])
        return X

    def _line(self, part, n):
        P = np.array([self._point(p) for p in part["line"]])
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        s = s / max(s[-1], 1e-9)
        t = np.linspace(0, 1, n)
        return np.column_stack([np.interp(t, s, P[:, k]) for k in range(3)])

    # ------------------------------------------------------------------------ paths
    def paths(self, pose, iterations=140, only=None) -> dict:
        """{muscle: (fibres, K, 3)} shortest ways round the obstacles, armature space. ``only``: names; every fibre finds its way alone, so leaving
        the others out changes nothing."""
        D = {}

        def mot(b):
            if b not in D:
                D[b] = pose[b] @ np.linalg.inv(self.sk.bones[b].rest)
            return D[b]
        ap = lambda T, X: X @ T[:3, :3].T + T[:3, 3]
        U = mot(self._bone("upperarm"))
        gh, ejc = ap(U, self.gh[None])[0], ap(U, self.ejc[None])[0]
        Sc = mot(self._bone("scapula"))
        tip = ap(Sc, self.W("AI")[None])[0]
        side = {}
        X, clear, flags, sl = [], [], [], {}
        s = np.linspace(0, 1, self.K)
        k = 0
        for m in self.m:
            if only is not None and m["name"] not in only:
                continue
            a, b = ap(mot(m["ob"]), m["O"]), ap(mot(m["ib"]), m["I"])
            P = a[:, None] * (1 - s)[None, :, None] + b[:, None] * s[None, :, None]
            e = np.minimum(np.minimum(s, 1 - s) / 0.22, 1.0)
            if m.get("side"):                                    # which side of the joint it passes: of the ball as seen from the blade, of the shaft as seen from the arm
                w = Sc[:3, :3] @ unit(sum(self.dirs[q] for q in m["side"]["head"])), U[:3, :3] @ (self.hframe[2] * (1 if m["side"]["shaft"] == "lat" else -1))
                P = _tent(P, s, gh, self.head_r + 0.5 * m["t"], w[0])
                side[m["name"]] = w
            sl[m["name"]] = slice(k, k + len(P))
            k += len(P)
            X.append(P)
            clear.append(np.tile(0.5 * m["t"] * e, (len(P), 1)))
            flags.append(np.tile([[o in m["wrap"] for o in ("ribs", "head", "shaft", "blade_tip")]], (len(P), 1)))
        X, clear, flags = np.vstack(X), np.vstack(clear), np.vstack(flags)
        ends = X[:, [0, -1]].copy()
        rib = np.where(flags[:, 0])[0]
        ball, rod = flags[:, 1].copy(), flags[:, 2].copy()
        for n in side:
            ball[sl[n]] = rod[sl[n]] = False                     # these are led round the joint on one side only
        for it in range(iterations):
            X[:, 1:-1] = 0.5 * (X[:, :-2] + X[:, 2:]) * 0.95 + 0.05 * X[:, 1:-1]
            if ball.any():
                X = _out_of_sphere(X, gh, self.head_r + clear, ball)
            for n, (w, v) in side.items():
                X[sl[n]] = _over_ball(X[sl[n]], gh, self.head_r + clear[sl[n]], w)
                X[sl[n]] = _over_rod(X[sl[n]], gh + 0.08 * (ejc - gh), ejc, self.shaft_r + clear[sl[n]], v)
            if rod.any():
                X = _out_of_rod(X, gh + 0.08 * (ejc - gh), ejc, self.shaft_r + clear, rod)
            if len(rib) and (it % 2 == 0 or it > iterations - 6):
                Y = X[rib][:, 1:-1]
                R = self.thorax.to_rest(pose, Y.reshape(-1, 3))
                g, n = self.thorax.gap_rest(R, 5)
                T = pose[self.thorax.bone][:3, :3] @ self.thorax.rest_inv[:3, :3]
                # bounded steps: deep inside the cage the distance is only approximate
                push = np.clip(clear[rib][:, 1:-1].ravel() - g, 0, 0.005)[:, None] * (n @ T.T)
                Z = X[rib]
                Z[:, 1:-1] += push.reshape(Y.shape)
                X[rib] = Z
            X[:, [0, -1]] = ends
        if flags[:, 3].any():
            X[flags[:, 3]] = self._over_tip(X[flags[:, 3]], clear[flags[:, 3]], pose, Sc, tip)
        return {n: X[c] for n, c in sl.items()}

    def _over_tip(self, X, clear, pose, blade, tip):
        """Lines over the lower tip of the shoulder blade are lifted over it, straight off the blade, the closer they pass the more.

        The lift depends only on where a line runs without the tip. As an obstacle the tip let a line rest beside it in one moment and on top of it in the
        next; so nothing can slip off, and a little further beside the tip means a little lower."""
        out = blade[:3, :3] @ self._blade_back()
        high = float(np.clip(self.thorax.gap(pose, tip[None])[0], 0, 0.03)) + TIP_FLESH * self.scale
        v = X - tip
        off = v @ out                                            # how far the line already lies over the tip
        beside = np.linalg.norm(v - off[:, :, None] * out, axis=2)
        s = np.linspace(0, 1, X.shape[1])
        free = _bump(1 - np.minimum(np.minimum(s, 1 - s) / 0.22, 1))                     # the ends stay where they are attached
        lift = np.maximum(TIP_FLESH * self.scale + clear - off, 0) * _bump(beside / max(TIP_ROUND * self.scale, TIP_WIDE * high)) * free
        return X + lift[:, :, None] * out

    def _blade_back(self):
        """Direction that looks backwards out of the plate of the shoulder blade, in the standing body."""
        a, b, c = self.W("AA"), self.W("TS"), self.W("AI")
        n = np.cross(b - c, a - c)
        return unit(n * np.sign(n @ self.dirs["back"]))

    def state(self, pose) -> dict:
        """Paths, relative length and belly stretch of every fibre."""
        P = self.paths(pose)
        out = {}
        for m in self.m:
            n = m["name"]
            r = _length(P[n]) / self.rest_len[n]
            belly = 1 - sum(m["tendon"])
            lam = np.clip(1 + (r - 1) / belly, 0.35, 2.2)
            out[n] = {"path": P[n], "relative": r, "belly": lam}
        return out

    def penetration(self, pose, state=None) -> dict:
        """Deepest cut (mm) of every muscle's path through ribs, humeral head or shaft, attachments excluded."""
        P = state or self.state(pose)
        U = pose[self._bone("upperarm")] @ np.linalg.inv(self.sk.bones[self._bone("upperarm")].rest)
        ap = lambda X: X @ U[:3, :3].T + U[:3, 3]
        gh, ejc = ap(self.gh[None])[0], ap(self.ejc[None])[0]
        out = {}
        for m in self.m:
            Q = P[m["name"]]["path"][:, 4:-4].reshape(-1, 3)
            g = self.thorax.gap(pose, Q)
            h = np.linalg.norm(Q - gh, axis=1) - self.head_r
            a, b = gh + 0.12 * (ejc - gh), ejc
            t = np.clip(((Q - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
            sh = np.linalg.norm(Q - a - t[:, None] * (b - a), axis=1) - self.shaft_r
            v = {"ribs": g.min(), "humeral head": h.min(), "humerus shaft": sh.min()}
            k = min(v, key=v.get)
            out[m["name"]] = {"depth_mm": round(float(max(-v[k], 0)) * 1000, 2), "bone": k}
        return out

    # ------------------------------------------------------------ cells of the lattice
    def bind(self, lattice, soft=None, reach="near", options=None):
        """Give each cell a muscle, a fibre, a fibre direction and a belly share, from the resting shape.

        ``reach="near"`` (v0.3): only cells inside a muscle's own thickness, which left most of the flesh under the skin without any muscle.
        ``reach="all"``: a surface muscle also carries the fat and skin above it (``REACH``). A cell that lies deeper inside a deep muscle than inside
        the surface muscle over it belongs to the deep one.
        """
        wide = {**REACH, **(options or {})} if reach == "all" else None
        C = lattice.centre
        best = np.full(len(C), 1e9 if wide else 9.0)
        mus = np.full(len(C), -1)
        depth = np.full(len(C), 9.0)                             # 0 on the middle surface of the cell's muscle, 1 at its border, more outside of it
        fib, dirn, belly = np.zeros(len(C)), np.zeros((len(C), 3)), np.zeros(len(C))
        for k, m in sorted(enumerate(self.m), key=lambda q: wide is not None and q[1].get("layer") == "deep"):      # deep ones last
            P = self.rest_paths[m["name"]]
            F, K = P.shape[:2]
            fu, su = np.linspace(0, F - 1, max(4 * F, 9)), np.linspace(0, K - 1, 3 * K)
            G = _resample(P, fu, su)                             # fine sheet (a, b, 3)
            tan = np.gradient(G, axis=1)
            tan /= np.maximum(np.linalg.norm(tan, axis=2, keepdims=True), 1e-9)
            acr = np.gradient(G, axis=0)
            nrm = np.cross(tan, acr)
            nl = np.linalg.norm(nrm, axis=2, keepdims=True)
            nrm = nrm / np.maximum(nl, 1e-9)
            # outward: away from the ribs for trunk muscles, away from the humerus for arm muscles
            mid = G.reshape(-1, 3)
            out = self.thorax.gap_rest(mid)[1]
            a, b = self.gh, self.ejc
            t = np.clip(((mid - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
            rad = mid - a - t[:, None] * (b - a)
            dh = np.linalg.norm(rad, axis=1)
            near = np.clip(1.6 - dh / 0.045, 0, 1)[:, None]
            out = unit_rows(near * unit_rows(rad) + (1 - near) * out).reshape(nrm.shape)
            sg = np.sign((nrm * out).sum(2, keepdims=True))
            nrm = np.where(nl > 1e-9, nrm * np.where(sg == 0, 1, sg), out)
            d, i = (np.reshape(q, -1) for q in nearest_index(mid).query(C, 1))
            v = C - mid[i]
            nn = nrm.reshape(-1, 3)[i]
            dn = (v * nn).sum(1)
            dt = np.linalg.norm(v - dn[:, None] * nn, axis=1)
            half = 0.5 * m["t"]
            own = d / half if m["shape"] == "tube" else np.maximum(np.abs(dn) / half, dt / np.minimum(half + 0.004 * self.scale, 0.012 * self.scale))
            if wide and m.get("layer") == "deep":
                ok, score = (own < 1) & (own < depth), np.full(len(C), -1e9)
            elif wide:
                side, far = wide["side_mm"] / 1000 * self.scale, wide["out_mm"] / 1000 * self.scale
                if m["shape"] == "tube":
                    r = np.maximum(d - half, 0) / (0.030 * self.scale)
                    ok = d < half + wide["tube_mm"] / 1000 * self.scale
                    score = 0.25 + r
                else:
                    lim = np.where(dn > 0, far, wide["inward"] * m["t"])
                    ok = (np.abs(dn) < lim) & (dt < side + 0.35 * np.maximum(dn, 0))
                    score = np.where(dn > 0, dn / (0.030 * self.scale), -dn / (0.6 * m["t"])) + np.maximum(dt - 0.006 * self.scale, 0) / (0.010 * self.scale)
                score = score - 0.25 * m["priority"]
            elif m["shape"] == "tube":
                r = np.where(dn > 0, d / (0.5 * m["t"] + m["outer"] * self.scale), d / (0.62 * m["t"]))
                ok = r < 1
                score = r * 1.1
            else:
                r = np.where(dn > 0, dn / (0.5 * m["t"] + m["outer"] * self.scale), -dn / (0.75 * m["t"]))
                ok = (r < 1) & (dt < 0.009 * self.scale)
                score = 0.6 * r + 0.4 * dt / 0.009
            score = score if wide else score - 0.12 * m["priority"]
            take = ok if wide and m.get("layer") == "deep" else ok & (score < best)
            best[take], mus[take], depth[take] = score[take], k, own[take]
            ai, bi = np.unravel_index(i, G.shape[:2])
            fib[take] = fu[ai[take]]
            dirn[take] = tan.reshape(-1, 3)[i[take]]
            s = su[bi] / (K - 1)
            t0, t1 = m["tendon"]
            belly[take] = (smooth(s, t0 * 0.6, t0 * 1.4 + 1e-3) * (1 - smooth(s, 1 - t1 * 1.4 - 1e-3, 1 - t1 * 0.6)))[take]
        if soft is not None:
            belly = np.where(soft, 0.0, belly)
        self.cells = {"muscle": mus, "fibre": fib, "dir": dirn, "belly": belly, "depth": depth}
        self.adj = lattice.adj
        d = np.maximum(np.asarray(self.adj.sum(1)).ravel(), 1)
        self._avg = lambda E: (0.4 * E + 0.6 * ((self.adj @ E.reshape(len(E), -1)) / d[:, None]).reshape(E.shape))
        return self.cells

    def volumes(self, lattice) -> dict:
        """{muscle: cm3 of flesh inside the muscle's own borders} in the standing model (the fat and skin it carries are left out)."""
        c = self.cells
        v = lattice.fill * (lattice.h * 100) ** 3
        return {n: round(float(v[(c["muscle"] == k) & (c["depth"] < 1)].sum()), 1) for k, n in enumerate(self.names)}

    def cell_log_length(self, pose, state=None, floor=0.0):
        """Logarithm of the belly stretch of the muscle in every cell (0 = as at rest). ``floor``: least share that also reaches tendon cells."""
        st = state or self.state(pose)
        c = self.cells
        loglam = np.zeros(len(c["muscle"]))
        for k, m in enumerate(self.m):
            i = np.where(c["muscle"] == k)[0]
            if len(i):
                b = st[m["name"]]["belly"]
                loglam[i] = np.interp(c["fibre"][i], np.arange(len(b)), np.log(b)) * np.maximum(c["belly"][i], floor)
        return loglam

    def cell_stretch(self, pose, state=None, smooth_steps=3, taut=1.0, active=None):
        """(cells, 3, 3) volume-keeping stretch every cell aims for, smooth from cell to cell.

        ``taut``: share of a lengthening the flesh follows without resisting (1 = v0.3, no tension). ``active``: 0..1 per cell, fades the muscles
        out towards places where the flesh is held, because there it cannot get longer or shorter."""
        c = self.cells
        loglam = self.cell_log_length(pose, state)
        loglam = np.where(loglam > 0, taut * loglam, loglam)
        if active is not None:
            loglam = loglam * active
        f = c["dir"]
        E = loglam[:, None, None] * (1.5 * f[:, :, None] * f[:, None, :] - 0.5 * np.eye(3))
        for _ in range(smooth_steps):
            E = self._avg(E)
        w, V = np.linalg.eigh(E)
        return np.einsum("cij,cj,ckj->cik", V, np.exp(w), V)


# ------------------------------------------------------------------------------ helpers
REACH = {"out_mm": 70.0, "side_mm": 28.0, "tube_mm": 35.0, "inward": 1.2}      # how far a surface muscle carries what lies above and beside it, for a stature of 1.77 m


def smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def unit_rows(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def _length(P):
    return np.linalg.norm(np.diff(P, axis=1), axis=2).sum(1)


def _resample(P, fu, su):
    F, K = P.shape[:2]
    i = np.clip(np.floor(fu).astype(int), 0, max(F - 2, 0))
    a = (fu - i)[:, None, None] if F > 1 else np.zeros((len(fu), 1, 1))
    Q = P[i] * (1 - a) + P[np.minimum(i + 1, F - 1)] * a
    j = np.clip(np.floor(su).astype(int), 0, K - 2)
    b = (su - j)[None, :, None]
    return Q[:, j] * (1 - b) + Q[:, j + 1] * b


def _out_of_sphere(X, c, r, rows):
    v = X - c
    d = np.maximum(np.linalg.norm(v, axis=2), 1e-9)
    hit = rows[:, None] & (d < r)
    return np.where(hit[:, :, None], c + v / d[:, :, None] * r[:, :, None], X)


def _bump(u):
    """1 in the middle, 0 from ``u`` = 1 on, without an edge: the shape in which flesh lies over the lower tip of the shoulder blade."""
    u = np.clip(u, 0, 1)
    return (1 - u * u) ** 2


def _tent(P, s, c, r, w):
    """Start of a path that has to pass the ball ``c`` on its side ``w``: from end to end over a point just outside the ball there."""
    a, b = P[:, :1], P[:, -1:]
    d = b - a
    t = np.clip(((c - a) * d).sum(2) / np.maximum((d * d).sum(2), 1e-12), 0.05, 0.95)[:, 0]
    v = a[:, 0] + t[:, None] * d[:, 0] - c
    lift = np.maximum(r - v @ w, 0) * (np.linalg.norm(v - (v @ w)[:, None] * w, axis=1) < 2 * r)
    h = np.minimum(s[None] / t[:, None], (1 - s[None]) / (1 - t[:, None]))
    return P + (h * lift[:, None])[:, :, None] * w


def _over_ball(X, c, r, w):
    """Lift points that lie in the ball, or behind it as seen from ``w``, on to its ``w`` side. A round ball alone cannot hold a line on one side;
    in the body the shoulder blade and the shaft do."""
    v = X - c
    h = v @ w
    q = r * r - ((v * v).sum(2) - h * h)
    top = np.sqrt(np.maximum(q, 0))
    hit = (q > 0) & (h < top) & (h > -3 * r)
    return np.where(hit[:, :, None], X + (top - h)[:, :, None] * w, X)


def _over_rod(X, a, b, r, w):
    """The same for the shaft from ``a`` to ``b``; ``w`` is square to it."""
    d = b - a
    t = ((X - a) @ d) / (d @ d)
    v = X - a - t[:, :, None] * d
    h = v @ w
    q = r * r - ((v * v).sum(2) - h * h)
    top = np.sqrt(np.maximum(q, 0))
    hit = (q > 0) & (h < top) & (h > -3 * r) & (t > 0) & (t < 1)
    return np.where(hit[:, :, None], X + (top - h)[:, :, None] * w, X)


def _out_of_rod(X, a, b, r, rows):
    d = b - a
    t = ((X - a) @ d) / (d @ d)
    v = X - a - t[:, :, None] * d
    n = np.linalg.norm(v, axis=2)
    hit = rows[:, None] & (n < r) & (t > 0) & (t < 1)
    return np.where(hit[:, :, None], X + v / np.maximum(n, 1e-9)[:, :, None] * (r - n)[:, :, None], X)
