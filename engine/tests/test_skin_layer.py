"""The skin that slides over the solved flesh: exact at rest, evens out stretch, parts crossing skin, never makes things worse."""
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import meshops as mo  # noqa: E402
from hgpt_engine.rotations import axis_angle  # noqa: E402
from hgpt_engine.skin_layer import SkinLayer  # noqa: E402

I3 = np.eye(3)


def tube_layer(options=None, rings=61, seg=28):
    P, T = synthetic.tube(rings=rings, seg=seg, radius=0.045, length=0.36)
    P = P * [1 + 0, 1, 1]
    P[:, :2] *= (1 + 0.04 * np.sin(P[:, 2] * 90))[:, None]                    # some relief to keep
    return P, T, SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), options)


def strip_stretch(P, factor=3.0, lo=0.16, hi=0.20):
    """Flesh that gets ``factor`` times longer in one short strip only, as bone skinning does it. Returns positions and gradients."""
    z = P[:, 2]
    X = P.copy()
    X[:, 2] = z + (factor - 1) * np.clip(z - lo, 0, hi - lo)
    F = np.broadcast_to(I3, (len(P), 3, 3)).copy()
    F[(z > lo) & (z < hi), 2, 2] = factor
    return X, F


def ratios(L, y):
    return np.linalg.norm(y[L.edges[:, 0]] - y[L.edges[:, 1]], axis=1) / L.edge_rest


def test_rest_is_exact():
    P, T, L = tube_layer()
    y, rec = L.relax(P.copy(), np.broadcast_to(I3, (len(P), 3, 3)))
    assert np.array_equal(y, P) and rec["crossings"] == 0


def test_turned_flesh_gives_the_same_skin_turned():
    P, T, L = tube_layer()
    R, t = axis_angle([1, 2, 3], 75), np.array([0.2, -0.1, 0.4])
    y, rec = L.relax(P @ R.T + t, np.broadcast_to(R, (len(P), 3, 3)))
    assert np.abs(y - (P @ R.T + t)).max() < 5e-5, "relief and size stay as they are"


def test_skin_slides_so_that_stretch_spreads_out():
    P, T, L = tube_layer()
    X, F = strip_stretch(P)
    y, rec = L.relax(X, F)
    glued, slid = ratios(L, X), ratios(L, y)
    assert glued.max() > 2.9 and slid.max() < 0.75 * glued.max()
    assert rec["crossings"] == 0 and rec["off_flesh_mm"] < 3.0, "it slides on the flesh, it does not leave it"


def test_far_out_edges_pull_harder():
    """Between two held ends the skin is 1.8 times too short: it cannot be cured, but it is shared out more evenly."""
    P, T, _ = tube_layer()
    X, F = strip_stretch(P, 6.0)
    w = ((P[:, 2] > 0.05) & (P[:, 2] < 0.31)).astype(float)
    r = {}
    for g in (0.0, 40.0):
        L = SkinLayer(P, T, np.arange(len(P)), w, {"limit_gain": g})
        y, rec = L.relax(X, F)
        assert rec["crossings"] == 0 and not rec["limit_pull_undone"]
        r[g] = ratios(L, y)
    assert r[40.0].max() < r[0.0].max() - 0.02 < 1.85
    assert r[40.0].min() >= r[0.0].min() - 1e-6


def test_squeezed_skin_can_be_held_harder_than_stretched_skin():
    """A strip pushed together to a third of its length: with its own, larger strength the squeeze is shared out over a longer piece; stretched skin does not notice it."""
    P, T, _ = tube_layer()
    w = ((P[:, 2] > 0.05) & (P[:, 2] < 0.31)).astype(float)
    least, most = {}, {}
    for g in (0.0, 300.0):
        L = SkinLayer(P, T, np.arange(len(P)), w, {"limit": (0.9, 1.55), "limit_gain": 1.0, "squeeze_gain": g})
        least[g] = ratios(L, L.relax(*strip_stretch(P, 1 / 3))[0]).min()
        most[g] = ratios(L, L.relax(*strip_stretch(P, 3.0))[0]).max()
    assert least[300.0] > least[0.0] + 0.01
    assert abs(most[300.0] - most[0.0]) < 1e-3


def test_the_last_pass_finds_its_pulls_anew_when_asked():
    """Pulls taken over from an earlier pass change the skin of the last pass; with ``settle_rounds`` it finds its own, which open squeezed skin."""
    P, T, _ = tube_layer()
    w = ((P[:, 2] > 0.05) & (P[:, 2] < 0.31)).astype(float)
    X, F = strip_stretch(P, 1 / 3)
    o = {"limit": (0.9, 1.55), "squeeze_gain": 300.0}
    free = SkinLayer(P, T, np.arange(len(P)), w, o)
    out = {}
    for n in (0, 4):
        L = SkinLayer(P, T, np.arange(len(P)), w, {**o, "settle_rounds": n})
        state = (None, np.zeros(len(P), bool), np.ones(len(P)))
        out[n] = [L.relax(X, F, state, X, fixed=np.full(len(L.edges), g))[0] for g in (1.0, 50.0)]
    assert np.abs(out[0][0] - out[0][1]).max() > 1e-4
    assert np.abs(out[4][0] - out[4][1]).max() < 1e-12
    assert ratios(free, out[4][0]).min() > ratios(free, out[0][0]).min() + 0.01            # better than a pass without any harder pull


def test_harder_pull_is_undone_when_it_brings_crossings(monkeypatch):
    """The pull is an improvement only as long as the skin stays clean; otherwise the last clean skin is returned."""
    P, T, L = tube_layer()
    X, F = strip_stretch(P, 4.0)
    plain = SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"limit_gain": 0.0}).relax(X, F)[0]
    calls = []

    def crossings(y):
        calls.append(1)
        return np.zeros((0, 2), int) if len(calls) == 1 else np.array([[40, 900]])
    monkeypatch.setattr(L, "crossings", crossings)
    y, rec = L.relax(X, F)
    assert rec["limit_pull_undone"] and rec["crossings"] == 0
    assert np.abs(y - plain).max() < 1e-9
    assert len(calls) > 2, "it did try to part them first"


