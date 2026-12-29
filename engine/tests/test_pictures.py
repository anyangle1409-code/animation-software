"""Pictures and material borders: a colour step is mended and only there, named spots stay, a zigzag border becomes a ring, sheets keep every picture in its place."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("scipy")
Image = pytest.importorskip("PIL.Image")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from clean_border import cut                                  # noqa: E402
from mend_picture import field, sample                        # noqa: E402
from hgpt_engine.export import picture_of                     # noqa: E402


def sheet(n=41, size=0.2):
    x = np.linspace(-size / 2, size / 2, n)
    X, Y = np.meshgrid(x, x)
    P = np.column_stack([X.ravel(), Y.ravel(), np.zeros(n * n)])
    i = (np.arange(n - 1)[:, None] * n + np.arange(n - 1)).ravel()
    return P, np.vstack([np.column_stack([i, i + 1, i + n]), np.column_stack([i + 1, i + n + 1, i + n])])


def test_a_colour_step_is_smoothed_and_the_rest_is_untouched():
    P, T = sheet()
    c = np.where(P[:, :1] > 1e-9, 160.0, 120.0) * np.ones(3)
    e = np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    step = np.zeros(len(P), bool)
    step[e[np.abs(c[e[:, 0]] - c[e[:, 1]]).max(1) > 9].ravel()] = True
    new, share, places = field(P, T, c, step, 0.035)
    out = c * (1 - share[:, None]) + new * share[:, None]
    assert places == step.sum() > 0
    assert np.abs(out[e[:, 0]] - out[e[:, 1]]).max() < 6 < 40 == np.abs(c[e[:, 0]] - c[e[:, 1]]).max()
    far = np.abs(P[:, 0]) > 0.045
    assert (share[far] == 0).all() and np.array_equal(out[far], c[far])
    assert out.min() >= 120 - 1e-9 and out.max() <= 160 + 1e-9                # no colour is invented


def test_without_a_step_nothing_changes():
    P, T = sheet(9)
    c = np.full((len(P), 3), 100.0)
    new, share, places = field(P, T, c, np.zeros(len(P), bool), 0.05)
    assert places == 0 and share.max() == 0 and np.array_equal(new, c)


def test_sampling_reads_the_picture_from_its_lower_left_corner():
    A = np.zeros((10, 10, 3))
    A[9, 0] = 200                                             # lowest row, first column
    assert sample(A, np.array([0.05, 0.05]))[0] == pytest.approx(200, abs=.5)
    assert sample(A, np.array([0.05, 0.95]))[0] == pytest.approx(0, abs=.5)


def test_a_cut_makes_a_ring_and_keeps_the_surface():
    a, z = np.meshgrid(np.arange(24), np.linspace(-.07, .07, 12), indexing="ij")
    t = a.ravel() * np.pi / 12
    P = np.column_stack([.016 * np.cos(t), .016 * np.sin(t), z.ravel()])
    i = np.array([[g * 12 + k, ((g + 1) % 24) * 12 + k] for g in range(24) for k in range(11)])
    T = np.vstack([np.column_stack([i[:, 0], i[:, 1], i[:, 0] + 1]), np.column_stack([i[:, 1], i[:, 1] + 1, i[:, 0] + 1])])
    q, n, inside, outside = cut(P, P * [1, 1, 0] / .016, T, .063)
    area = lambda P, T: np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1)
    assert area(q, inside).sum() + area(q, outside).sum() == pytest.approx(area(P, T).sum(), rel=1e-9)
    assert np.abs(q[inside][..., 2]).max() == pytest.approx(.063) and np.abs(q[outside][..., 2]).min() == pytest.approx(.063)
    face = lambda P, T: np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
    out = np.einsum("ij,ij->i", face(q, inside), q[inside].mean(1) * [1, 1, 0])
    assert (np.sign(out[np.abs(out) > 1e-15]) == np.sign(np.einsum("ij,ij->i", face(P, T), P[T].mean(1) * [1, 1, 0]))[0]).all()      # none turned inside out


def test_a_sheet_gives_every_material_its_own_part(tmp_path):
    Image.new("RGB", (8, 8)).save(tmp_path / "s.png")
    f = tmp_path / "s.json"
    f.write_text(json.dumps({"picture": "s.png", "boxes": [[0, 0, .75, 1], [.75, 0, .25, .5]]}))
    m = SimpleNamespace(name="m", uv=np.array([[0, 0], [1, 0], [1, 1], [0, 0], [1, 0], [1, 1]], float), tri_loops=np.arange(6).reshape(2, 3), tri_poly=np.arange(2), poly_mat=np.array([0, 1]))
    data, uv = picture_of(m, f)
    assert data == (tmp_path / "s.png").read_bytes()
    assert uv[0].tolist() == [[0, 0], [.75, 0], [.75, 1]] and uv[1].tolist() == [[.75, 0], [1, 0], [1, .5]]
    m.poly_mat = np.array([0, 2])
    with pytest.raises(ValueError, match="material 2"):
        picture_of(m, f)
    m.poly_mat, m.uv = np.array([0, 1]), m.uv + .5
    with pytest.raises(ValueError, match="outside"):
        picture_of(m, f)
