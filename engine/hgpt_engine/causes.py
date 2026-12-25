"""What makes a finding: the same measurement at the same moment, repeated on every layer the surface is built from.

The visible skin is built up in layers: bones and weights, the model's corrective shapes, the layer that frees the trunk, the solved flesh and
skin, the closed hands, the reduced form for playback. A finding about the skin is measured once more on each of them. A layer is only named as
the cause when that comparison supports it: it carries the skin at the place of the finding, it is beyond the limit there, and the layer it starts
from is not. Values that are read from the bones alone can only come from the movement or from where the landmarks were put, and are said to do
so. Everything else is reported as "not established", together with the values that were measured.
"""
from __future__ import annotations

import numpy as np

from .parallel import each
from .regions import NAMES
from .replay import STANDING, kind_of, moments_of, readings, standing_surface, still, variant

BONES_ONLY = ("elbow.", "joint.", "limits.", "motion.", "muscle.", "press.", "reference.", "scapula.", "symmetry.", "equipment.level", "equipment.pair")
CARRIES = 0.8            # a layer that makes up this share of the skin at the place of the finding carries it
BASE = ("bones", "shapes", "carrier")


def layers(stage):
    """[(key, plain name, stage)] from the bones up to what is shown."""
    bare = dict(tissue=None, hands=None, garments=None, carrier=None, runtime=None, recorded={})
    out = [("bones", "the model's own bone weights", variant(stage, keys="none", **bare))]
    if stage.keys == "model":
        out.append(("shapes", "the model's own corrective shapes", variant(stage, **bare)))
    if stage.carrier is not None:
        out.append(("carrier", "the engine's layer that frees the trunk from the shoulder bones", variant(stage, **{**bare, "carrier": stage.carrier})))
    if stage.tissue is not None:
        out.append(("flesh", "the engine's solved flesh and skin", variant(stage, hands=None, runtime=None, recorded={})))
    if stage.hands is not None:
        out.append(("hands", "the engine's closed hand", variant(stage, runtime=None, recorded={})))
    if stage.runtime is not None:
        out.append(("played", "the reduced form for playback", variant(stage, recorded={})))
    if stage.body.name in stage.recorded:
        out.append(("recorded", "the recorded geometry of the delivered file", variant(stage)))
    return out


def shares(stage):
    """How much of every point of the skin the solved flesh and the closed hands carry (0..1 each); None where the case does not say."""
    b = stage.body
    out = {"flesh": stage.tissue.share(b, b.name) if stage.tissue is not None else (None if stage.runtime is not None else np.zeros(b.n)), "hands": np.zeros(b.n)}
    for h in (stage.hands.side.values() if stage.hands is not None else ()):
        out["hands"][h["idx"]] = np.maximum(out["hands"][h["idx"]], h["w"])
    return out


def place(stage, row):
    """The points of the skin a finding is about; None if it does not say."""
    h = row.get("highlight") or {}
    if h.get("vertices"):
        return np.asarray(h["vertices"], int)
    if h.get("points"):
        from .meshops import nearest_index
        d, i = nearest_index(np.asarray(stage.positions(float(row["frame"])), float)).query(np.asarray(h["points"], float).reshape(-1, 3))
        d, i = np.atleast_1d(d), np.atleast_1d(i)
        return i[d < 0.02] if (d < 0.02).any() else None
    side = {"right": "R", "left": "L"}.get(row.get("side"))
    if kind_of(row) in ("hands", "equipment"):
        i = np.where(stage.regions().mask("hand", side=side))[0]
        return i if len(i) else None
    keys = [k for k, name in NAMES.items() if name == row.get("region")]
    i = np.where(stage.regions().mask(*keys, side=side))[0] if keys else []
    return i if len(i) else None


