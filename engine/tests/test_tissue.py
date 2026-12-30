"""Tissue lattice and solver on synthetic shapes (needs scipy; skipped without it)."""
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hgpt_engine import lattice as lt  # noqa: E402
from hgpt_engine import meshops as mo  # noqa: E402
from hgpt_engine.rotations import axis_angle  # noqa: E402


def box(lo, hi, n=8):
    """Closed box surface, outward normals."""
    lo, hi = np.array(lo, float), np.array(hi, float)
    V, T = [], []
    g = np.linspace(0, 1, n + 1)
    for ax in range(3):
        for side in (0, 1):
            u, v = [(1, 2), (2, 0), (0, 1)][ax]
            b = len(V)
            for a in g:
                for c in g:
                    p = np.zeros(3)
                    p[ax], p[u], p[v] = side, a, c
                    V.append(lo + p * (hi - lo))
            for i in range(n):
                for j in range(n):
                    a, b1, c, d = b + i * (n + 1) + j, b + (i + 1) * (n + 1) + j, b + (i + 1) * (n + 1) + j + 1, b + i * (n + 1) + j + 1
                    q = [[a, b1, c], [a, c, d]]
                    T += q if side else [t[::-1] for t in q]
    return np.array(V), np.array(T)


def test_box_surface_is_closed_and_outward():
    V, T = box((0, 0, 0), (.1, .2, .3))
    assert mo.signed_volume(V, T) == pytest.approx(.006, rel=1e-9)


def test_parts_separated_by_a_thin_gap_do_not_share_nodes():
    a, ta = box((0, 0, 0), (.05, .05, .20))
    b, tb = box((.054, 0, 0), (.10, .05, .20))                   # 4 mm gap, cells are 10 mm
    L = lt.Lattice(np.vstack([a, b]), np.vstack([ta, tb + len(a)]), (-.02, -.02, -.02), (.12, .07, .22), h=.010, sub=5)
    ca = L.locate(np.array([[.049, .02, .1]]))[0]
    cb = L.locate(np.array([[.056, .02, .1]]))[0]
    assert ca >= 0 and cb >= 0 and ca != cb
    assert not set(L.cells[ca]) & set(L.cells[cb])               # a plain grid would glue them
    from scipy.sparse.csgraph import connected_components
    assert connected_components(L.adj)[0] == 2


def test_embedding_is_exact_at_rest_and_for_affine_motion():
    V, T = box((0, 0, 0), (.08, .06, .15))
    L = lt.Lattice(V, T, (-.02, -.02, -.02), (.10, .08, .17))
    n = mo.vertex_normals(V, T)
    c = L.locate(V, -n)
    W = L.embed(V, c)
    assert np.abs(W @ L.q - V).max() < 1e-12                     # standing pose is reproduced exactly: no leakage
    A = axis_angle([1, 2, 3], 80) @ np.diag([1.2, .9, 1.1])
    t = np.array([.3, -.2, .1])
    assert np.abs(W @ (L.q @ A.T + t) - (V @ A.T + t)).max() < 1e-12


def bend(k_volume, angle=90.0):
    V, T = box((-.03, -.03, 0), (.03, .03, .30), 12)
    L = lt.Lattice(V, T, (-.05, -.05, -.02), (.05, .05, .32), h=.0125)
    fixed = (L.q[:, 2] < .06) | (L.q[:, 2] > .24)
    S = lt.ElasticSolver(L, np.ones(len(L)), np.full(len(L), k_volume), fixed)
    x = L.q.copy()
    for a in np.linspace(0, angle, 10)[1:]:
        R = axis_angle([0, 1, 0], a)
        c = np.array([0, 0, .15])
        tgt = np.where(L.q[:, 2:] > .15, (L.q - c) @ R.T + c, L.q)
        x, info = S.solve(x, tgt[S.fixed], [], iterations=120, tol=1e-6)
    W = L.embed(V, L.locate(V, -mo.vertex_normals(V, T)))
    return V, T, W @ x, info


def test_bending_keeps_volume_and_does_not_fold():
    V, T, P, info = bend(4.0)
    v0, v1 = mo.signed_volume(V, T), mo.signed_volume(P, T)
    assert abs(v1 / v0 - 1) < .04
    assert info["inverted_cells"] == 0
    soft = bend(0.0)
    assert abs(mo.signed_volume(soft[2], T) / v0 - 1) > abs(v1 / v0 - 1)


