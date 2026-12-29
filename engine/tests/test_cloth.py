"""Elastic garments, clothing checks and the repair of inside-out parts (the solvers need scipy; skipped without it)."""
import types

import numpy as np
import pytest

pytest.importorskip("scipy")
from hgpt_engine import garment, meshops as mo  # noqa: E402
from hgpt_engine.cloth_checks import check_clothes  # noqa: E402
from hgpt_engine.coverage import FAST, FULL  # noqa: E402
from hgpt_engine.garment import ClothSheet, GarmentFit, wear  # noqa: E402
from hgpt_engine.repair import even_weights, turn_out, winding  # noqa: E402
from hgpt_engine.skin_layer import own_shape  # noqa: E402
from synthetic import edges_of, tube  # noqa: E402


def body(rings=61, seg=40, r=0.05, bulge=0.0, at=0.25):
    co, tris = tube(rings=rings, seg=seg, radius=r, length=0.5)
    k = 1 + bulge / r * np.exp(-((co[:, 2] - at) / 0.04) ** 2)
    co[:, :2] *= k[:, None]
    return co, tris


def sleeve(r=0.053, roll=False, rings=25, seg=36):
    """Open tube over the middle of the body; ``roll`` turns the last rows of the hem over to the inside."""
    co, tris = tube(rings=rings, seg=seg, radius=r, length=0.16)
    n = rings * seg
    tris = tris[(tris < n).all(1)]
    co = co[:n] + [0, 0, 0.17]
    if roll:
        z = co[:, 2].copy()
        top = 0.17 + 0.16 * (rings - 4) / (rings - 1)
        m = z > top + 1e-9
        co[m, 2] = 2 * top - z[m]
        co[m, :2] *= (r - 0.0008) / r
    return co, tris


def test_with_the_body_at_rest_the_garment_does_not_move():
    B, BT = body()
    G, T = sleeve()
    fit = GarmentFit(G, T, B, BT)
    assert np.allclose(fit.gap0, 0.003, atol=3e-4)
    X, rec = wear(ClothSheet(G, T, fit), [B, B])
    assert np.abs(X[-1] - G).max() < 2e-6


def test_cloth_does_not_follow_skin_that_only_slides_along():
    """The same surface with its vertices moved 30 mm along itself: glued cloth would be dragged 30 mm."""
    B, BT = body()
    G, T = sleeve()
    S = B.copy()
    S[:, 2] += 0.03 * np.sin(np.pi * np.clip(B[:, 2] / 0.5, 0, 1))
    X, _ = wear(ClothSheet(G, T, GarmentFit(G, T, B, BT)), [B + (S - B) * u for u in np.linspace(.1, 1, 10)])
    assert np.linalg.norm(X[-1] - G, axis=1).max() < 0.0015


def test_a_growing_bulge_pushes_the_cloth_out_and_never_through():
    B, BT = body()
    G, T = sleeve()
    fit = GarmentFit(G, T, B, BT)
    run = [body(bulge=0.012 * u)[0] for u in np.linspace(.1, 1, 10)]
    X, rec = wear(ClothSheet(G, T, fit), run)
    assert min(r["least_gap_mm"] for r in rec) > 0.6
    assert not len(mo.cross_intersections(run[-1], BT, X[-1], T)[0])
    r = np.linalg.norm(X[-1][:, :2], axis=1)
    assert r.max() == pytest.approx(0.0635, abs=0.0015)                               # skin at 62 mm plus the smallest gap
    s = mo.edge_stretch(G, X[-1], edges_of(T))[0]
    assert s.max() < 1.35


def test_rolled_hem_is_not_pushed_the_wrong_way():
    B, BT = body()
    G, T = sleeve(roll=True)
    fit = GarmentFit(G, T, B, BT)
    radial = G * [1, 1, 0] / np.linalg.norm(G[:, :2], axis=1)[:, None]
    assert np.sum(fit.out0 * radial, 1).min() > 0.9                                   # also on the inner side of the hem
    X, _ = wear(ClothSheet(G, T, fit), [body(bulge=0.004 * u, at=0.30)[0] for u in (.5, 1)])
    r0, r1 = np.linalg.norm(G[:, :2], axis=1), np.linalg.norm(X[-1][:, :2], axis=1)
    assert (r1 - r0).min() > -0.001 and (r1 - r0).max() < 0.007


