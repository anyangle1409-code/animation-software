"""The hidden fold between arm and trunk: skin that touches skin while the arm hangs, and becomes the armpit when it is raised.

A standing model shows only the outside. Where the inner side of the arm rests against the trunk its surface usually jumps straight from one
to the other, so arm and trunk are one piece down to the place where they part. A raised arm then drags the trunk along as a web, and there is
no skin from which a hollow could open. In life the two walls exist and lie against each other.

This module finds the crease in horizontal cuts of the resting surface, opens the mesh along it up to the level of the axillary fold, and lines
the slit with two walls that meet in an arch, the roof of the armpit. It works from landmarks and from the model's own crease; nothing is copied
from another body and no vertex is named. Every original vertex keeps its number and its place, so the standing model looks as before.

Reading a package and writing an adapted copy is all it does; a source model is never written.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import meshops as mo
from .deform import MeshData, polygon_edges, triangulate  # noqa: F401  (MeshData: type of the argument)

DEFAULTS = {
    "fold_share": 0.0635,        # upper end of the arm-trunk furrow below the acromion, as a share of stature (axilla height against acromial height, ANSUR II men)
    "roof_mm": 14.0,             # least rise of the roof above the line between the two ends of the furrow, for a stature of 1.75 m
    "furrow_deg": 12.0,          # where the model's own crease turns less than this it has ended, and the cut ends with it
    "outward": 1.0,              # where the crease runs further outward than up it has left the armpit: it is the line between a fold and the arm on the outside
    "arch": 1.0,                 # shape of the roof between the two ends: 0.5 = half an ellipse (upright at the ends), 1 = a flat arch that leaves them at an angle
    "step_mm": 3.0, "spacing_mm": 6.5, "gap_mm": 0.30, "rim_gap_mm": 0.04, "snap": 0.18,
    "end_margin_mm": 8.0,        # keep this far below the top of a gap the model already has
    "scale": 1.0, "band": 1.0,   # size of the parts against an armpit, and how wide the strip round the crease is in which the mesh may be cut, against that size (fingers: finger_webs.py)
}


# ------------------------------------------------------------------------------------------------ horizontal cuts
def section_loops(P, T, z):
    """Closed outlines of the surface at height z, each (k, 2), every one a chain of edge crossings."""
    d = P[:, 2] - z
    s = d > 0
    q = s[T]
    hit = np.where(q.any(1) & ~q.all(1))[0]
    link, pos = {}, {}
    for t in T[hit]:
        ends = []
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            if s[a] != s[b]:
                k = (int(min(a, b)), int(max(a, b)))
                if k not in pos:
                    u = d[a] / (d[a] - d[b])
                    pos[k] = P[a, :2] + u * (P[b, :2] - P[a, :2])
                ends.append(k)
        if len(ends) == 2:
            link.setdefault(ends[0], []).append(ends[1])
            link.setdefault(ends[1], []).append(ends[0])
    out, seen = [], set()
    for k in link:
        if k in seen:
            continue
        chain, cur = [k], k
        seen.add(k)
        while True:
            nxt = [n for n in link[cur] if n not in seen]
            if not nxt:
                break
            cur = nxt[0]
            seen.add(cur)
            chain.append(cur)
        if len(chain) > 8:
            out.append(np.array([pos[c] for c in chain]))
    return out


def _resample(L, step):
    L = np.vstack([L, L[:1]])
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(L, axis=0), axis=1))])
    n = max(int(s[-1] / step), 8)
    t = np.linspace(0, s[-1], n, endpoint=False)
    return np.column_stack([np.interp(t, s, L[:, k]) for k in (0, 1)])


def _holds(L, q):
    x, y = L[:, 0], L[:, 1]
    x2, y2 = np.roll(x, -1), np.roll(y, -1)
    c = ((y > q[1]) != (y2 > q[1])) & (q[0] < (x2 - x) * (q[1] - y) / np.where(y2 == y, 1e-15, y2 - y) + x)
    return c.sum() % 2 == 1


def neck(L, arm, trunk, near=None, step=0.0015, reach=0.012, longest=0.16, window=None):
    """Narrowest place of one outline between the arm (point ``arm``) and the trunk (point ``trunk``): (front point, back point, turn at each in degrees) or None.

    A chord between two outline points counts when it parts the two. ``near``: the pair found one step below, which the new one should continue.
    ``reach``: length of outline on both sides over which the turn is measured; ``longest``: chords longer than this are not looked at; ``window``: with ``near``,
    only outline points this close to one of its ends are looked at.
    """
    Q = _resample(L, step)
    n = len(Q)

    def winding(c):                                              # angle collected along the outline as seen from c
        v = Q - c
        a = np.unwrap(np.arctan2(v[:, 1], v[:, 0]))
        return v, a
    if near is not None and window is not None:
        m = np.where(np.minimum(np.linalg.norm(Q - near[0], axis=1), np.linalg.norm(Q - near[1], axis=1)) < window)[0]
        i, j = (m[k] for k in np.triu_indices(len(m), 1))
        i, j = i[j - i >= 4], j[j - i >= 4]
    else:
        i, j = np.triu_indices(n, 4)
    ln = np.linalg.norm(Q[i] - Q[j], axis=1)
    keep = ln < longest
    i, j, ln = i[keep], j[keep], ln[keep]

    def inside(c):
        v, a = winding(c)
        back = np.arctan2(v[j, 0] * v[i, 1] - v[j, 1] * v[i, 0], np.sum(v[i] * v[j], 1))
        return np.abs(a[j] - a[i] + back) > np.pi
    ok = inside(arm) != inside(trunk)
    i, j, ln = i[ok], j[ok], ln[ok]
    if not len(i):
        return None
    cost = ln.copy()
    if near is not None:                                         # stay on the crease that was followed so far
        a = np.linalg.norm(Q[i] - near[0], axis=1) + np.linalg.norm(Q[j] - near[1], axis=1)
        b = np.linalg.norm(Q[j] - near[0], axis=1) + np.linalg.norm(Q[i] - near[1], axis=1)
        cost = ln + 1.2 * np.minimum(a, b)
    k = int(np.argmin(cost))
    p, q = i[k], j[k]
    r = max(int(reach / step), 2)

    def turn(m):
        u, v = Q[m] - Q[(m - r) % n], Q[(m + r) % n] - Q[m]
        return float(np.degrees(np.arctan2(u[0] * v[1] - u[1] * v[0], u @ v)))
    area = 0.5 * np.sum(Q[:, 0] * np.roll(Q[:, 1], -1) - np.roll(Q[:, 0], -1) * Q[:, 1])
    s = -np.sign(area)                                           # positive = the outline bends inwards here: a crease
    ends = [(Q[p], s * turn(p)), (Q[q], s * turn(q))]
    if near is not None and np.linalg.norm(Q[p] - near[0]) + np.linalg.norm(Q[q] - near[1]) > np.linalg.norm(Q[q] - near[0]) + np.linalg.norm(Q[p] - near[1]):
        ends = ends[::-1]
    return ends


class Crease:
    """The crease between arm and trunk of one side, height by height: ``z`` ascending, ``F``/``B`` front and back points, ``turn`` their sharpness."""

    def __init__(self, P, T, gh, ejc, centre, forward, options=None):
        o = {**DEFAULTS, **(options or {})}
        self.gh, self.ejc, self.o = np.asarray(gh, float), np.asarray(ejc, float), o
        fwd = np.asarray(forward, float)[:2]
        step = o["step_mm"] / 1000
        band = np.abs(P[:, 2] - gh[2] + 0.13) < 0.16
        part = T[band[T].any(1)]
        axis = lambda z: self.gh[:2] + (z - gh[2]) / (ejc[2] - gh[2]) * (self.ejc - self.gh)[:2]
        apart = None
        for z in np.arange(gh[2] - 0.26, gh[2] - 0.05, step):    # from below: the last height at which arm and trunk are two outlines
            L = [q for q in section_loops(P, part, z) if len(q) > 12]
            own = [q for q in L if _holds(q, axis(z))]
            if own and not any(_holds(q, centre[:2]) for q in own):
                apart = z
            elif apart is not None:
                break
        if apart is None:
            raise ValueError("arm and trunk never part below the shoulder joint")
        self.saddle = float(apart)
        z, rows, near = apart + 0.5 * step, [], None
        while z < gh[2] - 0.045:
            L = [q for q in section_loops(P, part, z) if _holds(q, axis(z)) and _holds(q, centre[:2])]
            if L:
                e = neck(max(L, key=len), axis(z), centre[:2], near)
                if e is not None:
                    if near is None and (e[0][0] - e[1][0]) @ fwd < 0:
                        e = e[::-1]
                    near = (e[0][0], e[1][0])
                    rows.append((z, *e[0][0], *e[1][0], e[0][1], e[1][1]))
            z += step
        self._take(np.array(rows))

    def _take(self, R):
        self.z, self.F, self.B, self.turn = R[:, 0], R[:, 1:3], R[:, 3:5], R[:, 5:7]
        k = np.array([0.25, 0.5, 0.25])
        for A in (self.F, self.B):                               # an even line; the cut itself follows the mesh
            for _ in range(2):
                A[1:-1] = k[0] * A[:-2] + k[1] * A[1:-1] + k[2] * A[2:]

    def axis(self, z):
        """Middle of the arm at any height."""
        return self.gh[:2] + ((z - self.gh[2]) / (self.ejc[2] - self.gh[2]))[:, None] * (self.ejc - self.gh)[:2]

    def at(self, z):
        """(front point, back point) at any height; below the saddle the line between arm and trunk runs on as it does there."""
        z = np.asarray(z, float)
        lo = np.minimum(z - self.z[0], 0)[..., None]
        m = min(4, len(self.z) - 1)
        g = lambda A: np.stack([np.interp(z, self.z, A[:, k]) for k in (0, 1)], -1) + lo * (0.5 * (self.F + self.B)[m] - 0.5 * (self.F + self.B)[0]) / (self.z[m] - self.z[0])
        return g(self.F), g(self.B)

    def side(self, X):
        """Signed distance of points to the crease sheet; positive on the arm's side."""
        F, B = self.at(X[:, 2])
        d = B - F
        ln = np.linalg.norm(d, axis=1)
        d = np.where(ln[:, None] > 0.012 * self.o["scale"], d / np.maximum(ln, 1e-9)[:, None], self._mean())
        n = np.column_stack([-d[:, 1], d[:, 0]])
        n = n * np.sign(np.sum((self.axis(X[:, 2]) - 0.5 * (F + B)) * n, 1))[:, None]
        return np.sum((X[:, :2] - 0.5 * (F + B)) * n, 1), n

    def _mean(self):
        d = (self.B - self.F)[np.linalg.norm(self.B - self.F, axis=1) > 0.02 * self.o["scale"]].mean(0)
        return d / np.linalg.norm(d)

    def lean(self, top):
        """How far the middle of the furrow moves sideways for every step up, on the way to the height ``top``."""
        D = self._mean()
        k = self.z <= max(top, self.z[min(3, len(self.z) - 1)])
        m = 0.5 * (self.F + self.B)[k] @ np.array([-D[1], D[0]])
        return float(np.clip(np.polyfit(self.z[k], m, 1)[0], -0.6, 0.6)) if k.sum() > 2 else 0.0

    def ends(self, level):
        """Heights at which the furrow ends in front and at the back: at the axillary level, or lower where the model's own crease has ended before
        or has turned away over the outside of the body."""
        out = []
        D = self._mean()
        for k, (A, way) in enumerate(((self.F, -1.0), (self.B, 1.0))):
            t = np.convolve(np.pad(self.turn[:, k], 1, mode="edge"), np.ones(3) / 3, mode="valid")
            bad = np.where((t < self.o["furrow_deg"]) & (self.z > self.saddle + 0.02))[0]
            top = self.z[bad[0]] if len(bad) else self.z[-1]
            away = way * np.gradient(A @ D, self.z) if len(self.z) > 2 else np.zeros(len(self.z))
            up = np.where(away < self.o["outward"])[0]           # the bottom of the furrow is flat by nature; from here on it rises
            if len(up):
                flat = np.where(away[up[0]:] >= self.o["outward"])[0]
                if len(flat):
                    top = min(top, self.z[up[0] + flat[0]])
            out.append(float(min(level, top)))
        return out


