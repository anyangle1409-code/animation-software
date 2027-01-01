"""One file per person and one small file per exercise, instead of the whole person again in every exercise.

A finished exercise file (see ``export.py``) holds everything: the standing person with skeleton, bone weights and pictures, and the exercise with its bone
curves, the shapes the surface needs in it, and the equipment. :func:`split` takes it apart without changing a number:

* **person**: a file any viewer can open: the standing person, and the shapes that belong to the person and not to an exercise (lids, breath, ...).
* **exercise**: curves by the name of the bone they move, shapes by the name of the surface they belong to, equipment. It names the person it was made for
  by a fingerprint of the surface, the skeleton and the weights, and is refused for any other.

:func:`join` puts both together again; :func:`same` proves that nothing changed. :func:`pack` makes either of them smaller without loss.
"""
from __future__ import annotations

import copy
import hashlib
import json
import struct
import zlib

import numpy as np

from .gltf import Glb, read_accessor, read_glb

PERSON, EXERCISE, PACKED = "hgpt.person/1", "hgpt.exercise/1", "hgpt.packed/1"
OWN = "life_"                                                    # shapes whose name begins like this belong to the person


class _Pieces(Glb):
    """A new file made of pieces of old ones, their bytes unchanged."""

    def __init__(self, asset):
        super().__init__()
        self.j = {"asset": copy.deepcopy(asset), "accessors": [], "bufferViews": []}
        self.seen = {}

    def view_of(self, src, i):
        j, b, key = src[0], src[1], ("view", id(src[0]), i)
        if key not in self.seen:
            v = j["bufferViews"][i]
            o = v.get("byteOffset", 0)
            k = self.view(b[o:o + v["byteLength"]])
            self.j["bufferViews"][k].update({q: w for q, w in v.items() if q not in ("buffer", "byteOffset", "byteLength")})
            self.seen[key] = k
        return self.seen[key]

    def accessor_of(self, src, i):
        key = ("accessor", id(src[0]), i)
        if key not in self.seen:
            a = copy.deepcopy(src[0]["accessors"][i])
            if "bufferView" in a:
                a["bufferView"] = self.view_of(src, a["bufferView"])
            for q in ("indices", "values") if "sparse" in a else ():
                a["sparse"][q]["bufferView"] = self.view_of(src, a["sparse"][q]["bufferView"])
            self.j["accessors"].append(a)
            self.seen[key] = len(self.j["accessors"]) - 1
        return self.seen[key]

    def material_of(self, src, i):
        """A material with its pictures."""
        key = ("material", id(src[0]), i)
        if key not in self.seen:
            m = copy.deepcopy(src[0]["materials"][i])

            def go(d):
                for k, v in d.items():
                    if isinstance(v, dict):
                        if k.endswith("Texture") and "index" in v:
                            v["index"] = self._texture(src, v["index"])
                        go(v)
            go(m)
            self.j.setdefault("materials", []).append(m)
            self.seen[key] = len(self.j["materials"]) - 1
        return self.seen[key]

    def _texture(self, src, i):
        key = ("texture", id(src[0]), i)
        if key not in self.seen:
            j, t = src[0], copy.deepcopy(src[0]["textures"][i])
            im = copy.deepcopy(j["images"][t["source"]])
            im["bufferView"] = self.view_of(src, im["bufferView"])
            self.j.setdefault("images", []).append(im)
            t["source"] = len(self.j["images"]) - 1
            if "sampler" in t:
                s = j["samplers"][t["sampler"]]
                own = self.j.setdefault("samplers", [])
                if s not in own:
                    own.append(copy.deepcopy(s))
                t["sampler"] = own.index(s)
            self.j.setdefault("textures", []).append(t)
            self.seen[key] = len(self.j["textures"]) - 1
        return self.seen[key]

    def part_of(self, src, p, targets):
        """A piece of a surface with these of its shapes (numbers in the old file)."""
        p = {k: copy.deepcopy(v) for k, v in p.items() if k != "targets"}
        p["attributes"] = {k: self.accessor_of(src, i) for k, i in p["attributes"].items()}
        if "indices" in p:
            p["indices"] = self.accessor_of(src, p["indices"])
        if "material" in p:
            p["material"] = self.material_of(src, p["material"])
        if targets:
            p["targets"] = [{k: self.accessor_of(src, i) for k, i in t.items()} for t in targets]
        return p

    def extensions(self, *js):
        for key in ("extensionsUsed", "extensionsRequired"):
            have = sorted({e for j in js for e in j.get(key, [])})
            if have:
                self.j[key] = have

    def data(self) -> bytes:
        self.b += b"\0" * (-len(self.b) % 4)
        j = {**self.j, "buffers": [{"byteLength": len(self.b)}]}
        s = json.dumps(j, separators=(",", ":")).encode()
        s += b" " * (-len(s) % 4)
        return struct.pack("<III", 0x46546C67, 2, 28 + len(s) + len(self.b)) + struct.pack("<II", len(s), 0x4E4F534A) + s + struct.pack("<II", len(self.b), 0x004E4942) + bytes(self.b)


