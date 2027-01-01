"""The armpit: folds, walls and hollow, measured in cross-sections that follow the arm.

Nothing here changes a surface. The module answers whether the armpit still looks like one when the arm is raised:
a soft hollow between two fleshy folds, chest muscle in front and broad back muscle behind, that runs from the ribs
to the arm without webs, sharp pinches, hooks, skin bridges, ridges or breaks.

All cuts are laid out from joints and landmarks (the shoulder centre, the trunk line and the arm), so the same rules
serve every model and every exercise with a raised arm.

The limits are provisional: they describe shape, and no published norm for them was available. Two yardsticks were changed
after the first trials, with readings of both versions in view: the web is compared with the standing arm (a badly deformed
arm swells and would hide its own web), and a break in a fold is judged by steepness (the first rule, a step in
millimetres, jumped from cut to cut). Two measuring rules were corrected for the same reason: how far from the joint a fold
may end (the hollow popped in and out of the reading while the skin moved smoothly) and the thickness of a fold (the median
behind its crest; the minimum took a single small crease for a thin sheet). No limit was moved to let a version pass, and
failures are reported as they are.

A third rule was corrected with v12, the first body with clearly defined muscles: with the arm at 70 to 110 degrees the line of a fold's edge (``arch_*``) ran on
from the armpit into the groove between the triceps and the back of the shoulder muscle and took its two banks for the folds. The armpit lies between trunk
and arm, so the line now follows only hollows whose bottom or one of whose two crests lies on skin of the trunk or of the armpit itself (:class:`BesideTrunk`); a
groove has all three on the arm or the shoulder. The two groups are clearly apart: at most 6 mm against at least 8 mm from that skin in v12, at most 4 against
at least 30 in v11. All other rows still count every hollow, and the numbers of v11 stay the same.

``break_*`` has a flaw that was found with v0.4: the cuts are parallel to the line between trunk and arm, so that even two straight walls drop by 90
degrees minus half the angle between them from cut to cut (55 degrees for an arm raised by 70), and a fold that is perfectly round can fail. The rows
are kept with their old limits, so that all versions stay comparable. ``arch_*`` measures what was meant: how sharply the edge of a fold itself bends.

``arch_*`` was corrected once more with the first slim woman, whose back fold is soft and flat. A crest is where a straight edge laid across the hollow touches the skin. On a
round fold that is a point, on a flat one a stretch of 1 to 3 cm, and the cut took one end of it or the other by chance: the line jumped to and fro by up to 2 cm from one cut to
the next while the skin itself ran on evenly (readings up to 157 degrees on a fold without any corner). What is followed now is the height of the straight edge itself, at the
place of the crest (:func:`sharpest_turn`): it does not depend on where along the flat the edge touches, and a real corner lifts or lowers it just the same. v12 of the man reads
as before (68.2 and 68.5 against 68.3 and 70.2 degrees). Two other ideas were dropped after trials: to take from each stretch the point with which the line bends least
softened real corners, and the middle of the stretch still jumped where the edge lies on two places of a slightly wavy wall. The limits are the same.

``arch_back`` in turn says nothing while the arm is only just raised far enough: the back fold has no crest of its own yet, and a hard square corner between trunk
and arm went unseen (v08b). ``corner_back`` looks at that place from behind instead, with the limit of ``arch_*``.
"""
from __future__ import annotations

import hashlib

import numpy as np

from . import meshops as mo
from .checks import CheckList
from .mesh_checks import SQUEEZE, STRETCH
from .coverage import FULL, Coverage, frame_list
from .parallel import Workers

OFFSETS = np.round(np.arange(-0.24, 0.241, 0.04), 3)             # cuts from the trunk (-) to the arm (+), in upper-arm lengths
HOLLOW_SPAN = (-0.17, 0.09)                                      # the hollow itself is looked for in this part
RAISED_DEG = 60.0                                                # below this the walls rest on each other and are not judged
ARCH_LEG = 0.05                                                  # the pieces of a fold's edge compared for its sharpest turn: 1.5 cm on a man
BEHIND = (-0.06, -0.12, -0.18)                                   # cuts seen from behind: how far behind the joint (upper-arm lengths): 2, 4 and 5 cm on a man
REACH = 0.6                                                      # both folds must end this near to the joint (upper-arm lengths); they were found up to 0.54, a breast from 0.75 on
BESIDE = 0.02                                                    # a crest or bottom this near to skin of the trunk or the armpit lies on it (6 mm on a man)

