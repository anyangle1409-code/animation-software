"""The general rules for solved surfaces, on shapes made for the test."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import skin_rules as sr                       # noqa: E402
from hgpt_engine.meshops import edges_of                       # noqa: E402


def sheet(n=41, m=21, step=0.003):
    x, y = np.meshgrid(np.arange(n) * step, np.arange(m) * step, indexing="ij")
    P = np.column_stack([x.ravel(), y.ravel(), np.zeros(n * m)])
    i = (np.arange(n - 1)[:, None] * m + np.arange(m - 1)).ravel()
    return P, np.vstack([np.column_stack([i, i + m, i + m + 1]), np.column_stack([i, i + m + 1, i + 1])])


def test_a_sharp_crease_is_rounded_and_a_flat_sheet_stays():
    P, T = sheet()
    assert np.array_equal(sr.soften_creases(P, T), P)
    X = P.copy()
    X[:, 2] = np.abs(P[:, 0] - 0.06) * 0.6                       # a valley: the surface turns by 62 degrees over two edges
    e = edges_of(T)
    e = e[((P[e, 1] > 0.006) & (P[e, 1] < 0.054)).all(1)]        # the free border of the sheet has no neighbours to go by
    Y = sr.soften_creases(X, T)
    d = np.linalg.norm(Y - X, axis=1)
    assert sr.turns(X, T, e).max() > 30 and sr.turns(Y, T, e).max() < 25
    assert 0 < d.max() <= 1e-3 + 1e-9 and d[np.abs(P[:, 0] - 0.06) > 0.02].max() == 0
    assert np.array_equal(sr.soften_creases(X, T, where=np.zeros(len(X))), X)
    assert np.array_equal(sr.soften_creases(X, T, rest=X), X)       # the model's own crease stays


def test_a_groove_as_sharp_as_a_knife_is_rounded_in_a_fine_net_too():
    P, T = sheet(101, 31, 0.0003)                                # a net of 0.3 mm
    X, u = P.copy(), P[:, 0] - 0.015
    X[:, 2] = 0.6 * (np.sqrt(u ** 2 + 0.0008 ** 2) - 0.0008)     # a valley that turns by 60 degrees within some two millimetres
    e, inner = edges_of(T), (np.abs(u) < 0.012) & (np.abs(P[:, 1] - 0.0045) < 0.0035)
    assert np.array_equal(sr.soften_creases(X, T, where=inner), X)  # no edge turns by much: the rule for edges is blind here
    I = np.flatnonzero((np.abs(u) < 0.004) & (np.abs(P[:, 1] - 0.0045) < 0.001))
    a, b = sr._within(I, len(X), e, 12)
    how = lambda Q: 1 / sr.bend(Q, T, a, b).max()
    Y = sr.round_edges(X, T, radius=0.005, where=inner, rings=12, steps=400)
    d = np.linalg.norm(Y - X, axis=1)
    assert how(X) < 0.0023 and how(Y) > 0.85 * 0.005             # the pull gets weaker as the limit comes near, so it stops a little before it
    assert 1e-4 < d.max() <= 3e-3 + 1e-9 and d[~inner].max() == 0
    assert np.array_equal(sr.round_edges(X, T, radius=0.005, where=inner, rest=X, rings=12), X)       # the model's own groove stays
    assert np.array_equal(sr.round_edges(X, T, where=np.zeros(len(X))), X)


def test_folds_finer_than_the_net_go_and_wider_ones_stay():
    P, T = sheet(161, 61)
    h = np.unique(P[:, 0].round(6))[1]
    wave = lambda length: 0.0003 * np.sin(2 * np.pi * (P[:, 0] + 0.6 * P[:, 1]) / length)
    inner = (np.minimum(P[:, 0], P[:, 0].max() - P[:, 0]) > 8 * h) & (np.minimum(P[:, 1], P[:, 1].max() - P[:, 1]) > 8 * h)
    left = {}
    for length in (2.4 * h, 14 * h):
        X = P + np.c_[np.zeros((len(P), 2)), wave(length)]
        Y = sr.even_out(X, T, width=h)
        assert np.abs(Y[:, :2] - X[:, :2])[inner].max() < 1e-4     # in or out, hardly along the skin
        left[length] = Y[inner, 2].std() / X[inner, 2].std()
    assert left[2.4 * h] < 0.12 and left[14 * h] > 0.75
    share = (P[:, 0] > P[:, 0].max() / 2).astype(float)
    Y = sr.even_out(X, T, width=h, share=share)
    assert np.array_equal(Y[share == 0], X[share == 0]) and np.abs(Y - X)[share == 1].max() > 1e-6


def test_curvature_is_not_roughness_but_a_wrinkle_is():
    P, T = sheet()
    round_ = P.copy()
    round_[:, 2] = -((P[:, 0] - 0.06) ** 2 + (P[:, 1] - 0.03) ** 2) / 0.10
    inner = (P[:, 0] > 0.012) & (P[:, 0] < 0.108) & (P[:, 1] > 0.012) & (P[:, 1] < 0.048)
    assert np.abs(sr.roughness(round_, T))[inner].max() < 5e-6
    X = round_.copy()
    v = int(np.argmin(np.linalg.norm(P[:, :2] - [0.06, 0.03], axis=1)))
    X[v, 2] += 4e-4
    r = sr.roughness(X, T)
    assert np.argmax(np.abs(r)) == v and 3e-4 < r[v] < 5e-4
    Y = sr.smooth_roughness(X, T, 5e-5, where=inner)
    assert np.abs(sr.roughness(Y, T))[inner].max() < 1e-4
    assert np.linalg.norm(Y - X, axis=1).max() <= 7e-4 + 1e-9 and np.linalg.norm(Y - round_, axis=1).max() < 1e-4 + 4e-4


def test_skin_slides_within_its_surface_until_no_edge_is_stretched_too_far():
    P, T = sheet()
    s = np.clip((P[:, 0] - 0.054) / 0.012, 0, 1)
    X = P.copy()
    X[:, 0] += 0.012 * s                                         # twice as long over twelve millimetres, as before everywhere else
    X[:, 2] = 0.01 * np.sin(X[:, 0] * 40)                        # on a waved surface
    e = edges_of(T)
    rest = np.linalg.norm(P[e[:, 0]] - P[e[:, 1]], axis=1)
    how = lambda Q: (np.linalg.norm(Q[e[:, 0]] - Q[e[:, 1]], axis=1) / rest).max()
    share = np.clip(np.minimum(P[:, 0], 0.12 - P[:, 0]) / 0.02, 0, 1)
    Y = sr.slide(X, T, P, share, steps=300)
    assert how(X) > 1.9 and how(Y) < 1.6
    assert np.abs(Y[:, 2] - 0.01 * np.sin(Y[:, 0] * 40)).max() < 1e-4                    # still on the waved surface
    assert np.array_equal(Y[share == 0], X[share == 0])


def test_only_skin_near_an_overstretched_edge_slides():
    P, T = sheet(81, 21)
    X = P.copy()
    X[:, 0] += 0.004 * np.clip((P[:, 0] - 0.12) / 0.003, 0, 1)    # one row of edges more than twice as long, nothing else
    e = edges_of(T)
    rest = np.linalg.norm(P[e[:, 0]] - P[e[:, 1]], axis=1)
    how = lambda Q: (np.linalg.norm(Q[e[:, 0]] - Q[e[:, 1]], axis=1) / rest).max()
    share = np.clip(np.minimum(P[:, 0], 0.24 - P[:, 0]) / 0.02, 0, 1)
    Y = sr.ease(X, T, P, share, stretch=1.8)
    d = np.linalg.norm(Y - X, axis=1)
    assert how(X) > 2.2 and how(Y) < 1.85
    assert d.max() > 5e-4 and d[np.abs(P[:, 0] - 0.12) > 0.05].max() == 0 and np.abs(Y[:, 2]).max() < 1e-9
    assert np.array_equal(sr.ease(P, T, P, share), P)


def test_no_two_points_land_on_the_same_spot_when_put_back_on_a_ridge():
    P, T = sheet(41, 21)
    c = np.unique(P[:, 0].round(6))
    h, m = c[1] - c[0], c[20]                                      # a roof: before the ridge skin is far too long, behind it far too short, so it slides over the ridge
    q = np.interp(P[:, 0], [c[0], m - 6 * h, m, m + 6 * h, c[-1]], [-9.6 * h - (m - c[0]), -15.6 * h, 0, 1.5 * h, c[-1] - m - 4.5 * h])
    X = P.copy()
    X[:, 0], X[:, 2] = q / np.sqrt(1.25), -0.5 * np.abs(q) / np.sqrt(1.25)
    e = edges_of(T)
    rest = np.linalg.norm(P[e[:, 0]] - P[e[:, 1]], axis=1)
    Y = sr.slide(X, T, P, np.ones(len(P)), stretch=1.3, squeeze=1.6, steps=80)
    assert (np.linalg.norm(Y[e[:, 0]] - Y[e[:, 1]], axis=1) / rest).min() > 0.55    # it was below 0.01 before points could stay beside the ridge


def test_corrections_do_not_flicker_and_close_the_round():
    D = np.zeros((20, 3, 3))
    D[0, 1, 2] = 1e-3
    E = sr.steady(D)
    assert np.isclose(E.sum(), D.sum()) and E[-1, 1, 2] == E[1, 1, 2] > 0 and np.abs(np.diff(E[:, 1, 2])).max() < 3e-4
    assert sr.steady(D, closes=False)[-1].max() == 0