def parse(data: bytes):
    """(json, binary chunk) of a file held in memory."""
    n = struct.unpack_from("<I", data, 12)[0]
    return json.loads(data[20:20 + n]), bytes(data[28 + n:28 + n + struct.unpack_from("<I", data, 20 + n)[0]])


def _source(x):
    return x if isinstance(x, tuple) else parse(x) if isinstance(x, (bytes, bytearray)) else read_glb(x)


def shape_names(m):
    """Names of the shapes of a mesh; shapes without a name are numbered."""
    n = len(m["primitives"][0].get("targets", []))
    given = (m.get("extras") or {}).get("targetNames", [])
    return [given[k] if k < len(given) else f"SHAPE_{k + 1:02d}" for k in range(n)]


def fingerprint(j, b) -> str:
    """What an exercise relies on: points, triangles and weights of every surface that hangs on the skeleton, and the standing skeleton itself.

    Pictures and the person's own shapes are not part of it: a better skin picture or a new blink leaves every exercise valid."""
    h = hashlib.sha256()
    for n in j["nodes"]:
        if "skin" not in n:
            continue
        m, s = j["meshes"][n["mesh"]], j["skins"][n["skin"]]
        h.update(json.dumps([n["name"], [j["nodes"][q]["name"] for q in s["joints"]]]).encode())
        h.update(read_accessor(j, b, s["inverseBindMatrices"]).astype("<f4").tobytes())
        for p in m["primitives"]:
            for k in ("POSITION", "JOINTS_0", "WEIGHTS_0"):
                v = read_accessor(j, b, p["attributes"][k])
                h.update(v.astype("<u4" if k == "JOINTS_0" else "<f4").tobytes())
            h.update(read_accessor(j, b, p["indices"]).astype("<u4").tobytes())
    return h.hexdigest()


def _persons_nodes(j):
    """Numbers of the nodes that belong to the person: bones, what they hang on, and surfaces led by bones."""
    up = {c: i for i, n in enumerate(j["nodes"]) for c in n.get("children", [])}
    own = {i for i, n in enumerate(j["nodes"]) if "skin" in n} | {q for s in j.get("skins", []) for q in s["joints"]}
    for i in list(own):
        while i in up:
            i = up[i]
            own.add(i)
    return own, up


def _nodes_of(out, j, keep, leave=()):
    """Copies of these nodes with new numbers, in the old order; children elsewhere are left out."""
    new = {i: k for k, i in enumerate(sorted(keep))}
    out.j["nodes"] = []
    for i in sorted(keep):
        n = {k: copy.deepcopy(v) for k, v in j["nodes"][i].items() if k not in leave}
        if "children" in n:
            n["children"] = [new[c] for c in n["children"] if c in new]
            if not n["children"]:
                del n["children"]
        out.j["nodes"].append(n)
    return new


