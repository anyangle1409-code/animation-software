"""What the Home Gym PT app and a phone get: the smaller copy of a file, the record beside it, and the plug-in that draws it."""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import synthetic as syn

pytest.importorskip("scipy")
HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "tools"))
import app_entry                                              # noqa: E402
import build_app_player                                       # noqa: E402
from hgpt_engine import gltf                                  # noqa: E402
from hgpt_engine.export import export_case                    # noqa: E402
from hgpt_engine.mobile import compare, compress, points_needed      # noqa: E402
from hgpt_engine.player import GlbPlayer                      # noqa: E402


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    d = tmp_path_factory.mktemp("app")
    export_case(syn.played_case(d / "pkg"), d / "full.glb")
    return d, compress(d / "full.glb", d / "phone.glb")


def test_the_phone_copy_moves_like_the_full_file(files):
    d, rec = files
    r = compare(d / "full.glb", d / "phone.glb")
    assert r["frames"] == len(GlbPlayer(d / "full.glb").times) and r["position_mm"] < 0.2 and r["normal_deg"] < 0.1
    assert rec["bytes"] < rec["source_bytes"]


def test_the_phone_copy_says_what_it_is_and_what_a_reader_must_know(files):
    j, _ = gltf.read_glb(files[0] / "phone.glb")
    assert j["asset"]["extras"]["phone_copy"] is True and "KHR_mesh_quantization" in j["extensionsRequired"]
    at = [p["attributes"] for m in j["meshes"] for p in m["primitives"]]
    assert not any("_HGPT_VID" in a for a in at)
    for a in at:
        for k in ("NORMAL", "WEIGHTS_0"):
            if k in a:
                acc = j["accessors"][a[k]]
                assert acc["normalized"] and j["bufferViews"][acc["bufferView"]]["byteStride"] % 4 == 0


def test_weights_in_short_numbers_still_add_up_to_one(files):
    for m in GlbPlayer(files[0] / "phone.glb").meshes:
        if "W" in m:
            assert np.abs(m["W"].sum(1) - 1).max() < 1e-9


def test_a_damaged_phone_copy_is_noticed(files):
    d, _ = files
    j, b = gltf.read_glb(d / "phone.glb")
    a = j["accessors"][next(p["attributes"]["POSITION"] for m in j["meshes"] for p in m["primitives"] if "JOINTS_0" in p["attributes"])]
    v = j["bufferViews"][a["bufferView"]]
    raw = bytearray((d / "phone.glb").read_bytes())
    o = len(raw) - len(b) + v["byteOffset"]
    x = np.frombuffer(bytes(raw[o:o + 12]), "<f4") + np.float32(0.01)
    raw[o:o + 12] = x.astype("<f4").tobytes()
    (d / "bad.glb").write_bytes(bytes(raw))
    assert compare(d / "full.glb", d / "bad.glb")["position_mm"] > 5


def test_a_copy_with_fewer_points_keeps_the_surface(files):
    d, rec = files
    need = points_needed(d / "full.glb", 0.5, light=90, longest=0.2)        # the body made for tests is coarse: its light turns a lot between two points
    r = compress(d / "full.glb", d / "thin.glb", needed=need)
    assert 0 < r["points_left_out"] < r["points_of_the_source"] and r["bytes"] < rec["bytes"]
    c = compare(d / "full.glb", d / "thin.glb", needed=need)
    assert c["position_mm"] < 0.2 and c["normal_deg"] < 0.1       # the points that stay are where they were
    assert c["between_mm"] < 1.5 and c["between_mm_p99"] < 0.6
    a, b = GlbPlayer(d / "full.glb").surfaces(0.0), GlbPlayer(d / "thin.glb").surfaces(0.0)
    assert sum(len(q["P"]) for q in a) - sum(len(q["P"]) for q in b) == r["points_left_out"]
    with pytest.raises(ValueError):
        compare(d / "full.glb", d / "thin.glb")


def test_a_large_part_is_written_in_pieces_and_stays_whole(files):
    d, rec = files
    need = points_needed(d / "full.glb", most=400)
    r = compress(d / "full.glb", d / "pieces.glb", needed=need)
    assert r["points_left_out"] == 0 and r["pieces"] == sum(len(v) for v in need.values()) > len(need)
    assert all(len(v) <= 400 for cut in need.values() for v, _ in cut)
    a, b = GlbPlayer(d / "full.glb").meshes, GlbPlayer(d / "pieces.glb").meshes
    assert sum(len(q["T"]) for q in a) == sum(len(q["T"]) for q in b)                                             # every triangle once
    for of, cut in need.items():
        whole = next(np.asarray(q["T"]) for q in a if q["of"] == of)
        assert {tuple(t) for _, x in cut for t in x.tolist()} == {tuple(t) for t in whole.tolist()}
    c = compare(d / "full.glb", d / "pieces.glb", needed=need)
    assert c["position_mm"] < 0.2 and c["normal_deg"] < 0.1 and c["between_mm"] == 0


def record(d, name):
    E = app_entry.entry(d / name, "db-shoulder-press", "male", "test-model", "1", "1", [("dumbbells", "1")])
    (d / "record.json").write_text(json.dumps(E))
    return E


def test_the_record_describes_the_file_and_never_approves_it(files):
    d, _ = files
    E = record(d, "phone.glb")
    data = (d / "phone.glb").read_bytes()
    assert E["sha256"] == hashlib.sha256(data).hexdigest() and E["bytes"] == len(data)
    assert E["frameCount"] == len(GlbPlayer(d / "phone.glb").times) and E["durationMs"] == round(1000 * E["frameCount"] / E["frameRate"])
    assert E["approval"] == {"status": "pending", "by": "", "at": "", "reference": ""}


def test_the_camera_has_every_point_in_view_from_all_round():
    P = np.random.default_rng(1).uniform([-0.9, 0, -0.2], [0.5, 2.1, 0.4], (400, 3))
    c = app_entry.camera([P[:200], P[200:]])
    t, p = np.tan(np.radians(app_entry.FOV_DEG / 2)), np.radians(app_entry.PITCH_DEG)
    X = P - c["target"]
    for yaw in np.radians(np.arange(0, 360, 15)):
        fwd = -np.array([np.sin(yaw) * np.cos(p), np.sin(p), np.cos(yaw) * np.cos(p)])
        right = np.array([np.cos(yaw), 0, -np.sin(yaw)])
        up = np.cross(right, fwd)
        depth = X @ fwd + c["distance"]
        assert max(np.abs(X @ right / depth).max(), np.abs(X @ up / depth).max()) < t


def test_the_plug_in_is_one_file_without_anything_from_outside():
    s = build_app_player.module()
    assert "export function hgptRenderer" in s and "import " not in s.replace("imported", "") and "fetch(" not in s and "require(" not in s


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node and Playwright")
def test_the_plug_in_draws_survives_and_can_be_put_away(files):
    d, _ = files
    record(d, "phone.glb")
    (d / "player.js").write_text(build_app_player.module())
    r = subprocess.run(["node", str(HERE / "viewer/check_app_player.cjs"), str(d / "player.js"), str(d / "phone.glb"), str(d / "record.json")], check=True, capture_output=True, text=True, timeout=100)
    o = json.loads(r.stdout)
    assert not o["errors"] and not o["requests"]
    assert all(v["points"] > 50 and not v["edge"] for v in o["views"] + o["narrow"])
    assert len({v["sum"] for v in o["views"]}) > 4 and o["near"]["points"] > 1.5 * o["views"][0]["points"]
    assert o["back"][0] == o["back"][1] and o["again"] == o["back"][0]
    assert "number of frames" in o["refused"]