def test_only_the_spot_that_cannot_be_parted_loses_the_limit(monkeypatch):
    """One place where the harder pull brings back a crossing must not take the limit off all other skin."""
    P, T, L = tube_layer()
    X, F = strip_stretch(P, 4.0)
    plain = SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"limit_gain": 0.0}).relax(X, F)[0]
    full = L.relax(X, F)[0]
    calls, bad = [], 2 + L.o["contact_rounds"]

    def crossings(y):                                            # clean at first, tangled for as long as the first harder pull is tried, then clean
        calls.append(1)
        return np.array([[40, 41]]) if 1 < len(calls) <= bad else np.zeros((0, 2), int)
    monkeypatch.setattr(L, "crossings", crossings)
    y, rec = L.relax(X, F)
    assert not rec["limit_pull_undone"] and 0 < rec["limit_pull_spared"] < 0.5 * len(P)
    E = np.unique(np.sort(np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1), axis=0)
    longest = lambda y: (np.linalg.norm(y[E[:, 0]] - y[E[:, 1]], axis=1) / np.linalg.norm(P[E[:, 0]] - P[E[:, 1]], axis=1)).max()
    assert longest(y) < 0.5 * (longest(plain) + longest(full)), "the rest is still held within its range"


def test_the_harder_pull_is_first_halved_before_it_is_given_up(monkeypatch):
    """With ``spare_share`` the spot that crosses again keeps a share of the limit; by default it loses all of it, as before."""
    P, T, _ = tube_layer()
    X, F = strip_stretch(P, 4.0)
    strip = np.nonzero((P[:, 2] > 0.16) & (P[:, 2] < 0.20))[0][:2]
    got = {}
    for share in (0.0, 0.5):
        L = tube_layer({"spare_share": share})[2]
        calls, bad = [], 2 + L.o["contact_rounds"]

        def crossings(y):
            calls.append(1)
            return np.array([[strip[0] * 2, strip[0] * 2 + 1]]) if 1 < len(calls) <= bad else np.zeros((0, 2), int)
        monkeypatch.setattr(L, "crossings", crossings)
        y, rec = L.relax(X, F)
        assert rec["limit_pull_spared"] > 0 and rec["spared_at"] is not None
        got[share] = ratios(L, y).max()
    assert got[0.5] < got[0.0], got


def bend(L, y):
    """Largest angle (degrees) between neighbouring triangles."""
    return np.abs(L.faces.signed_dihedral(y, L.T))


def test_a_pinched_triangle_is_rounded_off_and_nothing_else_moves():
    """The flesh has one point pushed in: solved plainly the skin follows it into a sharp dent; with the rule it keeps a radius."""
    P, T, _ = tube_layer()
    i = 30 * 28 + 7                                                            # a point half way along the tube
    X = P.copy()
    X[i] -= 0.016 * mo.vertex_normals(P, T)[i]
    F = np.broadcast_to(I3, (len(P), 3, 3))
    got = {}
    for rounds in (0, 12):
        L = SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"fold_rounds": rounds, "bend_mm": 1.5, "membrane_mm": 1.0})
        got[rounds], rec = L.relax(X, F)
        assert rec["crossings"] == 0
    dent, soft = (bend(L, got[k])[L.flat].max() for k in (0, 12))              # the rims of the tube's flat ends are sharp at rest
    assert dent > 55 > 50 >= soft, (dent, soft)
    far = np.linalg.norm(P - P[i], axis=1) > 0.06
    assert np.linalg.norm(got[12] - got[0], axis=1)[far].max() < 2e-4, "only the spot itself is smoothed"


def test_an_edge_that_is_sharp_in_the_standing_model_is_not_called_pinched():
    P, T = synthetic.tube(rings=61, seg=28, radius=0.045, length=0.36)
    ring = np.isclose(P[:, 2], P[30 * 28, 2])
    P[ring, :2] *= 1.12                                                        # a sharp rim that belongs to the model
    L = SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)))
    side = (P[L.faces.edge][:, :, 2] > 0.05).all(1) & (P[L.faces.edge][:, :, 2] < 0.31).all(1)
    assert bend(L, P)[side].max() > 50 and not len(L.pinched(P))
    R = axis_angle([1, 0, 0], 40)
    y, rec = L.relax(P @ R.T, np.broadcast_to(R, (len(P), 3, 3)))
    assert np.abs(y - P @ R.T).max() < 5e-5 and rec["pinched_vertices"] == 0


def test_a_very_short_edge_is_held_as_well_as_the_others():
    """An edge of half a millimetre is stretched many times by a shift nobody sees, so it has to pull harder."""
    P, T, _ = tube_layer()
    i = 30 * 28 + 7
    j = i + 28                                                                 # its neighbour along the tube comes very close
    P[j] = P[i] + 0.08 * (P[j] - P[i])
    X, F = strip_stretch(P, 4.0)
    short = {}
    for k in (1.0, 25.0):
        L = SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"limit_short": k})
        y, rec = L.relax(X, F)
        e = np.where((np.sort(L.edges, 1) == sorted((i, j))).all(1))[0][0]
        assert L.edge_rest[e] < 0.0008 and rec["crossings"] == 0
        short[k] = ratios(L, y)[e], np.delete(ratios(L, y), e).max()
    assert short[1.0][0] > 2.2 and short[25.0][0] < 1.9, short
    assert short[25.0][1] < short[1.0][1] + 0.05, "the others do not pay for it"


def crossed_walls():
    r = synthetic.two_walls()
    return r.base, r.tris, r.base + r.shapes[0]


def test_crossed_skin_is_parted_with_little_movement():
    P, T, X = crossed_walls()
    assert len(mo.intersecting_triangles(P, T)[0]) == 0 and len(mo.intersecting_triangles(X, T)[0]) > 0
    y, left = SkinLayer.part(X, T, np.arange(len(P)))
    assert left == 0 and len(mo.intersecting_triangles(y, T)[0]) == 0
    d = np.linalg.norm(y - X, axis=1)
    push = np.linalg.norm(X - P, axis=1)
    assert d.max() < 1.6 * push.max()
    far = P[:, 1] < -0.027
    assert d[far].max() < 2e-4, "nothing happens away from the contact"


