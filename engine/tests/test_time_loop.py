"""Steadying over time follows the order in which the poses are really played."""
import numpy as np
from hgpt_engine.layers import smooth_in_time
from hgpt_engine.runtime import runs_round


def test_the_order_of_the_poses_is_recognised():
    assert runs_round([*range(8), *range(8)], 8)
    assert not runs_round([*range(8), *range(6, 0, -1), *range(8)], 8)
    assert not runs_round([0, 0, 0], 1)


def test_a_loop_that_moves_on_gets_no_jump_where_it_starts_again():
    a = 2 * np.pi * np.arange(80) / 80 + 0.4                      # the movement is under way where the repetition starts again
    D = np.stack([np.cos(a), np.sin(a), 0 * a], 1)[:, None] * 0.02
    bend = lambda X: np.linalg.norm(np.roll(X, -1, 0) - 2 * X + np.roll(X, 1, 0), axis=2).max()
    assert bend(smooth_in_time(D, 80, 1.1, True)) < 1.01 * bend(D)
    assert bend(smooth_in_time(D, 80, 1.1, False)) > 5 * bend(D)    # what happened before


def test_a_mirrored_movement_is_as_before():
    D = np.random.default_rng(1).normal(size=(9, 4, 3))
    assert np.array_equal(smooth_in_time(D, 9), smooth_in_time(D, 9, 1.1, False))
