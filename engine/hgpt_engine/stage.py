"""One place that turns (model package, motion, solved flesh) into surfaces, whatever the version.

Every report, picture and export asks a :class:`Stage` for the geometry of a frame, so v0.2, v0.3 and each
single deformation layer are always measured with the same code, cameras and definitions.
"""
from __future__ import annotations

import numpy as np

from .adapter import load_config, thorax_of
from .deform import ModelPackage, RigEvaluator, apply, blend_matrices, skin_matrices
from .ownership import make_evaluator
from .regions import RegionMap
from .skeleton import Skeleton
from .skeleton_checks import interpolate_basis, motion_bases


class Stage:
    """``keys``: 'model' = the model's own corrective keys act, 'none' = plain skinning.

    ``followers``: 'engine' = helpers that repeat an engine bone are driven once, by the engine (v0.3);
    'model' = the model's own drivers move them (as the model was authored);
    'v02'   = as the v0.2 bake left them: moved by their drivers, but their rotation was lost;
    'rest'  = helpers simply follow their parent.
    ``layer``: {mesh name: RuntimeLayer} replaces keys and flesh by the exported runtime shapes.
    """

    def __init__(self, package, motion=None, config=None, profile=None, tissue=None, keys="model", followers="engine", layer=None, recorded=None):
        self.pkg = package if isinstance(package, ModelPackage) else ModelPackage(package)
        self.cfg = load_config(config) if isinstance(config, str) else config
        self.sk = Skeleton.from_profile(profile) if isinstance(profile, (str, bytes)) or hasattr(profile, "__fspath__") else profile
        self.motion, self.tissue, self.keys, self.layer = motion, tissue, keys, layer
        self.bases = motion_bases(motion) if motion is not None else [{}]
        self.n = len(self.bases)
        self.followers = followers
        if followers not in ("engine", "model", "v02", "rest"):
            raise ValueError(followers)
        self.ev = make_evaluator(self.pkg, self.cfg) if followers == "engine" and self.cfg else \
            RigEvaluator(self.pkg, {"v02": "quaternion_bug_v0_2", "rest": "rest"}.get(followers, "model"))
        self.ev.key_overrides = dict((self.cfg or {}).get("key_overrides", {}))
        self.recorded = recorded or {}          # {mesh name: (frames, vertices, 3)} geometry recorded elsewhere (e.g. by Blender)
        self._last = (None, None)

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
    def visible_tris(self, mesh=None):
        """Triangle indices that are shown: skin under clothing is left out with the model's own vertex groups."""
        m = mesh or self.body
        g = [q for q in (self.cfg or {}).get("hidden_under_garments", []) if q in m.groups]
        if not g:
            return np.arange(len(m.tris))
        hid = np.any([m.group_weight(q) > 0 for q in g], axis=0)
        return np.where(~hid[m.tris].any(axis=1))[0]

    def matrices(self, mesh, t):
        return blend_matrices(mesh, skin_matrices(self.pkg, self.pose(t)))

    def rest(self, mesh=None):
        """The standing surface: resting skeleton, keys as they evaluate there."""
        m = mesh or self.body
        v = self.ev.key_values(m, self.ev.pose({})) if self.keys == "model" else {}
        return apply(blend_matrices(m, skin_matrices(self.pkg, self.ev.pose({}))), m.with_keys(v))

    def positions(self, t, mesh=None):
        m = mesh or self.body
        if m.name in self.recorded:
            R = self.recorded[m.name]
            a = int(np.floor(t))
            u = t - a
            return R[a].astype(float) if u < 1e-9 else R[a] * (1 - u) + R[a + 1] * u
        B = self.matrices(m, t)
        if self.layer is not None:
            L = self.layer.get(m.name)
            return apply(B, m.with_keys({}) + (L.delta(t, m.n) if L is not None else 0))
        X = apply(B, m.with_keys(self.ev.key_values(m, self.pose(t)) if self.keys == "model" else {}))
        if self.tissue is not None:
            u = t - int(np.floor(t))
            if u < 1e-9:
                X = self.tissue.blend(m.name, self.body.name, X, int(t))
            else:
                a = int(np.floor(t))
                X = self.tissue.blend(m.name, self.body.name, X, a) * (1 - u) + self.tissue.blend(m.name, self.body.name, X, a + 1) * u
        return X

    def regions(self):
        if not hasattr(self, "_regions"):
            i = self.body.dominant_bone()
            dom = [self.pkg.order[k] if k >= 0 else "" for k in i]
            self._regions = RegionMap(self.sk, thorax_of(self.sk), self.body.with_keys({}), self.body.tris, dom)
        return self._regions
