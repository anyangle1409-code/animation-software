"""Bone weights and shapes made for one movement (hgpt_engine/compact.py). Synthetic surfaces only."""
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from hgpt_engine import compact as cp                    # noqa: E402
from hgpt_engine import runtime as rt                    # noqa: E402
from synthetic import tube                               # noqa: E402

N_POSES, TOP = 13, 150.0


def turn(deg):
    a = np.radians(deg)
    return np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])


@pytest.fixture(scope="module")
def bent():
    """A tube along z whose upper half is a second bone that turns far (150 deg) about the middle; a third bone sits far away.

    The skin of the joint is what a solver would deliver: it follows both halves without collapsing and bulges a little.
    """
    co, tris = tube(rings=41, seg=20)[:2]
    co = np.asarray(co, float)
    z = co[:, 2] - co[:, 2].mean()
    s = np.clip(z / 0.06 * 0.5 + 0.5, 0, 1)
    s = s * s * (3 - 2 * s)
    mid = np.array([co[:, 0].mean(), co[:, 1].mean(), co[:, 2].mean()])
    S, P = [], []
    for a in TOP * (0.5 - 0.5 * np.cos(np.pi * np.arange(N_POSES) / (N_POSES - 1))):
        M = np.tile(np.eye(4)[:3], (4, 1, 1))
        M[2, :, :3], M[2, :, 3] = turn(a), mid - turn(a) @ mid
        S.append(M)
        X = np.stack([turn(a * w) @ (p - mid) + mid for p, w in zip(co, s)])
        P.append(X + 0.004 * np.sin(np.radians(a)) * np.exp(-(z / 0.04) ** 2)[:, None] * (co - mid) * [1, 1, 0] / 0.05)
    W = np.zeros((len(co), 4), np.float32)
    W[:, 1], W[:, 2] = 1 - s, s
    W[0] = [0, 0, 0, 1]                                  # a single point of the third bone, at one end of the tube
    return co, np.asarray(tris), W, np.array(S), np.array(P), z


def test_every_point_follows_the_bone_it_moves_with(bent):
    co, tris, W, S, P, z = bent
    pts = np.arange(1, len(co))
    b, w = cp.follow_weights(co, tris, W, S, P, pts, rounds=4, reach=0.05)
    assert b.shape == w.shape == (len(pts), 4) and np.allclose(w.sum(1), 1) and (w >= 0).all()
    share = lambda bone: np.where(b == bone, w, 0).sum(1)
    assert (share(1) + share(3))[z[pts] < -0.12].min() > 0.95 and share(2)[z[pts] > 0.12].min() > 0.95    # bones 1 and 3 both stand still
    far = np.linalg.norm(co[pts] - co[0], axis=1) > 0.12
    assert share(3)[far].max() == 0                      # a bone that carries nothing nearby never takes part
    assert 0.2 < share(2)[np.abs(z[pts]) < 0.004].mean() < 0.8


def test_few_shapes_are_enough_and_the_report_tells_the_truth(bent):
    co, tris, W, S, P, z = bent
    pts = np.arange(1, len(co))
    few, more, all_ = (cp.compact(co, tris, W, S, P, k, points=pts, rounds=4, reach=0.05) for k in (3, 6, N_POSES))
    print("worst mm with 3, 6 and all shapes:", [round(r["off_mm"].max(), 3) for r in (few, more, all_)])
    assert more["off_mm"].max() < 0.2 and more["off_mm"].max() < 0.2 * few["off_mm"].max()
    assert all_["off_mm"].max() < 0.01                   # shapes beyond what the movement needs must not disturb it
    assert np.abs(np.linalg.norm(more["positions"] - P, axis=2).max(0) * 1000 - more["off_mm"]).max() < 1e-3
    # what is reported must be what the bones and shapes really give
    k = 9
    X = co.copy()
    X[more["moved"]] += np.tensordot(more["curves"][k], more["shapes"], axes=(0, 0))
    M = np.einsum("vk,vkij->vij", more["weights"].astype(float), S[k][more["bones"]])
    assert np.abs(np.einsum("vij,vj->vi", M[:, :, :3], X) + M[:, :, 3] - more["positions"][k]).max() < 1e-6


