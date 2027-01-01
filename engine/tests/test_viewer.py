"""The real viewer page in a real (headless) browser. Skipped where Node or Playwright is missing; the viewer itself needs neither.

Known-good: the page shows exactly what the engine meant, at every frame and between frames, crops nothing and asks no network for
anything. Known-bad: a page that jumps between frames, a page that turns the light directions wrongly, and a camera that stands too close.
"""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

import synthetic as syn

pytest.importorskip("scipy")
from hgpt_engine.export import export_case                    # noqa: E402
from hgpt_engine.export_checks import check_export            # noqa: E402
from hgpt_engine.gltf import Glb                               # noqa: E402
from hgpt_engine.player import RecordedViewer                 # noqa: E402

HERE = Path(__file__).resolve().parents[1]
ready = shutil.which("node") and subprocess.run(["node", "-e", "require('playwright')"], cwd=HERE / "viewer", capture_output=True).returncode == 0
pytestmark = pytest.mark.skipif(not ready, reason="Node with Playwright is not installed")


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    d = tmp_path_factory.mktemp("viewer")
    case = syn.played_case(d / "pkg")
    export_case(case, d / "a.glb")
    import sys
    sys.path.insert(0, str(HERE))
    from tools.build_viewer import page
    (d / "page.html").write_text(page())
    return case, d


def levels(case, d, page, name):
    subprocess.run(["node", str(HERE / "viewer/record.cjs"), str(page), str(d / "a.glb"), str(d / name)], check=True, capture_output=True, timeout=100)
    cl, _ = check_export(case, RecordedViewer(d / name), stage_name="viewer")
    return {(r["id"], r["title"].split(": ")[-1]): r["level"] for r in cl.rows}, cl


def test_the_committed_viewer_is_the_one_built_from_its_source(setup):
    _, d = setup
    assert (HERE / "viewer/hgpt_viewer.html").read_text() == (d / "page.html").read_text()


def test_the_viewer_shows_what_the_engine_meant_between_frames_too(setup):
    case, d = setup
    lv, cl = levels(case, d, d / "page.html", "good")
    assert set(lv.values()) == {"ok"}, lv
    assert cl.summary()["coverage"] == "COMPLETE"
    assert max(r["value"] for r in cl.rows if r["id"] == "export.positions") < 0.01


def test_a_person_and_an_exercise_in_two_files_show_the_same(setup):
    from hgpt_engine import shared
    case, d = setup
    for name, data in zip(("person", "exercise"), shared.split(d / "a.glb")):
        (d / f"{name}.hgpk").write_bytes(shared.pack(data))
    subprocess.run(["node", str(HERE / "viewer/record.cjs"), str(d / "page.html"), f"{d / 'person.hgpk'},{d / 'exercise.hgpk'}", str(d / "two")], check=True, capture_output=True, timeout=100)
    cl, _ = check_export(case, RecordedViewer(d / "two"), stage_name="viewer")
    assert {r["level"] for r in cl.rows} == {"ok"} and cl.summary()["coverage"] == "COMPLETE"


def broken(d, name, old, new):
    t = (d / "page.html").read_text()
    assert t.count(old) == 1, old
    (d / name).write_text(t.replace(old, new))
    return d / name


def test_a_viewer_that_jumps_from_frame_to_frame_is_caught(setup):
    case, d = setup
    old = "let u = n === 1 ? 0 : Math.min(Math.max((t - ts[lo]) / (ts[hi] - ts[lo]), 0), 1)"
    lv, _ = levels(case, d, broken(d, "steps.html", old, "let u = 0"), "steps")
    assert lv[("export.positions", "skin")] == "fail"


def look(d, *more):
    r = subprocess.run(["node", str(HERE / "viewer/check_page.cjs"), str(d / "page.html"), str(d / "a.glb"), *more], check=True, capture_output=True, text=True, timeout=100)
    return json.loads(r.stdout)