def test_layers_of_a_rolled_hem_keep_their_order_under_pressure():
    """Both layers lie 0.8 mm apart. Pressed on by a bulge they must stay apart, the inner one below the outer one."""
    B, BT = body()
    G, T = sleeve(roll=True)
    sh = ClothSheet(G, T, GarmentFit(G, T, B, BT))
    rows = G.shape[0] // 36
    r0 = np.linalg.norm(G[:, :2], axis=1)
    inner = r0 < 0.0525
    over = np.zeros(len(G), bool)                                                    # the outer rows right above the turned ones
    over[~inner] = (G[~inner, 2] >= G[inner, 2].min() - 1e-6) & (G[~inner, 2] <= G[inner, 2].max() + 1e-6)
    assert rows == 25 and inner.any() and over.any()
    lift = sh.gap[over].mean() - sh.gap[inner].mean()
    assert 0.0005 < lift < 0.0011, lift
    X, _ = wear(sh, [body(bulge=0.006 * u, at=0.32)[0] for u in (.5, 1)])
    p, _ = mo.intersecting_triangles(X[-1], T)
    assert len(p) == 0


def test_a_long_straight_edge_does_not_cut_through_a_round_body():
    B, BT = body()
    for seg in (36, 10):                                                             # sides of 9 mm and of 33 mm
        G, T = sleeve(seg=seg)
        longest = np.linalg.norm(G[T] - G[np.roll(T, 1, 1)], axis=2).max() * 1000
        dip = min(longest ** 2 / (8 * 50), 2.0)                                      # how far a straight side dips below a body of 50 mm radius
        gap = ClothSheet(G, T, GarmentFit(G, T, B, BT)).gap * 1000
        assert gap.min() == pytest.approx(1.2 + dip, abs=0.05) and gap.max() == pytest.approx(1.2 + dip, abs=0.05)


def test_a_stray_point_gets_its_place_back_and_the_rest_stays():
    G, T = sleeve()
    E = edges_of(T)
    X = G @ np.array([[0.8, -0.6, 0], [0.6, 0.8, 0], [0, 0, 1.0]]).T + [0.1, 0, 0]
    k = 12 * 36 + 5
    Y = X.copy()
    Y[k] += (Y[k + 1] - Y[k]) * 1.6 + [0, 0, 0.004]                                  # over its neighbour: the cloth now crosses itself
    assert len(mo.intersecting_triangles(Y, T)[0])
    m = np.zeros(len(G), bool)
    m[k] = True
    idx = np.where(mo.grow(m, E, 3))[0]
    Z = Y.copy()
    Z[idx] = own_shape(G, Y, T, E, idx)
    assert len(mo.intersecting_triangles(Z, T)[0]) == 0
    assert np.linalg.norm(Z - X, axis=1).max() < 2e-4                                # exactly where it belongs, turned with its surroundings


def test_jumping_bone_weights_are_evened_and_true_borders_stay():
    G, T = sleeve(rings=41)
    E = edges_of(T)
    n = len(G)
    t = np.clip((G[:, 2] - 0.24) / 0.02, 0, 1)
    w = np.column_stack([1 - t, t])
    b = np.tile([0, 1], (n, 1))
    rng = np.random.default_rng(3)
    bad = np.where((G[:, 2] > 0.19) & (G[:, 2] < 0.21) & (rng.random(n) < 0.5))[0]
    w[bad] = [0.0, 1.0]                                                              # single vertices tied to the wrong bone
    i, bone, v, rec = even_weights(b, w, E, G[:, 2] < 0.215, 2)
    assert set(bad) <= set(i) and rec["largest_jump_after"] < 0.3 < 1.0 < rec["largest_jump_before"]
    assert np.allclose(v.sum(1), 1) and G[i, 2].max() < 0.235                        # the knuckle's own gradient (0.24 to 0.26) is left alone


def test_covered_skin_stays_away_from_the_hem():
    B, BT = body()
    G, T = sleeve()
    c = GarmentFit(G, T, B, BT).covered(G, B, len(B))
    z = B[c][:, 2]
    assert c.any() and z.min() > 0.17 + 0.010 and z.max() < 0.33 - 0.010


