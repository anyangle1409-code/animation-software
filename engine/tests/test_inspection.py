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
