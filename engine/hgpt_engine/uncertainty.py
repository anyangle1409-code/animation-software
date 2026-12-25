"""How far a measured value may be off: the same measurement at the same moment, repeated after small known changes.

The surface of a model is known exactly, but what is measured on it also depends on things that are not: where the landmarks were put, how close
the played surface is to the solved one, and whether the worst moment lies between two that were examined. Every repeat changes these a little:

    landmarks   each one moved by ``LANDMARK_MM`` in a random direction. Assumption: about as well as a bony landmark is found on a living body
    surface     moved by up to ``SURFACE_MM`` in soft waves, the tolerance with which the played form follows the solved one
    moment      a quarter of a frame earlier and later

The uncertainty is the largest change of the value among the repeats. It says how firm a number is, not how true the limit is that it is compared with.
"""
from __future__ import annotations

import copy
from dataclasses import replace

import numpy as np

from .parallel import each
from .replay import Still, kind_of, moments_of, readings, standing_surface, still, variant

LANDMARK_MM, SURFACE_MM, REPEATS, EARLIER = 3.0, 0.15, 4, 0.25


def shifted(sk, seed, mm=LANDMARK_MM):
    """The skeleton with every landmark put a little elsewhere; bones and movement stay as they are."""
    rng, out = np.random.default_rng(seed), copy.copy(sk)
    out.landmarks = {}
    for n, l in sk.landmarks.items():
        d = rng.normal(size=3)
        out.landmarks[n] = replace(l, local=np.asarray(l.local, float) + d / np.linalg.norm(d) * mm / 1000)
    return out


def waves(P, seed, mm=SURFACE_MM, lengths=(0.025, 0.080)):
    """A soft displacement of at most ``mm`` for points P of the standing surface."""
    rng = np.random.default_rng(seed)
    k = rng.normal(size=(6, 3))
    k *= (2 * np.pi / rng.uniform(*lengths, 6) / np.linalg.norm(k, axis=1))[:, None]
    a = np.sin(np.asarray(P, float) @ k.T + rng.uniform(0, 2 * np.pi, 6)) @ rng.normal(size=(6, 3))
    return a * mm / 1000 / max(np.linalg.norm(a, axis=1).max(), 1e-12)


class Nudged(Still):
    """Moments of a stage whose skin lies a little elsewhere."""

    def positions(self, t, mesh=None):
        X = np.asarray(super().positions(t, mesh), float)
        return X + self.nudge if mesh is None or mesh is self.body else X


def nudged(stage, times, sk, nudge):
    s = still(stage, times)
    s.__class__, s.sk, s.nudge = Nudged, sk, nudge
    s.__dict__.pop("_regions", None)                             # the regions follow the landmarks
    return s


def repeat(stage, rows, workers=None, skeleton_rows=None):
    """Adds ``uncertainty`` to every row that is not ok: {"plus_minus", "unit", "how", "values"}.

    ``skeleton_rows(sk)``: the rows of the checks that are read from the bones, for a skeleton with other landmarks."""
    found = [r for r in rows if r["level"] != "ok"]
    jobs = sorted({(kind_of(r), moments_of(r, stage.n)) for r in found if kind_of(r)}, key=str)
    rest = np.asarray(stage.rest(), float) if jobs else None
    sks = [shifted(stage.sk, i) for i in range(REPEATS)]
    maps = []
    for i, sk in enumerate(sks if jobs else []):                 # once per set of landmarks
        q = variant(stage, sk=sk)
        q.__dict__.pop("_regions", None)
        maps.append((waves(rest, 100 + i), q.regions()))
    skin = any(k == "skin" for k, _ in jobs)
    surface = standing_surface(stage) if skin else None
    other = [regrouped(surface, m[1]) for m in maps] if skin else [None] * len(maps)
    todo = []
    for kind, at in jobs:
        todo.append((kind, at, None))
        todo += [(kind, at, i) for i in range(REPEATS)]
        if at[0] == at[-1] and kind not in ("hands", "equipment"):
            todo += [(kind, at, d) for d in ("earlier", "later")]

    def one(j):
        kind, at, i = j
        if i in ("earlier", "later"):
            t = float(np.clip(at[0] + (EARLIER if i == "later" else -EARLIER), 0, stage.n - 1))
            return readings(kind, still(stage, (t, t)), surface)
        if i is None:
            return readings(kind, still(stage, at), surface)
        s = nudged(stage, at, sks[i], maps[i][0])
        s._regions = maps[i][1]
        return readings(kind, s, other[i])
    table = dict(zip(todo, each(one, todo, workers)))
    bones = [{(q["id"], q["side"]): q["value"] for q in skeleton_rows(sk)} for sk in sks] if skeleton_rows and any(not kind_of(r) for r in found) else []
    how = f"largest change among repeats: landmarks {LANDMARK_MM:g} mm elsewhere"
    for r in found:
        key, kind = (r["id"], r["side"]), kind_of(r)
        if kind:
            at = moments_of(r, stage.n)
            v0 = table[(kind, at, None)].get(key, (None, None))[1]
            v = [table[j][key][1] for j in todo if j[:2] == (kind, at) and j[2] is not None and key in table[j] and table[j][key][1] is not None]
            moved = any(j[:2] == (kind, at) and j[2] == "later" for j in todo)
            text = f"{how}, skin {SURFACE_MM:g} mm elsewhere" + (", a quarter of a frame earlier and later" if moved else "")
        else:
            v0, v, text = r["value"], [b[key] for b in bones if key in b and b[key] is not None], how
        if v0 is None or not v:
            r["uncertainty"] = {"plus_minus": None, "how": "not determined: this value was not measured again"}
            continue
        d = max(abs(x - v0) for x in v)
        r["uncertainty"] = {"plus_minus": round(d, 4), "unit": r["unit"], "how": text, "values": [round(x, 4) for x in v]}
    return found


def regrouped(ctx, regions):
    """The prepared standing surface with other region borders."""
    from .mesh_checks import group_by_region
    out = copy.copy(ctx)
    out.regions = regions
    group_by_region(out)
    return out
