"""The phone's copy of an exported exercise: the same points, bones, curves and shapes in shorter numbers.

The full-quality file stays the reference and is never changed. Nothing is left out but the source numbers of the points (only the checks need them)
and corrections of a shape too small to be seen at any moment. Surface directions, bone weights and shapes are written as 16-bit numbers
(KHR_mesh_quantization); the standing points stay as they are, because they exceed the range such numbers can hold without moving the skeleton.
A fine body may also leave out points its surface does not need at any moment (:func:`points_needed`, see thin.py); no other point is moved by that.
A part with more points than 16-bit numbers can count is written in several pieces, which nearly halves its triangles and lists of points.
Every copy is compared with its source on every frame, also between its points (:func:`compare`)."""
from __future__ import annotations

import copy
import os

import numpy as np

from .gltf import CT, Glb, read_accessor, read_glb
from .player import GlbPlayer
from .shared import OWN

DROP_MM, DROP_N = 0.01, 0.002        # a shape's correction that never exceeds this (millimetres, change of the unit surface direction) is left out


def _short(v):
    return np.round(np.clip(v, -1, 1) * 32767).astype("<i2")


class _Out(Glb):
    def put(self, a, kind, normalized=False, stride=None, target=None, keep=None):
        a = np.ascontiguousarray(a)
        data = a
        if stride:
            data = np.zeros((len(a), stride // a.dtype.itemsize), a.dtype)
            data[:, :a.shape[1]] = a
        d = {"bufferView": self.view(data.tobytes(), target), "componentType": CT[a.dtype], "count": len(a), "type": kind, **(keep or {})}
        if stride:
            self.j["bufferViews"][d["bufferView"]]["byteStride"] = stride
        if normalized:
            d["normalized"] = True
        self.j["accessors"].append(d)
        return len(self.j["accessors"]) - 1

    def few(self, v, limit):
        """A shape: zero except where it exceeds ``limit``; 16 bits where its range allows."""
        i = np.where(np.abs(v).max(1) > limit)[0] if len(v) else np.zeros(0, int)
        short = not len(i) or np.abs(v[i]).max() <= 1
        q = _short(v[i]) if short else v[i].astype("<f4")
        d = {"componentType": 5122 if short else 5126, "count": len(v), "type": "VEC3", "min": [0] * 3 if short else [0.0] * 3, "max": [0] * 3 if short else [0.0] * 3}
        if short:
            d["normalized"] = True
        if len(i):
            k = i.astype("<u2" if len(v) <= 65535 else "<u4")
            z = np.vstack([q, np.zeros((1, 3), q.dtype)])
            d.update(min=z.min(0).tolist(), max=z.max(0).tolist(), sparse={"count": len(i), "indices": {"bufferView": self.view(k.tobytes()), "componentType": CT[k.dtype]}, "values": {"bufferView": self.view(q.tobytes())}})
        self.j["accessors"].append(d)
        return len(self.j["accessors"]) - 1


COUNT = 65535                        # that many points a piece may have, so that 16 bits can number them


def pieces(P, tri, most=COUNT):
    """Triangles divided across the longest side of what they span until no piece has more than ``most`` points: [(points, triangles), ...]."""
    v = np.unique(tri)
    if len(v) <= most or len(tri) < 2:
        return [(v, tri)]
    c = P[tri].mean(1)
    o = np.argsort(c[:, int(np.ptp(P[v], axis=0).argmax())], kind="stable")
    h = len(o) // 2
    return pieces(P, tri[np.sort(o[:h])], most) + pieces(P, tri[np.sort(o[h:])], most)


def points_needed(src, mm=None, poses=8, turn=18.0, light=6.0, longest=0.016, most=COUNT):
    """{(mesh, part): [(points that stay, triangles in the old numbering), ...]}: the pieces every part is written in. With ``mm``, points are left out
    where the surface then differs by about that many millimetres at most, and the light on it by about ``light`` degrees. The poses are the standing one and the ``poses`` moments that differ most."""
    A = GlbPlayer(src)
    if not mm:
        return {d["of"]: pieces(d["P"], np.asarray(d["T"]), most) for d in A.meshes}
    from .thin import thin
    moments = _moments(A, poses)
    out = {}
    for k, d in enumerate(A.meshes):
        if d["of"] not in out:
            X = np.stack([d["P"], *(m[k]["P"] for m in moments)])
            out[d["of"]] = pieces(d["P"], thin(X, d["T"], mm / 1000, turn=turn, light=light, uv=d["uv"], longest=longest)[1], most)
    return out


def _moments(A, poses):
    """The surfaces at the ``poses`` moments of an exercise that differ most from standing and from each other."""
    some = [np.unique(np.linspace(0, len(d["P"]) - 1, 300).astype(int)) for d in A.meshes]
    T = A.times[:: max(1, len(A.times) // 40)]
    look = np.stack([np.concatenate([s["P"][i] for s, i in zip(A.surfaces(float(t), normals=False), some)]) for t in T])
    pick, far = [0], np.linalg.norm(look - look[0], axis=2).max(1)
    while len(pick) < min(poses, len(T)) and far.max() > 1e-5:
        pick.append(int(far.argmax()))
        far = np.minimum(far, np.linalg.norm(look - look[pick[-1]], axis=2).max(1))
    return [A.surfaces(float(T[i]), normals=False) for i in pick]


def points_for_all(files, mm=None, poses=8, turn=18.0, light=6.0, longest=0.016, most=COUNT) -> list:
    """:func:`points_needed` for several exercises of one person, one result per file. A surface that hangs on the skeleton keeps the same points in all of
    them, chosen so that they are enough for every one of these exercises: then the phone copies still share one person (shared.py)."""
    from .thin import thin
    A = [GlbPlayer(f) for f in files]
    M = [_moments(a, poses) if mm else [] for a in A]
    out, where = [{} for _ in A], {}
    for f, a in enumerate(A):
        for k, d in enumerate(a.meshes):
            where.setdefault((d["name"], d["of"][1], None if "J" in d else f), []).append((f, k))      # equipment belongs to its own exercise
    for (name, *_), at in where.items():
        if all(A[f].meshes[k]["of"] in out[f] for f, k in at):
            continue                                             # two things made of the same piece (a pair of dumbbells)
        d = A[at[0][0]].meshes[at[0][1]]
        for f, k in at[1:]:
            q = A[f].meshes[k]
            if not all(np.array_equal(d[c], q[c]) for c in ("P", "T", "J", "W")):
                raise ValueError(f"{name} is not the same surface in all of these files")
        tri = np.asarray(d["T"])
        if mm:
            X = np.stack([d["P"], *(m[k]["P"] for f, k in at for m in M[f])])
            tri = thin(X, d["T"], mm / 1000, turn=turn, light=light, uv=d["uv"], longest=longest)[1]
        cut = pieces(d["P"], tri, most)
        for f, k in at:
            out[f][A[f].meshes[k]["of"]] = cut
    return out


def compress(src, dst, picture=None, needed=None) -> dict:
    """Write the phone copy of ``src``. ``picture``: function (bytes, mime) -> (bytes, mime) that may make pictures smaller; ``needed``: the pieces every
    part is written in and the points they hold (:func:`points_needed`); without it every part stays as it is."""
    j, b = read_glb(src)
    G, seen = _Out(), {}
    G.j = {k: copy.deepcopy(v) for k, v in j.items() if k not in ("accessors", "bufferViews", "buffers")}
    G.j.update(accessors=[], bufferViews=[])
    G.j["asset"].setdefault("extras", {})["phone_copy"] = True
    get = lambda i: read_accessor(j, b, i)

    def same(i):                                                 # unchanged, but written once
        if i not in seen:
            a, o = get(i), j["accessors"][i]
            seen[i] = G.put(a, o["type"], keep={k: o[k] for k in ("min", "max", "normalized") if k in o})
        return seen[i]
    most = {}                                                    # the greatest strength every shape reaches
    for a in j.get("animations", []):
        for c in a["channels"]:
            if c["target"]["path"] == "weights":
                s, n = a["samplers"][c["sampler"]], c["target"]["node"]
                w = np.abs(get(s["output"]).astype(float))
                most[j["nodes"][n]["mesh"]] = w.reshape(len(get(s["input"])), -1).max(0)
    left = [0, 0]
    for k, m in enumerate(G.j.get("meshes", [])):
        written = []
        for part, whole in enumerate(m["primitives"]):
            full = j["accessors"][whole["attributes"]["POSITION"]]["count"]
            cut = (needed or {}).get((k, part), [(None, None)])
            left[0] += full - (full if cut[0][0] is None else len(np.unique(np.concatenate([v for v, _ in cut]))))
            left[1] += full
            for piece, (keep, tri) in enumerate(cut):
                p = copy.deepcopy(whole)
                written.append(p)
                at, new = p["attributes"], {}
                own = None if keep is None else (k, part, piece)                          # a piece has numbers of its own
                n = full if keep is None else len(keep)
                some = (lambda v: v) if keep is None else (lambda v, i=keep: v[i])
                for name, i in at.items():
                    if name == "_HGPT_VID":
                        continue
                    if (name, i, own) not in seen:
                        v = some(get(i))
                        if name == "NORMAL":
                            seen[name, i, own] = G.put(_short(v), "VEC3", True, 8, 34962)
                        elif name == "WEIGHTS_0" and v.dtype.kind == "f":
                            q = np.round(v / np.maximum(v.sum(1, keepdims=True), 1e-9) * 65535).astype(int)
                            q[np.arange(len(q)), v.argmax(1)] += 65535 - q.sum(1)
                            seen[name, i, own] = G.put(q.astype("<u2"), "VEC4", True, 8, 34962)
                        elif name.startswith("TEXCOORD") and v.dtype.kind == "f" and v.min() >= 0 and v.max() <= 1:
                            seen[name, i, own] = G.put(np.round(v * 65535).astype("<u2"), "VEC2", True, 4, 34962)
                        else:
                            o = j["accessors"][i]
                            s = {q: o[q] for q in ("min", "max", "normalized") if q in o}
                            if keep is not None and "min" in s:
                                s.update(min=v.min(0).tolist(), max=v.max(0).tolist())
                            seen[name, i, own] = G.put(v, o["type"], target=34962, keep=s)
                    new[name] = seen[name, i, own]
                p["attributes"] = new
                if "indices" in p:
                    if ("tri", p["indices"], own) not in seen:
                        v = get(p["indices"]) if keep is None else np.searchsorted(keep, tri.ravel())
                        seen["tri", p["indices"], own] = G.put(v.astype("<u2" if n <= COUNT else "<u4"), "SCALAR", target=34963)
                    p["indices"] = seen["tri", p["indices"], own]
                s, names = most.get(k), (m.get("extras") or {}).get("targetNames", [])
                for q, t in enumerate(p.get("targets", [])):
                    his = q < len(names) and names[q].startswith(OWN)                  # a shape of the person is the same in every exercise, however strong it gets in this one
                    g = max(float(s[q]), 1e-6) if s is not None and not his else 1.0
                    for name in list(t):
                        t[name] = G.few(some(get(t[name])), (DROP_MM / 1000 if name == "POSITION" else DROP_N) / g)
        m["primitives"] = written
    for a in G.j.get("animations", []):
        for s in a["samplers"]:
            s["input"], s["output"] = same(s["input"]), same(s["output"])
    for s in G.j.get("skins", []):
        s["inverseBindMatrices"] = same(s["inverseBindMatrices"])
    for im in G.j.get("images", []):
        v = j["bufferViews"][im["bufferView"]]
        data, mime = b[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]], im["mimeType"]
        if picture:
            data, mime = picture(data, mime)
        im["bufferView"], im["mimeType"] = G.view(data), mime
    for key in ("extensionsUsed", "extensionsRequired"):
        G.j[key] = sorted({*G.j.get(key, []), "KHR_mesh_quantization"})
    G.j.setdefault("materials", [])
    size = G.write(dst)
    r = {"format": "hgpt.phone_copy/1", "bytes": size, "source_bytes": os.path.getsize(src)}
    if needed:
        r["points_left_out"], r["points_of_the_source"], r["pieces"] = *left, sum(len(m["primitives"]) for m in G.j["meshes"])
    return r


class _Between:
    """The points a copy leaves out: how far they lie from its surface, and how much the surface direction there differs."""

    def __init__(self, p, keep, tri, k=12):
        from .meshops import face_normals, vertex_normals
        self.left, self.T = np.setdiff1d(np.unique(p["T"]), keep), tri                      # everything in the numbers of the source
        if len(self.left):
            from scipy.spatial import cKDTree
            P = p["P"]
            m = [P[tri].mean(1), *(P[tri[:, a]] * 0.8 + P[tri[:, b]] * 0.1 + P[tri[:, c]] * 0.1 for a, b, c in ((0, 1, 2), (1, 2, 0), (2, 0, 1)))]
            n = face_normals(P, tri)
            x = np.hstack([np.vstack(m), np.tile(n, (4, 1)) * 0.01])                      # a triangle that looks another way is another sheet of skin
            d = vertex_normals(P, p["T"])[self.left] * 0.01
            self.near = cKDTree(x).query(np.hstack([P[self.left], d]), k=min(k, len(x)))[1].reshape(len(self.left), -1) % len(tri)

    def __call__(self, p, q):
        from .meshops import _bary, closest_on_triangles
        if not len(self.left):
            return np.zeros(0), np.zeros(0)
        X, best = p["P"][self.left], None
        for t in self.near.T:
            c = self.T[t]
            y = closest_on_triangles(X, *(q["P"][c[:, i]] for i in range(3)))
            d = np.linalg.norm(y - X, axis=1)
            if best is None:
                best = [d, y, c.copy()]
            else:
                s = d < best[0]
                best[0][s], best[1][s], best[2][s] = d[s], y[s], c[s]
        d, y, c = best
        if p["N"] is None or q["N"] is None:
            return d, np.zeros(0)
        n = np.einsum("ik,ikj->ij", _bary(y, *(q["P"][c[:, i]] for i in range(3))), q["N"][c])
        n /= np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
        return d, np.degrees(2 * np.arcsin(np.clip(np.linalg.norm(p["N"][self.left] - n, axis=1) / 2, 0, 1)))


def compare(src, dst, step=1, needed=None) -> dict:
    """Largest distance (mm) and turn of a surface direction (degrees) between two files with the same points in the same order, over all frames.

    ``needed``: the copy is written in these pieces (:func:`points_needed`). Their points are compared one by one; every point left out is compared with
    the nearest place of the copy's surface (``between_*``)."""
    A, B = GlbPlayer(src), GlbPlayer(dst)
    out = {"frames": 0, "position_mm": 0.0, "normal_deg": 0.0, "normal_deg_p99": 0.0}
    if needed:
        out.update(between_mm=0.0, between_mm_p99=0.0, between_deg=0.0, between_deg_p99=0.0)
    gap = {}

    def more(name, v, whole=100):
        if len(v):
            out[name] = max(out[name], float(v.max() if whole == 100 else np.percentile(v, whole)))
    for t in A.times[::step]:
        copies = iter(B.surfaces(float(t)))
        for i, p in enumerate(A.surfaces(float(t))):
            cut, off, turn = (needed or {}).get(p["of"]), [], []
            P, N = (None, None) if cut is None else (np.full(p["P"].shape, np.nan), None if p["N"] is None else np.zeros(p["N"].shape))
            for keep, tri in cut or [(slice(None), p["T"])]:
                q = next(copies, None)
                if q is None or p["name"] != q["name"] or not np.array_equal(tri if cut is None else np.searchsorted(keep, tri), q["T"]):
                    raise ValueError("the two files do not hold the same triangles" if cut is None else "the copy does not hold the triangles it should")
                off.append(np.linalg.norm(p["P"][keep] - q["P"], axis=1) * 1000)
                if p["N"] is not None:
                    turn.append(np.degrees(2 * np.arcsin(np.clip(np.linalg.norm(p["N"][keep] - q["N"], axis=1) / 2, 0, 1))))
                if cut is not None:
                    P[keep] = q["P"]
                    if N is not None:
                        N[keep] = q["N"]
            more("position_mm", np.concatenate(off))
            if turn:
                more("normal_deg", np.concatenate(turn))
                more("normal_deg_p99", np.concatenate(turn), 99)
            if cut is not None:
                if i not in gap:
                    gap[i] = _Between(p, np.unique(np.concatenate([v for v, _ in cut])), np.concatenate([x for _, x in cut]))
                d, a = gap[i](p, {"P": P, "N": N})
                more("between_mm", d * 1000)
                more("between_mm_p99", d * 1000, 99)
                more("between_deg", a)
                more("between_deg_p99", a, 99)
        if next(copies, None) is not None:
            raise ValueError("the copy holds more than its source")
        out["frames"] += 1
    return {k: round(v, 5) for k, v in out.items()}