def carrier_of(share):
    """('base' | 'flesh' | 'hands' | None, {layer: share}) from the shares at the place of a finding."""
    if share is None or share["flesh"] is None:
        return None, {}
    if share["hands"] >= CARRIES:
        return "hands", share
    if share["flesh"] >= CARRIES and share["hands"] <= 1 - CARRIES:
        return "flesh", share
    return ("base" if max(share.values()) <= 1 - CARRIES else None), share


def judge(seen, names, share=None):
    """The verdict from the levels and values of one check on every layer. ``seen``: {layer: (level, value)}, in order from the bones up;
    ``share``: how much of the skin there the solved flesh and the closed hand carry (None: not known)."""
    order = list(seen)
    bad = {k: seen[k][0] in ("warn", "fail") for k in order}
    who, share = carrier_of(share)
    out = {"established": False, "text": "not established", "layers": {k: seen[k][1] for k in order}}
    if share:
        out["skin_there"] = {k: round(float(v), 2) for k, v in share.items()}
    if not order or not bad[order[-1]]:
        out["text"] = "not established: the finding does not show at this moment alone"
        return out
    base, last = [k for k in order if k in BASE], [k for k in order if k in ("played", "recorded")]
    under = base[-1] if base else None
    if who == "base" or not [k for k in order if k not in BASE]:
        chain = base + last                                      # neither the flesh nor the hand of the engine reaches here
    elif who in ("flesh", "hands") and who in order:
        chain = order[order.index(who):]                         # what lies under it does not show
        chain = [k for k in chain if k == who or k in last]
    elif under is None:
        chain = last
    elif not bad[under]:                                         # the model's side is sound: the first layer above it that is not
        first = next(k for k in order if k not in BASE and bad[k])
        mixed = first in share and share[first] > 1 - CARRIES
        out.update(established=True, text=f"the hand-over from {names[under]} to {names[first]}" if mixed else names[first])
        return out
    else:
        out["text"] = f"not established: several layers take part here, and {names[under]} shows it already"
        return out
    if not chain:                                                # the layer that carries the skin there gave no reading
        out["text"] = "not established: the layer that carries the skin here could not be measured on its own"
        return out
    k = len(chain) - 1
    while k and bad[chain[k - 1]]:                               # the lowest layer from which on it never disappears again
        k -= 1
    out.update(established=True, text=names[chain[k]])
    return out


def explain(stage, rows, workers=None):
    """Adds ``cause`` to every row that is not ok. Returns how many causes the comparison established."""
    found = [r for r in rows if r["level"] != "ok"]
    stage.regions()                                              # worked out once, shared by every layer
    L = layers(stage)
    names, stages, w = {k: name for k, name, _ in L}, {k: s for k, _, s in L}, shares(stage)
    jobs = sorted({(kind_of(r), moments_of(r, stage.n)) for r in found if kind_of(r)}, key=str)
    todo = [(kind, at, key) for kind, at in jobs for key, _, _ in L]
    surface = standing_surface(stage) if any(kind == "skin" for kind, _ in jobs) else None
    table = dict(zip(todo, each(lambda j: readings(j[0], still(stages[j[2]], j[1]), surface), todo, workers)))
    for r in found:
        kind, key = kind_of(r), (r["id"], r["side"])
        if kind:
            at = moments_of(r, stage.n)
            seen = {k: table[(kind, at, k)][key] for k, _, _ in L if key in table[(kind, at, k)]}
            i = place(stage, r)
            r["cause"] = judge(seen, names, None if i is None or w["flesh"] is None else {k: float(v[i].mean()) for k, v in w.items()})
        elif r["id"].startswith(BONES_ONLY):
            r["cause"] = {"established": True, "text": "the movement or the landmarks: this value is read from the bones, no skin takes part"}
        elif r["id"].startswith("standing.") or r["id"] in STANDING:
            r["cause"] = {"established": True, "text": "the model itself: this value is read from the standing model, nothing moves"}
        else:
            r["cause"] = {"established": False, "text": "not established"}
    return sum(r["cause"]["established"] for r in found)
