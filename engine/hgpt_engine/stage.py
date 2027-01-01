"""One place that turns (model package, motion, solved flesh) into surfaces, whatever the version.

Every report, picture and export asks a :class:`Stage` for the geometry of a frame, so v0.2, v0.3 and each
single deformation layer are always measured with the same code, cameras and definitions.
"""
from __future__ import annotations

from contextlib import contextmanager

import numpy as np

from .adapter import load_config, thorax_of
from .carrier import Carrier
from .deform import ModelPackage, RigEvaluator, apply, blend_matrices, skin_matrices
from .meshops import vertex_normals
from .ownership import make_evaluator
from .regions import RegionMap
from .skeleton import Skeleton
from .skeleton_checks import interpolate_basis, motion_bases


class Stage:
    """``keys``: 'model' = the model's own corrective keys act, 'none' = plain skinning of the standing shape
    (static keys stay: they are the standing shape).

    ``followers``: 'engine' = helpers that repeat an engine bone are driven once, by the engine (v0.3);
    'model' = the model's own drivers move them (as the model was authored);
    'v02'   = as the v0.2 bake left them: moved by their drivers, but their rotation was lost;
    'constraints' = only the rig's constraints move helpers; 'rest' = helpers simply follow their parent.
    ``runtime``: the exported form (runtime.Runtime); meshes it holds are evaluated exactly as a player shows them.
    ``carrier``: skin of trunk, neck and head follows the bones under it, not the shoulder's (v0.4, see :mod:`carrier`).
    ``recorded``, ``recorded_rest``: surfaces recorded elsewhere, frame by frame and standing; they replace the engine's own.
    ``hidden``: which skin lies under clothes: 'adapter' = the groups named in the adapter, 'model' = what the masks of the model's own file hide.
    """

    def __init__(self, package, motion=None, config=None, profile=None, tissue=None, keys="model", followers="engine", runtime=None, recorded=None, hands=None, garments=None, carrier=False, recorded_rest=None, hidden="adapter"):
        self.pkg = package if isinstance(package, ModelPackage) else ModelPackage(package)
        self.cfg = load_config(config) if isinstance(config, str) else config
        self.sk = Skeleton.from_profile(profile) if isinstance(profile, (str, bytes)) or hasattr(profile, "__fspath__") else profile
        self.motion, self.tissue, self.keys, self.runtime = motion, tissue, keys, runtime
        self.bases = motion_bases(motion) if motion is not None else [{}]
        self.n = len(self.bases)
        self.followers = followers
        if followers not in ("engine", "model", "v02", "constraints", "rest"):
            raise ValueError(followers)
        self.ev = make_evaluator(self.pkg, self.cfg) if followers == "engine" and self.cfg else \
            RigEvaluator(self.pkg, {"v02": "quaternion_bug_v0_2", "rest": "rest", "constraints": "constraints"}.get(followers, "model"))
        self.ev.key_overrides = dict((self.cfg or {}).get("key_overrides", {}))
        self.hands = hands                      # HandShapes: the closed hands
        self.garments = garments                # GarmentResult: clothes kept outside the moving skin
        if carrier and (tissue is None or set(tissue.side) != {"R", "L"}):
            raise ValueError("the trunk carrier needs the solved flesh of both sides")
        self.carrier = Carrier(self.pkg, self.ev, self.sk, self.cfg, lambda m: tissue.share(m, self.body.name), turn=(motion or {}).get("forearm_turn")) if carrier else None
        self.recorded = recorded or {}          # {mesh name: (frames, vertices, 3)} geometry recorded elsewhere (e.g. by Blender)
        self.recorded_rest = recorded_rest or {}
        self.laid = {}                                           # hair that is laid aside because the head lies on something: mesh name -> turn (4x4, standing model)
        if hidden not in ("adapter", "model"):
            raise ValueError(hidden)
        self.hidden = hidden
        self._last = (None, None)
        self._ride, self._band = {}, None

    @property
    def body(self):
        return self.pkg.body

    # ------------------------------------------------------------------ skeleton
    def basis(self, t):
        a = int(np.floor(t))
        u = t - a
        return self.bases[a] if u < 1e-9 else interpolate_basis(self.bases[a], self.bases[a + 1], u)

    def pose(self, t):
        if self._last[0] == t:
            return self._last[1]
        P = self.ev.pose(self.basis(t))
        self._last = (t, P)
        return P

    # ------------------------------------------------------------------ surfaces
    def visible_tris(self, mesh=None, fitted_too=True):
        """Triangle indices that are shown: skin under clothing is left out with the model's own vertex groups, and under fitted garments where cloth
        covers it in every pose (``fitted_too=False``: only the first of the two)."""
        m = mesh or self.body
        if self.hidden == "model":
            return np.where(~m.hidden_vertices()[m.tris].any(axis=1))[0]
        belongs, worn = (self.cfg or {}).get("garment_hides", {}), {q.name for q in self.pkg.meshes}
        g = [q for q in (self.cfg or {}).get("hidden_under_garments", []) if q in m.groups and not any(v == q and n not in worn for n, v in belongs.items())]
        fitted = self.garments is not None and m.name == self.body.name
        if fitted:                                               # recomputed over every pose of the exercise
            g = [q for q in g if q not in [belongs.get(n) for n in self.garments.names]]
        if not g and not fitted:
            return np.arange(len(m.tris))
        hid = np.any([m.group_weight(q) > 0 for q in g], axis=0) if g else np.zeros(m.n, bool)
        out = hid[m.tris].any(axis=1)
        if fitted and fitted_too:                                # only what lies under the cloth with all its corners: beside a narrow strap a long triangle would leave a hole
            under = np.zeros(m.n, bool)
            under[self.garments.hide] = True
            out |= under[m.tris].all(axis=1)
        return np.where(~out)[0]

    def weighted(self, mesh):
        """The mesh with the bone weights that are in use."""
        return mesh if self.carrier is None else self.carrier.of(mesh)["mesh"]

    def matrices(self, mesh, t):
        return blend_matrices(self.weighted(mesh), skin_matrices(self.pkg, self.pose(t)))

    @contextmanager
    def without(self, names):
        """Inside the block the played surfaces do without these named signs of life; yields the names that are really left out."""
        meshes = list(self.runtime.meshes.values()) if self.runtime is not None else []
        try:
            yield sorted({q for m in meshes for q in m.leave_out(names)})
        finally:
            for m in meshes:
                m.leave_out()

    def rest(self, mesh=None):
        """The standing surface: resting skeleton, keys as they evaluate there."""
        m = mesh or self.body
        if m.name in self.recorded_rest:
            return np.array(self.recorded_rest[m.name], float)
        v = self.ev.key_values(m, self.ev.pose({})) if self.keys == "model" else self.ev.static_values(m)
        return apply(blend_matrices(m, skin_matrices(self.pkg, self.ev.pose({}))), m.with_keys(v))

    def positions(self, t, mesh=None):
        m = mesh or self.body
        if m.name in self.laid and not (self.runtime is not None and m.name in self.runtime.meshes):
            M = self.pose(t)["head"] @ np.linalg.inv(self.pkg.bones["head"].rest) @ self.laid[m.name]
            return self.rest(m) @ M[:3, :3].T + M[:3, 3]
        if m.name in self.recorded:
            R = self.recorded[m.name]
            a = int(np.floor(t))
            u = t - a
            return R[a].astype(float) if u < 1e-9 else R[a] * (1 - u) + R[a + 1] * u
        if self.runtime is not None and m.name in self.runtime.meshes:
            return self.runtime.meshes[m.name].positions(t, skin_matrices(self.pkg, self.pose(t)))
        if self.garments is not None and m.name in self.garments.names:
            return self.garments.positions(m.name, t)
        if self.carrier is not None:
            X = self.carrier.positions(m, self.pose(t), self.keys == "model")
        else:
            X = apply(self.matrices(m, t), m.with_keys(self.ev.key_values(m, self.pose(t)) if self.keys == "model" else self.ev.static_values(m)))
        if self.tissue is not None:
            u, on = t - int(np.floor(t)), self.carried(m, t)
            if u < 1e-9:
                X = self.tissue.blend(m.name, self.body.name, X, int(t), on)
            else:
                a = int(np.floor(t))
                X = self.tissue.blend(m.name, self.body.name, X, a, on) * (1 - u) + self.tissue.blend(m.name, self.body.name, X, a + 1, on) * u
        if self.hands is not None:
            X = self.hands.blend(m.name, self.body.name, X, self.pose(t))
        return X

    def carried(self, mesh, t):
        """Movement (3x4 per vertex) that takes a surface solved on a standing trunk along when the trunk moves, None while it stands.

        Everything that hangs on the chest goes with the chest. Skin further down goes over into the movement of loins and pelvis when the back bends
        (:meth:`_riding`). (The blended poses themselves must not be compared: skin that hangs half on a raised arm and half on the chest is squashed flat by
        blending, and a squashed movement cannot be undone.)"""
        pose = self.pose(t)
        D = self.ev.trunk_motion(pose)
        if D is None:
            return None
        low, W = self._riding(mesh)
        ways = np.stack([(pose[n] @ np.linalg.inv(self.pkg.bones[n].rest) - D)[:3] for n in low]) if low else np.zeros((0, 3, 4))
        return D[:3] + np.einsum("vk,kij->vij", W, ways)

    def _riding(self, mesh):
        """(bones below the chest, share of each per vertex): how much of a solved surface follows them instead of the chest.

        At the lower border of the solved skin these are the model's own weights, so that it meets the skin beside it. From there up to the end of the breastbone
        they fade out: skin over the ribs goes with the ribs. Otherwise the two walls of the armpit, one with the weights of the loins and one with those
        of the arm, would drift apart when the chest leans."""
        if mesh.name not in self._ride:
            low, W = self._below_the_chest(mesh)
            band = self._rib_band()
            if band is not None:
                u = np.clip((self.rest(mesh)[:, 2] - band[0]) / (band[1] - band[0]), 0, 1)
                W = W * (1 - u * u * (3 - 2 * u))[:, None]
            self._ride[mesh.name] = low, W
        return self._ride[mesh.name]

    def _below_the_chest(self, mesh):
        low = [n for n in self.pkg.order if n not in self.ev.hanging and n != self.ev.trunk]
        col = np.full(len(self.pkg.order), -1)
        col[[self.pkg.bone_index[n] for n in low]] = np.arange(len(low))
        m = self.weighted(mesh)
        W, k = np.zeros((m.n, len(low))), col[m.w_bone]
        r, c = np.where((k >= 0) & (m.w > 0))
        np.add.at(W, (r, k[r, c]), m.w[r, c])
        return low, W

    def _rib_band(self):
        """Standing heights between which solved skin of the trunk stops following the loins, or None when the model has no landmarks."""
        if self.sk is None or self.tissue is None or "PX" not in self.sk.landmarks:
            return None
        if self._band is None:
            end, z = float(self.sk.landmark_world(self.sk.fk({}), "PX")[2]), self.rest()[:, 2]
            low = self._below_the_chest(self.body)[1].sum(1) > 0.5
            edge = np.concatenate([z[r["idx"][(r["w"] > 0) & (r["w"] < 0.999) & low[r["idx"]]]] for r in self.tissue.side.values()])
            edge = edge[edge < end]                              # where the solved skin of the trunk hands over to the rig's
            lo = float(edge.max()) if len(edge) else end - 0.12
            self._band = lo, max(end + 0.02, lo + 0.06)
        return self._band

    def normals(self, t, mesh=None):
        """Surface normals as they are shown: the exported ones when there is an exported form, else from the geometry."""
        m = mesh or self.body
        if self.runtime is not None and m.name in self.runtime.meshes and m.name not in self.recorded:
            return self.runtime.meshes[m.name].normals(t, skin_matrices(self.pkg, self.pose(t)))
        return vertex_normals(self.positions(t, m), m.tris)

    def regions(self):
        if not hasattr(self, "_regions"):
            i = self.body.dominant_bone()
            dom = [self.pkg.order[k] if k >= 0 else "" for k in i]
            self._regions = RegionMap(self.sk, thorax_of(self.sk), self.body.with_keys(self.ev.static_values(self.body)), self.body.tris, dom)
        return self._regions
