"""The checks of the outer shape find lobes, dents, edges, steps, lost contours, wrong elbows and lost volume - and leave a sound body alone (needs scipy)."""
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import shape_checks as sc  # noqa: E402
from hgpt_engine.moments import Moments  # noqa: E402
from hgpt_engine.rotations import axis_angle, to_quat_wxyz  # noqa: E402
from hgpt_engine.stage import Stage  # noqa: E402

ring = lambda n=720: np.linspace(0, 2 * np.pi, n, endpoint=False)


# ---------------------------------------------------------------------------------------------- outlines
def test_a_bow_is_measured_over_its_chord():
    a = np.linspace(-1.2, 1.2, 400)
    for R in (0.045, 0.08, 0.2):
        h, i, line = sc.bow(R * np.column_stack([np.cos(a), np.sin(a)]), 0.08)
        assert h * 1000 == pytest.approx(R * (1 - np.cos(0.04 / R)) * 1000, abs=0.35)
    straight = np.column_stack([0 * a, a])
    assert sc.bow(straight, 0.08)[0] < 1e-9
    assert sc.bow(np.column_stack([-0.05 * np.cos(a), 0.05 * np.sin(a)]), 0.08)[0] < 1e-9, "a hollow is not a lobe"


def test_dents_and_edges_of_an_outline():
    a = ring()
    oval = np.column_stack([0.05 * np.cos(a), 0.04 * np.sin(a)])
    assert sc.dent(oval)[0] * 1000 < 0.01
    hit = oval * (1 - 0.2 * np.exp(-0.5 * ((a - 1.6) / 0.12) ** 2))[:, None]
    d, i = sc.dent(hit)
    assert 5.5 < d * 1000 < 8.1 and abs(a[i] - 1.6) < 0.05, "8 mm deep, less the round of the outline that the hull cuts off"
    e, p = sc.edge(0.045 * np.column_stack([np.cos(a), np.sin(a)]))
    assert e == pytest.approx(np.degrees(0.024 / 0.045), abs=1.5), "a round arm turns evenly"
    q = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * 0.04
    e, p = sc.edge(q)
    assert e > 80 and np.abs(np.abs(p) - 0.04).max() < 0.008


def test_a_notch_counts_only_where_the_standing_arm_has_none():
    z = np.arange(0, 0.4, 0.004)
    arm = 0.05 - 0.04 * z + 0.004 * np.sin(z / 0.12)
    dip = lambda at, deep: deep * np.exp(-0.5 * ((z - at) / 0.012) ** 2)
    assert sc.notch(z, arm, 0.08)[0] < 1e-9, "a taper is no notch"
    d, i = sc.notch(z, arm - dip(0.2, 0.008), 0.08)
    assert 5.5 < d * 1000 < 8.1 and abs(z[i] - 0.2) < 0.01
    assert sc.notch(z, arm - dip(0.2, 0.008), 0.08, arm - dip(0.215, 0.008))[0] * 1000 < 0.6, "the standing notch may sit a little further along"
    r = arm - dip(0.2, 0.008)
    r[:3] = np.nan
    assert sc.notch(z, r, 0.08)[0] == pytest.approx(d)


def test_a_ray_leaves_through_the_nearest_triangle():
    P, T = synthetic.tube(radius=0.05, length=0.4)
    A, B, C = (P[T[:, k]] for k in range(3))
    ax = int(np.argmax(np.ptp(P, axis=0)))
    d = np.eye(3)[(ax + 1) % 3]
    assert sc._ray(P.mean(0), d, A, B, C) == pytest.approx(0.05, abs=0.002)
    assert sc._ray(P.mean(0) + 0.2 * d, d, A, B, C) is None


