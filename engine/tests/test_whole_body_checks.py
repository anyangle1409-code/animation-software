"""Strain that wanders into resting regions, sudden jumps, and copies that no longer stand like their source are found - and sound ones pass (needs scipy)."""
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import smooth_checks as sm, standing_checks as sd, transfer_checks as tc  # noqa: E402
from hgpt_engine.rotations import axis_angle, to_quat_wxyz  # noqa: E402
from hgpt_engine.stage import Stage  # noqa: E402
from test_shape_checks import Shaped, raised  # noqa: E402

rows = lambda cl: {(r["id"], r["side"]): r for r in cl.rows}
by_id = lambda cl: {r["id"]: r for r in cl.rows}


@pytest.fixture(scope="module")
def body(tmp_path_factory):
    d = tmp_path_factory.mktemp("whole")
    sk, P, T = synthetic.upper_body(d / "m")
    ease = lambda n: 0.5 - 0.5 * np.cos(np.pi * np.arange(n) / (n - 1))
    motion = {"fps": 20, "frames": [{"rot": raised(sk, 40 * a)} for a in ease(17)]}
    return sk, P, T, d / "m", lambda m=motion: Shaped(d / "m", m, {}, sk)


# ---------------------------------------------------------------------------------------------- strain in regions that rest
def test_resting_regions_are_judged_against_their_own_bones(body):
    sk, P, T, path, make = body
    st = make()
    belly = st.regions().mask("belly")
    q = by_id(tc.check_transfer(st, workers=1)[0])["transfer.moved.belly"]
    assert q["level"] == "warn" and 8 < q["value"] < 14, "the shoulder blade of this body also pulls at the flank, as on a real rig"
    rests = lambda t, X, pose: np.where(belly[:, None], P, X)
    st = make()
    st.change = rests
    q = by_id(tc.check_transfer(st, workers=1)[0])
    assert q["transfer.moved.belly"]["value"] < 1e-6 and q["transfer.moved.belly"]["level"] == "ok" and q["transfer.stretch.belly"]["value"] == pytest.approx(1, abs=1e-6)
    low = belly & (P[:, 2] < np.median(P[belly, 2]))
    st = make()
    st.change = lambda t, X, pose: rests(t, X, pose) + np.where(low & (t > 12), 1.0, 0)[:, None] * [0, -0.03, 0.02]
    q = by_id(tc.check_transfer(st, workers=1)[0])
    r = q["transfer.moved.belly"]
    assert r["level"] == "fail" and r["value"] == pytest.approx(np.hypot(30, 20), abs=1e-3) and r["frame"] > 12
    assert "belly" in r["region"] and q["transfer.stretch.belly"]["level"] == "fail", "the edge of the dragged patch is torn"
    assert low[np.linalg.norm(P - (np.asarray(r["highlight"]["points"][0]) - [0, -0.03, 0.02]), axis=1).argmin()]


def test_a_region_whose_own_bones_move_is_not_blamed(body):
    sk, P, T, path, make = body
    motion = {"fps": 20, "frames": [{"rot": {"spine_03": to_quat_wxyz(axis_angle([1, 0, 0], a))}} for a in np.linspace(0, 25, 6)]}
    cl, se = tc.check_transfer(make(motion), workers=1)
    q = by_id(cl)
    assert q["transfer.moved.belly"]["level"] == "ok"
    assert max(v for v in se["belly"]["moved"] if v is not None) < 5 and se["belly"]["moved"].count(None) >= 7, "bent trunk: only the still moments are judged"
    assert "of 11 moments" in " ".join(q["transfer.moved.belly"]["coverage"]["includes"])


def test_the_forearm_may_turn_but_not_stretch(body):
    sk, P, T, path, make = body
    q = rows(tc.check_transfer(make(), workers=1)[0])
    base = next(r for (i, s), r in q.items() if i == "transfer.stretch.forearm")
    assert base["level"] == "ok"
    st = make()

    def longer(t, X, pose):                                      # the lower half of the right forearm is pulled 60 % longer
        if t < 12:
            return X
        e, w = (np.asarray(sk.landmark_world(pose, n)) for n in ("EJC_R", "WJC_R"))
        n = (w - e) / np.linalg.norm(w - e)
        u, d = (X - e) @ n, np.linalg.norm(X - e - ((X - e) @ n)[:, None] * n, axis=1)
        far = (d < 0.07) & (u > 0.10)
        return X + np.where(far, 0.8 * (u - 0.10), 0)[:, None] * n
    st.change = longer
    r = next(r for (i, s), r in rows(tc.check_transfer(st, workers=1)[0]).items() if i == "transfer.stretch.forearm")
    assert r["level"] == "fail" and 1.6 < r["value"] < 1.85 and r["side"] == "right"


