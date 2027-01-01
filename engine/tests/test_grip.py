"""A power grip on an artificial hand: it closes round the real handle size without entering it, both hands alike, and the checks see a bad grip."""
import sys
import types
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import meshops as mo  # noqa: E402
from hgpt_engine.arm import ArmChain  # noqa: E402
from hgpt_engine.grip import DIGITS, FINGERS, LIMITS, GripSolver, HandModel, HandSkin, contact_report  # noqa: E402
from hgpt_engine.parallel import Workers  # noqa: E402
from hgpt_engine.solids import DumbbellSolid  # noqa: E402

REAL = {"shape": "hex", "handle_radius": 0.016, "clear_length": 0.135, "head_length": 0.083, "head_circumradius": 0.0694}
N = 12


def tube(centres, radii, across):
    """Closed skin round a chain of points; ``across`` = direction of the wide radius."""
    C, V = np.asarray(centres, float), []
    a = np.linspace(0, 2 * np.pi, N, endpoint=False)
    for i, c in enumerate(C):
        d = C[min(i + 1, len(C) - 1)] - C[max(i - 1, 0)]
        d = d / np.linalg.norm(d)
        u = across - (across @ d) * d
        u = u / np.linalg.norm(u)
        r = np.broadcast_to(radii[i], 2)
        V.append(c + r[0] * np.cos(a)[:, None] * u + r[1] * np.sin(a)[:, None] * np.cross(d, u))
    n = len(C)
    T = [q for i in range(n - 1) for j in range(N) for q in ([i * N + j, i * N + (j + 1) % N, (i + 1) * N + j], [i * N + (j + 1) % N, (i + 1) * N + (j + 1) % N, (i + 1) * N + j])]
    T += [q for j in range(N) for q in ([n * N, (j + 1) % N, j], [n * N + 1, (n - 1) * N + j, (n - 1) * N + (j + 1) % N])]
    return np.vstack(V + [C[:1], C[-1:]]), np.array(T)


def build(side):
    """Flat palm and five digits on the synthetic skeleton; the fingers begin just outside the palm, the root of the thumb lies in it.

    The left hand is the exact mirror image of the right one."""
    sk = synthetic.calibrated()
    b = lambda q: sk.bones[sk.side_bone(q, "R")]
    w, k = b("hand").head, b("middle_01").head
    f = (k - w) / np.linalg.norm(k - w)
    fore, inner = np.array([0, -1.0, 0]), np.array([1.0, 0, 0])                 # thumb side; the side of the palm
    V, T, bone = [], [], []

    def add(C, r, names, across=fore):
        v, t = tube(C, r, across)
        T.append(t + sum(map(len, V)))
        V.append(v)
        bone.extend(list(np.repeat(names, N)) + [names[0], names[-1]])
    s = np.linspace(-.03, .078, 12)
    add([w + f * q + np.array([0, .003, 0]) for q in s], [(.030, .011)] * 12, ["forearm" if q < 0 else "hand" for q in s])
    for d in DIGITS:
        J = [b(f"{d}_0{j}") for j in (1, 2, 3)]
        P = [J[0].head, J[1].head, J[2].head, J[2].tail]
        C, R, B = [], [], []
        for j in range(3):
            for q in np.linspace(0, 1, 6)[:-1 if j < 2 else None]:
                C.append(P[j] + q * (P[j + 1] - P[j]))
                r = (.0088 - .0010 * (j + q) / 3) if d == "thumb" else (.0066 - .0006 * (j + q) / 3)
                R.append((r, 0.8 * r) if d == "thumb" else (r, r))              # a thumb is wider than deep: its nail shows how it bends
                B.append(f"{d}_0{j + 1}")
        R[0], R[-1] = (.004, .004), (.003, .0025) if d == "thumb" else (.003, .003)
        pad = -fore + 0.5 * inner                                               # the thumb's pad looks at the fingers and the palm
        add(C, R, B, np.cross(P[3] - P[2], pad) if d == "thumb" else fore)
    V, T = np.vstack(V), np.vstack(T)
    if side == "L":
        V = V * [-1.0, 1, 1]
    if mo.signed_volume(V, T) < 0:
        T = T[:, ::-1]
    order = sorted(sk.bones)
    index = {n: i for i, n in enumerate(order)}
    body = types.SimpleNamespace(w_bone=np.array([[index[sk.side_bone(n, side)]] for n in bone]), w=np.ones((len(V), 1)), tris=T, unweighted=np.zeros(len(V), bool), n=len(V))
    pkg = types.SimpleNamespace(body=body, order=order, bone_index=index, bones=sk.bones)
    return types.SimpleNamespace(sk=sk, pkg=pkg, V=V, T=T, hand=HandModel(pkg, sk, side, ArmChain(sk, None).side[side], V, T), solid=DumbbellSolid(REAL))