def test_skin_that_crosses_in_the_source_is_left_alone_and_reported():
    P, T, X = crossed_walls()
    L = SkinLayer(X, T, np.arange(len(P)), np.ones(len(P)))                    # the standing model itself has the defect
    assert L.defect.any()
    R = axis_angle([0, 0, 1], 30)
    y, rec = L.relax(X @ R.T, np.broadcast_to(R, (len(P), 3, 3)))
    assert rec["crossings"] == 0 and rec["crossings_at_source_defect"] > 0
    assert np.abs(y - X @ R.T).max() < 5e-4


def test_skin_stays_out_of_equipment():
    P, T, L = tube_layer()
    top = np.array([0.039, 0.0, 0.18])                                         # a ball pressed a few millimetres into the side of the tube

    def ball(y):
        v = y - (top + [0.02, 0, 0])
        n = np.maximum(np.linalg.norm(v, axis=1), 1e-9)
        return n - 0.02, v / n[:, None], np.zeros(len(y))
    X = P.copy()
    X[:, 2] += 1e-6 * np.arange(len(P)) / len(P)                               # not exactly the resting shape
    y, rec = L.relax(X, np.broadcast_to(I3, (len(P), 3, 3)), obstacle=ball)
    before, after = ball(X)[0].min(), ball(y)[0].min()
    assert before < -0.005 and after > -0.001, "from 5 mm inside to resting on it"
    assert np.abs(y - X)[P[:, 0] < -0.03].max() < 2e-4


def test_a_run_of_poses_is_steady(monkeypatch):
    """When one pose settles on another slide than its neighbours, the passes over time bring it back into line."""
    P, T, L = tube_layer(rings=41, seg=18)
    runs = [strip_stretch(P, f) for f in (1.6, 1.8, 2.0, 2.2, 2.4)]
    Xs, Fs = [X for X, _ in runs], [F for _, F in runs]
    real, calls = L.relax, []

    def relax(X, F, state=None, target=None, obstacle=None, **more):
        y, rec = real(X, F, state, target, obstacle, **more)
        calls.append(target is not None)
        if len(calls) == 3:                                                    # the third pose slips 5 mm along the tube, all by itself
            y = y + np.column_stack([0 * P[:, 0], 0 * P[:, 0], 0.005 * np.sin(np.pi * P[:, 2] / 0.36) ** 2])
        return y, rec
    monkeypatch.setattr(L, "relax", relax)
    jump = lambda Y: np.linalg.norm(Y[1] - 2 * Y[2] + Y[3], axis=1).max()
    L.o["time_passes"] = 0
    restless = L.relax_sequence(Xs, Fs)[0]
    assert L.o["fold_rounds"] == 12
    calls.clear()
    L.o["time_passes"] = 2
    steady = L.relax_sequence(Xs, Fs)[0]
    assert jump(restless) > 0.008 and jump(steady) < 0.4 * jump(restless)
    assert calls == [False] * 5 + [True] * 10
    assert L.o["fold_rounds"] == 12, "the short cut of the first pass is taken back"


def test_points_on_top_of_each_other_move_as_one():
    """Two points half a millimetre apart are one spot of skin: however the skin around them is stretched, they stay together."""
    P, T, _ = tube_layer()
    i, j = 30 * 28 + 7, 31 * 28 + 7
    P[i] = P[j] + 0.0005 * (P[i] - P[j]) / np.linalg.norm(P[i] - P[j])
    L = SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"time_passes": 0})
    assert [sorted(k) for k, _ in L.spots] == [[i, j]]
    assert np.abs(L.carry(P) - P).max() < 1e-12, "nothing happens in the standing pose"
    X, F = strip_stretch(P)
    y = L.relax(X, F)[0]
    new, rec = L.relax_sequence([X], [F])
    e = (np.sort(L.edges, 1) == sorted((i, j))).all(1)
    assert abs(ratios(L, y)[e][0] - 1) > 0.1 and abs(ratios(L, new[0])[e][0] - 1) < 1e-9
    others = np.setdiff1d(np.arange(len(P)), (i, j))
    assert np.array_equal(new[0][others], y[others]) and 0 < rec[0]["spots_moved_mm"] < 2


def test_a_dent_of_the_closed_fold_vanishes_as_the_fold_opens():
    """A small pit beside the hidden fold: with the arm hanging it stays as the model has it, with the fold open it is spread evenly inside the skin around it."""
    P, T, _ = tube_layer()
    i, j = 30 * 28 + 7, 31 * 28 + 7
    out = P[i] * [1, 1, 0] / np.linalg.norm(P[i][:2])
    P[j] = P[i] + [0, 0, 0.0006]
    P[[i, j]] -= 0.004 * out                                                   # both together 4 mm deep
    L = SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"time_passes": 0})
    assert [sorted(k) for k, _ in L.spots] == [[i, j]]
    L.crease = np.ones(len(P))
    ring = np.setdiff1d(L.spots[0][1], [i, j])
    low, high, height = (P[ring] @ out).min(), (P[ring] @ out).max(), []
    for share in (0.0, 0.5, 1.0):
        L.fold_opening = lambda X, share=share: share
        y = L.carry(P)
        height.append(float(np.mean(y[[i, j]] @ out)))
        assert np.array_equal(np.delete(y, [i, j], 0), np.delete(P, [i, j], 0)), "nothing else moves"
    assert height[0] < low - 0.0015 and height[0] == pytest.approx(np.mean(P[[i, j]] @ out), abs=1e-12)
    assert low < height[2] < high and height[1] == pytest.approx((height[0] + height[2]) / 2, abs=1e-9)
    assert np.linalg.norm(y[i] - y[j]) < 2 * 0.0006, "the short edge between them is not torn long"


def furrow(wide, n=9, step=0.003, gap=0.008, depth=0.036, flat=0.045):
    """Flat skin, a narrow furrow with a round floor, flat skin again; ``wide``: how much further apart the walls are per metre above the floor."""
    s = np.arange(-(flat + depth + gap / 2), flat + depth + gap / 2 + 1e-9, step)
    a, side = np.abs(s), np.sign(s)
    h = np.clip(a - gap / 2, 0, depth)                                          # height above the floor
    x = side * (np.minimum(a, gap / 2) + 0.5 * wide * h + np.maximum(a - gap / 2 - depth, 0))
    v = np.arange(n) * step
    P = np.array([[p, q, r] for p, r in zip(x, h) for q in v])
    i = np.arange(len(P)).reshape(len(s), n)
    a_, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    return P, np.vstack([np.column_stack([a_, b, c]), np.column_stack([a_, c, d])]), np.repeat(a, n), gap, depth


