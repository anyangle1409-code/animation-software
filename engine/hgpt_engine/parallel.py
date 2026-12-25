"""Independent pieces of work at the same time, where the system allows it.

The helpers are copies of the running program (``fork``), so models and surfaces are shared and nothing has to be handed over. Windows has
no such copies: there the pieces are done one after the other by the program itself. That is slower; the results are the same.
"""
from __future__ import annotations

import multiprocessing as mp
import os
from concurrent.futures import ProcessPoolExecutor


def can_share():
    return "fork" in mp.get_all_start_methods()


class Workers:
    """``with Workers(4) as w: results = list(w.map(function, items))``, in the order of the items."""

    def __init__(self, count=None):
        self.count = max(1, int(count if count is not None else min(4, os.cpu_count() or 1)))
        self.pool = None

    def __enter__(self):
        if self.count > 1 and can_share():
            self.pool = ProcessPoolExecutor(self.count, mp_context=mp.get_context("fork"))
        return self

    def __exit__(self, *_):
        if self.pool is not None:
            self.pool.shutdown()
            self.pool = None

    def map(self, function, items, chunksize=1):
        return self.pool.map(function, items, chunksize=chunksize) if self.pool is not None else map(function, items)


_SHARED = None


def _call(i):
    function, items = _SHARED
    return function(items[i])


def each(function, items, workers=None):
    """``[function(x) for x in items]``, several at a time. The function may be a local one: the helpers are copies of this program."""
    global _SHARED
    w = workers if workers is not None else min(4, os.cpu_count() or 1)
    if w < 2 or not can_share() or len(items) < 3:
        return [function(x) for x in items]
    old, _SHARED = _SHARED, (function, items)
    try:
        with Workers(w) as q:
            return list(q.map(_call, range(len(items))))
    finally:
        _SHARED = old
