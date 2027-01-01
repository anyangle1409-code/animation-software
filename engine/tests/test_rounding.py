"""Coarse parts in a finer, rounded net (hgpt_engine/rounding.py, tools/round_part.py) and pieces that bring their own light directions (runtime.rest_light)."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from hgpt_engine import meshops as mo, rounding
from hgpt_engine.eyelids import Net, point_normals
from hgpt_engine.runtime import rest_light

RNG = np.random.default_rng(5)


def ball(n=14, m=20, r=.05):
    """A closed ball with poles: n rings of m points."""
    a, b = np.linspace(0, np.pi, n + 2)[1:-1], np.arange(m) * 2 * np.pi / m
    X = np.concatenate([[[0, 0, 1]], np.stack([np.outer(np.sin(a), np.cos(b)), np.outer(np.sin(a), np.sin(b)), np.outer(np.cos(a), np.ones(m))], 2).reshape(-1, 3), [[0, 0, -1]]]) * r
    T = [[0, 1 + j, 1 + (j + 1) % m] for j in range(m)]
    for i in range(n - 1):
        for j in range(m):
            p, q, s, t = 1 + i * m + j, 1 + i * m + (j + 1) % m, 1 + (i + 1) * m + j, 1 + (i + 1) * m + (j + 1) % m
            T += [[p, s, t], [p, t, q]]
    T += [[len(X) - 1, 1 + (n - 1) * m + (j + 1) % m, 1 + (n - 1) * m + j] for j in range(m)]
    return X, np.array(T)


def bends(X, T, near):
    """Angle between neighbouring triangles, deg, at the edges whose middle lies inside ``near``."""
    E = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1)
    o = np.lexsort(E.T[::-1])
    E, of = E[o], np.tile(np.arange(len(T)), 3)[o]
    N = mo.face_normals(X, T)
    assert (E[::2] == E[1::2]).all()                                  # closed: every edge lies at exactly two triangles
    a = mo.angle_deg(N[of[::2]], N[of[1::2]])
    return a[near(X[E[::2]].mean(1))]


def bends_open(X, T):
    """The same for a surface with a rim."""
    E = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1)
    o = np.lexsort(E.T[::-1])
    E, of, N = E[o], np.tile(np.arange(len(T)), 3)[o], mo.face_normals(X, T)
    s = np.where((E[1:] == E[:-1]).all(1))[0]
    return mo.angle_deg(N[of[s]], N[of[s + 1]])


BOX = [{"low": [.015, -.1, -.1], "high": [.1, .1, .1], "both_sides": False}]


def test_the_part_gets_rounder_and_the_rest_stays():
    X, T = ball()
    inside = rounding.part(X, T, BOX)
    assert 20 < inside.sum() < len(T) / 2
    net = Net(X, T)
    rounding.rounded(net, inside)
    Y = net.X
    assert np.array_equal(Y, rounding.made(X, T, BOX).X)
    deep = lambda P: P[:, 0] > .032
    assert bends(Y, net.T, deep).max() < .62 * bends(X, T, deep).max()
    outside = np.setdiff1d(np.arange(len(X)), T[inside])
    assert np.array_equal(Y[outside], X[outside])
    border = np.intersect1d(T[inside], T[~inside])
    assert np.array_equal(Y[border], X[border])                        # the border keeps its place, so nothing tears
    assert np.linalg.norm(Y[:len(X)] - X, axis=1).max() < .002 and np.abs(np.asarray(net.mixture().sum(1)) - 1).max() < 1e-12
    assert (net.T[~inside[net.up]].max() < len(net.X)) and len(net.T) > len(T) + 3 * inside.sum() - 1
    L = np.linalg.norm(Y[net.T[inside[net.up]]] - np.roll(Y[net.T[inside[net.up]]], 1, 1), axis=2)
    L0 = np.linalg.norm(X[T[inside]] - np.roll(X[T[inside]], 1, 1), axis=2)
    assert np.median(L) == pytest.approx(np.median(L0) / 2, rel=.1)


def test_a_flat_part_stays_flat_and_both_sides_are_found():
    X, T = ball()
    flat = X * [1, 1, 0]
    net = Net(flat, T)
    rounding.rounded(net, rounding.part(X, T, BOX))
    Y = net.X
    assert np.abs(Y[:, 2]).max() < 1e-15
    both = rounding.part(X, T, [{**BOX[0], "both_sides": True}])
    one = rounding.part(X, T, BOX)
    assert both.sum() == 2 * one.sum() and one[both].sum() == one.sum()
    assert not rounding.part(X, T, [{"low": [1, 1, 1], "high": [2, 2, 2]}]).any()


def test_well_shaped_triangles_on_the_same_surface():
    rng = np.random.default_rng(3)
    P = np.vstack([[[0, 0], [1, 0], [1, 1], [0, 1]], rng.random((300, 2)) * [1, 1]])
    net = Net(np.column_stack([P[:4], np.zeros(4)]), np.array([[0, 1, 2], [0, 2, 3]]))
    X = np.column_stack([P, np.zeros(len(P))])
    from scipy.spatial import Delaunay
    good = Delaunay(P).simplices
    T = good.copy()
    for _ in range(400):                                                            # spoil it: turn edges over at random wherever that is possible
        t = rng.integers(len(T))
        for k in range(3):
            a, b, c = np.roll(T[t], k)
            u = [i for i in np.where((T == a).any(1) & (T == b).any(1))[0] if i != t]
            if u:
                d = [v for v in T[u[0]] if v not in (a, b)][0]
                area = lambda i, j, l: np.cross(X[j] - X[i], X[l] - X[i])[2]
                s = np.sign(area(a, b, c))
                if s * area(c, d, b) > 1e-6 and s * area(d, c, a) > 1e-6:
                    T[t], T[u[0]] = [c, d, b], [d, c, a]
                    break
    T = np.where((np.cross(X[T[:, 1]] - X[T[:, 0]], X[T[:, 2]] - X[T[:, 0]])[:, 2] < 0)[:, None], T[:, ::-1], T)
    size = lambda T: np.linalg.norm(np.cross(X[T[:, 1]] - X[T[:, 0]], X[T[:, 2]] - X[T[:, 0]]), axis=1).sum() / 2
    sets = lambda T: {tuple(sorted(t)) for t in T.tolist()}
    assert len(net.T) == 2 and sets(T) != sets(good)
    W, K = rounding.well_shaped(X, T)
    assert np.array_equal(T.ravel()[K], W)
    assert abs(size(W) - size(good)) < 1e-9 and sets(W) == sets(good)


def test_light_goes_over_without_a_step():
    old, new = np.tile([0., 0, 1], (5, 1)), np.tile([0., .6, .8], (5, 1))
    N = rounding.light(old, new, np.linspace(0, 1, 5))
    assert np.allclose(N[0], old[0]) and np.allclose(N[-1], new[0]) and np.allclose(np.linalg.norm(N, axis=1), 1)
    turn = mo.angle_deg(N[:-1], N[1:])
    assert turn.max() < 11 and abs(turn.sum() - 36.87) < .1


def test_several_places_taken_as_one():
    P = np.array([[.01, 0, 0], [-.01, 0, 0], [.05, 0, 0], [0, .05, 0], [0, .03, 0]])
    one = {"line": [[0, 0, 0], [.02, 0, 0]], "within_m": .01}
    two = {"low": [-.01, .04, -.02], "high": [.02, .06, .02]}
    both = rounding.share(P, {"any": [one, two]})
    assert np.array_equal(both, np.maximum(rounding.share(P, one), rounding.share(P, two))) and both.tolist() == [1, 1, 0, 1, 0]
    left_only = rounding.share(P, {"both_sides": False, "any": [one]})
    assert left_only[0] == 1 and left_only[1] == 0


def test_a_comb_goes_and_the_form_stays():
    """A bend whose rows of points alternate in height, 10 mm long and 2 mm wide triangles, as between jaw and neck."""
    u, v = np.meshgrid(np.arange(41) * .002 - .04, np.arange(9) * .010 - .04, indexing="ij")
    bend = .004 * np.exp(-(v / .018) ** 2)
    comb = np.where(np.arange(41) % 2, .0004, -.0004)[:, None] * np.exp(-(v / .02) ** 2)
    i = np.arange(u.size).reshape(u.shape)
    a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    T = np.vstack([np.column_stack([a, b, c]), np.column_stack([a, c, d])])
    X = np.stack([u + .3 * v, v, bend + comb], 2).reshape(-1, 3)                      # the rows lean, so half of the diagonals are the wrong ones
    spec = [{"line": [[-.03, 0, 0], [.03, 0, 0]], "within_m": .03, "both_sides": False, "finer_m": .003, "even_m": .012, "most_m": .002}]
    assert not rounding.to_round(spec[0]) and rounding.to_round({"low": [0, 0, 0], "high": [1, 1, 1]})
    uv = np.stack([X[T][:, :, 0] * 3, X[T][:, :, 1] * 2], 2)
    uv[X[T][:, :, 0].mean(1) > .01] += 5                                              # a seam of the picture
    net = rounding.made(X, T, spec, uv)
    Y, before = net.X, np.asarray(net.mixture() @ X)
    assert not net.whole().all() and (net.at != net.up[:, None]).any()               # some edges were turned over
    now = net.corners(uv)
    now[now[:, :, 0] > 2.5] -= 5
    assert np.abs(now - np.stack([before[net.T][:, :, 0] * 3, before[net.T][:, :, 1] * 2], 2)).max() < 1e-9     # the picture stays where it is
    with pytest.raises(ValueError):
        rounding.rounded(net, np.ones(len(net.T), bool))
    assert np.linalg.norm(before[net.T] - np.roll(before[net.T], 1, 1), axis=2)[(np.abs(before[net.T]) < .01).all((1, 2))].max() <= .0045
    mid = (np.abs(Y[:, 0]) < .02) & (np.abs(Y[:, 1]) < .004)
    bump = lambda P: np.std(P[mid, 2] - .004 * np.exp(-(P[mid, 1] / .018) ** 2))
    assert bump(Y) < .3 * bump(before)                                                # the comb
    assert abs(Y[mid, 2].mean() - .004) < .0008                                       # the bend
    N = point_normals(Y, net.T)
    assert np.abs(np.einsum("ij,ij->i", Y - before, N)).max() < .0021 and bends_open(Y, net.T).max() < 25
    far = np.abs(before[:, 1]) > .031
    assert np.allclose(Y[far], before[far], rtol=0, atol=1e-15)


def test_package_in_the_rounded_net(tmp_path):
    import add_life
    X, T = ball()
    n, k = len(X), len(T)
    N = point_normals(X, T)
    src = tmp_path / "old"
    src.mkdir()
    np.savez(src / "package.npz", m0_co=X, m0_loop_v=T.ravel().astype(np.int32), m0_poly_start=3 * np.arange(k), m0_poly_total=np.full(k, 3), m0_poly_smooth=np.ones(k, bool), m0_poly_mat=np.zeros(k, int),
             m0_uv=RNG.random((3 * k, 2)).astype(np.float32), m0_corner_normals=N[T.ravel()].astype(np.float32), m0_w_start=np.arange(n + 1), m0_w_group=np.zeros(n, int), m0_w_val=np.ones(n))
    (src / "package.json").write_text(json.dumps({"meshes": [{"name": "m", "vertex_groups": ["head"]}]}))
    net = rounding.made(X, T, BOX)
    Y = net.X
    add_life.finer_package(src, tmp_path / "new", net, points=Y, note="rounder")
    z, j = np.load(tmp_path / "new" / "package.npz"), json.loads((tmp_path / "new" / "package.json").read_text())
    assert np.array_equal(z["m0_co"], Y) and j["history"][-1]["what"] == "rounder" and j["meshes"][0]["vertices"] == len(Y)
    c = z["m0_corner_normals"]
    assert np.abs(np.linalg.norm(c, axis=1) - 1).max() < 1e-5
    moved = np.ones(len(Y), bool)
    moved[:n] = np.abs(Y[:n] - X).max(1) > 0
    assert mo.angle_deg(c[moved[net.T.ravel()]], point_normals(Y, net.T)[net.T.ravel()[moved[net.T.ravel()]]]).max() < .1
    still = ~moved[net.T.ravel()]
    assert np.abs(c[still] - N[net.T.ravel()[still]]).max() < 1e-6     # beside the part the light is the old one


def test_own_light_directions_are_kept_and_turn_with_the_bone():
    X, T = ball()
    plain = mo.vertex_normals(X, T)
    mesh = SimpleNamespace(tris=T, tri_loops=np.arange(3 * len(T)).reshape(-1, 3), corner_normals=None, own_light=False)
    assert rest_light(mesh, X)[0] is rest_light(mesh, X)[0] or np.array_equal(rest_light(mesh, X)[0], plain)
    want = plain + [.3, 0, 0]
    want /= np.linalg.norm(want, axis=1, keepdims=True)
    mesh.own_light, mesh.corner_normals = True, want[T.ravel()].astype(np.float32)
    light, geo = rest_light(mesh, X)
    assert mo.angle_deg(light, want).max() < .05 and np.array_equal(geo, plain)


@pytest.mark.parametrize("rigid", [True, False])
def test_own_light_while_played(tmp_path, rigid):
    """The sleeve of the small artificial arm brings light directions that lean to one side; hung on one bone it needs no shapes for them."""
    import synthetic
    from hgpt_engine.deform import ModelPackage, skin_matrices
    from hgpt_engine.rotations import to_quat_wxyz
    from hgpt_engine.runtime import Runtime
    from hgpt_engine.stage import Stage
    path = synthetic.write_package(tmp_path / "arm")
    z, j = dict(np.load(path / "package.npz")), json.loads((path / "package.json").read_text())
    X, T = z["m1_co"], z["m1_loop_v"].reshape(-1, 3)
    plain = mo.vertex_normals(X, T)
    want = plain + [0, .4, 0]
    want /= np.linalg.norm(want, axis=1, keepdims=True)
    z["m1_corner_normals"] = want[T.ravel()].astype(np.float32)
    if rigid:
        z["m1_w_start"], z["m1_w_group"], z["m1_w_val"] = np.arange(len(X) + 1), np.ones(len(X), int), np.ones(len(X))
    j["meshes"][1]["own_light"] = True
    np.savez(path / "package.npz", **z)
    (path / "package.json").write_text(json.dumps(j))
    pkg, a = ModelPackage(path), np.radians(70 * np.sin(np.pi * np.arange(9) / 8))
    turn = lambda x: np.array([[np.cos(x), -np.sin(x), 0], [np.sin(x), np.cos(x), 0], [0, 0, 1.0]])
    st = Stage(pkg, {"frames": [{"rot": {"arm": to_quat_wxyz(turn(x))}} for x in a]}, {"static_keys": ["shape"]}, None)
    r = Runtime.build(st, [pkg.meshes[1].name], {"sigma": 0, "tolerance_mm": .02, "workers": 1, "rounds": 0}).meshes[pkg.meshes[1].name]
    assert mo.angle_deg(r.n0, want).max() < .05
    assert (len(r.normal_vertices) == 0) if rigid else len(r.normal_vertices)
    S = skin_matrices(pkg, st.pose(4))
    got, geo = r.normals(4, S), mo.vertex_normals(r.positions(4, S), T)
    lean = mo.angle_deg(want, plain)
    off = np.abs(mo.angle_deg(got, geo) - lean)                                      # it leans as much as in the standing model, seen from the turned surface
    assert off.max() < .05 if rigid else (np.median(off) < .5 and np.percentile(off, 90) < 4)   # in the crook of a bend of 70 degrees only about as much


def test_new_points_between_many_bones_stay_in_the_skin():
    """Neighbours that hang on different bones, each with shapes that belong to its own: the mean point has room for four bones only and must get shapes of its own."""
    import copy

    import add_life
    from hgpt_engine.rotations import axis_angle
    from hgpt_engine.runtime import RuntimeMesh
    k, rng, nb, K = 13, np.random.default_rng(3), 7, 6
    x, y = np.meshgrid(np.arange(k) * 0.004, np.arange(k) * 0.004, indexing="ij")
    X = np.column_stack([x.ravel(), y.ravel(), 0.01 * np.cos(x.ravel() * 60) + 0.0006 * (-1.0) ** np.arange(k * k)])
    a = (np.arange(k - 1)[:, None] * k + np.arange(k - 1)).ravel()
    T = np.concatenate([np.stack([a, a + k, a + k + 1], 1), np.stack([a, a + k + 1, a + 1], 1)])
    n = len(X)
    turn = [axis_angle([0.2, 1, 0.3], 9 * f)[:3, :3] for f in range(K + 1)]                            # the whole sheet turns stiffly; moment 0 is standing
    S = [np.stack([np.column_stack([axis_angle([0.2, 1, 0.3 * b], 11 * f * b / (nb - 1))[:3, :3], [0.004 * f * b, 0, 0]]) for b in range(nb)]) for f in range(K + 1)]
    bones = np.stack([rng.choice(nb, 4, replace=False) for _ in range(n)]).astype(np.int16)
    w = rng.random((n, 4)) + 0.05
    N = point_normals(X, T)
    r = RuntimeMesh("skin", "body", X, T, bones, w / w.sum(1, keepdims=True), N)
    r.curve = np.vstack([np.zeros(K), np.eye(K)])
    A = [np.linalg.inv(r.matrices(s)[:, :, :3]) for s in S]
    r.vertices = r.normal_vertices = np.arange(n)
    r.shapes = np.stack([np.einsum("vij,vj->vi", A[f], X @ turn[f].T - r.matrices(S[f])[:, :, 3]) - X for f in range(1, K + 1)])
    r.turns = np.stack([np.einsum("vij,vj->vi", A[f], N @ turn[f].T) - N for f in range(1, K + 1)])
    assert max(np.abs(r.positions(f, S[f]) - X @ turn[f].T).max() for f in range(K + 1)) < 1e-9
    net = rounding.made(X, T, [{"low": [0.012, 0.012, -1], "high": [0.036, 0.036, 1], "both_sides": False, "finer_m": 0.002, "even_m": 0.01, "most_m": 0.0005}])
    old = copy.copy(r)
    add_life.finer_form(r, net)
    r.base = net.X
    off = lambda: max(np.linalg.norm(r.positions(f, S[f]) - net.X @ turn[f].T, axis=1).max() for f in range(K + 1))
    torn = off()
    told = rounding.carried(old, r, net.mixture(), list(enumerate(S)))
    assert len(net.X) > n and np.abs(net.X[:n] - X).max() > 1e-4                                       # divided and evened
    assert torn > 1e-3 and told["points"] > 50 and told["off_before_m"] > 1e-3, (torn, told)           # without it points stand out of the skin by millimetres
    assert off() < 2e-5 and told["off_after_m"] <= rounding.LOOSE, (off(), told)
    for what, shapes in ((r.vertices, r.shapes), (r.normal_vertices, r.turns)):
        assert len(what) == shapes.shape[1] and (np.diff(what) > 0).all()
    lit = [r.normals(f, S[f]) - r.n0 @ turn[f].T for f in range(K + 1)]
    assert max(np.linalg.norm(q, axis=1).max() for q in lit) < 0.02
