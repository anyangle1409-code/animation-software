"""An independent glTF player in numpy: reads a GLB file and evaluates it as a runtime would, at any time.

It shares no code with the engine's own evaluation except the file reader, so it can witness that the file really contains what was
meant. Results come back in the engine's axes (+Z up, facing -Y) with the source vertex number of every vertex.
"""
from __future__ import annotations

import numpy as np

from .gltf import C, read_accessor, read_glb


def _turn(q):
    x, y, z, w = q / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _between(a, b, u):
    d = float(a @ b)
    if d < 0:
        b, d = -b, -d
    if d > 0.9995:
        q = a + u * (b - a)
    else:
        th = np.arccos(d)
        q = (np.sin((1 - u) * th) * a + np.sin(u * th) * b) / np.sin(th)
    return q / np.linalg.norm(q)


class GlbPlayer:
    def __init__(self, path, animation=0):
        self.j, self.b = read_glb(path)
        j, acc = self.j, lambda i: read_accessor(self.j, self.b, i)
        self.nodes = j["nodes"]
        self.parent = {c: i for i, n in enumerate(self.nodes) for c in n.get("children", [])}
        self.curves, self.times = [], np.zeros(1)
        clips = j.get("animations", [])
        end = lambda a: max([j["accessors"][s["input"]].get("max", [0.0])[0] for s in a["samplers"]], default=0.0)
        used = set()
        for a in clips[animation:]:
            moves = {(c["target"]["node"], c["target"]["path"]) for c in a["channels"]}
            if used and (abs(end(a) - end(clips[animation])) > 1e-3 or used & moves):
                continue                                         # another exercise; clips of one length that move different things are one exercise
            used |= moves
            for ch in a["channels"]:
                s = a["samplers"][ch["sampler"]]
                kind = s.get("interpolation", "LINEAR")
                if kind not in ("LINEAR", "STEP"):
                    raise ValueError(f"{kind} curves are not supported")
                t, v = acc(s["input"]).astype(float), acc(s["output"]).astype(float)
                self.curves.append((ch["target"]["node"], ch["target"]["path"], t, v.reshape(len(t), -1), kind == "STEP"))
                if len(t) > len(self.times):
                    self.times = t
        self.duration = float(max([c[2][-1] for c in self.curves], default=0.0))
        self.meshes = []
        for i, n in enumerate(self.nodes):
            if "mesh" not in n:
                continue
            m = j["meshes"][n["mesh"]]
            for part, p in enumerate(m["primitives"]):
                at = p["attributes"]
                d = {"node": i, "name": n["name"], "of": (n["mesh"], part), "uv": acc(at["TEXCOORD_0"]).astype(float) if "TEXCOORD_0" in at else None, "P": acc(at["POSITION"]).astype(float), "N": acc(at["NORMAL"]).astype(float) if "NORMAL" in at else None, "T": acc(p["indices"]).astype(int).reshape(-1, 3),
                     "vid": acc(at["_HGPT_VID"]).astype(int) if "_HGPT_VID" in at else None, "weights": np.array(m.get("weights", []), float),
                     "shapes": [(acc(q["POSITION"]).astype(float), acc(q["NORMAL"]).astype(float) if "NORMAL" in q else None) for q in p.get("targets", [])]}
                if "skin" in n:
                    sk = j["skins"][n["skin"]]
                    d["joints"], d["ibm"] = sk["joints"], acc(sk["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1).astype(float)
                    d["J"], d["W"] = acc(at["JOINTS_0"]).astype(int), acc(at["WEIGHTS_0"]).astype(float)
                self.meshes.append(d)

    def world(self, t):
        """({node: 4x4 in file axes}, {node: shape weights}) at time t in seconds."""
        loc, w = {}, {}
        for i, n in enumerate(self.nodes):
            loc[i] = [np.array(n.get("translation", (0, 0, 0)), float), np.array(n.get("rotation", (0, 0, 0, 1)), float), np.array(n.get("scale", (1, 1, 1)), float)]
        for node, path, ts, v, step in self.curves:
            k = int(np.clip(np.searchsorted(ts, t, side="right") - 1, 0, max(len(ts) - 2, 0)))
            u = 0.0 if len(ts) == 1 else float(np.clip((t - ts[k]) / (ts[k + 1] - ts[k]), 0, 1))
            u = float(u >= 1) if step else u
            a, b = v[k], v[min(k + 1, len(ts) - 1)]
            if path == "rotation":
                loc[node][1] = _between(a, b, u)
            elif path == "weights":
                w[node] = a + u * (b - a)
            else:
                loc[node][0 if path == "translation" else 2] = a + u * (b - a)
        M = {}

        def up(i):
            if i not in M:
                L = np.eye(4)
                L[:3, :3], L[:3, 3] = _turn(loc[i][1]) * loc[i][2], loc[i][0]
                M[i] = up(self.parent[i]) @ L if i in self.parent else L
            return M[i]
        for i in range(len(self.nodes)):
            up(i)
        return M, w

    def surfaces(self, t, normals=True):
        """[{name, P, N, vid, T, node, of (mesh and part in the file)}] in the engine's axes."""
        M, w = self.world(t)
        out = []
        for d in self.meshes:
            P, N = d["P"].copy(), None if d["N"] is None else d["N"].copy()
            for (dp, dn), k in zip(d["shapes"], w.get(d["node"], d["weights"])):
                if k:
                    P += k * dp
                    if N is not None and dn is not None:
                        N += k * dn
            if "joints" in d:
                S = np.stack([M[q] @ b for q, b in zip(d["joints"], d["ibm"])])
                B = np.einsum("vk,vkij->vij", d["W"], S[d["J"]])
            else:
                B = np.broadcast_to(M[d["node"]], (len(P), 4, 4))
            P = np.einsum("vij,vj->vi", B[:, :3, :3], P) + B[:, :3, 3]
            if N is not None and normals:
                N = np.einsum("vij,vj->vi", B[:, :3, :3], N)
                N = N / np.maximum(np.linalg.norm(N, axis=1), 1e-30)[:, None] @ C
            out.append({"name": d["name"], "P": P @ C, "N": N, "vid": d["vid"], "T": d["T"], "node": d["node"], "of": d["of"]})
        return out

    def bones(self, t):
        """{node name: 4x4} in the engine's axes, for nodes used as joints and for the dumbbells."""
        M, _ = self.world(t)
        F = np.eye(4)
        F[:3, :3] = C.T
        return {n["name"]: F @ M[i] for i, n in enumerate(self.nodes)}


class RecordedViewer:
    """What the real viewer held in graphics memory (written by viewer/record.cjs), with the same questions as :class:`GlbPlayer`."""

    def __init__(self, folder):
        import base64
        import json
        from pathlib import Path
        self.dir = Path(folder)
        self.info = json.loads((self.dir / "index.json").read_text())
        if self.info["errors"]:
            raise ValueError("the viewer reported errors: " + "; ".join(self.info["errors"]))
        self.duration, self.fps = self.info["duration"], self.info["fps"]
        self.moments = {round(m["f"] * 1000): m for m in self.info["moments"]}
        self.times = np.array([m["f"] for m in self.info["moments"]]) / self.fps
        self.meshes = [{**m, "vid": np.fromfile(self.dir / f"mesh{k}_vid.bin", "<u4").astype(int), "T": np.fromfile(self.dir / f"mesh{k}_idx.bin", "<u4").astype(int).reshape(-1, 3)} for k, m in enumerate(self.info["meshes"])]
        self._mat = lambda m: np.frombuffer(base64.b64decode(m["world"]), "<f8").reshape(-1, 4, 4).transpose(0, 2, 1)

    def _at(self, t):
        k = round(t * self.fps * 1000)
        if k not in self.moments:
            raise KeyError(f"the viewer was not recorded at frame {t * self.fps:.3f}")
        return self.moments[k]

    def surfaces(self, t):
        load = lambda g, q: np.fromfile(self.dir / f"g{g}_{q}.bin", "<f4").reshape(-1, 3).astype(float) @ C
        return [{"name": m["name"], "P": load(g, "P"), "N": load(g, "N"), "vid": m["vid"] if m["numbered"] else None, "T": m["T"]} for m, g in zip(self.meshes, self._at(t)["parts"])]

    def bones(self, t):
        F = np.eye(4)
        F[:3, :3] = C.T
        return dict(zip(self.info["nodes"], (F @ M for M in self._mat(self._at(t)))))
