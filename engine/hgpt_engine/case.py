"""A *case*: one version of one model doing one exercise, described by a small private JSON file.

Verification, pictures, videos, export and the viewer all start from the same case, so versions are always compared
with the same model source, equipment, cameras, frames and definitions. Paths may be relative to the case file.

    {"label": "Male 07c, v0.3", "version": "v0.3", "package": "...", "adapter": "male07c", "profile": "...", "motion": "...",
     "tissue": {"R": "...", "L": "..."}, "hands": {"R": "...", "L": "..."}, "garments": "...", "followers": "engine", "keys": "model", "carrier": false,
     "recorded": {"mesh name": "positions.npy"}, "recorded_rest": {"mesh name": "standing.npy"}, "hidden": "adapter" or "model", "source": "the untouched package a working copy was made from",
     "equipment": {measured dimensions that replace those in the motion}}
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .equipment_checks import equipment_pose
from .layers import GarmentResult, HandShapes, TissueResult
from .runtime import Runtime
from .rotations import from_quat_wxyz
from .solids import DumbbellSolid
from .support import lay_hair, solid as support_solid
from .stage import Stage

COLOUR = {"body": (.80, .70, .62), "garment": (.20, .27, .36), "footwear": (.75, .75, .78), "hair": (.30, .22, .17), "equipment": (.32, .33, .35), "support": (.24, .25, .28)}


class Case:
    def __init__(self, spec: dict, base="."):
        base = Path(base)
        at = lambda p: str(p if Path(p).is_absolute() else base / p)
        self.spec, self.label, self.version = spec, spec["label"], spec.get("version", "")
        self.source = at(spec["source"]) if spec.get("source") else None
        self.motion = json.loads(Path(at(spec["motion"])).read_text())
        for e in self.motion["equipment"].values():              # the same real dumbbell for every version
            e["definition"] = {**e["definition"], **spec.get("equipment", {})}
        both = lambda k: {s: at(p) for s, p in spec[k].items()} if spec.get(k) else None
        self.stage = Stage(at(spec["package"]), self.motion, spec["adapter"], at(spec["profile"]) if spec.get("profile") else None, keys=spec.get("keys", "model"),
                           followers=spec.get("followers", "engine"), carrier=bool(spec.get("carrier")), tissue=TissueResult(both("tissue")) if both("tissue") else None,
                           recorded={n: np.load(at(p), mmap_mode="r") for n, p in spec.get("recorded", {}).items()},
                           recorded_rest={n: np.load(at(p)) for n, p in spec.get("recorded_rest", {}).items()}, hidden=spec.get("hidden", "adapter"))
        if both("hands"):
            self.stage.hands = HandShapes(both("hands"), self.stage.sk)
        if spec.get("garments"):
            self.stage.garments = GarmentResult(at(spec["garments"]))
        if spec.get("runtime"):
            self.stage.runtime = Runtime.load(at(spec["runtime"]))
        self.solids = {s: DumbbellSolid(e["definition"]) for s, e in self.motion["equipment"].items()}
        self.support = support_solid(self.motion["support"]["definition"]) if self.motion.get("support") else None
        if self.support is not None:
            self._lay_hair()

    def _lay_hair(self):
        """Hair that would lie under the head goes over the top of it (hgpt_engine/support.py: lay_hair)."""
        st, s = self.stage, self.motion["support"]
        body = st.rest()
        for m in self.others:
            if m.role != "hair" or "head" not in st.pkg.bones:
                continue
            P = st.rest(m)
            d = np.array([np.linalg.norm(body - p, axis=1).min() for p in P[:: max(1, len(P) // 400)]])
            root = P[:: max(1, len(P) // 400)][d < 0.008]
            if not len(root):
                continue
            head = st.pose(0)["head"] @ np.linalg.inv(st.pkg.bones["head"].rest)
            G = lay_hair(P, root.mean(0), head, st.sk.anatomical_right, np.asarray(s["origin"], float), from_quat_wxyz(s["rotation"])[:3, :3], self.support.sdf)
            if G is not None:
                st.laid[m.name] = G

    def bench(self):
        """What the body lies on, at its place: (points, triangles)."""
        P, T = self.support.mesh()
        return P @ from_quat_wxyz(self.motion["support"]["rotation"])[:3, :3].T + np.asarray(self.motion["support"]["origin"], float), T

    @classmethod
    def load(cls, path):
        path = Path(path)
        return cls(json.loads(path.read_text()), path.parent)

    @property
    def others(self):
        """Visible meshes besides the body."""
        return [m for m in self.stage.pkg.meshes if m is not self.stage.body and m.role in ("garment", "footwear", "hair")]

    def dumbbell(self, side, t, seg=32):
        c, R = equipment_pose(self.motion["equipment"][side], t)
        P, T = self.solids[side].mesh(seg)
        return P @ R.T + c, T

    def objects(self, t, colours=None, equipment=True):
        """Everything visible at frame t (None: the standing model, empty hands) for the picture renderer. ``colours``: per-vertex colours of the body."""
        st, b = self.stage, self.stage.body
        at = (lambda m: st.rest(m)) if t is None else (lambda m: st.positions(t, m))
        out = [{"P": at(b), "tris": b.tris[st.visible_tris()], "colour": COLOUR["body"] if colours is None else colours, "name": b.name}]
        out += [{"P": at(m), "tris": m.tris, "colour": COLOUR[m.role], "name": m.name} for m in self.others]
        if equipment and t is not None:
            for s in self.solids:
                P, T = self.dumbbell(s, t)
                out.append({"P": P, "tris": T, "colour": COLOUR["equipment"], "flat": True, "name": f"dumbbell_{s}"})
            if self.support:
                P, T = self.bench()
                out.append({"P": P, "tris": T, "colour": COLOUR["support"], "flat": True, "name": "bench"})
        return out
