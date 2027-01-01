"""Portable deformation evaluator: skeleton + rig helpers + shape keys + skinning, without Blender.

A :class:`ModelPackage` is what ``tools/extract_model_blender.py`` writes. This module
evaluates it with Blender's own semantics so that every deformation layer can be measured
on its own, on any computer with Python + numpy:

    rest mesh -> static keys -> engine skeleton -> armature only -> rig constraints
    -> rig-driven helper bones -> existing correctives -> engine tissue layer

``tests/test_deform.py`` pins the maths on synthetic rigs; ``tools/blender_reference.py``
compares every vertex of every frame with Blender's evaluated mesh for a real package.

Bone ownership (section 6 of the v0.3 brief) is explicit here: a pose is assembled from
*engine* bones first, then *model* helpers (drivers, constraints) are evaluated on top,
exactly once, in dependency order. Nothing is silently skipped: :meth:`RigEvaluator.pose`
returns which owner produced each bone.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from .rotations import axis_angle, slerp, to_quat_wxyz
from .skeleton import Bone, Skeleton, _topo_order

FORMAT = "hgpt.model_package/1"


# ------------------------------------------------------------------ package
class MeshData:
    """One skinned mesh: Basis vertices, polygons, triangles, weights and shape keys."""

    def __init__(self, rec: dict, arrays, deform_bones: set[str], bone_index: dict[str, int]):
        p = f"m{rec['index']}_"
        self.rec, self.name, self.role = rec, rec["name"], rec.get("role", "body")
        self.co = np.asarray(arrays[p + "co"], float)
        self.n = len(self.co)
        self.loop_v = np.asarray(arrays[p + "loop_v"])
        self.poly_start = np.asarray(arrays[p + "poly_start"])
        self.poly_total = np.asarray(arrays[p + "poly_total"])
        self.poly_smooth = np.asarray(arrays[p + "poly_smooth"])
        self.poly_mat = np.asarray(arrays[p + "poly_mat"])
        self.uv = np.asarray(arrays[p + "uv"]) if p + "uv" in arrays else None
        self.corner_normals = np.asarray(arrays[p + "corner_normals"]) if p + "corner_normals" in arrays else None
        self.own_light = bool(rec.get("own_light")) and self.corner_normals is not None     # the piece brings its light directions on purpose
        self.tris, self.tri_loops, self.tri_poly = triangulate(self.co, self.loop_v, self.poly_start, self.poly_total)
        self.edges = polygon_edges(self.loop_v, self.poly_start, self.poly_total)
        self.groups = rec["vertex_groups"]
        self._raw = (np.asarray(arrays[p + "w_start"]), np.asarray(arrays[p + "w_group"]), np.asarray(arrays[p + "w_val"]))
        self._set_weights(arrays[p + "w_start"], arrays[p + "w_group"], arrays[p + "w_val"], deform_bones, bone_index)
        self.keys = []
        ks = rec.get("shape_keys")
        if ks:
            for j, b in enumerate(ks["blocks"]):
                if j == 0:
                    continue
                self.keys.append({"name": b["name"], "value": b["value"], "mute": b["mute"], "min": b["min"], "max": b["max"],
                                  "vertex_group": b["vertex_group"], "index": np.asarray(arrays[f"{p}k{j}_i"]),
                                  "delta": np.asarray(arrays[f"{p}k{j}_d"], float)})
        self.key_drivers = {}
        if ks:
            for d in ks["drivers"]:
                self.key_drivers[d["data_path"].split('"')[1]] = d
        self.key_action = ks["action"] if ks else None

    def _set_weights(self, start, group, val, deform_bones, bone_index):
        gmap = np.array([bone_index[g] if g in deform_bones else -1 for g in self.groups] or [-1])
        b = gmap[group]
        rows = np.repeat(np.arange(self.n), np.diff(start))
        keep = (b >= 0) & (val > 0)
        rows, b, w = rows[keep], b[keep], np.asarray(val)[keep]
        cnt = np.bincount(rows, minlength=self.n)
        k = max(int(cnt.max()) if len(cnt) else 1, 1)
        self.w_bone = np.zeros((self.n, k), np.int32)
        self.w = np.zeros((self.n, k))
        slot = np.arange(len(rows)) - np.repeat(np.concatenate([[0], np.cumsum(cnt)[:-1]]), cnt)
        self.w_bone[rows, slot] = b
        self.w[rows, slot] = w
        s = self.w.sum(axis=1)
        self.unweighted = s <= 1e-4                      # Blender leaves these where they are
        self.w = self.w / np.where(self.unweighted, 1.0, s)[:, None]

    def replace_weights(self, i, bone, w):
        """Other bone weights for some vertices (a repair kept beside the package)."""
        k = max(self.w.shape[1], w.shape[1])
        pad = lambda a: np.pad(a, ((0, 0), (0, k - a.shape[1])))
        self.w_bone, self.w = pad(self.w_bone), pad(self.w)
        self.w_bone[i], self.w[i] = pad(np.asarray(bone, np.int32)), pad(np.asarray(w, float))
        self.unweighted[i] = False

    def dominant_bone(self):
        """Index of the strongest deform bone per vertex (-1 where unweighted)."""
        j = self.w.argmax(axis=1)
        b = self.w_bone[np.arange(self.n), j]
        return np.where(self.unweighted, -1, b)

    def group_weight(self, name) -> np.ndarray:
        """Weight of one vertex group per vertex (0 where a vertex is not in the group)."""
        start, group, val = self._raw
        out = np.zeros(self.n)
        rows = np.repeat(np.arange(self.n), np.diff(start))
        m = group == self.groups.index(name)
        out[rows[m]] = np.asarray(val, float)[m]
        return out

    def hidden_vertices(self) -> np.ndarray:
        """Vertices the model's own mask modifiers remove (skin that lies under clothing)."""
        out = np.zeros(self.n, bool)
        for q in self.rec["modifiers"]:
            if q["type"] != "MASK" or not q.get("show_viewport", True):
                continue
            s = q.get("settings", q)
            if s.get("mode", "VERTEX_GROUP") != "VERTEX_GROUP" or s.get("vertex_group") not in self.groups:
                continue
            inside = self.group_weight(s["vertex_group"]) > s.get("threshold", 0.0)
            out |= inside if s.get("invert_vertex_group", False) else ~inside
        return out

    def with_keys(self, values: dict[str, float]) -> np.ndarray:
        """Rest-space vertices with shape keys applied (relative keys)."""
        co = self.co.copy()
        for k in self.keys:
            v = values.get(k["name"], 0.0)
            if k["mute"] or abs(v) < 1e-12 or not len(k["index"]):
                continue
            co[k["index"]] += v * k["delta"]
        return co


