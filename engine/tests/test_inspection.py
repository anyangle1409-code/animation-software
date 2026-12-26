"""What the viewer is given to show: every mark sits on its bone, every finding opens a view in which it can be seen, and contact points are the real ones."""
import base64
import sys
import types
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from test_equipment import REAL, sink, stage  # noqa: E402

from hgpt_engine import inspection as ins  # noqa: E402
from hgpt_engine.adapter import thorax_of  # noqa: E402
from hgpt_engine.gltf import C  # noqa: E402
from hgpt_engine.muscle_layer import MuscleLayer, load_spec  # noqa: E402
from hgpt_engine.regions import NAMES  # noqa: E402
from hgpt_engine.rotations import axis_angle  # noqa: E402
from hgpt_engine.solids import DumbbellSolid  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def body():
    sk = synthetic.calibrated()
    turn = {sk.side_bone(b, s): axis_angle(a, d) for b, a, d in (("clavicle", (0, 0, 1), 12), ("scapula", (0, 1, 0), 25), ("upperarm", (1, 0, 0), 60), ("forearm", (1, 0, 0), 40)) for s in "RL"}
    return sk, thorax_of(sk), sk.fk(turn)


def placed(P, m):
    return P[m["bone"]][:3, :3] @ np.array(m["at"]) + P[m["bone"]][:3, 3]


def test_every_mark_moves_with_its_bone(body):
    sk, _, P = body
    out = ins.skeleton(sk)
    assert {m["side"] for m in out["landmarks"]} == {"", "right", "left"} and len(out["landmarks"]) > 30
    for m in out["landmarks"]:
        assert np.linalg.norm(placed(P, m) - sk.landmark_world(P, m["id"])) < 1e-5, m["id"]
    right = {o["id"]: o for o in out["outlines"]}
    assert all(f"{k}_{s}" in right for k in ("blade", "collarbone", "upper_arm", "forearm") for s in "RL")
    line = [placed(P, q) for q in right["upper_arm_R"]["lines"][0]]
    assert np.linalg.norm(line[0] - sk.landmark_world(P, "GH_R")) < 1e-5 and np.linalg.norm(line[1] - sk.landmark_world(P, "EJC_R")) < 1e-5


def test_joint_axes_are_perpendicular_unit_directions_that_turn_with_the_bone(body):
    sk, _, P = body
    rest = sk.fk({})
    for a in ins.skeleton(sk)["axes"]:
        D = np.array(a["dirs"])
        assert np.abs(D @ D.T - np.eye(3)).max() < 1e-4, a["id"]
        o = lambda pose: pose[a["bone"]][:3, :3] @ D.T
        assert np.allclose(o(P), P[a["bone"]][:3, :3] @ rest[a["bone"]][:3, :3].T @ o(rest), atol=1e-6)


def test_rib_cage_rings_lie_on_the_rib_model(body):
    sk, th, _ = body
    R = ins.rib_cage(th)
    T = sk.fk({})[R["bone"]]
    X = np.array(R["rings"]).reshape(-1, 3) @ T[:3, :3].T + T[:3, 3]
    assert len(X) == 11 * 40 and np.abs(np.asarray(th.gap_rest(X)[0])).max() < 5e-4                              # half a millimetre: written with four digits


def test_muscle_lines_are_the_solvers_own_and_are_labelled_as_geometry(body):
    sk, th, P = body
    spec = load_spec()
    spec = {**spec, "muscles": [m for m in spec["muscles"] if m["name"] in ("latissimus_dorsi", "deltoid_middle", "biceps")]}
    for m in spec["muscles"]:
        m["neighbours"] = [n for n in m["neighbours"] if n in ("latissimus_dorsi", "deltoid_middle", "biceps")]
    out = ins.muscles(sk, th, [sk.fk({}), P], spec=spec)
    X = np.frombuffer(base64.b64decode(out["data"]), np.int16).reshape(2, out["count"], 3) * out["unit"]
    assert np.allclose(out["relative_length"][0], 1.0, atol=2e-3) and "not how hard" in out["note"]
    at = 0
    for i, it in enumerate(out["items"]):
        n = it["fibres"] * it["points"]
        name, s = it["id"].rsplit("_", 1)
        true = MuscleLayer(sk, th, s, {**spec, "muscles": [m for m in spec["muscles"] if m["name"] == name]}).state(P)[name]
        assert np.abs(X[1, at] @ C - true["path"][0][0]).max() < 1e-4 and np.abs(X[1, at + it["points"] - 1] @ C - true["path"][0][-1]).max() < 1e-4, it["id"]
        assert out["relative_length"][1][i] == pytest.approx(float(np.mean(true["relative"])), abs=1e-3)
        at += n
    assert at == out["count"]


