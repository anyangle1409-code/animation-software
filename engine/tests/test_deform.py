"""Portable evaluator, static shapes, repairs, solved layers and runtime shapes on a small synthetic model."""
import json

import numpy as np
import pytest

from hgpt_engine import deform as df
from hgpt_engine import layers as ly
from hgpt_engine import runtime as rt
from hgpt_engine.meshops import angle_deg, vertex_normals
from hgpt_engine.repair import winding, write_repairs
from hgpt_engine.rotations import axis_angle
from hgpt_engine.stage import Stage
from synthetic import two_walls, write_package

CFG = {"ownership": {"engine_follower": {"follows": {}}}, "key_overrides": {}}


def turn(deg):
    M = np.eye(4)
    M[:3, :3] = axis_angle((0, 0, 1), deg)
    return M


@pytest.fixture()
def pkg(tmp_path):
    return df.ModelPackage(write_package(tmp_path / "arm"))


def test_skinning_matches_the_formula_written_out_by_hand(pkg):
    ev = df.RigEvaluator(pkg)
    P = ev.pose({"arm": turn(40)})
    m = pkg.body
    X = df.apply(df.blend_matrices(m, df.skin_matrices(pkg, P)), m.co)
    i = 500
    want = np.zeros(3)
    for b, w in zip(m.w_bone[i], m.w[i]):
        n = pkg.order[b]
        want += w * (P[n] @ np.linalg.inv(pkg.bones[n].rest) @ np.append(m.co[i], 1))[:3]
    assert np.allclose(X[i], want, atol=1e-12)
    assert np.allclose(df.apply(df.blend_matrices(m, df.skin_matrices(pkg, ev.pose({}))), m.co), m.co, atol=1e-12)


def test_static_keys_belong_to_the_standing_shape_and_driven_keys_do_not(pkg):
    st = Stage(pkg, None, CFG, None)
    plain = Stage(pkg, None, CFG, None, keys="none")
    assert np.allclose(st.rest(), plain.rest(), atol=1e-12)                        # switching the correctives off keeps the standing shape
    assert np.linalg.norm(st.rest() - pkg.body.co, axis=1).max() == pytest.approx(0.004, abs=1e-6)
    v = st.ev.key_values(pkg.body, st.ev.pose({"arm": turn(30)}))
    assert v["shape"] == 1.0 and v["bulge"] == pytest.approx(np.radians(30), abs=1e-6)


def test_helper_bone_follows_its_driver_once(pkg):
    P = df.RigEvaluator(pkg).pose({"arm": turn(50)})
    assert np.allclose(P["helper"][:3, :3], P["arm"][:3, :3], atol=1e-6)
    assert np.allclose(df.RigEvaluator(pkg, "rest").pose({"arm": turn(50)})["helper"], pkg.bones["helper"].rest)


def test_rest_delta_brings_a_posed_target_back_exactly(pkg):
    m = pkg.body
    B = df.blend_matrices(m, df.skin_matrices(pkg, df.RigEvaluator(pkg).pose({"arm": turn(80)})))
    target = df.apply(B, m.co) + np.random.default_rng(0).normal(0, .003, m.co.shape)
    d, cond = df.rest_delta(B, target, m.co)
    assert np.abs(df.apply(B, m.co + d) - target)[cond < 20].max() < 1e-12


def test_repairs_load_as_one_more_static_shape_and_are_never_overwritten(tmp_path):
    f = write_package(tmp_path / "arm")
    d = np.zeros((df.ModelPackage(f).body.n, 3))
    d[10] = [0, 0, .002]
    write_repairs(f, "skin", "ENGINE_REPAIR", d, {"why": "test"})
    p = df.ModelPackage(f)
    assert p.repairs["name"] == "ENGINE_REPAIR"
    a, b = df.ModelPackage(write_package(tmp_path / "other")), p
    s = lambda q: Stage(q, None, CFG, None, keys="none").rest()
    D = s(b) - s(a)
    assert np.allclose(D[10], [0, 0, .002]) and np.abs(np.delete(D, 10, 0)).max() < 1e-12
    with pytest.raises(FileExistsError):
        write_repairs(f, "skin", "ENGINE_REPAIR", d, {"why": "again"})