# ------------------------------------------------------------------------------------------------ cutting the mesh
class Surface:
    """A triangle mesh under the knife: every new point is a mix of two old ones, so weights, shape keys and texture places follow."""

    def __init__(self, P, tris, corner):
        self.P = [p for p in np.asarray(P, float)]
        self.tris = [tuple(int(v) for v in t) for t in tris]
        self.corner = [tuple(tuple((int(c), 1.0) for c in [k])[0:1] for k in t) for t in corner]     # per corner: mix of old corners
        self.mix = [((i, 1.0),) for i in range(len(P))]          # per point: mix of old points
        self.n0 = len(P)

    def copy_point(self, i):
        self.P.append(np.array(self.P[i]))
        self.mix.append(self.mix[i])
        return len(self.P) - 1

    def between(self, a, b, u):
        self.P.append((1 - u) * self.P[a] + u * self.P[b])
        self.mix.append(blend(self.mix[a], self.mix[b], u))
        return len(self.P) - 1


def blend(a, b, u):
    d = {}
    for m, w in ((a, 1 - u), (b, u)):
        for i, v in m:
            d[i] = d.get(i, 0.0) + w * v
    return tuple(d.items())


def cut(S: Surface, phi, region, snap):
    """Split the triangles that the line ``phi == 0`` crosses inside ``region`` (bool per triangle). Returns the nodes of the line and its segments."""
    P = np.array(S.P)
    f = np.array(phi, float)
    T = np.array(S.tris)
    act = np.where(region)[0]
    E = np.sort(np.vstack([T[act][:, [0, 1]], T[act][:, [1, 2]], T[act][:, [2, 0]]]), axis=1)
    E = np.unique(E, axis=0)
    for a, b in E[f[E[:, 0]] * f[E[:, 1]] < 0]:                  # a crossing close to an end goes through that end: no slivers
        if f[a] == f[b]:                                         # an end was taken over by the edge before
            continue
        u = f[a] / (f[a] - f[b])
        if u < snap or u > 1 - snap:
            f[a if u < snap else b] = 0.0
    node = {}
    for a, b in E:
        if f[a] * f[b] < 0:
            node[(int(a), int(b))] = S.between(int(a), int(b), f[a] / (f[a] - f[b]))
    segments, kill, new = [], [], []
    on = lambda a, b: node.get((min(a, b), max(a, b)))
    users = {}
    for t in range(len(T)):                                      # every triangle that owns a cut edge, in the region or beside it
        for a, b in ((T[t, 0], T[t, 1]), (T[t, 1], T[t, 2]), (T[t, 2], T[t, 0])):
            if (min(a, b), max(a, b)) in node:
                users.setdefault(t, 0)
    mark = set(act.tolist())
    for t in set(users) | mark:
        v = [int(q) for q in T[t]]
        c = S.corner[t]
        m = [on(v[k], v[(k + 1) % 3]) for k in range(3)]
        zero = [k for k in range(3) if f[v[k]] == 0.0 and t in mark]
        cm = [None if m[k] is None else blend(c[k], c[(k + 1) % 3], _share(S, m[k], v[k], v[(k + 1) % 3])) for k in range(3)]
        cuts = [k for k in range(3) if m[k] is not None]
        if len(cuts) == 2:
            k = next(q for q in range(3) if m[q] is not None and m[(q + 2) % 3] is not None)        # the corner cut off
            a, b, d = v[k], v[(k + 1) % 3], v[(k + 2) % 3]
            p, q = m[k], m[(k + 2) % 3]
            ca, cb, cd, cp, cq = c[k], c[(k + 1) % 3], c[(k + 2) % 3], cm[k], cm[(k + 2) % 3]
            new += [((a, p, q), (ca, cp, cq))]
            if np.linalg.norm(S.P[p] - S.P[d]) < np.linalg.norm(S.P[b] - S.P[q]):
                new += [((p, b, d), (cp, cb, cd)), ((p, d, q), (cp, cd, cq))]
            else:
                new += [((p, b, q), (cp, cb, cq)), ((b, d, q), (cb, cd, cq))]
            segments.append((p, q))
            kill.append(t)
        elif len(cuts) == 1:
            k = cuts[0]
            a, b, d, p = v[k], v[(k + 1) % 3], v[(k + 2) % 3], m[k]
            new += [((a, p, d), (c[k], cm[k], c[(k + 2) % 3])), ((p, b, d), (cm[k], c[(k + 1) % 3], c[(k + 2) % 3]))]
            if f[d] == 0.0 and t in mark:
                segments.append((p, d))
            kill.append(t)
        elif len(zero) == 2:
            segments.append((v[zero[0]], v[zero[1]]))
    dead = set(kill)
    S.tris = [t for i, t in enumerate(S.tris) if i not in dead] + [t for t, _ in new]
    S.corner = [t for i, t in enumerate(S.corner) if i not in dead] + [c for _, c in new]
    seg = {tuple(sorted(s)) for s in segments}
    return seg, dead


