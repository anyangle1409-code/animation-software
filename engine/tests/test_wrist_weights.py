"""Skin round the wrist: a finger's bone holds nothing behind its own joint, shares change gradually, everything else stays as it was."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import hidden_fold as hf  # noqa: E402
from hgpt_engine import meshops as mo  # noqa: E402
from hgpt_engine import wrist_weights as ww  # noqa: E402
from hgpt_engine.adapter import thorax_of  # noqa: E402
from hgpt_engine.deform import ModelPackage, apply, blend_matrices, skin_matrices  # noqa: E402
from hgpt_engine.ownership import make_evaluator  # noqa: E402
from hgpt_engine.repair import write_repairs  # noqa: E402
from hgpt_engine.rotations import axis_angle  # noqa: E402

pytest.importorskip("scipy")


def along(sk, P, s="R"):
    p = sk.fk({})
    e, w = sk.landmark_world(p, f"EJC_{s}"), sk.landmark_world(p, f"WJC_{s}")
    return (P - e) @ (w - e) / ((w - e) @ (w - e))


def dense(me, names):
    W = np.zeros((me.n, len(names)))
    np.add.at(W, (np.arange(me.n)[:, None], me.w_bone), me.w)
    return W


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    """An upper body whose index finger holds every other point of the skin at the end of the forearm, far behind the finger's own first joint."""
    d = tmp_path_factory.mktemp("wrist")
    sk, P, T = synthetic.upper_body(d / "source")
    z = dict(np.load(d / "source" / "package.npz"))
    pkg = ModelPackage(d / "source")
    names = list(pkg.body.groups)
    row = np.repeat(np.arange(len(P)), np.diff(z["m0_w_start"]))
    W = np.zeros((len(P), len(names)))
    W[row, z["m0_w_group"]] = z["m0_w_val"]
    side = np.sign(P[:, 0]) == np.sign(sk.landmark_world(sk.fk({}), "WJC_R")[0])
    bad = side & (np.abs(P[:, 0]) > 0.3) & (along(sk, P) > 0.9) & (along(sk, P) < 1.0) & (np.arange(len(P)) % 2 == 0)
    W[bad] *= 0.4
    W[bad, names.index(sk.side_bone("metacarpal_index", "R"))] = 0.6
    r, g = np.nonzero(W > 1e-6)
    z.update(m0_w_start=np.concatenate([[0], np.cumsum(np.bincount(r, minlength=len(P)))]), m0_w_group=g, m0_w_val=W[r, g])
    np.savez(d / "source" / "package.npz", **z)
    rec = hf.adapt_package(d / "source", d / "copy", sk, thorax_of(sk), P, weights=ww.rule(sk))
    return sk, P, T, d, bad, rec


def test_a_finger_holds_nothing_behind_its_own_joint_and_nothing_else_changes(model):
    sk, P, T, d, bad, rec = model
    a, b = ModelPackage(d / "source"), ModelPackage(d / "copy")
    A, B = dense(a.body, a.order), dense(b.body, b.order)[:len(P)]
    col = a.bone_index[sk.side_bone("metacarpal_index", "R")]
    M = np.asarray(a.bones[sk.side_bone("metacarpal_index", "R")].rest)
    u = (P - M[:3, 3]) @ M[:3, 1]
    assert A[bad, col].min() > 0.55 and bad.sum() > 20
    assert B[u < -0.0095, col].max() < 0.02, "what evening out brings back is next to nothing"
    assert np.abs(B.sum(1) - 1).max() < 1e-6
    far = (along(sk, P) < 0.85) | (np.abs(P[:, 0]) < 0.3)
    assert np.abs(A[far] - B[far]).max() < 1e-6, "elbow, upper arm and trunk keep their weights"
    assert rec["bone_weights"]["R"]["points_that_lost_a_finger"] > 0 and rec["bone_weights"]["L"]["points_that_lost_a_finger"] == 0
    assert np.abs(b.body.with_keys({})[:len(P)] - P).max() < 5e-5, "weights do not change the standing shape"


def test_neighbours_at_the_wrist_move_alike_when_the_finger_closes(model):
    sk, P, T, d, bad, _ = model
    worst = []
    for path in ("source", "copy"):
        pkg = ModelPackage(d / path)
        ev, me = make_evaluator(pkg, {}), pkg.body
        X0 = me.with_keys({})
        X = apply(blend_matrices(me, skin_matrices(pkg, ev.pose({sk.side_bone("metacarpal_index", "R"): axis_angle([1, 0, 0], 60)}))), X0)
        E = mo.edges_of(me.tris)
        E = E[(E < len(P)).all(1) & (along(sk, X0)[E] > 0.88).all(1) & (np.abs(X0[E][:, :, 0]) > 0.3).all(1)]
        r = np.linalg.norm(X[E[:, 0]] - X[E[:, 1]], axis=1) / np.linalg.norm(X0[E[:, 0]] - X0[E[:, 1]], axis=1)
        worst.append(max(r.max(), 1 / r.min()))
    assert worst[0] > 1.5 and worst[1] < 1.1


def test_repaired_weights_go_into_the_copy_itself(model, tmp_path):
    """A repair kept beside the source gave some points other weights; the copy holds them, evened out, and its own repair file no longer overrides them."""
    sk, P, T, d, bad, _ = model
    src = tmp_path / "source"
    src.mkdir()
    for f in ("package.npz", "package.json"):
        (src / f).write_bytes((d / "source" / f).read_bytes())
    pkg = ModelPackage(src)
    i = np.where(np.linalg.norm(P - [0, P[:, 1].min(), 1.2], axis=1) < 0.05)[0]                         # a spot on the belly, given to the neck
    write_repairs(src, "skin", "TEST_REPAIR", np.zeros_like(P), {}, 1e-9, (i, np.full((len(i), 1), pkg.bone_index["neck"]), np.ones((len(i), 1))))
    hf.adapt_package(src, tmp_path / "copy", sk, thorax_of(sk), P, weights=ww.rule(sk))
    new = ModelPackage(tmp_path / "copy")
    assert "w_index" not in np.load(tmp_path / "copy" / "repairs.npz").files
    assert len(i) > 5 and np.abs(dense(new.body, new.order)[i, new.bone_index["neck"]] - 1).max() < 1e-6


def test_finer_skin_round_the_fold_gives_the_walls_a_finer_rim_too(model, tmp_path):
    sk, P, T, d, _, plain = model
    rec = hf.adapt_package(d / "source", tmp_path / "copy", sk, thorax_of(sk), P, round_fold=(0.05, 0.007))
    me = ModelPackage(tmp_path / "copy").body
    X = me.with_keys({})
    c = hf.check_copy(P, T, X, me.tris)
    assert c["largest_move_of_an_original_point_mm"] < 0.05 and c["wrong_windings"] == 0 and c["open_edges"] == [0, 0] and c["self_crossings"][1] == c["self_crossings"][0]
    assert rec["finer_mesh_round_the_folds"]["points_added"] > 300
    f, before = hf.load_fold(tmp_path / "copy"), hf.load_fold(d / "copy")
    Y = ModelPackage(d / "copy").body.with_keys({})
    for s in "RL":
        step = lambda q, Z: np.linalg.norm(np.diff(Z[q[s]["arm"][:int(q[s]["rim"])]], axis=0), axis=1)
        assert step(f, X).max() <= 0.0071 < step(before, Y).max()
        assert rec["sides"][s]["ends_below_joint_mm"] == pytest.approx(plain["sides"][s]["ends_below_joint_mm"], abs=8), "the fold is where it was"
