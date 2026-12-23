"""Layer 1 - skeleton: the source of truth for every pose.

A :class:`Skeleton` holds each bone's rest matrix in armature space (exactly
Blender's ``Bone.matrix_local``) and computes poses with Blender's own formula::

    pose(child) = pose(parent) @ inv(rest(parent)) @ rest(child) @ basis(child)

so a pose computed here and the same basis keyed in Blender give the same bone
matrices (checked by ``engine/tools/bake_motion_blender.py``).

Conventions (armature space, metres): +Z up. The model profile states which
world axis is anatomical forward and which bone suffix sits on the anatomical
right; nothing here assumes the suffixes are anatomical.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


def _m4(rows) -> np.ndarray:
    m = np.asarray(rows, dtype=float)
    if m.shape != (4, 4):
        raise ValueError(f"expected a 4x4 matrix, got {m.shape}")
    return m


@dataclass
class Bone:
    name: str
    parent: str | None
    rest: np.ndarray            # 4x4 armature-space rest matrix (Bone.matrix_local)
    length: float
    deform: bool = True

    @property
    def head(self) -> np.ndarray:
        return self.rest[:3, 3]

    @property
    def tail(self) -> np.ndarray:
        return self.head + self.rest[:3, 1] * self.length   # Blender: bone Y is the long axis


@dataclass
class Landmark:
    """A point fixed to a bone, stored in that bone's rest-local coordinates."""
    name: str
    bone: str
    local: np.ndarray
    estimated: bool = True      # True: placed by rule, not measured on real anatomy
    note: str = ""