def refine(S: Surface, where, longest):
    """Halve the edges of the marked skin that are longer than ``longest`` (m), the longest first, until none is left. Returns the number of new points.

    Every new point lies in the middle of an old edge: the standing surface stays exactly the same, it only gets more places where it can bend."""
    import heapq
    where = list(np.asarray(where, bool)) + [True] * (len(S.P) - len(where))
    users, heap, first = {}, [], len(S.P)
    key = lambda a, b: (a, b) if a < b else (b, a)

    def enter(i):
        t = S.tris[i]
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            e = key(int(a), int(b))
            if e not in users and where[a] and where[b]:
                d = float(np.linalg.norm(S.P[e[0]] - S.P[e[1]]))
                if d > longest:
                    heapq.heappush(heap, (-d, e))
            users.setdefault(e, set()).add(i)
    for i in range(len(S.tris)):
        enter(i)
    while heap:
        _, e = heapq.heappop(heap)
        ts = users.pop(e, ())
        if not ts:
            continue
        m = S.between(e[0], e[1], 0.5)
        where.append(True)
        for i in list(ts):
            t, c = S.tris[i], S.corner[i]
            k = next(k for k in range(3) if key(int(t[k]), int(t[(k + 1) % 3])) == e)
            a, b, d = (t[(k + j) % 3] for j in range(3))
            ca, cb, cd = (c[(k + j) % 3] for j in range(3))
            cm = blend(ca, cb, 0.5)
            for x, y in ((b, d), (d, a)):
                users[key(int(x), int(y))].discard(i)
            S.tris[i], S.corner[i] = (a, m, d), (ca, cm, cd)
            S.tris.append((m, b, d))
            S.corner.append((cm, cb, cd))
            enter(i)
            enter(len(S.tris) - 1)
    return len(S.P) - first