# name: (warn, fail, True if more is worse)
LIMITS = {
    "web": (1.7, 2.2, True),               # shoulder centre to armpit skin, in radii of the standing arm: a web pulls the skin away from the joint
    "fold_mm": (12.0, 6.0, False),         # thickness of a fold just behind its crest: folds are muscle, not a sheet of skin
    "hollow_mm": (8.0, 3.0, False),        # depth of the hollow between the two folds
    "pinch_deg": (75.0, 45.0, False),      # opening angle of the sharpest inward corner, legs of 6 mm
    "hook_mm": (5.0, 12.0, True),          # how far the outline runs backwards under itself
    "gap_mm": (2.0, 0.5, False),           # air between two walls that face each other
    "ridge_mm": (20.0, 60.0, True),        # length of sharp outward edges the standing model does not have
    "crease_mm": (40.0, 120.0, True),      # the same for sharp inward edges
    "break_deg": (50.0, 65.0, True),       # steepness with which the crest of a fold drops from one cut to the next
    "arch_deg": (60.0, 85.0, True),        # turn of a fold's edge between two neighbouring 1.5 cm: radius 14 and 10 mm. A fold as thick as "fold_mm" asks for cannot bend more tightly
    "cover": (1.8, 2.6, True),             # soft tissue over a muscle's attachment, relative to standing (either way)
    "jump": (0.25, 0.5, True),             # sudden change of the hollow's volume between neighbouring moments
}
PLAIN = {
    "web": ("Armpit skin stretched like a web", "the skin spans from arm to trunk like a web instead of following the joint", "x arm radius"),
    "fold_front": ("Front armpit fold is fleshy", "the front fold is a thin sheet of skin instead of chest muscle", "mm thick"),
    "fold_back": ("Back armpit fold is fleshy", "the back fold is a thin sheet of skin instead of back muscle", "mm thick"),
    "hollow": ("Armpit hollow is open", "the hollow between the two folds has filled in or collapsed", "mm deep"),
    "pinch": ("No sharp pinch in the armpit", "the skin is pinched into a sharp V", "degrees open"),
    "hook": ("No hook in the armpit outline", "the outline curls back under itself like a hook", "mm"),
    "gap": ("Armpit walls keep apart", "two walls of the raised armpit touch or are bridged by skin", "mm of air"),
    "ridge": ("No artificial ridges round the armpit", "sharp ridges appear that the standing model does not have", "mm of ridge"),
    "crease": ("No artificial creases round the armpit", "sharp creases appear that the standing model does not have", "mm of crease"),
    "break_front": ("Front fold runs without a break", "the front fold breaks off instead of running on from chest to arm", "degrees steep"),
    "break_back": ("Back fold runs without a break", "the back fold breaks off instead of running on from back to arm", "degrees steep"),
    "arch_front": ("Edge of the front fold is an arch", "the edge of the front fold has a sharp corner instead of arching from chest to arm", "degrees within 3 cm"),
    "arch_back": ("Edge of the back fold is an arch", "the edge of the back fold has a sharp corner instead of arching from back to arm", "degrees within 3 cm"),
    "corner_back": ("Trunk runs into the arm in a round bend, seen from behind", "trunk and arm meet in a hard corner behind the armpit", "degrees within 3 cm"),
    "cover": ("Flesh over the muscle attachments", "the skin has moved too far from, or too close to, the bone where the muscle attaches", "x standing"),
    "jump": ("The hollow opens steadily", "the hollow pops from one moment to the next", "x change"),
}


def armpit_frame(sk, pose, side):
    """Origin at the shoulder centre; ``f`` forward, ``b`` from the joint into the armpit (half-way between trunk and arm), ``q`` from trunk to arm."""
    W = lambda n: sk.landmark_world(pose, n)
    g, e = W(f"GH_{side}"), W(f"EJC_{side}")
    d = 0.5 * (W("PX") + W("T8")) - 0.5 * (W("IJ") + W("C7"))
    L = float(np.linalg.norm(e - g))
    d, a = d / np.linalg.norm(d), (e - g) / L
    f = np.asarray(sk.forward, float)
    f = f - (f @ d) * d
    f /= np.linalg.norm(f)
    out = sk.anatomical_right if side == "R" else -np.asarray(sk.anatomical_right)
    m = np.asarray(out, float) - (out @ d) * d - (out @ f) * f
    m /= np.linalg.norm(m)
    phi = float(np.arctan2(a @ m, a @ d))
    b, q = np.cos(phi / 2) * d + np.sin(phi / 2) * m, np.cos(phi / 2) * m - np.sin(phi / 2) * d
    return {"g": g, "f": f, "b": b, "q": q, "arm": a, "length": L, "raised_deg": float(np.degrees(phi))}