def test_the_floor_of_a_furrow_opens_with_its_walls():
    P, T, a, gap, depth = furrow(0.0)
    X = furrow(2.6)[0]
    alone, whole = (SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"fold_floor_m": r}).opened(X) for r in (0.0, 0.024))
    floor, outside = a < gap / 2, a > gap / 2 + depth + 0.03
    assert alone[floor].max() < 0.1 and whole[floor].min() > 0.9                # seen for itself the floor would keep the standing crease for ever
    assert np.abs(whole[outside]).max() < 0.05                                 # skin beside the furrow keeps its shape
    assert np.all(whole >= alone - 1e-12)
    assert np.abs(SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"fold_floor_m": 0.024}).opened(P)).max() == 0      # nothing changes at rest


def test_the_furrow_that_runs_on_from_the_fold_belongs_to_it():
    """Two equal furrows in flat skin: only the one that begins at the fold is released with it; the other belongs to a muscle and stays."""
    x, v = np.arange(-60, 61, 4) / 1000.0, np.arange(0, 121, 4) / 1000.0
    X, V = np.meshgrid(x, v, indexing="ij")
    Z = -0.008 * (np.exp(-((X + 0.032) / 0.005) ** 2) + np.exp(-((X - 0.032) / 0.005) ** 2))
    P, n = np.column_stack([X.ravel(), V.ravel(), Z.ravel()]), len(v)
    i = np.arange(len(P)).reshape(len(x), n)
    a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    L = SkinLayer(P, np.vstack([np.column_stack([a, b, c]), np.column_stack([a, c, d])]), np.arange(len(P)), np.ones(len(P)), {"crease_line_m": 0.05})
    left, right = np.abs(P[:, 0] + 0.032) < 0.003, np.abs(P[:, 0] - 0.032) < 0.003
    line = L._crease_line(left & (P[:, 1] < 0.02))
    assert line[left & ~L.pin].all() and not line[right].any() and not line[np.abs(P[:, 0]) < 0.012].any()
    assert not L._crease_line(np.zeros(len(P), bool)).any()


def test_skin_pushed_together_across_a_line_loses_it_and_along_the_line_keeps_it():
    """A shallow line pushed to half its width would stand up as a cut. A muscle that shortens along its lines keeps them, and so does skin that turns, stretches or thins."""
    x, v = np.arange(-24, 25, 3) / 1000.0, np.arange(0, 61, 3) / 1000.0
    X, V = np.meshgrid(x, v, indexing="ij")
    P, n = np.column_stack([X.ravel(), V.ravel(), -0.003 * np.exp(-(X.ravel() / 0.007) ** 2)]), len(v)
    i = np.arange(len(P)).reshape(len(x), n)
    a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    L = SkinLayer(P, np.vstack([np.column_stack([a, b, c]), np.column_stack([a, c, d])]), np.arange(len(P)), np.ones(len(P)), {"relief_squeeze": (0.7, 1.0)})
    line = (np.abs(P[:, 0]) < 0.001) & ~L.pin
    Q = axis_angle(np.array([0.3, 0.5, 0.8]) / np.linalg.norm([0.3, 0.5, 0.8]), 1.1)
    for size, left in (((0.5, 1, 1), 0.0), ((0.85, 1, 1), 0.5), ((1, 0.5, 1), 1.0), ((1, 1, 0.5), 1.0), ((1.6, 1, 1), 1.0), ((1, 1, 1), 1.0)):
        kept = L.squeezed(np.broadcast_to(Q @ np.diag(size), (len(P), 3, 3)))[line]
        assert np.allclose(kept, left, atol=0.1), (size, kept.min(), kept.max())      # the slanting triangles tilt the direction by a few degrees


def test_neighbouring_poses_steady_the_slide_but_not_the_depth():
    """A crease that is still closed a few poses earlier must not be pressed into a pose in which it is open: only sideways the skin follows the target."""
    a, b = np.meshgrid(np.arange(0, 61, 4) / 1000.0, np.arange(0, 61, 4) / 1000.0, indexing="ij")
    P = np.column_stack([a.ravel(), b.ravel(), np.zeros(a.size)])
    i, n = np.arange(a.size).reshape(a.shape), len(a)
    p, q, r, s = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    T, mid = np.vstack([np.column_stack([p, q, r]), np.column_stack([p, r, s])]), i[n // 2, n // 2]
    F = np.broadcast_to(np.eye(3), (len(P), 3, 3))
    X = P + [0, 0, 0.05]                                         # the flesh has only moved up
    out = {}
    for k in (0.0, 1.0):
        L = SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"time_sideways": k})
        out[k] = L.relax(X, F, target=X + [0.004, 0, -0.004])[0][mid] - X[mid]
    assert out[0.0][2] < -0.001 and abs(out[1.0][2]) < 1e-4
    assert out[1.0][0] > 0.001 and np.isclose(out[1.0][0], out[0.0][0], rtol=0.2)


def test_a_finely_built_area_is_not_taken_for_one_spot():
    x = np.r_[np.arange(0, 11, 5), np.arange(11, 16), np.arange(20, 41, 5)] / 1000.0
    n = len(x)
    P = np.array([[a, b, 0] for b in np.arange(9) * 0.005 for a in x])
    q = np.array([[r * n + c, r * n + c + 1, (r + 1) * n + c + 1, (r + 1) * n + c] for r in range(8) for c in range(n - 1)])
    L = SkinLayer(P, np.vstack([q[:, [0, 1, 2]], q[:, [0, 2, 3]]]), np.arange(len(P)), np.ones(len(P)))
    assert (L.edge_rest < L.o["close"] * np.median(L.edge_rest)).sum() > 20 and L.spots == []


