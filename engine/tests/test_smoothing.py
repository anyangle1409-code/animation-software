"""What a smoothing step does: taking out bumps, reshaping, shrinking and covering up broken skin must be told apart."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import meshops as mo  # noqa: E402
from hgpt_engine.smoothing import low_pass, moved  # noqa: E402


@pytest.fixture(scope="module")
def sheet():
    pytest.importorskip("scipy")                                 # the study is offline work
    n = 81                                                       # 0.4 m square, 5 mm cells
    x, y = np.meshgrid(np.linspace(0, 0.4, n), np.linspace(0, 0.4, n), indexing="ij")
    P = np.column_stack([x.ravel(), y.ravel(), np.zeros(n * n)])
    i = (np.arange(n - 1)[:, None] * n + np.arange(n - 1)[None]).ravel()
    T = np.vstack([np.column_stack([i, i + n, i + n + 1]), np.column_stack([i, i + n + 1, i + 1])])
    a = np.zeros(len(P))
    np.add.at(a, T, np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1)[:, None] / 6)
    return P, T, mo.vertex_normals(P, T), a, low_pass(P, T, 0.015)


def wave(P, length, height):
    return np.column_stack([np.zeros((len(P), 2)), height * np.sin(2 * np.pi * P[:, 0] / length) * np.sin(2 * np.pi * P[:, 1] / length)])


def test_small_bumps_and_broad_reshaping_are_told_apart(sheet):
    P, T, N, a, low = sheet
    small = moved(wave(P, 0.015, 0.002), N, a, low)
    broad = moved(wave(P, 0.2, 0.002), N, a, low)
    assert small["broad %"] < 10 and broad["broad %"] > 75
    assert moved(np.full_like(P, 0.003), N, a, low)["broad %"] > 99
    assert broad["max_mm"] == pytest.approx(2, abs=0.05) and abs(broad["inwards_mm"]) < 0.05


def test_shrinking_is_seen_as_moving_inwards(sheet):
    P, T, N, a, low = sheet
    r = moved(-0.004 * N, N, a, low)
    assert r["inwards_mm"] == pytest.approx(4) and r["rms_mm"] == pytest.approx(4) and r["vertices"] == len(P)
    assert moved(0.004 * N, N, a, low)["inwards_mm"] == pytest.approx(-4)
    assert moved(0 * N, N, a, low)["vertices"] == 0


def test_covering_up_torn_skin_is_seen(sheet):
    P, T, N, a, low = sheet
    spot = np.exp(-np.sum((P[:, :2] - 0.2) ** 2, axis=1) / 2 / 0.02 ** 2)
    torn = np.linalg.norm(P[:, :2] - 0.2, axis=1) < 0.06
    assert moved(0.005 * spot[:, None] * N, N, a, low, invalid=torn)["at_invalid %"] > 95
    away = np.linalg.norm(P[:, :2] - 0.05, axis=1) < 0.03
    assert moved(0.005 * spot[:, None] * N, N, a, low, invalid=away)["at_invalid %"] < 1


def test_smoothing_a_tube_is_reported_as_shrinking():
    P, T = synthetic.tube(rings=40, seg=30, radius=0.05, length=0.4)[:2]
    N, a = mo.vertex_normals(P, T), np.ones(len(P)) / len(P)
    x = P.copy()
    E = mo.edges_of(T)
    for _ in range(20):                                          # plain smoothing: every vertex moves to the middle of its neighbours
        s, k = np.zeros_like(x), np.zeros(len(x))
        for i, j in (E.T, E.T[::-1]):
            np.add.at(s, i, x[j])
            np.add.at(k, i, 1)
        x = 0.5 * x + 0.5 * s / k[:, None]
    mid = np.abs(P[:, np.ptp(P, axis=0).argmax()] - P[:, np.ptp(P, axis=0).argmax()].mean()) < 0.1
    r = moved((x - P)[mid], N[mid], a[mid])
    out = np.sign(np.sum((P - P.mean(0)) * N, axis=1)[mid].mean())
    assert out * r["inwards_mm"] > 0.5, "a round limb gets thinner"