class ModelPackage:
    def __init__(self, path):
        path = Path(path)
        self.path = path
        self.meta = json.loads((path / "package.json").read_text())
        if self.meta["format"] != FORMAT:
            raise ValueError(f"unsupported package format {self.meta['format']!r}")
        self.arrays = np.load(path / "package.npz")
        bones = {b["name"]: Bone(b["name"], b["parent"], np.asarray(b["matrix_local"], float), float(b["length"]), bool(b["deform"]))
                 for b in self.meta["bones"]}
        self.bones = bones
        self.order = _topo_order(bones)
        self.bone_index = {n: i for i, n in enumerate(self.order)}
        self.bone_rec = {b["name"]: b for b in self.meta["bones"]}
        deform = {n for n, b in bones.items() if b.deform}
        self.meshes = [MeshData(r, self.arrays, deform, self.bone_index) for r in self.meta["meshes"]]
        self.repairs = None                                  # static repair of a source defect (hgpt_engine/repair.py), kept outside the source
        f = path / "repairs.npz"
        if f.exists():
            z = np.load(f)
            self.repairs = json.loads(str(z["meta"]))
            self.mesh(self.repairs["mesh"]).keys.append({"name": self.repairs["name"], "value": 1.0, "mute": False, "min": 0.0, "max": 1.0,
                                                         "vertex_group": "", "index": z["index"], "delta": np.asarray(z["delta"], float)})
            if "w_index" in z:
                self.mesh(self.repairs["mesh"]).replace_weights(z["w_index"], z["w_bone"], z["w"])

    @property
    def body(self) -> MeshData:
        return next(m for m in self.meshes if m.role == "body")

    def mesh(self, name) -> MeshData:
        return next(m for m in self.meshes if m.name == name)

    def skeleton(self, profile) -> Skeleton:
        """The engine skeleton for this package (landmarks come from the profile / adapter)."""
        sk = Skeleton.from_profile(profile)
        for n, b in self.bones.items():
            if n in sk.bones and not np.allclose(sk.bones[n].rest, b.rest, atol=1e-6):
                raise ValueError(f"profile and package disagree on the rest matrix of {n}")
        return sk