def test_nothing_is_cropped_and_nothing_leaves_the_device(setup):
    _, d = setup
    r = look(d)
    assert r["requests"] == [] and r["errors"] == [] and r["cropped"] == []
    assert min(r["seen"]) > 0.6                               # and the camera does not stand needlessly far away
    assert r["layers"]["rig"] > 0 and r["layers"]["normals"] > 0 and r["layers"]["colour stretch"] and r["layers"]["colour squeeze"]


def test_a_camera_that_stands_too_close_is_caught(setup):
    _, d = setup
    assert look(d, "-", "0.75")["cropped"]


def column(r, low, high, step=0.01, around=120):
    """An upright column of the given radius: points, directions, triangles."""
    a, z = np.linspace(0, 2 * np.pi, around, endpoint=False), np.arange(low, high + step / 2, step)
    A, Z = np.meshgrid(a, z)
    N = np.stack([np.sin(A), -np.cos(A), 0 * A], -1).reshape(-1, 3)
    i = np.arange(A.size).reshape(A.shape)
    p, q, u, v = (k.ravel() for k in (i[:-1], np.roll(i, -1, 1)[:-1], i[1:], np.roll(i, -1, 1)[1:]))
    return r * N + np.array([0, 0, 1]) * Z.reshape(-1, 1), N, np.concatenate([np.stack([p, q, u], 1), np.stack([q, v, u], 1)])


def test_skin_does_not_shine_through_the_cloth_over_it(setup):
    """Skin seen edge-on is so steep that single samples of it come out too near. Here the white skin stands a tenth of a millimetre in front of the black cloth
    everywhere, as such a sample does: the cloth must still cover it, except where it is seen face-on."""
    pictures = pytest.importorskip("PIL.Image")
    _, d = setup
    G = Glb()
    G.j["asset"]["extras"] = {"title": "two columns", "fps": 20.0, "frames": 2}
    for name, colour, part in (("skin", (1, 1, 1), column(0.1501, 0.0, 1.8)), ("cloth", (0, 0, 0), column(0.150, 0.2, 1.6))):
        P, N, T = part
        G.j["scenes"][0]["nodes"].append(G.node(name=name, mesh=G.rigid_mesh(name, P, N, T, G.material(name, colour, 0.9)), translation=[0.0, 0.0, 0.0]))
    G.animation("still", np.arange(2) / 20.0)
    G.channel(0, "translation", np.zeros((2, 3)))
    G.write(d / "two.glb")
    job = {"files": [str(d / "two.glb")], "names": ["-"], "title": "-", "note": "", "width": 600, "height": 600,
           "shots": [{"angle": "a", "look": [20, 10], "at": [0, 0.9, 0, 0.5], "name": "see", "frames": [0]}]}
    (d / "two.json").write_text(json.dumps(job))

    def white(page, out):
        subprocess.run(["node", str(HERE / "viewer/movie.cjs"), str(page), str(d / "two.json"), str(d / out), "--stills"], check=True, capture_output=True, timeout=100)
        a = np.asarray(pictures.open(d / out / "see_f000.png").convert("L"), float)[200:400]
        on = np.flatnonzero((a.max(0) > 60) | (a.min(0) < 15))                      # columns of the picture that the figure covers
        return float((a[:, on[0]:on[-1] + 1] > 90).mean())

    assert white(d / "page.html", "covered") < 0.05
    assert white(broken(d, "no_rule.html", "g.polygonOffset(2, 1)", "g.polygonOffset(0, 0)"), "through") > 0.8


def inspection(path, n, checks=()):
    """A small companion file for the synthetic arm: places along its axis, named like the landmarks of a body, so that every region of the viewer exists."""
    along = {"GH": 0.05, "LB2": 0.10, "TS": 0.12, "AI": 0.12, "EJC": 0.15, "WJC": 0.20}
    marks = [{"id": f"{k}_{s}", "plain": k, "side": "", "bone": "arm", "at": [0, y, 0]} for k, y in along.items() for s in "RL"]
    path.write_text(json.dumps({"format": "hgpt.inspection/1", "title": "synthetic arm", "version": "", "approval": "Not approved.", "frames": n, "fps": 20, "pose_of_frame": list(range(n)), "phases": [], "landmarks": marks, "outlines": [], "axes": [],
                                "contacts": [[] for _ in range(n)], "checks": list(checks), "summary": {"fail": 0, "warn": len(checks), "ok": 0, "checks": len(checks), "coverage": "COMPLETE"}}))
    return path