def test_spots_are_left_alone_where_that_would_make_the_skin_cross(monkeypatch):
    P, T, _ = tube_layer()
    i, j = 30 * 28 + 7, 31 * 28 + 7
    P[i] = P[j] + 0.0005 * (P[i] - P[j]) / np.linalg.norm(P[i] - P[j])
    L = SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)))
    X, _ = strip_stretch(P)
    calls = []
    monkeypatch.setattr(mo, "intersecting_triangles", lambda *a, **k: (np.zeros((len(calls), 2), int), calls.append(1)))
    Y, rec = L._carried([X], [{}])
    assert len(calls) == 2 and np.array_equal(Y[0], X) and rec[0]["spots_moved_mm"] == 0.0


# ---------------------------------------------------------------------------------------------- the last step over time
def run_of_turning_limbs(n=9):
    """A tube that turns 6 degrees per pose while its skin slides evenly; in one pose the skin slips."""
    P, T, L = tube_layer({"even_sigma": 1.2}, rings=41, seg=18)
    turn = lambda k: np.array([[1, 0, 0], [0, np.cos(k), -np.sin(k)], [0, np.sin(k), np.cos(k)]])
    R = [turn(np.radians(6 * k)) for k in range(n)]
    slide = lambda k: np.column_stack([0 * P[:, 0], 0 * P[:, 0], (0.002 * k + 0.003 * (k == 4)) * np.sin(np.pi * P[:, 2] / 0.36) ** 2])
    Xs = [P @ r.T for r in R]
    Ys = [(P + slide(k)) @ r.T for k, r in enumerate(R)]
    return P, T, L, R, Xs, Ys, slide


def test_a_slip_is_evened_out_as_seen_from_the_turning_limb():
    from hgpt_engine.timeline import weights
    P, T, L, R, Xs, Ys, slide = run_of_turning_limbs()
    W = weights(np.arange(9), 9, 1.2, False)
    field = [np.broadcast_to(r, (len(P), 3, 3)) for r in R]
    out, rec = L.even_out(Xs, field, Ys, [{"crossings": 0}] * 9, W)
    own = np.stack([(y @ r) - P for y, r in zip(out, R)])                          # the slide as the limb sees it
    jump = lambda S: np.linalg.norm(np.diff(S, 2, axis=0), axis=2).max()
    before = np.stack([slide(k) for k in range(9)])
    assert jump(before) > 0.0055 and jump(own) < 0.0021
    assert np.abs(own[:, :, :2]).max() < 1e-9, "sliding along the limb stays sliding along the limb while it turns"
    assert all(r["kept_own"] == 0 for r in rec)
    flipped, i = [f.copy() for f in field], int(np.abs(slide(4)[:, 2]).argmax())
    flipped[4][i] = np.diag([-1.0, 1, -1]) @ flipped[4][i]                         # what squashed flesh did: the turn read off it flips over in one pose
    bad, _ = L.even_out(Xs, flipped, Ys, [{"crossings": 0}] * 9, W)
    path = np.stack([(y @ r) - P for y, r in zip(bad, R)])[:, i]
    assert np.linalg.norm(np.diff(path, 2, axis=0), axis=1).max() > 0.008, "which is why the solving tool hands over the bones' turn"