def _share(S, p, a, b):
    d = S.P[b] - S.P[a]
    return float(np.clip((S.P[p] - S.P[a]) @ d / max(d @ d, 1e-18), 0, 1))


def connected(seg, first):
    """All nodes that hang together with node ``first`` through the segments."""
    link = {}
    for a, b in seg:
        link.setdefault(a, []).append(b)
        link.setdefault(b, []).append(a)
    seen, todo = {first}, [first]
    while todo:
        for b in link.get(todo.pop(), []):
            if b not in seen:
                seen.add(b)
                todo.append(b)
    return seen


def chain(seg, start, stop, P):
    """Shortest way along the segments from node ``start`` to node ``stop``."""
    import heapq
    link = {}
    for a, b in seg:
        w = float(np.linalg.norm(P[a] - P[b]))
        link.setdefault(a, []).append((b, w))
        link.setdefault(b, []).append((a, w))
    best, prev, heap = {start: 0.0}, {}, [(0.0, start)]
    while heap:
        d, a = heapq.heappop(heap)
        if a == stop:
            break
        if d > best[a]:
            continue
        for b, w in link.get(a, []):
            if d + w < best.get(b, np.inf):
                best[b], prev[b] = d + w, a
                heapq.heappush(heap, (d + w, b))
    if stop not in best:
        raise ValueError("the crease is not one line from front to back")
    out = [stop]
    while out[-1] != start:
        out.append(prev[out[-1]])
    return out[::-1]


def part_along(S: Surface, line):
    """Open the mesh along the chain ``line`` (its two ends stay closed). Returns {node: its copy on the other side}."""
    T = np.array(S.tris)
    inner = line[1:-1]
    step = {(a, b) for a, b in zip(line[:-1], line[1:])}
    touch = {v: [] for v in inner}
    for t in np.where(np.isin(T, inner).any(1))[0]:
        for v in T[t]:
            if int(v) in touch:
                touch[int(v)].append(int(t))
    right, copy = {}, {}
    for v in inner:
        fan = touch[v]
        group = {t: t for t in fan}

        def root(t):
            while group[t] != t:
                t = group[t]
            return t
        edge = {}
        for t in fan:
            for w in T[t]:
                w = int(w)
                if w != v:
                    edge.setdefault(w, []).append(t)
        for w, ts in edge.items():
            if (v, w) in step or (w, v) in step or len(ts) < 2:
                continue
            group[root(ts[0])] = root(ts[1])
        side = {}
        for t in fan:                                            # a triangle that runs along the line in its direction lies on the left
            q = [int(x) for x in T[t]]
            for a, b in ((q[0], q[1]), (q[1], q[2]), (q[2], q[0])):
                if v in (a, b) and (a, b) in step:
                    side[root(t)] = "L"
                elif v in (a, b) and (b, a) in step:
                    side[root(t)] = "R"
        names = {root(t) for t in fan}
        if len(names) != 2 or set(side.values()) != {"L", "R"}:
            raise ValueError("the surface round the crease is not a simple sheet")
        copy[v] = S.copy_point(v)
        for t in fan:
            if side[root(t)] == "R":
                right.setdefault(t, []).append(v)
    for t, vs in right.items():
        S.tris[t] = tuple(copy[v] if v in vs else v for v in S.tris[t])
    return copy


# ------------------------------------------------------------------------------------------------ the two walls
def _in_polygon(X, poly):
    x, y = X[:, 0][:, None], X[:, 1][:, None]
    a, b = poly, np.roll(poly, -1, 0)
    c = ((a[:, 1] > y) != (b[:, 1] > y)) & (x < (b[:, 0] - a[:, 0]) * (y - a[:, 1]) / np.where(b[:, 1] == a[:, 1], 1e-15, b[:, 1] - a[:, 1]) + a[:, 0])
    return c.sum(1) % 2 == 1


def _edge_distance(X, poly):
    a, b = poly, np.roll(poly, -1, 0)
    d = b - a
    t = np.clip(((X[:, None] - a) * d).sum(2) / np.maximum((d * d).sum(1), 1e-18), 0, 1)
    return np.linalg.norm(X[:, None] - a - t[:, :, None] * d, axis=2).min(1)


def fill(poly, spacing):
    """Even triangulation of a flat outline whose points are kept: (inner points, triangles over [outline, inner points])."""
    from scipy.spatial import Delaunay
    lo, hi = poly.min(0), poly.max(0)
    rows = np.arange(lo[1], hi[1] + spacing, spacing * np.sqrt(3) / 2)
    G = np.vstack([np.column_stack([np.arange(lo[0] + (k % 2) * spacing / 2, hi[0] + spacing, spacing), np.full(len(np.arange(lo[0] + (k % 2) * spacing / 2, hi[0] + spacing, spacing)), y)])
                   for k, y in enumerate(rows)])
    G = G[_in_polygon(G, poly)]
    if len(G):
        G = G[_edge_distance(G, poly) > 0.6 * spacing]
    n = len(poly)
    for _ in range(30):
        X = np.vstack([poly, G])
        T = Delaunay(X).simplices
        T = T[_in_polygon(X[T].mean(1), poly)]
        have = {tuple(sorted(e)) for t in T for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))}
        miss = [i for i in range(n) if tuple(sorted((i, (i + 1) % n))) not in have]
        if not miss:
            break
        drop = np.zeros(len(G), bool)                            # an inner point stands in the way of an outline edge: take it out
        for i in miss:
            m = 0.5 * (poly[i] + poly[(i + 1) % n])
            if len(G):
                drop[np.argmin(np.linalg.norm(G - m, axis=1))] = True
        if not drop.any():
            raise ValueError("the outline of the fold crosses itself")
        G = G[~drop]
    else:
        raise ValueError("the fold could not be meshed")
    a = X[T]
    flip = np.cross(a[:, 1] - a[:, 0], a[:, 2] - a[:, 0]) < 0 if a.shape[2] == 3 else ((a[:, 1, 0] - a[:, 0, 0]) * (a[:, 2, 1] - a[:, 0, 1]) - (a[:, 1, 1] - a[:, 0, 1]) * (a[:, 2, 0] - a[:, 0, 0])) < 0
    T[flip] = T[flip][:, ::-1]
    return G, T