# ---------------------------------------------------------------------------------------------- a whole body
def raised(sk, deg, bend=0.0):
    B, fwd = {}, np.asarray(sk.forward, float)
    way = np.sign(np.cross(fwd, [0, 0, -1.0]) @ sk.anatomical_right)
    for s in "RL":
        k = 1 if s == "R" else -1
        for n, a in (("upperarm", 2 / 3 * deg), ("scapula", 1 / 3 * deg)):
            b = sk.side_bone(n, s)
            R = sk.bones[b].rest[:3, :3]
            B[b] = R.T @ axis_angle(fwd, way * a * k) @ R
    return {b: to_quat_wxyz(M) for b, M in B.items()}


class Shaped(Stage):
    """A stage whose surface is changed on purpose."""
    change = staticmethod(lambda t, X, pose: X)

    def positions(self, t, mesh=None):
        return self.change(t, super().positions(t, mesh), self.pose(t))


@pytest.fixture(scope="module")
def body(tmp_path_factory):
    d = tmp_path_factory.mktemp("shape")
    sk, P, T = synthetic.upper_body(d / "m")
    motion = {"fps": 20, "frames": [{"rot": raised(sk, a)} for a in (0, 0, 60, 125, 125)]}
    make = lambda: Shaped(d / "m", motion, {}, sk)
    st = make()
    cl, se = sc.check_shape(st, workers=1)
    return sk, P, T, make, {(r["id"], r["side"]): r for r in cl.rows}, se


def rows(make, change):
    st = make()
    st.change = change
    return {(r["id"], r["side"]): r for r in sc.check_shape(st, workers=1)[0].rows}


def test_every_moment_is_examined_once_per_surface(body):
    M = Moments(body[3]())
    assert len(M.times) == 9 and len(M.shown) == 5, "two held poses, three moves with a moment half-way in each"
    assert M.index[0] == M.index[1] == M.index[2] and M.index[-1] == M.index[-3]
    seen = []
    assert M.each(lambda m: seen.append(m[0]) or m[0], 1)[1] == 0.0 and len(seen) == 5
    c = M.coverage()
    assert c.dims["frames"] == (5, 5) and c.subframes == 4


def test_a_check_that_cannot_be_done_is_not_a_pass(body):
    r = body[4]["shape.volume.neck", None] if ("shape.volume.neck", None) in body[4] else body[4]["shape.volume.neck", "both"]
    assert r["level"] == "warn" and "could not be measured" in r["problem"]


def test_a_lobe_behind_the_armpit_is_hanging_tissue(body):
    sk, P, T, make, base, _ = body

    def lobe(t, X, pose):
        if t < 2.9:
            return X
        lat = np.asarray(sk.anatomical_right, float)
        z = X[:, 2] - (sk.landmark_world(pose, "GH_R")[2] - 0.16)
        flank = (X @ lat > 0.05) & (X @ lat < 0.30)
        return X + (0.05 * np.exp(-0.5 * (z / 0.018) ** 2) * flank)[:, None] * lat
    r = rows(make, lobe)
    k = ("shape.hanging", "right")
    assert r[k]["value"] > base[k]["value"] + 8 and r[k]["level"] == "fail" and r[k]["frame"] >= 2.9
    assert r["shape.hanging", "left"]["value"] == pytest.approx(base["shape.hanging", "left"]["value"], abs=0.3)


def test_the_end_of_the_elbow_is_not_hanging_tissue(body):
    """The point of a bent elbow stands out below the arm. That is bone; the same bow half-way up the arm would be a lobe."""
    sk, P, T, make, base, _ = body

    def drop(at):
        def change(t, X, pose):
            if t < 2.9:
                return X
            u, r, d, n = arm_frame(sk, pose, X)
            down = np.array([0, 0, -1.0])
            down = down - (down @ n) * n
            under = np.maximum(r @ down / np.maximum(d * np.linalg.norm(down), 1e-9), 0)
            return X + (0.035 * np.exp(-0.5 * ((u - at) / 0.05) ** 2) * under * (d < 0.075))[:, None] * down / np.linalg.norm(down)
        return change
    k = ("shape.hanging", "right")
    tip, middle = rows(make, drop(1.0))[k], rows(make, drop(0.55))[k]
    assert middle["value"] > base[k]["value"] + 6, "the same bow at the middle of the arm counts"
    assert tip["value"] < base[k]["value"] + 3 and tip["level"] == base[k]["level"]