def solved(side):
    h = build(side)
    G = GripSolver(h.hand, h.solid)
    return G.result(G.solve())


@pytest.fixture(scope="module")
def grips():
    out = {s: build(s) for s in "RL"}
    with Workers(2) as ex:
        for h, r in zip(out.values(), ex.map(solved, "RL")):
            h.rep, h.X, h.dh, h.dp = r
    return out


def test_the_hand_closes_round_the_handle_without_entering_it(grips):
    for s, h in grips.items():
        r = contact_report(h.hand, h.dh, h.dp)
        assert r["too_deep"] == 0 and r["deepest_mm"] < 4 and r["nearest_head_mm"] > 4, (s, r)
        assert all(-2.6 < r["segments"][f"{d}_{j}"] < 2.6 for d in FINGERS for j in (2, 3)), (s, r)          # middle and end segments lie on it
        assert -4 < r["segments"]["palm"] < 1 and r["touching_vertices"] > 40
        assert h.solid.r == REAL["handle_radius"]                                                               # the dumbbell kept its size


def test_joints_stay_within_human_limits(grips):
    for h in grips.values():
        a = h.rep["joint_angles"]
        for k, v in a.items():
            lim = LIMITS.get(k) or LIMITS.get(k.split("_")[-1])
            assert lim is None or lim[0] - 1e-6 <= v <= lim[1] + 1e-6, (k, v)
        assert all(a[f"{d}_{j}"] > 15 for d in FINGERS for j in ("mcp", "pip", "dip"))                         # really closed


def test_a_mirrored_hand_gets_the_mirrored_grip(grips):
    r, l = (grips[s].rep for s in "RL")
    assert max(abs(r["joint_angles"][k] - l["joint_angles"][k]) for k in r["joint_angles"]) < 0.5
    assert np.linalg.norm(np.subtract(r["handle_centre_hand"], l["handle_centre_hand"])) < 0.0005


def test_fingers_lie_side_by_side_and_the_handle_stays_where_it_is_held(grips):
    """A hand closed anew under a movement that exists: the handle keeps its place exactly, the fingers close to a fist without gaps between them."""
    h = grips["R"]

    def gaps(S, q):
        D = S.h.motions(S.decode(q)[2])
        sp = {d: S._shapes(D, d) for d in FINGERS}
        return [float(S._apart(sp[a], sp[b])[:, S._free(b):].min(0).max() * 1000) for a, b in zip(FINGERS[:-1], FINGERS[1:])]
    old = GripSolver(h.hand, h.solid, {"fixed": {f"{d}_spread": v for d, v in zip(FINGERS, (-9.0, -3.0, 3.0, 9.0))}})            # fingers held apart on purpose
    first = old.solve()
    apart = dict(zip(old.keys, first))
    assert [apart[f"{d}_spread"] for d in FINGERS] == [-9.0, -3.0, 3.0, 9.0]
    hold = {k: float(apart[k]) + d for k, d in (("c0", 0.5), ("c1", 0.0), ("c2", 0.0), ("e_x", 1.0), ("e_z", 0.0))}
    G = GripSolver(h.hand, h.solid, {"beside": 2.0, "spread_limit": 6.0, "fixed": hold})
    q = G.solve()
    now = dict(zip(G.keys, q))
    assert all(now[k] == v for k, v in hold.items())                                                           # held exactly where the movement has it
    assert max(abs(now[f"{d}_spread"]) for d in FINGERS) <= 6.0
    rep, _, dh, dp = G.result(q)
    r, was, is_ = contact_report(h.hand, dh, dp), gaps(old, first), gaps(G, q)
    print("largest gap beside a neighbour, mm", np.round(was, 2), "->", np.round(is_, 2), "too deep", r["too_deep"], "deepest", r["deepest_mm"])
    assert r["too_deep"] == 0 and all(rep["joint_angles"][f"{d}_{j}"] > 15 for d in FINGERS for j in ("mcp", "pip", "dip"))
    assert max(is_) < max(was) and max(is_) < 1.5


