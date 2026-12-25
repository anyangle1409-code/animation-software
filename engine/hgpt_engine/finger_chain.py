"""Where the joints of the fingers lie: found from the hand's own skin and the proportions of real finger bones.

A rig may place its finger bones anywhere; it only has to look right in the pose it was made for. A finger that is bent about a point outside
itself swings through the handle or stops short of it, whatever the solver does. Here the centre line of each finger is measured in cross-sections
of the skin, the knuckle is placed behind the skin fold between the fingers, and the two joints of the finger follow from the lengths of its bones.

No bone of the rig is moved. The engine turns the bones about these points instead of about the bones' own heads, which a pose can express
as a turn and a shift.

Sources (excerpts only, see data/evidence_v2.json): knuckle joints lie 1 to 2 cm behind the skin fold between the fingers, the thumb's knuckle at the
level of the first web; bone lengths of the middle finger 44.6 : 26.3 : 17.4 mm. The same shares are used for all four fingers (assumption, the
other fingers differ by 2 to 3 mm at most), and 4 mm of soft tissue are added at the tip (assumption).
"""
from __future__ import annotations

import numpy as np

from .hidden_fold import section_loops

FINGERS = ("index", "middle", "ring", "pinky")
BONES, PULP = (44.63, 26.33, 17.40), 4.0
SHARE = {3: (BONES[2] + PULP) / (sum(BONES) + PULP), 2: (BONES[1] + BONES[2] + PULP) / (sum(BONES) + PULP)}       # joint to fingertip over knuckle to fingertip
FOLD_M = (0.010, 0.020)                    # how far the knuckle lies behind the skin fold beside it
THUMB_BASE = (0.074, 0.110, -0.047)        # where the thumb's base joint lies from the wrist joint, in lengths of the hand (fingers, thumb side, back): an anatomical estimate
THUMB_BONE = 0.74                          # length of the thumb's first bone over knuckle to tip: 39 to 41 mm against 28 to 31 mm for the second bone, 20.5 to 21.7 (assumed) for the third, 4 of pulp


def thumb_base(knuckle, tip_length, hand_length):
    """The thumb's base joint: from its knuckle towards the thumb side of the wrist, one bone length away."""
    v = hand_length * np.array(THUMB_BASE) - knuckle
    return knuckle + v / np.linalg.norm(v) * THUMB_BONE * tip_length


def _area(q):
    x, y = q.T
    return 0.5 * np.sum(x * np.roll(y, -1) - y * np.roll(x, -1))


def _centroid(q):
    x, y = q.T
    c = x * np.roll(y, -1) - y * np.roll(x, -1)
    return np.array([((x + np.roll(x, -1)) * c).sum(), ((y + np.roll(y, -1)) * c).sum()]) / (3 * c.sum())


def _holds(q, p):
    x, y = q.T
    X, Y = np.roll(x, -1), np.roll(y, -1)
    c = (y > p[1]) != (Y > p[1])
    return (p[0] < (X - x) * (p[1] - y) / np.where(Y == y, 1e-12, Y - y) + x)[c].sum() % 2 == 1