def test_skin_folded_by_the_closed_elbow_is_not_strain_from_the_shoulder(body):
    """A right-angled elbow squeezes the skin of its crook against the upper arm. The same squeeze further down the forearm would have come from elsewhere."""
    sk, P, T, path, make = body
    n = 13
    frames = []
    for a in np.linspace(0, 1, n):
        rot = dict(raised(sk, 0.0))
        for s in "RL":
            b = sk.side_bone("forearm", s)
            R, h = sk.bones[b].rest[:3, :3], np.asarray(sk.landmark_world(sk.fk({}), f"EL_{s}")) - sk.landmark_world(sk.fk({}), f"EM_{s}")
            k = -1 if s == "L" else 1
            rot[b] = to_quat_wxyz(R.T @ axis_angle(h / np.linalg.norm(h), k * 90 * a) @ R)
        frames.append({"rot": rot})
    st = make({"fps": 20, "frames": frames})
    check = tc.Transfer(st) if hasattr(tc, "Transfer") else None
    bent, straight = st.pose(n - 1), st.pose(0)
    for s in "RL":
        assert check.folded(straight, s) < 0.03 and 0.03 < check.crook[s] < 0.08
        assert check.folded(bent, s) == pytest.approx(check.crook[s] / np.tan(np.radians(45)), rel=0.25), "right angle: as far as the crook is deep"

    def pushed(at):
        def change(t, X, pose):
            if t < n - 1.5:
                return X
            e, w = (np.asarray(sk.landmark_world(pose, q)) for q in ("EJC_R", "WJC_R"))
            d = (w - e) / np.linalg.norm(w - e)
            u = (X - e) @ d
            r = np.linalg.norm(X - e - u[:, None] * d, axis=1)
            return X - (0.55 * (np.clip(u, at, at + 0.03) - at) * (r < 0.07))[:, None] * d
        return change
    out = {}
    for name, at in (("crook", 0.012), ("forearm", 0.13)):
        q = make({"fps": 20, "frames": frames})
        q.change = pushed(at)
        out[name] = next(r for (i, s), r in rows(tc.check_transfer(q, workers=1)[0]).items() if i == "transfer.squeeze.forearm")
    assert out["crook"]["level"] == "ok" and out["forearm"]["level"] == "fail"


# ---------------------------------------------------------------------------------------------- jumps
def test_an_even_movement_is_smooth_and_a_jump_is_found(body):
    sk, P, T, path, make = body
    q = by_id(sm.check_smooth(make())[0])
    assert all(r["level"] == "ok" for r in q.values()), [(k, r["value"]) for k, r in q.items()]
    st = make()
    spot = np.linalg.norm(P - P[np.argmin(np.linalg.norm(P - [0, -0.11, 1.33], axis=1))], axis=1) < 0.035
    assert spot.sum() > 12
    st.change = lambda t, X, pose: X + np.where(spot, 0.004, 0)[:, None] * [0, -1.0, 0] if t == 9 else X
    q = by_id(sm.check_smooth(st)[0])
    r = q["smooth.skin.shoulder"]
    assert r["level"] == "fail" and r["value"] == pytest.approx(8, abs=0.6) and r["frame"] == 9
    assert q["smooth.normal.shoulder"]["level"] == "fail", "the shading of the rim of the patch snaps as well"
    assert np.linalg.norm(np.asarray(r["highlight"]["points"][0]) - [0, -0.115, 1.33]) < 0.05


def test_one_loose_point_is_no_visible_jump_and_more_frames_per_second_are_judged_alike(body):
    sk, P, T, path, make = body
    st = make()
    i = int(np.argmin(np.linalg.norm(P - [0, -0.11, 1.33], axis=1)))
    st.change = lambda t, X, pose: X + np.where(np.arange(len(X)) == i, 0.004, 0)[:, None] * [0, -1.0, 0] if t == 9 else X
    assert by_id(sm.check_smooth(st)[0])["smooth.skin.shoulder"]["level"] == "ok"
    ease = lambda n: 0.5 - 0.5 * np.cos(np.pi * np.arange(n) / (n - 1))
    a, b = (max(sm.check_smooth(make({"fps": f, "frames": [{"rot": raised(sk, 40 * x)} for x in ease(n)]}))[1]["skin.shoulder"][1:-1]) for f, n in ((20, 17), (40, 33)))
    assert b == pytest.approx(a, rel=0.15)