# ------------------------------------------------------------------------ one outline
def even_outline(xy, step=0.001):
    """Closed outline as equally spaced points, counter-clockwise."""
    xy = np.asarray(xy, float)
    if mo.polygon_area(xy) < 0:
        xy = xy[::-1]
    c = np.vstack([xy, xy[:1]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
    t = np.linspace(0, s[-1], max(int(round(s[-1] / step)), 8), endpoint=False)
    return np.column_stack([np.interp(t, s, c[:, k]) for k in (0, 1)])


def hull_indices(P):
    """Corners of the convex hull in the order of a counter-clockwise outline."""
    o = np.lexsort((P[:, 1], P[:, 0]))

    def half(seq):
        h = []
        for i in seq:
            while len(h) > 1:
                a, b = P[h[-2]], P[h[-1]]
                if (b[0] - a[0]) * (P[i, 1] - a[1]) - (b[1] - a[1]) * (P[i, 0] - a[0]) <= 1e-15:
                    h.pop()
                else:
                    break
            h.append(int(i))
        return h
    return sorted(set(half(o)[:-1] + half(o[::-1])[:-1]))


def hollow(xy, reach=0.13, step=0.001, min_width=0.012, crests=False, accept=None):
    """The hollow of one outline. ``xy``: closed outline, first coordinate forward, second into the armpit, joint at the origin. ``crests``: only the ends of the folds.
    ``accept``: which hollows may count, asked with (bottom, front crest, back crest); the deepest of them is taken.

    A hollow is what lies under a straight edge laid across the two folds; everything must lie within ``reach`` of the joint, so that a
    breast or the other arm is not taken for a fold. Returns None if the outline is rounded outwards everywhere.
    """
    P = even_outline(xy, step)
    n, far, best = len(P), np.linalg.norm(P, axis=1), None
    for r in reach * np.array([1.0, 0.85, 0.7, 0.55]):           # a far bulge must not hide the armpit behind it
        near = np.where(far < r)[0]
        H = near[hull_indices(P[near])] if len(near) > 10 else []
        for k, i in enumerate(H):
            j = H[(k + 1) % len(H)]
            m = (j - i) % n
            c = P[j] - P[i]
            w = float(np.linalg.norm(c))
            if m < 4 or w < 1e-9 or max(far[i], far[j]) > r - 0.003:       # a fold ends inside the reach, it is not cut off by it
                continue
            out = np.array([c[1], -c[0]]) / w
            if out[1] < 0.25:                                    # the edge must look into the armpit, not forward or backward
                continue
            arc = P[(i + np.arange(m + 1)) % n]
            dep = -((arc - P[i]) @ out)
            z = int(dep.argmax())
            if w < min_width and dep[z] < min_width:             # a small dent; a deep slit counts although its mouth is narrow
                continue
            if far[(i + np.arange(m + 1)) % n].max() < 1.2 * reach and (best is None or dep[z] > best["depth"]) and (accept is None or accept(arc[z], arc[0], arc[-1])):
                best = {"depth": float(dep[z]), "width": w, "arc": arc, "deepest": z, "chord": c / w, "out": out, "start": int(i), "count": int(m)}
    if best is None:
        return None
    arc, z = best["arc"], best["deepest"]
    if crests:
        return {"depth": best["depth"], "crest_front": arc[0], "crest_back": arc[-1]}
    s = (arc - arc[0]) @ best["chord"]
    back = np.maximum.accumulate(s) - s
    best["hook"], best["hook_at"] = float(back.max()), arc[int(back.argmax())]
    t = np.roll(P, -1, 0) - np.roll(P, 1, 0)
    N = np.column_stack([t[:, 1], -t[:, 0]]) / np.maximum(np.linalg.norm(t, axis=1), 1e-12)[:, None]
    na = N[(best["start"] + np.arange(best["count"] + 1)) % n]
    # sharpest inward corner
    r = max(int(round(0.006 / step)), 2)
    best["pinch"], best["pinch_at"] = 180.0, arc[z]
    if len(arc) > 2 * r + 1:
        p, u, v = arc[r:-r], arc[:-2 * r] - arc[r:-r], arc[2 * r:] - arc[r:-r]
        ang = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", u, v) / np.maximum(np.linalg.norm(u, axis=1) * np.linalg.norm(v, axis=1), 1e-12), -1, 1)))
        inward = np.einsum("ij,ij->i", u + v, na[r:-r]) > 0      # the legs lie on the air side
        if inward.any():
            q = np.where(inward, ang, 180.0)
            best["pinch"], best["pinch_at"] = float(q.min()), p[int(q.argmin())]
    # air between walls that face each other
    best["gap"], best["gap_at"] = np.inf, None
    k = np.arange(0, len(arc), 2)
    A, M = arc[k], na[k]
    D = A[None] - A[:, None]
    L = np.linalg.norm(D, axis=2)
    ok = (np.abs(k[None] - k[:, None]) * step > 0.025) & (np.einsum("ijk,ik->ij", D, M) > 0.5 * L) & (np.einsum("ijk,jk->ij", -D, M) > 0.5 * L)
    if ok.any():
        q = np.where(ok, L, np.inf)
        i, j = np.unravel_index(q.argmin(), q.shape)
        best["gap"], best["gap_at"] = float(q[i, j]), 0.5 * (A[i] + A[j])
    # thickness of the two folds just behind their crests (the outline runs from the front fold to the back fold, because the edge looks into the armpit)
    far = min(int(0.020 / step), best["count"] // 2)
    for name, e, d in (("front", best["start"], 1), ("back", best["start"] + best["count"], -1)):
        i = (e + d * np.arange(int(0.008 / step), far + 1, 2)) % n
        best[f"fold_{name}"] = float(np.nanmedian([_through(P, P[k] - 1e-5 * N[k], -N[k]) for k in i])) if len(i) else np.nan      # a sheet is thin all along, a crease only in one spot
    best["crest_front"], best["crest_back"] = arc[0], arc[-1]
    c = [arc[max(z - 8, 0)], arc[z], arc[min(z + 8, len(arc) - 1)]]   # how round the bottom is (legs of 8 mm)
    a = abs((c[1] - c[0])[0] * (c[2] - c[0])[1] - (c[1] - c[0])[1] * (c[2] - c[0])[0])
    best["radius"] = float(np.linalg.norm(c[1] - c[0]) * np.linalg.norm(c[2] - c[1]) * np.linalg.norm(c[2] - c[0]) / max(2 * a, 1e-9))
    best["area"] = float(abs(mo.polygon_area(arc)))
    return best


def _to_outline(P, p):
    """Distance from a point to a closed outline."""
    a, e = P, np.roll(P, -1, 0) - P
    t = np.clip(np.einsum("ij,ij->i", p - a, e) / np.maximum(np.einsum("ij,ij->i", e, e), 1e-18), 0, 1)
    return float(np.linalg.norm(a + t[:, None] * e - p, axis=1).min())


def _through(P, a, d):
    """Distance through the inside of the outline from ``a`` along ``d``."""
    Q = np.roll(P, -1, 0)
    e, w = Q - P, P - a
    den = d[0] * e[:, 1] - d[1] * e[:, 0]
    den = np.where(np.abs(den) < 1e-15, 1e-15, den)
    t = (w[:, 0] * e[:, 1] - w[:, 1] * e[:, 0]) / den
    u = (w[:, 0] * d[1] - w[:, 1] * d[0]) / den
    t = t[(u >= 0) & (u <= 1) & (t > 1e-6)]
    return float(t.min()) if len(t) else np.nan


# ------------------------------------------------------------------------ whole armpit
class BesideTrunk:
    """Tells the armpit from a groove between two muscles of the arm: the bottom or one of the two crests must lie on skin of the trunk or the armpit."""

    def __init__(self, P, fr, mask):
        self.fr, self.grooves = fr, set()
        self.tree = mo.nearest_index(P[mask]) if np.any(mask) else None

    def at(self, o):
        """The question :func:`hollow` asks about a hollow in the cut ``o`` metres from the joint."""
        fr = self.fr

        def accept(*points):
            uv = np.array(points)
            X = fr["g"] + o * fr["q"] + uv[:, :1] * fr["f"] + uv[:, 1:] * fr["b"]
            near = self.tree is not None and float(np.min(self.tree.query(X, k=1)[0])) <= BESIDE * fr["length"]
            if not near:
                self.grooves.add(round(float(o), 4))
            return near
        return accept


def cuts(P, tris, fr, offsets=OFFSETS):
    """The outline round the joint line in every cut: list of (offset, closed outline in (forward, into the armpit) coordinates or None)."""
    out = []
    for o in offsets:
        c = fr["g"] + o * fr["length"] * fr["q"]
        loop = mo.enclosing_loop(mo.section_loops(P, tris, c, fr["q"]), c, fr["q"])
        out.append((float(o), None if loop is None else np.column_stack([(loop - c) @ fr["f"], (loop - c) @ fr["b"]])))
    return out


def fold_lines(P, tris, fr, step=0.004, span=(-0.20, 0.12), leap=0.025, own=None):
    """The edge of each fold from the trunk to the arm, from cuts 4 mm apart: {side: [piece, ...]}, piece = points (from trunk to arm, into the armpit, forward, slope of the
    straight edge laid across the hollow: how much further into the armpit per step forward).

    A new piece begins where the edge moves by more than ``leap`` from one cut to the next although the outline itself hardly changes: there the cuts
    have changed over to another fold. A real break, where the skin itself drops, stays in one piece and shows as a corner."""
    out, last = {"front": [], "back": []}, None
    for o in np.arange(span[0] * fr["length"], span[1] * fr["length"] + 1e-9, step):
        c = fr["g"] + o * fr["q"]
        loop = mo.enclosing_loop(mo.section_loops(P, tris, c, fr["q"]), c, fr["q"])
        xy = None if loop is None else np.column_stack([(loop - c) @ fr["f"], (loop - c) @ fr["b"]])
        h = None if xy is None else hollow(xy, REACH * fr["length"], crests=True, accept=own and own.at(o))
        if h is None or h["depth"] <= 0.003:
            last = None
            continue
        edge = h["crest_back"] - h["crest_front"]
        for side in out:
            p = np.asarray(h[f"crest_{side}"], float)
            far = np.inf if last is None else float(np.linalg.norm(p - last[side]))
            if far > leap and (last is None or _to_outline(xy, last[side]) < 0.5 * far):
                out[side].append([])
            out[side][-1].append([o, p[1], p[0], edge[1] / edge[0]])
        last = {side: np.asarray(h[f"crest_{side}"], float) for side in out}
    return {k: [np.array(q) for q in v] for k, v in out.items()}


def sharpest_turn(line, leg, step=0.001):
    """Largest turn in degrees between a piece of a fold's edge of length ``leg`` and the next one, seen from the front or back, and its place on the line.

    ``line``: one piece from :func:`fold_lines`; the fourth column may be missing (0). For every cut the height of the straight edge is followed through the other cuts at the place
    where it touches the fold in this one. On a round fold that is the line of the crests; on a flat one it does not matter which end of the flat the crest fell on."""
    line = np.asarray(line, float)
    k, worst, at = int(round(leg / step)), np.nan, None
    if len(line) < 3:
        return worst, at
    o, u, f = line[:, :3].T
    slope = line[:, 3] if line.shape[1] > 3 else np.zeros(len(line))
    half = 0.5 * float(np.median(np.diff(o))) + 1e-9
    for i in range(len(line)):
        h = u + slope * (f[i] - f)
        s = np.r_[0, np.cumsum(np.hypot(np.diff(o), np.diff(h)))]
        n = int(s[-1] / step)
        if n < 2 * k + 1:
            continue
        t = np.linspace(0, s[-1], n + 1)
        p = np.column_stack([np.interp(t, s, o), np.interp(t, s, h)])
        j = np.arange(k, n + 1 - k)
        j = j[np.abs(p[j, 0] - o[i]) <= half]                    # each cut answers for its own surroundings
        if len(j):
            v, w = p[j] - p[j - k], p[j + k] - p[j]
            a = np.abs(np.degrees(np.arctan2(v[:, 0] * w[:, 1] - v[:, 1] * w[:, 0], np.einsum("ij,ij->i", v, w))))
            m = int(a.argmax())
            if not a[m] <= worst:
                worst, at = float(a[m]), np.array([p[j[m], 0], p[j[m], 1], f[i]])
    return worst, at


def corner_behind(P, tris, fr, behind=BEHIND, leg=ARCH_LEG):
    """Sharpest inward turn in degrees where trunk and arm meet, in cuts parallel to the plane of both, behind the joint; and its place in space.

    Two neighbouring pieces of the outline, each ``leg`` upper-arm lengths long, are compared, as for the edge of a fold. Needs no fold, so it also works with a low arm."""
    worst, at, k = np.nan, None, int(round(leg * fr["length"] / 0.001))
    for d in behind:
        c = fr["g"] + d * fr["length"] * fr["f"]
        for loop, closed in mo.section_loops(P, tris, c, fr["f"]):
            xy = np.column_stack([(loop - c) @ fr["q"], (loop - c) @ fr["b"]])
            if closed:
                xy = np.vstack([xy, xy[:1]])
            s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
            n = int(s[-1] / 0.001)
            if not closed or n < 6 * k:                          # a finger or a strand is not trunk and arm
                continue
            t = np.linspace(0, s[-1], n, endpoint=False)
            p = np.column_stack([np.interp(t, s, xy[:, j]) for j in range(2)])
            u, v = p - np.roll(p, k, 0), np.roll(p, -k, 0) - p
            a = np.degrees(np.arctan2(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0], np.einsum("ij,ij->i", u, v)))
            q = np.roll(p, -1, 0)
            a = -a * np.sign(np.sum(p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]))          # inward turns count, whichever way the outline runs
            a[(np.abs(p[:, 0]) > 0.3 * fr["length"]) | (p[:, 1] < 0) | (p[:, 1] > REACH * fr["length"])] = -np.inf
            i = int(a.argmax())
            if np.isfinite(a[i]) and not a[i] <= worst:
                worst, at = float(max(a[i], 0.0)), (c + p[i, 0] * fr["q"] + p[i, 1] * fr["b"]).tolist()
    return worst, at


def arm_radius(P, tris, fr, at=0.6):
    """Distance from the arm's axis to its skin on the armpit side, below the place where a standing model's arm joins the trunk."""
    c = fr["g"] + at * fr["length"] * fr["arm"]
    loop = mo.enclosing_loop(mo.section_loops(P, tris, c, fr["arm"]), c, fr["arm"])
    if loop is None:
        return np.nan
    e = fr["b"] - (fr["b"] @ fr["arm"]) * fr["arm"]
    e /= np.linalg.norm(e)
    return float(mo.ray_radius(np.column_stack([(loop - c) @ fr["f"], (loop - c) @ e]), np.pi / 2)[0])


def standing_arm(rest, tris, fr):
    """Radius of the standing arm on the armpit side, just below its junction with the trunk."""
    return float(np.nanmean([arm_radius(rest, tris, fr, a) for a in (0.55, 0.65)]))


def measure(P, tris, fr, arm, offsets=OFFSETS, skin=None) -> dict:
    """Everything the cuts say about one armpit in one pose; ``raised`` tells whether it may be judged. ``arm``: radius of the standing arm.
    ``skin``: which vertices belong to the trunk or the armpit; the edge of a fold is not followed into hollows that touch none of them."""
    own = None if skin is None else BesideTrunk(P, fr, skin)
    place = lambda o, uv: (fr["g"] + o * fr["length"] * fr["q"] + uv[0] * fr["f"] + uv[1] * fr["b"]).tolist()
    r = {"raised_deg": fr["raised_deg"], "raised": fr["raised_deg"] >= RAISED_DEG, "cuts": [], "at": {}}
    C = cuts(P, tris, fr, offsets)
    for o, xy in C:
        if xy is None:
            r["cuts"].append({"offset": o, "closed": False})
            continue
        q = {"offset": o, "closed": True, "skin": float(mo.ray_radius(xy, np.pi / 2)[0])}
        h = hollow(xy, REACH * fr["length"])
        if h is not None:
            q.update({k: h[k] for k in ("depth", "width", "hook", "pinch", "gap", "fold_front", "fold_back", "area", "radius")})
            q.update({"front": place(o, h["crest_front"]), "back": place(o, h["crest_back"]), "deepest": place(o, h["arc"][h["deepest"]]),
                      "front_v": float(h["crest_front"][1]), "back_v": float(h["crest_back"][1]), "hook_at": place(o, h["hook_at"]), "pinch_at": place(o, h["pinch_at"]),
                      "gap_at": None if h["gap_at"] is None else place(o, h["gap_at"])})
        r["cuts"].append(q)
    span = [q for q in r["cuts"] if q["closed"] and HOLLOW_SPAN[0] <= q["offset"] <= HOLLOW_SPAN[1]]
    near = [q for q in span if "depth" in q]
    mid = [q for q in span if abs(q["offset"]) <= 0.045]
    r["web"] = max((q["skin"] for q in mid), default=np.nan) / arm if arm else np.nan
    best = max(near, key=lambda q: q["depth"], default=None)
    r["hollow_mm"] = best["depth"] * 1000 if best else 0.0
    r["bottom_radius_mm"] = min(best["radius"] * 1000, 999.0) if best else np.nan
    r["at"]["hollow"] = best["deepest"] if best else fr["g"].tolist()
    r["at"]["web"] = place(0.0, (0.0, max((q["skin"] for q in mid), default=0.0)))
    real = [q for q in near if q["depth"] > 0.003]               # shallower than this it is not a hollow with folds
    pick = lambda key, fn, scale=1.0, none=np.nan: (none, None) if not real else (lambda q: (q[key] * scale, q))(fn(real, key=lambda q: q[key] if np.isfinite(q[key]) else (np.inf if fn is min else -np.inf)))
    for name, key, fn, scale, where in (("pinch_deg", "pinch", min, 1, "pinch_at"), ("hook_mm", "hook", max, 1000, "hook_at"), ("gap_mm", "gap", min, 1000, "gap_at"),
                                        ("fold_front_mm", "fold_front", min, 1000, "front"), ("fold_back_mm", "fold_back", min, 1000, "back")):
        v, q = pick(key, fn, scale)
        r[name] = float(v)
        if q is not None and q[where] is not None:
            r["at"][name.replace("_mm", "").replace("_deg", "")] = q[where]
    # the line of each fold: how steeply the surface falls away from a crest on the way to the neighbouring cut
    gap = np.diff(offsets) * fr["length"]
    for side in ("front", "back"):
        worst = 0.0
        for k, m in enumerate(r["cuts"]):
            if m.get("depth", 0) > 0.003 and HOLLOW_SPAN[0] <= m["offset"] <= HOLLOW_SPAN[1]:
                c = np.array([(np.array(m[side]) - fr["g"]) @ fr["f"], m[f"{side}_v"]])
                for j in (k - 1, k + 1):
                    if 0 <= j < len(C) and C[j][1] is not None:
                        e = float(np.degrees(np.arctan2(_to_outline(C[j][1], c), abs(gap[min(j, k)]))))
                        if e > worst:
                            worst, r["at"][f"break_{side}"] = e, m[side]
        r[f"break_{side}_deg"] = worst
        r[f"arch_{side}_deg"] = np.nan
    r["corner_back_deg"] = np.nan
    if r["raised"]:
        r["corner_back_deg"], at = corner_behind(P, tris, fr)
        if at is not None:
            r["at"]["corner_back"] = at
        for side, pieces in fold_lines(P, tris, fr, own=own).items():     # the same, measured along the edge itself
            a, p = max((sharpest_turn(q, ARCH_LEG * fr["length"]) for q in pieces), key=lambda q: -1.0 if np.isnan(q[0]) else q[0], default=(np.nan, None))
            r[f"arch_{side}_deg"] = a
            if p is not None:
                r["at"][f"arch_{side}"] = (fr["g"] + p[0] * fr["q"] + p[1] * fr["b"] + p[2] * fr["f"]).tolist()
    r["grooves"] = len(own.grooves) if own is not None else 0
    d = float(np.mean(np.diff(offsets))) * fr["length"] if len(offsets) > 1 else 0.0
    r["volume_ml"] = float(sum(q["area"] for q in near) * d * 1e6)
    return r


class EdgeCreases:
    """Length of sharp ridges and creases that the standing model does not have, in the skin round one armpit."""

    def __init__(self, rest, tris, mask, sharp=40.0, calm=20.0):
        T = np.asarray(tris)
        self.tris = T[np.asarray(mask, bool)[T].all(1)]
        self.faces = mo.EdgeFaces(self.tris)
        self.rest = self.faces.signed_dihedral(rest, self.tris) if len(self.tris) else np.zeros(0)
        self.sharp, self.calm = sharp, calm

    def measure(self, X):
        """(ridge length, crease length) in metres and a point on the longest stretch of each."""
        if not len(self.tris):
            return 0.0, 0.0, None, None
        a = self.faces.signed_dihedral(X, self.tris)
        E = self.faces.edge
        L = np.linalg.norm(X[E[:, 0]] - X[E[:, 1]], axis=1)
        r, c = (a > self.sharp) & (self.rest < self.calm), (a < -self.sharp) & (self.rest > -self.calm)
        at = [X[E[m]].mean(1)[int(L[m].argmax())].tolist() if m.any() else None for m in (r, c)]
        return float(L[r].sum()), float(L[c].sum()), at[0], at[1]


# ------------------------------------------------------------------------ parts, attachments, directions
PARTS = {
    "front_fold": "front armpit fold", "back_fold": "back armpit fold", "inner_wall": "armpit, chest-wall side", "outer_wall": "armpit, arm side",
    "floor": "armpit hollow", "apex": "top of the armpit", "pec_insertion": "where the chest muscle meets the arm", "lat_insertion": "where the broad back muscle meets the arm",
    "teres_transition": "from the shoulder blade into the back fold", "deltoid_transition": "from the shoulder muscle into the front fold",
}
EXTRA = ("apex", "pec_insertion", "lat_insertion", "teres_transition", "deltoid_transition")          # parts the region map does not list on their own
ATTACH = {"pectoralis_major_sternal": "chest muscle", "latissimus_dorsi": "broad back muscle", "teres_major": "teres major"}


def top_of(P, area, reach, share=0.25):
    """The highest point round which the area is a surface: at least ``share`` of the skin within ``reach`` belongs to it.

    The highest point alone will not do. With a finer net the area on the arm side can run out into a tip a few points wide. The zone laid round
    such a tip holds hardly any skin, and what was to be measured there went missing from the report."""
    i = np.where(area)[0]
    i = i[np.argsort(-P[i, 2], kind="stable")]
    for j in i:
        if area[np.linalg.norm(P - P[j], axis=1) < reach].mean() >= share:
            return P[j]
    return P[i[0]]


def parts(sk, thorax, regions, P, side, muscles=None):
    """{part: vertex mask} on the standing model. The five large parts come from the region map; the others are laid out from the
    same landmarks and muscle attachments, so one rule serves the male and the female model."""
    from .muscle_layer import MuscleLayer
    h = sk.meta.get("mesh_height_m", 1.77) / 1.77
    M = muscles or MuscleLayer(sk, thorax, side)
    m = {k: regions.mask(v, side=side) for k, v in (("front_fold", "front_fold"), ("back_fold", "back_fold"), ("inner_wall", "armpit_inner_wall"),
                                                    ("outer_wall", "armpit_outer_wall"), ("floor", "armpit_hollow"))}
    near = lambda mask, X, r: mask & (np.asarray(mo.nearest_index(np.atleast_2d(X)).query(P, k=1)[0]).ravel() < r * h)
    pit = m["inner_wall"] | m["outer_wall"] | m["floor"]
    m["apex"] = near(pit, top_of(P, pit, 0.022 * h), 0.022) if pit.any() else pit
    here = regions.side == side
    for part, muscle in (("pec_insertion", "pectoralis_major_sternal"), ("lat_insertion", "latissimus_dorsi")):
        c = next(q for q in M.m if q["name"] == muscle)["I"].mean(0)
        i = np.where(here)[0]
        m[part] = near(here, P[i[np.linalg.norm(P[i] - c, axis=1).argmin()]], 0.028)
    both = lambda a, b, r: (near(a, P[b], r) if a.any() and b.any() else a & False) | (near(b, P[a], r) if a.any() and b.any() else b & False)
    m["teres_transition"] = both(regions.mask("teres", "shoulder_blade", side=side), m["back_fold"] | regions.mask("lat", side=side), 0.016)
    m["deltoid_transition"] = both(regions.mask("front_shoulder", side=side), m["front_fold"] | regions.mask("chest", side=side), 0.016)
    return m


def attachments(M, pose, P, tris):
    """{muscle: (depth of its attachment on the arm under the skin in metres, nearest skin point)}."""
    out = {}
    for q in M.m:
        if q["name"] in ATTACH:
            D = pose[q["ib"]] @ np.linalg.inv(M.sk.bones[q["ib"]].rest)
            X = q["I"] @ D[:3, :3].T + D[:3, 3]
            c = X.mean(0)
            t = tris[(np.abs(P[tris[:, 0]] - c) < 0.14).all(1)]
            best = []
            for x in X:
                k = np.broadcast_to(x, (len(t), 3))
                y = mo.closest_on_triangles(k, P[t[:, 0]], P[t[:, 1]], P[t[:, 2]])
                d = np.linalg.norm(y - x, axis=1)
                best.append((float(d.min()), y[int(d.argmin())].tolist()))
            out[q["name"]] = (float(np.mean([b[0] for b in best])), min(best)[1])
    return out


def fold_directions(M, pose, r):
    """Angle in degrees between each fold's crest line and the muscle that forms it (chest muscle in front, broad back muscle behind)."""
    muscles, out = {"front": "pectoralis_major_sternal", "back": "latissimus_dorsi"}, {}
    S = M.paths(pose, only=muscles.values())
    for side, muscle in muscles.items():
        X = np.array([q[side] for q in r["cuts"] if q.get("depth", 0) > 0.003 and HOLLOW_SPAN[0] <= q["offset"] <= HOLLOW_SPAN[1]])
        if len(X) < 3:
            out[side] = np.nan
            continue
        u = np.linalg.svd(X - X.mean(0))[2][0]
        p = S[muscle][-1]                                        # the lowest fibre: the one at the edge of the fold
        i = int(np.linalg.norm(p - X.mean(0), axis=1).argmin())
        v = p[min(i + 2, len(p) - 1)] - p[max(i - 2, 0)]
        out[side] = float(np.degrees(np.arccos(np.clip(abs(u @ v) / max(np.linalg.norm(v), 1e-9), 0, 1))))
    return out


# ------------------------------------------------------------------------ checks
_JOB = None


def _moment(a):
    """One pose: the cuts, creases and attachments of both armpits."""
    J, (X, pose) = _JOB, a
    out = {}
    for s in ("R", "L"):
        r = measure(X, J["tris"], armpit_frame(J["sk"], pose, s), J["arm"][s], skin=J["skin"][s])
        if r["raised"]:
            ridge, crease, a0, a1 = J["creases"][s].measure(X)
            r["ridge_mm"], r["crease_mm"] = ridge * 1000, crease * 1000
            r["at"].update({k: v for k, v in (("ridge", a0), ("crease", a1)) if v is not None})
            c = attachments(J["muscles"][s], pose, X, J["tris"])
            q = {k: max(c[k][0] / J["cover"][s][k][0], J["cover"][s][k][0] / max(c[k][0], 1e-6)) for k in c}
            r["cover_of"] = {k: round(c[k][0] / J["cover"][s][k][0], 3) for k in c}
            r["cover"], k = max((v, k) for k, v in q.items())
            r["at"]["cover"] = c[k][1]
            r["direction"] = fold_directions(J["muscles"][s], pose, r)
        r["strain"] = {}
        for k, e in J["edges"][s].items():
            q = np.linalg.norm(X[e[:, 0]] - X[e[:, 1]], axis=1) / J["length"][s][k]
            r["strain"][k] = (float(np.percentile(q, 99.9)), 1 / max(float(np.percentile(q, 0.1)), 1e-6), X[e[int(q.argmax()), 0]].tolist(), X[e[int(q.argmin()), 0]].tolist())
        out[s] = r
    return out


# row name, key of the reading, name of the limit
KEYS = (("web", "web", "web"), ("fold_front", "fold_front_mm", "fold_mm"), ("fold_back", "fold_back_mm", "fold_mm"), ("hollow", "hollow_mm", "hollow_mm"),
        ("pinch", "pinch_deg", "pinch_deg"), ("hook", "hook_mm", "hook_mm"), ("gap", "gap_mm", "gap_mm"), ("ridge", "ridge_mm", "ridge_mm"), ("crease", "crease_mm", "crease_mm"),
        ("break_front", "break_front_deg", "break_deg"), ("break_back", "break_back_deg", "break_deg"), ("arch_front", "arch_front_deg", "arch_deg"), ("arch_back", "arch_back_deg", "arch_deg"),
        ("corner_back", "corner_back_deg", "arch_deg"), ("cover", "cover", "cover"))


def prepare(stage):
    """What stays the same in every moment of one body: areas, edges, standing creases, attachment depths, arm size."""
    from .adapter import thorax_of
    from .muscle_layer import MuscleLayer
    sk, rest, tris, R, E = stage.sk, np.asarray(stage.rest(), float), stage.body.tris, stage.regions(), stage.body.edges
    th = thorax_of(sk)
    M = {s: MuscleLayer(sk, th, s) for s in ("R", "L")}
    zone = {s: mo.grow(R.mask("front_fold", "back_fold", "armpit_hollow", "armpit_inner_wall", "armpit_outer_wall", side=s), E, 6) for s in ("R", "L")}
    trunk = ~R.mask("front_shoulder", "side_shoulder", "back_shoulder", "upper_arm_front", "upper_arm_back", "elbow", "forearm", "hand")
    skin = {s: trunk for s in ("R", "L")}
    small = {s: parts(sk, th, R, rest, s, M[s]) for s in M}
    long = np.linalg.norm(rest[E[:, 0]] - rest[E[:, 1]], axis=1)
    edges = {s: {k: E[small[s][k][E].any(1) & (long > 1e-4)] for k in EXTRA if small[s][k].sum() >= 12} for s in M}
    missing = {s: [k for k in EXTRA if k not in edges[s]] for s in M}                    # said in the report, never left out silently
    return {"sk": sk, "tris": tris, "muscles": M, "skin": skin, "edges": edges, "missing": missing, "length": {s: {k: np.linalg.norm(rest[e[:, 0]] - rest[e[:, 1]], axis=1) for k, e in q.items()} for s, q in edges.items()},
            "creases": {s: EdgeCreases(rest, tris, zone[s]) for s in zone}, "cover": {s: attachments(M[s], sk.fk({}), rest, tris) for s in M},
            "arm": {s: standing_arm(rest, tris, armpit_frame(sk, sk.fk({}), s)) for s in M}}


def readings(job, moments, workers=None):
    """Both armpits in every moment: [(surface, skeleton pose), ...] -> [{side: readings}]."""
    global _JOB
    _JOB = job
    w = workers if workers is not None else 4
    if w > 1 and len(moments) > 3:
        with Workers(w) as ex:
            return list(ex.map(_moment, moments))
    return [_moment(q) for q in moments]


def rate_of_opening(v0, v1, dt):
    """Change of the hollow's volume per frame, relative to its size (at least 10 ml, so that a tiny hollow may open)."""
    return np.abs(np.asarray(v1) - v0) / np.maximum(dt, 1e-9) / np.maximum(np.maximum(v1, v0), 10.0)


def check_armpit(stage, mode=FULL, step=4, subframes=1, model="", version="", workers=None, layer_hint=""):
    """The armpit rows for one mesh in every moment. Returns (CheckList, series)."""
    job, tris = prepare(stage), stage.body.tris
    sk, edges = job["sk"], job["edges"]
    fr = frame_list(stage.n, mode, step)
    times = sorted(set([float(f) for f in fr] + ([f + (k + 1) / (subframes + 1) for f in range(stage.n - 1) for k in range(subframes)] if mode == FULL else [])))
    seen, index, todo = {}, [], []
    for t in times:
        X = np.asarray(stage.positions(t), float)
        k = hashlib.blake2b(np.round(X * 1e6).astype(np.int64).tobytes(), digest_size=16).digest()
        if k not in seen:
            seen[k] = len(todo)
            todo.append((X, stage.pose(t)))
        index.append(seen[k])
    res = readings(job, todo, workers)
    rec = [res[i] for i in index]
    whole = sum(t.is_integer() for t in times)
    cov = Coverage(mode, {"frames": (whole, stage.n), "cross-sections": (len(OFFSETS), len(OFFSETS)), "triangles": (len(tris), len(tris))}, subframes=len(times) - whole,
                   includes=[f"{len(todo)} distinct surfaces among {len(times)} moments", f"judged while the arm is raised {RAISED_DEG:g} degrees or more from the trunk"])
    cl = CheckList("armpit", model, version)
    series = {"times": [round(t, 4) for t in times], "distinct_geometries": len(todo)}
    for s in ("R", "L"):
        q = [r[s] for r in rec]
        up = np.array([r["raised"] for r in q])
        one = {"raised_deg": [round(r["raised_deg"], 1) for r in q], "volume_ml": [round(r["volume_ml"], 1) for r in q], "bottom_radius_mm": [round(r["bottom_radius_mm"], 1) for r in q],
               "cuts_with_a_groove_of_the_arm": [r["grooves"] for r in q], "direction_front_deg": [r.get("direction", {}).get("front") for r in q], "direction_back_deg": [r.get("direction", {}).get("back") for r in q]}
        for name, key, lim in KEYS:
            v = np.array([r.get(key, np.nan) if u else np.nan for r, u in zip(q, up)], float)
            one[key] = [None if not np.isfinite(x) else round(float(x), 3) for x in v]
            warn, fail, more = LIMITS[lim]
            title, prob, unit = PLAIN[name]
            if name == "gap":                                    # no two walls face each other: nothing can touch
                v = np.where(up & ~np.isfinite(v), 99.0, v)
            if not np.isfinite(v).any():
                blank = name.startswith("arch") and up.any()     # a fold that is not there has no sound edge
                cl.add(f"armpit.{name}", title, "warn" if blank else "ok", cov, side=s, region=PARTS["floor"], problem="could not be measured: no fold forms when the arm is raised" if blank else "",
                       note="" if blank else "the arm is never raised far enough to judge, or no fold forms here")
                continue
            i = int(np.nanargmax(v) if more else np.nanargmin(v))
            lv = "fail" if (v[i] > fail if more else v[i] < fail) else ("warn" if (v[i] > warn if more else v[i] < warn) else "ok")
            at = q[i]["at"].get(name)
            cl.add(f"armpit.{name}", title, lv, cov, side=s, region={"fold_front": PARTS["front_fold"], "break_front": PARTS["front_fold"], "arch_front": PARTS["front_fold"], "fold_back": PARTS["back_fold"],
                                                                              "break_back": PARTS["back_fold"], "arch_back": PARTS["back_fold"], "corner_back": PARTS["back_fold"]}.get(name, PARTS["floor"]),
                   frame=times[i], value=v[i], unit=unit, expected=f"up to {warn:g} (fails above {fail:g})" if more else f"at least {warn:g} (fails below {fail:g})", problem=prob, layer=layer_hint,
                   provisional=True, highlight={"points": [at]} if at else {}, note=f"arm raised {q[i]['raised_deg']:.0f} degrees from the trunk line")
        # opening: no sudden change between neighbouring moments (per frame, so that half-frames do not count double)
        vol, tt = np.array([r["volume_ml"] for r in q]), np.array(times)
        rate = rate_of_opening(vol[:-1], vol[1:], np.diff(tt))
        rate = np.where(up[1:] & up[:-1], rate, 0)
        i = int(rate.argmax())
        warn, fail, _ = LIMITS["jump"]
        cl.add("armpit.jump", PLAIN["jump"][0], "fail" if rate[i] > fail else ("warn" if rate[i] > warn else "ok"), cov, side=s, region=PARTS["floor"], frame=times[i + 1], value=rate[i],
               unit="x change per frame", expected=f"up to {warn:g} (fails above {fail:g})", problem=PLAIN["jump"][1], layer=layer_hint, provisional=True)
        # strain of the parts the region map does not list on their own; same limits as for all other skin
        for k in job.get("missing", {}).get(s, ()):
            cl.add(f"armpit.stretch.{k}", f"Skin stretch: {PARTS[k]}", "warn", cov, side=s, region=PARTS[k], problem="could not be measured: this part of the skin was not found on the standing body")
        for k in edges[s]:
            for j, (what, (warn, fail)) in enumerate((("stretch", STRETCH), ("squeeze", SQUEEZE))):
                v = np.array([r["strain"][k][j] for r in q])
                i = int(v.argmax())
                cl.add(f"armpit.{what}.{k}", f"Skin {what}: {PARTS[k]}", "fail" if v[i] > fail else ("warn" if v[i] > warn else "ok"), cov, side=s, region=PARTS[k], frame=times[i], value=v[i], unit="x rest length" if j == 0 else "x shorter",
                       expected=f"up to {warn:g} (fails above {fail:g})", problem=f"the skin is {'stretched too far' if j == 0 else 'squeezed together'} here", layer=layer_hint, provisional=True,
                       highlight={"points": [q[i]["strain"][k][2 + j]]}, note=f"99.9 % of the {len(edges[s][k])} edges of this part stay below this value")
                one[f"{what}_{k}"] = np.round(v, 4).tolist()
        series[s] = one
    return cl, series
