"""A few moments of a case, measured again: on one layer alone (see :mod:`causes`) or after a small known change (see :mod:`uncertainty`).

A finding names a check, a side and a frame. To look into it, the same check runs once more, on that moment only. ``still`` shapes such a moment
like a complete, very short exercise, so that no check needs a second version of itself.
"""
from __future__ import annotations

import copy

import numpy as np

from .coverage import FULL
from .stage import Stage

SURFACE = ("skin", "armpit", "shape", "transfer", "smooth", "hand", "equipment", "grip")
STANDING = ("skin.standing_unchanged", "hand.thumb_root", "hand.thumb_pad")          # read from the standing model


class Still(Stage):
    """A few moments of one layer, shaped like a Stage."""

    def when(self, t):
        return self.at[min(int(t), len(self.at) - 1)]

    def basis(self, t):
        return self.layer.basis(self.when(t))

    def pose(self, t):
        return self.layer.pose(self.when(t))

    def positions(self, t, mesh=None):
        return self.layer.positions(self.when(t), mesh)

    def matrices(self, mesh, t):
        return self.layer.matrices(mesh, self.when(t))


def variant(stage, **change):
    """The same stage with something about it changed; nothing that was measured on the old one is kept."""
    v = copy.copy(stage)
    v.__dict__.pop("_moments", None)
    v._last = (None, None)
    for k, x in change.items():
        setattr(v, k, x)
    return v


def still(stage, times):
    s = variant(stage)
    s.__class__, s.layer, s.at, s.n = Still, stage, [float(t) for t in times], len(times)
    if stage.motion is not None and "equipment" in stage.motion and all(t.is_integer() for t in s.at):
        s.motion = short(stage.motion, [int(t) for t in s.at])
    return s


def short(motion, frames):
    """The motion file of these whole frames only."""
    pick = lambda v: [v[k] for k in frames]
    out = {**motion, "frame_count": len(frames), "equipment": {s: {**e, "frames": pick(e["frames"])} for s, e in motion["equipment"].items()}}
    for k in ("frames", "solver"):
        if isinstance(motion.get(k), list) and len(motion[k]) > max(frames):
            out[k] = pick(motion[k])
    return out


def kind_of(row):
    """Which check has to run again for this row; None for rows that no surface takes part in, or that are read from the standing model."""
    k = row["id"].split(".")[0]
    if k not in SURFACE or row["id"] in STANDING or row.get("frame") is None:
        return None
    return {"grip": "equipment", "hand": "hands"}.get(k, k)


def moments_of(row, n):
    """The moments that this row needs: a change is only seen beside its neighbours, hands and dumbbells are kept for whole frames."""
    f = float(row["frame"])
    if row["id"].startswith("smooth.") or row["id"] in ("armpit.jump", "equipment.slip"):
        a = int(np.clip(np.floor(f), 1, n - 2))
        at = tuple(float(x) for x in range(max(a - 2, 0), min(a + 3, n)))
        return (0.0, *at) if row["id"] == "equipment.slip" else at
    if kind_of(row) in ("hands", "equipment"):
        f = float(np.floor(f))
    return (f, f)


def standing_surface(stage):
    from .mesh_checks import SurfaceContext
    b = stage.body
    return SurfaceContext(stage.rest(), b.tris, b.edges, stage.regions(), b.name)


def measure(kind, s, surface=None):
    """The rows of one kind of check for a few moments. ``surface``: the prepared standing surface for the skin check."""
    kw = dict(mode=FULL, subframes=0)
    if kind == "armpit":
        from .axilla import check_armpit
        cl = check_armpit(s, workers=1, **kw)
    elif kind == "shape":
        from .shape_checks import check_shape
        cl = check_shape(s, workers=1, **kw)
    elif kind == "transfer":
        from .transfer_checks import check_transfer
        cl = check_transfer(s, workers=1, **kw)
    elif kind == "smooth":
        from .smooth_checks import check_smooth
        cl = check_smooth(s, FULL)
    elif kind == "face":
        from .face_checks import check_face
        cl = check_face(s, FULL)
    elif kind == "hands":
        from .hand_checks import check_hands
        cl = check_hands(s, s.motion, workers=1, **kw)
    elif kind == "equipment":
        from .equipment_checks import check_equipment
        cl = check_equipment(s, s.motion, **kw)
    else:
        from .mesh_checks import check_surface
        cl = check_surface(surface or standing_surface(s), s.positions, s.n, None, workers=1, **kw)
    return cl[0].rows


def readings(kind, s, surface=None):
    """{(id, side): (level, value)} of :func:`measure`."""
    return {(r["id"], r["side"]): (r["level"], r["value"]) for r in measure(kind, s, surface)}
