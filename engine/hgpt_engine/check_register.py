"""What a check measures, where its limits come from and what it cannot see (data/check_register_v1.json), added to every row of a report."""
from __future__ import annotations

import json
from fnmatch import fnmatchcase
from functools import lru_cache
from pathlib import Path

REGISTER = Path(__file__).resolve().parent.parent / "data" / "check_register_v1.json"
BASIS = ("definition", "published", "derived", "assumption")
COUNTED = ("crossing triangle pairs", "of 4 fingers touching", "more crossing pairs than in the source")


@lru_cache(maxsize=2)
def load(path=REGISTER):
    return json.loads(Path(path).read_text())["checks"]


def entry(id, checks=None):
    """The entry of a check; None if nobody has described it."""
    return next((e for e in (load() if checks is None else checks) if fnmatchcase(id, e["ids"])), None)


def annotate(rows, checks=None):
    """Adds ``basis`` to every row, and a plain statement where the uncertainty of a finding was not measured. Returns the identifiers without an entry."""
    missing = set()
    for r in rows:
        e = entry(r["id"], checks)
        if e is None:
            missing.add(r["id"])
            r["basis"] = {"kind": "undescribed", "why": "", "blind": "", "sources": []}
        else:
            r["basis"] = {"kind": e["basis"], "why": e["why"], "blind": e["blind"], "sources": e["sources"]}
        if r["level"] != "ok":
            u = r.setdefault("uncertainty", {"plus_minus": None, "how": "not determined"})
            if r["unit"] in COUNTED:
                r["uncertainty"] = {"plus_minus": 0, "unit": r["unit"], "how": "counted on the triangles that are shown, not measured", **({"values": u["values"]} if u.get("values") else {})}
            r.setdefault("cause", {"established": False, "text": "not established"})
    return sorted(missing)