def test_flesh_can_be_held_near_a_path_as_strongly_as_asked():
    """The second solve of every pose: near its own path it changes nothing where the path already is at rest, and it follows the path where it is held firmly."""
    V, T = box((-.03, -.03, 0), (.03, .03, .20), 8)
    L = lt.Lattice(V, T, (-.05, -.05, -.02), (.05, .05, .22), h=.0125)
    fixed = (L.q[:, 2] < .04) | (L.q[:, 2] > .16)
    S = lt.ElasticSolver(L, np.ones(len(L)), np.full(len(L), 4.0), fixed)
    tgt = L.q + np.where(L.q[:, 2:] > .10, [.03, 0, 0], 0.0)
    at_rest, _ = S.solve(L.q, tgt[S.fixed], [], iterations=200, tol=1e-8)
    again, _ = S.solve(at_rest, tgt[S.fixed], [], iterations=60, tol=1e-8, near=(at_rest, 20.0))
    assert np.abs(again - at_rest).max() < 2e-6
    off = at_rest + [0, .004, 0]
    off[fixed] = at_rest[fixed]
    way = [np.abs(S.solve(at_rest, tgt[S.fixed], [], iterations=200, tol=1e-8, near=(off, w))[0] - off)[~fixed].mean() for w in (0.05, 1.0, 20.0, 2000.0)]
    assert way[0] > way[1] > way[2] > way[3] and way[3] < 1e-5
    free, _ = S.solve(L.q, tgt[S.fixed], [], iterations=200, tol=1e-8)
    assert np.abs(free - at_rest).max() < 1e-9, "without a path the solver is what it was"


def test_zero_motion_gives_zero_displacement():
    V, T = box((0, 0, 0), (.08, .06, .15))
    L = lt.Lattice(V, T, (-.02, -.02, -.02), (.10, .08, .17))
    fixed = L.q[:, 2] < .03
    S = lt.ElasticSolver(L, np.ones(len(L)), np.ones(len(L)), fixed)
    x, info = S.solve(L.q, L.q[S.fixed], [], iterations=5)
    assert np.abs(x - L.q).max() < 1e-9


def test_muscle_stretch_shortens_along_the_fibre_and_thickens_across():
    V, T = box((0, 0, 0), (.06, .06, .12))
    L = lt.Lattice(V, T, (-.02, -.02, -.02), (.08, .08, .14))
    fixed = np.zeros(len(L.q), bool)
    fixed[np.argmin(np.linalg.norm(L.q - [.03, .03, 0], axis=1))] = True
    lam = .7
    f = np.array([0, 0, 1.0])
    s = lam * np.outer(f, f) + lam ** -.5 * (np.eye(3) - np.outer(f, f))
    S = lt.ElasticSolver(L, np.ones(len(L)), np.ones(len(L)), fixed)
    x, _ = S.solve(L.q, L.q[S.fixed], [], stretch=np.repeat(s[None], len(L), 0), iterations=200, tol=1e-7)
    W = L.embed(V, L.locate(V, -mo.vertex_normals(V, T)))
    P = W @ x
    assert np.ptp(P[:, 2]) == pytest.approx(.12 * lam, rel=.02)
    assert np.ptp(P[:, 0]) == pytest.approx(.06 * lam ** -.5, rel=.02)
    assert mo.signed_volume(P, T) == pytest.approx(mo.signed_volume(V, T), rel=.02)


def test_a_cord_pulls_but_never_pushes():
    """The armpit ligament is a sheet: it holds when it would have to get longer than it is, and hangs loose otherwise."""
    V, T = box((0, 0, 0), (.06, .06, .12))
    L = lt.Lattice(V, T, (-.02, -.02, -.02), (.08, .08, .14))
    fixed = L.q[:, 2] < .02
    tip = np.array([[.03, .03, .115]])
    W = L.embed_point(tip, L.locate(tip))
    top = np.array([.03, .03, .30])
    S = lt.ElasticSolver(L, np.ones(len(L)), np.ones(len(L)), fixed, [(W, 50.0)])

    def cord(reach):
        def f(Y):
            v = Y - top
            n = np.linalg.norm(v, axis=1)
            return top + v * np.minimum(1, reach / n)[:, None]
        return f
    slack, _ = S.solve(L.q, L.q[S.fixed], [cord(.30)], iterations=80, tol=1e-7)
    assert np.abs(slack - L.q).max() < 1e-6, "a cord that is long enough does nothing"
    tight, _ = S.solve(L.q, L.q[S.fixed], [cord(.165)], iterations=300, tol=1e-7)
    d = np.linalg.norm((W @ tight)[0] - top)
    assert .165 - 1e-6 <= d < .175, "a short one pulls the tissue towards its anchor"