class Outline:
    """One digit measured in cross-sections from its tip to the point where it joins the hand. ``s`` is the distance from the tip along the digit."""

    def __init__(self, Q, T, own, back_to_tip):
        """``Q``: skin in the hand frame, ``own``: vertices of the outer two segments, ``back_to_tip``: rough direction."""
        X = Q[own]
        mid = X.mean(0)
        ax = np.linalg.svd(X - mid, full_matrices=False)[2][0]
        ax = ax * np.sign(ax @ back_to_tip)
        for it in range(4):
            top = float(((X - mid) @ ax).max())
            o = mid + top * ax                                   # on the centre line, level with the tip
            n = np.cross([0, 0, 1.0], ax)
            n /= np.linalg.norm(n)
            b = np.cross(ax, n)
            L = (Q - o) @ np.stack([n, b, ax]).T
            near = (np.linalg.norm(L[:, :2], axis=1) < 0.035) & (L[:, 2] > -0.13)
            rows, c = [], np.zeros(2)
            t = T[near[T].any(1)]
            for s in np.arange(0.003, 0.12, 0.002):
                loops = [q for q in section_loops(L, t, -s) if len(q) > 4]
                if not loops:
                    if rows:
                        break
                    continue
                mine = [q for q in loops if _holds(q, c)] or [min(loops, key=lambda q: np.linalg.norm(q.mean(0) - c))]
                q = max(mine, key=lambda q: abs(_area(q)))
                w, d = np.ptp(q[:, 0]), np.ptp(q[:, 1])
                if len(rows) > 5 and s > 0.03 and w > 1.35 * np.median([r[3] for r in rows[-8:]]):
                    break
                c = _centroid(q)
                rows.append((s, *c, w, d))
            R = np.array(rows)
            k = R[:, 0] > 0.008
            if k.sum() < 4:
                raise ValueError("the digit's outline cannot be followed")
            A = np.polyfit(R[k, 0], R[k, 1:3], 1)
            line = lambda s: o + (A[0, 0] * s + A[1, 0]) * n + (A[0, 1] * s + A[1, 1]) * b - s * ax
            if it < 3:
                p, q = line(0.01), line(R[-1, 0])
                ax, mid = (p - q) / np.linalg.norm(p - q), line(0.5 * R[-1, 0])
        self.tip, self.axis, self.n, self.b, self.rows, self.free, self._fit = o, ax, n, b, R, float(R[-1, 0]), A
        self.width, self.depth = float(np.median(R[:, 3])), float(np.median(R[:, 4]))

    def level(self, p):
        """Distance from the tip of the point on the centre line nearest to ``p``."""
        return float((self.tip - p) @ self.axis)

    def at(self, s):
        """Point of the centre line: the measured middle of the cross-section, evened out, and the line's own continuation inside the hand."""
        A = self._fit
        fit = np.array([A[0, 0] * s + A[1, 0], A[0, 1] * s + A[1, 1]])
        if s < self.free - 0.002:
            w = np.exp(-0.5 * ((self.rows[:, 0] - s) / 0.004) ** 2)
            fit = (w[:, None] * self.rows[:, 1:3]).sum(0) / w.sum()
        return self.tip + fit[0] * self.n + fit[1] * self.b - s * self.axis


def _same_piece(Q, T, x, p, q):
    L = Q[:, [1, 2, 0]]
    t = T[(np.abs(Q[:, 0] - x) < 0.03)[T].any(1)]
    loops = [l for l in section_loops(L, t, x) if len(l) > 4]
    return any(_holds(l, p) and _holds(l, q) for l in loops)


def folds(Q, T, lines):
    """Distance of the skin fold from the tips of the two fingers beside it: {(finger, neighbour): (from the one, from the other)} in metres."""
    out = {}
    for a, b in zip(FINGERS[:-1], FINGERS[1:]):
        A, B = lines[a], lines[b]
        s = lambda f, x: (f.tip[0] - x) / f.axis[0]
        x = min(A.tip[0], B.tip[0]) - 0.03
        while x > 0.02 and not _same_piece(Q, T, x, A.at(s(A, x))[1:], B.at(s(B, x))[1:]):
            x -= 0.001
        out[a, b] = (s(A, x), s(B, x))
    return out