def test_first_course_is_constant_and_emphasis_brings_a_pose_closer(bent):
    co, tris, W, S, P, z = bent
    D = np.random.default_rng(3).normal(0, 1e-3, (N_POSES, 50, 3)) + 0.01
    c, s = cp.few_courses(D, 4)
    assert np.ptp(c[:, 0]) < 1e-9 and np.allclose(np.tensordot(c[:, :1], s[:1], axes=(1, 0)).mean(0), D.mean(0), atol=1e-6)
    err = lambda c, s: np.linalg.norm(np.tensordot(c, s, axes=(1, 0)) - D, axis=2).mean(1)
    still = np.tile(D[:1], (N_POSES, 1, 1))              # nothing but the constant part: further shapes must stay empty
    c5, s5 = cp.few_courses(still, 5)
    assert np.abs(np.tensordot(c5, s5, axes=(1, 0)) - still).max() < 1e-7
    e = np.ones(N_POSES)
    e[6] = 50.0
    assert err(*cp.few_courses(D, 4, e))[6] < 0.3 * err(c, s)[6]
    assert err(*cp.few_courses(D, N_POSES))[6] < 1e-6    # as many as poses: nothing is lost


def test_a_small_place_is_not_outvoted_when_points_far_off_count_more():
    """A wide surface with seven strong courses and twelve points with a course of their own: with seven shapes the small place loses."""
    rng = np.random.default_rng(11)
    poses, n, own = 30, 4000, 12
    courses, _ = np.linalg.qr(rng.normal(size=(poses, 8)))
    D = np.einsum("pc,cnk->pnk", courses[:, :7] * np.linspace(1, .4, 7), rng.normal(0, 2e-3, (7, n, 3)))
    D[:, :own] = np.einsum("p,nk->pnk", courses[:, 7], rng.normal(0, 8e-3, (own, 3)))
    off = lambda c, s: np.linalg.norm(np.tensordot(c, s, axes=(1, 0)) - D, axis=2).max(0) * 1000
    plain, fair = cp.few_courses(D, 7), cp.few_courses(D, 7, fair=6)
    a, b = off(*plain), off(*fair)
    print("largest error mm, plain and fair: small place", a[:own].max().round(3), b[:own].max().round(3), "elsewhere", a[own:].max().round(3), b[own:].max().round(3))
    assert a[:own].max() > 2 * a[own:].max()             # the plain solution gives the small place up
    assert b.max() < 0.7 * a.max()
    for rounds in (1, 3):                                # never worse than the plain solution, whatever the number of rounds
        assert off(*cp.few_courses(D, 7, fair=rounds)).max() <= a.max() + 1e-4
    again = cp.few_courses(D, 7, fair=0)                 # the option switched off changes nothing at all
    assert all(np.array_equal(x, y) for x, y in zip(plain, again))


def test_points_without_a_bone_nearby_are_refused(bent):
    co, tris, W, S, P, z = bent
    far = np.r_[co, [[5.0, 0, 0]]]
    with pytest.raises(ValueError, match="without any bone"):
        cp.follow_weights(far, tris, np.r_[W, [[0, 0, 0, 0]]].astype(np.float32), S, np.concatenate([P, np.zeros((len(P), 1, 3))], 1), np.arange(len(far)))


def test_weights_from_outside_are_checked():
    class M:
        name, w = "skin", np.zeros((3, 6))
    good = np.tile([.7, .3, 0, 0], (3, 1))
    b, w = rt.checked_weights(M, np.zeros((3, 4), int), good)
    assert w.dtype == np.float32 and np.allclose(w.sum(1), 1)
    for bones, weights in ((np.zeros((2, 4), int), good[:2]), (np.zeros((3, 4), int), good * 1.1), (np.zeros((3, 4), int), np.tile([1.3, -.3, 0, 0], (3, 1)))):
        with pytest.raises(ValueError):
            rt.checked_weights(M, bones, weights)


def test_weights_are_matched_by_bone_name(tmp_path):
    from build_runtime import own_weights
    from compact_movement import emphasis
    np.savez(tmp_path / "w.npz", mesh="skin", bone_names=np.array(["b", "a"]), bones=np.array([[0, 1, 0, 0]]), weights=np.float32([[.6, .4, 0, 0]]))
    bones, w = own_weights(tmp_path / "w.npz", ["root", "a", "b"])["skin"]
    assert list(bones[0]) == [2, 1, 2, 2] and w[0, 0] == pytest.approx(.6)
    assert list(emphasis("2-3:2.5,5-9:4", [0, 2, 3, 4, 6])) == [1, 2.5, 2.5, 1, 4]