def test_the_armpit_ligament_is_slack_in_the_standing_pose():
    """No leakage: with the arm down the lift is exactly zero, so the standing model cannot be changed by it."""
    from types import SimpleNamespace

    from hgpt_engine.tissue import DEFAULTS, ShoulderTissue
    seen = {}
    P = np.array([[0.0, 0.0, -0.05], [0.01, 0.0, -0.06]])
    top = np.array([0.0, -0.02, 0.0])
    me = SimpleNamespace(sk=SimpleNamespace(bones={"b": SimpleNamespace(rest=np.eye(4))}), lattice=SimpleNamespace(q=np.zeros((1, 3))), fixed=np.zeros(1, bool), fixed_bone=np.zeros(0, int),
                         thorax=SimpleNamespace(bone="b"), bone={"forearm": "b"}, hum=0.295, opt=DEFAULTS,
                         att=[{"name": "armpit ligament", "bone": "b", "anchor": top, "P": P, "rest": np.linalg.norm(P - top, axis=1)}])
    me.att[0]["cord"] = lambda *q: ShoulderTissue._ligament_cord(me, *q)
    for a in (0.0, 24.0, 50.0, 95.0, 170.0):
        me.raised_deg = lambda pose, a=a: a
        f = ShoulderTissue.targets(me, {"b": np.eye(4)})[1][0]
        seen[a] = np.linalg.norm(f(P) - P, axis=1)
    assert (seen[0.0] == 0).all() and (seen[24.0] == 0).all() and (seen[50.0] == 0).all()
    assert seen[95.0] == pytest.approx(DEFAULTS["ligament_mm"] / 1000, rel=1e-6) and (seen[170.0] == seen[95.0]).all()


def test_standing_creases_fade_in_the_crook_of_a_closing_elbow_only():
    from types import SimpleNamespace

    import synthetic
    from hgpt_engine.tissue import DEFAULTS, V03, ShoulderTissue
    sk = synthetic.calibrated()
    rest, fwd = sk.fk({}), np.asarray(sk.forward, float)
    L = {k: sk.landmark_world(rest, f"{k}_R") for k in ("GH", "EJC", "WJC")}
    hum = float(np.linalg.norm(L["EJC"] - L["GH"]))
    up = (L["GH"] - L["EJC"]) / hum
    front = fwd - (fwd @ up) * up
    front /= np.linalg.norm(front)
    P = np.array([L["EJC"] + 0.04 * front, L["EJC"] - 0.04 * front, L["EJC"] + 0.04 * front + 0.6 * hum * up])       # crook, elbow tip, biceps
    b = sk.side_bone("forearm", "R")
    me = SimpleNamespace(sk=sk, s="R", L=L, hum=hum, opt=DEFAULTS, bone={"upperarm": sk.side_bone("upperarm", "R")}, idx=np.arange(3), body=SimpleNamespace(P=P))

    def closed(deg):
        X, W = np.eye(4), np.eye(4)
        axis = np.cross(up, front)
        X[:3, :3] = min((axis_angle(axis, s * deg) for s in (1, -1)), key=lambda R: -float((R @ (L["WJC"] - L["EJC"])) @ front))      # towards the front
        X[:3, 3] = L["EJC"] - X[:3, :3] @ L["EJC"]
        W[:3] = np.asarray(sk.bones[b].rest)[:3]
        return sk.fk({b: np.linalg.inv(W) @ X @ W})
    share = {d: ShoulderTissue.crook(me, closed(d)) for d in (0, 20, 45, 90)}
    assert (share[0] == 0).all() and (share[20] == 0).all()                    # the standing model and small bends keep every crease
    assert 0.1 < share[45][0] < 0.9 and share[90][0] > 0.99
    assert (share[90][1:] == 0).all()                                          # neither the tip of the elbow nor the biceps loses its shape
    me.opt = {**DEFAULTS, **V03}
    assert (ShoulderTissue.crook(me, closed(90)) == 0).all()                    # v0.3 stays as it was