def test_the_muscle_under_the_skin_is_the_one_whose_fibres_run_there(body):
    """A skin laid 12 mm outside the biceps fibres reads biceps, one 90 mm away and one that faces the muscle from inside read nothing."""
    from types import SimpleNamespace as NS

    sk, th, _ = body
    spec = load_spec("v3")
    spec = {**spec, "muscles": [{**q, "neighbours": []} for q in spec["muscles"] if q["name"] == "biceps"]}
    m = MuscleLayer(sk, th, "R", spec)
    F = np.asarray(m.rest_paths["biceps"], float).mean(0)
    k = 2 * len(F) // 3                                                     # below the end of the shoulder muscle
    mid, along = F[k], F[k + 2] - F[k - 2]
    along = along / np.linalg.norm(along)
    out = sk.forward - (sk.forward @ along) * along
    out = out / np.linalg.norm(out)
    side = np.cross(along, out)
    A = np.asarray(m.rest_paths["biceps"], float)[:, k]
    mid = A[np.argmax(A @ out)]                                              # the fibre nearest to the skin in front
    g = np.linspace(-0.006, 0.006, 5)
    base = np.array([mid + a * along + b * side for a in g for b in g])
    quad = np.array([[i * 5 + j, i * 5 + j + 1, i * 5 + j + 6, i * 5 + j + 5] for i in range(4) for j in range(4)])
    T = np.vstack([quad[:, [0, 1, 2]], quad[:, [0, 2, 3]]])
    if np.cross(base[T[0, 1]] - base[T[0, 0]], base[T[0, 2]] - base[T[0, 0]]) @ out < 0:
        T = T[:, ::-1]
    P = np.vstack([base + 0.012 * out, base + 0.090 * out, base - 0.012 * out])
    tris = np.vstack([T, T + 25, T + 50])
    E = np.unique(np.sort(np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1), axis=0)
    r = ins.muscle_regions(NS(sk=sk, body=NS(name="skin", tris=tris, edges=E), rest=lambda: P), th, spec)
    L = np.frombuffer(base64.b64decode(r["label"]), np.uint8)
    assert [r["names"][i]["id"] for i in L[:25]] == ["biceps_R"] * 25 and not L[25:50].any()
    assert not any(r["names"][i]["id"] == "biceps_R" for i in L[50:]) and r["names"][0]["id"] == ""


def test_every_finding_opens_a_view_that_shows_the_place():
    app = (ROOT / "viewer/src/app.js").read_text()
    areas = set(__import__("re").findall(r"(\w+): \"", app[app.index("const AREAS = {"):app.index("};", app.index("const AREAS = {"))]))
    places = [*NAMES.values(), *(m["plain"] for m in load_spec()["muscles"])]
    for p in places:
        for side in ("right", "left", "both", ""):
            v = ins.view_for(p, side)
            assert v["area"] in areas, (p, v)
            assert v["angle"].startswith("back") == ("back" in p or "blade" in p), (p, v)
            assert not v["area"].endswith(("R", "L")) or v["area"][-1] == {"left": "L"}.get(side, "R")
    whole = {p for p in places if ins.view_for(p, "right")["area"] == "body"}
    assert whole == {NAMES[k] for k in ("belly", "lower_back", "legs", "other")}                                 # everything else gets a closer look