def test_an_arm_without_a_closed_outline_is_said_to_be_unmeasured(body, monkeypatch):
    make = body[3]
    monkeypatch.setattr(sc.mo, "enclosing_loop", lambda *a, **k: None)
    q = {(r["id"], r["side"]): r for r in sc.check_shape(make(), workers=1)[0].rows}
    r = q["shape.dent.upper", "right"]
    assert r["level"] == "warn" and "could not be measured" in r["problem"] and r["value"] is None


def arm_frame(sk, pose, X, part=("GH_R", "EJC_R")):
    a, b = (np.asarray(sk.landmark_world(pose, n)) for n in part)
    n = (b - a) / np.linalg.norm(b - a)
    u = (X - a) @ n / np.linalg.norm(b - a)
    r = X - a - ((X - a) @ n)[:, None] * n
    return u, r, np.linalg.norm(r, axis=1), n


def test_a_cut_that_goes_on_into_the_forearm_is_not_the_outline_of_the_upper_arm(body):
    """In a bent arm the cut can pass through the crease of the elbow into a bit of forearm and come back hardly larger; that says nothing about the upper arm."""
    a, h = np.meshgrid(np.arange(24) * np.pi / 12, np.linspace(0, 1, 41), indexing="ij")
    i = np.arange(a.size).reshape(a.shape)
    p, q = i[:, :-1].ravel(), np.roll(i, -1, 0)[:, :-1].ravel()
    T = np.vstack([np.column_stack([p, q, q + 1]), np.column_stack([p, q + 1, p + 1])])
    straight = np.column_stack([0.2 * np.cos(a.ravel()), 0.2 * np.sin(a.ravel()), h.ravel()])
    far = T[(h.ravel() > 0.5)[T].all(1)]                         # the half beyond the joint
    U = straight.copy()                                          # bent into a U: the front of the bend is drawn back to a height of 0.31
    b = np.clip((h.ravel() - 0.3) / 0.4, 0, 1) * np.pi
    U[:, 0] = 0.25 - (0.25 - straight[:, 0]) * np.cos(b)
    U[:, 2] = np.minimum(h.ravel(), 0.3) + (0.25 - straight[:, 0]) * np.sin(b) - np.maximum(h.ravel() - 0.7, 0)
    up = np.array([0, 0, 1.0])
    for X, z, joined in ((straight, 0.38, False), (U, 0.38, True), (U, 0.21, False)):
        c = np.array([0, 0, z])
        L = sc.mo.enclosing_loop(sc.mo.section_loops(X, T, c, up), c, up)
        assert L is not None and sc.Contours.crosses(X, far, L, c, up) == joined, z
    C = sc.Contours(body[3]())
    assert C.standing and set(C.sections(C.P, C.pose0, C.standing)) == set(C.standing), "arms that hang are measured as before"


def bent_tube(bend, r=0.05, half=0.30, n=48, m=25):
    """Two straight tubes that meet in the plane that halves the bend; the crook looks along +x. Same points and triangles for every bend. (points, triangles, belongs to the forearm)"""
    a, h = np.meshgrid(np.arange(n) * 2 * np.pi / n, np.linspace(0, 1, m), indexing="ij")
    t = np.tan(np.radians(bend) / 2)
    low = np.column_stack([r * np.cos(a.ravel()), r * np.sin(a.ravel()), -half + h.ravel() * (half - r * np.cos(a.ravel()) * t)])
    c, k = np.cos(np.radians(bend) / 2), np.sin(np.radians(bend) / 2)
    mid = np.array([k, 0, c])                                    # normal of the plane between the halves
    high = low - 2 * (low @ mid)[:, None] * mid
    i = np.arange(a.size).reshape(a.shape)
    p, q = i[:, :-1].ravel(), np.roll(i, -1, 0)[:, :-1].ravel()
    T = np.vstack([np.column_stack([p, q, q + 1]), np.column_stack([p, q + 1, p + 1])])
    rim, own = i[:, -1], np.arange(a.size) + a.size
    own[rim] = rim                                               # the ring at the elbow belongs to both
    return np.vstack([low, high]), np.vstack([T, own[T][:, ::-1]]), np.r_[np.zeros(len(T), bool), np.ones(len(T), bool)]


