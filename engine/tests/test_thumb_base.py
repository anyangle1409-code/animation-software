"""A thumb whose skin joins the hand at a wrong place is joined where its first bone leaves the hand: nothing is copied, no point is added, the rest of the hand stays."""
import sys
import types
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hgpt_engine import meshops as mo  # noqa: E402
from hgpt_engine import thumb_base as tb  # noqa: E402
from hgpt_engine.repair import winding  # noqa: E402

KNUCKLE, JOINT, TIP = np.array([0.046, 0.062, -0.012]), np.array([0.066, 0.079, -0.017]), np.array([0.084, 0.093, -0.021])
BASE = np.array([0.012, 0.026, -0.005])
NAMES = [f"{d}_{j}" for d in ("thumb", "index", "middle", "ring", "pinky") for j in (1, 2, 3)]


def palm(n=(30, 16, 5)):
    """Closed box of four-sided faces with rounded corners (hand frame: x to the fingers, y to the thumb side, z to the back): (points, quads, {grid place: point})."""
    lo, hi = np.array([-0.055, -0.040, -0.012]), np.array([0.095, 0.040, 0.012])
    ids, P, Q = {}, [], []

    def pid(i, j, k):
        if (i, j, k) not in ids:
            ids[i, j, k] = len(P)
            u = lo + (hi - lo) * np.array([i, j, k]) / n
            q = np.clip(u, lo + 0.0105, hi - 0.0105)                             # every corner and edge gets a radius
            v = u - q
            r = np.linalg.norm(v)
            P.append(q + v / r * min(r, 0.0105) if r > 1e-9 else u)
        return ids[i, j, k]
    for a, (b, c) in enumerate(((1, 2), (2, 0), (0, 1))):
        for s in (0, n[a]):
            for i in range(n[b]):
                for j in range(n[c]):
                    k = []
                    for x, y in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)):
                        g = [0, 0, 0]
                        g[a], g[b], g[c] = s, x, y
                        k.append(pid(*g))
                    Q.append(k if s else k[::-1])
    return np.array(P), np.array(Q), ids


def hand_with_a_misplaced_thumb():
    """The thumb's skin runs over the edge of the hand and joins it on the back near the wrist."""
    P, Q, ids = palm()
    i0, j0, top = 10, 9, 5
    block = {ids[i, j, top] for i in range(i0, i0 + 5) for j in range(j0, j0 + 5)}
    gone = np.array([set(q) <= block for q in Q.tolist()])
    border = [ids[p] for p in [(i0 + a, j0, top) for a in range(4)] + [(i0 + 4, j0 + a, top) for a in range(4)] +
              [(i0 + 4 - a, j0 + 4, top) for a in range(4)] + [(i0, j0 + 4 - a, top) for a in range(4)]]
    inner = [ids[i0 + a, j0 + b, top] for b in (1, 2, 3) for a in (1, 2, 3)]       # the nine points inside the block become the thumb's end
    way = [P[border].mean(0), [0.008, 0.016, 0.034], [0.020, 0.044, 0.040], KNUCKLE + [-0.008, -0.004, 0.009], KNUCKLE, 0.5 * (KNUCKLE + JOINT), JOINT, 0.5 * (JOINT + TIP), TIP - 0.004 * (TIP - JOINT) / 0.03]
    way = np.array([w for w in way], float)
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(way, axis=0), axis=1))])
    line = np.column_stack([np.interp(np.linspace(0, s[-1], 60), s, way[:, k]) for k in range(3)])
    for _ in range(40):
        line[1:-1] = 0.25 * line[:-2] + 0.5 * line[1:-1] + 0.25 * line[2:]
    X, quads, rows = [*P], Q[~gone].tolist(), [border]
    u = None
    for m in np.linspace(5, 59, 17).astype(int):
        d = line[min(m + 1, 59)] - line[m - 1]
        d /= np.linalg.norm(d)
        if u is None:
            u = P[border[0]] - P[border].mean(0)
        u = u - (u @ d) * d
        u /= np.linalg.norm(u)
        v, r = np.cross(d, u), 0.0095 if m < 59 else 0.0075
        a = np.arange(16) / 16 * 2 * np.pi
        rows.append(list(range(len(X), len(X) + 16)))
        X += list(line[m] + r * (np.cos(a)[:, None] * u + np.sin(a)[:, None] * v))
    for a, b in zip(rows[:-1], rows[1:]):
        quads += [[a[i], a[(i + 1) % 16], b[(i + 1) % 16], b[i]] for i in range(16)]
    e, c = rows[-1], np.mean([X[i] for i in rows[-1]], axis=0)
    d = line[59] - line[57]
    d /= np.linalg.norm(d)
    for k, i in enumerate(inner):
        b, a = divmod(k, 3)
        w = 0.0032 * ((a - 1) * _unit(X[e[4]] - X[e[0]]) + (b - 1) * _unit(X[e[8]] - X[e[4]]))
        X[i] = c + w + d * 0.005
    grid = {}
    for a in range(5):
        grid[a, 0], grid[4, a], grid[4 - a, 4], grid[0, 4 - a] = e[a], e[(4 + a) % 16], e[(8 + a) % 16], e[(12 + a) % 16]
    for k, i in enumerate(inner):
        b, a = divmod(k, 3)
        grid[a + 1, b + 1] = i
    quads += [[grid[a, b], grid[a + 1, b], grid[a + 1, b + 1], grid[a, b + 1]] for a in range(4) for b in range(4)]
    return np.array(X), np.array(quads), len(P)


