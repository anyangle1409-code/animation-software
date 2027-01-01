"""First-party GLB (glTF 2.0) writer and reader. Python + numpy only; no Blender, no external library.

Model space of the engine: +Z up, facing -Y. File space: +Y up, facing +Z (``C``). Only root bones and vertex data change; the
local transforms of all other bones are the same in both. Every vertex carries the number of the source vertex it comes from
(``_HGPT_VID``), so a check never has to guess which vertex is which.
"""
from __future__ import annotations

import json
import struct

import numpy as np

from .rotations import to_quat_wxyz

C = np.array([[1.0, 0, 0], [0, 0, 1], [0, -1, 0]])
CT = {np.dtype(np.int16): 5122, np.dtype("uint8"): 5121, np.dtype("uint16"): 5123, np.dtype("uint32"): 5125, np.dtype("float32"): 5126}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def xyzw(R):
    w, x, y, z = to_quat_wxyz(np.asarray(R, float))
    return [float(x), float(y), float(z), float(w)]


def continuous(q):
    """Quaternion run without sign jumps, so that every player takes the short way round."""
    q = np.array(q, float)
    for i in range(1, len(q)):
        if q[i] @ q[i - 1] < 0:
            q[i] = -q[i]
    return q


class Glb:
    def __init__(self, generator="Home Gym PT exercise engine"):
        self.j = {"asset": {"version": "2.0", "generator": generator}, "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [], "accessors": [], "bufferViews": []}
        self.b = bytearray()

    # ------------------------------------------------------------------ data
    def view(self, data: bytes, target=None):
        self.b += b"\0" * (-len(self.b) % 4)
        v = {"buffer": 0, "byteOffset": len(self.b), "byteLength": len(data)}
        if target:
            v["target"] = target
        self.b += data
        self.j["bufferViews"].append(v)
        return len(self.j["bufferViews"]) - 1

    def accessor(self, a, kind, target=None, bounds=False):
        a = np.ascontiguousarray(a)
        d = {"bufferView": self.view(a.tobytes(), target), "componentType": CT[a.dtype], "count": len(a), "type": kind}
        if bounds:
            q = a.reshape(len(a), -1)
            d["min"], d["max"] = q.min(0).tolist(), q.max(0).tolist()
        self.j["accessors"].append(d)
        return len(self.j["accessors"]) - 1

    def sparse(self, count, index, values):
        """VEC3 accessor that is zero except at ``index``."""
        v = np.asarray(values, np.float32)
        d = {"componentType": 5126, "count": int(count), "type": "VEC3", "min": [0.0] * 3, "max": [0.0] * 3}
        if len(index):
            i = np.asarray(index)
            i = i.astype(np.uint16 if count <= 65535 else np.uint32)
            z = np.zeros((1, 3), np.float32) if len(index) < count else v[:0]
            q = np.vstack([v, z])
            d.update(min=q.min(0).tolist(), max=q.max(0).tolist(), sparse={"count": len(i), "indices": {"bufferView": self.view(i.tobytes()), "componentType": CT[i.dtype]}, "values": {"bufferView": self.view(v.tobytes())}})
        self.j["accessors"].append(d)
        return len(self.j["accessors"]) - 1

    def node(self, **k):
        self.j["nodes"].append(k)
        return len(self.j["nodes"]) - 1

    def material(self, name, colour=(1, 1, 1), roughness=0.7, metallic=0.0, image=None, mime="image/jpeg", double=False):
        p = {"baseColorFactor": [*map(float, colour), 1.0], "roughnessFactor": float(roughness), "metallicFactor": float(metallic)}
        if image is not None:
            j = self.j
            j.setdefault("images", []).append({"bufferView": self.view(image), "mimeType": mime, "name": name})
            j.setdefault("samplers", [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}])
            j.setdefault("textures", []).append({"sampler": 0, "source": len(j["images"]) - 1})
            p["baseColorTexture"] = {"index": len(j["textures"]) - 1}
        m = {"name": name, "pbrMetallicRoughness": p}
        if double:
            m["doubleSided"] = True
        self.j["materials"].append(m)
        return len(self.j["materials"]) - 1

    # ------------------------------------------------------------------ skeleton
    def skeleton(self, pkg):
        """One node per bone; returns (skin index, {bone: node})."""
        ids = {}
        for n in pkg.order:
            b = pkg.bones[n]
            L = b.rest if b.parent is None else np.linalg.inv(pkg.bones[b.parent].rest) @ b.rest
            R, t = (C @ L[:3, :3], C @ L[:3, 3]) if b.parent is None else (L[:3, :3], L[:3, 3])
            ids[n] = self.node(name=n, translation=[float(x) for x in t], rotation=xyzw(R))
        for n in pkg.order:
            p = pkg.bones[n].parent
            if p is None:
                self.j["scenes"][0]["nodes"].append(ids[n])
            else:
                self.j["nodes"][ids[p]].setdefault("children", []).append(ids[n])
        ibm = []
        for n in pkg.order:
            M = np.eye(4)
            M[:3, :3], M[:3, 3] = C @ pkg.bones[n].rest[:3, :3], C @ pkg.bones[n].rest[:3, 3]
            ibm.append(np.linalg.inv(M).T.ravel())
        self.j.setdefault("skins", []).append({"joints": [ids[n] for n in pkg.order], "inverseBindMatrices": self.accessor(np.array(ibm, np.float32), "MAT4")})
        return len(self.j["skins"]) - 1, ids

    def skinned_mesh(self, r, skin, material, tris=None, corner_uv=None):
        """A RuntimeMesh. ``tris``: indices of the triangles to export; ``corner_uv``: (all triangles, 3, 2).

        Returns (node, record): the record states which file vertex comes from which source vertex and why there are more or fewer.
        """
        T = r.tris if tris is None else r.tris[tris]
        if corner_uv is not None:
            uv = np.asarray(corner_uv if tris is None else corner_uv[tris], np.float32).reshape(-1, 2)
            key = np.column_stack([T.ravel().astype(np.int64), np.ascontiguousarray(uv).view(np.uint32).reshape(-1, 2).astype(np.int64)])
            _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
            vid, uv = T.ravel()[first], uv[first]
        else:
            vid, inv = np.unique(T.ravel(), return_inverse=True)
        n = len(vid)
        idx = inv.reshape(-1).astype(np.uint16 if n <= 65535 else np.uint32)
        at = {"POSITION": self.accessor((r.base[vid] @ C.T).astype(np.float32), "VEC3", 34962, True), "NORMAL": self.accessor((r.n0[vid] @ C.T).astype(np.float32), "VEC3", 34962),
              "JOINTS_0": self.accessor(r.bones[vid].astype(np.uint8 if r.bones.max() < 256 else np.uint16), "VEC4", 34962), "WEIGHTS_0": self.accessor(r.weights[vid].astype(np.float32), "VEC4", 34962)}
        if corner_uv is not None:
            q = uv.copy()
            q[:, 1] = 1 - q[:, 1]
            at["TEXCOORD_0"] = self.accessor(q, "VEC2", 34962)
        at["_HGPT_VID"] = self.accessor(vid.astype(np.float32), "SCALAR", 34962)
        prim = {"attributes": at, "indices": self.accessor(idx, "SCALAR", 34963), "material": material}
        K = r.curve.shape[1]
        if K:
            pos, nor = np.full(len(r.base), -1), np.full(len(r.base), -1)
            pos[r.vertices], nor[r.normal_vertices] = np.arange(len(r.vertices)), np.arange(len(r.normal_vertices))
            prim["targets"] = []
            for k in range(K):
                d = {}
                for name, look, S, floor in (("POSITION", pos, r.shapes, 0.0), ("NORMAL", nor, r.turns, 2e-3)):
                    i = np.where(look[vid] >= 0)[0]
                    v = S[k][look[vid[i]]] if len(i) else np.zeros((0, 3))
                    keep = np.abs(v).max(1) > floor if len(i) else np.zeros(0, bool)
                    d[name] = self.sparse(n, i[keep], v[keep] @ C.T)
                prim["targets"].append(d)
        m = {"name": r.name, "primitives": [prim]}
        if K:
            m["weights"] = [0.0] * K
            own = (r.report or {}).get("life_shapes", [])                # shapes with a meaning of their own come last and keep their names
            m["extras"] = {"targetNames": [f"HGPT_SHAPE_{k + 1:02d}" for k in range(K - len(own))] + own}
        self.j["meshes"].append(m)
        node = self.node(name=r.name, mesh=len(self.j["meshes"]) - 1, skin=skin)
        self.j["scenes"][0]["nodes"].append(node)
        used = np.unique(vid)
        return node, {"mesh": r.name, "source_vertices": len(r.base), "exported_vertices": n, "copies_at_texture_seams": n - len(used), "left_out_under_clothes": len(r.base) - len(used), "triangles": len(T),
                      "source_triangles": len(r.tris), "shapes": K}

    def rigid_mesh(self, name, P, N, T, material, uv=None):
        at = {"POSITION": self.accessor((P @ C.T).astype(np.float32), "VEC3", 34962, True), "NORMAL": self.accessor((N @ C.T).astype(np.float32), "VEC3", 34962)}
        if uv is not None:
            at["TEXCOORD_0"] = self.accessor(np.column_stack([uv[:, 0], 1 - uv[:, 1]]).astype(np.float32), "VEC2", 34962)
        self.j["meshes"].append({"name": name, "primitives": [{"attributes": at, "indices": self.accessor(np.asarray(T).ravel().astype(np.uint16 if len(P) <= 65535 else np.uint32), "SCALAR", 34963), "material": material}]})
        return len(self.j["meshes"]) - 1

    # ------------------------------------------------------------------ animation
    def animation(self, name, times):
        self._t, self._ends = self.accessor(np.asarray(times, np.float32), "SCALAR", bounds=True), None
        self._times = np.asarray(times, np.float32)
        self.j.setdefault("animations", []).append({"name": name, "samplers": [], "channels": []})

    def channel(self, node, path, values):
        """One curve with a key at every frame; a value that never changes is stored with two keys only."""
        a = self.j["animations"][-1]
        v = np.asarray(values, np.float32)
        t = self._t
        if len(v) > 2 and np.abs(v - v[0]).max() < 1e-7:
            if self._ends is None:
                self._ends = self.accessor(self._times[[0, -1]], "SCALAR", bounds=True)
            t, v = self._ends, v[[0, -1]]
        kind = {"rotation": "VEC4", "translation": "VEC3", "scale": "VEC3", "weights": "SCALAR"}[path]
        out = self.accessor(v.reshape(-1) if path == "weights" else v, kind)
        a["samplers"].append({"input": t, "output": out, "interpolation": "LINEAR"})
        a["channels"].append({"sampler": len(a["samplers"]) - 1, "target": {"node": node, "path": path}})

    def write(self, path):
        for k in ("materials", "meshes"):
            if not self.j[k]:
                del self.j[k]
        self.b += b"\0" * (-len(self.b) % 4)
        self.j["buffers"] = [{"byteLength": len(self.b)}]
        s = json.dumps(self.j, separators=(",", ":")).encode()
        s += b" " * (-len(s) % 4)
        out = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(s) + 8 + len(self.b)) + struct.pack("<II", len(s), 0x4E4F534A) + s + struct.pack("<II", len(self.b), 0x004E4942) + bytes(self.b)
        with open(path, "wb") as f:
            f.write(out)
        return len(out)


