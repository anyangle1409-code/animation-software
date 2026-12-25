"""Every moment of an exercise that is examined: all frames, the moments half-way between them, and each different surface only once.

A press that is held or repeated shows the same body many times. The checks of the outer shape look at each different surface once and give the
result to every moment that shows it, so that a complete examination stays affordable and still counts every frame.
"""
from __future__ import annotations

import hashlib

import numpy as np

from .coverage import FULL, Coverage, frame_list
from .parallel import each


class Moments:
    """``times`` of the exercise, ``index[i]`` = which entry of ``shown`` the i-th moment shows, ``shown`` = [(time, surface, bone poses)]."""

    def __init__(self, stage, mode=FULL, step=4, subframes=1):
        self.stage, self.mode = stage, mode
        fr = [float(f) for f in frame_list(stage.n, mode, step)]
        between = [f + (k + 1) / (subframes + 1) for f in range(stage.n - 1) for k in range(subframes)] if mode == FULL else []
        self.times = sorted(set(fr + between))
        self.frames = len(fr)
        seen, self.index, self.shown = {}, [], []
        for t in self.times:
            X = np.asarray(stage.positions(t), float)
            k = hashlib.blake2b(np.round(X * 1e6).astype(np.int64).tobytes(), digest_size=16).digest()
            if k not in seen:
                seen[k] = len(self.shown)
                self.shown.append((t, X, stage.pose(t)))
            self.index.append(seen[k])

    def each(self, function, workers=None):
        """``function((time, surface, bone poses))`` for every moment, computed once per different surface."""
        res = each(function, self.shown, workers)
        return [res[i] for i in self.index]

    def coverage(self, dims=None, includes=(), excludes=()):
        n = len(self.stage.body.co)
        return Coverage(self.mode, {"frames": (self.frames, self.stage.n), "vertices": (n, n), **(dims or {})}, subframes=len(self.times) - self.frames,
                        includes=[f"{len(self.shown)} distinct surfaces among {len(self.times)} moments", *includes], excludes=list(excludes))


def moments(stage, mode=FULL, step=4, subframes=1):
    """The moments of a stage; kept, so that several checks share them."""
    kept = stage.__dict__.setdefault("_moments", {})
    key = (mode, step, subframes)
    if key not in kept:
        kept[key] = Moments(stage, mode, step, subframes)
    return kept[key]
