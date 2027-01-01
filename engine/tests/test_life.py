"""Signs of life: lids cut free without changing anything, a blink that covers the eye, soft time courses that run round."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from hgpt_engine import eyelids as ey  # noqa: E402
from hgpt_engine import life  # noqa: E402
from hgpt_engine import meshops as mo  # noqa: E402
from hgpt_engine.life_checks import LIDS, check_life  # noqa: E402
from hgpt_engine.rotations import axis_angle  # noqa: E402
from hgpt_engine.runtime import RuntimeMesh  # noqa: E402
from hgpt_engine.stage import Stage  # noqa: E402

pytest.importorskip("scipy")
RNG = np.random.default_rng(4)


def head(rows=46, cols=60):
    """A closed egg 1.6 m above the floor that looks along -y, with edges of a few millimetres; made-up sizes."""
    a, b = np.meshgrid(np.linspace(0, np.pi, rows)[1:-1], np.arange(cols) * 2 * np.pi / cols, indexing="ij")
    X = np.stack([.075 * np.sin(a) * np.sin(b), -.095 * np.sin(a) * np.cos(b), 1.6 + .12 * np.cos(a)], -1).reshape(-1, 3)
    X = np.vstack([X, [[0, 0, 1.72], [0, 0, 1.48]]])
    n, T, q = rows - 2, [], lambda i, j: i * cols + j % cols
    for i in range(n - 1):
        for j in range(cols):
            T += [[q(i, j), q(i + 1, j), q(i, j + 1)], [q(i, j + 1), q(i + 1, j), q(i + 1, j + 1)]]
    for j in range(cols):
        T += [[n * cols, q(0, j), q(0, j + 1)], [n * cols + 1, q(n - 1, j + 1), q(n - 1, j)]]
    T = np.array(T)
    N = np.cross(X[T[:, 1]] - X[T[:, 0]], X[T[:, 2]] - X[T[:, 0]])
    return X, (T if (N * (X[T].mean(1) - [0, 0, 1.6])).sum() > 0 else T[:, ::-1])


def eye(x):
    u = np.linspace(-1, 1, 21)
    up, low = 1.602 + .005 * (1 - u ** 2), 1.602 - .004 * (1 - u ** 2)
    return {"upper": np.column_stack([x + .014 * u, up]).tolist(), "lower": np.column_stack([x + .014 * u, low]).tolist()}


@pytest.fixture(scope="module")
def lids():
    X, T = head()
    eyes = [eye(-.032), eye(.032)]
    net, L = ey.make(X, T, eyes, lash_m=.0015, crease_m=.004, reach_m=.010)
    return X, T, eyes, net, L


def test_open_lids_are_the_old_surface(lids):
    X, T, eyes, net, L = lids
    assert np.abs(np.einsum("kij,kjl->kil", net.C, X[T][net.up]) - net.X[net.T]).max() < 1e-12      # every corner lies in its old triangle
    area = lambda P, t: np.linalg.norm(np.cross(P[t[:, 1]] - P[t[:, 0]], P[t[:, 2]] - P[t[:, 0]]), axis=1) / 2
    assert np.abs(np.bincount(net.up, area(net.X, net.T), len(T)) - area(X, T)).max() < 1e-12       # and nothing is missing or double
    assert (net.X[:len(X)] == X).all()
    M = net.mixture()
    assert np.abs(M @ X - net.X).max() < 1e-12 and np.abs(np.asarray(M.sum(1)).ravel() - 1).max() < 1e-12
    e = np.sort(np.concatenate([net.T[:, [0, 1]], net.T[:, [1, 2]], net.T[:, [2, 0]]]), 1)
    _, count = np.unique(e, axis=0, return_counts=True)
    cuts = sum(len(q) + 1 for q in L["edges"])
    print("points", len(X), "->", len(net.X), "cut edges", cuts)
    assert (count == 1).sum() == 2 * cuts and (count <= 2).all()                                    # open along the two lids only, closed everywhere else
    for a, b in zip(L["edges"], L["left_behind"]):
        assert np.abs(net.X[a] - net.X[b]).max() == 0


def test_the_closed_lid_covers_the_eye_and_nothing_else_moves(lids):
    X, T, eyes, net, L = lids
    still = np.ones(len(net.X), bool)
    still[L["points"]] = False
    assert np.abs(L["closed"][still]).max() == 0 and np.abs(L["half"][still]).max() == 0
    for k, q in enumerate(eyes):
        up, low = ey.smooth_line(q["upper"]), ey.smooth_line(q["lower"])
        i = L["edges"][k]
        mid = np.abs(net.X[i, 0] - np.mean([p[0] for p in q["upper"]])) < .010
        end, half = (net.X + L["closed"])[i[mid]], (net.X + L["half"])[i[mid]]
        below = low(end[:, 0]) - end[:, 2]
        assert below.min() > 1e-4 and below.max() < 5e-4                # just over the lower line
        assert np.abs(half[:, 2] - (up(half[:, 0]) + end[:, 2]) / 2).max() < 2e-4
        # in front of the eye, in both places
        r = lambda P: 1 - np.sqrt((P[:, 0] / .075) ** 2 + (P[:, 1] / .095) ** 2 + ((P[:, 2] - 1.6) / .12) ** 2)
        assert r(end).max() < 0 and r(half).max() < 0
        # the brow stays; the lash line goes down as one piece
        s = net.X[:, 2] - up(net.X[:, 0])
        near = np.abs(net.X[:, 0] - np.mean([p[0] for p in q["upper"]])) < .010
        front = net.X[:, 1] < 0
        assert np.abs(L["closed"][near & front & (s > .0101)]).max() == 0
        lash = near & front & (s > 2e-4) & (s < .0014)
        lash[i] = False
        z = lambda P: L["closed"][P, 2]
        want = np.interp(net.X[lash, 0], net.X[i, 0][np.argsort(net.X[i, 0])], z(i)[np.argsort(net.X[i, 0])])
        assert lash.sum() > 20 and np.abs(z(lash) - want).max() < 3e-4


def test_a_lid_line_that_leaves_the_face_is_refused():
    X, T = head()
    q = eye(.032)
    q["upper"] = [[x + .06, z] for x, z in q["upper"]]
    q["lower"] = [[x + .06, z] for x, z in q["lower"]]
    with pytest.raises(ValueError, match="not on the face"):
        ey.make(X, T, [q])


def test_blink_passes_half_closed_on_a_frame_and_runs_round():
    c = life.blink(160, 20, [1.35, 7.95])
    w = ey.weights(c)
    assert np.allclose(c[27:31], [0, .5, 1, 1], atol=1e-9) and np.allclose(w[28], [1, 0], atol=1e-9) and np.allclose(w[29], [0, 1], atol=1e-9)
    shut = np.where(c > 0)[0]
    assert len(shut) == 2 * 6 and c[159] == 0 and abs(c[0] - .5) < 1e-9 and abs(c[1] - 1) < 1e-9       # the second blink goes over the end of the clip into its beginning
    d = np.diff(c[27:36])
    assert d.max() > 1.2 * -d.min()                                              # closing is quicker than opening
    assert np.abs(ey.weights(np.linspace(0, 1, 11)) @ [.5, 1] - np.linspace(0, 1, 11)).max() < 1e-12


def press(n=160):
    t = np.arange(n) / (n / 2)
    return 78 + 93 * (.5 - .5 * np.cos(2 * np.pi * t))


def test_chest_lift_follows_late_and_settles():
    e = press()
    v = life.chest_lift(e, 20)
    u = (e / 171) ** 1.3
    lag = np.argmin([np.abs(np.roll(u, k) - v).sum() for k in range(12)])
    assert 1 <= lag <= 4                                                          # some hundredths of a second
    assert 0 <= v.min() and v.max() < 1.1 and abs(v[:80] - v[80:]).max() < 1e-9   # the same in both repetitions, no jump at the end
    step = np.where((np.arange(160) % 80) < 40, 171.0, 78.0)
    s = life.chest_lift(step, 20)
    assert 1.02 < s.max() < 1.15 and abs(s[39] - 1) < .01                         # swings over a little, then rests
    assert np.abs(life.chest_lift(np.full(160, 171.0), 20) - 1).max() < 1e-12


def test_arms_that_hang_as_modelled_lift_nothing():
    still = np.full(160, 15.0)
    assert np.abs(life.chest_lift(still, 20, standing_deg=15.0)).max() < 1e-12
    up = life.chest_lift(np.full(160, 171.0), 20, standing_deg=15.0)
    assert np.allclose(up, 1) and life.chest_lift(still, 20).min() > 0.01


def test_calm_breaths_fit_the_clip_and_run_round():
    for n in (120, 160, 210):
        v = life.calm_breath(n, 20)
        assert v.min() == 0 and v.max() > 0.99 and v[0] == 0
        jump = np.abs(np.diff(np.r_[v, v[0]])).max()
        assert jump < 1.3 * np.abs(np.diff(v)).max() and jump < 0.1
        assert abs((np.diff(np.sign(np.diff(np.r_[v, v[:2]]))) < 0).sum() - n / 20 * 14 / 60) <= 0.5


def test_the_shapes_of_a_person_are_kept_to_the_last_digit(tmp_path):
    from add_life import read_shapes, write_shapes
    rng = np.random.default_rng(3)
    D, turn = rng.normal(size=(50, 3)) * 1e-3, rng.normal(size=(50, 3))
    D[10:40] = 0
    turn[20:45] = 0
    write_shapes(tmp_path / "a.npz", {("skin", "life_breath"): (D, turn), ("sleeve", "life_breath"): (D[:20], turn[:20])}, "somebody")
    got = read_shapes(tmp_path / "a.npz")
    assert list(got) == [("skin", "life_breath"), ("sleeve", "life_breath")]
    assert np.array_equal(got["skin", "life_breath"][0], D) and np.array_equal(got["skin", "life_breath"][1], turn) and np.array_equal(got["sleeve", "life_breath"][0], D[:20])
    np.savez(tmp_path / "b.npz", names=np.array('{"format": "else"}'))
    with pytest.raises(ValueError, match="signs of life"):
        read_shapes(tmp_path / "b.npz")


def test_breath_goes_out_with_the_effort():
    p = (press() - 78) / 93
    v = life.breath(p, 20)
    assert v.min() == 0 and v.max() == 1
    top, bottom = np.argmax(p[:80]), np.argmin(p[:80])
    assert 0 < np.argmin(v[:80]) - top < 12 and 0 <= np.argmax(v[:80]) - bottom < 12
    assert np.abs(np.diff(np.r_[v, v[0]])).max() < .08


def test_unrest_needs_whole_rounds():
    s = life.sway(160, 20, [(.5, 1, 0), (.25, 3, .3)])
    assert np.abs(s).max() <= .75 and abs(s[0] - s[-1]) < .05
    with pytest.raises(ValueError):
        life.sway(160, 20, [(.5, 1.5, 0)])


def still(n=160):
    return np.zeros((n, 3)) + [0, 0.1, 1.6], np.tile(np.eye(3), (n, 1, 1)), np.array([0, 0, -0.30])


def test_hair_hangs_still_while_the_head_is_still():
    a, R, down = still()
    assert np.abs(life.hang(a, R, down, 20)).max() < 1e-12


def test_hair_stays_plumb_when_the_head_tilts():
    """The head tilts by 5 degrees and back in 8 s, its upper end stays in place: in the world the free end stays straight below it."""
    a, R, down = still()
    for f in range(160):
        R[f] = axis_angle((1, 0, 0), 5 * np.sin(2 * np.pi * f / 160))[:3, :3]
    s = life.hang(a, R, down, 20)
    assert np.abs(np.einsum("nij,nj->ni", R, down + s) - down).max() < 1e-12
    assert np.abs(s[:, 1]).max() == pytest.approx(300 * np.sin(np.radians(5)) / 1000, rel=1e-6)


def test_hair_lags_behind_a_moving_head_and_swings_most_at_its_own_pace():
    t, far = np.arange(160) / 20, {}
    for rounds in (1, 2, 7, 9, 30):                              # its own pace is 1.09 Hz = 8.8 rounds in 8 s
        a, R, down = still()
        a[:, 1] += 0.01 * np.sin(2 * np.pi * rounds * t / 8)
        s = life.hang(a, R, down, 20)
        far[rounds] = np.abs(s[:, 1]).max()
        assert np.abs(s[:, [0, 2]]).max() < 1e-12
        if rounds == 1:
            assert s[40, 1] > 0 and far[1] < 0.0003, "a slow head takes its hair along; where it turns round, the hair swings on by a hair's breadth"
        if rounds == 30:
            assert s[np.argmax(a[:, 1]), 1] < 0, "a quick head leaves it behind"
    assert far[1] < far[2] < far[7] < far[9] > far[30] and far[9] == pytest.approx(0.01 / 0.4, rel=0.1)
    assert abs(s.mean()) < 1e-9


def test_a_rope_swings_out_evenly_from_its_upper_end():
    k = life.rope(np.linspace(-0.2, 1.1, 200))
    assert k[0] == 0 and k[-1] == pytest.approx(1) and (np.diff(k) >= 0).all() and 0.2 < life.rope(0.5) < 0.6


def test_only_the_tail_hangs():
    from add_life import hangs_below
    X = np.array([[0, 0, 1.7], [.1, 0, 1.7], [0, 0, 1.55], [0, .1, 1.6], [.1, .1, 1.6], [0, .1, 1.3], [0, .1, 1.3]], float)
    assert hangs_below(X, np.array([[0, 1, 2], [3, 4, 5], [3, 4, 6]]), 1.5).tolist() == [False] * 3 + [True] * 4


def test_new_shapes_leave_the_old_ones_alone():
    X, T = head(20, 24)
    n = len(X)
    m = RuntimeMesh("m", "body", X, T, np.zeros((n, 4), int), np.tile(np.array([1, 0, 0, 0], np.float32), (n, 1)), ey.point_normals(X, T))
    m.vertices, m.normal_vertices = np.arange(5, 50), np.arange(0, 20)
    m.shapes, m.turns, m.curve = RNG.normal(0, .002, (3, 45, 3)), RNG.normal(0, .1, (3, 20, 3)), RNG.random((160, 3))
    before = [m.shaped(f) for f in (0, 33)]
    S = np.zeros((n, 3))
    S[40:90] = [0, 0, .01]
    c = life.blink(160, 20, [1.0])
    life.add_shapes(m, [("life_lid_closed", S, np.zeros((n, 3)), c)])
    assert m.curve.shape == (160, 4) and m.report["life_shapes"] == ["life_lid_closed"]
    assert np.abs(m.shaped(0) - before[0]).max() < 1e-15 and np.abs(m.shaped(33) - before[1]).max() < 1e-15
    assert np.abs(m.shaped(22) - (m.base + np.r_["0", np.zeros((40, 3)), np.tile([0, 0, .01], (50, 1)), np.zeros((n - 90, 3))])[:]).max() < .02
    with pytest.raises(ValueError):
        life.add_shapes(m, [("x", S, S, np.zeros(10))])


def test_package_and_form_in_the_finer_net(tmp_path, lids):
    import add_life
    X, T, eyes, net, L = lids
    n, k = len(X), len(T)
    uv = RNG.random((3 * k, 2)).astype(np.float32)
    N = ey.point_normals(X, T)
    rows = np.sort(RNG.random((n, 2)), 1)
    w = np.column_stack([rows[:, 0], 1 - rows[:, 0]])
    src = tmp_path / "old"
    src.mkdir()
    np.savez(src / "package.npz", m0_co=X, m0_loop_v=T.ravel().astype(np.int32), m0_poly_start=3 * np.arange(k), m0_poly_total=np.full(k, 3), m0_poly_smooth=np.ones(k, bool), m0_poly_mat=np.arange(k) % 3,
             m0_uv=uv, m0_corner_normals=N[T.ravel()].astype(np.float32), m0_w_start=2 * np.arange(n + 1), m0_w_group=np.tile([0, 1], n), m0_w_val=w.ravel())
    (src / "package.json").write_text(json.dumps({"meshes": [{"name": "m", "vertex_groups": ["a", "b"]}]}))
    add_life.finer_package(src, tmp_path / "new", net)
    z, j = np.load(tmp_path / "new" / "package.npz"), json.loads((tmp_path / "new" / "package.json").read_text())
    assert j["meshes"][0]["vertices"] == len(net.X) and len(z["m0_poly_total"]) == len(net.T) and j["history"][-1]["status"].startswith("DRAFT")
    whole = np.where((net.C == np.eye(3)).all((1, 2)))[0]
    assert (z["m0_uv"].reshape(-1, 3, 2)[whole] == uv.reshape(-1, 3, 2)[net.up[whole]]).all()
    assert np.abs(z["m0_uv"].reshape(-1, 3, 2) - np.einsum("kij,kjl->kil", net.C, uv.reshape(-1, 3, 2)[net.up])).max() < 1e-6
    total = np.add.reduceat(z["m0_w_val"], z["m0_w_start"][:-1])
    assert np.abs(total - 1).max() < 1e-9 and (z["m0_poly_mat"] == (np.arange(k) % 3)[net.up]).all()
    r = RuntimeMesh("m", "body", X, T, np.tile([0, 1, 0, 0], (n, 1)), np.column_stack([w, 0 * w]).astype(np.float32), N)
    r.vertices, r.shapes, r.curve = np.arange(n), RNG.normal(0, .001, (2, n, 3)), np.ones((160, 2))
    old = r.shaped(0)
    add_life.finer_form(r, net)
    assert np.abs(r.shaped(0) - net.mixture() @ old).max() < 1e-12 and np.abs(r.weights.sum(1) - 1).max() < 1e-6


class Played:
    """The least a check needs of a stage: one played head that turns a little."""
    without = Stage.without

    def __init__(self, net, L, blinks=(1.35, 4.4), closed=1.0, deeper=0.0, cheek=0.0, **course):
        n = len(net.X)
        N = ey.point_normals(net.X, net.T)
        m = RuntimeMesh("m", "body", net.X, net.T, np.zeros((n, 4), int), np.tile(np.array([1, 0, 0, 0], np.float32), (n, 1)), N)
        m.report = {"lids": [{"edge": list(map(int, a)), "left_behind": list(map(int, b)), "lid": list(map(int, c)), "lower": q["lower"]} for a, b, c, q in zip(L["edges"], L["left_behind"], L["lid"], [eye(-.032), eye(.032)])]}
        m.vertices, m.normal_vertices, m.shapes, m.turns, m.curve = np.zeros(0, int), np.zeros(0, int), np.zeros((1, 0, 3)), np.zeros((1, 0, 3)), np.zeros((160, 1))
        w = ey.weights(life.blink(160, 20, blinks, **course))
        S = []
        for name in ("half", "closed"):
            D = closed * L[name]
            D[L["points"], 1] += deeper * (np.abs(D[L["points"]]).max(1) > 1e-4)
            D[np.linalg.norm(net.X - [.032, -.08, 1.56], axis=1) < .012] += [0, 0, cheek]
            S.append(D)
        life.add_shapes(m, [("life_lid_half", S[0], L["half_turn"], w[:, 0]), ("life_lid_closed", S[1], L["closed_turn"], w[:, 1])])
        self.body, self.n, self.net = SimpleNamespace(name="m"), 160, net
        self.runtime = SimpleNamespace(meshes={"m": m})

    def rest(self, mesh=None):
        return self.net.X

    def positions(self, t):
        R = axis_angle([0, 0, 1.0], 4 * np.sin(t / 25))[:3, :3]
        return self.runtime.meshes["m"].shaped(t) @ R.T + [0, .001 * t, 0]


def levels(stage):
    return {r["id"]: (r["level"], r["value"]) for r in check_life(stage)[0].rows}


def test_a_good_blink_passes_its_own_checks(lids):
    r = levels(Played(lids[3], lids[4]))
    print(r)
    assert len(r) == 7 and all(level == "ok" for level, _ in r.values())
    assert .04 <= r["life.blink_time.shortest"][1] == r["life.blink_time.longest"][1] <= .2


@pytest.mark.parametrize("fault, row", [({"closed": .7}, "life.eyes_close"), ({"deeper": .0012}, "life.lid_in_front"), ({"deeper": .0012}, "life.lids_cross"), ({"cheek": .001}, "life.only_lids_move"),
                                        ({"hold_s": .6}, "life.blink_time.longest")])
def test_a_bad_blink_is_found(lids, fault, row):
    r = levels(Played(lids[3], lids[4], **fault))
    print(fault, r)
    assert r[row][0] == "fail"


def test_the_skin_can_be_looked_at_without_the_blink(lids):
    s = Played(lids[3], lids[4])
    f = 28
    assert np.abs(s.runtime.meshes["m"].shaped(f) - s.net.X).max() > .001
    with s.without(LIDS) as left:
        assert left == sorted(LIDS) and np.abs(s.runtime.meshes["m"].shaped(f) - s.net.X).max() == 0
    assert np.abs(s.runtime.meshes["m"].shaped(f) - s.net.X).max() > .001
    with s.without(()) as left:
        assert left == []


def test_cut_edges_are_no_crossing_but_real_crossings_are(lids):
    X, T, eyes, net, L = lids
    same = mo.same_place(net.X)
    assert (same[L["edges"][0]] == same[L["left_behind"][0]]).all() and (same[:5] == np.arange(5)).all()
    assert len(mo.intersecting_triangles(net.X, net.T, same=same)[0]) == 0
    P = net.X.copy()
    k = int(np.argmin(np.linalg.norm(P - [0, -.095, 1.6], axis=1)))
    P[k, 1] = .2                                                                  # one point of the nose pulled through the back of the head
    assert len(mo.intersecting_triangles(P, net.T, same=same)[0]) > 0