def wall(x, y, z, axis):
    """A square plate of 40 cm around (x, y, z) in file axes, facing along ``axis`` ("x" or "z")."""
    a, b = ((0, 1, 0), (0, 0, 1)) if axis == "x" else ((1, 0, 0), (0, 1, 0))
    c, a, b = np.array([x, y, z], float), 0.2 * np.array(a, float), 0.2 * np.array(b, float)
    return np.array([c - a - b, c + a - b, c + a + b, c - a + b]), np.array([[0, 1, 2], [0, 2, 3]])


def test_a_place_is_seen_only_from_the_side_where_nothing_stands_in_front():
    place = np.array([[0.0, 1.0, 0.0]])                                                     # the figure faces +Z; its right side is -X
    front, right = wall(0, 1, 0.3, "z"), wall(-0.3, 1, 0, "x")
    sees = lambda *parts: {a for a in ins.ANGLES if ins.Sight(parts).seen(place, a)[0]}
    assert sees(front) == set(ins.ANGLES) - {"front"} and sees(right) == set(ins.ANGLES) - {"sideR"}
    assert "front34R" not in sees(wall(-0.193, 1, 0.23, "z"), wall(-0.193, 1, 0.23, "x")) and "back34L" in sees(front, right)
    assert ins.Sight([wall(0, 1, 0.002, "z")]).seen(place, "front")[0]                      # two millimetres are the surface itself, not something in front of it


def test_the_viewers_own_angles_are_used():
    import re
    app = (ROOT / "viewer/src/app.js").read_text()
    row = app[app.index("const ANGLES = {"):app.index("};", app.index("const ANGLES = {"))]
    assert {k: (int(a), int(b)) for k, a, b in re.findall(r"(\w+): \[\"[^\"]*\", (-?\d+), (-?\d+)\]", row)} == ins.ANGLES


def test_a_finding_opens_on_an_angle_from_which_its_place_can_be_seen():
    skin = np.array([[0.0, 1.0, 0.0], [0.01, 1.0, 0.0], [0.0, 1.01, 0.0], [0.6, 1.0, 0.0]])
    row = {"id": "x", "title": "t", "level": "fail", "side": "right", "region": "armpit hollow", "frame": 3, "highlight": {"vertices": [0, 1, 2]}, "coverage": {"label": "", "complete": True}}
    angle = lambda row, *parts: ins.rows_for_viewer([row], scene=lambda f: (skin, ins.Sight(parts)))[0]["view"]["angle"]
    far = wall(0, 5, 0, "z")
    assert angle(row, far) == "front34R"                                                    # nothing in the way: the usual angle stays
    arm = wall(-0.193, 1, 0.23, "z")
    seen = angle(row, arm)
    assert seen != "front34R" and ins.Sight([arm]).seen(skin[:3], seen).all()               # an arm in front of it: another angle, and it does show the place
    single = {**row, "highlight": {"points": [ins.C.T @ skin[0]]}}
    assert angle(single, arm) == seen and np.allclose(np.sort(ins.marked_places(single, skin), axis=0), np.sort(skin[:3], axis=0))
    box = [wall(0, 1, z, "z") for z in (0.1, -0.1)] + [wall(x, 1, 0, "x") for x in (0.1, -0.1)]
    assert angle(row, *box) == "front34R"                                                   # hidden from everywhere: the usual angle
    assert angle({**row, "highlight": {}}, arm) == "front34R"


def test_rows_keep_their_coverage_and_turn_points_into_file_axes():
    row = {"id": "x", "title": "t", "level": "fail", "side": "left", "region": "back armpit fold", "frame": 7, "source": "internal", "highlight": {"points": [[1.0, 2.0, 3.0]], "vertices": np.array([4, 5])},
           "coverage": {"label": "SAMPLED", "complete": False, "subframes": 0, "dims": {}}}
    r = ins.rows_for_viewer([row])[0]
    assert r["points"] == [[1.0, 3.0, -2.0]] and r["vertices"] == [4, 5] and "source" not in r and "highlight" not in r
    assert r["coverage"] == {"label": "SAMPLED", "complete": False, "between": 0} and r["view"] == {"area": "armpitL", "angle": "back34L"}