def triangulate(co, loop_v, start, total):
    """Triangles, their loop indices and source polygon (quads split on the 0-2 diagonal unless it is concave)."""
    tris, loops, src = [], [], []
    for k in np.unique(total):
        sel = np.where(total == k)[0]
        base = start[sel][:, None]
        L = base + np.arange(k)[None, :]
        V = loop_v[L]
        if k == 3:
            tris.append(V)
            loops.append(L)
            src.append(sel)
        elif k == 4:
            a, b, c, d = (co[V[:, i]] for i in range(4))
            n1, n2 = np.cross(b - a, c - a), np.cross(c - a, d - a)
            flip = np.einsum("ij,ij->i", n1, n2) < 0
            i1 = np.where(flip[:, None], [[0, 1, 3]], [[0, 1, 2]])
            i2 = np.where(flip[:, None], [[1, 2, 3]], [[0, 2, 3]])
            r = np.arange(len(sel))[:, None]
            for ii in (i1, i2):
                tris.append(V[r, ii])
                loops.append(L[r, ii])
                src.append(sel)
        else:
            for j in range(1, k - 1):
                ii = [0, j, j + 1]
                tris.append(V[:, ii])
                loops.append(L[:, ii])
                src.append(sel)
    T, Lp, S = np.concatenate(tris), np.concatenate(loops), np.concatenate(src)
    o = np.argsort(S, kind="stable")
    return T[o].astype(np.int64), Lp[o].astype(np.int64), S[o]


def polygon_edges(loop_v, start, total):
    """Unique polygon edges (no triangulation diagonals), as in the source mesh."""
    npoly = len(start)
    poly = np.repeat(np.arange(npoly), total)
    pos = np.arange(len(loop_v)) if npoly and np.array_equal(start, np.concatenate([[0], np.cumsum(total)[:-1]])) \
        else np.concatenate([np.arange(s, s + t) for s, t in zip(start, total)])
    nxt = pos + 1
    last = start[poly] + total[poly] - 1
    nxt = np.where(pos == last, start[poly], nxt)
    e = np.sort(np.column_stack([loop_v[pos], loop_v[nxt]]), axis=1)
    return np.unique(e, axis=0).astype(np.int64)


# ------------------------------------------------------------- driver maths
def _clamp(x, lo=0.0, hi=1.0):
    return min(hi, max(lo, x))


def _smoothstep(a, b, x):
    if a == b:
        return 0.0 if x < a else 1.0
    t = _clamp((x - a) / (b - a))
    return t * t * (3 - 2 * t)


_NS = {k: getattr(math, k) for k in dir(math) if not k.startswith("_")}
_NS.update(min=min, max=max, abs=abs, round=round, clamp=_clamp, smoothstep=_smoothstep,
           lerp=lambda a, b, t: a + (b - a) * t, __builtins__={})


def _quat(m):
    q = np.array(to_quat_wxyz(_orthonormal(m[:3, :3])))
    return q


def _orthonormal(m):
    u, _, vt = np.linalg.svd(m)
    r = u @ vt
    if np.linalg.det(r) < 0:
        r = u @ np.diag([1, 1, -1]) @ vt
    return r


def rotation_difference(A, B) -> float:
    """Blender's ROTATION_DIFF driver variable: the angle between two orientations (radians, 0..pi)."""
    d = abs(float(np.dot(_quat(A), _quat(B))))
    ang = 2.0 * math.acos(min(1.0, d))
    return 2 * math.pi - ang if ang > math.pi else ang


def evaluate_driver(drv: dict, pose: dict[str, np.ndarray]) -> float:
    env = {}
    for v in drv["variables"]:
        t = v["targets"]
        if v["type"] == "ROTATION_DIFF":
            env[v["name"]] = rotation_difference(pose[t[0]["bone"]], pose[t[1]["bone"]])
        elif v["type"] == "LOC_DIFF":
            env[v["name"]] = float(np.linalg.norm(pose[t[0]["bone"]][:3, 3] - pose[t[1]["bone"]][:3, 3]))
        elif v["type"] == "TRANSFORMS":
            tt = t[0]["transform_type"]
            if t[0]["transform_space"] != "WORLD_SPACE" or not tt.startswith("LOC_"):
                raise NotImplementedError(f"driver variable {tt} in {t[0]['transform_space']}")
            env[v["name"]] = float(pose[t[0]["bone"]]["XYZ".index(tt[-1]), 3])
        else:
            raise NotImplementedError(f"driver variable type {v['type']}")
    if drv["type"] == "SCRIPTED":
        x = float(eval(compile(drv["expression"], "<driver>", "eval"), dict(_NS), env))  # noqa: S307 (own package files)
    elif drv["type"] in ("SUM", "AVERAGE", "MIN", "MAX"):
        vals = list(env.values())
        x = {"SUM": sum(vals), "AVERAGE": sum(vals) / max(len(vals), 1), "MIN": min(vals), "MAX": max(vals)}[drv["type"]]
    else:
        raise NotImplementedError(drv["type"])
    kf = drv.get("keyframes") or []
    if len(kf) >= 2 and kf != [[0.0, 0.0], [1.0, 1.0]]:
        xs, ys = zip(*kf)
        x = float(np.interp(x, xs, ys))
    return x


