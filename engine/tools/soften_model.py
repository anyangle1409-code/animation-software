"""An experimental copy of a model with a too deep spine groove, small lumps on the front of the upper arm or too slim fingertips put right.

    python3 tools/soften_model.py PACKAGE NEW_PACKAGE [--groove Z,Z,Z,Z] [--groove-depth 0.022] [--groove-half 0.085]
        [--arm-relief 0.009] [--arm-share 0.85] [--tips yes] [--tips-most 1.3] [--tip FINGER_SIDE:MM=BREADTH,...] [--report OUT.json]

``--groove``: between these heights (no change, full, full, no change; metres) the furrow between the long muscles of the back is made shallower. Its depth is measured
against a line stretched across the back from ridge to ridge; a shallow furrow keeps its depth, a deep one comes near to ``--groove-depth`` but not beyond. Ridges, blades
and outline stay where they are, so no muscle becomes smaller.
``--arm-relief``: on the front of the upper arm unevenness finer than this (metres) is taken out, by the share ``--arm-share``. What an even skin would lose in roundness is
given back, so the arm keeps its volume (reported).
``--tips``: the last joint of every finger is compared with the finger's own thickness further back; where it falls below the share a natural finger has, it is widened
round its own middle line, at most ``--tips-most`` times. Its length stays.
``--tip``: one finger alone (side as in the bone's name) is made at least this broad across the hand at these distances from its tip (mm); its depth and length stay.

The skeleton, the weights and the picture's coordinates are not touched; no triangle is added or changed. The source is only read. Private data: never committed. The report
has no coordinates.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import meshops as mo                              # noqa: E402
from hgpt_engine.deform import ModelPackage                       # noqa: E402

FINGERS = ("thumb", "index", "middle", "ring", "pinky")
# thickness of a finger at a distance from its tip (mm), as a share of its thickness 28 mm from the tip; an even curve through hand-measured proportions of adults
# (breadth of the pulp about 0.87 of the middle joint, closed by a round end), an estimate for shaping only
TIP = np.array([(0, 0.45), (3, 0.66), (6, 0.82), (9, 0.87), (12, 0.90), (16, 0.93), (20, 0.96), (28, 1.0), (60, 1.0)])


def smoothstep(x, a, b):
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def even(P, tris, radius):
    """Function that evens out a field on the surface over about ``radius`` (m)."""
    import scipy.sparse as sp
    import scipy.sparse.linalg as sl
    n = len(P)
    a, b, c = (P[tris[:, k]] for k in range(3))
    cot = lambda o, p, q: np.clip(np.sum((p - o) * (q - o), 1) / np.maximum(np.linalg.norm(np.cross(p - o, q - o), axis=1), 1e-12), 0.02, 5)
    I, J, W = np.r_[tris[:, 1], tris[:, 2], tris[:, 0]], np.r_[tris[:, 2], tris[:, 0], tris[:, 1]], 0.5 * np.r_[cot(a, b, c), cot(b, c, a), cot(c, a, b)]
    K = sp.coo_matrix((np.r_[W, W], (np.r_[I, J], np.r_[J, I])), shape=(n, n)).tocsr()
    A = np.maximum(np.bincount(tris.ravel(), np.repeat(np.linalg.norm(np.cross(b - a, c - a), axis=1) / 6, 3), n), 1e-12)
    M = sl.splu((sp.diags(A) + radius ** 2 * (sp.diags(np.asarray(K.sum(1)).ravel()) - K)).tocsc())
    return lambda f: M.solve(A[:, None] * f if f.ndim == 2 else A * f)


def upper_line(x, y):
    """The line stretched over a profile from above, at the same places."""
    keep = []
    for i in range(len(x)):
        while len(keep) > 1 and (y[keep[-1]] - y[keep[-2]]) * (x[i] - x[keep[-2]]) <= (y[i] - y[keep[-2]]) * (x[keep[-1]] - x[keep[-2]]):
            keep.pop()
        keep.append(i)
    return np.interp(x, x[keep], y[keep])


def shallower(depth, most):
    """A small depth stays, a large one comes near to ``most``."""
    return most * (1 - np.exp(-np.maximum(depth, 0) / most))


def groove(P, own, heights, most, half, step=0.003):
    """Shift towards the back (m) for every point of ``own`` and the greatest depth before and after."""
    from scipy.interpolate import RegularGridInterpolator, griddata
    from scipy.ndimage import gaussian_filter
    q = P[own]
    x, z = np.arange(-half, half + step / 2, step), np.arange(heights[0] - 0.02, heights[3] + 0.02, step)
    X, Z = np.meshgrid(x, z, indexing="ij")
    Y = griddata(q[:, [0, 2]], q[:, 1], (X, Z), method="linear")
    near = griddata(q[:, [0, 2]], q[:, 1], (X, Z), method="nearest")
    Y = np.where(np.isfinite(Y), Y, near)
    top = np.stack([upper_line(x, Y[:, k]) for k in range(len(z))], 1)
    top = np.maximum(gaussian_filter(top, (0, 0.012 / step), mode="nearest"), Y)
    d = top - Y
    up = gaussian_filter(d - shallower(d, most), 0.004 / step, mode="nearest") * smoothstep(z, heights[0], heights[1]) * (1 - smoothstep(z, heights[2], heights[3]))
    up *= (1 - smoothstep(np.abs(x), half - 0.02, half))[:, None]
    out = np.zeros(len(P))
    out[own] = RegularGridInterpolator((x, z), up, bounds_error=False, fill_value=0.0)(q[:, [0, 2]])
    full = (z > heights[1]) & (z < heights[2])
    return out, float(d[:, full].max()), float((d - up)[:, full].max())


def fuller_tip(P, last, prev, most):
    """(points, new positions, record) for one finger. ``last``, ``prev``: points led by its last two bones."""
    ax = P[last].mean(0) - P[prev].mean(0)
    ax /= np.linalg.norm(ax)
    i = np.where(last | prev)[0]
    t = P[i] @ ax
    d = (t.max() - t) * 1000
    at = np.arange(1.0, 31.0, 1.5)
    c, r = [], []
    for a in at:
        k = np.abs(d - a) < 1.8
        q = P[i[k]] - np.outer(P[i[k]] @ ax, ax)
        m = 0.5 * (q.max(0) + q.min(0)) if k.sum() > 3 else np.full(3, np.nan)
        c.append(m)
        r.append(np.median(np.linalg.norm(q - m, axis=1)) if k.sum() > 3 else np.nan)
    c, r = np.array(c), np.array(r)
    ok = np.isfinite(r)
    c, r = np.stack([np.interp(at, at[ok], c[ok, j]) for j in range(3)], 1), np.interp(at, at[ok], r[ok])
    e = np.array([0.25, 0.5, 0.25])
    for _ in range(2):
        r, c = np.convolve(np.pad(r, 1, "edge"), e, "valid"), np.stack([np.convolve(np.pad(c[:, j], 1, "edge"), e, "valid") for j in range(3)], 1)
    s = np.clip(np.interp(at, *TIP.T) * r[at > 25].mean() / r, 1, most)
    s[at < 6] = s[(at >= 6) & (at < 11)].mean()                    # the round end keeps its form
    for _ in range(3):
        s = np.convolve(np.pad(s, 1, "edge"), e, "valid")
    s = 1 + (s - 1) * (1 - smoothstep(at, 20, 29))
    S, C = np.interp(d, at, s), np.stack([np.interp(d, at, c[:, j]) for j in range(3)], 1)
    q = P[i] - np.outer(t, ax)
    w = S * (d < 30) + (d >= 30)
    return i, P[i] + (q - C) * (w - 1)[:, None], {"widened_at_most": round(float(s.max()), 3), "thickness_at_9_mm_share_before": round(float(np.interp(9, at, r) / r[at > 25].mean()), 3),
                                                 "after": round(float(np.interp(9, at, r * s) / (r * s)[at > 25].mean()), 3)}


def broader_tip(P, last, prev, row, want):
    """(points, new positions, record): one finger at least as broad across the hand as ``want`` = [(mm from the tip, mm)], nowhere narrower than it is. Depth and length stay."""
    ax = P[last].mean(0) - P[prev].mean(0)
    ax /= np.linalg.norm(ax)
    u = row - ax * (row @ ax)
    u /= np.linalg.norm(u)
    i = np.where(last | prev)[0]
    d, x = ((P[i] @ ax).max() - P[i] @ ax) * 1000, P[i] @ u * 1000
    want = np.array(want, float)
    at = np.arange(1.0, want[-1, 0] + 6, 1.0)
    band = [x[np.abs(d - a) < 1.8] for a in at]
    lo, hi = np.array([(q.min(), q.max()) if len(q) > 3 else (np.nan, np.nan) for q in band]).T
    ok = np.isfinite(lo)
    lo, hi = np.interp(at, at[ok], lo[ok]), np.interp(at, at[ok], hi[ok])
    s = np.maximum(np.interp(at, *want.T) / (hi - lo), 1)
    s = 1 + (s - 1) * (1 - smoothstep(at, want[-1, 0] - 3, want[-1, 0] + 4))
    e = np.array([0.25, 0.5, 0.25])
    c = 0.5 * (lo + hi)
    for _ in range(3):
        s, c = (np.convolve(np.pad(q, 1, "edge"), e, "valid") for q in (s, c))
    k = np.where(d <= at[-1], np.interp(d, at, s), 1.0)
    return i, P[i] + np.outer((k - 1) * (x - np.interp(d, at, c)) / 1000, u), {"broader_at_most": round(float(s.max()), 3)}


def give_way(P0, P, T, side=None, rounds=24):
    """Where the change would push skin through skin that lies close by (finger beside finger) it is taken back, step by step and with a soft edge.
    ``side``: a direction per point (or 0) towards the neighbour; in the first half of the rounds only that part of the change is taken back."""
    pairs = lambda X: {tuple(sorted(q)) for q in mo.intersecting_triangles(X, T)[0].tolist()}
    old, E = pairs(P0), mo.edges_of(T)
    a, b = np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]]
    D, k = P - P0, np.ones(len(P))
    across = np.zeros_like(D) if side is None else side * np.sum(D * side, 1)[:, None]
    q = np.ones(len(P))
    moved = lambda: P0 + k[:, None] * (D - (1 - q)[:, None] * across)
    new = first = pairs(P) - old
    for turn in range(rounds):
        if not new:
            break
        hit = np.zeros(len(P))
        hit[T[np.unique(np.array(list(new)))]] = 1
        for _ in range(4):
            far = np.zeros(len(P))
            np.maximum.at(far, a, hit[b])
            hit = np.maximum(hit, 0.7 * far)
        if side is not None and turn < rounds // 2:
            q = q * (1 - 0.45 * hit)
        else:
            k = k * (1 - 0.45 * hit)
        new = pairs(moved()) - old
    return moved(), len(first), len(new)


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    src, dst = Path(a[0]), Path(a[1])
    if dst.exists() and any(dst.iterdir()):
        sys.exit(f"{dst} is not empty")
    pkg = ModelPackage(src)
    me, arrays = pkg.body, {k: pkg.arrays[k] for k in pkg.arrays.files}
    lead = np.array([pkg.order[i] if i >= 0 else "" for i in me.dominant_bone()])
    P0, T = np.asarray(me.co, float), me.tris
    P, N = P0.copy(), mo.vertex_normals(P0, T)
    rec = {"tool": "soften_model", "source_package": src.name, "status": "DRAFT, not approved"}
    starts = lambda *names: np.array([q.startswith(names) for q in lead])
    if "groove" in opt:
        z = [float(q) for q in opt["groove"].split(",")]
        half, most = float(opt.get("groove-half", 0.085)), float(opt.get("groove-depth", 0.022))
        own = ~starts("upperarm", "forearm", "lowerarm", "hand", "thigh", "calf", "foot", *FINGERS, "metacarpal") & (N[:, 1] > 0.05) & (np.abs(P[:, 0]) < half + 0.02) \
            & (P[:, 2] > z[0] - 0.03) & (P[:, 2] < z[3] + 0.03)
        up, before, after = groove(P, own, z, most, half)
        P[:, 1] += up
        rec["groove"] = {"heights_m": z, "deepest_before_mm": round(before * 1000, 1), "deepest_after_mm": round(after * 1000, 1), "largest_shift_mm": round(float(up.max()) * 1000, 2)}
    if "arm-relief" in opt:
        r, share, one = float(opt["arm-relief"]), float(opt.get("arm-share", 0.85)), []
        flat = even(P, T, r)
        for s in ("_l", "_r"):
            on = np.array([q.startswith("upperarm") and q.endswith(s) for q in lead])
            fore = np.array([q.startswith(("forearm", "lowerarm")) and q.endswith(s) for q in lead])
            a0, b0 = P[on][P[on, 2].argmax()], P[on & (P[:, 2] < np.percentile(P[on, 2], 3))].mean(0)
            t = (P - a0) @ (b0 - a0) / np.sum((b0 - a0) ** 2)
            w = (on | fore) * smoothstep(t, 0.22, 0.42) * (1 - smoothstep(t, 1.0, 1.12)) * smoothstep(-N[:, 1], -0.15, 0.35)
            if (src / "fold.npz").exists():
                z = np.load(src / "fold.npz")
                hidden = np.zeros(len(P))
                for k in z.files:
                    q = np.asarray(z[k])
                    if q.ndim == 1 and q.dtype.kind in "iu" and len(q) > 4 and q.max() < len(P):
                        hidden[q] = 1
                w = w * (1 - np.clip(flat(hidden) * 4, 0, 1))
            w = np.clip(flat(w), 0, 1)
            one.append(w)
        w = share * np.maximum(*one)[:, None]
        Q = flat(P)
        Q = Q + flat(P - Q)                                        # what evening out takes from the roundness is given back
        Q = Q + flat(P - Q)
        new = P + w * (Q - P)
        rec["arm_relief"] = {"finer_than_mm": r * 1000, "share": share, "largest_shift_mm": round(float(np.linalg.norm(new - P, axis=1).max()) * 1000, 2)}
        for s, k in zip(("left", "right"), one):
            m = (k > 0.01)[T].any(1)
            v = lambda X: np.einsum("ij,ij->i", np.cross(X[T[m, 0]], X[T[m, 1]]), X[T[m, 2]]).sum() / 6
            rec["arm_relief"][f"volume_change_cm3_{s}"] = round(float(v(new) - v(P)) * 1e6, 2)
        P = new
    side = np.zeros_like(P)
    if opt.get("tips") == "yes":
        rec["tips"] = {}
        for s in "lr":
            u = P[lead == f"index_01_{s}"].mean(0) - P[lead == f"pinky_01_{s}"].mean(0)
            side[np.isin(lead, [f"{f}_0{j}_{s}" for f in FINGERS[1:] for j in (1, 2, 3)])] = u / np.linalg.norm(u)
            for f in FINGERS:
                last, prev = lead == f"{f}_03_{s}", lead == f"{f}_02_{s}"
                if last.sum() < 12:                              # a finger whose last bone leads hardly any point: both bones, seen from the first
                    prev = lead == f"{f}_01_{s}"
                    last = (lead == f"{f}_02_{s}") | (lead == f"{f}_03_{s}")
                i, Q, rec["tips"][f"{f}_{s}"] = fuller_tip(P, last, prev, float(opt.get("tips-most", 1.3)))
                P[i] = Q
    if opt.get("tip"):                                           # one finger by name: middle_r:2=13,5=17,8=18.5
        name, want = opt["tip"].split(":")
        f, s = name.split("_")
        i, Q, rec["tip"] = broader_tip(P, lead == f"{f}_03_{s}", lead == f"{f}_02_{s}", P[lead == f"index_01_{s}"].mean(0) - P[lead == f"pinky_01_{s}"].mean(0),
                                       [[float(x) for x in q.split("=")] for q in want.split(",")])
        rec["tip"]["finger"] = name
        P[i] = Q
    p = f"m{me.rec['index']}_"
    moved = np.linalg.norm(P - P0, axis=1) > 1e-6
    rec["points_moved"], rec["volume_change_percent"] = int(moved.sum()), round(100 * (mo.signed_volume(P, T) / mo.signed_volume(P0, T) - 1), 3)
    P, rec["new_crossings_before_giving_way"], rec["new_crossings"] = give_way(P0, P, T, side)
    arrays[p + "co"] = P
    if me.corner_normals is not None:
        n1, lv = mo.vertex_normals(P, T), np.asarray(arrays[p + "loop_v"])
        t = moved.copy()
        t[T[moved[T].any(1)]] = True
        cn = np.array(me.corner_normals)
        k = t[lv]
        cn[k] = n1[lv[k]]
        arrays[p + "corner_normals"] = cn
    meta = json.loads((src / "package.json").read_text())
    meta.setdefault("history", []).append(rec)
    dst.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(dst / "package.npz", **arrays)
    (dst / "package.json").write_text(json.dumps(meta))
    for extra in ("fold.npz", "repairs.npz"):
        if (src / extra).exists():
            (dst / extra).write_bytes((src / extra).read_bytes())
    if "report" in opt:
        Path(opt["report"]).write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
