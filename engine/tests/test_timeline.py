"""Neighbours in time: what is solved pose by pose may not snap, held poses count as held, and the movement of the limb itself is not smoothed away."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hgpt_engine import timeline as tl  # noqa: E402
from hgpt_engine.rotations import axis_angle  # noqa: E402

UP_AND_DOWN = [0] * 6 + list(range(1, 21)) + [20] * 6 + list(range(20, 0, -1)) + [0] * 2


def test_weights_add_up_and_a_held_pose_leans_on_itself():
    W = tl.weights(UP_AND_DOWN, sigma=2.0)
    assert W.shape == (21, 21) and W.sum(1) == pytest.approx(np.ones(21)) and (W >= 0).all()
    assert W[0, 0] > 0.6 and W[20, 20] > 0.5, "a pose that is held"
    assert W[10, 10] == pytest.approx(W[10].max()) and W[10, 7] == pytest.approx(W[10, 13], rel=1e-9), "a pose in the middle of the way leans on both sides alike"


def test_a_loop_joins_its_ends():
    ring = list(range(12))
    assert tl.weights(ring, sigma=1.5)[0, 11] > 0.1 and tl.weights(ring, sigma=1.5, loop=False)[0, 11] == 0


def test_no_steadying_and_poses_nobody_shows():
    assert (tl.weights([0, 1, 2], sigma=0) == np.eye(3)).all()
    W = tl.weights([0, 1, 2, 1], count=4, sigma=1.0)
    assert W[3] == pytest.approx([0, 0, 0, 1])


def test_points_follow_the_bone_that_moves_them():
    """A turning limb beside a resting trunk: smoothing in the bones' own frames leaves both exactly as they are; a snap is spread out."""
    rng = np.random.default_rng(1)
    P, n = rng.uniform(-.2, .2, (40, 3)), 21
    limb = np.arange(40) >= 20
    turn = [np.eye(4) for _ in range(n)]
    for f in range(n):
        turn[f][:3, :3] = axis_angle([0, 0, 1.0], 6.0 * f)
        turn[f][:3, 3] = [0.01 * f, 0, 0]
    moves = np.array([[np.eye(4), T] for T in turn])
    X = np.array([np.where(limb[:, None], P @ T[:3, :3].T + T[:3, 3], P) for T in turn])
    own = tl.carriers(X, moves)
    assert (own == limb).all()
    W = tl.weights(UP_AND_DOWN, sigma=2.5)
    assert tl.evened(X, moves, W) == pytest.approx(X, abs=1e-12)
    S = X.copy()
    S[11:, 5] += [0, 0, .030]                                    # one point snaps by 30 mm between two frames
    E = tl.evened(S, moves, W)
    second = lambda Y: np.abs(np.diff(Y[:, 5, 2], 2)).max()
    assert second(S) == pytest.approx(.030) and second(E) < .0015
    assert np.delete(E, 5, 1) == pytest.approx(np.delete(X, 5, 1), abs=1e-12), "its neighbours are left alone"


def test_whether_an_exercise_closes():
    a = {"arm": np.eye(4)}
    b = {"arm": np.eye(4)}
    b["arm"][:3, :3] = axis_angle([1.0, 0, 0], 1.0)
    assert tl.closes(a, dict(a)) and tl.closes(a, {}) and not tl.closes(a, b)


def test_a_correction_that_comes_and_goes_is_kept_nearly_whole_where_it_is_needed():
    W = tl.weights(np.arange(40), sigma=2.0)
    v = np.zeros(40)
    v[18:23] = 1.0
    h = tl.held(v, W)
    assert h[20] > 0.9 and h[5] < 1e-3 and h.max() <= 1 + 1e-12                  # full where needed, nothing far away, never more than asked
    assert np.abs(np.diff(h)).max() < 0.5 and (h >= W @ v - 1e-12).all()         # no switch, and at least the plain average
    assert np.allclose(tl.held(np.full(40, 0.3), W), 0.3) and np.all(tl.held(-v, W) == 0)