def test_the_report_sees_an_open_hand_and_a_handle_pushed_into_the_palm(grips):
    h = grips["R"]
    away = np.full(len(h.dh), 0.02)
    r = contact_report(h.hand, away, away)
    assert r["touching_vertices"] == 0 and r["segments"]["palm"] == 20
    c, e = np.array(h.rep["handle_centre_hand"]), np.array(h.rep["handle_axis_hand"])
    dh, dp = h.solid.sdf_parts(h.solid.local(h.X, c + [0, 0, 0.008], e, up=(0, 0, 1.0)))
    r = contact_report(h.hand, dh, dp)
    assert r["too_deep"] > 3 and r["deepest_mm"] > 6
    dh, dp = h.solid.sdf_parts(h.solid.local(h.X, c + e * 0.05, e, up=(0, 0, 1.0)))                               # hand slid along the handle into a head
    assert contact_report(h.hand, dh, dp)["deepest_in_heads_mm"] > 4


def test_turning_a_finger_joint_moves_that_finger_only(grips):
    m = grips["R"].hand
    zero = {k: ((0, 0, 0) if k == "thumb_1" else (0, 0)) if k.endswith("_1") else 0.0 for k in m.names}
    assert np.abs(m.positions(m.motions(zero)) - m.P).max() < 1e-12
    X = m.positions(m.motions({**zero, "ring_2": 40.0}))
    moved = np.linalg.norm(X - m.P, axis=1) > 1e-9
    assert set(np.unique(m.dom[moved])) == {m.names.index("ring_2") + 1, m.names.index("ring_3") + 1}


def test_a_finger_inside_its_neighbour_is_found():
    """Good: the open hand, and one finger bent on its own. Bad: between two frames the index finger swings sideways through the middle finger."""
    from hgpt_engine import mesh_checks as mc
    from hgpt_engine.coverage import FULL
    h = build("R")
    m, rest = h.hand, h.hand.to_hand(h.V)
    n, on = len(rest), np.isin(np.arange(len(rest)), h.hand.index)
    areas = types.SimpleNamespace(keys=["forearm", "hand"], label=on.astype(int), side=np.full(n, "R"), v02_shoulder=np.ones(n, bool), v02_hand=on)
    ctx = mc.SurfaceContext(rest, h.T, synthetic.edges_of(h.T), areas, "hand")
    zero = {k: ((0, 0, 0) if k == "thumb_1" else (0, 0)) if k.endswith("_1") else 0.0 for k in m.names}

    def at(**turned):
        X = rest.copy()
        X[m.index] = m.positions(m.motions({**zero, **turned}))
        return X

    def crossings(X, when):
        cl = mc.check_surface(ctx, lambda t: X if t == when else rest, 8, None, mode=FULL, workers=1)[0]
        return [r for r in cl.rows if r["id"].startswith("skin.cuts_through_itself") and not r["id"].endswith(".source")]      # the thumb's root is wired into the palm
    assert all(r["level"] == "ok" for r in crossings(at(index_1=(50.0, 0.0), index_2=50.0), 3.5)), "a finger that bends beside its neighbour is no fault"
    middle = rest[m.index][m.dom == m.names.index("middle_2") + 1].mean(0)
    X = min((at(index_1=(0.0, a)) for a in (-25.0, 25.0)), key=lambda q: np.linalg.norm(q[m.index][m.dom == m.names.index("index_2") + 1].mean(0) - middle))
    bad = [r for r in crossings(X, 3.5) if r["level"] != "ok"]
    assert [(r["id"], r["level"], r["frame"]) for r in bad] == [("skin.cuts_through_itself.hand", "fail", 3.5)] and bad[0]["value"] > 10, bad
    dom = np.zeros(n, int)
    dom[m.index] = m.dom
    fingers = {m.names[d - 1].split("_")[0] for d in dom[h.T[np.ravel(bad[0]["highlight"]["triangles"])]].ravel()}
    assert fingers == {"index", "middle"}, fingers


