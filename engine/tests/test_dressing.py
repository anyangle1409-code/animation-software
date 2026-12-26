"""Clothes without bone weights, or fitted to another standing form of the same body."""
import json

import numpy as np
import pytest

from hgpt_engine import meshops as mo
from hgpt_engine.deform import ModelPackage
from hgpt_engine.dressing import Binding, change_clothes
from hgpt_engine.garment import ClothSheet, GarmentFit, wear
from hgpt_engine.rotations import axis_angle
from synthetic import tube


def body_and_sleeve(gap=0.003):
    """A trunk-like tube and a wider, shorter one worn over it."""
    B, T = tube(24, 20, 0.10, 0.6)
    B = B - [0, 0, 0.3]
    B[:, :2] *= (1 + 0.1 * np.sin(12 * B[:, 2]))[:, None]
    G, GT = tube(11, 26, 0.10, 0.24)
    G, GT = G[:-2] - [0, 0, 0.12], GT[(GT < len(G) - 2).all(1)]                     # open at both ends
    _, q, n, _ = mo.SurfaceDistance(B, T).query(G)
    return B, T, q + gap * n, GT


@pytest.fixture(scope="module")
def worn():
    return body_and_sleeve()


def test_on_the_same_body_nothing_changes(worn):
    B, T, G, _ = worn
    assert np.abs(Binding(G, B, T).carry(B) - G).max() < 1e-9


def test_a_garment_goes_along_with_a_body_that_is_turned_and_moved(worn):
    B, T, G, _ = worn
    R, s = axis_angle([0.2, 0.4, 0.9], 140), np.array([0.3, -2.0, 1.1])
    assert np.abs(Binding(G, B, T).carry(B @ R.T + s) - (G @ R.T + s)).max() < 1e-9


def test_on_another_form_of_the_body_it_keeps_its_distance_from_the_skin(worn):
    B, T, G, _ = worn
    other = B * [1.25, 0.9, 1.0] + np.c_[0.03 * np.sin(5 * B[:, 2]), np.zeros((len(B), 2))]
    X = Binding(G, B, T).carry(other)
    d = mo.SurfaceDistance(other, T).query(X)[0]
    assert np.abs(d - 0.003).max() < 0.0006


def test_the_weights_are_those_of_the_skin_under_the_cloth(worn):
    B, T, G, _ = worn
    u = np.clip(B[:, 2] / 0.6 + 0.5, 0, 1)
    bone, w = np.tile([3, 7, 9], (len(B), 1)), np.stack([1 - u, u, np.zeros(len(B))], 1)
    b, x = Binding(G, B, T).weights(bone, w)
    assert np.allclose(x.sum(1), 1) and set(np.unique(b[x > 1e-9])) <= {3, 7}
    up = np.where(b == 7, x, 0).sum(1)
    assert np.abs(up - (G[:, 2] / 0.6 + 0.5)).max() < 0.03


def test_a_copy_wears_the_garment_of_another_file(tmp_path, worn):
    from synthetic import write_package
    a, b = tmp_path / "a", tmp_path / "b"
    for p in (a, b):
        write_package(p, sleeve=True)
    src, copy = ModelPackage(b), ModelPackage(a)
    g = next(m for m in src.meshes if m is not src.body)
    text = json.loads((b / "package.json").read_text())
    text["meshes"][g.rec["index"]]["name"] = "Shirt"
    (b / "package.json").write_text(json.dumps(text))
    (a / "fold.npz").write_bytes(b"kept")
    before = {f.name: f.read_bytes() for f in a.iterdir()}
    X = g.co + [0, 0, 0.01]
    bone, w = np.tile([0, 1], (g.n, 1)), np.tile([0.25, 0.75], (g.n, 1))
    w[0] = [0, 1]
    change_clothes(a, tmp_path / "c", b, "Shirt", X, bone, w, instead_of=g.name)
    new = ModelPackage(tmp_path / "c")
    s = new.mesh("Shirt")
    assert np.allclose(s.co, X, atol=1e-6) and len(new.meshes) == len(copy.meshes) and not s.keys and not s.unweighted.any()
    assert np.array_equal(new.body.co, copy.body.co) and np.array_equal(new.body.w, copy.body.w)
    names = list(new.order)
    got = {names[i]: float(v) for i, v in zip(s.w_bone[1], s.w[1]) if v > 0}
    assert got == pytest.approx({[q["name"] for q in new.meta["bones"]][0]: 0.25, [q["name"] for q in new.meta["bones"]][1]: 0.75})
    assert (tmp_path / "c" / "fold.npz").read_bytes() == b"kept" and before == {f.name: f.read_bytes() for f in a.iterdir()}
    with pytest.raises(FileExistsError):
        change_clothes(a, tmp_path / "c", b, "Shirt", X, bone, w, instead_of=g.name)
    with pytest.raises(ValueError, match="worn already"):
        change_clothes(tmp_path / "c", tmp_path / "d", b, "Shirt", X, bone, w)


def test_cloth_goes_along_when_the_whole_body_moves_far(worn):
    B, T, G, GT = worn
    fit = GarmentFit(G, GT, B, T)
    sheet = ClothSheet(G, GT, fit)
    way = [(axis_angle([1, 0, 0], 12 * k), np.array([0, 0.03 * k, -0.05 * k])) for k in range(1, 7)]
    X, _ = wear(sheet, [B @ R.T + s for R, s in way])
    R, s = way[-1]
    assert np.linalg.norm(X[-1] - (G @ R.T + s), axis=1).max() < 0.0015


def test_a_garment_with_an_empty_triangle_can_be_worn(worn):
    B, T, G, GT = worn
    GT = np.vstack([GT, [[0, 1, 1]]])
    fit = GarmentFit(G, GT, B, T)
    X, _ = wear(ClothSheet(G, GT, fit), [B])
    assert np.isfinite(X[0]).all() and np.linalg.norm(X[0] - G, axis=1).max() < 0.0005
