"""The real viewer page in a real (headless) browser. Skipped where Node or Playwright is missing; the viewer itself needs neither.

Known-good: the page shows exactly what the engine meant, at every frame and between frames, crops nothing and asks no network for
anything. Known-bad: a page that jumps between frames, a page that turns the light directions wrongly, and a camera that stands too close.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

import synthetic as syn

pytest.importorskip("scipy")
from hgpt_engine.export import export_case                    # noqa: E402
from hgpt_engine.export_checks import check_export            # noqa: E402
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


def broken(d, name, old, new):
    t = (d / "page.html").read_text()
    assert t.count(old) == 1, old
    (d / name).write_text(t.replace(old, new))
    return d / name


def test_a_viewer_that_jumps_from_frame_to_frame_is_caught(setup):
    case, d = setup
    old = "const u = n === 1 ? 0 : Math.min(Math.max((t - ts[lo]) / (ts[hi] - ts[lo]), 0), 1)"
    lv, _ = levels(case, d, broken(d, "steps.html", old, "const u = 0"), "steps")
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