# ------------------------------------------------------------------ checks
def stage(bad_frame=None, hole=False, n=24):
    B, BT = body()
    G, T = sleeve()
    big = body(bulge=0.008)[0]
    m0 = types.SimpleNamespace(name="skin", role="body", n=len(B), tris=BT, edges=edges_of(BT))
    m1 = types.SimpleNamespace(name="sleeve", role="garment", n=len(G), tris=T, edges=edges_of(T))
    vis = np.arange(len(BT))
    if hole:                                                                          # skin under the cloth is left out
        z = B[BT][:, :, 2]
        vis = vis[(z.max(1) < 0.18) | (z.min(1) > 0.32)]
    return types.SimpleNamespace(body=m0, n=n, pkg=types.SimpleNamespace(meshes=[m0, m1], meta={"name": "tube"}), visible_tris=lambda: vis, rest=lambda m=None: G if m is m1 else B,
                                 positions=lambda t, m=None: G if m is m1 else (big if t == bad_frame else B))


def row(cl, id):
    return next(r for r in cl.rows if r["id"] == id)


def test_skin_through_cloth_in_one_unsampled_frame_is_found():
    assert row(check_clothes(stage(), FULL, workers=1)[0], "clothes.skin_through")["level"] == "ok"
    fast = row(check_clothes(stage(9), FAST, workers=1)[0], "clothes.skin_through")
    assert fast["level"] == "ok" and not fast["coverage"]["complete"]                 # missed, and the row says it is incomplete
    r = row(check_clothes(stage(9), FULL, workers=1)[0], "clothes.skin_through")
    assert r["level"] == "fail" and r["frame"] == 9 and r["value"] > 20 and r["highlight"]["points"]


def test_skin_left_out_under_cloth_is_reported_but_does_not_count_as_showing():
    r = row(check_clothes(stage(9, hole=True), FULL, workers=1)[0], "clothes.skin_through")
    assert r["level"] == "ok" and " 0 more" not in r["note"]


def two_pieces():
    """A sleeve and, laid over its upper end, a second one that is not connected to it (a strap on a cup)."""
    G, T = sleeve()
    H, U = sleeve(r=0.055)
    H = H + [0, 0, 0.14]
    return np.vstack([G, H]), np.vstack([T, U + len(G)]), len(G)


def test_separate_pieces_of_a_garment_stay_sewn_together():
    """The body under the upper piece slides away along itself and bulges; unsewn, the piece is pushed along alone."""
    B, BT = body()
    G, T, n = two_pieces()
    fit = GarmentFit(G, T, B, BT)
    a, b = garment.seams_between(G, fit.edges, 0.004)
    assert len(a) > 50 and ((a < n) != (b < n)).all()
    bodies = []
    for u in np.linspace(.2, 1, 5):
        X = B.copy()
        k = 1 + 0.35 * u * np.exp(-((B[:, 2] - 0.30) / 0.02) ** 2)      # a ridge that wedges itself under the seam
        X[:, :2] *= k[:, None]
        bodies.append(X)
    apart = lambda o: max(np.linalg.norm((X[a] - X[b]) - (G[a] - G[b]), axis=1).max() for X in wear(ClothSheet(G, T, fit, options=o), bodies)[0])
    assert apart({}) < 0.003 and apart({}) < 0.5 * apart({"sew_mm": 0.0})