def _unit(v):
    return v / np.linalg.norm(v)


def model(X, quads):
    """What the repair needs to know about a hand."""
    head = {"thumb_1": BASE, "thumb_2": KNUCKLE, "thumb_3": JOINT, "thumb_tip": TIP, "index_1": np.array([0.090, 0.028, 0.0])}
    dirs = {"thumb_1": _unit(KNUCKLE - BASE), "thumb_2": _unit(JOINT - KNUCKLE), "thumb_3": _unit(TIP - JOINT)}
    axis = {k: _unit(np.cross(d, [0.3, -0.6, -0.7])) for k, d in dirs.items()}
    dom = np.zeros(len(X), int)
    for name, a, b in (("thumb_2", KNUCKLE, JOINT), ("thumb_3", JOINT, TIP)):
        d = _unit(b - a)
        s, r = (X - a) @ d, np.linalg.norm(np.cross(X - a, d), axis=1)
        dom[(r < 0.014) & (s > (0.004 if name == "thumb_2" else 0)) & (s < np.linalg.norm(b - a) + (0.02 if name == "thumb_3" else 0))] = NAMES.index(name) + 1
    return types.SimpleNamespace(P=X, index=np.arange(len(X)), dom=dom, names=NAMES, head=head, dir=dirs, axis=axis, pal={k: np.cross(axis[k], d) for k, d in dirs.items()},
                                 tris=tb.triangles(quads), H=np.eye(3), M=np.eye(3))


@pytest.fixture(scope="module")
def repaired():
    X, quads, n = hand_with_a_misplaced_thumb()
    before = X.copy(), quads.copy()
    out = tb.rebuild(model(X, quads), X, quads, {"roll": False})
    assert np.array_equal(X, before[0]) and np.array_equal(quads, before[1])      # the source is only read
    return X, quads, out


def shared_edges(quads):
    use = {}
    for q in quads.tolist():
        for a, b in zip(q, q[1:] + q[:1]):
            use.setdefault((min(a, b), max(a, b)), []).append(a < b)
    return use


def test_the_test_hand_is_closed_and_its_thumb_joins_at_the_wrong_place():
    X, quads, _ = hand_with_a_misplaced_thumb()
    assert all(sorted(v) == [False, True] for v in shared_edges(quads).values())
    assert mo.signed_volume(X, tb.triangles(quads)) > 0 and len(mo.intersecting_triangles(X, tb.triangles(quads))[0]) == 0


def test_a_misplaced_thumb_is_joined_where_its_first_bone_leaves_the_hand(repaired):
    X, quads, (Y, new, free, (share, balls), rec) = repaired
    assert rec["rejoined"] and rec["joined_away_from_the_first_bone_mm"] > 15 and rec["moved_joint_mm"] > 10, rec
    assert Y.shape == X.shape and new.shape == quads.shape and (new != quads).any(1).sum() < 60        # no point and no face added or lost
    assert all(sorted(v) == [False, True] for v in shared_edges(new).values())                        # closed, every face looks outwards
    assert len(np.unique(new)) == len(np.unique(quads))
    T = tb.triangles(new)
    assert len(mo.intersecting_triangles(Y, T)[0]) == 0 and mo.signed_volume(Y, T) > 0
    h = model(X, quads)
    start = int(np.where(h.dom == NAMES.index("thumb_2") + 1)[0][0])
    R = tb.rings(Y, new, start, -h.dir["thumb_2"])
    c, u = Y[R[-1]].mean(0), KNUCKLE - BASE
    t = np.clip((c - BASE) @ u / (u @ u), 0, 1)
    assert np.linalg.norm(c - BASE - t * u) < 0.014, "the thumb still joins the hand away from its bone"


