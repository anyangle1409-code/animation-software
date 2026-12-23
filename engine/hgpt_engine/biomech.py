"""Layer 3 - biomechanics: joint limits and the shoulder-girdle rhythm rules."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parent.parent / "data"


class GirdleRules:
    """Clavicle and scapula motion as a function of humerothoracic elevation.

    Values are *changes from the rest (arm hanging) pose*, so a rig whose rest
    girdle sits slightly off the ISB neutral is still driven correctly.
    """

    def __init__(self, path: str | Path | None = None):
        d = json.loads(Path(path or DATA / "girdle_rules_v1.json").read_text())
        self.table = d
        self.knots = np.asarray(d["knots"], float)
        self.rules = {k: np.asarray(v["values"], float) for k, v in d["rules"].items()}
        self.tol = {k: float(v["tolerance"]) for k, v in d["rules"].items()}
        self.status = d["status"]

    def at(self, ht_elevation: float) -> dict[str, float]:
        e = float(np.clip(ht_elevation, self.knots[0], self.knots[-1]))
        return {k: float(np.interp(e, self.knots, v)) for k, v in self.rules.items()}

    def gh_share(self, ht_elevation: float) -> float:
        """Glenohumeral elevation implied by the rules (HT minus ST upward rotation)."""
        return ht_elevation - self.at(ht_elevation)["ST_upward_rotation"]


class JointLimits:
    def __init__(self, path: str | Path | None = None):
        d = json.loads(Path(path or DATA / "joint_limits_v1.json").read_text())
        self.table = d
        self.limits = d["limits"]

    def check(self, key: str, value: float, overrides: dict | None = None):
        """Return (level, bound) with level 'ok' | 'warn' | 'fail'."""
        lim = dict(self.limits.get(key, {}))
        if overrides and key in overrides:
            o = overrides[key]
            lo = max(lim["hard"][0], o[0]) if lim else o[0]
            hi = min(lim["hard"][1], o[1]) if lim else o[1]
            lim["hard"] = [lo, hi]
        if not lim:
            return "ok", None
        lo, hi = lim["hard"]
        if value < lo - 1e-6 or value > hi + 1e-6:
            return "fail", lim["hard"]
        clo, chi = lim.get("comfortable", lim["hard"])
        if value < clo or value > chi:
            return "warn", lim["comfortable"]
        return "ok", None