def open_side(S: Surface, crease: Crease, level, stature, options=None, armpit=None, own=None):
    """Open one armpit on the surface ``S`` (changed in place). Returns the record of the fold: rims, walls, roof, middle sheet, sizes.

    ``level``: height at which the cut ends at the latest; ``armpit``: height the roof should reach (``level`` when left out); ``own``: only skin whose points
    are marked here may be cut (bool per point)."""
    o = {**DEFAULTS, **(options or {})}
    P0 = np.array(S.P)
    zf, zb = crease.ends(level)
    phi, _ = crease.side(P0)
    T = np.array(S.tris)
    c = P0[T].mean(1)
    F, B = crease.at(c[:, 2])
    near = np.minimum(np.linalg.norm(c[:, :2] - F, axis=1), np.linalg.norm(c[:, :2] - B, axis=1))
    k, m = o["scale"], o["scale"] * o["band"]
    lo = crease.saddle - 0.02 * m
    region = (c[:, 2] > lo) & (c[:, 2] < max(zf, zb) + 0.02 * m) & (near < 0.014 * m + 0.012 * m * (c[:, 2] < crease.saddle + 0.012 * m))
    if own is not None:
        region &= np.asarray(own, bool)[T].all(1)
    seg, _ = cut(S, np.concatenate([phi, []]), region, o["snap"])
    P = np.array(S.P)
    nodes = np.array(sorted({a for s in seg for a in s}))
    low = nodes[np.argmin(np.abs(P[nodes, 2] - crease.saddle) + 2 * np.linalg.norm(P[nodes, :2] - 0.5 * (crease.F[0] + crease.B[0]), axis=1))]
    nodes = np.array(sorted(connected(seg, int(low))))           # the furrow itself; where the model's own crease stops, the opening stops
    F, B = crease.at(P[nodes, 2])
    df, db = np.linalg.norm(P[nodes, :2] - F, axis=1), np.linalg.norm(P[nodes, :2] - B, axis=1)
    wide = np.linalg.norm(F - B, axis=1) > 0.01 * k
    pick = lambda d, e, z: int(nodes[np.argmin(np.abs(P[nodes, 2] - z) + 1e3 * ((d > e) | ~wide))])
    start, stop = pick(df, db, zf), pick(db, df, zb)
    line = _first_reach(chain(seg, start, stop, P), P, zf, zb)
    start, stop = line[0], line[-1]
    copy = part_along(S, line)
    rimL = line
    rimR = [copy.get(v, v) for v in line]
    # the middle sheet, laid flat: along the mean way from front to back, and up
    D = crease._mean()
    N = np.array([-D[1], D[0]])
    X = np.array([P[v] for v in line])
    flat = np.column_stack([X[:, :2] @ D, X[:, 2]])
    a, b = flat[-1], flat[0]                                     # roof from the back end over to the front end
    n = max(int(np.linalg.norm(a - b) * 1.15 / (o["spacing_mm"] / 1000)), 3)
    u = np.linspace(0, 1, n + 1)[1:-1]
    rise = o["roof_mm"] / 1000 * stature / 1.75
    rise = max(rise, min((level if armpit is None else armpit) - 0.5 * (a[1] + b[1]), 2 * rise))  # the roof reaches the height of the armpit also where the furrows end lower
    roof = a + u[:, None] * (b - a) + np.column_stack([0 * u, rise * (4 * u * (1 - u)) ** o["arch"]])
    outline = np.vstack([flat, roof])
    area = 0.5 * np.sum(outline[:, 0] * np.roll(outline[:, 1], -1) - np.roll(outline[:, 0], -1) * outline[:, 1])
    G, W = fill(outline, o["spacing_mm"] / 1000)
    # sideways the roof arches over the straight line between the two ends, leaning on as the sheet does below them; the outer grooves above the ends lead
    # over the shoulder and have nothing to do with the armpit. Between rim and roof the sheet is as even as a soap film.
    side = np.concatenate([X[:, :2] @ N, X[-1, :2] @ N + u * ((X[0, :2] - X[-1, :2]) @ N) + crease.lean(min(zf, zb)) * (roof[:, 1] - a[1] - u * (b[1] - a[1]))])
    q = np.vstack([outline, G]) if len(G) else outline
    side = _film(side, W, len(q))
    Y = np.column_stack([q[:, :1] * D + side[:, None] * N, q[:, 1]])
    Y[:len(line)] = X
    nrm = mo.vertex_normals(Y, W)                                # towards the arm
    nrm *= np.sign(np.median(np.sum(nrm[:, :2] * crease.side(Y)[1], 1)))
    k0, k1 = len(line), len(line) + len(roof)
    armL = _left_is_arm(S, line, crease)
    gap, rim = o["gap_mm"] / 2000, o["rim_gap_mm"] / 2000
    ids = {}
    roof_id = []
    nearest = [int(np.argmin(np.linalg.norm(X - Y[k], axis=1))) for k in range(k1)]
    for k in range(k0, k1):
        roof_id.append(_new_point(S, Y[k], line[nearest[k]]))
    for side, rimv, sg in (("L", rimL, 1 if armL else -1), ("R", rimR, -1 if armL else 1)):
        q = list(rimv) + roof_id
        for k in range(k1, len(Y)):
            m = int(np.argmin(np.linalg.norm(X - Y[k], axis=1)))
            q.append(_new_point(S, Y[k] + sg * gap * nrm[k], rimv[m]))
        ids[side] = q
    for k in range(1, k0 - 1):
        for side, rimv, sg in (("L", rimL, 1 if armL else -1), ("R", rimR, -1 if armL else 1)):
            S.P[rimv[k]] = S.P[rimv[k]] + sg * rim * nrm[k]
    # walls: the left wall closes the left rim, so it runs along the line against the triangles that are there
    have = {(a, b) for t in S.tris for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))}
    e = (rimL[0], rimL[1])
    along = e in have                                            # the outer triangle uses the edge as start -> next
    first = next(t for t in W if {0, 1} <= set(t.tolist()))
    f = first.tolist()
    fwd = (f[(f.index(0) + 1) % 3] == 1)
    flipL = fwd == along
    walls = {}
    corner_of = _corner_lookup(S)
    for side, rimv in (("L", rimL), ("R", rimR)):
        flip = flipL if side == "L" else not flipL
        walls[side] = []
        for t in W:
            q = t[::-1] if flip else t
            v = tuple(ids[side][int(i)] for i in q)
            m = int(np.argmin(np.linalg.norm(X - Y[t].mean(0), axis=1)))
            uv = corner_of.get(rimv[m]) or corner_of.get(rimL[m]) or corner_of.get(rimR[m])
            S.tris.append(v)
            S.corner.append((uv, uv, uv))
            walls[side].append(v)
    arm, trunk = ("L", "R") if armL else ("R", "L")
    return {"ends_below_joint_mm": [round((crease.gh[2] - P[start, 2]) * 1000, 1), round((crease.gh[2] - P[stop, 2]) * 1000, 1)],
            "parted_below_joint_mm_before": round((crease.gh[2] - crease.saddle) * 1000, 1), "roof_below_joint_mm": round(float((crease.gh[2] - Y[k0:k1, 2].max()) * 1000), 1),
            "rim_mm": round(float(np.linalg.norm(np.diff(X, axis=0), axis=1).sum()) * 1000, 1),
            "wall_cm2": round(float(np.linalg.norm(np.cross(Y[W[:, 1]] - Y[W[:, 0]], Y[W[:, 2]] - Y[W[:, 0]]), axis=1).sum() / 2 * 1e4), 1),
            "arm": ids[arm], "trunk": ids[trunk], "rim": k0, "roof": len(roof), "sheet": Y, "sheet_tris": W, "area_sign": float(np.sign(area))}