def split(full, name="person", own=lambda shape: shape.startswith(OWN)) -> tuple[bytes, bytes]:
    """(person, exercise) of a finished exercise file, both as bytes. ``own``: does a shape of this name belong to the person?"""
    src = _source(full)
    j, b = src
    names = [n.get("name", "") for n in j["nodes"]]
    if len(set(names)) < len(names):
        raise ValueError("two nodes have the same name; an exercise finds its bones by name")
    mine, up = _persons_nodes(j)
    extras = (j["asset"].get("extras") or {})
    mark = fingerprint(j, b)
    # the person
    P = _Pieces({**j["asset"], "extras": {k: v for k, v in extras.items() if k in ("version", "status", "note", "phone_copy")} | {"format": PERSON, "title": name, "fingerprint": mark}})
    new = _nodes_of(P, j, mine)
    P.j["scene"], P.j["scenes"] = 0, [{"nodes": [new[i] for i in j["scenes"][j.get("scene", 0)]["nodes"] if i in new]}]
    P.j["meshes"], P.j["skins"] = [], []
    shapes = {}
    for i in sorted(mine):
        n = j["nodes"][i]
        if "mesh" not in n:
            continue
        m, k = j["meshes"][n["mesh"]], shape_names(j["meshes"][n["mesh"]])
        his = [q for q, s in enumerate(k) if own(s)]
        rest = [q for q in range(len(k)) if q not in his]
        d = {"name": m.get("name", n["name"]), "primitives": [P.part_of(src, p, [p["targets"][q] for q in his]) for p in m["primitives"]]}
        if his:
            d["weights"], d["extras"] = [0.0] * len(his), {"targetNames": [k[q] for q in his]}
        P.j["meshes"].append(d)
        P.j["nodes"][new[i]]["mesh"] = len(P.j["meshes"]) - 1
        shapes[n["name"]] = (m, [k[q] for q in rest], rest, k)
    for s in j["skins"]:
        P.j["skins"].append({**{k: v for k, v in s.items() if k not in ("joints", "inverseBindMatrices", "skeleton")}, "joints": [new[q] for q in s["joints"]], "inverseBindMatrices": P.accessor_of(src, s["inverseBindMatrices"])})
    P.extensions(j)
    # the exercise
    E = _Pieces({**j["asset"], "extras": {**extras, "format": EXERCISE}})
    other = [i for i in range(len(names)) if i not in mine]
    eq = _nodes_of(E, j, other)
    E.j["meshes"], seen = [], {}
    for i in other:
        q = j["nodes"][i].get("mesh")
        if q is not None:
            if q not in seen:
                m = j["meshes"][q]
                E.j["meshes"].append({**{k: copy.deepcopy(v) for k, v in m.items() if k != "primitives"}, "primitives": [E.part_of(src, p, p.get("targets", [])) for p in m["primitives"]]})
                seen[q] = len(E.j["meshes"]) - 1
            E.j["nodes"][eq[i]]["mesh"] = seen[q]
    E.j["hgpt"] = {"person": {"title": name, "fingerprint": mark},
                   "holds": [{"node": eq[i], "parent": names[up[i]] if i in up else None} for i in other if up.get(i, -1) not in eq],
                   "shapes": {n: {"names": some, "primitives": [[{k: E.accessor_of(src, v) for k, v in p["targets"][q].items()} for q in rest] for p in m["primitives"]]} for n, (m, some, rest, _) in shapes.items() if some},
                   "strengths": {n: k for n, (*_, k) in shapes.items() if k}}            # which shape every column of a strength curve belongs to
    E.j["animations"] = []
    for a in j.get("animations", []):
        q = {**{k: copy.deepcopy(v) for k, v in a.items() if k not in ("samplers", "channels")}, "samplers": [], "channels": []}
        for s in a["samplers"]:
            q["samplers"].append({**s, "input": E.accessor_of(src, s["input"]), "output": E.accessor_of(src, s["output"])})
        for c in a["channels"]:
            q["channels"].append({"sampler": c["sampler"], "target": {"name": names[c["target"]["node"]], "path": c["target"]["path"]}})
        E.j["animations"].append(q)
    E.extensions(j)
    for k in ("meshes", "nodes"):
        if not E.j[k]:
            del E.j[k]
    return P.data(), E.data()


