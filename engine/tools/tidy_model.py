"""An experimental copy of a model with better-shaped triangles and, on request, the trunk's outline taken from a reference surface of the same body.

    python3 tools/tidy_model.py PACKAGE NEW_PACKAGE [--report OUT.json] [--outline REFERENCE.npz --from Z,Z --to Z,Z [--share 1.0]] [--even-rim GARMENT,GARMENT] [--follow REFERENCE.npz]

Triangles: where two neighbouring triangles lie nearly flat, the edge between them is swapped if that makes their smallest angle larger. No point moves. A very long, thin
triangle can open to many times its height in a movement although all of its edges keep their length; nothing in the movement can cure that. Seams of the picture, seams of
materials, the hidden fold, face, fingers and feet are left alone.

``--outline``: the npz holds P and T of the reference (metres, same place and pose). Between the heights ``--from`` (from no change to full change) and ``--to`` (from
full change back to none) the trunk is moved sideways and in depth by the evened-out difference between the two outlines; the fine relief of the model stays its own.
Clothes that lie there follow by the same amounts. ``--even-rim`` gives the top edge of these garments an even line round the body.
``--follow``: on the arms, where the points still lie on the reference, an edge that cuts across a ridge of the reference (a vein, a tendon) is swapped for the one that
runs along it; otherwise the ridge shows as a row of saw teeth. No point moves.

The skeleton is not touched. The source package is only read. Private data: never committed. The report has no coordinates.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import meshops as mo                              # noqa: E402
from hgpt_engine.deform import ModelPackage                       # noqa: E402
from hgpt_engine.skin_layer import _closest                       # noqa: E402

LEAVE = ("head", "neck", "jaw", "eye", "thumb", "index", "middle", "ring", "pinky", "metacarpal", "foot", "ball", "toe")
ARM = ("upperarm", "forearm", "lowerarm", "clavicle", "scap", "hand", "thumb", "index", "middle", "ring", "pinky", "metacarpal")


def _angle(a, b, c):
    """Angle at ``a``."""
    u, v = b - a, c - a
    return np.arctan2(np.linalg.norm(np.cross(u, v), axis=1), np.sum(u * v, 1))


def _line_gap(a, b, c, d):
    """How far the straight lines a-b and c-d pass each other: what the surface moves by when one takes the place of the other."""
    n = np.cross(b - a, d - c)
    return np.abs(np.sum((c - a) * n, 1)) / np.maximum(np.linalg.norm(n, axis=1), 1e-12)


def swap_edges(P, tris, corners, allowed, uv=None, material=None, gap_mm=0.4, turn_deg=35.0, gain_deg=2.0, rounds=40, follow=None, gain_mm=0.15):
    """(triangles, corners, record). ``corners``: a label per triangle corner that travels with it (for the picture's coordinates ``uv``).
    ``follow``: function (points) -> distance from the surface the model was made from; then an edge is swapped where the other one lies nearer to that surface by
    ``gain_mm`` (a coarse triangle that cuts across a ridge shows as a saw tooth), whatever that does to the angles, short of very thin triangles."""
    T, L, n, done, gap = np.array(tris), np.array(corners), len(P), 0, 0.0
    size = lambda t: np.min(np.stack([_angle(P[t[:, i]], P[t[:, (i + 1) % 3]], P[t[:, (i + 2) % 3]]) for i in range(3)], 1), 1)
    before = size(T)
    for _ in range(rounds):
        m = len(T)
        a, b, c = T.T
        A, B, C = np.r_[a, b, c], np.r_[b, c, a], np.r_[c, a, b]           # half edge A->B with the far corner C
        LA, LB, LC = np.r_[L[:, 0], L[:, 1], L[:, 2]], np.r_[L[:, 1], L[:, 2], L[:, 0]], np.r_[L[:, 2], L[:, 0], L[:, 1]]
        tri = np.tile(np.arange(m), 3)
        key = A.astype(np.int64) * n + B
        o = np.argsort(key)
        k = np.searchsorted(key[o], B.astype(np.int64) * n + A)
        k = np.minimum(k, len(o) - 1)
        h = np.where((key[o][k] == B.astype(np.int64) * n + A) & (A < B))[0]
        g = o[k[h]]                                                       # twin half edge B->A, far corner D
        A1, B1, C1, D1 = A[h], B[h], C[h], C[g]
        ok = allowed[A1] & allowed[B1] & allowed[C1] & allowed[D1] & (C1 != D1)
        if uv is not None:
            ok &= (np.abs(uv[LA[h]] - uv[LB[g]]).max(1) < 1e-6) & (np.abs(uv[LB[h]] - uv[LA[g]]).max(1) < 1e-6)
        if material is not None:
            ok &= material[tri[h]] == material[tri[g]]
        h, g = h[ok], g[ok]
        A1, B1, C1, D1 = A[h], B[h], C[h], C[g]
        new1, new2 = np.column_stack([A1, D1, C1]), np.column_stack([D1, B1, C1])
        N = lambda t: mo.face_normals(P, t)
        old1, old2 = T[tri[h]], T[tri[g]]
        area = lambda t: np.linalg.norm(np.cross(P[t[:, 1]] - P[t[:, 0]], P[t[:, 2]] - P[t[:, 0]]), axis=1)[:, None]
        mean = N(old1) * area(old1) + N(old2) * area(old2)
        mean /= np.maximum(np.linalg.norm(mean, axis=1), 1e-30)[:, None]
        better = np.minimum(size(new1), size(new2)) - np.minimum(size(old1), size(old2))
        d = _line_gap(P[A1], P[B1], P[C1], P[D1]) * 1000
        lim = np.cos(np.radians(turn_deg))
        if follow is not None:
            off = lambda i, j: np.max([follow((1 - u) * P[i] + u * P[j]) for u in (0.3, 0.5, 0.7)], axis=0) * 1000
            better = np.where(d > gain_mm, 1.0, 0.0)
            k = np.where(better > 0)[0]
            better[k] = off(A1[k], B1[k]) - off(C1[k], D1[k])
            fair = np.minimum(size(new1), size(new2)) > np.minimum(np.radians(9.0), np.minimum(size(old1), size(old2)))
            ok = (better > gain_mm) & fair & (np.sum(N(new1) * mean, 1) > 0) & (np.sum(N(new2) * mean, 1) > 0)
        else:
            ok = (better > np.radians(gain_deg)) & (d < gap_mm) & (np.sum(N(new1) * mean, 1) > lim) & (np.sum(N(new2) * mean, 1) > lim)
        ok &= ~np.isin(np.minimum(C1, D1).astype(np.int64) * n + np.maximum(C1, D1), np.minimum(A, B).astype(np.int64) * n + np.maximum(A, B))
        c = np.where(ok)[0][np.argsort(-better[ok], kind="stable")]
        used, take, made = np.zeros(m, bool), [], set()
        for i in c:
            t, s, e = tri[h[i]], tri[g[i]], (min(C1[i], D1[i]), max(C1[i], D1[i]))
            if not used[t] and not used[s] and e not in made:
                used[t] = used[s] = True
                made.add(e)
                take.append(i)
        if not take:
            break
        i = np.array(take)
        T[tri[h[i]]], T[tri[g[i]]] = new1[i], new2[i]
        la, lb, lc, ld = LA[h[i]], LB[h[i]], LC[h[i]], LC[g[i]]
        L[tri[h[i]]], L[tri[g[i]]] = np.column_stack([la, ld, lc]), np.column_stack([ld, lb, lc])
        done, gap = done + len(i), max(gap, float(d[i].max()))
    after, reg = size(T), allowed[np.asarray(tris)].all(1)
    thin = lambda s: int((np.degrees(s[reg]) < 10).sum())
    return T, L, {"swapped_edges": done, "surface_moves_at_most_mm": round(gap, 3), "thin_triangles_before": thin(before), "thin_triangles_after": thin(after), "triangles_in_reach": int(reg.sum())}


def distance_to(Q, U, near=24):
    """Function (points) -> distance to the surface (Q, U), looked for among the ``near`` triangles whose middles are nearest."""
    index = mo.nearest_index(Q[U].mean(1))

    def far(p):
        if not len(p):
            return np.zeros(0)
        i, out = index.query(p, k=near)[1], np.full(len(p), np.inf)
        for k in range(near):
            q = _closest(p, *(Q[U[i[:, k], j]] for j in range(3)))[0]
            out = np.minimum(out, np.linalg.norm(q - p, axis=1))
        return out
    return far


def outline(P, T, z, centre, angles):
    """Distance of the trunk's outline from ``centre`` at the height ``z`` in the given directions (the first skin met from inside)."""
    s = P[T][:, :, 2] - z
    s = np.where(np.abs(s) < 1e-8, 1e-8, s)                       # a cut exactly through a row of points passes just below them instead of finding nothing
    m = (s.min(1) < 0) & (s.max(1) > 0)
    t, s, seg = P[T[m]], s[m], []
    for i, j in ((0, 1), (1, 2), (2, 0)):
        w = s[:, i] * s[:, j] < 0
        u = np.where(w, s[:, i] / np.where(w, s[:, i] - s[:, j], 1.0), np.nan)[:, None]
        seg.append((t[:, i] + u * (t[:, j] - t[:, i]))[:, :2] - centre)
    q = np.stack(seg, 1)
    k = ~np.isnan(q[:, :, 0])
    q, k = q[k.sum(1) == 2], k[k.sum(1) == 2]
    q = q[k].reshape(-1, 2, 2)
    a, e, r = q[:, 0], q[:, 1] - q[:, 0], np.full(len(angles), np.nan)
    for i, w in enumerate(angles):
        d = np.array([np.cos(w), np.sin(w)])
        den = d[0] * e[:, 1] - d[1] * e[:, 0]
        ok = np.abs(den) > 1e-12
        far = np.where(ok, (a[:, 0] * e[:, 1] - a[:, 1] * e[:, 0]) / np.where(ok, den, 1), -1)
        at = np.where(ok, (a[:, 0] * d[1] - a[:, 1] * d[0]) / np.where(ok, den, 1), -1)
        hit = far[(at >= -1e-9) & (at <= 1 + 1e-9) & (far > 0.03)]
        r[i] = hit.min() if len(hit) else np.nan
    return r


def outline_field(P, T, Q, U, low, high, steps=72, dz=0.01, even_deg=9.0, even_m=0.012):
    """Function (points) -> horizontal shift that takes the outline of P to that of Q, evened out so that only the outline changes and not the relief."""
    z = np.arange(low[0] - 0.03, high[1] + 0.03 + 1e-9, dz)
    w = np.arange(steps) * 2 * np.pi / steps
    c = np.array([0.0, 0.0])
    D = np.stack([outline(Q, U, h, c, w) - outline(P, T, h, c, w) for h in z])
    D = np.where(np.isfinite(D), D, 0.0)
    k = lambda s: (lambda x: x / x.sum())(np.exp(-0.5 * (np.arange(-3 * int(np.ceil(s)), 3 * int(np.ceil(s)) + 1) / s) ** 2))
    g = k(even_deg / (360 / steps))
    h = len(g) // 2
    D = np.stack([np.convolve(np.r_[row[-h:], row, row[:h]], g, "valid") for row in D])
    g = k(even_m / dz)
    h = len(g) // 2
    D = np.stack([np.convolve(np.r_[np.repeat(col[0], h), col, np.repeat(col[-1], h)], g, "valid") for col in D.T], 1)

    def ease(x, a, b):
        t = np.clip((x - a) / (b - a), 0, 1)
        return t * t * (3 - 2 * t)

    def shift(X):
        th = (np.arctan2(X[:, 1], X[:, 0]) % (2 * np.pi)) / (2 * np.pi) * steps
        i, u = np.floor(th).astype(int) % steps, (th % 1)[:, None]
        q = np.clip((X[:, 2] - z[0]) / dz, 0, len(z) - 1.001)
        j, v = q.astype(int), (q % 1)[:, None]
        at = lambda jj, ii: D[jj, ii % steps][:, None]
        d = (at(j, i) * (1 - u) + at(j, i + 1) * u) * (1 - v) + (at(j + 1, i) * (1 - u) + at(j + 1, i + 1) * u) * v
        r = np.maximum(np.linalg.norm(X[:, :2], axis=1), 1e-9)[:, None]
        f = (ease(X[:, 2], *low) * (1 - ease(X[:, 2], *high)))[:, None] * np.minimum(r / 0.05, 1)
        return np.column_stack([X[:, :2] / r * d * f, np.zeros(len(X))])
    return shift


def even_rim(P, depth=0.09, steps=120, harmonics=2):
    """Upward shift of every point that gives the top edge of a garment round the trunk an even line: the height of the edge in every direction is replaced by its slow
    part (``harmonics`` waves round the body). The shift is full at the edge and gone ``depth`` metres below it."""
    w = np.arctan2(P[:, 1], P[:, 0]) % (2 * np.pi)
    c = np.arange(steps) * 2 * np.pi / steps
    top = np.array([P[np.abs((w - q + np.pi) % (2 * np.pi) - np.pi) < 1.5 * np.pi / steps * 2, 2].max(initial=-np.inf) for q in c])
    ok = np.isfinite(top)
    A = lambda q: np.column_stack([np.ones_like(q)] + [f(k * q) for k in range(1, harmonics + 1) for f in (np.cos, np.sin)])
    slow = lambda q: A(q) @ np.linalg.lstsq(A(c[ok]), top[ok], rcond=None)[0]
    edge = np.interp(w, c[ok], top[ok], period=2 * np.pi)
    t = np.clip(1 - (edge - P[:, 2]) / depth, 0, 1)
    return (slow(w) - edge) * t * t * (3 - 2 * t)


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    src, dst = Path(a[0]), Path(a[1])
    if dst.exists() and any(dst.iterdir()):
        sys.exit(f"{dst} is not empty")
    pkg = ModelPackage(src)
    me = pkg.body
    arrays = {k: pkg.arrays[k] for k in pkg.arrays.files}
    lead = [pkg.order[i] if i >= 0 else "" for i in me.dominant_bone()]
    rec = {"tool": "tidy_model", "source_package": src.name, "status": "DRAFT, not approved"}
    if "outline" in opt:
        z = np.load(opt["outline"])
        low, high = (tuple(float(q) for q in opt[k].split(",")) for k in ("from", "to"))
        arm = np.array([q.startswith(ARM) for q in lead])
        f = outline_field(me.co, me.tris[~arm[me.tris].any(1)], np.asarray(z["P"], float), z["T"], low, high)
        move = f(me.co) * float(opt.get("share", 1.0)) * ~arm[:, None]
        me.co = me.co + move
        arrays[f"m{me.rec['index']}_co"] = me.co
        rec["outline"] = {"share": float(opt.get("share", 1.0)), "from_m": low, "to_m": high, "points_moved": int((np.linalg.norm(move, axis=1) > 1e-5).sum()),
                          "largest_shift_mm": round(float(np.linalg.norm(move, axis=1).max()) * 1000, 2)}
        for g in pkg.meshes:
            if g.role == "garment":
                d = f(g.co) * float(opt.get("share", 1.0))
                arrays[f"m{g.rec['index']}_co"] = g.co + d
                rec["outline"][f"largest_shift_{g.name}_mm"] = round(float(np.linalg.norm(d, axis=1).max()) * 1000, 2)
    for g in pkg.meshes:
        if g.name in filter(None, opt.get("even-rim", "").split(",")):
            k = f"m{g.rec['index']}_co"
            co = np.array(arrays[k], float)
            up = even_rim(co)
            co[:, 2] += up
            arrays[k] = co
            rec.setdefault("even_rim", {})[g.name] = {"largest_shift_mm": round(float(np.abs(up).max()) * 1000, 2)}
    P = me.co
    may = ~np.array([q.startswith(LEAVE) for q in lead])
    if (src / "fold.npz").exists():                               # the two walls lie against each other triangle by triangle
        z = np.load(src / "fold.npz")
        for k in z.files:
            q = np.asarray(z[k])
            if q.ndim == 1 and q.dtype.kind in "iu" and len(q) > 4 and q.max() < me.n:
                may[q] = False
    T, L, rec["triangles"] = swap_edges(P, me.tris, me.tri_loops, may, me.uv, me.poly_mat[me.tri_poly])
    if "follow" in opt:
        z = np.load(opt["follow"])
        far = distance_to(np.asarray(z["P"], float), z["T"])
        lies = may & np.array([q.startswith(ARM) for q in lead])
        lies[lies] = far(P[lies]) < 0.00025                       # only skin that still lies on the reference can say where its edges belong
        T, L, rec["edges_along_the_reference"] = swap_edges(P, T, L, lies, me.uv, me.poly_mat[me.tri_poly], follow=far, gain_mm=0.25, rounds=12)
    p = f"m{me.rec['index']}_"
    new = np.where((T != me.tris).any(1))[0]
    lv = L.ravel()
    arrays[p + "loop_v"] = T.ravel().astype(np.int32)
    arrays[p + "poly_total"] = np.full(len(T), 3, np.int32)
    arrays[p + "poly_start"] = (np.arange(len(T)) * 3).astype(np.int32)
    arrays[p + "poly_smooth"], arrays[p + "poly_mat"] = me.poly_smooth[me.tri_poly], me.poly_mat[me.tri_poly]
    if me.uv is not None:
        arrays[p + "uv"] = me.uv[lv]
    if me.corner_normals is not None:
        N, cn = mo.vertex_normals(P, T), me.corner_normals[lv].copy()
        t = np.zeros(me.n, bool)
        t[T[new]] = True
        if "outline" in opt:
            t |= np.linalg.norm(move, axis=1) > 1e-6
        k = t[T.ravel()]
        cn[k] = N[T.ravel()][k]
        arrays[p + "corner_normals"] = cn
    rec["polygons_before"], rec["triangles_total"] = int(len(me.poly_total)), int(len(T))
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
