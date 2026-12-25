"""One row format for every check, written so that a non-engineer can read it.

A row says what is wrong, on which side, in which region, in which frame, how much, what is
expected, how much was actually examined, and which layer most likely causes it. Rows are only
created through :class:`CheckList`, which refuses a row without coverage.

A row that is given its limits also says how serious the value is: ``severity`` 0 is the limit of a remark, 1 the limit of a failure, 2 as far again.
``uncertainty`` (how far the value itself may be off) and ``cause`` (only when a comparison supports it) are filled in by :mod:`check_register`
and :mod:`causes`; a cause that nobody has established is reported as exactly that.
"""
from __future__ import annotations

import numpy as np

from .coverage import Coverage

FORMAT = "hgpt.checks/2"
LEVELS = ("ok", "warn", "fail")
SIDE = {"R": "right", "L": "left", None: "both", "": "both"}


def grade(value, warn, fail, higher_is_worse=True):
    v, w, f = (value, warn, fail) if higher_is_worse else (-value, -warn, -fail)
    return "fail" if v > f else ("warn" if v > w else "ok")


def severity(value, warn, fail):
    """0 at the limit of a remark, 1 at the limit of a failure, on the same scale beyond; None where the two limits are one."""
    if value is None or not np.isfinite(value) or warn is None or fail is None or warn == fail:
        return None
    return round(float((value - warn) / (fail - warn)), 3)


class CheckList:
    def __init__(self, subject: str, model: str = "", version: str = ""):
        self.subject, self.model, self.version, self.rows = subject, model, version, []

    def add(self, id, title, level, coverage: Coverage, *, side=None, region="", frame=None, value=None, unit="",
            expected=None, problem="", layer="", provisional=False, highlight=None, note="", source="", limits=None, extra=None):
        if level not in LEVELS:
            raise ValueError(level)
        if not isinstance(coverage, Coverage):
            raise TypeError("every check must state its coverage")
        self.rows.append({
            "id": id, "title": title, "level": level, "side": SIDE.get(side, side), "region": region,
            "frame": None if frame is None else (int(frame) if float(frame).is_integer() else round(float(frame), 3)),
            "value": None if value is None else round(float(value), 4), "unit": unit, "expected": expected,
            "problem": problem if level != "ok" else "", "layer": layer if level != "ok" else "",
            "provisional": bool(provisional), "coverage": coverage.to_json(), "highlight": highlight or {},
            "note": note, "source": source})
        if limits is not None:
            self.rows[-1]["limits"] = [float(x) for x in limits]
            self.rows[-1]["severity"] = severity(value, *limits)
        if extra:
            self.rows[-1].update(extra)
        return self.rows[-1]

    def series(self, id, title, values, warn, fail, coverage, *, frames=None, higher_is_worse=True, **kw):
        """One row for a per-frame series; the worst frame decides, and it is the frame that is reported."""
        v = np.asarray(values, float)
        i = int(np.nanargmax(v) if higher_is_worse else np.nanargmin(v))
        lv = grade(v[i], warn, fail, higher_is_worse)
        kw.setdefault("expected", (f"up to {warn:g}" if higher_is_worse else f"at least {warn:g}"))
        kw.setdefault("limits", (warn, fail))
        return self.add(id, title, lv, coverage, value=v[i], frame=(frames[i] if frames is not None else i), **kw)

    def summary(self) -> dict:
        c = {k: sum(r["level"] == k for r in self.rows) for k in LEVELS}
        inc = [r["id"] for r in self.rows if not r["coverage"]["complete"]]
        c["checks"] = len(self.rows)
        c["coverage"] = "COMPLETE" if not inc else f"INCOMPLETE: {len(inc)} of {len(self.rows)} checks did not examine everything"
        return c

    def to_json(self) -> dict:
        return {"format": FORMAT, "subject": self.subject, "model": self.model, "version": self.version,
                "summary": self.summary(), "rows": self.rows}


def merge(*lists) -> list[dict]:
    order = {"fail": 0, "warn": 1, "ok": 2}
    rows = [r for c in lists for r in (c.rows if isinstance(c, CheckList) else c["rows"])]
    return sorted(rows, key=lambda r: order[r["level"]])