def two_repetitions(sk, n=32):
    """Up and down twice; the last frame leads evenly back to the first."""
    return {"fps": 20, "frames": [{"rot": raised(sk, 20 - 20 * np.cos(2 * np.pi * f / n))} for f in range(2 * n)]}


def test_repetitions_are_found_from_the_bones(body):
    sk, P, T, path, make = body
    assert sm.restarts(make(two_repetitions(sk))) == (32, [0, 32], True)
    assert sm.restarts(make()) == (17, [0], False), "a movement in one direction neither repeats nor closes"
    still = make({"fps": 20, "frames": [{"rot": raised(sk, 20)}] * 6})
    assert sm.restarts(still) == (6, [0], True)


def test_a_snap_where_the_repetition_begins_again_is_found_even_when_it_is_small(body):
    sk, P, T, path, make = body
    even = by_id(sm.check_smooth(make(two_repetitions(sk)))[0])
    own = [k for k in even if k.startswith("smooth.restart.")]
    assert "smooth.restart.shoulder" in own and all(even[k]["level"] == "ok" for k in own), [(k, even[k]["value"]) for k in own]
    i = int(np.argmin(np.linalg.norm(P - [0, -0.11, 1.33], axis=1)))
    st = make(two_repetitions(sk))
    st.change = lambda t, X, pose: X + np.where(np.arange(len(X)) == i, 0.004, 0)[:, None] * [0, -1.0, 0] if t % 32 == 31 else X
    q = by_id(sm.check_smooth(st)[0])
    r = q["smooth.restart.shoulder"]
    assert q["smooth.skin.shoulder"]["level"] == "ok", "the general check overlooks a single point on purpose"
    assert r["level"] == "fail" and r["value"] == pytest.approx(8, abs=0.8) and r["frame"] in (31, 63)
    assert np.linalg.norm(np.asarray(r["highlight"]["points"][0]) - P[i]) < 0.05
    st = make(two_repetitions(sk))
    st.change = lambda t, X, pose: X + np.where(np.arange(len(X)) == i, 0.004, 0)[:, None] * [0, -1.0, 0] if t == 5 else X
    assert by_id(sm.check_smooth(st)[0])["smooth.restart.shoulder"]["level"] == "ok", "a loose point elsewhere is not a matter of the restart"
    assert not [k for k in by_id(sm.check_smooth(make())[0]) if k.startswith("smooth.restart.")], "nothing to check when the movement runs in one direction"


# ---------------------------------------------------------------------------------------------- the standing copy
def copy(src, dst, change=None, meta=None, extra=None):
    """A package with moved points, further meta data or additional points (one per listed triangle, which it splits)."""
    shutil.copytree(src, dst)
    z = dict(np.load(dst / "package.npz"))
    m = json.loads((dst / "package.json").read_text())
    if change is not None:
        z["m0_co"] = change(z["m0_co"])
    if extra is not None:
        T = z["m0_loop_v"].reshape(-1, 3)
        co, n, S = z["m0_co"], len(z["m0_co"]), T[extra[0]]
        new = co[S].mean(1) + extra[1]
        k = n + np.arange(len(S))
        T = np.vstack([np.delete(T, extra[0], 0), np.column_stack([S[:, 0], S[:, 1], k]), np.column_stack([S[:, 1], S[:, 2], k]), np.column_stack([S[:, 2], S[:, 0], k])])
        g = [z["m0_w_group"][z["m0_w_start"][a]:z["m0_w_start"][a + 1]] for a in S[:, 0]]
        w = [z["m0_w_val"][z["m0_w_start"][a]:z["m0_w_start"][a + 1]] for a in S[:, 0]]
        z.update(m0_co=np.vstack([co, new]), m0_loop_v=T.ravel(), m0_poly_start=np.arange(len(T)) * 3, m0_poly_total=np.full(len(T), 3), m0_poly_smooth=np.zeros(len(T), bool), m0_poly_mat=np.zeros(len(T), int),
                 m0_w_start=np.concatenate([z["m0_w_start"], z["m0_w_start"][-1] + np.cumsum([len(q) for q in g])]), m0_w_group=np.concatenate([z["m0_w_group"], *g]), m0_w_val=np.concatenate([z["m0_w_val"], *w]))
        m["meshes"][0].update(vertices=len(z["m0_co"]), polygons=len(T))
    np.savez(dst / "package.npz", **z)
    m.update(meta or {})
    (dst / "package.json").write_text(json.dumps(m))
    return dst