def test_where_the_average_would_cross_itself_a_pose_keeps_its_own_skin(monkeypatch):
    from hgpt_engine.timeline import weights
    P, T, L, R, Xs, Ys, _ = run_of_turning_limbs()
    real = L.crossings
    spot = L.T[len(L.T) // 2]
    want = Ys[4][spot].copy()
    # the made-up rule of this test: pose 4 crosses itself wherever these three points are not where its own skin has them
    monkeypatch.setattr(L, "crossings", lambda y: np.array([[len(L.T) // 2, 0]]) if np.linalg.norm(y[spot] - Xs[4][spot], axis=1).max() < 0.03 and np.abs(y[spot] - want).max() > 1e-9 else real(y))
    out, rec = L.even_out(Xs, [np.broadcast_to(r, (len(P), 3, 3)) for r in R], Ys, [{"crossings": 0}] * 9, weights(np.arange(9), 9, 1.2, False))
    assert np.abs(out[4][spot] - want).max() < 1e-12 and 0 < rec[4]["kept_own"] < len(P) / 2
    assert rec[2]["kept_own"] == 0 and rec[4]["evened_mm"] > 0.1, "only there, and only in that pose"


def test_skin_does_not_cross_itself_where_it_hands_over():
    """Two walls that face each other: neither surface crosses itself, their mixture does, and the step parts it."""
    n = 21
    u, v = np.meshgrid(np.linspace(-0.05, 0.05, n), np.linspace(-0.05, 0.05, n), indexing="ij")
    wall = lambda x, back: np.column_stack([np.full(n * n, x), u.ravel(), v.ravel()])
    q = np.arange(n * n).reshape(n, n)
    T = np.vstack([np.column_stack([q[:-1, :-1].ravel(), q[1:, :-1].ravel(), q[1:, 1:].ravel()]), np.column_stack([q[:-1, :-1].ravel(), q[1:, 1:].ravel(), q[:-1, 1:].ravel()])])
    P = np.vstack([wall(0.0, 0), wall(0.004, 1)])
    TT = np.vstack([T[:, ::-1], T + n * n])                                       # flesh is outside of the gap between the two walls
    L = SkinLayer(P, TT, np.arange(len(P)), np.ones(len(P)))
    bump = 0.007 * np.exp(-(u.ravel() ** 2 + v.ravel() ** 2) / (2 * 0.015 ** 2))
    y, base = P.copy(), P.copy()
    y[:n * n, 0] += bump                                                          # in the one surface the first wall bulges and the second gives way ...
    y[n * n:, 0] += bump + 0.001
    w = np.r_[np.full(n * n, 0.95), np.full(n * n, 0.25)]                         # ... in the other both are flat
    mix = lambda a: (1 - w)[:, None] * base + w[:, None] * a
    assert not len(L.crossings(y)) and not len(L.crossings(base)) and len(L.crossings(mix(y)))
    new, before, after = L.joined(y, base, w)
    assert before > 0 and after == 0 and not len(L.crossings(mix(new)))
    assert np.linalg.norm(mix(new) - mix(y), axis=1).max() < 0.004
    assert L.joined(P, P, w)[1:] == (0, 0)


def test_a_tangled_pose_is_solved_again_from_a_clean_neighbour(monkeypatch):
    """Poses 0 to 3 lie tangled, 4 to 8 clean. The tidy way of lying is handed on from pose to pose; a pose that would not get better keeps its skin."""
    P, _, L, turns, Xs, _, _ = run_of_turning_limbs()
    n = len(Xs)
    R = [np.broadcast_to(r, (len(P), 3, 3)) for r in turns]
    Fs = R
    slide = np.zeros_like(P)
    slide[~L.pin, 2] = 0.002                                     # how the clean skins lie on the flesh, as seen from the turning limb
    tidy = [X + np.einsum("cij,cj->ci", Rk, slide) for X, Rk in zip(Xs, R)]
    Ys = [y if i > 3 else y + 0.01 for i, y in enumerate(tidy)]
    is_tidy = lambda y: min(np.abs(y - t).max() for t in tidy) < 1e-9
    monkeypatch.setattr(L, "crossings", lambda y: np.zeros((0 if is_tidy(y) else 5, 2), int))
    asked = []

    def relax(X, F, state=None, target=None, **more):
        i = [k for k, q in enumerate(Xs) if q is X][0]
        asked.append(i)
        good = i != 0                                            # pose 0 cannot be parted
        return (target if good else target + 0.02), {"crossings": 0 if good else 5, "state": None}
    monkeypatch.setattr(L, "relax", relax)
    Y, rec = L.untangle(Xs, Fs, R, Ys, [{"crossings": 0}] * n, [None] * n)
    assert asked == [3, 2, 1, 0]
    assert all(np.abs(Y[i] - tidy[i]).max() < 1e-9 for i in range(1, n))
    assert (Y[0] == Ys[0]).all() and rec[0]["tangled_before"] == 5 and "tangled_before" not in rec[5]


def furrowed_sheet(**options):
    """A flat sheet with one straight furrow; its left third is a hidden fold (two walls named as pairs), the rest is the furrow that runs on from it."""
    x, y = np.meshgrid(np.linspace(0, 0.15, 51), np.linspace(-0.05, 0.05, 41), indexing="ij")
    P = np.column_stack([x.ravel(), y.ravel(), -0.010 * np.exp(-(y.ravel() / 0.006) ** 2)])
    k = np.arange(len(P)).reshape(51, 41)
    a, b, c, d = k[:-1, :-1].ravel(), k[1:, :-1].ravel(), k[1:, 1:].ravel(), k[:-1, 1:].ravel()
    fold = {"arm": k[:17, 18], "trunk": k[:17, 22], "rim": np.array(17)}
    return P, k, SkinLayer(P, np.vstack([np.column_stack([a, b, c]), np.column_stack([a, c, d])]), np.arange(len(P)), np.ones(len(P)),
                           {"bend_mm": 4.0, "bend_open_mm": 4.0, "crease_line_m": 0.05, "fold_open_m": (0.001, 0.004), **options}, fold=fold)


def test_the_lips_of_an_opened_furrow_lie_flat_and_the_hidden_fold_keeps_its_shape():
    P, k, L = furrowed_sheet()
    assert L.furrow[k[40, 20]] > 0.95 and L.furrow[k[40, 2]] == 0 and L.furrow[k[:15, 18:23]].max() == 0
    X = P * np.array([1, 1, 0]) + np.array([0, 0, 0.003]) * np.exp(-(P[:, 1:2] / 0.005) ** 2)                # opened; the flesh still shows a strand along the old line
    G = np.tile(np.eye(3), (len(P), 1, 1))
    y0, y1 = L.relax(X, G)[0], furrowed_sheet(crease_line_bend_mm=16.0)[2].relax(X, G)[0]
    bent = lambda y, i: np.abs(np.diff(y[k[i, 14:27], 2], 2)).max()
    assert bent(y1, 36) < 0.6 * bent(y0, 36)
    moved = np.abs(y1 - y0).max(1)
    assert moved[k[:8, 14:27]].max() < 0.25 * moved[k[30:42, 14:27]].max()
    same = furrowed_sheet(crease_line_bend_mm=4.0)[2].relax(X, G)[0]                                          # its own value, equal to the general one: nothing changes
    assert np.abs(same - y0).max() == 0


def test_a_triangle_that_falls_flat_is_opened_although_its_edges_are_not_limited():
    P, T, _ = tube_layer()
    X, z = P.copy(), P[:, 2]
    F = np.broadcast_to(I3, (len(P), 3, 3)).copy()
    X[:, 2] = z - 0.75 * np.clip(z - 0.13, 0, 0.10)                            # a strip pushed to a quarter of its width
    F[(z > 0.13) & (z < 0.23), 2, 2] = 0.25
    layer = lambda **o: SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"slide_mm": 8.0, "limit_gain": 0.001, **o})
    held = layer(area_limit=(0.6, 1.6), area_gain=300.0)
    flat = lambda y: np.linalg.svd((held.sheet[0] @ y).reshape(2, -1, 3).transpose(1, 2, 0), compute_uv=False)[:, 1].min()
    assert flat(layer().relax(X, F)[0]) < 0.4 and flat(held.relax(X, F)[0]) > 0.5


def test_the_triangle_limit_changes_nothing_at_rest_and_the_operator_is_exact():
    P, T, L = tube_layer({"area_limit": (0.6, 1.6)})
    A = np.array([[1.3, 0.2, 0], [0, 0.8, 0], [0.1, 0, 1.1]])
    F = (L.sheet[0] @ (P @ A.T)).reshape(2, -1, 3).transpose(1, 2, 0)
    e = P[T[:, 1]] - P[T[:, 0]]
    x = e / np.linalg.norm(e, axis=1)[:, None]
    assert np.allclose(F[:, :, 0], x @ A.T, atol=1e-9)
    R = axis_angle([1, 2, 3], 75)
    assert np.abs(L.relax(P @ R.T, np.broadcast_to(R, (len(P), 3, 3)))[0] - P @ R.T).max() < 5e-5


def test_opened_skin_is_stiffer_while_slack_than_when_pulled_wide():
    P, T, _ = tube_layer()
    L = SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"bend_open_mm": 17.0, "bend_wide_mm": 14.0, "fold_wide_m": (0.09, 0.14)})
    got = []
    for d in (0.05, 0.115, 0.2):
        L.fold_width = lambda X, d=d: d
        got.append(L.open_bend(P))
    assert got[0] == 17.0 and got[2] == 14.0 and got[1] == pytest.approx(15.5)
    L.o["bend_wide_mm"] = 0.0
    assert L.open_bend(P) == 17.0, "without a value of its own nothing changes"


def test_the_furrow_strip_can_follow_the_width_of_the_fold_too():
    P, T, _ = tube_layer()
    L = SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"crease_line_bend_mm": 15.0, "crease_line_wide_mm": 12.0, "fold_wide_m": (0.19, 0.26)})
    got = []
    for d in (0.16, 0.225, 0.28):
        L.fold_width = lambda X, d=d: d
        got.append(L.line_bend(P))
    assert got[0] == 15.0 and got[2] == 12.0 and got[1] == pytest.approx(13.5)
    L.o["crease_line_wide_mm"] = 0.0
    assert L.line_bend(P) == 15.0, "without a value of its own nothing changes"