def join(person, exercise) -> bytes:
    """The whole exercise file again. Shapes the person has and the exercise knows nothing of stay at rest."""
    p, e = _source(person), _source(exercise)
    pj, ej = p[0], e[0]
    if "hgpt" not in ej:
        raise ValueError("this is not an exercise file")
    want, have = ej["hgpt"]["person"]["fingerprint"], (pj["asset"].get("extras") or {}).get("fingerprint")
    if want != have or fingerprint(*p) != have:
        raise ValueError("this exercise was made for another person, or for another version of this one")
    G = _Pieces({**ej["asset"], "extras": {k: v for k, v in ej["asset"].get("extras", {}).items() if k != "format"}})
    G.j["nodes"] = copy.deepcopy(pj["nodes"])
    at = {n["name"]: i for i, n in enumerate(G.j["nodes"])}
    G.j["scene"], G.j["scenes"] = 0, copy.deepcopy(pj["scenes"])
    G.j["skins"] = [{**copy.deepcopy(s), "inverseBindMatrices": G.accessor_of(p, s["inverseBindMatrices"])} for s in pj["skins"]]
    G.j["meshes"], order = [], {}
    for i, n in enumerate(pj["nodes"]):
        if "mesh" not in n:
            continue
        m, his = pj["meshes"][n["mesh"]], ej["hgpt"]["shapes"].get(n["name"], {"names": [], "primitives": []})
        mine = shape_names(m)
        d = {"name": m["name"], "primitives": []}
        for k, q in enumerate(m["primitives"]):
            r = G.part_of(p, q, q.get("targets", []))
            more = [{a: G.accessor_of(e, v) for a, v in t.items()} for t in his["primitives"][k]] if his["names"] else []
            if more or mine:
                r["targets"] = more + r.get("targets", [])
            d["primitives"].append(r)
        order[n["name"]] = his["names"] + mine
        if order[n["name"]]:
            d["weights"], d["extras"] = [0.0] * len(order[n["name"]]), {"targetNames": order[n["name"]]}
        G.j["meshes"].append(d)
        G.j["nodes"][i]["mesh"] = len(G.j["meshes"]) - 1
    first, offset = len(G.j["nodes"]), len(G.j["meshes"])
    for m in ej.get("meshes", []):
        G.j["meshes"].append({**{k: copy.deepcopy(v) for k, v in m.items() if k != "primitives"}, "primitives": [G.part_of(e, q, q.get("targets", [])) for q in m["primitives"]]})
    for n in ej.get("nodes", []):
        n = copy.deepcopy(n)
        if "children" in n:
            n["children"] = [c + first for c in n["children"]]
        if "mesh" in n:
            n["mesh"] += offset
        at[n["name"]] = len(G.j["nodes"])
        G.j["nodes"].append(n)
    for h in ej["hgpt"]["holds"]:
        (G.j["scenes"][0]["nodes"] if h["parent"] is None else G.j["nodes"][at[h["parent"]]].setdefault("children", [])).append(h["node"] + first)
    G.j["animations"] = []
    for a in ej.get("animations", []):
        q = {**{k: copy.deepcopy(v) for k, v in a.items() if k not in ("samplers", "channels")}, "samplers": [], "channels": []}
        for c in a["channels"]:
            s, n = a["samplers"][c["sampler"]], c["target"]["name"]
            out = s["output"]
            if c["target"]["path"] == "weights" and ej["hgpt"]["strengths"][n] != order[n]:
                out = _columns(G, e, s, ej["hgpt"]["strengths"][n], order[n])
            else:
                out = G.accessor_of(e, out)
            q["samplers"].append({**s, "input": G.accessor_of(e, s["input"]), "output": out})
            q["channels"].append({"sampler": len(q["samplers"]) - 1, "target": {"node": at[n], "path": c["target"]["path"]}})
        G.j["animations"].append(q)
    G.extensions(pj, ej)
    return G.data()


def _columns(G, e, s, have, want):
    """Strength curves in the order the joined surface needs; a shape without a curve rests."""
    v = read_accessor(*e, s["output"]).reshape(-1, len(have))
    w = np.zeros((len(v), len(want)), np.float32)
    for k, n in enumerate(want):
        if n in have:
            w[:, k] = v[:, have.index(n)]
    return G.accessor(w.reshape(-1), "SCALAR")