def test_a_point_in_the_flesh_of_the_wrong_wall_follows_its_neighbours():
    a, ta = box((0, 0, 0), (.05, .05, .20))
    b, tb = box((.054, 0, 0), (.10, .05, .20))
    V, T = np.vstack([a, b]), np.vstack([ta, tb + len(a)])
    L = lt.Lattice(V, T, (-.02, -.02, -.02), (.12, .07, .22), h=.010, sub=5)
    right = L.locate(V, -mo.vertex_normals(V, T))
    E = mo.edges_of(T)
    same, moved = L.agree(V, right, E)
    assert len(moved) == 0 and np.array_equal(same, right)                         # nothing happens where all is well
    i = int(np.argmin(np.linalg.norm(a - [.05, .025, .10], axis=1)))
    wrong = right.copy()
    wrong[i] = L.locate(np.array([[.060, .025, .10]]))[0]
    cell, moved = L.agree(V, wrong, E)
    assert moved.tolist() == [i] and L.centre[cell[i], 0] < .052


def test_the_upper_trapezius_glides_over_the_blade_and_nothing_else_changes():
    from types import SimpleNamespace

    import synthetic
    from hgpt_engine.tissue import DEFAULTS, ShoulderTissue
    sk = synthetic.calibrated()
    rest, lat = sk.fk({}), -np.asarray(sk.anatomical_right, float)
    L = {k: sk.landmark_world(rest, f"{k}_L") for k in ("GH", "EJC", "TS", "SA", "GC", "LB1", "LB2", "AI", "MB1", "MB2", "AA", "SC", "AC")}
    g = np.arange(-0.16, 0.16, 0.008)
    C = np.stack(np.meshgrid(g, g, g, indexing="ij"), -1).reshape(-1, 3) + (L["TS"] + L["AA"]) / 2

    def stiffness(**options):
        me = SimpleNamespace(sk=sk, s="L", L=L, lat=lat, opt={**DEFAULTS, **options}, thorax=SimpleNamespace(gap_rest=lambda X: (np.full(len(X), 0.5),)),
                             lattice=type("Cells", (), {"centre": C, "h": 0.011, "__len__": lambda self: len(C)})())
        me._above_the_blade = lambda X: ShoulderTissue._above_the_blade(me, X)
        ShoulderTissue._tag(me)
        return me
    grown, free = stiffness(), stiffness(trapezius_glide=0.01)
    layer = free.k < grown.k
    assert layer.sum() > 20 and free.k[layer].max() == 0.01 and np.array_equal(free.k[~layer], grown.k[~layer])
    height = ShoulderTissue._above_the_blade(free, C[layer])
    a, b = DEFAULTS["trapezius_glide_mm"]
    assert height.min() > a / 1000 and height.max() < b / 1000                 # a layer above the blade; the muscle above it and the flesh in the hollow keep their stiffness
    x = (C[layer] - L["TS"]) @ lat
    middle = (sk.landmark_world(rest, "C7") - L["TS"]) @ lat
    assert x.min() > 0.7 * middle and x.max() < (L["AA"] - L["TS"]) @ lat + 0.01       # neither the neck nor the deltoid
    assert not hasattr(grown, "over_the_blade")                                  # off by default