# ---------------------------------------------------------------- rig poses
class RigEvaluator:
    """Assembles complete bone poses: engine bones, then the model's own helpers."""

    HELPER_POLICIES = ("model", "rest", "constraints", "quaternion_bug_v0_2")

    def __init__(self, pkg: ModelPackage, helper_policy: str = "model", overrides=None):
        """``helper_policy``:

        * ``model``  rig drivers and constraints run exactly as authored;
        * ``rest``   helpers follow their parent rigidly (stage 4, "armature only");
        * ``constraints``  only the rig's constraints act, its drivers do not (stage 5);
        * ``quaternion_bug_v0_2``  reproduces the v0.2 bake, which put every bone into
          quaternion mode and so silently disabled Euler-rotation drivers (location
          drivers still ran). Kept only to re-measure the v0.2 baseline fairly.

        ``overrides``: {bone: callable(pose) -> 4x4 basis} for helpers the *engine* owns
        through a model adapter; the model's own drivers for those bones are not run.
        """
        if helper_policy not in self.HELPER_POLICIES:
            raise ValueError(helper_policy)
        self.pkg, self.policy = pkg, helper_policy
        self.overrides = overrides or {}
        self.key_overrides = {}                # {shape key: value} set by the adapter (e.g. a breath saved in the file)
        self.driven = {}
        for d in pkg.meta["bone_drivers"]:
            if d["data_path"].startswith("pose.bones"):
                bone = d["data_path"].split('"')[1]
                self.driven.setdefault(bone, []).append(d)
        self.constrained = {n: b["constraints"] for n, b in pkg.bone_rec.items() if b["constraints"]}
        self.helpers = set(self.driven) | set(self.constrained)
        self._rest_inv = {n: np.linalg.inv(b.rest) for n, b in pkg.bones.items()}
        self.eval_order = self._dependency_order()
        self.trunk = "spine_03" if "spine_03" in pkg.bones else None
        self.hanging = set()                   # every bone that rides on the chest
        for n in pkg.order:
            if pkg.bones[n].parent == self.trunk or pkg.bones[n].parent in self.hanging:
                self.hanging.add(n)

    # -- dependency order: parents, then driver / constraint targets
    def _dependency_order(self):
        deps = {n: ([b.parent] if b.parent else []) for n, b in self.pkg.bones.items()}
        for n, ds in self.driven.items():
            for d in ds:
                for v in d["variables"]:
                    deps[n] += [t["bone"] for t in v["targets"] if t["bone"]]
        for n, cs in self.constrained.items():
            deps[n] += [c["subtarget"] for c in cs if c["subtarget"]]
        out, state = [], {}

        def visit(n):
            if state.get(n) == 2:
                return
            if state.get(n) == 1:
                raise ValueError(f"dependency cycle at {n}")
            state[n] = 1
            for d in deps[n]:
                visit(d)
            state[n] = 2
            out.append(n)
        for n in self.pkg.order:
            visit(n)
        return out

    # -- a trunk that leans
    def trunk_motion(self, pose):
        """Movement of the chest from standing (4x4), or None while it stands."""
        if self.trunk is None:
            return None
        D = pose[self.trunk] @ self._rest_inv[self.trunk]
        return None if np.abs(D - np.eye(4)).max() < 1e-9 else D

    def on_the_trunk(self, basis):
        """The part of a pose that moves on the chest: arms, neck and head on a trunk that stands."""
        return {n: B for n, B in basis.items() if n in self.hanging}

    def still(self, pose):
        """The same pose seen from the chest: what hangs on it as if the trunk stood, everything else standing."""
        D = self.trunk_motion(pose)
        if D is None:
            return pose
        back = np.linalg.inv(D)
        return {n: back @ pose[n] if n in self.hanging else self.pkg.bones[n].rest for n in pose}

    def pose(self, basis: dict[str, np.ndarray], with_owner=False):
        """Armature-space matrices of ALL bones, helpers included.

        Helpers and shapes of the arms were made for a trunk that stands; some of them read heights in the room (on the female fixture every arm shape does),
        and would switch on by themselves as soon as the trunk leans. So the arms are always worked out on a standing trunk and then carried along with it."""
        P, owner = self._pose(basis)
        D = self.trunk_motion(P)
        if D is not None:
            Q, own = self._pose(self.on_the_trunk(basis))
            for n in self.hanging:
                P[n], owner[n] = D @ Q[n], own[n]
        return (P, owner) if with_owner else P

    def _pose(self, basis):
        P, owner = {}, {}
        bones = self.pkg.bones
        for n in self.eval_order:
            b = bones[n]
            A = b.rest if b.parent is None else P[b.parent] @ self._rest_inv[b.parent] @ b.rest
            B = _as4(basis.get(n))
            who = "engine" if n in basis else "rest"
            if n in self.overrides:
                B, who = _as4(self.overrides[n](P)), "engine_helper"
            elif n in self.driven and self.policy not in ("rest", "constraints"):
                B, who = self._driven_basis(n, B, P), "model_driver"
            M = A @ B
            if n in self.constrained and self.policy != "rest" and n not in self.overrides:
                for c in self.constrained[n]:
                    M = self._constraint(n, c, M, A, P)
                who = "model_constraint"
            P[n] = M
            owner[n] = who
        return P, owner

    def _driven_basis(self, n, B, P):
        rec = self.pkg.bone_rec[n]
        loc = B[:3, 3].copy()
        eul = np.zeros(3)
        rot_driven = False
        for d in self.driven[n]:
            prop = d["data_path"].rsplit(".", 1)[-1]
            val = evaluate_driver(d, P)
            if prop == "location":
                loc[d["array_index"]] = val
            elif prop == "rotation_euler":
                eul[d["array_index"]] = val
                rot_driven = True
            else:
                raise NotImplementedError(f"driver on {prop}")
        out = B.copy()
        out[:3, 3] = loc
        if rot_driven and self.policy != "quaternion_bug_v0_2":
            if rec["rotation_mode"] == "QUATERNION":
                pass                                   # Blender ignores rotation_euler in quaternion mode
            else:
                out[:3, :3] = euler_matrix(eul, rec["rotation_mode"])
        return out

    def _constraint(self, n, c, M, A, P):
        s = c["settings"]
        if s.get("mute"):
            return M
        inf = float(s.get("influence", 1.0))
        T = P[c["subtarget"]]
        if c["type"] == "DAMPED_TRACK":
            tb = self.pkg.bones[c["subtarget"]]
            tgt = T[:3, 3] + T[:3, 1] * tb.length * float(s.get("head_tail", 0.0))
            ax = {"TRACK_X": (1, 0, 0), "TRACK_Y": (0, 1, 0), "TRACK_Z": (0, 0, 1),
                  "TRACK_NEGATIVE_X": (-1, 0, 0), "TRACK_NEGATIVE_Y": (0, -1, 0), "TRACK_NEGATIVE_Z": (0, 0, -1)}[s["track_axis"]]
            cur = M[:3, :3] @ np.array(ax, float)
            v = tgt - M[:3, 3]
            new = M.copy()
            if np.linalg.norm(v) > 1e-9:
                new[:3, :3] = _between(cur, v) @ M[:3, :3]
        elif c["type"] == "COPY_ROTATION":
            if s.get("owner_space") != "LOCAL" or s.get("target_space") != "LOCAL" or s.get("mix_mode") != "REPLACE" \
                    or not (s.get("use_x") and s.get("use_y") and s.get("use_z")):
                raise NotImplementedError("COPY_ROTATION variant")
            tb = self.pkg.bones[c["subtarget"]]
            At = tb.rest if tb.parent is None else P[tb.parent] @ self._rest_inv[tb.parent] @ tb.rest
            local_t = np.linalg.inv(At) @ T
            local_o = np.linalg.inv(A) @ M
            new_l = local_o.copy()
            new_l[:3, :3] = _orthonormal(local_t[:3, :3])
            new = A @ new_l
        else:
            raise NotImplementedError(f"constraint {c['type']}")
        if inf >= 1.0:
            return new
        out = M.copy()
        out[:3, :3] = slerp(_orthonormal(M[:3, :3]), _orthonormal(new[:3, :3]), inf)
        out[:3, 3] = (1 - inf) * M[:3, 3] + inf * new[:3, 3]
        return out

    # -- shape keys ---------------------------------------------------------
    def static_values(self, mesh: MeshData) -> dict[str, float]:
        """Keys without a driver: part of the standing shape itself (static keys, adapter overrides, repairs)."""
        return {k["name"]: float(self.key_overrides.get(k["name"], k["value"])) for k in mesh.keys if k["name"] not in mesh.key_drivers}

    def key_values(self, mesh: MeshData, pose) -> dict[str, float]:
        out, whole = {}, pose
        seen = self.still(pose) if mesh.key_drivers else pose
        rides = {k: all(t["bone"] in self.hanging for v in d["variables"] for t in v["targets"] if t.get("bone")) for k, d in mesh.key_drivers.items()} if seen is not pose else {}
        for k in mesh.keys:
            d = mesh.key_drivers.get(k["name"])
            pose = seen if rides.get(k["name"]) else whole
            out[k["name"]] = float(self.key_overrides[k["name"]]) if k["name"] in self.key_overrides else \
                evaluate_driver(d, pose) if d else float(k["value"])
        return out


