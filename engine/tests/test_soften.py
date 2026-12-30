"""Shallower furrows, evener arms, fuller fingertips and unpainted lines: only the fault goes, the rest stays."""
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from soften_model import broader_tip, even, fuller_tip, give_way, groove, shallower, upper_line          # noqa: E402
from soften_picture import tones                                                              # noqa: E402
from test_tidy_model import tube                                                              # noqa: E402


def test_a_shallow_furrow_stays_and_a_deep_one_is_limited():
    d = np.array([0.0, 0.002, 0.03, 0.2])
    s = shallower(d, 0.018)
    assert s[0] == 0 and s[1] > 0.0018 and s[2] < 0.016 and s[3] <= 0.018 and (np.diff(s) > 0).all()


def test_the_line_over_the_back_goes_from_ridge_to_ridge():
    x = np.linspace(-1, 1, 41)
    y = -np.abs(np.abs(x) - 0.5)
    t = upper_line(x, y)
    assert np.allclose(t[np.abs(x) <= 0.5], 0) and np.allclose(t[np.abs(x) > 0.5], y[np.abs(x) > 0.5])


def test_only_the_furrow_is_filled():
    X, Z = np.meshgrid(np.linspace(-0.12, 0.12, 81), np.linspace(0.9, 1.6, 141))
    x, z = X.ravel(), Z.ravel()
    P = np.column_stack([x, 0.1 - 0.03 * np.exp(-(x / 0.015) ** 2) - 2 * x ** 2, z])
    up, before, after = groove(P, np.ones(len(P), bool), (1.0, 1.05, 1.45, 1.5), 0.018, 0.085)
    assert before > 0.022 and after < 0.018 and (up >= -1e-9).all()
    assert up[np.abs(x) > 0.06].max() < 0.0012 and up[(z < 1.0) | (z > 1.5)].max() < 1e-6


def test_evening_out_twice_over_keeps_the_roundness():
    P, T = tube(lambda z: 0.05 + 0 * z)
    f = even(P, T, 0.008)
    Q = f(P)
    Q = Q + f(P - Q)
    Q = Q + f(P - Q)
    m = (P[:, 2] > 0.9) & (P[:, 2] < 1.4)
    r = np.linalg.norm(Q[m, :2], axis=1)
    assert np.abs(r - 0.05).max() < 1e-4


def test_a_slim_fingertip_gets_the_share_of_its_finger_and_keeps_its_length():
    P, T = tube(lambda z: 0.0105 * np.interp((1.5 - z) * 1000, [0, 3, 9, 28, 60], [0.25, 0.45, 0.68, 1, 1]), z=np.linspace(1.44, 1.5, 61))
    last = P[:, 2] > 1.476
    i, Q, rec = fuller_tip(P, last, ~last, 1.25)
    new = P.copy()
    new[i] = Q
    assert rec["thickness_at_9_mm_share_before"] < 0.72 and rec["after"] > 0.8
    assert np.allclose(new[:, 2], P[:, 2], atol=1e-6) and np.allclose(new[P[:, 2] < 1.469], P[P[:, 2] < 1.469], atol=1e-6)


def test_a_change_gives_way_where_it_would_go_through_a_neighbour():
    a, T = tube(lambda z: 0.01 + 0 * z, z=np.linspace(0, 0.04, 21))
    P0 = np.vstack([a, a + [0.0215, 0, 0]])
    T = np.vstack([T, T + len(a)])
    P = P0.copy()
    P[:len(a), :2] *= 1.2
    Q, before, left = give_way(P0, P, T)
    r = np.linalg.norm(Q[:len(a), :2], axis=1)
    assert before > 0 and left == 0 and r.max() > 0.0119, "away from the neighbour the change is complete"


def test_a_painted_line_is_seen_and_plain_skin_with_grain_is_not():
    g = np.random.default_rng(1)
    X = np.column_stack([g.uniform(0, 0.08, 60000), g.uniform(0, 0.08, 60000), np.zeros(60000)])
    V = 180 + g.normal(0, 4, (60000, 3)) - 25 * np.exp(-((X[:, :1] - 0.04) / 0.002) ** 2)
    own, around = tones(X, V, 0.002, 0.016)
    d = (around - own).mean(1)
    line, plain = np.abs(X[:, 0] - 0.04) < 0.0006, np.abs(X[:, 0] - 0.04) > 0.012
    assert d[line].mean() > 14 and np.abs(d[plain]).mean() < 1.5


def test_a_finger_gives_way_only_towards_its_neighbour():
    a, T = tube(lambda z: 0.01 + 0 * z, z=np.linspace(0, 0.04, 21))
    P0 = np.vstack([a, a + [0.0215, 0, 0]])
    T = np.vstack([T, T + len(a)])
    P = P0.copy()
    P[:len(a), :2] *= 1.2
    Q, before, left = give_way(P0, P, T, np.tile([1.0, 0, 0], (len(P), 1)))
    assert before > 0 and left == 0 and np.allclose(Q[:, 1], P[:, 1]), "back and palm side stay full"


def test_one_finger_gets_the_asked_breadth_and_keeps_its_depth_and_length():
    P, T = tube(lambda z: 0.0065 + 0 * z, z=np.linspace(0, 0.05, 51))
    last = P[:, 2] > 0.025
    i, Q, rec = broader_tip(P, last, ~last, np.array([1.0, 0, 0]), [(2, 13), (8, 16), (16, 16)])
    N = P.copy()
    N[i] = Q
    q = np.abs((0.05 - P[:, 2]) * 1000 - 9) < 0.6
    assert abs(np.ptp(N[q, 0]) * 1000 - 16) < 0.3 and np.allclose(N[:, 1:], P[:, 1:]) and np.allclose(N[P[:, 2] < 0.02], P[P[:, 2] < 0.02])
