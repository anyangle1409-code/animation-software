"""Names of the body's areas: whatever hangs beside the trunk is still arm, and each part of the arm keeps its own name, however strong the arm is."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine.adapter import thorax_of  # noqa: E402
from hgpt_engine.regions import NAMES, RegionMap  # noqa: E402
from hgpt_engine.rotations import unit  # noqa: E402

ARM = {"upper_arm_front", "upper_arm_back", "elbow", "forearm", "side_shoulder", "front_shoulder", "back_shoulder", "armpit_outer_wall", "armpit_hollow", "front_fold", "back_fold"}


def tube(centres, radii, n=48):
    """Skin around a chain of points."""
    C, V = np.asarray(centres, float), []
    for i, c in enumerate(C):
        d = unit(C[min(i + 1, len(C) - 1)] - C[max(i - 1, 0)])
        a = unit(np.cross(d, [0, 1.0, 0]))
        b = np.cross(d, a)
        th = np.linspace(0, 2 * np.pi, n, endpoint=False)
        r = np.broadcast_to(radii[i], 2)
        V.append(c + r[0] * np.cos(th)[:, None] * a + r[1] * np.sin(th)[:, None] * b)
    T = [q for i in range(len(C) - 1) for j in range(n) for q in ([i * n + j, i * n + (j + 1) % n, (i + 1) * n + j], [i * n + (j + 1) % n, (i + 1) * n + (j + 1) % n, (i + 1) * n + j])]
    return np.vstack(V), np.array(T)


@pytest.fixture(scope="module")
def body():
    """Trunk and two arms: ``strong`` has elbows as thick as those on which the elbow was once taken for the lower back."""
    sk = synthetic.calibrated()
    rest, th = sk.fk({}), thorax_of(sk)
    W = lambda q: sk.landmark_world(rest, q)
    out = {}
    for kind, elbow in (("slim", .040), ("strong", .070)):
        V, T, part, where = [], [], [], []
        z = np.linspace(W("PX")[2] - .30, W("C7")[2] - .10, 40)
        parts = [("trunk", tube([[th.x0, float(np.mean(th.c)), q] for q in z], [(.150, .105)] * len(z)), np.zeros(40 * 48))]
        for s in "RL":
            g, e, w = W(f"GH_{s}"), W(f"EJC_{s}"), W(f"WJC_{s}")
            u = np.concatenate([np.linspace(.3, 1, 25), 1 + np.linspace(.03, .9, 25)])
            C = [g + q * (e - g) if q <= 1 else e + (q - 1) * (w - e) for q in u]
            r = np.interp(u, (.3, .85, 1.0, 1.15, 1.9), (.055, elbow, elbow, elbow, .030))
            parts.append((s, tube(C, r), np.repeat(u, 48)))
        n = 0
        for name, (v, t), u in parts:
            V.append(v); T.append(t + n); part += [name] * len(v); where.append(u)
            n += len(v)
        V, T = np.vstack(V), np.vstack(T)
        R = RegionMap(sk, th, V, T)
        out[kind] = np.array(R.keys)[R.label], R.side, np.array(part), np.concatenate(where), sk, V
    return out


@pytest.mark.parametrize("kind", ["slim", "strong"])
def test_the_arm_is_never_taken_for_the_trunk(body, kind):
    lab, side, part, u, _, _ = body[kind]
    for s in "RL":
        arm = part == s
        assert set(lab[arm]) <= ARM, set(lab[arm]) - ARM
        assert (side[arm] == s).all()


@pytest.mark.parametrize("kind", ["slim", "strong"])
def test_elbow_and_forearm_lie_where_they_should(body, kind):
    lab, _, part, u, _, _ = body[kind]
    arm = part != "trunk"
    assert (lab[arm & (u > .95) & (u < 1.10)] == "elbow").all()
    assert (lab[arm & (u > 1.30)] == "forearm").all()
    assert not np.isin(lab[arm & (u < .70)], ["elbow", "forearm"]).any()


def test_the_trunk_is_never_taken_for_the_arm(body):
    lab, _, part, _, _, V = body["strong"]
    low = (part == "trunk") & (V[:, 2] < V[part == "trunk", 2].min() + .10)
    assert set(lab[low]) <= {"belly", "lower_back", "legs", "lat"}
    assert not np.isin(lab[part == "trunk"], ["elbow", "forearm", "hand", "upper_arm_front", "upper_arm_back"]).any()


def test_every_name_can_be_shown_to_a_reader():
    assert all(isinstance(v, str) and v and v[0].islower() for v in NAMES.values())
