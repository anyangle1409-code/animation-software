"""Tracing a defect to its layer: planted defects must be blamed on the layer they were planted in, and on no other."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import diagnosis as dg  # noqa: E402
from hgpt_engine import mesh_checks as mc  # noqa: E402
from hgpt_engine import meshops as mo  # noqa: E402
from hgpt_engine.deform import ModelPackage, RigEvaluator  # noqa: E402
from hgpt_engine.rotations import axis_angle, to_quat_wxyz  # noqa: E402
from hgpt_engine.stage import Stage  # noqa: E402

W, F = mc.STRETCH


# ------------------------------------------------------------------ reading a row of values
def test_trace_names_the_first_the_repairing_and_the_last_layer():
    t = dg.trace([None, 1.0, 1.0, None, 5.0, 5.1, 1.4, 1.4], W, F)
    assert (t["first_fail"], t["first_warn"]) == (4, 4)
    assert not t["still_failing"] and t["failing_since"] is None
    assert (t["biggest_worsening"], t["biggest_improvement"]) == (4, 6)
    t = dg.trace([1.0, 5.0, 1.4, 3.0, 3.1], W, F)
    assert t["first_fail"] == 1 and t["still_failing"], "it was repaired in between and broken again"
    assert t["failing_since"] == 3
    t = dg.trace([1.0, 1.0, 1.0], W, F)
    assert t["first_fail"] is None and t["biggest_worsening"] is None and t["biggest_improvement"] is None


def test_blame_walks_back_to_where_it_has_been_broken_since():
    v = [1.0, None, 5.0, 4.0, 1.2, 3.0, None, 3.1]
    assert dg.blame(v, F) == 5
    assert dg.blame(v[:4], F) == 2
    assert dg.blame(v[:4], F, start=3) == 3, "layers before the engine rebuilt the surface leave no trace"
    assert dg.blame([1.0, 5.0, 1.0], F) is None
    assert dg.blame([None, None], F) is None


def test_attribution_fills_only_what_the_layers_can_answer():
    layers = [{"number": str(i), "key": k, "title": k, "used": True} for i, k in enumerate(("stored_mesh", "standing", "weights", "correctives", "engine_flesh"), 1)]
    row = lambda region, side, measure, values: {"region": region, "side": side, "measure": measure, "values": values}
    rep = {"layers": layers, "limits": {"stretch": mc.STRETCH, "squeeze": mc.SQUEEZE}, "rebuilt_by_the_engine": {"chest:R": 1.0, "elbow:R": 0.0},
           "rows": [row("chest", "R", "stretch", [1, 1, 6.0, 6.0, 2.5]), row("elbow", "R", "stretch", [1, 1, 1.2, 4.0, 4.0]), row("crossings_elbow", "", "crossings", [0, 0, 0, 7, 7])]}
    check = lambda id_, side, level: {"id": id_, "side": side, "level": level, "layer": "", "note": "x"}
    rows = [check("skin.stretch.chest", "right", "fail"), check("skin.stretch.elbow", "right", "fail"), check("skin.cuts_through_itself.elbow", "both", "fail"), check("skin.stretch.neck", "both", "fail"),
            check("skin.stretch.chest", "right", "ok"), check("skeleton.joint", "right", "fail")]
    assert dg.attribute(rows, rep) == 3
    assert rows[0]["layer"] == "layer 5: engine_flesh", "rebuilt skin is judged from the engine's own layer on"
    assert rows[1]["layer"] == rows[2]["layer"] == "layer 4: correctives"
    assert "4: 4" in rows[1]["note"] and rows[1]["note"].startswith("x")
    assert all(r["layer"] == "" for r in rows[3:]), "a guess is not an attribution"
    dg.attribute(rows, rep)
    assert rows[1]["note"].count("| layers") == 1, "running it twice does not pile up notes"


# ------------------------------------------------------------------ what no method can avoid
def test_least_stretch_is_the_straight_line_bound():
    pytest.importorskip("scipy")
    co, tris = synthetic.tube(rings=61, seg=16, radius=0.02, length=0.6)
    e = synthetic.edges_of(tris)
    low, high = np.where(co[:, 2] < 0.011)[0], np.where(co[:, 2] > 0.589)[0]
    r = dg.least_stretch(co, e, low, high, co * [1, 1, 1.5])
    assert r["ratio"] == pytest.approx(1.5, rel=0.02)
    s, ok = mo.edge_stretch(co, co * [1, 1, 1.5], e)
    assert r["ratio"] <= s[ok].max() + 1e-9, "never above what a real deformation has"
    slip = dg.least_stretch(co, e, low, high, co * [1, 1, 1.5], slide_m=0.05)
    assert slip["ratio"] == pytest.approx((r["posed_distance_m"] - 0.1) / r["rest_path_m"], rel=0.02) and slip["ratio"] < r["ratio"]
    assert r["path"][0] in low and r["path"][-1] in high
    assert dg.least_stretch(co, e, low, high, co @ axis_angle([1, 0, 0], 40).T)["ratio"] <= 1.0001, "turning is not stretching"


# ------------------------------------------------------------------ closed volumes of open pieces
def test_capped_volume_of_a_piece_of_skin():
    co, tris = synthetic.tube(rings=41, seg=32, radius=0.05, length=0.4)
    piece = tris[((co[tris][:, :, 2] > 0.1 - 1e-9) & (co[tris][:, :, 2] < 0.3 + 1e-9)).all(1)]
    loops = mo.boundary_loops(piece)
    assert sorted(len(q) for q in loops) == [32, 32]
    area = 0.5 * 32 * 0.05 ** 2 * np.sin(2 * np.pi / 32)
    v = mo.capped_region_volume(co, piece, loops)
    assert v == pytest.approx(area * 0.2, rel=1e-6)
    moved = co @ axis_angle([1, 2, 0], 70).T + [0.3, -0.1, 0.2]
    assert mo.capped_region_volume(moved, piece, loops) == pytest.approx(v, rel=1e-9), "place and direction do not matter"
    assert mo.capped_region_volume(co * [1.1, 1, 1], piece, loops) == pytest.approx(1.1 * v, rel=1e-9)
    assert mo.boundary_loops(tris) == [], "a closed surface has no edge"


# ------------------------------------------------------------------ the chain on a small complete model
class OneRegion:
    """All vertices are one shoulder region of the right side."""
    keys = list(dg.NAMES)

    def __init__(self, n):
        self.label, self.side = np.full(n, self.keys.index("upper_arm_front")), np.full(n, "R")
        self.v02_shoulder = np.ones(n, bool)

    def mask(self, *names, side=None):
        m = np.isin(self.label, [self.keys.index(k) for k in names])
        return m if side is None else m & (self.side == side)


Z = lambda a: axis_angle([0, 0, 1], a)


def small_case(tmp_path, angles, followers="model", **kw):
    pkg = ModelPackage(synthetic.write_package(tmp_path / "model", **kw))
    mo_ = {"fps": 20, "frames": [{"rot": {"arm": to_quat_wxyz(Z(a))}} for a in angles]}
    st = Stage(pkg, mo_, {"static_keys": ["shape"]}, None, followers=followers)
    st.regions = lambda: OneRegion(st.body.n)
    return SimpleNamespace(stage=st, motion=mo_, label="small", version="test")


def value(rep, measure, key, region="upper_arm_front"):
    r = next(r for r in rep["rows"] if r["region"] == region and r["measure"] == measure)
    return r["values"][next(i for i, q in enumerate(rep["layers"]) if q["key"] == key)]


def test_a_patch_that_encloses_nothing_gets_no_volume_percentage():
    """A tube and a nearly flat piece of skin: the volume of the second one is next to nothing, and a percentage of it can be anything."""
    P, T = synthetic.tube()
    u, v = np.meshgrid(np.linspace(0, .1, 12), np.linspace(0, .1, 12), indexing="ij")
    F = np.stack([u + 1, v, 0.0004 * np.sin(40 * u)], -1).reshape(-1, 3)
    i = np.arange(144).reshape(12, 12)
    a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    X, tris = np.vstack([P, F]), np.vstack([T, np.vstack([np.column_stack([a, b, c]), np.column_stack([a, c, d])]) + len(P)])
    flat = np.arange(len(X)) >= len(P)
    regions = SimpleNamespace(mask=lambda *names, side: np.zeros(len(X), bool) if side == "L" else flat if names == tuple(dg.ZONES["armpit"]) else ~flat)
    z = dg.Zones(SimpleNamespace(regions=regions, tris=tris, rest=X))
    assert ("armpit", "R") not in z.z and ("upper arm", "R") in z.z
    r = z.ratios(X * [1, 1, 1.1])
    assert set(r) == set(z.z) and r["upper arm", "R"] == pytest.approx(1.1, abs=1e-6)


def test_each_layer_is_measured_on_its_own(tmp_path):
    case = small_case(tmp_path, [0, 30, 60, 60])
    L = dg.chain(case)
    assert [q.number for q in L] == ["1", "2", "3", "4", "5", "6", "7", "8", "8b", "9", "10", "11", "12"]
    rep = dg.run(case, L, workers=1)
    json.dumps(rep)
    used = {q["key"]: q["used"] for q in rep["layers"]}
    assert used["weights"] and used["helpers"] and used["correctives"] and not used["skeleton"] and not used["engine_flesh"] and not used["export"]
    assert all(q["note"] for q in rep["layers"] if not q["used"]), "an unused layer says why"
    assert value(rep, "stretch", "standing") == 1.0
    moved = rep["moved_from_the_layer_before_mm"]["max"]
    at = lambda k: moved[next(i for i, q in enumerate(rep["layers"]) if q["key"] == k)]
    assert at("standing") == pytest.approx(4.0, abs=1e-6), "the fixed shape is 4 mm"
    assert at("helpers") == 0.0, "the helper carries no skin in this model"
    assert at("correctives") == pytest.approx(10.0, abs=0.05), "the driven bulge is 10 mm"
    assert rep["coverage"]["dims"]["frames"] == [4, 4]
    v = dict(zip((q["key"] for q in rep["layers"]), rep["body_volume_change_percent"]))
    assert v["correctives"] > v["weights"] + 0.5 and v["export"] is None, "the bulge adds volume, and unused layers stay empty"


def test_a_defect_in_the_exported_file_is_blamed_on_the_export(tmp_path):
    case = small_case(tmp_path, [0, 30, 60, 60])
    st = case.stage
    show = lambda k: SimpleNamespace(surfaces=lambda s: [{"name": "skin", "vid": np.arange(st.body.n), "P": spoil(st.positions(round(s * 20)), k and round(s * 20) == 2)}])

    def spoil(P, bad):
        P = np.array(P, float)
        if bad:
            P[(P[:, 0] > 0.1) & (P[:, 0] < 0.12)] *= [1, 4, 4]
        return P

    rep = dg.run(case, dg.chain(case, blender=show(False), export=show(True), viewer=show(True)), workers=1)
    key = [q["key"] for q in rep["layers"]]
    r = next(r for r in rep["rows"] if r["region"] == "upper_arm_front" and r["measure"] == "stretch")
    assert r["still_failing"] and key[r["failing_since"]] == "export" and key[r["first_fail"]] == "export"
    assert r["frames"][key.index("export")] == 2
    assert dg.blame(r["values"], F) == key.index("export")


def test_a_defect_in_frame_two_is_missed_when_frames_are_left_out_and_the_report_says_so(tmp_path):
    case = small_case(tmp_path, [0, 30, 60, 60])
    rep = dg.run(case, dg.chain(case), frames=[0, 1], workers=1)
    assert "SAMPLED" in rep["coverage"]["label"] and rep["coverage"]["dims"]["frames"] == [2, 4]


def test_surfaces_of_one_pose_that_differ_are_measured_separately(tmp_path):
    """Frames 2 and 3 have the same pose, but the player shows something else in frame 3."""
    case = small_case(tmp_path, [0, 30, 60, 60])
    st = case.stage
    f = lambda s: [{"name": "skin", "vid": np.arange(st.body.n), "P": np.asarray(st.positions(round(s * 20))) * ([1, 3, 3] if round(s * 20) == 3 else 1)}]
    rep = dg.run(case, dg.chain(case, viewer=SimpleNamespace(surfaces=f)), workers=1)
    r = next(r for r in rep["rows"] if r["region"] == "upper_arm_front" and r["measure"] == "stretch")
    assert r["frames"][-1] == 3 and r["values"][-1] > F


# ------------------------------------------------------------------ separate layers of the rig
def test_constraints_layer_leaves_the_drivers_out(tmp_path):
    pkg = ModelPackage(synthetic.write_package(tmp_path / "model"))
    B = {"arm": np.block([[Z(60), np.zeros((3, 1))], [np.zeros((1, 3)), np.ones((1, 1))]])}
    turn = lambda policy: np.linalg.norm(RigEvaluator(pkg, policy).pose(B)["helper"][:3, :3] - RigEvaluator(pkg, policy).pose({})["helper"][:3, :3])
    assert turn("model") > 0.1, "the model's driver turns the helper"
    assert turn("constraints") < 1e-12 and turn("rest") < 1e-12


def test_softer_weights_stay_weights_and_lower_the_strain(tmp_path):
    pytest.importorskip("scipy")
    from hgpt_engine.deform import apply, blend_matrices, skin_matrices
    case = small_case(tmp_path, [0, 90])
    st, b = case.stage, case.stage.body
    M, co = skin_matrices(st.pkg, st.pose(1)), b.with_keys(st.ev.static_values(b))
    where = np.abs(co[:, 0] - 0.25) < 0.12
    S = lambda m: mo.edge_stretch(co, apply(blend_matrices(m, M), co), b.edges)
    plain = S(b)[0].max()
    for k in (10, None):
        soft = dg.softened(b, k, where)
        assert np.abs(soft.w.sum(1) - 1).max() < 1e-9 and (soft.w >= 0).all()
        s, ok = S(soft)
        assert s[ok].max() < plain
    assert np.array_equal(b.w, st.pkg.meshes[0].w), "the model itself keeps its weights"


def test_the_ruler_check_is_part_of_the_origin_report(tmp_path):
    pytest.importorskip("scipy")
    case = small_case(tmp_path, [0, 30, 60])
    case.stage.sk = SimpleNamespace(side_bone=lambda n, s: "arm")
    out = dg.origin_tests(case, frames=(0, 2), soften=(0, 10))
    assert out["ruler"]["stretched_2_1_half"]["measured_max"] == pytest.approx(2.0, abs=1e-4)
    assert out["ruler"]["stretched_2_1_half"]["measured_min"] == pytest.approx(0.5, abs=1e-4)
    assert out["ruler"]["turned_and_moved"]["measured_largest_error"] < 1e-9 and out["ruler"]["same_vertices"]
    assert out["stretching_bones"]["answer"] == "no"
    assert out["weights_alone"]["2"]["stretch_max"] >= out["softer_weights"]["steps"]["10"]["stretch_max"]