def test_everything_outside_the_thumbs_base_stays_where_it_was(repaired):
    X, quads, (Y, new, free, _, rec) = repaired
    assert np.array_equal(X[~free], Y[~free]) and 0 < free.sum() < 0.45 * len(X)
    end = (X - KNUCKLE) @ _unit(TIP - KNUCKLE) > 0.010
    assert np.abs(X[end & (X[:, 1] > 0.05)] - Y[end & (X[:, 1] > 0.05)]).max() == 0                   # the free end of the thumb
    assert np.abs(X[X[:, 1] < -0.012] - Y[X[:, 1] < -0.012]).max() == 0 and np.abs(X[X[:, 0] < -0.035] - Y[X[:, 0] < -0.035]).max() == 0       # the other half of the palm, the forearm


def test_skin_covers_the_bone_and_the_ball_of_the_thumb(repaired):
    X, quads, (Y, new, free, (share, balls), rec) = repaired
    assert rec["skin"]["still_uncovered_mm"] < 0.3, rec
    inside = lambda P, q, x: winding(P, tb.triangles(q), x)
    bone = BASE + np.linspace(0.2, 0.95, 12)[:, None] * (KNUCKLE - BASE)
    assert (inside(Y, new, bone) > 0.99).all(), "the first bone lies outside the skin"
    assert (inside(X, quads, bone) < 0.5).sum() >= 4, "the test hand had no fault to repair"
    s = share[free]
    assert 0 <= s.min() and s.max() <= 1 and (share[~free] == 0).all()
    far, near = Y[free][s > 0.6], Y[free][s == 0]
    assert np.linalg.norm(far - KNUCKLE, axis=1).mean() < np.linalg.norm(near - KNUCKLE, axis=1).mean()


def test_a_thumb_whose_pad_faces_the_wrong_way_is_turned_about_its_middle_line():
    """An oval thumb, straight at rest, whose flat side faces the back of the hand: afterwards it faces between the palm and the fingers; its middle line stays."""
    X, quads, _ = hand_with_a_misplaced_thumb()
    h = model(X, quads)
    own = np.where(np.isin(h.dom, [NAMES.index("thumb_2") + 1, NAMES.index("thumb_3") + 1]))[0]
    ax = _unit(TIP - KNUCKLE)
    for deg in (0.0, 140.0):                                                    # where the pad looks before, from the palm side towards the fingers
        up = _unit(np.array([0, 0, -1.0]) + ax[2] * ax)
        side = np.cross(ax, up)
        side *= -np.sign(side[1])
        pad = np.cos(np.radians(deg)) * up + np.sin(np.radians(deg)) * side
        h.pal["thumb_3"], h.axis["thumb_3"], h.dir["thumb_1"], h.dir["thumb_3"] = pad, np.cross(ax, pad), ax, ax
        d = (X[own] - KNUCKLE) - np.outer((X[own] - KNUCKLE) @ ax, ax)
        Z = X.copy()
        Z[own] -= 0.25 * np.outer(d @ pad, pad)                                  # pressed flat between nail and pad
        h.P = Z
        Y, turned, want, have = tb.roll(h, Z, own)
        assert have == pytest.approx(deg, abs=0.5) and want == tb.DEFAULTS["roll_rest"]
        assert abs(turned - ((want - have + 90) % 180 - 90)) < 0.5
        assert np.abs(np.delete(Y, own, 0) - np.delete(Z, own, 0)).max() == 0
        rest = Z[own].mean(0) - Y[own].mean(0)
        assert np.linalg.norm(rest) < 0.0015
        q = (Y[own] - Y[own].mean(0)) - np.outer((Y[own] - Y[own].mean(0)) @ ax, ax)
        thin = np.linalg.eigh(np.cov(q.T))[1][:, 1]                              # smallest spread across the thumb
        goal = np.cos(np.radians(want)) * up + np.sin(np.radians(want)) * side
        assert abs(thin @ goal) > 0.9, (deg, turned)


def test_a_sound_thumb_is_left_attached_where_it_is():
    """Good case: the tube already leaves the hand along the first bone; only skin near the new volumes takes part and nothing is rejoined."""
    X, quads, _ = hand_with_a_misplaced_thumb()
    Y, new, free, _, rec = tb.rebuild(model(X, quads), X, quads, {"roll": False})
    h = model(Y, new)
    Z, again, free2, _, rec2 = tb.rebuild(h, Y, new, {"roll": False})
    assert not rec2["rejoined"] and np.array_equal(again, new), rec2
    assert np.linalg.norm(Z - Y, axis=1).max() < 0.006 and len(mo.intersecting_triangles(Z, tb.triangles(again))[0]) == 0