def same(full, joined) -> dict:
    """Compare two whole files number by number. Returns {"same": bool, "different": [what differs]}."""
    A, B = _source(full), _source(joined)
    bad = []

    def value(src, i):
        return read_accessor(*src, i)

    def look(x, y, what):
        x, y = value(A, x), value(B, y)
        if x.dtype != y.dtype or x.shape != y.shape or not np.array_equal(x, y):
            bad.append(what)
    a, b = A[0], B[0]
    if [n.get("name") for n in a["nodes"]] != [n.get("name") for n in b["nodes"]]:
        bad.append("names or order of the nodes")
        return {"same": False, "different": bad}
    for x, y in zip(a["nodes"], b["nodes"]):
        for k in ("translation", "rotation", "scale", "children", "skin"):
            if x.get(k) != y.get(k):
                bad.append(f"{x['name']}: {k}")
        if ("mesh" in x) != ("mesh" in y):
            bad.append(f"{x['name']}: surface")
        elif "mesh" in x:
            m, n = a["meshes"][x["mesh"]], b["meshes"][y["mesh"]]
            if len(m["primitives"]) != len(n["primitives"]) or shape_names(m) != shape_names(n):
                bad.append(f"{x['name']}: pieces or shapes")
                continue
            for p, q in zip(m["primitives"], n["primitives"]):
                if p["attributes"].keys() != q["attributes"].keys():
                    bad.append(f"{x['name']}: kinds of numbers")
                    continue
                for k in p["attributes"]:
                    look(p["attributes"][k], q["attributes"][k], f"{x['name']}: {k}")
                look(p["indices"], q["indices"], f"{x['name']}: triangles")
                for i, (s, t) in enumerate(zip(p.get("targets", []), q.get("targets", []))):
                    for k in s:
                        look(s[k], t[k], f"{x['name']}: shape {i + 1} {k}")
                if ("material" in p) != ("material" in q) or ("material" in p and _looks(A, p["material"]) != _looks(B, q["material"])):
                    bad.append(f"{x['name']}: look")
    for s, t in zip(a.get("skins", []), b.get("skins", [])):
        if s["joints"] != t["joints"]:
            bad.append("bones of the skin")
        look(s["inverseBindMatrices"], t["inverseBindMatrices"], "standing skeleton")
    key = lambda j, an: {(c["target"]["node"], c["target"]["path"]): an["samplers"][c["sampler"]] for c in an["channels"]}
    if len(a.get("animations", [])) != len(b.get("animations", [])):
        bad.append("number of clips")
    for x, y in zip(a.get("animations", []), b.get("animations", [])):
        p, q = key(a, x), key(b, y)
        if p.keys() != q.keys():
            bad.append("what the curves move")
            continue
        for k in p:
            if p[k].get("interpolation") != q[k].get("interpolation"):
                bad.append("kind of the curves")
            look(p[k]["input"], q[k]["input"], f"times of node {k[0]}")
            look(p[k]["output"], q[k]["output"], f"{k[1]} of node {k[0]}")
    strip = lambda j: {k: v for k, v in (j["asset"].get("extras") or {}).items()}
    if strip(a) != strip(b):
        bad.append("labels of the file")
    return {"same": not bad, "different": bad}


def _looks(src, i):
    """A material without numbers that depend on the file: picture bytes instead of picture numbers."""
    j, b = src

    def go(d):
        if isinstance(d, dict):
            out = {k: go(v) for k, v in d.items()}
            return out
        return d
    m = go(j["materials"][i])

    def pictures(d):
        for k, v in list(d.items()):
            if isinstance(v, dict):
                if k.endswith("Texture") and "index" in v:
                    t = j["textures"][v["index"]]
                    im = j["images"][t["source"]]
                    w = j["bufferViews"][im["bufferView"]]
                    o = w.get("byteOffset", 0)
                    v["index"] = [hashlib.sha256(b[o:o + w["byteLength"]]).hexdigest(), im.get("mimeType"), j["samplers"][t["sampler"]] if "sampler" in t else None]
                pictures(v)
    pictures(m)
    return m


# ---------------------------------------------------------------------- smaller without loss
def _planes(a: np.ndarray) -> bytes:
    """First bytes of all numbers, then the second bytes, ...: neighbours look alike, so they pack better."""
    return a.reshape(len(a), -1).T.tobytes()


