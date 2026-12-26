"""The surface verifier must find defects wherever they are, and must say what it did not look at."""
import numpy as np
import pytest

from hgpt_engine import mesh_checks as mc
from hgpt_engine import meshops as mo
from hgpt_engine.coverage import FAST, FULL
from synthetic import edges_of, tube

N = 32


def still(co):
    return lambda t: co


@pytest.fixture(scope="module")
def ctx():
    co, tris = tube(rings=24, seg=20, radius=0.05, length=0.5)
    return mc.SurfaceContext(co, tris, edges_of(tris), None, "tube")


def pinch(co, k):
    """Pull one ring far out: a stretch of several times its length."""
    X = co.copy()
    m = np.abs(co[:, 2] - 0.25) < 0.012
    X[m, :2] *= k
    return X


def rows(cl, prefix):
    return [r for r in cl.rows if r["id"].startswith(prefix)]


def run(ctx, fn, mode, **kw):
    return mc.check_surface(ctx, fn, N, None, mode=mode, step=4, workers=1, **kw)[0]


def test_unchanged_surface_passes_with_complete_coverage(ctx):
    cl = run(ctx, still(ctx.rest), FULL)
    assert all(r["level"] == "ok" for r in cl.rows)
    assert cl.summary()["coverage"] == "COMPLETE"
    assert all(r["coverage"]["dims"]["frames"] == [N, N] for r in cl.rows)


def test_defect_in_a_frame_the_old_sampling_skipped(ctx):
    """v0.2 looked at every 4th frame. A defect in frame 18 only was invisible to it."""
    bad = pinch(ctx.rest, 3.0)
    fn = lambda t: bad if abs(t - 18) < 0.25 else ctx.rest
    fast, full = run(ctx, fn, FAST), run(ctx, fn, FULL)
    assert all(r["level"] == "ok" for r in fast.rows), "the sampled mode does not see it"
    assert not fast.summary()["coverage"] == "COMPLETE"
    assert "SAMPLED - INCOMPLETE" in fast.rows[0]["coverage"]["label"]
    hit = [r for r in full.rows if r["level"] == "fail"]
    assert hit and all(r["frame"] == 18 for r in hit)


def test_defect_between_two_frames(ctx):
    """Fine at every whole frame, broken half-way: only the in-between samples can show it."""
    bad = pinch(ctx.rest, 3.0)
    fn = lambda t: bad if abs(t - 10.5) < 0.2 else ctx.rest
    assert all(r["level"] == "ok" for r in run(ctx, fn, FULL, subframes=0).rows)
    hit = [r for r in run(ctx, fn, FULL, subframes=1).rows if r["level"] == "fail"]
    assert hit and all(r["frame"] == 10.5 for r in hit)


def test_known_stretch_is_measured_correctly(ctx):
    cl = run(ctx, lambda t: ctx.rest * [1, 1, 1.9], FULL)
    r = rows(cl, "skin.stretch_v02_region")[0]
    assert r["value"] == pytest.approx(1.9, abs=1e-3) and r["level"] == "warn"
    cl = run(ctx, lambda t: ctx.rest * [1, 1, 2.5], FULL)
    assert rows(cl, "skin.stretch_v02_region")[0]["level"] == "fail"


def test_known_squeezing_is_measured_correctly(ctx):
    r = rows(run(ctx, lambda t: ctx.rest * [1, 1, 0.2], FULL), "skin.squeeze_v02_region")[0]
    assert r["value"] == pytest.approx(5.0, rel=1e-3) and r["level"] == "fail"


def test_new_self_crossing_is_found_and_old_ones_are_not_blamed(ctx):
    a, ta = tube(rings=10, seg=12, radius=0.03, length=0.2)
    b = a + [0.10, 0, 0]
    co, tris = np.vstack([a, b]), np.vstack([ta, ta + len(a)])
    c = mc.SurfaceContext(co, tris, edges_of(tris), None)
    X = co.copy()
    X[len(a):, 0] -= 0.055                               # the tubes now cut through each other
    r = rows(run(c, lambda t: X if t == 7 else co, FULL), "skin.cuts_through_itself.other")[0]
    assert r["level"] == "fail" and r["frame"] == 7 and r["value"] > 0 and r["highlight"]["points"]
    c2 = mc.SurfaceContext(X, tris, edges_of(tris), None)      # already crossing in the resting model
    r = rows(run(c2, still(X), FULL), "skin.cuts_through_itself.other")[0]
    assert r["level"] == "ok" and r["value"] == 0
    r = rows(run(c2, still(X), FULL), "skin.cuts_through_itself.source")[0]      # but it is not kept quiet either
    assert r["level"] == "fail" and r["value"] == len(c2.base) > 0 and r["layer"] == "source mesh"
    assert rows(run(c, still(co), FULL), "skin.cuts_through_itself.source")[0]["level"] == "ok"


def test_standing_pose_leak_is_found(ctx):
    X = ctx.rest.copy()
    X[3] += [0, 0, 0.0004]
    r = rows(run(ctx, still(ctx.rest), FULL, rest_positions=X), "skin.standing_unchanged")[0]
    assert r["level"] == "fail" and r["value"] == pytest.approx(0.4, abs=1e-6)
    assert rows(run(ctx, still(ctx.rest), FULL, rest_positions=ctx.rest), "skin.standing_unchanged")[0]["level"] == "ok"


