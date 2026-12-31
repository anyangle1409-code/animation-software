"""The step between two repetitions is shared out over the poses round it; an even loop is left as it is."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from close_loop import close                                        # noqa: E402


def loop(n=40, points=30):
    a = 2 * np.pi * np.arange(n) / n
    r = np.random.default_rng(3).uniform(0.005, 0.02, points)
    return np.stack([np.cos(a)[:, None] * r, np.sin(a)[:, None] * r, np.zeros((n, points))], -1)


def test_an_even_loop_stays_and_a_step_disappears():
    P = loop()
    same, rec = close(P)
    assert np.abs(same - P).max() < 1e-4
    X = P + np.array([0, 0, 0.002]) * np.linspace(0, 1, 40)[:, None, None] ** 6          # the skin has crept 2 mm by the end of the repetition
    Y, rec = close(X)
    assert rec["extra_step_mm"][0] > 1.5 and rec["extra_step_mm"][1] < 0.35 * rec["extra_step_mm"][0]
    assert np.array_equal(Y[5:35], X[5:35])                                                # only the poses round the step


def test_too_few_poses_are_refused():
    with pytest.raises(ValueError):
        close(loop(8))
