"""The readable report page repeats the report completely, worst first, and never hides that something was not looked at."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import report_page as rp            # noqa: E402

FULL, PART = {"complete": True, "label": "COMPLETE: 160/160 frames"}, {"complete": False, "label": "SAMPLED: 40/160 frames", "excludes": ["frames 1 to 3"]}


def row(i, level, cov=FULL, **kw):
    return {"id": f"skin.test{i}", "title": f"Check {i} <b>", "level": level, "side": "left", "value": 1234.5 + i, "unit": "mm", "expected": [13.5, 19.9], "frame": 26.5, "problem": f"trouble {i}",
            "layer": "layer 8", "provisional": level == "warn", "coverage": cov, "note": "", "source": "", **kw}


def test_every_check_is_there_worst_first_without_scripts(tmp_path):
    rep = {"label": "Man v9", "status": "DRAFT", "rows": [row(1, "ok"), row(2, "warn"), row(3, "fail"), row(4, "ok")]}
    (tmp_path / "r.json").write_text(json.dumps(rep))
    rp.main([str(tmp_path / "p.html"), str(tmp_path / "r.json"), "--title", "A & B"])
    t = (tmp_path / "p.html").read_text()
    assert "<script" not in t.lower() and "A &amp; B" in t and "<b>," not in t and "Check 3 &lt;b&gt;" in t
    assert "4 checks: 2 in order, 1 warnings, 1 fail." in t and "Every check looked at everything it names." in t
    at = [t.index(f"Check {i} ") for i in (3, 2, 1, 4)]
    assert at == sorted(at)
    assert "13.5 to 19.9" in t and "26.5" in t and "trouble 3" in t and "trouble 1" not in t and t.count("our own judgement") == 1


def test_a_sampled_check_is_named_as_such():
    t = rp.page([{"model": "m", "version": "v", "rows": [row(1, "ok"), row(2, "ok", PART)]}], "x")
    assert "NOT everything was looked at." in t and "SAMPLED: 40/160 frames" in t and "left out: frames 1 to 3" in t and "Every check looked at everything" not in t


def test_only_the_chosen_parts_are_counted():
    rows = [row(1, "ok"), {**row(2, "fail"), "id": "armpit.web"}]
    assert "1 checks: 1 in order, 0 warnings, 0 fail." in rp.page([{"rows": rows}], "x", ["skin"])
