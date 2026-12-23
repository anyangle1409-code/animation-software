"""What a check actually looked at.

Every verification row carries a :class:`Coverage`. A row may only be described as complete
when *every* declared dimension was fully examined; anything else is labelled SAMPLED with
the exact counts, so a report can never imply full verification from a sample.
"""
from __future__ import annotations

from dataclasses import dataclass, field

FAST, FULL = "fast", "full"


@dataclass
class Coverage:
    """Counts of what was examined against what exists, per dimension.

    ``dims`` e.g. {"frames": (40, 160), "vertices": (8097, 56677)}. ``subframes`` lists the
    fractional samples taken between frames (runtime interpolation checks).
    """
    mode: str
    dims: dict = field(default_factory=dict)
    subframes: int = 0
    includes: list = field(default_factory=list)      # named things covered (layers, joints, meshes)
    excludes: list = field(default_factory=list)      # named things NOT covered, with the reason

    def __post_init__(self):
        if self.mode not in (FAST, FULL):
            raise ValueError(f"unknown coverage mode {self.mode!r}")
        for k, (a, b) in self.dims.items():
            if a > b:
                raise ValueError(f"{k}: examined {a} of {b}")

    @property
    def complete(self) -> bool:
        return self.mode == FULL and all(a == b for a, b in self.dims.values()) and not self.excludes

    @property
    def label(self) -> str:
        parts = [f"{a}/{b} {k}" for k, (a, b) in self.dims.items()]
        if self.subframes:
            parts.append(f"{self.subframes} in-between samples")
        head = "COMPLETE" if self.complete else ("SAMPLED - INCOMPLETE" if self.mode == FAST or
                                                 any(a < b for a, b in self.dims.values()) else "PARTIAL")
        s = f"{head}: " + ", ".join(parts)
        if self.excludes:
            s += "; not covered: " + "; ".join(self.excludes)
        return s

    def to_json(self) -> dict:
        return {"mode": self.mode, "complete": self.complete, "label": self.label,
                "dims": {k: list(v) for k, v in self.dims.items()}, "subframes": self.subframes,
                "includes": self.includes, "excludes": self.excludes}


def frame_list(n: int, mode: str, step: int = 4) -> list[int]:
    """Frames to examine. FULL is always every frame; FAST samples and always adds the last frame."""
    if mode == FULL:
        return list(range(n))
    f = list(range(0, n, max(step, 1)))
    if f[-1] != n - 1:
        f.append(n - 1)
    return f


def phase_coverage(frames, timeline) -> dict:
    """Which phases of the exercise were examined, frame by frame."""
    s = set(frames)
    out = {}
    for ph in timeline:
        allf = range(ph["from"], ph["to"] + 1)
        out[ph["name"]] = {"examined": sum(f in s for f in allf), "of": len(allf)}
    return out
