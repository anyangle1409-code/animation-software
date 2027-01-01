"""The exported file against the engine: a good file passes, and every planted fault is found.

Faults: vertices in another order, a corrective shape that lost its curve, wrong surface directions, dumbbells that run late, a wrong rule
between the frames, missing triangles, a slower exercise. The checks compare by source vertex number, never by the nearest point.
"""
import json
import struct

import numpy as np
import pytest

import synthetic as syn

pytest.importorskip("scipy")
from hgpt_engine import gltf                                  # noqa: E402
from hgpt_engine.export import export_case                    # noqa: E402
from hgpt_engine.export_checks import check_export            # noqa: E402
from hgpt_engine.player import GlbPlayer                      # noqa: E402


@pytest.fixture(scope="module")
def good(tmp_path_factory):
    d = tmp_path_factory.mktemp("export")
    case = syn.played_case(d / "pkg")
    rec = export_case(case, d / "good.glb")
    return case, d, rec


def edit(src, dst, change):
    """Rewrite a GLB after ``change(json, get, put)``; get/put read and write whole accessors."""
    j, b = gltf.read_glb(src)
    b = bytearray(b)

    def place(i):
        a = j["accessors"][i]
        v = j["bufferViews"][a["bufferView"]]
        n = {"SCALAR": 1, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
        t = {5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}[a["componentType"]]
        assert "byteStride" not in v and "sparse" not in a
        return v.get("byteOffset", 0) + a.get("byteOffset", 0), (a["count"], n), t

    def get(i):
        o, s, t = place(i)
        return np.frombuffer(bytes(b[o:o + int(np.prod(s)) * np.dtype(t).itemsize]), t).reshape(s).copy()

    def put(i, x):
        o, s, t = place(i)
        d = np.asarray(x, t).reshape(s).tobytes()
        b[o:o + len(d)] = d
    change(j, get, put)
    js = json.dumps(j).encode()
    js += b" " * (-len(js) % 4)
    b += b"\0" * (-len(b) % 4)
    dst.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(js) + len(b)) + struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(b), 0x004E4942) + bytes(b))
    return dst


def levels(case, path, shown=None):
    cl, _ = check_export(case, shown or GlbPlayer(path))
    return {(r["id"], r["title"].split(": ")[-1]): r["level"] for r in cl.rows}, cl


def bad_only(lv, *ids):
    """Exactly these checks fail, all others stay green."""
    failing = {k[0] for k, v in lv.items() if v == "fail"}
    assert failing == set(ids), (failing, ids)


def body(j):
    return next(m for m in j["meshes"] if "_HGPT_VID" in m["primitives"][0]["attributes"] and m["name"].startswith("skin") or m["name"] == "skin")


def channel(j, node, path):
    k = next(i for i, n in enumerate(j["nodes"]) if n["name"] == node)
    a = j["animations"][0]
    c = next(c for c in a["channels"] if c["target"]["node"] == k and c["target"]["path"] == path)
    return a, c


def test_the_untouched_file_passes_everywhere(good):
    case, d, rec = good
    lv, cl = levels(case, d / "good.glb")
    assert set(lv.values()) == {"ok"}, lv
    s = cl.summary()
    assert s["coverage"] == "COMPLETE" and s["checks"] == 2 * 4 + 5
    worst = {r["id"]: r["value"] for r in cl.rows}
    assert worst["export.positions"] < 0.01 and worst["export.equipment"] < 0.01
    assert rec["status"] == "DRAFT" and any(q["shape_curves"] for q in rec["meshes"])


def test_vertices_in_another_order_are_found(good):
    case, d, _ = good

    def change(j, get, put):                                   # positions move one place on, everything else stays
        i = body(j)["primitives"][0]["attributes"]["POSITION"]
        put(i, np.roll(get(i), 1, axis=0))
    lv, cl = levels(case, edit(d / "good.glb", d / "order.glb", change))
    assert lv[("export.positions", "skin")] == "fail"
    # the nearest-point comparison of v0.2 would have called this file perfect
    a, b = (GlbPlayer(d / f).surfaces(0.0)[0]["P"] for f in ("good.glb", "order.glb"))
    from scipy.spatial import cKDTree
    assert cKDTree(a).query(b)[0].max() < 1e-6