def test_the_back_end_of_the_fold_can_be_firmer_than_its_front():
    """A furrow along y that is a hidden fold over its whole length (models face -y): the front keeps its skin, the back gets firmer skin."""
    v, w = np.linspace(-0.06, 0.06, 41), np.linspace(-0.05, 0.05, 41)
    y, x = np.meshgrid(v, w, indexing="ij")
    P = np.column_stack([x.ravel(), y.ravel(), -0.010 * np.exp(-(x.ravel() / 0.006) ** 2)])
    k = np.arange(len(P)).reshape(41, 41)
    a, b, c, d = k[:-1, :-1].ravel(), k[1:, :-1].ravel(), k[1:, 1:].ravel(), k[:-1, 1:].ravel()
    T, fold = np.vstack([np.column_stack([a, c, b]), np.column_stack([a, d, c])]), {"arm": k[:, 18], "trunk": k[:, 22], "rim": np.array(41)}
    layer = lambda **o: SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"bend_mm": 4.0, "bend_open_mm": 4.0, "fold_open_m": (0.001, 0.004), **o}, fold=fold)
    X = P * np.array([1.3, 1, 0]) + np.array([0, 0, 0.003]) * np.exp(-(P[:, :1] / 0.005) ** 2)               # opened; a strand still shows along the old line
    G = np.tile(np.diag([1.3, 1, 1]), (len(P), 1, 1))
    y0, same, y1 = (layer(**o).relax(X, G)[0] for o in ({}, {"bend_back_mm": 4.0}, {"bend_back_mm": 14.0}))
    assert np.abs(same - y0).max() < 1e-12, "a value of its own, equal to the general one: nothing changes"
    bent = lambda q, i: np.abs(np.diff(q[k[i, 14:27], 2], 2)).max()
    assert bent(y1, 30) < 0.3 * bent(y0, 30), "smoother at the back (away from the clamped border of the sheet)"
    high = np.abs(y1 - y0)[:, 2]                                               # the shape; along the flat sheet skin slides freely
    assert high[k[2:10]].max() < 0.1 * high[k[24:36]].max(), "the front keeps its shape"
    assert layer().back is None


def test_a_crease_that_fades_elsewhere_has_a_firmness_of_its_own():
    """Skin that lost its relief in a crook takes ``bend_flat_mm``, not the value meant for the opened fold."""
    P, T, fold = furrowed_sheet_parts()
    layer = lambda **o: SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"bend_mm": 4.0, "fold_open_m": (0.014, 0.020), **o}, fold=fold)
    X = P + np.array([0, 0, 0.004]) * np.cos(P[:, :1] / 0.004)
    X[P[:, 0] == 0] += 1e-6
    G, gone = np.tile(np.eye(3), (len(P), 1, 1)), np.zeros(len(P))
    solve = lambda **o: layer(**o).relax(X, G, relief=gone)[0]
    assert np.abs(solve(bend_open_mm=14.0) - solve(bend_open_mm=6.0)).max() > 2e-4, "so far the armpit's value changed this skin too"
    a, b = solve(bend_open_mm=14.0, bend_flat_mm=8.0), solve(bend_open_mm=6.0, bend_flat_mm=8.0)
    assert np.abs(a - b).max() < 1e-9 and np.abs(a - solve(bend_open_mm=8.0)).max() < 1e-9


def furrowed_sheet_parts():
    v, w = np.linspace(-0.06, 0.06, 41), np.linspace(-0.05, 0.05, 41)
    y, x = np.meshgrid(v, w, indexing="ij")
    P = np.column_stack([x.ravel(), y.ravel(), -0.010 * np.exp(-(x.ravel() / 0.006) ** 2)])
    k = np.arange(len(P)).reshape(41, 41)
    a, b, c, d = k[:-1, :-1].ravel(), k[1:, :-1].ravel(), k[1:, 1:].ravel(), k[:-1, 1:].ravel()
    return P, np.vstack([np.column_stack([a, c, b]), np.column_stack([a, d, c])]), {"arm": k[:, 18], "trunk": k[:, 22], "rim": np.array(41)}


def test_the_firm_skin_behind_the_fold_fades_out_and_stands_as_before():
    P, T, fold = furrowed_sheet_parts()
    layer = lambda **o: SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"bend_mm": 4.0, "bend_open_mm": 4.0, "bend_back_mm": 14.0, "fold_open_m": (0.014, 0.020), **o}, fold=fold)
    assert layer().round is None
    L = layer(back_reach_m=(0.005, 0.040))
    q = L.round.reshape(41, 41)
    assert q[36, 18] == 1 and q[4, 20] < 0.05, "at the back end of the fold only"
    assert (np.diff(q[36, 22:]) <= 1e-12).all() and 0 < q[36, 30] < 1 and np.abs(np.diff(q[36, 22:])).max() < 0.25, "no edge where it ends"
    X = P * [2.0, 1, 1]
    G = np.tile(np.diag([2.0, 1, 1]), (len(P), 1, 1))
    assert np.abs(L.relax(X, G)[0] - layer().relax(X, G)[0]).max() > 1e-4, "opened, it matters"
    assert np.abs(L.relax(P + [0, 0, 1e-7], np.tile(np.eye(3), (len(P), 1, 1)))[0] - P).max() < 1e-5, "with the fold closed nothing changes"