@dataclass
class Skeleton:
    name: str
    bones: dict[str, Bone]
    order: list[str]                       # parents before children
    forward: np.ndarray                    # anatomical anterior, armature space
    up: np.ndarray
    right_suffix: str                      # suffix of the bones on the ANATOMICAL right
    left_suffix: str
    landmarks: dict[str, Landmark] = field(default_factory=dict)
    meta: dict = field(default_factory=dict)

    # ------------------------------------------------------------------ I/O
    @classmethod
    def from_profile(cls, path_or_dict) -> "Skeleton":
        d = path_or_dict
        if not isinstance(d, dict):
            d = json.loads(Path(path_or_dict).read_text())
        bones = {}
        for b in d["bones"]:
            bones[b["name"]] = Bone(b["name"], b.get("parent"), _m4(b["matrix_local"]),
                                    float(b["length"]), bool(b.get("deform", True)))
        order = _topo_order(bones)
        conv = d["conventions"]
        lms = {}
        for n, l in d.get("landmarks", {}).items():
            lms[n] = Landmark(n, l["bone"], np.asarray(l["local"], float),
                              bool(l.get("estimated", True)), l.get("note", ""))
        return cls(d["name"], bones, order, np.asarray(conv["forward"], float),
                   np.asarray(conv["up"], float), conv["right_suffix"], conv["left_suffix"],
                   lms, d.get("meta", {}))

    def to_profile(self) -> dict:
        return {
            "name": self.name,
            "conventions": {"forward": self.forward.tolist(), "up": self.up.tolist(),
                            "right_suffix": self.right_suffix, "left_suffix": self.left_suffix},
            "bones": [{"name": b.name, "parent": b.parent, "deform": b.deform,
                       "length": b.length, "matrix_local": b.rest.tolist()}
                      for b in (self.bones[n] for n in self.order)],
            "landmarks": {n: {"bone": l.bone, "local": l.local.tolist(),
                              "estimated": l.estimated, "note": l.note}
                          for n, l in self.landmarks.items()},
            "meta": self.meta,
        }

    # ------------------------------------------------------------- helpers
    def side_bone(self, base: str, side: str) -> str:
        """``side_bone('upperarm', 'R')`` -> the bone on the anatomical right."""
        suf = self.right_suffix if side.upper().startswith("R") else self.left_suffix
        return base + suf

    @property
    def anatomical_right(self) -> np.ndarray:
        r = np.cross(self.forward, self.up)
        return r / np.linalg.norm(r)

    def check_side_labels(self) -> dict:
        """Audit: are the side suffixes on the anatomical side the profile says?"""
        right = self.anatomical_right
        out = {"anatomical_right_axis": right.tolist(), "pairs": [], "consistent": True}
        for n, b in self.bones.items():
            if not n.endswith(self.right_suffix):
                continue
            other = n[: -len(self.right_suffix)] + self.left_suffix
            if other not in self.bones:
                continue
            dr = float(np.dot(b.head, right))
            dl = float(np.dot(self.bones[other].head, right))
            ok = dr > dl
            out["pairs"].append({"right": n, "left": other, "right_offset": dr, "left_offset": dl, "ok": ok})
            out["consistent"] &= ok
        return out

    # ------------------------------------------------------------ kinematics
    def rest_pose(self) -> dict[str, np.ndarray]:
        return {n: self.bones[n].rest.copy() for n in self.order}

    def fk(self, basis: dict[str, np.ndarray], root_offset: np.ndarray | None = None) -> dict[str, np.ndarray]:
        """Armature-space pose matrices from per-bone basis matrices.

        ``basis[name]`` is a 3x3 rotation or a 4x4 matrix (Blender's pose-bone
        ``matrix_basis``); missing bones are identity.
        """
        pose: dict[str, np.ndarray] = {}
        for n in self.order:
            b = self.bones[n]
            B = np.eye(4)
            if n in basis:
                m = np.asarray(basis[n], float)
                if m.shape == (3, 3):
                    B[:3, :3] = m
                else:
                    B = m
            if b.parent is None:
                P = b.rest @ B
                if root_offset is not None:
                    P = P.copy()
                    P[:3, 3] += root_offset
            else:
                pb = self.bones[b.parent]
                P = pose[b.parent] @ np.linalg.inv(pb.rest) @ b.rest @ B
            pose[n] = P
        return pose

    def basis_for_world_rotation(self, name: str, pose_parent: np.ndarray | None,
                                 world_rot: np.ndarray) -> np.ndarray:
        """The 3x3 basis that gives bone ``name`` the armature-space orientation ``world_rot``."""
        b = self.bones[name]
        if b.parent is None:
            parent_term = np.eye(3)
        else:
            pr = self.bones[b.parent].rest[:3, :3]
            parent_term = pr @ pose_parent[:3, :3].T
        return b.rest[:3, :3].T @ parent_term @ world_rot

    def landmark_world(self, pose: dict[str, np.ndarray], name: str) -> np.ndarray:
        lm = self.landmarks[name]
        P = pose[lm.bone]
        return P[:3, :3] @ lm.local + P[:3, 3]

    def landmark_local_from_world(self, name: str, bone: str, world: np.ndarray,
                                  estimated: bool = True, note: str = "") -> Landmark:
        R = self.bones[bone].rest
        local = R[:3, :3].T @ (np.asarray(world, float) - R[:3, 3])
        lm = Landmark(name, bone, local, estimated, note)
        self.landmarks[name] = lm
        return lm


def _topo_order(bones: dict[str, Bone]) -> list[str]:
    order, seen = [], set()

    def visit(n, stack=()):
        if n in seen:
            return
        if n in stack:
            raise ValueError(f"bone cycle at {n}")
        p = bones[n].parent
        if p is not None:
            if p not in bones:
                raise ValueError(f"bone {n} has missing parent {p}")
            visit(p, stack + (n,))
        seen.add(n)
        order.append(n)

    for n in bones:
        visit(n)
    return order


def head(pose: dict[str, np.ndarray], name: str) -> np.ndarray:
    return pose[name][:3, 3].copy()


def bone_axis(pose: dict[str, np.ndarray], name: str, axis: int = 1) -> np.ndarray:
    return pose[name][:3, axis].copy()