def test_a_hole_beside_the_cloth_and_a_torn_seam_are_found():
    assert row(check_clothes(stage(hole=True), FULL, workers=1)[0], "clothes.hole")["level"] == "ok"
    s = stage(hole=True)
    B, BT = body()
    z = B[BT][:, :, 2]
    s.visible_tris = lambda: np.where((z.max(1) < 0.14) | (z.min(1) > 0.32))[0]          # more skin is left out than the sleeve covers
    r = row(check_clothes(s, FULL, workers=1)[0], "clothes.hole")
    assert r["level"] == "fail" and r["value"] == pytest.approx(2 * np.pi * 50 * (170 - 133.3), rel=0.05)     # whole rows of skin triangles go: the first begins at 133 mm, the sleeve at 170
    G, T, n = two_pieces()
    s = stage()
    m1 = s.pkg.meshes[1]
    m1.n, m1.tris, m1.edges = len(G), T, edges_of(T)
    torn = G + np.r_[np.zeros((n, 3)), np.tile([0, 0, 0.012], (len(G) - n, 1))]
    s.rest, old = (lambda m=None: G if m is m1 else B), s.positions
    s.positions = lambda t, m=None: (torn if t == 7 else G) if m is m1 else old(t)
    r = row(check_clothes(s, FULL, workers=1)[0], "clothes.seam")
    assert r["level"] == "fail" and r["frame"] == 7 and 8 < r["value"] < 13
    s.positions = lambda t, m=None: G if m is m1 else old(t)
    assert row(check_clothes(s, FULL, workers=1)[0], "clothes.seam")["level"] == "ok"


def test_skin_left_out_by_the_source_without_cover_is_named_apart():
    class Stage(types.SimpleNamespace):
        pass
    s = Stage(**vars(stage(hole=True)))
    B, BT = body()
    z = B[BT][:, :, 2]
    own, fit = np.where((z.max(1) < 0.14) | (z.min(1) > 0.32))[0], np.where((z.max(1) < 0.14) | (z.min(1) > 0.38))[0]
    s.visible_tris = lambda fitted_too=True: fit if fitted_too else own                   # the source leaves out too much below, the fitting too much above
    r = row(check_clothes(s, FULL, workers=1)[0], "clothes.hole")
    assert r["level"] == "fail" and np.array(r["highlight"]["points"])[:, 2].min() > 0.3 and not r["note"].startswith("0 ")


def test_skin_beside_a_narrow_strap_is_not_taken_for_covered():
    B, BT = body()
    G, T = sleeve()
    keep = np.abs(np.arctan2(G[T].mean(1)[:, 1], G[T].mean(1)[:, 0])) < 0.35              # a strap along the body, 35 mm wide
    c = GarmentFit(G, T[keep], B, BT, {"border_mm": 0.0}).covered(G, B, len(B))
    assert c.any() and np.abs(np.arctan2(B[c][:, 1], B[c][:, 0])).max() < 0.35 + 0.06


# ------------------------------------------------------------------ inside-out parts
def finger(mirrored):
    seg = 28
    x = np.concatenate([np.linspace(-0.06, -0.01, 9), np.linspace(-0.006, 0.012, 7), np.linspace(0.016, 0.070, 15)])
    r = np.where(x < -0.008, 0.030, np.where(x < 0.013, 0.030 - 0.022 * np.clip((x + 0.006) / 0.018, 0, 1), 0.008))
    a = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    co = np.array([[q * np.cos(t), q * np.sin(t), h] for h, q in zip(x, r) for t in a] + [[0, 0, x[0]], [0, 0, x[-1]]])
    tris = tube(rings=len(x), seg=seg)[1]
    if mirrored:
        m = co[:, 2] > 0.0145
        co[m, 1] *= -1
    return co, tris


def test_inside_out_finger_is_turned_right_side_out_and_nothing_else_moves():
    good, tris = finger(False)
    bad, _ = finger(True)
    base, tip, axis = np.array([0, 0, 0.012]), np.array([0, 0, 0.070]), np.array([0, 1.0, 0])
    e = edges_of(tris)
    assert winding(bad, tris, np.array([[0, 0, .05]]))[0] == pytest.approx(-1, abs=1e-6)
    X, rec = turn_out(bad, tris, e, base, tip, axis, reach=0.075)
    assert rec["turned_vertices"] > 300 and rec["crossing_pairs_after"] == 0 and rec["winding_in_part_after"] == pytest.approx(1)
    far = good[:, 2] < -0.012
    assert np.abs(X[far] - good[far]).max() < 1e-12
    out = good[:, 2] > 0.03
    assert np.linalg.norm(X[out] - good[out], axis=1).max() < 1e-9                    # the finger itself keeps its exact size and shape
    Y, rec = turn_out(good, tris, e, base, tip, axis, reach=0.075)
    assert rec["turned_vertices"] == 0 and np.array_equal(Y, good)                    # a healthy finger is left alone