def test_the_front_end_of_the_fold_can_be_rounded_without_touching_its_back():
    P, T, fold = furrowed_sheet_parts()
    layer = lambda **o: SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"bend_mm": 4.0, "bend_open_mm": 4.0, "fold_open_m": (0.001, 0.004), **o}, fold=fold)
    assert layer().tip is None
    L = layer(bend_front_mm=16.0, front_reach_m=(0.005, 0.030))
    q = L.tip.reshape(41, 41)
    assert q[3, 18] == 1 and q[20:, 18:23].max() == 0, "models face -y: the front end only"
    X = P * np.array([1.3, 1, 0]) + np.array([0, 0, 0.003]) * np.exp(-(P[:, :1] / 0.005) ** 2)               # opened; a strand still shows along the old line
    G = np.tile(np.diag([1.3, 1, 1]), (len(P), 1, 1))
    high = np.abs(L.relax(X, G)[0] - layer().relax(X, G)[0])[:, 2].reshape(41, 41)
    assert high[2:8].max() > 2e-4 and high[28:].max() < 0.1 * high[2:8].max()


def test_the_back_end_of_the_fold_keeps_its_own_rounding_when_it_stands_wide_open():
    P, T, fold = furrowed_sheet_parts()
    X = P * np.array([1.3, 1, 0]) + np.array([0, 0, 0.003]) * np.exp(-(P[:, :1] / 0.005) ** 2)
    G = np.tile(np.diag([1.3, 1, 1]), (len(P), 1, 1))
    o = {"bend_mm": 4.0, "bend_open_mm": 4.0, "bend_wide_mm": 4.0, "bend_back_mm": 16.0, "fold_open_m": (0.001, 0.004), "fold_wide_m": (0.0001, 0.0002)}
    run = lambda **k: SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {**o, **k}, fold=fold).relax(X, G)[0]
    old, new = run(), run(bend_back_wide_mm=16.0)
    assert np.allclose(old, run(bend_back_wide_mm=4.0)), "without a value of its own it takes that of the rest"
    moved = np.abs(new - old)[:, 2].reshape(41, 41)
    assert moved[28:].max() > 2e-4 and moved[:12].max() < 0.1 * moved[28:].max(), "the back end only"


def test_narrow_kinks_behind_the_shoulder_stay_behind_and_broad_shapes_do_not():
    P, T, fold = furrowed_sheet_parts()
    side = np.exp(-((P[:, 0] - 0.5 * P[:, 0].max()) / 0.25 / P[:, 0].max()) ** 2)
    broad = P + np.outer(0.004 * side, [0, 0, 1.0])
    mid = np.argmin(np.linalg.norm(P - [0.5 * P[:, 0].max(), 0.6 * P[:, 1].max(), 0], axis=1))
    kinked = broad.copy()
    kinked[mid, 2] -= 0.002
    o = {"bend_mm": 4.0, "bend_open_mm": 4.0, "fold_open_m": (0.001, 0.004), "fine_back_mm": 5.0, "fine_reach_m": (0.2, 0.3)}
    w = np.ones(len(P))
    assert SkinLayer(kinked, T, np.arange(len(P)), w, {**o, "fine_back_mm": 0.0}, fold=fold).fine is None
    L = SkinLayer(kinked, T, np.arange(len(P)), w, o, fold=fold)
    keeps = lambda m: np.linalg.norm((L.delta + L.fine)[m]) / np.linalg.norm(L.delta[m])
    assert keeps(mid) < 0.3, "a kink one point wide goes"
    near = SkinLayer(broad, T, np.arange(len(P)), w, o, fold=fold)
    m = np.argmin(np.linalg.norm(P - [0.5 * P[:, 0].max(), -0.3 * P[:, 1].max(), 0], axis=1))
    assert np.linalg.norm(near.fine[m]) < 0.35 * np.linalg.norm(near.delta[m]), "a broad swelling keeps its shape"
    shut = SkinLayer(kinked, T, np.arange(len(P)), w, {**o, "fold_open_m": (0.9, 1.0)}, fold=fold)
    assert shut.fold_opening(kinked) == 0, "nothing changes while the fold is closed, as in the standing model"


def test_solved_skin_can_be_kept_at_close_points_once_the_fold_is_open():
    """Spreading them flat leaves a facet in round skin. While the fold is closed the group still turns with its surroundings as one piece."""
    P, T, _ = tube_layer()
    i, j = 30 * 28 + 7, 31 * 28 + 7
    P[j] = P[i] + [0, 0, 0.0006]
    y = P.copy()
    y[j, 2] += 0.002                                                           # solved: the two have parted
    moved = {}
    for keep in (0.0, 1.0):
        L = SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)), {"time_passes": 0, "spots_keep": keep})
        L.crease = np.ones(len(P))
        for share in (0.0, 1.0):
            L.fold_opening = lambda X, share=share: share
            moved[keep, share] = np.abs(L.carry(y) - y).max()
    assert moved[1.0, 1.0] < 1e-12 < 1e-5 < moved[0.0, 1.0]
    assert moved[1.0, 0.0] == moved[0.0, 0.0] > 5e-4


def test_a_misplaced_point_slips_along_the_skin_without_changing_its_shape():
    P, T, L = tube_layer({"slip_limit": (0.6, 1.5)})
    i = int(np.argmin(np.linalg.norm(P - [0.045, 0, 0.18], axis=1)))
    y = P.copy()
    y[i, 2] += 0.0045                                                          # one point pushed along the tube
    assert ratios(L, y).max() > 1.6 or ratios(L, y).min() < 0.5
    out, rec = L._slipped([y], [{}])
    q = ratios(L, out[0])
    assert 0.6 <= q.min() and q.max() <= 1.5 and rec[0]["slipped_mm"] > 0.5
    assert np.abs(np.linalg.norm(out[0][:, :2], axis=1) - np.linalg.norm(y[:, :2], axis=1)).max() < 1e-3, "it stays on the surface"
    still = np.linalg.norm(P - P[i], axis=1) > 0.05
    assert np.array_equal(out[0][still], y[still])
    off = SkinLayer(P, T, np.arange(len(P)), np.ones(len(P)))
    assert off._slipped([y], [{}])[0][0] is y, "off by default"