def fake_tissue(tmp_path, stage, frames, push=0.004):
    """A 'solved' surface: the rig's own result with a bulge near the joint."""
    m = stage.body
    near = np.where(np.abs(m.co[:, 0] - 0.25) < 0.09)[0]
    w = np.clip(1.5 - np.abs(m.co[near, 0] - 0.25) / 0.06, 0, 1)
    P = []
    for f in frames:
        X = stage.positions(f)
        c = X[near].mean(0)
        n = X[near] - c
        P.append(X[near] + push * (f / frames[-1]) * n / np.maximum(np.linalg.norm(n, axis=1), 1e-9)[:, None])
    q = tmp_path / "tissue.npz"
    np.savez(q, idx=near, w=w, P=np.stack(P), frames=np.array(frames), rep_of_frame=np.array(frames), meta="{}")
    return ly.TissueResult({"R": q}), near, w


@pytest.fixture()
def moving(pkg, tmp_path):
    from hgpt_engine.rotations import to_quat_wxyz
    n = 13
    a = 70 * (0.5 - 0.5 * np.cos(np.pi * np.arange(n) / (n - 1)))
    motion = {"frames": [{"rot": {"arm": to_quat_wxyz(turn(x)[:3, :3])}} for x in a]}
    st = Stage(pkg, motion, CFG, None)
    t, near, w = fake_tissue(tmp_path, st, list(range(n)))
    return st, motion, t, near, w


def test_solved_layer_owns_exactly_its_vertices(moving):
    st, motion, t, near, w = moving
    a = st.positions(12)
    st.tissue = t
    D = np.linalg.norm(st.positions(12) - a, axis=1)
    out = np.setdiff1d(np.arange(len(D)), near)
    assert D[out].max() == 0 and D[near[w > .99]].max() == pytest.approx(.004, abs=1e-6)


def played(st, **o):
    return rt.Runtime.build(st, [st.body.name], {"sigma": 0, "tolerance_mm": 0.05, "workers": 2, "rounds": 0, **o})


def test_runtime_shapes_reproduce_every_pose(moving, tmp_path):
    st, motion, t, near, w = moving
    st.tissue = t
    R = played(st)
    rep = R.meshes[st.body.name].report
    assert rep["shapes"] <= 6 and rep["from_solved_surface_mm_max"] < 0.06
    want = [st.positions(f) for f in range(st.n)]
    R.save(tmp_path / "r.npz")
    play = Stage(st.pkg, motion, CFG, None, runtime=rt.Runtime.load(tmp_path / "r.npz"))
    e = max(np.linalg.norm(play.positions(f) - want[f], axis=1).max() for f in range(st.n))
    assert e * 1000 < 0.08
    # the exported normals must be those of the moved surface, not the resting ones turned by the bones
    N = vertex_normals(want[12], st.body.tris)
    good = np.percentile(angle_deg(play.normals(12), N), 99)
    m = play.runtime.meshes[st.body.name]
    bones_only = np.einsum("vij,vj->vi", m.matrices(df.skin_matrices(st.pkg, st.pose(12)))[:, :, :3], m.n0)
    bad = np.percentile(angle_deg(bones_only, N), 99)
    print("normals off by", good, "deg; turned by the bones alone", bad)
    assert good < 1.5 and bad > 5 * good
    # a shape whose weight curve got lost must show up as a large error, not pass unnoticed
    play.runtime.meshes[st.body.name].curve[:, 0] = 0
    e = max(np.linalg.norm(play.positions(f) - want[f], axis=1).max() for f in range(st.n))
    assert e * 1000 > 1.0


def test_wrong_vertex_order_is_a_large_error_not_a_small_one(moving):
    st, motion, t, near, w = moving
    st.tissue = t
    R = played(st)
    m = R.meshes[st.body.name]
    m.vertices = np.roll(m.vertices, 7)
    play = Stage(st.pkg, motion, CFG, None, runtime=R)
    assert np.linalg.norm(play.positions(12) - st.positions(12), axis=1).max() * 1000 > 1.0


def test_four_strongest_weights_and_unweighted_vertices():
    class M:
        w = np.array([[.4, .3, .1, .1, .06, .04], [0, 0, 0, 0, 0, 0], [.2, 0, .8, 0, 0, 0]])
        w_bone = np.array([[5, 4, 3, 2, 1, 6], [0] * 6, [7, 0, 9, 0, 0, 0]])
        unweighted = np.array([False, True, False])
    b, w = rt.strongest_weights(M, 4, still_bone=11)
    assert np.allclose(w.sum(1), 1) and list(b[0]) == [5, 4, 3, 2] and w[0, 0] == pytest.approx(.4 / .9)
    assert b[1, 0] == 11 and w[1, 0] == 1 and b[2, 0] == 9 and w[2, 0] == pytest.approx(.8)


