"""The experimental armpit: an arm that is joined to the trunk by a web is freed, the hollow opens, and the trunk's skin stays where the trunk is (needs scipy)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import hidden_fold as hf  # noqa: E402
from hgpt_engine import skin_layer, tissue  # noqa: E402
from hgpt_engine.adapter import thorax_of  # noqa: E402
from hgpt_engine.carrier import Carrier, arm_bones  # noqa: E402
from hgpt_engine.deform import ModelPackage, apply, blend_matrices, skin_matrices  # noqa: E402
from hgpt_engine.muscle_layer import MuscleLayer, load_spec  # noqa: E402
from hgpt_engine.ownership import make_evaluator  # noqa: E402
from hgpt_engine.rotations import axis_angle  # noqa: E402
from hgpt_engine.stage import Stage  # noqa: E402

CELL = 18.0


def raised(sk, deg):
    """Both arms raised sideways: a third of it from the shoulder blade, the rest from the joint."""
    B, fwd = {}, np.asarray(sk.forward, float)
    way = np.sign(np.cross(fwd, [0, 0, -1.0]) @ sk.anatomical_right)
    for s in "RL":
        for n, k in (("upperarm", 2 / 3), ("scapula", 1 / 3)):
            b = sk.side_bone(n, s)
            R = sk.bones[b].rest[:3, :3]
            B[b] = R.T @ axis_angle(fwd, way * deg * k * (1 if s == "R" else -1)) @ R
    return B


@pytest.fixture(scope="module")
def body(tmp_path_factory):
    d = tmp_path_factory.mktemp("upper_body")
    sk, P, T = synthetic.upper_body(d / "source")
    before = (d / "source" / "package.npz").read_bytes(), (d / "source" / "package.json").read_bytes()
    rec = hf.adapt_package(d / "source", d / "copy", sk, thorax_of(sk), P)
    return sk, P, T, d, rec, before


def solved(sk, path, fold, deg=(30, 60, 90)):
    """Flesh and skin of the right shoulder while the arm goes up; (ShoulderTissue, SkinLayer, {angle: (flesh, skin, records, pose)})."""
    pkg = ModelPackage(path)
    me, ev, th = pkg.body, make_evaluator(pkg, {}), thorax_of(sk)
    rest = me.with_keys({})
    F = hf.load_fold(path)["R"] if fold else None
    M = MuscleLayer(sk, th, "R", "v3")
    T = tissue.ShoulderTissue(sk, th, "R", rest, me.tris, muscles=M, options={"cell_mm": CELL}, fold=F)
    M.bind(T.lattice, T.joint | T.axilla, reach="all")
    K = skin_layer.SkinLayer(rest, me.tris, T.idx, T.w, skin_layer.SHOULDER, fold=F)
    x, state, out = T.lattice.q.copy(), None, {}
    for a in deg:
        P = ev.pose(raised(sk, a))
        x, i = T.solve(P, x, iterations=20)
        y, r = K.relax(T.skin(x, P), T.skin_gradient(x), state, relief=T.relief(P))
        state = r.pop("state")
        out[a] = (x, y, {"flesh": i, "skin": r}, P)
    return T, K, out


@pytest.fixture(scope="module")
def freed(body):
    return solved(body[0], body[3] / "copy", True)


@pytest.fixture(scope="module")
def webbed(body):
    return solved(body[0], body[3] / "source", False)


def hollow(sk, y, P):
    """How near the skin of the armpit comes to the shoulder joint, looking between the arm and straight down (mm)."""
    gh = sk.landmark_world(P, "GH_R")
    ax = sk.landmark_world(P, "EJC_R") - gh
    u = ax / np.linalg.norm(ax) - [0, 0, 1.0]
    v = y - gh
    r = np.linalg.norm(v, axis=1)
    return float(r[v @ (u / np.linalg.norm(u)) > np.cos(np.radians(25)) * r].min() * 1000)


# ---------------------------------------------------------------------------------------------- the copy
def test_the_copy_keeps_every_point_and_stays_closed(body):
    sk, P, T, d, rec, _ = body
    me = ModelPackage(d / "copy").body
    c = hf.check_copy(P, T, me.with_keys({}), me.tris)
    assert c["original_points"] == len(P) and c["largest_move_of_an_original_point_mm"] < 0.05
    assert c["open_edges"] == [0, 0] and c["edges_with_more_than_two_sides"] == [0, 0] and c["wrong_windings"] == 0
    assert c["self_crossings_with_new_triangles"] == 0 and c["new_triangles"] > 200
    assert abs(c["volume_litres"][1] / c["volume_litres"][0] - 1) < 5e-4, "the slit takes next to no volume"


def test_the_furrow_ends_at_the_height_of_a_real_armpit(body):
    sk, P, T, d, rec, _ = body
    pose = sk.fk({})
    stature = sk.meta.get("mesh_height_m") or np.ptp(P[:, 2])
    for s in "RL":
        r = rec["sides"][s]
        level = max(sk.landmark_world(pose, f"AC_{s}")[2], sk.landmark_world(pose, f"AA_{s}")[2]) - hf.DEFAULTS["fold_share"] * stature
        want = (sk.landmark_world(pose, f"GH_{s}")[2] - level) * 1000
        assert r["parted_below_joint_mm_before"] > want + 40, "the source is webbed far below that height"
        assert all(abs(e - want) < 6 for e in r["ends_below_joint_mm"])
        assert 40 < r["roof_below_joint_mm"] < want, "the roof lies above the ends of the furrow and below the joint"


def test_the_source_is_only_read_and_nothing_is_overwritten(body):
    sk, P, T, d, rec, before = body
    assert before == ((d / "source" / "package.npz").read_bytes(), (d / "source" / "package.json").read_bytes())
    with pytest.raises(FileExistsError):
        hf.adapt_package(d / "source", d / "copy", sk, thorax_of(sk), P)
    assert "DRAFT" in json.loads((d / "copy" / "package.json").read_text())["adapted"]["status"]


def test_faults_of_a_copy_are_reported(body):
    sk, P, T, d, _, _ = body
    me = ModelPackage(d / "copy").body
    X = np.array(me.with_keys({}))
    Y = X.copy()
    Y[5] += [0, 0, 0.004]
    assert hf.check_copy(P, T, Y, me.tris, crossings=False)["largest_move_of_an_original_point_mm"] == pytest.approx(4.0, abs=0.01)
    assert hf.check_copy(P, T, X, me.tris[1:], crossings=False)["open_edges"][1] == 3
    bad = me.tris.copy()
    bad[7] = bad[7][::-1]
    assert hf.check_copy(P, T, X, bad, crossings=False)["wrong_windings"] == 3


def test_finer_skin_lies_exactly_on_the_old_skin_and_carries_weights_and_repairs(body, tmp_path):
    """A hand needs more points than a forearm: marked skin gets shorter edges; nothing moves, nothing opens, and what was stored per point is found on the new ones."""
    from hgpt_engine import meshops as mo
    from hgpt_engine.repair import write_repairs
    sk, P, T, d, _, _ = body
    src = tmp_path / "source"
    src.mkdir()
    for f in ("package.npz", "package.json"):
        (src / f).write_bytes((d / "source" / f).read_bytes())
    where = P[:, 0] > 0.30                                                      # one forearm
    delta = np.zeros_like(P)
    delta[where] = [0.0, 0.002, 0.0]                                            # a static repair kept beside the package
    write_repairs(src, "skin", "TEST_REPAIR", delta, {}, 1e-9)
    def standing(path):
        pkg = ModelPackage(path)
        ev = make_evaluator(pkg, {})
        return pkg.body, pkg.body.with_keys(ev.key_values(pkg.body, ev.pose({})))
    me, rest = standing(src)
    assert np.abs(rest[where] - P[where] - delta[where]).max() < 1e-7
    rec = hf.adapt_package(src, tmp_path / "copy", sk, thorax_of(sk), rest, finer=(where, 0.007))
    new, R = standing(tmp_path / "copy")
    c = hf.check_copy(rest, T, R, new.tris)
    assert rec["finer_mesh"]["points_added"] > 300 and c["largest_move_of_an_original_point_mm"] < 0.05 and c["wrong_windings"] == 0
    assert c["open_edges"] == [0, 0] and c["edges_with_more_than_two_sides"] == [0, 0] and c["self_crossings"][1] == c["self_crossings"][0]
    n = len(P)
    marked = np.zeros(len(R), bool)
    marked[:n] = where
    marked[n:n + rec["finer_mesh"]["points_added"]] = True
    E = mo.edges_of(new.tris)
    E = E[marked[E].all(1)]
    assert np.linalg.norm(R[E[:, 0]] - R[E[:, 1]], axis=1).max() <= 0.007 + 1e-9
    side = lambda X, F: np.linalg.norm(mo.face_normals(X, F, normalise=False), axis=1)
    far = lambda X, F: (X[F][:, :, 0].min(1) > 0.31)
    assert side(R, new.tris)[far(R, new.tris)].sum() == pytest.approx(side(rest, T)[far(rest, T)].sum(), rel=0.02)
    i = np.arange(n, n + rec["finer_mesh"]["points_added"])
    assert np.abs(new.w[i].sum(1) - 1).max() < 1e-6 and set(np.unique(new.w_bone[i][new.w[i] > 0])) <= set(np.unique(me.w_bone[where][me.w[where] > 0]))


# ---------------------------------------------------------------------------------------------- flesh and skin
def test_the_fold_opens_into_a_hollow_where_the_web_was(body, freed, webbed):
    sk = body[0]
    for a, gain in ((60, 6), (90, 9)):
        with_fold, without = hollow(sk, freed[2][a][1], freed[2][a][3]), hollow(sk, webbed[2][a][1], webbed[2][a][3])
        assert with_fold < without - gain, f"{a} degrees: {with_fold:.1f} against {without:.1f} mm"
    assert freed[1].fold_opening(freed[1].P) == 0.0 and freed[1].fold_opening(freed[2][90][1]) == 1.0


def test_the_opened_skin_does_not_cross_itself(freed, webbed):
    for T, K, out in (freed, webbed):
        for a, (x, y, r, P) in out.items():
            assert r["skin"]["crossings"] == 0, a


def test_the_standing_shape_is_unchanged(freed):
    T, K, out = freed
    y, r = K.relax(K.P.copy(), np.broadcast_to(np.eye(3), (len(K.P), 3, 3)))
    assert np.abs(y - K.P).max() < 1e-9


def test_the_flesh_comes_to_rest(freed):
    """The plain steps after the fast ones end by themselves in most poses, and what is left is far below what an eye sees."""
    T, _, out = freed
    for a, (x, _, r, P) in out.items():
        more, i = T.solve(P, x, iterations=0, settle=60)
        d = np.linalg.norm(T.skin(more, P) - T.skin(x, P), axis=1) * 1000
        assert np.percentile(d, 99.9) < 0.6, a


# ---------------------------------------------------------------------------------------------- the trunk's own skin
def both_sides(freed, me):
    """Ownership of the solved flesh for both arms: the right side as solved, the left side mirrored."""
    T = freed[0]
    w = np.zeros(me.n)
    w[T.idx] = T.w
    P = me.with_keys({})
    from scipy.spatial import cKDTree
    d, j = cKDTree(P).query(P * [-1, 1, 1])
    return np.maximum(w, w[j])


def test_trunk_skin_stays_with_the_trunk_while_the_arms_move(body, freed):
    sk, _, _, d, _, _ = body
    pkg = ModelPackage(d / "copy")
    me, ev = pkg.body, make_evaluator(pkg, {})
    own = both_sides(freed, me)
    C = Carrier(pkg, ev, sk, {}, lambda m: own)
    q, P = C.of(me), ev.pose(raised(sk, 90))
    rig = apply(blend_matrices(me, skin_matrices(pkg, P)), me.with_keys({}))
    X = C.positions(me, P)
    rest = me.with_keys({})
    t = q["trunk"]
    moved = lambda Y: np.linalg.norm(Y - rest, axis=1) * 1000
    assert t.sum() > 500 and moved(rig)[t].max() > 5, "the shoulder blade of this rig drags the flank along"
    assert moved(X)[t].max() < 1e-6
    arm = (me.w * np.isin(me.w_bone, [pkg.bone_index[n] for n in C.limb])).sum(1) > 0.5
    assert np.abs(X[arm] - rig[arm]).max() < 1e-12, "arm and hand keep the model's own weights"
    assert np.abs(C.positions(me, ev.pose({})) - rest).max() < 1e-9, "the standing pose is the model's"


def test_arm_bones_are_found_by_moving_them(body):
    sk, _, _, d, _, _ = body
    pkg = ModelPackage(d / "source")
    moved, limb, _ = arm_bones(pkg, make_evaluator(pkg, {}), sk, {})
    for s in "RL":
        assert {sk.side_bone(b, s) for b in ("clavicle", "scapula", "upperarm", "forearm", "hand")} <= moved
        assert sk.side_bone("upperarm", s) in limb and sk.side_bone("scapula", s) not in limb
    assert not {"root", "pelvis", "spine_01", "spine_02", "spine_03", "neck", "head"} & moved


def test_the_carrier_needs_solved_flesh_on_both_sides(body):
    sk, _, _, d, _, _ = body
    with pytest.raises(ValueError):
        Stage(ModelPackage(d / "copy"), {"frames": [{"rot": {}}]}, {}, sk, carrier=True)


# ---------------------------------------------------------------------------------------------- muscles
def test_version_3_adds_muscles_and_keeps_the_yardstick():
    a, b = ({m["name"]: m for m in load_spec(v)["muscles"]} for v in ("v2", "v3"))
    assert len(a) == 15 and len(b) == 27 and set(a) < set(b)
    changed = {n for n in a if any(a[n].get(k) != b[n].get(k) for k in a[n])}
    assert changed == {"triceps_long", "triceps_lateral"}
    assert {n for n, m in b.items() if m["layer"] == "deep"} == set(b) - set(a) - {"brachioradialis", "forearm_flexors", "forearm_extensors"}


def test_deep_muscles_lie_on_their_side_of_the_bone(body):
    sk = body[0]
    M = MuscleLayer(sk, thorax_of(sk), "R", "v3")
    pose = sk.fk({})
    gh, ej = sk.landmark_world(pose, "GH_R"), sk.landmark_world(pose, "EJC_R")
    u = (ej - gh) / np.linalg.norm(ej - gh)
    front = np.asarray(sk.forward) - (np.asarray(sk.forward) @ u) * u
    lat = np.asarray(sk.anatomical_right) - (np.asarray(sk.anatomical_right) @ u) * u
    S = M.state(pose)

    def at(n, axis, share=0.7):                                  # mean offset of the muscle's lines from the bone at a level of the upper arm (mm)
        out = []
        for L in S[n]["path"]:
            t = (L - gh) @ u / np.linalg.norm(ej - gh)
            k = np.argmin(np.abs(t - share))
            if abs(t[k] - share) < 0.12:
                out.append((L[k] - gh) @ axis * 1000)
        return np.mean(out)
    assert at("brachialis", front) > 5 > -5 > at("triceps_medial", front)
    assert at("triceps_lateral", lat) > at("triceps_long", lat) + 10, "outer head outside, long head inside"
    for n, q in S.items():
        assert np.allclose(q["relative"], 1, atol=1e-9), n


def test_deep_muscles_own_cells_and_a_stretched_muscle_is_taut_not_twice_as_long(body, freed):
    T = freed[0]
    M = T.muscles
    v = M.volumes(T.lattice)
    assert all(v[n] > 1 for n in ("brachialis", "triceps_medial", "subscapularis")), v
    P = freed[2][90][3]
    free, taut = (np.linalg.norm(M.cell_stretch(P, taut=k), axis=(1, 2)) for k in (1.0, 0.5))
    assert taut.max() < free.max()


def test_the_opening_ends_where_the_crease_leaves_the_armpit():
    """A crease that turns outward along the edge of the chest is not the side of the armpit any more; the flat bottom of the furrow does not count."""
    z = np.arange(1.30, 1.381, 0.003)
    out = 0.03 * np.sqrt(np.clip((z - 1.30) / 0.012, 0, 1)) + np.where(z > 1.36, 2.0 * (z - 1.36), 0)     # quickly wide at the bottom, straight up, then far outward
    c = object.__new__(hf.Crease)
    c.o, c.saddle, c.z = dict(hf.DEFAULTS), 1.299, z
    c.F, c.B = np.column_stack([0 * z, -out]), np.column_stack([0 * z, 0.03 + 0 * z])
    c.turn = np.full((len(z), 2), 90.0)
    front, back = c.ends(1.375)
    assert abs(front - 1.36) < 0.004 and back == pytest.approx(1.375)
    c.o["outward"] = 5.0                                         # without the rule the cut would follow it to the end
    assert c.ends(1.375)[0] == pytest.approx(1.375)


def test_the_cut_ends_where_the_furrow_first_reaches_its_height():
    """Beyond its end the furrow may come back down along the chest; that part does not belong to the armpit."""
    z = [1.352, 1.371, 1.383, 1.374, 1.350, 1.31, 1.30, 1.32, 1.345, 1.368, 1.384, 1.390]
    P = np.array([[0.01 * i, 0, h] for i, h in enumerate(z)])
    line = hf._first_reach(list(range(len(z))), P, 1.375, 1.370)
    assert line == list(range(3, 10)), "front: 1.374 is the nearest point to 1.375 on the way up, back: 1.368"
    assert hf._first_reach([4, 5, 6, 7, 8], P, 1.40, 1.40) == [4, 5, 6, 7, 8], "a furrow that never gets there is kept whole"


def test_the_sheet_between_rim_and_roof_is_even():
    n = 9
    g = np.array([(i, j) for i in range(n) for j in range(n)], float)
    edge = (g[:, 0] == 0) | (g[:, 0] == n - 1) | (g[:, 1] == 0) | (g[:, 1] == n - 1)
    order = np.r_[np.where(edge)[0], np.where(~edge)[0]]
    at = np.argsort(order).reshape(n, n)
    W = np.array([t for i in range(n - 1) for j in range(n - 1) for t in ((at[i, j], at[i + 1, j], at[i + 1, j + 1]), (at[i, j], at[i + 1, j + 1], at[i, j + 1]))])
    q = g[order]
    plane = 0.3 * q[:, 0] - 0.7 * q[:, 1] + 2
    assert np.allclose(hf._film(plane[:edge.sum()], W, n * n), plane), "a flat rim carries a flat sheet"
    wild = np.random.default_rng(3).normal(size=int(edge.sum()))
    v = hf._film(wild, W, n * n)[edge.sum():]
    assert wild.min() < v.min() and v.max() < wild.max(), "no point bulges beyond the rim"


def test_the_roof_arches_straight_over_the_ends(body):
    """Seen from below, the roof of the hollow follows the straight line between the two ends of the furrow: no hook towards the bone or the ribs."""
    sk, P, T, d, rec, _ = body
    for s in "RL":
        with np.load(d / "copy" / "fold.npz") as z:
            Y, k, n = z[f"{s}_sheet"], int(z[f"{s}_rim"]), int(z[f"{s}_roof"])
        a, b, roof = Y[k - 1], Y[0], Y[k:k + n]
        D = (b - a)[:2] / np.linalg.norm((b - a)[:2])
        off = (roof - a)[:, :2] @ [-D[1], D[0]]
        rise = roof[:, 2] - np.interp((roof - a)[:, :2] @ D, [0, np.linalg.norm((b - a)[:2])], [a[2], b[2]])
        assert np.all(np.abs(off) <= 0.6 * np.maximum(rise, 0) + 1e-6), "never further to the side than the furrow leans"
        assert rise.min() > 0 and np.all(np.diff(rise[:n // 2]) > 0), "it rises evenly"