def standing(sk, path, source):
    return by_id(sd.check_standing(Stage(path, {"fps": 20, "frames": [{"rot": {}}]}, {}, sk), source)[0])


def test_a_faithful_copy_passes_and_a_changed_one_is_found(body, tmp_path):
    sk, P, T, src, make = body
    q = standing(sk, copy(src, tmp_path / "same", meta={"adapted": {"fold": {}}}), src)
    assert all(r["level"] == "ok" for r in q.values()) and q["standing.shape"]["value"] == 0, {k: r["level"] for k, r in q.items()}
    spot = np.linalg.norm(P - [0, -0.11, 1.33], axis=1) < 0.03
    q = standing(sk, copy(src, tmp_path / "bump", lambda co: co + np.where(spot, 0.002, 0)[:, None] * [0, -1, 0], {"adapted": {}}), src)
    assert q["standing.shape"]["level"] == "fail" and q["standing.shape"]["value"] == pytest.approx(2.0, abs=0.01) and f"{int(spot.sum())} points" in q["standing.shape"]["note"]
    fat = standing(sk, copy(src, tmp_path / "fat", lambda co: co * [1.01, 1.01, 1], {"adapted": {}}), src)
    assert fat["standing.volume"]["level"] == "fail" and fat["standing.volume"]["value"] == pytest.approx(2.0, abs=0.1)


def test_a_copy_without_its_source_is_not_a_pass(body, tmp_path):
    sk, P, T, src, make = body
    r = standing(sk, copy(src, tmp_path / "c", meta={"adapted": {"fold": {}}}), None)["standing.shape"]
    assert r["level"] == "warn" and "could not be compared" in r["problem"]
    assert standing(sk, src, None)["standing.shape"]["level"] == "ok", "a source needs no other one"


def test_an_authorised_change_of_a_hand_is_shown_and_never_passed(body, tmp_path):
    sk, P, T, src, make = body
    w = np.asarray(sk.landmark_world(sk.fk({}), "WJC_R"))
    near = np.linalg.norm(P - w, axis=1) < 0.03
    assert near.any()
    q = standing(sk, copy(src, tmp_path / "thumb", lambda co: co + np.where(near, 0.004, 0)[:, None] * [0, -1, 0], {"adapted": {}, "adapted_thumbs": {"what": "thumb rebuilt"}}), src)
    r = q["standing.declared.hand"]
    assert r["level"] == "warn" and "thumb rebuilt" in r["problem"] and "Only the owner" in r["problem"] and r["side"] == "right" and r["value"] == pytest.approx(4.0, abs=0.01)
    assert q["standing.shape"]["level"] == "ok" and "except the hands" in q["standing.shape"]["region"]
    far = np.linalg.norm(P - [0, -0.11, 1.33], axis=1) < 0.03
    q = standing(sk, copy(src, tmp_path / "both", lambda co: co + np.where(near | far, 0.004, 0)[:, None] * [0, -1, 0], {"adapted": {}, "adapted_thumbs": {"what": "thumb rebuilt"}}), src)
    assert q["standing.shape"]["level"] == "fail", "a change of the hands does not excuse the chest"


def test_new_points_must_lie_on_the_old_skin(body, tmp_path):
    sk, P, T, src, make = body
    chest = np.where(np.linalg.norm(P[T].mean(1) - [0, -0.11, 1.33], axis=1) < 0.03)[0]
    q = standing(sk, copy(src, tmp_path / "fine", meta={"adapted": {}}, extra=(chest, 0.0)), src)
    assert q["standing.new_points"]["level"] == "ok" and q["standing.new_points"]["value"] < 1e-6 and q["standing.shape"]["value"] == 0
    q = standing(sk, copy(src, tmp_path / "raised", meta={"adapted": {}}, extra=(chest, np.array([0, -0.001, 0]))), src)
    assert q["standing.new_points"]["level"] == "fail" and 0.8 < q["standing.new_points"]["value"] < 1.05


def test_a_copy_that_cuts_through_itself_is_found(body, tmp_path):
    sk, P, T, src, make = body
    top = np.linalg.norm(P - P[np.argmin(np.linalg.norm(P - [0, -0.11, 1.33], axis=1))], axis=1) < 0.02
    q = standing(sk, copy(src, tmp_path / "in", lambda co: co + np.where(top, 0.30, 0)[:, None] * [0, 1, 0], {"adapted": {}}), src)
    assert q["standing.crossings"]["level"] == "fail" and q["standing.crossings"]["value"] > 0