def test_wrong_source_numbers_are_found(good):
    case, d, _ = good

    def change(j, get, put):
        i = body(j)["primitives"][0]["attributes"]["_HGPT_VID"]
        v = get(i)
        v[[10, 500]] = v[[500, 10]]
        put(i, v)
    lv, _ = levels(case, edit(d / "good.glb", d / "numbers.glb", change))
    assert lv[("export.vertex_map", "skin")] == "fail" and lv[("export.positions", "skin")] == "fail"


def test_a_shape_without_its_curve_is_found(good):
    case, d, _ = good

    def change(j, get, put):
        a, c = channel(j, "skin", "weights")
        a["channels"].remove(c)
    lv, _ = levels(case, edit(d / "good.glb", d / "shape.glb", change))
    assert lv[("export.positions", "skin")] == "fail" and lv[("export.joints", "Joints are in the right place")] == "ok"


@pytest.mark.parametrize("fault", ["turned", "resting"])
def test_wrong_surface_directions_are_found_although_the_shape_is_right(good, fault):
    case, d, _ = good

    def change(j, get, put):
        p = body(j)["primitives"][0]
        i = p["attributes"]["NORMAL"]
        N = get(i)
        if fault == "turned":                                  # one axis forgotten in the change of axes
            put(i, N[:, [0, 2, 1]])
        else:                                                  # every direction the same, as if there were none
            put(i, np.tile([0, 0, 1.0], (len(N), 1)))
    lv, _ = levels(case, edit(d / "good.glb", d / "normals.glb", change))
    bad_only(lv, "export.normals")


def test_dumbbells_that_run_two_frames_late_are_found(good):
    case, d, _ = good

    def change(j, get, put):
        for path in ("translation", "rotation"):
            a, c = channel(j, "HGPT_Dumbbell_R", path)
            i = a["samplers"][c["sampler"]]["output"]
            v = get(i)
            put(i, np.concatenate([v[:1], v[:1], v[:-2]]))
    lv, _ = levels(case, edit(d / "good.glb", d / "late.glb", change))
    bad_only(lv, "export.equipment", "export.equipment_turns")


def test_a_wrong_rule_between_the_frames_is_found_by_the_half_frames_only(good):
    case, d, _ = good

    class Steps(GlbPlayer):                                    # a player that jumps from frame to frame
        def world(self, t):
            return super().world(np.floor(t * 20 + 1e-6) / 20)
    lv, cl = levels(case, None, Steps(d / "good.glb"))
    assert lv[("export.positions", "skin")] == "fail"
    whole = check_export(case, Steps(d / "good.glb"), subframes=0)[0]
    assert whole.summary()["fail"] == 0                        # looking at whole frames alone would have missed it

    def change(j, get, put):
        for s in j["animations"][0]["samplers"]:
            s["interpolation"] = "STEP"
    lv, _ = levels(case, edit(d / "good.glb", d / "step.glb", change))
    assert lv[("export.positions", "skin")] == "fail", "a file whose curves jump instead of running straight is found as well"


def test_shape_strengths_that_some_programs_cut_off_are_found(good):
    case, d, _ = good
    p = GlbPlayer(d / "good.glb")
    W = np.concatenate([v for _, path, _, v, _ in p.curves if path == "weights"])
    assert W.min() >= 0 and W.max() <= 1

    def change(j, get, put):                                   # the same movement written with strengths up to 2
        for c in j["animations"][0]["channels"]:
            if c["target"]["path"] == "weights":
                i = j["animations"][0]["samplers"][c["sampler"]]["output"]
                put(i, get(i) * 2)
        for q in [q for m in j["meshes"] for p in m["primitives"] for q in p.get("targets", [])]:
            for i in q.values():                               # shapes are stored sparsely: only the vertices that move
                a, k = j["accessors"][i], i
                if "sparse" in a:
                    k = len(j["accessors"])
                    j["accessors"].append({"bufferView": a["sparse"]["values"]["bufferView"], "byteOffset": a["sparse"]["values"].get("byteOffset", 0), "componentType": 5126, "count": a["sparse"]["count"], "type": "VEC3"})
                if "sparse" in a or "bufferView" in a:         # neither: a shape that only turns the light
                    put(k, get(k) / 2)
    lv, _ = levels(case, edit(d / "good.glb", d / "range.glb", change))
    bad_only(lv, "export.shape_range")