def test_a_finding_on_both_sides_opens_where_it_is():
    row = lambda **h: {"id": "x", "title": "t", "level": "fail", "side": "both", "region": "forearm, hand and fingers", "frame": 0, "highlight": h, "coverage": {"label": "", "complete": True}}
    rest = np.array([[-0.4, 0, 1], [0.4, 0, 1], [0.5, 0, 1]])
    area = lambda **h: ins.rows_for_viewer([row(**h)], rest=rest)[0]["view"]["area"]
    assert area(points=[[0.36, 0, 1.5], [0.37, 0, 1.5], [-0.3, 0, 1.5]]) == "handL" and area(points=[[-0.3, 0, 1.5]]) == "handR"
    assert area(vertices=[1, 2]) == "handL" and area(vertices=[0]) == "handR" and area() == "handR"


def test_contact_points_are_measured_against_the_real_solid():
    st, m = stage(bad_frame=9, bad=sink)
    st.pkg.order = list(st.pkg.bone_index)
    case = types.SimpleNamespace(stage=st, motion=m, solids={s: DumbbellSolid(REAL) for s in "RL"})
    good, bad = ins.contacts(case, [0, 9])
    kinds = lambda row, side: {c["kind"]: c["count"] for c in row if c["side"] == side}
    assert set(kinds(good, "right")) == {"touching the handle"} and set(kinds(good, "left")) == {"touching the handle"}
    assert kinds(bad, "right")["too deep"] == 8 and "too deep" not in kinds(bad, "left")
    deep = next(c for c in bad if c["kind"] == "too deep")
    assert set(st.body.w_bone[deep["vertices"], 0]) == {st.pkg.bone_index["middle_02_l"]}


def test_every_report_reaches_the_viewer():
    """A part that verify.py or check_export.py can write must not be left out of the viewer's list of findings."""
    import ast
    tree = ast.parse((ROOT / "tools" / "verify.py").read_text())
    written = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id == "PARTS")
    assert set(written) | set(ins.COMPARED) == set(ins.PARTS)
    text = (ROOT / "tools" / "check_export.py").read_text()
    assert all(f'"{k}"' in text for k in ins.COMPARED)


def test_a_reader_sees_everyday_names():
    mesh = lambda n, role, x: types.SimpleNamespace(name=n, role=role, co=np.array([[x, 0.0, 1.0]]))
    case = types.SimpleNamespace(stage=types.SimpleNamespace(body=mesh("XX_Body_12", "body", 0.0)),
                                 others=[mesh("XX_SportsBra", "garment", 0.0), mesh("XX_Sports", "garment", 0.0), mesh("XX_Trainer_L", "footwear", -0.2), mesh("XX_Trainer_R", "footwear", 0.2)])
    names = ins.plain_names(case)
    assert names == {"XX_Body_12": "skin", "XX_SportsBra": "sports bra", "XX_Sports": "clothing", "XX_Trainer_L": "right shoe", "XX_Trainer_R": "left shoe"}       # the side comes from the place, not from the name
    row = {"id": "a", "title": "Cloth stretch: XX_SportsBra", "problem": "", "note": None, "region": "", "side": "both", "highlight": {}, "coverage": {"label": "", "complete": True}}
    assert ins.rows_for_viewer([row], names)[0]["title"] == "Cloth stretch: sports bra"


def test_joint_curves_are_measured_from_the_poses(body):
    from hgpt_engine.joint_graphs import joint_graphs
    sk, _, P = body
    rows = {r["id"]: r for r in joint_graphs(sk, [sk.fk({}), P])}
    assert {"HT_elevation", "ST_upward_rotation", "flexion", "rotation", "wrist_back", "wrist_side"} <= set(rows)
    for r in rows.values():
        assert all(len(v) == 2 for v in r["values"].values())
        assert r["range"] is None or (r["range_name"] and all(a <= b for lo, hi in r["range"].values() for a, b in zip(lo, hi) if a is not None and b is not None))
    assert abs(rows["ST_upward_rotation"]["values"]["R"][0]) < 0.01                 # change from standing
    bend = rows["flexion"]["values"]["R"]
    assert 25 < abs(bend[1] - bend[0]) < 45                                          # the elbow was turned by 40 degrees about nearly its own axis