def test_every_finding_opens_with_its_place_in_the_picture_and_leaves_no_layer_on(setup):
    from hgpt_engine.gltf import C
    case, d = setup
    skin = case.stage.positions(5) @ C.T
    row = lambda i, area, **k: {"id": i, "title": i, "level": "warn", "side": "right", "region": "", "frame": 5, "value": 1.0, "unit": "mm", "expected": "", "problem": "", "layer": "", "note": "", "provisional": False,
                                "coverage": {"label": "", "complete": True, "between": 0}, "view": {"area": area, "angle": "front34R"}, **k}
    rows = [row("grip.x", "armpitR", points=[skin[3].tolist()]), row("skin.y", "elbowR", points=skin[:8].tolist()), row("skin.z", "body", points=[skin[-1].tolist()]), row("other", "body")]
    inspection(d / "small.json", case.stage.n, rows)
    r = look(d, str(d / "small.json"))
    assert r["errors"] == [] and r["findings"] == {"tried": 3, "outside": [], "layers_left_on": []}
    fixed = broken(d, "fixed_middle.html", "S.shift = d.map(x => x * k)", "S.shift = null")                     # known-bad: a close-up that ignores where the finding is
    good = (d / "page.html").read_text()
    try:
        (d / "page.html").write_text(fixed.read_text())
        assert {q["id"] for q in look(d, str(d / "small.json"))["findings"]["outside"]} == {"grip.x", "skin.y"}
    finally:
        (d / "page.html").write_text(good)


def test_joint_curves_follow_the_moment_and_the_report_is_saved_without_a_network(setup):
    case, d = setup
    n = case.stage.n
    path = inspection(d / "curves.json", n)
    j = json.loads(path.read_text())
    j["summary"]["fail"] = 1
    j["checks"] = [{"id": "x", "title": "a <b>check</b>", "level": "fail", "side": "right", "frame": 3, "value": 2.5, "unit": "mm", "expected": "2", "problem": "too much", "coverage": {"label": "every frame", "complete": True}, "view": {"area": "body", "angle": "front"}}]
    j["angles"] = [{"id": "bend", "group": "Arm", "title": "Elbow bent", "meaning": "0 = straight", "unit": "\u00b0", "values": {"R": [10.0 * i for i in range(n)], "L": [5.0 * i for i in range(n)]}, "range": {"R": [[0] * n, [30] * n], "L": [[0] * n, [30] * n]}, "range_name": "comfortable range"}]
    path.write_text(json.dumps(j))
    r = subprocess.run(["node", str(HERE / "viewer/check_joints.cjs"), str(d / "page.html"), str(d / "a.glb"), str(path)], check=True, capture_output=True, timeout=100, text=True)
    q = json.loads(r.stdout)
    assert q["errors"] == [] and q["requests"] == [] and q["curves"] == 1
    assert q["at"] == {"2": ["20\u00b0", "10\u00b0"], "2.5": ["25\u00b0", "13\u00b0"]}            # both sides, also between two frames
    assert abs(q["dragged"] - (n - 1) / 2) < 0.2                                             # the middle of the curve is the middle of the exercise
    assert "a &lt;b&gt;check&lt;/b&gt;" in q["report"] and "DRAFT" in q["report"] and "1 failing" in q["report"] and "http" not in q["report"]