def test_the_halves_of_a_bent_arm_meet_in_the_plane_between_them():
    P, T, fore = bent_tube(34)
    mark = lambda b: (np.array([0, 0, -0.30]), np.zeros(3), 0.30 * np.array([np.sin(np.radians(b)), 0, np.cos(np.radians(b))]))
    beyond, before = sc.Contours.halves(P, T, *mark(34))
    key = lambda t: {tuple(sorted(q)) for q in t.tolist()}
    touching = lambda t: {q for q in key(t) if len(set(q) & set(range(24, 48 * 25, 25))) == 0}      # triangles at the ring itself have points in the plane
    assert touching(beyond) == touching(T[fore]) and touching(before) == touching(T[~fore])
    square = T[(P[:, 2] > 0)[T].all(1)]                          # the plane square to the upper arm, as it was before
    X, up = bent_tube(80)[0], np.array([0, 0, 1.0])
    crook = -0.05 * np.tan(np.radians(40))
    for z, grazes in ((crook - 0.002, False), (crook + 0.002, True)):
        c = np.array([0, 0, z])
        L = sc.mo.enclosing_loop(sc.mo.section_loops(X, T, c, up), c, up)
        assert L is not None and sc.Contours.crosses(X, beyond, L, c, up) == grazes, z
        assert not sc.Contours.crosses(X, square, L, c, up), "the old plane does not notice that this cut runs over forearm skin"


def test_a_thinner_arm_loses_volume_and_gets_a_step(body):
    sk, P, T, make, base, _ = body
    k = ("shape.volume.upper_arm", "right")
    assert base[k]["value"] < 3 and base[k]["level"] == "ok"

    def thin(t, X, pose):
        if t < 2.9:
            return X
        u, r, d, n = arm_frame(sk, pose, X)
        return X - (0.15 * ((u > 0.4) & (u < 1.05) & (d < 0.075)))[:, None] * r
    q = rows(make, thin)
    assert q[k]["value"] == pytest.approx((1 - 0.85 ** 2) * 100, abs=3) and q[k]["level"] == "fail"
    g = ("shape.girth.upper", "right")
    assert abs(base[g]["value"]) < 3 and base[g]["level"] == "ok" and q[g]["value"] == pytest.approx(-15, abs=2) and q[g]["level"] == "fail"
    assert q["shape.volume.upper_arm", "left"]["value"] == pytest.approx(base["shape.volume.upper_arm", "left"]["value"], abs=0.2)

    def groove(t, X, pose):
        if t < 2.9:
            return X
        u, r, d, n = arm_frame(sk, pose, X)
        return X - (0.25 * np.exp(-0.5 * ((u - 0.8) / 0.05) ** 2) * (d < 0.075))[:, None] * r
    q = rows(make, groove)
    s = ("shape.step.arm", "right")
    assert base[s]["value"] < 2 and q[s]["value"] > 8 and q[s]["level"] == "fail"


def test_an_ironed_out_or_folded_arm_is_found(body):
    sk, P, T, make, base, _ = body

    def flat(t, X, pose):                                        # a dent along the outside of the upper arm
        if t < 2.9:
            return X
        u, r, d, n = arm_frame(sk, pose, X)
        w = np.cross(n, sk.forward)
        c = r @ (w / np.linalg.norm(w)) / np.maximum(d, 1e-9)
        return X - (0.35 * np.exp(-0.5 * ((1 - c) / 0.02) ** 2) * ((u > 0.35) & (u < 0.9) & (d < 0.075)))[:, None] * r
    k = ("shape.dent.upper", "right")
    q = rows(make, flat)
    assert base[k]["level"] == "ok" and q[k]["level"] == "fail" and q[k]["value"] > base[k]["value"] + 5


