"""Portable evaluator, static shapes, repairs, solved layers and runtime shapes on a small synthetic model."""
import json

import numpy as np
import pytest

from hgpt_engine import deform as df
from hgpt_engine import layers as ly
from hgpt_engine.repair import winding, write_repairs
from hgpt_engine.rotations import axis_angle
from hgpt_engine.stage import Stage
from synthetic import write_package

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


def test_runtime_shapes_reproduce_every_pose(moving):
    st, motion, t, near, w = moving
    st.tissue = t
    layer, rep = ly.build_layer(st.body, st.ev, st.pkg, st.bases, t, st.body.name, tolerance_mm=0.05, sigma=0)
    assert rep["shapes"] <= 6 and rep["max_error_mm"] < 0.05
    want = [st.positions(f) for f in range(st.n)]
    play = Stage(st.pkg, motion, CFG, None, layer={st.body.name: layer})
    e = max(np.linalg.norm(play.positions(f) - want[f], axis=1).max() for f in range(st.n))
    assert e * 1000 < 0.08
    # a shape whose weight curve got lost must show up as a large error, not pass unnoticed
    layer.weights[:, 0] = 0
    e = max(np.linalg.norm(play.positions(f) - want[f], axis=1).max() for f in range(st.n))
    assert e * 1000 > 1.0


def test_wrong_vertex_order_is_a_large_error_not_a_small_one(moving):
    st, motion, t, near, w = moving
    st.tissue = t
    layer, _ = ly.build_layer(st.body, st.ev, st.pkg, st.bases, t, st.body.name, sigma=0)
    layer.vertices = np.roll(layer.vertices, 7)
    play = Stage(st.pkg, motion, CFG, None, layer={st.body.name: layer})
    assert np.linalg.norm(play.positions(12) - st.positions(12), axis=1).max() * 1000 > 1.0


def test_ownership_of_keys_reports_what_is_left_to_the_model(moving):
    st, motion, t, near, w = moving
    r = ly.ownership_of_keys(st.body, t, st.body.name)
    assert r["shape"]["left_to_the_model"] == 1.0                                  # the tip is outside the solved zone
    assert 0 < r["bulge"]["left_to_the_model"] < 1 or r["bulge"]["left_to_the_model"] == 1.0


def test_winding_number_tells_an_inside_out_part(pkg):
    m = pkg.body
    assert winding(m.co, m.tris, np.array([[.25, 0, 0], [.25, .2, 0]])) == pytest.approx([1, 0], abs=1e-6)
    assert winding(m.co, m.tris[:, ::-1], np.array([[.25, 0, 0]]))[0] == pytest.approx(-1, abs=1e-6)
