"""The one command that makes an exercise: order of the steps, going on after a stop, and no mixing of versions. The real tools are replaced by small stand-ins."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import make_exercise as mk  # noqa: E402

STAND_IN = '''
import json, sys
from pathlib import Path
tool, a = Path(__file__).stem, sys.argv[1:]
root = Path(__file__).resolve().parent.parent
open(root / "calls.txt", "a").write(tool + "\\n")
if (root / ("break_" + tool)).exists():
    sys.exit("broken")
if tool == "generate_motion":
    d = Path(a[4]); d.mkdir(); (d / "motion.json").write_text("{}"); [(d / f"hand_{s}.npz").write_text("h") for s in "RL"]
elif tool == "solve_tissue":
    Path(a[5]).write_text("flesh")
elif tool == "even_seams":
    assert "flesh_R" in json.loads(Path(a[0]).read_text())["tissue"]["R"]; Path(a[2]).write_text("even")
elif tool == "build_runtime":
    c = json.loads(Path(a[0]).read_text()); assert "even_" in c["tissue"]["R"]
    if "OTHERS" in a: assert Path(a[1]).read_text() == "played" and Path(c["garments"]).exists()
    Path(a[1]).write_text("played")
elif tool == "fit_garments":
    assert Path(json.loads(Path(a[0]).read_text())["runtime"]).exists(); Path(a[1]).write_text("cloth")
elif tool == "verify":
    Path(a[1]).mkdir(); (Path(a[1]) / "report.json").write_text(json.dumps({"summary": {"fail": 1}})); sys.exit(1)
elif tool in ("export_glb", "phone_copy"):
    Path(a[1]).write_text("glb")
elif tool == "check_export":
    Path(a[2]).mkdir(); (Path(a[2]) / "export.json").write_text("{}")
'''


@pytest.fixture
def shop(tmp_path, monkeypatch):
    t = tmp_path / "engine" / "tools"
    t.mkdir(parents=True)
    for n in ("generate_motion", "solve_tissue", "even_seams", "build_runtime", "fit_garments", "verify", "export_glb", "phone_copy", "check_export"):
        (t / f"{n}.py").write_text(STAND_IN)
    monkeypatch.setattr(mk, "TOOLS", t)
    (tmp_path / "who.json").write_text(json.dumps({"name": "W", "package": "p", "profile": "q", "adapter": "a", "equipment": {}, "garments": True}))
    (tmp_path / "what.json").write_text(json.dumps({"id": "curl", "version": 1, "title": "Curl", "equipment": [{"hand": "R"}]}))
    calls = lambda: (tmp_path / "engine" / "calls.txt").read_text().split()
    return tmp_path, [str(tmp_path / "who.json"), str(tmp_path / "what.json"), str(tmp_path / "out")], calls


def test_all_steps_run_once_in_order_and_failed_checks_do_not_hide_the_file(shop):
    root, a, calls = shop
    assert mk.main(a) == 0
    c = calls()
    assert [x for i, x in enumerate(c) if i == 0 or c[i - 1] != x] == ["generate_motion", "solve_tissue", "even_seams", "build_runtime", "fit_garments", "build_runtime", "verify", "export_glb", "phone_copy", "check_export"]
    assert (root / "out" / "W_curl_phone.glb").exists() and json.loads((root / "out" / "steps.json").read_text())["status"].startswith("DRAFT")
    mk.main(a)
    assert calls() == c                                                                    # nothing is made twice


def test_a_stopped_run_goes_on_and_half_a_result_is_not_taken(shop):
    root, a, calls = shop
    (root / "engine" / "break_even_seams").touch()
    with pytest.raises(SystemExit, match="stopped"):
        mk.main(a)
    (root / "engine" / "break_even_seams").unlink()
    mk.main(a)
    assert calls().count("solve_tissue") == 2 and calls().count("even_seams") == 4


def test_another_exercise_or_character_never_goes_into_the_same_folder(shop):
    root, a, calls = shop
    mk.main([*a, "--until", "movement"])
    d = json.loads(Path(a[1]).read_text())
    Path(a[1]).write_text(json.dumps({**d, "version": 2}))
    with pytest.raises(SystemExit, match="new folder"):
        mk.main(a)
    assert calls() == ["generate_motion"]


def test_one_weight_in_both_hands_and_no_weight_use_no_closed_hands():
    who = {"name": "W", "package": "p", "profile": "q", "adapter": "a", "hands": "H"}
    for ex, want in (({"equipment": [1]}, True), ({"equipment": [1], "hold": {}}, False), ({"equipment": []}, False)):
        step = mk.plan(who, {"id": "x", "version": 1, "title": "x", **ex}, "e.json", "o")[0]
        assert ("--hands" in step[3]) is want