def test_the_point_of_the_elbow_follows_the_bone(body):
    sk, P, T, make, base, _ = body
    k = ("shape.elbow_point", "right")

    def sunk(t, X, pose):
        if t < 2.9:
            return X
        e = np.asarray(sk.landmark_world(pose, "EJC_R"))
        g, w = np.asarray(sk.landmark_world(pose, "GH_R")), np.asarray(sk.landmark_world(pose, "WJC_R"))
        out = X - e
        d = np.linalg.norm(out, axis=1)
        return X + (0.8 * np.exp(-0.5 * (d / 0.05) ** 4))[:, None] * out
    q = rows(make, sunk)
    assert q[k]["value"] > base[k]["value"] + 15 and q[k]["level"] == "fail"


def test_relief_that_is_ironed_out_is_found():
    """Two sheets with the same bumps: one keeps them while it bends, the other is flat."""
    from types import SimpleNamespace
    n = 60
    g = np.stack(np.meshgrid(np.arange(n), np.arange(n), indexing="ij"), -1).reshape(-1, 2) * 0.004
    bump = 0.002 * np.sin(g[:, 0] / 0.012) * np.sin(g[:, 1] / 0.012)
    i = np.arange(n * n).reshape(n, n)
    T = np.vstack([np.column_stack([i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel()]), np.column_stack([i[:-1, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()])])
    inner = (g > 0.04).all(1) & (g < 0.196).all(1)
    R = SimpleNamespace(mask=lambda name, side=None: inner if side == "R" and name == "lat" else np.zeros(n * n, bool))
    P = np.column_stack([g, bump])
    r = sc.Relief(P, T, R, names=("lat",))
    a = g[:, 0] / 0.15
    bent = lambda h: np.column_stack([(0.15 + h) * np.sin(a), g[:, 1], (0.15 + h) * np.cos(a)])
    now, mm, same = r.kept(bent(bump))["lat", "R"]
    assert 0.85 < now < 1.2 and same > 0.85 and 0.5 < mm < 2
    assert r.kept(bent(0.3 * bump))["lat", "R"][0] < 0.45


def test_a_hole_in_the_arms_own_patch_does_not_leave_the_arm_unmeasured(body):
    """Skin in the armpit that is labelled as trunk is missing from the arm's patch; there the outline of the whole body is the outline of the arm."""
    C = sc.Contours(body[3]())
    k = ("R", "upper", 0.55)
    GH, EJ = (np.asarray(C.sk.landmark_world(C.pose0, q)) for q in ("GH_R", "EJC_R"))
    T = C.arm_tris["R"]
    n = (EJ - GH) / np.linalg.norm(EJ - GH)
    c = GH + 0.55 * (EJ - GH)
    d = C.P[T].mean(1) - c
    side = C.sk.anatomical_right - (C.sk.anatomical_right @ n) * n
    hole = (np.abs(d @ n) < 0.06) & (d @ side < -0.5 * np.linalg.norm(d, axis=1))
    assert hole.any() and not hole.all()
    C.arm_tris["R"] = T[~hole]
    assert sc.mo.enclosing_loop(sc.mo.section_loops(C.P, C.arm_tris["R"], c, n), c, n) is None, "the patch alone has no closed outline"
    again = C.sections(C.P, C.pose0, C.standing)
    assert again[k][5] == pytest.approx(C.standing[k][5], rel=1e-9) and again[k][0] == pytest.approx(C.standing[k][0], abs=1e-9)
    C.tris = C.arm_tris["R"]
    assert k not in C.sections(C.P, C.pose0, C.standing), "without any closed outline it is still said to be unmeasured"