# ------------------------------------------------------------------ two exercises, and a reference picture or video
@pytest.fixture(scope="module")
def pair(setup):
    """The same arm in a slower second version; one copy whose points carry no numbers and one with wrong numbers; a picture and a video."""
    import numpy as np
    from PIL import Image

    from test_export import edit
    _, d = setup
    export_case(syn.played_case(d / "pkg2", n=19), d / "b.glb")

    def no_numbers(j, get, put):
        for m in j["meshes"]:
            for p in m["primitives"]:
                p["attributes"].pop("_HGPT_VID", None)

    def wrong_numbers(j, get, put):
        for m in j["meshes"]:
            for p in m["primitives"]:
                if "_HGPT_VID" in p["attributes"]:
                    put(p["attributes"]["_HGPT_VID"], get(p["attributes"]["_HGPT_VID"])[::-1])
    edit(d / "b.glb", d / "none.glb", no_numbers)
    edit(d / "b.glb", d / "wrong.glb", wrong_numbers)
    Image.fromarray((np.indices((64, 48)).sum(0) % 16 * 15).astype(np.uint8)).save(d / "ref.png")
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg and subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=48x64:rate=30:duration=3", "-c:v", "libvpx", str(d / "ref.webm")]).returncode:
        ffmpeg = None

    def run(second, *ref, page="page.html", first="a.glb", marks=("-", "-")):
        r = subprocess.run(["node", str(HERE / "viewer/check_compare.cjs"), str(d / page), str(d / first), str(marks[0]), str(d / second), str(marks[1]), *map(str, ref)], check=True, capture_output=True, text=True, timeout=100)
        return json.loads(r.stdout)
    return run, d, bool(ffmpeg)


def test_two_exercises_side_by_side_wiped_and_laid_over_each_other(pair):
    run, d, video = pair
    r = run("b.glb", d / "ref.png", *([d / "ref.webm"] if video else []))
    m = r["modes"]
    assert r["errors"] == [] and r["requests"] == [] and r["cropped"] == []
    assert r["same_moment"] < 1e-6                                                      # both at the same time of their own clock
    assert m["first_against_second"] > 0.001 and m["wipe_left_is_first"] == 0 and m["wipe_right_is_second"] == 0
    assert m["ghost_against_first"] > 0.001 and m["ghost_against_second"] > 0.001 and min(m["side_left_filled"], m["side_right_filled"], m["back_to_first"]) > 0.02
    assert r["apart"]["shown"] > 1 and abs(r["apart"]["shown"] - r["apart"]["recount"]) < 1e-3
    q = r["picture"]
    assert q["side"]["shown"] and not q["side"]["over_the_model"] and q["over"]["over_the_model"] and 0 < q["over"]["opacity"] < 1 and not q["off"]["shown"] and all(v["whole"] for v in q.values())
    if video:
        assert all(abs(v["shown"] - v["wanted"]) < 0.02 and v["paused"] for v in r["video"])      # stopped: exactly the moment of the exercise
        assert r["video_while_playing"] < 0.25


def test_a_close_up_side_by_side_keeps_to_the_same_region_of_both_figures(pair):
    run, d, _ = pair
    marks, every = (inspection(d / "a_marks.json", 13), inspection(d / "b_marks.json", 19)), {"shoulders", "armpitR", "armpitL", "back", "elbowR", "elbowL", "handR", "handL"}
    q = [run("b.glb", "--parts", "close", marks=marks), run("b.glb", "--parts", "close", marks=(marks[0], "-")), run("b.glb", "--parts", "close")]
    assert [{k: set(v) for k, v in r["close_ups"].items()} for r in q] == [{"first": every, "second": every}, {"first": every, "second": {"handR"}}, {"first": {"handR"}, "second": {"handR"}}]
    assert all(r["errors"] == [] and r["off_centre"] == [] for r in q)                                          # also where one or both figures lack the region: shown whole
    broken(d, "one_camera.html", "R.draw(q, null, camB(), FOV", "R.draw(q, null, S.cam, FOV")                    # known-bad: both halves share the first figure's camera
    assert {(x["figure"], x["area"]) for x in run("b.glb", "--parts", "close", page="one_camera.html", marks=marks)["off_centre"]} == {("second", "handR")}       # nearer to the joint the small arm hardly leaves the middle


def test_no_distance_is_shown_when_the_points_cannot_be_matched(pair):
    run, _, _ = pair
    for name, words in (("none.glb", "does not say which point is which"), ("wrong.glb", "different models")):
        r = run(name)["apart"]
        assert r["shown"] is None and words in r["text"] and words in r["legend"], name
