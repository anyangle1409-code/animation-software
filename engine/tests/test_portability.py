"""What each part needs is checked, not promised: Blender only in its own tools, scipy only for authoring, nothing but numpy for the rest."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import dependency_map as dm  # noqa: E402

BLENDER = {"bpy", "bmesh", "mathutils"}


def test_every_part_is_listed_exactly_once():
    mods = [m for _, a, _ in dm.STAGES.values() for m in a]
    tools = [t for _, _, a in dm.STAGES.values() for t in a]
    assert sorted(mods) == sorted(dm.modules())
    assert sorted(tools) == sorted(set(dm.tools()) - {"dependency_map"})


def test_the_engine_itself_never_needs_blender():
    for n, p in dm.modules().items():
        top, late, _ = dm.imports(p)
        assert not (top | late) & BLENDER, n
        assert top <= {"numpy"}, f"{n} cannot be loaded with numpy alone: {top}"
    with_blender = {n for n, p in dm.tools().items() if (dm.imports(p)[0] | dm.imports(p)[1]) & BLENDER}
    assert with_blender == set(dm.STAGES["Blender only"][2]) | {"compare_shading"}


def test_playback_needs_numpy_only():
    top, late = dm.needs(dm.STAGES["Runtime playback"][1], {n: dm.imports(p) for n, p in dm.modules().items()})
    assert top | late == {"numpy"}


NUMPY_ALONE = """
import sys
for n in ("scipy", "bpy", "mathutils", "bmesh", "PIL"):
    sys.modules[n] = None                                      # an import of it now fails
import importlib
sys.path[:0] = [{root!r}, {root!r} + "/tests"]
for n in {mods!r}:
    importlib.import_module("hgpt_engine." + n)
import synthetic
from hgpt_engine.adapter import thorax_of
from hgpt_engine.arm import ArmChain
from hgpt_engine.girdle import GirdleSolver
from hgpt_engine.press import ExerciseGenerator2, load_definition
sk = synthetic.calibrated()
d = load_definition({root!r} + "/exercises/standing_dumbbell_shoulder_press_v2.json")
m = ExerciseGenerator2(sk, d, ArmChain(sk, GirdleSolver(sk, thorax_of(sk)))).generate()
print("frames", len(m["frames"]))
"""


def test_an_exercise_is_generated_with_numpy_alone():
    """No scipy, no Blender, no picture library: every module loads and the shoulder press is generated."""
    r = subprocess.run([sys.executable, "-c", NUMPY_ALONE.format(root=str(ROOT), mods=sorted(dm.modules()))], capture_output=True, text=True, timeout=110)
    assert r.returncode == 0, r.stderr[-800:]
    assert r.stdout.strip() == "frames 160"


def test_results_are_the_same_where_a_computer_cannot_share_work(monkeypatch):
    """Windows cannot copy a running program: the pieces are then done one after the other, with the same results."""
    import numpy as np
    import synthetic
    from hgpt_engine import mesh_checks as mc
    from hgpt_engine import parallel
    P, T = synthetic.tube()
    ctx = mc.SurfaceContext(P, T, synthetic.edges_of(T), None, "tube")
    move = lambda t: P * [1, 1, 1 + 0.02 * t]
    got = []
    for share in (True, False):
        monkeypatch.setattr(parallel, "can_share", lambda: share)
        with parallel.Workers(3) as w:
            assert (w.pool is not None) == share and list(w.map(abs, [-3, 2, -1])) == [3, 2, 1]
        rec, n = mc.measure_series(ctx, move, [0, 1, 2, 3, 4, 2], workers=3)
        got.append((n, [r["stretch"]["max"] if isinstance(r.get("stretch"), dict) else r for r in rec]))
    assert got[0][0] == got[1][0] == 5
    np.testing.assert_equal(got[0][1], got[1][1])


def test_the_table_in_the_document_is_current():
    assert dm.main(["--check"]) == 0, "run tools/dependency_map.py"


def test_the_list_of_sources_in_the_document_is_current():
    sys.path.insert(0, str(ROOT / "tools"))
    import evidence_table
    assert evidence_table.main(["--check"]) == 0, "run tools/evidence_table.py"


def test_every_test_named_in_the_documents_exists():
    named = {m for f in [ROOT / "README.md", *(ROOT / "docs").glob("*.md")] for m in re.findall(r"`(test_\w+)::(test_\w+)`", f.read_text())}
    assert len(named) >= 30
    missing = [f"{f}::{n}" for f, n in sorted(named) if not (ROOT / "tests" / f"{f}.py").exists() or not re.search(rf"^\s*def {n}\(", (ROOT / "tests" / f"{f}.py").read_text(), re.M)]
    assert missing == []


def test_the_viewer_page_contains_no_way_out():
    t = (ROOT / "viewer" / "hgpt_viewer.html").read_text()
    for bad in (r"https?://(?!www\.w3\.org/)", r"\bfetch\s*\(", r"XMLHttpRequest", r"WebSocket", r"sendBeacon", r"<script[^>]+src", r"<link\b", r"@import", r"\bimport\s*\("):
        assert not re.search(bad, t), bad