def _views(j):
    """For every stretch of data: (bytes of one number, numbers of one point). Pictures, and what nobody uses, count as single bytes."""
    size = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
    many = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
    out = {}
    for a in j.get("accessors", []):
        if "bufferView" in a:
            n = size[a["componentType"]]
            st = j["bufferViews"][a["bufferView"]].get("byteStride", 0)
            out[a["bufferView"]] = (n, st // n if st else many[a["type"]])
        if "sparse" in a:
            s = a["sparse"]
            out[s["indices"]["bufferView"]] = (size[s["indices"]["componentType"]], 1)
            out[s["values"]["bufferView"]] = (size[a["componentType"]], many[a["type"]])
    return out


def pack(data: bytes, level=9) -> bytes:
    """A person or an exercise in less space. Each stretch of numbers is written in the one of three ways that packs best (as it is, bytes sorted by
    their place, or the same after taking the difference to the point before) and then deflated. :func:`unpack` returns the same bytes.

    ``HGPK``, version, length of the head, the head (deflated json: the file's own json and how each stretch is written), the stretches."""
    j, b = parse(data)
    use, head, body = _views(j), [], []
    deflate = lambda x: zlib.compress(x, level)[2:-4]            # raw: the browser's own unpacker reads it
    pictures = {im["bufferView"] for im in j.get("images", [])}
    end = 0
    for i, v in enumerate(j["bufferViews"]):
        o, n = v.get("byteOffset", 0), v["byteLength"]
        if o < end or o - end > 3 or any(b[end:o]):
            raise ValueError("this file is not laid out as the engine writes it")
        end, x = o + n, b[o:o + n]
        size, per = use.get(i, (1, 1))
        ways = {0: x}
        if i not in pictures and n and n % (size * per) == 0:
            if size > 1:
                ways[1] = _planes(np.frombuffer(x, np.uint8).reshape(-1, size))
            q = np.frombuffer(x, {1: "<u1", 2: "<u2", 4: "<u4"}[size]).reshape(-1, per)
            d = q.copy()
            d[1:] = q[1:] - q[:-1]
            ways[2] = _planes(np.frombuffer(d.tobytes(), np.uint8).reshape(-1, size * per))
        best = min(((len(y), k, y) for k, y in ((k, deflate(w)) for k, w in ways.items())), key=lambda t: t[:2])
        if best[0] >= n:
            best = (n, 3, x)                                     # pictures are packed already
        head.append([best[1], size, per, best[0]])
        body.append(best[2])
    top = deflate(json.dumps({"format": PACKED, "sha256": hashlib.sha256(data).hexdigest(), "views": head, "json": j}, separators=(",", ":")).encode())
    return b"HGPK" + struct.pack("<II", 1, len(top)) + top + b"".join(body)


def unpack(data: bytes) -> bytes:
    """The bytes :func:`pack` was given; raises when they are damaged."""
    if data[:4] != b"HGPK":
        return bytes(data)
    version, n = struct.unpack_from("<II", data, 4)
    if version != 1:
        raise ValueError(f"packed in version {version}; this program reads version 1")
    def inflate(x):
        try:
            return zlib.decompress(x, -15)
        except zlib.error:
            raise ValueError("the packed file is damaged") from None
    top = json.loads(inflate(data[12:12 + n]))
    j, o = top["json"], 12 + n
    b = bytearray(j["buffers"][0]["byteLength"])
    for v, (way, size, per, m) in zip(j["bufferViews"], top["views"]):
        x = data[o:o + m]
        o += m
        if way != 3:
            x = inflate(x)
        if len(x) != v["byteLength"]:
            raise ValueError("the packed file is damaged")
        if way == 1:
            x = np.frombuffer(x, np.uint8).reshape(size, -1).T.tobytes()
        elif way == 2:
            d = np.frombuffer(np.frombuffer(x, np.uint8).reshape(size * per, -1).T.tobytes(), {1: "<u1", 2: "<u2", 4: "<u4"}[size]).reshape(-1, per)
            x = np.cumsum(d, axis=0, dtype=d.dtype).tobytes()
        at = v.get("byteOffset", 0)
        b[at:at + len(x)] = x
    s = json.dumps(j, separators=(",", ":")).encode()
    s += b" " * (-len(s) % 4)
    out = struct.pack("<III", 0x46546C67, 2, 28 + len(s) + len(b)) + struct.pack("<II", len(s), 0x4E4F534A) + s + struct.pack("<II", len(b), 0x004E4942) + bytes(b)
    if hashlib.sha256(out).hexdigest() != top["sha256"]:
        raise ValueError("the packed file is damaged")
    return out