def _first_reach(line, P, zf, zb):
    """The furrow from front to back, cut off where it first comes nearest to its end height on the way up from its lowest point (it may pass that height more than once)."""
    z = np.array([P[v][2] for v in line])
    low, ends = int(np.argmin(z)), []
    for way, top in ((-1, zf), (1, zb)):
        k = low
        while 0 <= k + way < len(line) and z[k] < top:
            k += way
        if k != low and z[k] > top and abs(z[k - way] - top) < abs(z[k] - top):
            k -= way
        ends.append(k)
    return line[ends[0]:ends[1] + 1]


def _film(rim, W, n):
    """Values at ``n`` points of a mesh whose first points are given: every other point is the mean of its neighbours."""
    v = np.concatenate([rim, np.zeros(n - len(rim))])
    free = np.arange(len(rim), n)
    if len(free):
        E = np.unique(np.sort(np.vstack([W[:, [0, 1]], W[:, [1, 2]], W[:, [2, 0]]]), axis=1), axis=0)
        A = np.zeros((n, n))
        A[E[:, 0], E[:, 1]] = A[E[:, 1], E[:, 0]] = -1.0
        A[np.arange(n), np.arange(n)] = -A.sum(1)
        v[free] = np.linalg.solve(A[np.ix_(free, free)], -A[np.ix_(free, np.arange(len(rim)))] @ rim)
    return v


def _new_point(S, p, like):
    """A wall point: it takes over the weights of the rim point next to it. It has no shape keys of its own."""
    S.P.append(np.asarray(p, float))
    S.mix.append(("wall", like))
    return len(S.P) - 1


def _left_is_arm(S, line, crease):
    step = {(a, b) for a, b in zip(line[:-1], line[1:])}
    c = [np.mean([S.P[v] for v in t], 0) for t in S.tris if any((a, b) in step for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])))]
    return bool(np.median(crease.side(np.array(c))[0]) > 0)


def _corner_lookup(S):
    out = {}
    for t, c in zip(S.tris, S.corner):
        for v, k in zip(t, c):
            out.setdefault(v, k)
    return out