def test_an_exercise_split_over_several_clips_is_played_as_one(good):
    case, d, _ = good

    def change(j, get, put):                                   # one clip per moving object, as Blender's exporter writes them
        a = j["animations"][0]
        by = {}
        for c in a["channels"]:
            by.setdefault(c["target"]["path"] == "weights", []).append(c)
        j["animations"] = [{"name": str(k), "channels": c, "samplers": a["samplers"]} for k, c in by.items()]
        assert len(j["animations"]) == 2
    lv, _ = levels(case, edit(d / "good.glb", d / "split.glb", change))
    assert all(v == "ok" for v in lv.values())


def test_missing_triangles_and_a_slower_exercise_are_found(good):
    case, d, _ = good

    def change(j, get, put):
        i = body(j)["primitives"][0]["indices"]
        T = get(i).reshape(-1, 3)
        T[-1] = T[0]
        put(i, T)
    lv, _ = levels(case, edit(d / "good.glb", d / "tri.glb", change))
    bad_only(lv, "export.vertex_map")

    def slow(j, get, put):
        for i in {s["input"] for s in j["animations"][0]["samplers"]}:
            put(i, get(i) * 1.1)
    lv, _ = levels(case, edit(d / "good.glb", d / "slow.glb", slow))
    assert lv[("export.duration", "The exercise lasts as long as planned")] == "fail" and lv[("export.positions", "skin")] == "fail"


def test_sampled_mode_says_so_and_misses_what_it_did_not_look_at(good):
    case, d, _ = good

    class Glitch(GlbPlayer):                                   # one wrong frame that sampling with step 4 leaves out
        def surfaces(self, t, normals=True):
            out = super().surfaces(t, normals)
            if abs(t * 20 - 7) < 0.01:
                out[0]["P"][5] += 0.02
            return out
    from hgpt_engine.coverage import FAST
    fast = check_export(case, Glitch(d / "good.glb"), mode=FAST, step=4)[0]
    full = check_export(case, Glitch(d / "good.glb"))[0]
    row = lambda cl: next(r for r in cl.rows if r["id"] == "export.positions")
    assert row(fast)["level"] == "ok" and "COMPLETE" != fast.summary()["coverage"]
    assert row(full)["level"] == "fail" and row(full)["frame"] == 7


def test_standing_file_is_the_bare_standing_surface(good, tmp_path):
    """The standing model carries no shape of the movement, no animation, the same skeleton and weights, and the source model's own surface."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    from export_standing import export_standing
    case, d, rec = good
    out = export_standing(case, tmp_path / "standing.glb")
    j, b = gltf.read_glb(tmp_path / "standing.glb")
    assert not j.get("animations") and out["bones"] == rec["bones"] and all(m["shapes"] == 0 for m in out["meshes"])
    names = {m["name"]: m["primitives"][0] for m in j["meshes"]}
    for r in case.stage.runtime.meshes.values():
        p = names[r.name]
        assert "targets" not in p
        vid = gltf.read_accessor(j, b, p["attributes"]["_HGPT_VID"]).reshape(-1).astype(int)
        X = gltf.read_accessor(j, b, p["attributes"]["POSITION"])
        assert np.abs(X @ gltf.C - case.stage.rest(case.stage.pkg.mesh(r.name))[vid]).max() < 1e-6
    assert out["bytes"] < rec["bytes"]


def test_standing_file_refuses_a_form_that_starts_elsewhere(good, tmp_path):
    import copy
    from export_standing import export_standing
    case, _, _ = good
    moved = copy.copy(case)
    moved.stage = copy.copy(case.stage)
    moved.stage.runtime = copy.deepcopy(case.stage.runtime)
    next(iter(moved.stage.runtime.meshes.values())).base[0] += .001
    with pytest.raises(ValueError, match="does not start from the standing surface"):
        export_standing(moved, tmp_path / "x.glb")