def _as4(B):
    if B is None:
        return np.eye(4)
    B = np.asarray(B, float)
    if B.shape == (3, 3):
        M = np.eye(4)
        M[:3, :3] = B
        return M
    return B


def _between(a, b):
    from .rotations import rotation_between
    return rotation_between(a, b)


def euler_matrix(e, order="XYZ"):
    """Blender Euler: order XYZ means R = Rz @ Ry @ Rx."""
    ax = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}
    R = np.eye(3)
    for ch in order:
        R = axis_angle(ax[ch], math.degrees(e["XYZ".index(ch)])) @ R if abs(e["XYZ".index(ch)]) > 0 else R
    return R


# ------------------------------------------------------------------ skinning
def skin_matrices(pkg: ModelPackage, pose) -> np.ndarray:
    """(bones, 3, 4) armature-space skinning matrices pose @ inv(rest), in package bone order."""
    out = np.empty((len(pkg.order), 3, 4))
    for i, n in enumerate(pkg.order):
        out[i] = (pose[n] @ np.linalg.inv(pkg.bones[n].rest))[:3]
    return out


def blend_matrices(mesh: MeshData, S: np.ndarray) -> np.ndarray:
    """Per-vertex blended 3x4 matrices (linear blend skinning)."""
    B = np.einsum("vk,vkij->vij", mesh.w, S[mesh.w_bone])
    if mesh.unweighted.any():
        B[mesh.unweighted] = np.eye(3, 4)
    return B