def test_volume_change_is_found(ctx):
    r = rows(run(ctx, lambda t: ctx.rest * 1.02, FULL), "skin.volume")[0]
    assert r["level"] == "fail" and r["value"] == pytest.approx((1.02 ** 3 - 1) * 100, abs=0.01)


def test_shuffled_vertices_do_not_pass_as_deformation(ctx):
    """Measuring against the wrong vertex order must not look like a plausible result."""
    P = np.random.default_rng(1).permutation(len(ctx.rest))
    cl = run(ctx, still(ctx.rest[P]), FULL)
    assert rows(cl, "skin.stretch_v02_region")[0]["level"] == "fail"


def test_smoothness_finds_a_popping_frame(ctx):
    slow = lambda t: ctx.rest + [0, 0, 0.001 * t]
    pop = lambda t: slow(t) + ([0.01, 0, 0] if t == 9 else 0)
    assert mc.motion_smoothness(slow, N, slow)["skin_max"] < 1e-6
    r = mc.motion_smoothness(pop, N, slow)
    assert r["skin_max"] == pytest.approx(20.0, abs=1e-6) and r["skin_frame"] in (8, 9, 10)


# ---- stretch over a patch of fixed size
def flat(n, size=0.06, jitter=0.0):
    g = np.linspace(0, size, n)
    x, y = np.meshgrid(g, g, indexing="ij")
    P = np.column_stack([x.ravel(), y.ravel(), np.zeros(n * n)])
    if jitter:
        inner = (P[:, :2] > 1e-9).all(1) & (P[:, :2] < size - 1e-9).all(1)
        P[inner, :2] += np.random.default_rng(1).uniform(-jitter, jitter, (inner.sum(), 2)) * size / (n - 1)
    i = (np.arange(n - 1)[:, None] * n + np.arange(n - 1)[None]).ravel()
    return P, np.vstack([np.column_stack([i, i + n, i + 1]), np.column_stack([i + 1, i + n, i + n + 1])])


def test_pairs_within_finds_every_pair():
    r = np.random.default_rng(3)
    A, B = r.uniform(0, 1, (300, 3)), r.uniform(-0.2, 1.1, (400, 3))
    i, j = mo.pairs_within(A, B, 0.13)
    want = np.argwhere(np.linalg.norm(A[:, None] - B[None], axis=2) <= 0.13)
    assert sorted(zip(i.tolist(), j.tolist())) == sorted(map(tuple, want.tolist())) and len(want) > 200


@pytest.mark.parametrize("n", (13, 31, 61))
def test_an_even_stretch_reads_the_same_on_coarse_and_fine_meshes(n):
    P, T = flat(n, jitter=0.25)
    F = np.array([[1.7, 0.3, 0], [0, 0.6, 0], [0, 0, 1.0]])
    turn = np.linalg.qr(np.random.default_rng(2).normal(size=(3, 3)))[0]
    big, small = mo.PatchStrain(P, T)(P @ F.T @ turn.T + 0.3)
    s = np.linalg.svd(F[:2, :2], compute_uv=False)
    np.testing.assert_allclose(big, s[0], atol=1e-6)
    np.testing.assert_allclose(small, s[1], atol=1e-6)


def test_a_single_short_edge_does_not_decide_but_a_stretched_centimetre_does():
    P, T = flat(31)                                              # edges of 2 mm
    k = int(np.argmin(np.linalg.norm(P - [0.03, 0.03, 0], axis=1)))
    near = P.copy()
    near[k] = P[k + 1] + (P[k] - P[k + 1]) * 0.1                 # one point only 0.2 mm beside its neighbour
    X = near.copy()
    X[k] = near[k + 1] + (near[k] - near[k + 1]) * 4             # and it moves by 0.6 mm
    edge = mo.edge_stretch(near, X, np.array([[k, k + 1]]))[0][0]
    big, _ = mo.PatchStrain(near, T)(X)
    assert edge == pytest.approx(4) and big.max() < 1.5
    X = P.copy()
    m = (P[:, 0] > 0.02) & (P[:, 0] < 0.04)
    X[:, 0] = np.where(P[:, 0] <= 0.02, P[:, 0], np.where(m, 0.02 + (P[:, 0] - 0.02) * 2.5, P[:, 0] + 0.03))
    big, _ = mo.PatchStrain(P, T)(X)
    assert big[k] == pytest.approx(2.5, abs=1e-6)


def test_the_wall_across_a_closed_fold_does_not_count():
    P, T = flat(31)
    Q = P.copy()
    Q[:, 2] -= 0.001                                             # a second wall one millimetre below, facing the other way
    A, U = np.vstack([P, Q]), np.vstack([T, T[:, [0, 2, 1]] + len(P)])
    X = np.vstack([P * [2, 1, 1], Q])
    big, _ = mo.PatchStrain(A, U)(X)
    np.testing.assert_allclose(big[:len(P)], 2, atol=1e-6)
    np.testing.assert_allclose(big[len(P):], 1, atol=1e-6)
