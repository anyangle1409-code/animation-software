"""Tidying a model copy: long thin triangles are rewired without moving a point, seams stay, the outline follows a reference, a garment's edge becomes even."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from tidy_model import _angle, distance_to, even_rim, outline_field, swap_edges          # noqa: E402


def sheared(n=9, lean=3.0):
    """A flat sheet whose triangles are long and thin because the rows are shifted against each other along the edges."""
    X, Y = np.meshgrid(np.arange(n), np.arange(n))
    P = np.column_stack([(X + lean * Y).ravel(), Y.ravel(), np.zeros(n * n)]).astype(float) * 0.01
    i = (np.arange(n - 1)[:, None] * n + np.arange(n - 1)).ravel()
    return P, np.vstack([np.column_stack([i, i + 1, i + n + 1]), np.column_stack([i, i + n + 1, i + n])])


def smallest(P, T):
    return min(np.degrees(_angle(P[T[:, k]], P[T[:, (k + 1) % 3]], P[T[:, (k + 2) % 3]])).min() for k in range(3))


def area(P, T):
    return np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1).sum() / 2


def tube(radius, z=np.linspace(0.8, 1.5, 36), m=48):
    a = np.arange(m) * 2 * np.pi / m
    r = np.asarray(radius(z))[:, None]
    P = np.column_stack([(r * np.cos(a)).ravel(), (r * np.sin(a)).ravel(), np.repeat(z, m)])
    i, j = np.meshgrid(np.arange(len(z) - 1), np.arange(m), indexing="ij")
    q = lambda i, j: (i * m + j % m).ravel()
    return P, np.vstack([np.column_stack([q(i, j), q(i, j + 1), q(i + 1, j)]), np.column_stack([q(i, j + 1), q(i + 1, j + 1), q(i + 1, j)])])


def test_thin_triangles_become_better_and_the_surface_stays():
    P, T = sheared()
    n, corner, rec = swap_edges(P, T, T, np.ones(len(P), bool))
    assert rec["swapped_edges"] > 0 and smallest(P, n) > smallest(P, T)
    assert np.array_equal(corner, n)                                       # what belongs to a corner goes with it
    assert abs(area(P, n) - area(P, T)) < 1e-9 and rec["surface_moves_at_most_mm"] < 1e-6
    e = np.sort(np.vstack([n[:, [0, 1]], n[:, [1, 2]], n[:, [2, 0]]]), axis=1)
    assert np.unique(e, axis=0, return_counts=True)[1].max() == 2           # every edge still joins two triangles at most
    assert (np.cross(P[n[:, 1]] - P[n[:, 0]], P[n[:, 2]] - P[n[:, 0]])[:, 2] > 0).all()


def test_seams_materials_and_protected_points_are_left_alone():
    P, T = sheared()
    uv = np.arange(2 * T.size, dtype=float).reshape(-1, 2)                  # every corner has its own place in the picture: a seam at every edge
    L = np.arange(T.size).reshape(-1, 3)
    everywhere = np.ones(len(P), bool)
    assert swap_edges(P, T, L, everywhere, uv=uv)[2]["swapped_edges"] == 0
    assert swap_edges(P, T, T, everywhere, material=np.arange(len(T)))[2]["swapped_edges"] == 0
    assert swap_edges(P, T, T, ~everywhere)[2]["swapped_edges"] == 0


def test_a_sharp_fold_is_not_cut_across():
    P = np.array([[0, 0, 0], [1, 0, 0], [0.5, 0.1, 0], [0.5, 0, 0.1]]) * 0.01
    T = np.array([[0, 1, 2], [1, 0, 3]])
    assert swap_edges(P, T, T, np.ones(4, bool))[2]["swapped_edges"] == 0


def test_the_outline_follows_the_reference_only_between_the_heights():
    wide, slim = (lambda z: np.full(len(z), 0.17)), (lambda z: 0.17 - 0.03 * np.exp(-((z - 1.1) / 0.05) ** 2))
    P, T = tube(wide)
    Q, U = tube(slim)
    d = outline_field(P, T, Q, U, (0.98, 1.02), (1.2, 1.25))(P)
    r = np.linalg.norm((P + d)[:, :2], axis=1)
    assert np.abs(r[np.abs(P[:, 2] - 1.1) < 0.011] - 0.14).max() < 0.003
    assert np.abs(d[(P[:, 2] < 0.98) | (P[:, 2] > 1.25)]).max() == 0 and np.abs(d[:, 2]).max() == 0


def test_the_rim_of_a_garment_becomes_even_and_the_legs_stay():
    P, _ = tube(lambda z: np.full(len(z), 0.16), z=np.linspace(0.8, 1.0, 11))
    a = np.arctan2(P[:, 1], P[:, 0])
    slope = 0.02 * np.sin(a)                                                # higher at the back: wanted
    P[:, 2] += slope + np.where(np.abs(a) < 0.3, 0.02, 0.0)                 # and a step at one side: not wanted
    up = even_rim(P)
    top = P[:, 2] > 0.965
    low = P[:, 2] < 0.86
    rough = lambda z: np.abs(np.diff(z[np.argsort(a[-48:])])).max()
    assert rough((P[:, 2] + up)[-48:]) < 0.5 * rough(P[-48:, 2])
    assert np.abs(up[low]).max() == 0 and np.abs(up[top]).max() < 0.02


def test_edges_run_along_a_ridge_of_the_reference_instead_of_across():
    """Four points on a fold line and beside it: the edge that cuts through the fold is swapped for the one on top of it, and nowhere else."""
    n = 9
    X, Y = np.meshgrid(np.arange(n), np.arange(n))
    roof = lambda p: np.column_stack([p[:, 0], p[:, 1], 0.004 - 0.6 * np.abs(p[:, 0] - p[:, 1])])
    P = roof(np.column_stack([X.ravel(), Y.ravel()]) * 0.01)                # the ridge runs along the diagonal
    i = (np.arange(n - 1)[:, None] * n + np.arange(n - 1)).ravel()
    across = np.vstack([np.column_stack([i, i + 1, i + n]), np.column_stack([i + 1, i + n + 1, i + n])])
    along = np.vstack([np.column_stack([i, i + 1, i + n + 1]), np.column_stack([i, i + n + 1, i + n])])
    far = distance_to(P, along, near=12)
    T, _, rec = swap_edges(P, across, across, np.ones(len(P), bool), follow=far)
    assert rec["swapped_edges"] == n - 1
    assert far(P[across].mean(1)).max() > 0.0005 and far(P[T].mean(1)).max() < 1e-6