# ------------------------------------------------------------------------------------------------ package in, package out
def adapt_package(src, dst, sk, thorax, rest, options=None, finer=None, round_fold=None, weights=None, also=None):
    """Write a copy of the model package ``src`` to the new folder ``dst`` whose body has the hidden fold on both sides.

    ``rest`` is the standing surface of the body (static shape keys applied). ``finer``: (bool per point, longest edge in m) of skin that needs a finer mesh, for
    example the hands (:func:`refine`). ``round_fold``: (distance in m, longest edge in m) for the skin round the new folds, which has to bend from
    a closed furrow to an open hollow; the place of the folds is found by a trial opening, then the skin there is refined and opened for good.
    ``weights``: function (package, arrays of the copy) -> record that may give the copy other bone weights (:mod:`wrist_weights`).
    ``also``: one more cutting step (surface, package, body mesh) -> (record, weights function or None), for example :func:`finger_webs.parting`.
    Returns the record that is also stored in the package.
    """
    from .deform import ModelPackage
    src, dst = Path(src), Path(dst)
    if dst.exists() and any(dst.iterdir()):
        raise FileExistsError(f"{dst} is not empty; an adapted package never replaces another one")
    pkg = ModelPackage(src)
    me = pkg.body
    o = {**DEFAULTS, **(options or {})}
    pose = sk.fk({})
    W = lambda n: sk.landmark_world(pose, n)
    stature = float(sk.meta.get("mesh_height_m") or np.ptp(rest[:, 2]))
    centre = np.array([thorax.x0, float(np.mean(thorax.c)), 0.0])

    def open_both(S):
        folds = {}
        for s in ("R", "L"):
            gh, ejc = W(f"GH_{s}"), W(f"EJC_{s}")
            acr = max(W(f"AC_{s}")[2], W(f"AA_{s}")[2])
            level = acr - o["fold_share"] * stature
            c = Crease(np.array(S.P), np.array(S.tris), gh, ejc, centre, sk.forward, o)
            top = c.z[-1]
            r = open_side(S, c, min(level, top - o["end_margin_mm"] / 1000), stature, o, armpit=level)
            r["level_below_joint_mm"] = round((gh[2] - level) * 1000, 1)
            folds[s] = r
        return folds
    S = Surface(rest, me.tris, me.tri_loops)
    more = refine(S, *finer) if finer is not None else 0
    near = 0
    if round_fold is not None:
        trial = Surface(rest, me.tris, me.tri_loops)
        rims = np.vstack([np.array(trial.P)[np.unique(r[k][:r["rim"]])] for r in open_both(trial).values() for k in ("arm", "trunk")])
        near = refine(S, np.ravel(mo.nearest_index(rims).query(np.array(S.P))[0]) < round_fold[0], round_fold[1])
    folds = open_both(S)
    extra, more_weights = also(S, pkg, me) if also is not None else (None, None)
    arrays = _arrays(pkg, me, S)
    meta = json.loads((src / "package.json").read_text())
    rec = next(m for m in meta["meshes"] if m["index"] == me.rec["index"])
    for k in ("vertices", "polygons", "loops"):
        if k in rec:
            rec[k] = {"vertices": len(S.P), "polygons": len(arrays[f"m{me.rec['index']}_poly_start"]), "loops": len(arrays[f"m{me.rec['index']}_loop_v"])}[k]
    small = {s: {k: v for k, v in r.items() if k not in ("arm", "trunk", "sheet", "sheet_tris")} for s, r in folds.items()}
    meta["adapted"] = {"what": "hidden fold between arm and trunk", "status": "DRAFT, experimental copy", "from": str(src.name), "options": o, "sides": small,
                       "original_vertices": me.n, "vertices": len(S.P)}
    if finer is not None:
        meta["adapted"]["finer_mesh"] = {"points_added": more, "longest_edge_mm": round(finer[1] * 1000, 2), "points_marked": int(np.sum(finer[0]))}
    if round_fold is not None:
        meta["adapted"]["finer_mesh_round_the_folds"] = {"points_added": near, "within_mm_of_the_rim": round(round_fold[0] * 1000, 1), "longest_edge_mm": round(round_fold[1] * 1000, 2)}
    fix = _repairs(dict(np.load(src / "repairs.npz")), me, S) if (src / "repairs.npz").exists() else None
    if weights is not None:
        if fix is not None and "w_index" in fix and json.loads(str(fix["meta"]))["mesh"] == me.name:         # repaired weights become the copy's own ones
            from .wrist_weights import merge
            merge(pkg, me, arrays, *(fix.pop(k) for k in ("w_index", "w_bone", "w")))
        meta["adapted"]["bone_weights"] = weights(pkg, me, arrays, np.array(S.P))
    if extra is not None:
        meta["adapted"]["also"] = {**extra, **({"bone_weights": more_weights(pkg, me, arrays, np.array(S.P))} if more_weights else {})}
    dst.mkdir(parents=True, exist_ok=True)
    keep = {k: pkg.arrays[k] for k in pkg.arrays.files}
    keep.update(arrays)
    np.savez_compressed(dst / "package.npz", **keep)
    (dst / "package.json").write_text(json.dumps(meta))
    np.savez_compressed(dst / "fold.npz", **{f"{s}_{k}": np.asarray(r[k]) for s, r in folds.items() for k in ("arm", "trunk", "rim", "roof", "sheet", "sheet_tris")})
    if fix is not None:
        np.savez_compressed(dst / "repairs.npz", **fix)
    return meta["adapted"]


def _repairs(z, me, S):
    """The static repair kept beside the package, carried on to the new points that lie between repaired ones."""
    if json.loads(str(z["meta"]))["mesh"] != me.name:
        return z
    at, own = {int(i): k for k, i in enumerate(z["index"])}, set(int(i) for i in z.get("w_index", ()))
    index, delta, wi, wb, wv = [], [], [], [], []
    for i in range(me.n, len(S.P)):
        q = S.mix[i]
        if q and q[0] == "wall":
            continue
        d = sum((w * z["delta"][at[k]] for k, w in q if k in at), np.zeros(3))
        if np.abs(d).max() > 1e-9:
            index.append(i)
            delta.append(d)
        if own and any(k in own for k, _ in q):
            r = {}
            for k, w in q:
                for b, v in zip(me.w_bone[k], me.w[k]):
                    if v > 0:
                        r[int(b)] = r.get(int(b), 0.0) + w * float(v)
            n = z["w"].shape[1]
            top = sorted(r.items(), key=lambda x: -x[1])[:n]
            s = sum(v for _, v in top)
            wi.append(i)
            wb.append([b for b, _ in top] + [0] * (n - len(top)))
            wv.append([v / s for _, v in top] + [0.0] * (n - len(top)))
    if index:
        z["index"], z["delta"] = np.concatenate([z["index"], np.array(index, z["index"].dtype)]), np.vstack([z["delta"], np.array(delta)])
    if wi:
        z["w_index"], z["w_bone"], z["w"] = np.concatenate([z["w_index"], np.array(wi, z["w_index"].dtype)]), np.vstack([z["w_bone"], np.array(wb, z["w_bone"].dtype)]), np.vstack([z["w"], np.array(wv)])
    return z