def test_played_skin_that_crosses_itself_is_parted():
    """Two facing walls of a crease are pushed through each other by a shape: the clean-up must part them, no further than needed."""
    pytest.importorskip("scipy")
    r = two_walls()
    S = np.eye(4)[None, :3]
    bad = rt._moment((r, 0, S))[1]
    assert len(bad) > 0
    _, idx, d, left = rt._ease((r, 0, S, bad))
    full = np.zeros((len(r.base), 3))
    full[idx] = d
    r.shapes = np.concatenate([r.shapes, full[None]])
    r.curve = np.ones((1, 2))
    assert left == 0 and len(rt._moment((r, 0, S))[1]) == 0
    assert np.linalg.norm(d, axis=1).max() < 0.0036                                 # each wall was 3 mm too far


def test_layers_of_fabric_get_their_resting_arrangement_back_in_every_pose():
    """A fold of cloth is pushed through itself in the middle pose of three. The whole spot is mended in all of them, so nothing jumps."""
    pytest.importorskip("scipy")
    from hgpt_engine import meshops as mo
    r = two_walls()
    r.role, r.curve = "garment", np.array([[0.0], [1.0], [0.3]])
    S = np.eye(4)[None, :3]
    poses = [(t, S) for t in (0, 1, 2)]
    assert [len(rt._moment((r, t, S))[1]) > 0 for t in (0, 1, 2)] == [False, True, False]
    hill = np.linalg.norm(r.shapes[0], axis=1) > 1e-4
    idx = np.where(mo.grow(hill, mo.edges_of(r.tris), 3))[0]
    i, d, left, far = rt._hem((r, poses, idx))
    assert left == 0 and list(i) == list(idx) and d.shape == (3, len(idx), 3)
    move = np.linalg.norm(d, axis=2).max(1)
    assert move[0] < 1e-6 and 0.2 * move[1] < move[2] < 0.4 * move[1], "it follows the push from pose to pose"
    assert far == pytest.approx(move[1], abs=1e-9) and far < 0.0055                # each wall was pushed 5 mm
    small = np.where(np.linalg.norm(r.shapes[0], axis=1) > 0.004)[0]
    assert rt._hem((r, poses, small))[2] > 0, "a patch that is too small cannot mend it and says so"


def test_a_repair_is_used_as_a_whole_and_never_mixed_with_another():
    """Two different repairs of one place, from a pose and from the half moment after it: mixing them vertex by vertex would be a third, untested shape."""
    n, E = 12, np.array([[k, k + 1] for k in range(11)])
    here, there = np.arange(1, 5), np.arange(8, 11)
    own, half = np.array([[1, 0, 0], [3, 0, 0], [3, 0, 0], [1, 0, 0.0]]), np.array([[0, 2, 0], [0, 2, 0], [0, 2, 0], [0, 2, 0.0]])
    fixes = [(1, here, own, 0), (1.5, np.r_[here, there], np.vstack([half, np.full((3, 3), 0.5)]), 0)]
    C = rt._whole_patches(fixes, [0, 1, 2, 3], np.arange(4), {k: k for k in range(4)}, (4, n, 3), E)
    assert np.allclose(C[1, here], own), "a pose keeps its own repair, although the other one moves some points farther"
    assert np.allclose(C[1, there], 0.5) and np.allclose(C[2, there], 0.5), "a half moment is mended from both sides"
    assert np.allclose(C[2, here], half)
    assert np.allclose(C[0, here], 0.6 * own) and np.allclose(C[3, here], 0.6 * half), "the poses before and after follow softly"
    assert not C[:, [0, 5, 6, 7, 11]].any()


def test_ownership_of_keys_reports_what_is_left_to_the_model(moving):
    st, motion, t, near, w = moving
    r = ly.ownership_of_keys(st.body, t, st.body.name)
    assert r["shape"]["left_to_the_model"] == 1.0                                  # the tip is outside the solved zone
    assert 0 < r["bulge"]["left_to_the_model"] < 1 or r["bulge"]["left_to_the_model"] == 1.0


def test_winding_number_tells_an_inside_out_part(pkg):
    m = pkg.body
    assert winding(m.co, m.tris, np.array([[.25, 0, 0], [.25, .2, 0]])) == pytest.approx([1, 0], abs=1e-6)
    assert winding(m.co, m.tris[:, ::-1], np.array([[.25, 0, 0]]))[0] == pytest.approx(-1, abs=1e-6)