def bone_share(mesh: MeshData, pkg: ModelPackage, names) -> np.ndarray:
    """Per vertex: how much of its skin weight belongs to the named bones (0..1)."""
    ids = [pkg.bone_index[n] for n in names if n in pkg.bone_index]
    return np.where(np.isin(mesh.w_bone, ids), mesh.w, 0).sum(1)


def led_by(mesh: MeshData, pkg: ModelPackage, names) -> np.ndarray:
    """Per vertex: is the bone that pulls it most one of the named ones? Every vertex belongs to exactly one bone this way, also where several share it."""
    ids = [pkg.bone_index[n] for n in names if n in pkg.bone_index]
    w = np.asarray(mesh.w)
    return np.isin(np.asarray(mesh.w_bone)[np.arange(len(w)), w.argmax(1)], ids) & (w.max(1) > 0)


def apply(B: np.ndarray, co: np.ndarray) -> np.ndarray:
    return np.einsum("vij,vj->vi", B[:, :, :3], co) + B[:, :, 3]


def rest_delta(B: np.ndarray, target: np.ndarray, base: np.ndarray, cond_max=25.0):
    """Rest-space offsets d with B (base + d) = target; regularised where the blend is near-singular.

    Returns (delta, condition). A linear blend of strongly rotated bones can collapse
    (condition -> infinity); there the pseudo-inverse is limited so the correction stays bounded,
    and the caller can see from ``condition`` where the skin weights themselves are the problem.
    """
    U, s, Vt = np.linalg.svd(B[:, :, :3])
    cond = s[:, 0] / np.maximum(s[:, 2], 1e-12)
    smin = s[:, :1] / cond_max
    inv = 1.0 / np.maximum(s, smin)
    r = target - B[:, :, 3]
    x = np.einsum("vij,vj->vi", U.transpose(0, 2, 1), r) * inv
    return np.einsum("vji,vj->vi", Vt, x) - base, cond