def _arrays(pkg, me, S):
    """The body's arrays after the cut: old polygons that were not touched stay polygons, the others become triangles."""
    p = f"m{me.rec['index']}_"
    n = len(S.P)
    old = me.n
    gone = set()
    before = {tuple(t): i for i, t in enumerate(map(tuple, me.tris.tolist()))}
    alive = np.zeros(len(me.tris), bool)
    fresh = []
    for t, c in zip(S.tris, S.corner):
        i = before.get(t)
        if i is not None:
            alive[i] = True
        else:
            fresh.append((t, c))
    whole = np.ones(len(me.poly_start), bool)                    # a polygon survives when all of its triangles did
    np.logical_and.at(whole, me.tri_poly, alive)
    loose = np.where(alive & ~whole[me.tri_poly])[0]
    lv, uv, cn, start, total, smooth, mat = [], [], [], [], [], [], []
    has_uv, has_cn = me.uv is not None, me.corner_normals is not None
    pos = 0
    sel = np.where(whole)[0]
    idx = np.concatenate([np.arange(a, a + k) for a, k in zip(me.poly_start[sel], me.poly_total[sel])]) if len(sel) else np.zeros(0, int)
    lv.append(me.loop_v[idx])
    if has_uv:
        uv.append(me.uv[idx])
    if has_cn:
        cn.append(me.corner_normals[idx])
    total.append(me.poly_total[sel])
    smooth.append(me.poly_smooth[sel])
    mat.append(me.poly_mat[sel])
    pos = len(idx)
    P = np.array(S.P)
    tri = [(tuple(me.tris[i]), tuple(((int(k), 1.0),) for k in me.tri_loops[i])) for i in loose] + fresh
    V = np.array([t for t, _ in tri], int).reshape(-1, 3)
    N = mo.vertex_normals(P, np.array(S.tris))
    poly_of = np.searchsorted(me.poly_start, np.arange(len(me.loop_v)), side="right") - 1 if np.all(np.diff(me.poly_start) > 0) else None
    lv.append(V.ravel())
    if has_uv:
        uv.append(np.array([sum(w * me.uv[k] for k, w in c) for _, cs in tri for c in cs]).reshape(-1, me.uv.shape[1]))
    if has_cn:
        cn.append(N[V.ravel()])
    total.append(np.full(len(V), 3))
    m = [int(me.poly_mat[poly_of[cs[0][0][0]]]) if poly_of is not None else 0 for _, cs in tri]
    smooth.append(np.ones(len(V), bool))
    mat.append(np.array(m, int))
    total = np.concatenate(total).astype(np.int32)
    out = {p + "loop_v": np.concatenate(lv).astype(np.int32), p + "poly_total": total, p + "poly_start": np.concatenate([[0], np.cumsum(total)[:-1]]).astype(np.int32),
           p + "poly_smooth": np.concatenate(smooth).astype(bool), p + "poly_mat": np.concatenate(mat).astype(np.int16)}
    if has_uv:
        out[p + "uv"] = np.concatenate(uv).astype(me.uv.dtype)
    if has_cn:
        out[p + "corner_normals"] = np.concatenate(cn).astype(me.corner_normals.dtype)
    # points: old ones untouched, cut points mixed, wall points placed; keys and groups follow the mix
    mixes = []
    for i in range(old, n):
        q = S.mix[i]
        while q and q[0] == "wall":
            q = S.mix[q[1]]
        mixes.append(q)
    wall = np.array([S.mix[i][0] == "wall" for i in range(old, n)], bool)
    co = np.vstack([me.co, np.zeros((n - old, 3))])
    static = P[:old] - me.co
    for i, q in enumerate(mixes, start=old):
        co[i] = P[i] if wall[i - old] else P[i] - sum(w * static[k] for k, w in q)
    moved = np.where(np.linalg.norm(P[:old] - (me.co + static), axis=1) > 0)[0]
    gone.update(moved.tolist())
    out[p + "co"] = co
    g0, gg, gv = me._raw
    rows = [dict(zip(gg[a:b].tolist(), gv[a:b].tolist())) for a, b in ((g0[i], g0[i + 1]) for i in sorted({k for q in mixes for k, _ in q}))]
    row = dict(zip(sorted({k for q in mixes for k, _ in q}), rows))
    st, G, Vv = [int(g0[-1])], [], []
    for q in mixes:
        d = {}
        for k, w in q:
            for g, v in row[k].items():
                d[g] = d.get(g, 0.0) + w * v
        d = {g: v for g, v in d.items() if v > 1e-6}
        G += list(d)
        Vv += list(d.values())
        st.append(st[-1] + len(d))
    out[p + "w_start"] = np.concatenate([g0, st[1:]]).astype(np.int32)
    out[p + "w_group"] = np.concatenate([gg, np.array(G, int)]).astype(np.int16)
    out[p + "w_val"] = np.concatenate([gv, np.array(Vv, float)])
    for j, b in enumerate(me.rec["shape_keys"]["blocks"] if me.rec.get("shape_keys") else []):
        if j == 0:
            continue
        i0, d0 = pkg.arrays[f"{p}k{j}_i"], np.asarray(pkg.arrays[f"{p}k{j}_d"], float)
        at = {int(a): k for k, a in enumerate(i0)}
        add_i, add_d = [], []
        for i, q in enumerate(mixes, start=old):
            if wall[i - old]:
                continue
            d = sum((w * d0[at[k]] for k, w in q if k in at), np.zeros(3))
            if np.abs(d).max() > 1e-9:
                add_i.append(i)
                add_d.append(d)
        if add_i:
            out[f"{p}k{j}_i"] = np.concatenate([i0, np.array(add_i, int)]).astype(np.int32)
            out[f"{p}k{j}_d"] = np.vstack([d0, np.array(add_d)])
    return out


def load_fold(path):
    """The fold data of an adapted package, {side: {arm, trunk, rim, roof, sheet, sheet_tris}}, or None."""
    f = Path(path) / "fold.npz"
    if not f.exists():
        return None
    z = np.load(f)
    return {s: {k: z[f"{s}_{k}"] for k in ("arm", "trunk", "rim", "roof", "sheet", "sheet_tris")} for s in ("R", "L")}


def check_copy(rest, tris, rest2, tris2, crossings=True):
    """What the adapted surface did to the standing body, in numbers: moved points, open seams, wrong windings, volume, new crossings."""
    n = len(rest)
    d = np.linalg.norm(rest2[:n] - rest, axis=1) * 1000
    half = np.vstack([tris2[:, [0, 1]], tris2[:, [1, 2]], tris2[:, [2, 0]]])
    seams = lambda T: np.unique(np.sort(np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1), axis=0, return_counts=True)[1]
    a, b = seams(tris), seams(tris2)
    v = lambda P, T: float(np.einsum("ij,ij->", P[T[:, 0]], np.cross(P[T[:, 1]], P[T[:, 2]])) / 6 * 1000)
    out = {"original_points": n, "points": len(rest2), "new_triangles": int((tris2 >= n).any(1).sum()), "largest_move_of_an_original_point_mm": round(float(d.max()), 4),
           "open_edges": [int((a == 1).sum()), int((b == 1).sum())], "edges_with_more_than_two_sides": [int((a > 2).sum()), int((b > 2).sum())],
           "wrong_windings": int((np.unique(half, axis=0, return_counts=True)[1] > 1).sum()), "volume_litres": [round(v(rest, tris), 4), round(v(rest2, tris2), 4)]}
    if crossings:
        old, new = mo.intersecting_triangles(rest, tris)[0], mo.intersecting_triangles(rest2, tris2)[0]
        fresh = (tris2 >= n).any(1)
        out["self_crossings"] = [len(old), len(new)]
        out["self_crossings_with_new_triangles"] = int(fresh[np.asarray(new, int)].any(1).sum()) if len(new) else 0
    return out