def find(Q, T, dom, names, rig):
    """Joint centres in the hand frame. ``dom``: strongest segment per vertex (0 = hand, k + 1 = ``names[k]``), ``rig``: the rig's own joints by name.

    Returns ({name: point}, {digit: Outline}, record without coordinates)."""
    lines, heads, rec = {}, {}, {}
    for d in FINGERS + ("thumb",):
        own = np.where(np.isin(dom, [names.index(f"{d}_{j}") + 1 for j in (2, 3)]))[0]
        lines[d] = Outline(Q, T, own, rig[f"{d}_3"] - rig[f"{d}_1"])
    F = folds(Q, T, lines)
    for d in FINGERS:
        f = lines[d]
        fold = float(np.mean([v[k.index(d)] for k, v in F.items() if d in k]))
        own = f.level(rig[f"{d}_1"])
        total = float(np.clip(own, fold + FOLD_M[0], fold + FOLD_M[1]))
        for j, s in ((1, total), (2, SHARE[2] * total), (3, SHARE[3] * total)):
            heads[f"{d}_{j}"] = f.at(s)
        rec[d] = {"fold_to_tip_mm": round(fold * 1000, 1), "knuckle_to_tip_mm": round(total * 1000, 1), "rig_knuckle_to_tip_mm": round(own * 1000, 1)}
    f = lines["thumb"]
    for j in (2, 3):                                             # the thumb's own levels are kept, the points are brought to its middle
        s = f.level(rig[f"thumb_{j}"])
        heads[f"thumb_{j}"] = f.at(min(s, f.free)) - max(s - f.free, 0) * f.axis
    heads["thumb_1"] = thumb_base(heads["thumb_2"], f.level(heads["thumb_2"]), float(np.linalg.norm(lines["middle"].tip)))
    rec["thumb"] = {"web_to_tip_mm": round(f.free * 1000, 1), "knuckle_to_tip_mm": round(f.level(rig["thumb_2"]) * 1000, 1)}
    for d in FINGERS + ("thumb",):
        rec[d]["width_mm"], rec[d]["depth_mm"] = round(lines[d].width * 1000, 1), round(lines[d].depth * 1000, 1)
        off = [rig[f"{d}_{j}"] - heads[f"{d}_{j}"] for j in (1, 2, 3)]
        rec[d]["rig_joints_off_mm"] = [round(float(np.linalg.norm(o)) * 1000, 1) for o in off]
        rec[d]["of_that_across_the_finger_mm"] = [round(float(np.linalg.norm(o - (o @ lines[d].axis) * lines[d].axis)) * 1000, 1) for o in off]
    return heads, lines, rec


def weights(P, W, heads, lines, names, soft=0.4):
    """Shares of the digit segments per vertex for the joints in ``heads``: how much of a vertex belongs to a digit comes from the model, which segment from
    where it lies. ``W``: (vertices, 1 + segments), hand first. ``soft``: half width of the hand-over at a joint, as a share of the finger's depth."""
    out = np.zeros_like(W)
    col = {n: i + 1 for i, n in enumerate(names)}
    step = lambda x: np.clip(x, 0, 1) ** 2 * (3 - 2 * np.clip(x, 0, 1))
    digits = list(lines)
    share = np.stack([W[:, [col[f"{d}_{j}"] for j in (1, 2, 3)]].sum(1) for d in digits], 1)
    # skin of the hand that lies in front of a corrected knuckle belongs to that finger as well
    for k, d in enumerate(digits):
        f = lines[d]
        if d == "thumb":
            continue
        s = (f.tip - P) @ f.axis
        off = P - f.tip + s[:, None] * f.axis
        off = off - np.outer(np.full(len(P), 1.0), f.at(f.level(heads[f"{d}_1"])) - f.tip + f.level(heads[f"{d}_1"]) * f.axis)
        r = f.width * soft
        inside = step((f.level(heads[f"{d}_1"]) + r - s) / (2 * r))
        near = step((0.5 * f.width + 0.004 - np.abs(off @ f.n)) / 0.004)
        room = W[:, 0]
        share[:, k] = share[:, k] * inside + room * inside * near
    total = share.sum(1)
    share /= np.maximum(total, 1.0)[:, None]
    for k, d in enumerate(digits):
        f = lines[d]
        s = (f.tip - P) @ f.axis
        r = f.depth * soft
        a, b = (step((s - f.level(heads[f"{d}_{j}"]) + r) / (2 * r)) for j in (2, 3))
        out[:, col[f"{d}_1"]] = share[:, k] * a
        out[:, col[f"{d}_2"]] = share[:, k] * (1 - a) * b
        out[:, col[f"{d}_3"]] = share[:, k] * (1 - a) * (1 - b)
    out[:, 0] = np.maximum(W.sum(1) - out.sum(1), 0)
    return out