@pytest.fixture(scope="module")
def skins(grips):
    pytest.importorskip("scipy")
    h = grips["R"]
    ev = types.SimpleNamespace(pose=lambda basis: h.sk.fk({n: np.asarray(B)[:3, :3] for n, B in basis.items()}))
    K = HandSkin(h.pkg, ev, h.hand, h.solid, h.V)
    return h, K


def test_skin_of_the_closed_hand_lies_on_the_handle_and_not_in_itself(skins):
    h, K = skins
    y, w, rec = K.solve(h.rep, how="weights")
    assert rec["too_deep"] == 0 and rec["crossings"] == 0 and rec["touching"] > 40 and rec["deepest_between_points_mm"] <= 2.0, rec
    x = h.hand.to_hand(h.V[K.idx])[:, 0]
    assert w[x < 0].max(initial=0) == 0 and w[x > 0.4 * h.hand.head["middle_1"][0]].min() == 1                    # the arm keeps its own skin
    assert np.abs(y - h.V[K.idx])[x < -0.005].max(initial=0) < 1e-4


def test_a_finger_that_shrivels_to_a_blade_is_noticed(skins):
    h, K = skins
    Y = h.V[K.idx].copy()
    assert K.area_share(Y)[0] == 1.0
    back = np.zeros(len(h.V), int)
    back[h.hand.index] = h.hand.dom
    m = back[K.idx] == h.hand.names.index("ring_3") + 1
    c = Y[m].mean(0)
    Y[m] = c + 0.5 * (Y[m] - c)
    share, where = K.area_share(Y)
    assert abs(share - 0.25) < 0.01 and where == "ring_3"


def test_elastic_hand_flesh_rests_exactly_and_follows_one_finger(skins):
    h, K = skins
    m, F = h.hand, K.flesh()
    zero = {k: ((0, 0, 0) if k == "thumb_1" else (0, 0)) if k.endswith("_1") else 0.0 for k in m.names}
    P = m.to_hand(h.V[K.idx])
    X, G, _ = F.solve(zero)
    assert np.abs(X - P).max() < 2e-5 and np.abs(G - np.eye(3)).max() < 1e-3
    X, _, info = F.solve({**zero, "index_1": (35.0, 0.0)})
    move, back = np.linalg.norm(X - P, axis=1), np.full(len(h.V), -1)
    back[m.index] = np.arange(len(m.index))
    dom = m.dom[back[K.idx]]
    tip, others = dom == m.names.index("index_3") + 1, np.isin(dom, [m.names.index(f"{d}_3") + 1 for d in ("middle", "ring", "pinky")])
    L = sum(m.length[f"index_{j}"] for j in (1, 2, 3))
    assert move[tip].max() > 0.45 * L and move[others].max() < 0.1 * move[tip].max()


def test_a_thumb_that_stops_short_is_closed_by_what_the_skins_leave_open(skins):
    h, K = skins
    m, G = h.hand, GripSolver(h.hand, h.solid)
    assert K.thumb_gap(K._carried(h.rep, "weights")[0], h.rep) < 0.001
    q = {**h.rep["joint_angles"], "thumb_out": h.rep["joint_angles"]["thumb_out"] - 12}                                     # turned away from the fingers by hand
    basis = {n: B.tolist() for n, B in m.basis(GripSolver.angles(m, q)).items()}
    loose = {**h.rep, "joint_angles": q, "finger_basis": basis}
    g = K.thumb_gap(K._carried(loose, "weights")[0], loose)
    assert 0.004 < g < 0.010
    new = G.close_thumb(loose, g)
    after = K.thumb_gap(K._carried(new, "weights")[0], new)
    assert after < 0.001 and new["thumb_closed_by_mm"] == pytest.approx(1000 * g, abs=0.01)
    assert new["handle_centre_hand"] == loose["handle_centre_hand"] and all(new["finger_basis"][n] == B for n, B in basis.items() if "thumb" not in n)
    assert any(new["finger_basis"][n] != B for n, B in basis.items() if "thumb" in n)