def test_over_the_spine_the_flesh_hands_over_to_the_neck_lower_down_than_beside_it():
    from types import SimpleNamespace
    from hgpt_engine.tissue import DEFAULTS, ShoulderTissue
    z = np.linspace(1.0, 1.8, 161)
    line = lambda x, y: np.column_stack([np.full(161, x), np.full(161, y), z])
    P = np.vstack([line(0.005, .05), line(0.09, .05), line(0.005, -.05), line(0.09, -.05)])
    T = np.array([[i, i + 1, i + 161] for i in range(160)] + [[i + 1, i + 162, i + 161] for i in range(160)] + [[i + 322, i + 483, i + 323] for i in range(160)] + [[i + 323, i + 483, i + 484] for i in range(160)])

    def weight(**o):
        lat = SimpleNamespace(h=0.011, locate=lambda Q, n: np.arange(len(Q)), centre=None, embed=lambda Q, c: None, blend=None)
        me = SimpleNamespace(opt={**DEFAULTS, "neighbours_vote": False, **o}, lattice=lat, thorax=SimpleNamespace(x0=0.0), lat=np.array([1.0, 0, 0]), z_range=(1.05, 1.70),
                             L={"GH": np.array([.18, 0, 1.45]), "EJC": np.array([.25, 0, 1.2]), "WJC": np.array([.3, 0, .95])})
        out = np.zeros(len(P))
        lat.locate = lambda Q, n: (setattr(lat, "centre", Q), np.arange(len(Q)))[1]
        q = ShoulderTissue.own(me, P, T)
        out[q.idx] = q.w
        return out.reshape(4, 161)
    plain, low = weight(), weight(spine_lower_m=0.04)
    top = lambda w: z[w > 0.5].max()
    assert abs(top(plain[0]) - top(low[0]) - 0.04) < 0.006, "over the spine"
    assert np.allclose(plain[1], low[1]) and np.allclose(plain[2], low[2]), "neither beside it nor in front"


def arm_flesh(**options):
    """The attachments of a synthetic right arm: a round arm of flesh along the bones."""
    from types import SimpleNamespace

    import synthetic
    from hgpt_engine.tissue import DEFAULTS, ShoulderTissue
    from hgpt_engine.rotations import unit
    sk = synthetic.calibrated()
    rest = sk.fk({})
    L = {k: np.asarray(sk.landmark_world(rest, f"{k}_R")) for k in ("GH", "EJC", "WJC")}
    P, T = synthetic.tube(60, 32, 0.045, float(np.linalg.norm(L["EJC"] - L["GH"])) + 0.08)
    z = unit(L["EJC"] - L["GH"])
    x = unit(np.cross(z, [0.0, 1.0, 0.0]))
    P = L["GH"] - 0.02 * z + P @ np.array([x, np.cross(z, x), z])
    lat = lt.Lattice(P, T, P.min(0) - 0.02, P.max(0) + 0.02, h=0.011)
    me = SimpleNamespace(sk=sk, s="R", L=L, opt={**DEFAULTS, **options}, hum=float(np.linalg.norm(L["EJC"] - L["GH"])), skin_rest=P, lattice=lat, att=[],
                         bone={b: sk.side_bone(b, "R") for b in ("upperarm", "forearm")}, t=(lat.centre - L["GH"]) @ z / np.linalg.norm(L["EJC"] - L["GH"]))
    return me, ShoulderTissue, sk, rest, z


def test_the_tendon_of_the_biceps_holds_its_belly_and_never_pushes():
    me, Tissue, sk, rest, down = arm_flesh(tendon=8.0)
    me._tendon_cord = lambda *q: Tissue._tendon_cord(me, *q)
    hinge = np.cross(down, np.asarray(sk.forward, float))
    Tissue._tendon(me, me.lattice, (me.L["WJC"] - me.L["EJC"]) / np.linalg.norm(me.L["WJC"] - me.L["EJC"]), hinge / np.linalg.norm(hinge))
    (a,), P = me.att, me.att[0]["P"]
    assert len(P) > 5 and a["bone"] == sk.side_bone("forearm", "R")
    share = (P - me.L["GH"]) @ down / me.hum
    assert share.min() >= 0.68 and share.max() <= 0.90 and ((P - me.L["GH"]) @ np.asarray(sk.forward, float) > 0).all(), "the lower end of the muscle in front of the bone"
    f = Tissue._tendon_cord(me, a, rest, np.eye(4))
    assert np.abs(f(P) - P).max() < 1e-12, "slack in the standing model"
    towards = (a["anchor"] - P) / np.linalg.norm(a["anchor"] - P, axis=1)[:, None]
    assert np.abs(f(P + 0.005 * towards) - (P + 0.005 * towards)).max() < 1e-12, "it does not push"
    assert np.abs(f(P - 0.010 * towards) - P).max() < 1e-9, "flesh drawn towards the shoulder is brought back"


def test_the_sheets_of_the_upper_arm_are_off_by_default():
    from hgpt_engine.tissue import DEFAULTS
    assert DEFAULTS["septa"] == 0 and DEFAULTS["tendon"] == 0, "models solved before stay as they are"