# ---------------------------------------------------------------------- reading
def read_glb(path):
    """(json, binary chunk) of a GLB file."""
    d = open(path, "rb").read()
    if d[:4] != b"glTF":
        raise ValueError("not a GLB file")
    o, js, b = 12, None, b""
    while o < len(d):
        n, k = struct.unpack_from("<II", d, o)
        c = d[o + 8:o + 8 + n]
        if k == 0x4E4F534A:
            js = json.loads(c)
        elif k == 0x004E4942:
            b = c
        o += 8 + n
    return js, b


def read_accessor(j, b, i):
    a = j["accessors"][i]
    nc, dt = NC[a["type"]], {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]]
    out = np.zeros((a["count"], nc), dt)
    raw = lambda v, off, n, t: np.frombuffer(b, t, n, j["bufferViews"][v].get("byteOffset", 0) + off)
    if "bufferView" in a:
        v = j["bufferViews"][a["bufferView"]]
        st, size = v.get("byteStride", 0), nc * np.dtype(dt).itemsize
        if st and st != size:
            o = v.get("byteOffset", 0) + a.get("byteOffset", 0)
            out = np.stack([np.frombuffer(b, dt, nc, o + k * st) for k in range(a["count"])])
        else:
            out = raw(a["bufferView"], a.get("byteOffset", 0), a["count"] * nc, dt).reshape(-1, nc).copy()
    if "sparse" in a:
        s = a["sparse"]
        k = raw(s["indices"]["bufferView"], s["indices"].get("byteOffset", 0), s["count"], {5121: "u1", 5123: "<u2", 5125: "<u4"}[s["indices"]["componentType"]])
        out[k] = raw(s["values"]["bufferView"], s["values"].get("byteOffset", 0), s["count"] * nc, dt).reshape(-1, nc)
    if a.get("normalized") and out.dtype.kind in "iu":           # shorter numbers that stand for -1..1 or 0..1
        out = np.maximum(out / np.float64(np.iinfo(out.dtype).max), -1.0)
    return out[:, 0] if a["type"] == "SCALAR" else out
