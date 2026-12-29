"""The phone's copy of an exported exercise: the same points, bones, curves and shapes in shorter numbers.

The full-quality file stays the reference and is never changed. Nothing is left out but the source numbers of the points (only the checks need them)
and corrections of a shape too small to be seen at any moment. Surface directions, bone weights and shapes are written as 16-bit numbers
(KHR_mesh_quantization); the standing points stay as they are, because they exceed the range such numbers can hold without moving the skeleton.
Every copy is compared with its source on every frame (:func:`compare`)."""
from __future__ import annotations

import copy
import os

import numpy as np

from .gltf import CT, Glb, read_accessor, read_glb
from .player import GlbPlayer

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


def compress(src, dst, picture=None) -> dict:
    """Write the phone copy of ``src``. ``picture``: function (bytes, mime) -> (bytes, mime) that may make pictures smaller."""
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
    for k, m in enumerate(G.j.get("meshes", [])):
        for p in m["primitives"]:
            at, new = p["attributes"], {}
            n = j["accessors"][at["POSITION"]]["count"]
            for name, i in at.items():
                if name == "_HGPT_VID":
                    continue
                if (name, i) not in seen:
                    v = get(i)
                    if name == "NORMAL":
                        seen[name, i] = G.put(_short(v), "VEC3", True, 8, 34962)
                    elif name == "WEIGHTS_0" and v.dtype.kind == "f":
                        q = np.round(v / np.maximum(v.sum(1, keepdims=True), 1e-9) * 65535).astype(int)
                        q[np.arange(len(q)), v.argmax(1)] += 65535 - q.sum(1)
                        seen[name, i] = G.put(q.astype("<u2"), "VEC4", True, 8, 34962)
                    else:
                        o = j["accessors"][i]
                        seen[name, i] = G.put(v, o["type"], target=34962, keep={q: o[q] for q in ("min", "max", "normalized") if q in o})
                new[name] = seen[name, i]
            p["attributes"] = new
            if "indices" in p:
                if ("tri", p["indices"]) not in seen:
                    seen["tri", p["indices"]] = G.put(get(p["indices"]).astype("<u2" if n <= 65535 else "<u4"), "SCALAR", target=34963)
                p["indices"] = seen["tri", p["indices"]]
            s = most.get(k)
            for q, t in enumerate(p.get("targets", [])):
                g = max(float(s[q]), 1e-6) if s is not None else 1.0
                for name in list(t):
                    t[name] = G.few(get(t[name]), (DROP_MM / 1000 if name == "POSITION" else DROP_N) / g)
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
    return {"format": "hgpt.phone_copy/1", "bytes": size, "source_bytes": os.path.getsize(src)}


def compare(src, dst, step=1) -> dict:
    """Largest distance (mm) and turn of a surface direction (degrees) between two files with the same points in the same order, over all frames."""
    A, B = GlbPlayer(src), GlbPlayer(dst)
    out = {"frames": 0, "position_mm": 0.0, "normal_deg": 0.0, "normal_deg_p99": 0.0}
    for t in A.times[::step]:
        for p, q in zip(A.surfaces(float(t)), B.surfaces(float(t)), strict=True):
            if p["name"] != q["name"] or not np.array_equal(p["T"], q["T"]):
                raise ValueError("the two files do not hold the same triangles")
            out["position_mm"] = max(out["position_mm"], float(np.linalg.norm(p["P"] - q["P"], axis=1).max() * 1000))
            if p["N"] is not None:
                a = np.degrees(2 * np.arcsin(np.clip(np.linalg.norm(p["N"] - q["N"], axis=1) / 2, 0, 1)))
                out["normal_deg"], out["normal_deg_p99"] = max(out["normal_deg"], float(a.max())), max(out["normal_deg_p99"], float(np.percentile(a, 99)))
        out["frames"] += 1
    return {k: round(v, 5) for k, v in out.items()}
