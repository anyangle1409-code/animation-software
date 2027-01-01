"""Skin that is pushed up under the chin is found although the head stands still; a head that nods is no fault (needs scipy)."""
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import tissue  # noqa: E402
from hgpt_engine.face_checks import check_face, find_face  # noqa: E402
from hgpt_engine.rotations import axis_angle  # noqa: E402


@pytest.fixture(scope="module")
def head():
    """A neck with a head on it whose profile has nose, chin and throat; (skeleton, points, height of the throat pit)."""
    sk = synthetic.calibrated()
    IJ = np.asarray(sk.landmark_world(sk.fk({}), "IJ"))
    f, side = np.asarray(sk.forward, float), np.cross([0, 0, 1.0], np.asarray(sk.forward, float))
    pts = []
    for h in np.arange(0.0, 0.32, 0.004):                        # above the throat pit: neck up to 0.10, chin from there, nose at 0.19
        front = 0.055 if h < 0.10 else 0.10 + 0.02 * np.exp(-((h - 0.19) / 0.012) ** 2) * 1.0
        for a in np.arange(0, 2 * np.pi, 0.06):
            x = np.cos(a)
            pts.append(IJ + [0, 0, h] + f * (x * (front if x > 0 else 0.07) - 0.06) + side * 0.06 * np.sin(a))
    return sk, np.array(pts), IJ


def stage(head, change=lambda f, X: X, turn=0.0):
    sk, P, IJ = head
    rest = np.eye(4)
    rest[:3, 3] = IJ + [0, 0.05, 0.1]

    def pose(f):
        M = rest.copy()
        M[:3, :3] = axis_angle([1, 0, 0], turn * f)
        return {"head": M}

    def positions(f):
        M = pose(f)["head"] @ np.linalg.inv(rest)
        return change(f, P) @ M[:3, :3].T + M[:3, 3]
    return SimpleNamespace(sk=sk, n=6, rest=lambda: P, pose=pose, positions=positions, pkg=SimpleNamespace(bones={"head": SimpleNamespace(rest=rest)}))


def test_the_chin_is_found_on_the_profile(head):
    I, chin, _ = find_face(head[1], head[0])
    assert abs(chin - head[2][2] - 0.10) < 0.011
    assert head[1][I][:, 2].min() > head[2][2] + 0.10 - 0.035


def test_a_nodding_head_is_no_fault_and_a_pushed_chin_is(head):
    r = check_face(stage(head, turn=5.0))[0].rows[0]
    assert r["level"] == "ok" and r["value"] < 1e-6
    under = np.exp(-((head[1][:, 2] - head[2][2] - 0.10) / 0.02) ** 2)
    r = check_face(stage(head, lambda f, X: X + (0.004 * f * under)[:, None] * [0, 0, 1.0] if f == 4 else X, turn=5.0))[0].rows[0]
    assert r["level"] == "fail" and r["frame"] == 4 and 12 < r["value"] <= 16


def test_the_throat_is_handed_over_lower_and_the_shoulder_is_not():
    z = np.linspace(1.0, 1.8, 161)
    line = lambda x, y: np.column_stack([np.full(161, x), np.full(161, y), z])
    P = np.vstack([line(0.005, -.05), line(0.16, -.05), line(0.005, .08)])
    T = np.array([[i, i + 1, i + 161] for i in range(160)] + [[i + 161, i + 162, i + 322] for i in range(160)])

    def weight(**o):
        lat = SimpleNamespace(h=0.011, centre=None, embed=lambda Q, c: None, blend=None)
        lat.locate = lambda Q, n: (setattr(lat, "centre", Q), np.arange(len(Q)))[1]
        me = SimpleNamespace(opt={**tissue.DEFAULTS, "neighbours_vote": False, **o}, lattice=lat, thorax=SimpleNamespace(x0=0.0), lat=np.array([1.0, 0, 0]), z_range=(1.05, 1.70),
                             L={"GH": np.array([.18, 0, 1.45]), "EJC": np.array([.25, 0, 1.2]), "WJC": np.array([.3, 0, .95]), "C7": np.array([0, .05, 1.52]), "IJ": np.array([0, -.03, 1.45])})
        out = np.zeros(len(P))
        q = tissue.ShoulderTissue.own(me, P, T)
        out[q.idx] = q.w
        return out.reshape(3, 161)
    plain, low = weight(), weight(throat_lower_m=0.045)
    top = lambda w: z[w > 0.5].max()
    assert abs(top(plain[0]) - top(low[0]) - 0.045) < 0.006, "over the throat"
    assert np.allclose(plain[1], low[1]) and np.allclose(plain[2], low[2]), "neither on the shoulder nor at the nape"


def test_a_border_can_only_shrink():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    from hand_over import shrink
    w = shrink(np.array([2, 5, 7]), np.array([1.0, 0.4, 0.8]), np.array([1, 2, 5]), np.array([1.0, 0.3, 0.9]))
    assert np.allclose(w, [0.3, 0.4, 0.0])


def test_the_skull_hangs_on_the_head_alone_and_the_neck_shares(head):
    from hgpt_engine.neck import FADE, give, skull_share
    sk, P, IJ = head
    joint = IJ + [0, 0, 0.14] - 0.06 * np.asarray(sk.forward, float)
    s = skull_share(P, sk, joint)
    assert s[find_face(P, sk)[0]].min() == 1.0                            # face, jaw and the floor under the chin
    h = P[:, 2] - IJ[2]
    assert s[h > 0.16].min() == 1.0 and s[h < 0.10 - 0.02 - FADE - 0.01].max() == 0.0
    line = np.abs((P - IJ) @ np.cross([0, 0, 1.0], np.asarray(sk.forward, float))) < 1e-9          # the middle line of the front, from the throat pit upwards
    step = np.diff(s[line][np.argsort(h[line])])
    assert line.sum() == 80 and step.min() >= -1e-9 and step.max() < 1.6 * 0.004 / FADE          # rises evenly, no jump
    W = np.random.default_rng(1).random((len(P), 3))
    G = give(W, 2, s)
    assert np.abs(G.sum(1) - 1).max() < 1e-12 and np.abs(G[:, 2] - s).max() < 1e-12
    part = s < 0.999
    assert np.abs(G[part, 0] / G[part, 1] - W[part, 0] / W[part, 1]).max() < 1e-9                # the others keep their proportion
    with pytest.raises(ValueError):
        give(np.array([[0, 0, 1.0]]), 2, np.array([0.5]))
