"""The comparison tables must say exactly what the reports say (made-up reports)."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("compare_versions", ROOT / "tools" / "compare_versions.py")
cv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cv)


def row(i, side, level, value, unit="mm", complete=True, **k):
    return {"id": i, "title": k.pop("title", f"Title of {i}"), "side": side, "region": "elbow", "level": level, "value": value, "unit": unit, "expected": k.pop("expected", "up to 2"), "frame": 7.0,
            "layer": "" if level == "ok" else "elbow solver", "provisional": False, "problem": "it is off", "source": "", "coverage": {"complete": complete}, "highlight": {"points": [[1.25, 2.5, 3.75]]}, **k}


def report(folder, rows, radius=0.016, complete=True):
    folder.mkdir()
    count = {k: sum(r["level"] == k for r in rows) for k in ("ok", "warn", "fail")}
    q = {"label": folder.name, "summary": {**count, "checks": len(rows), "coverage": "COMPLETE" if complete else "INCOMPLETE"}, "rows": rows, "equipment_dimensions": {"R": {"handle_radius": radius, "plate_radius": folder.name}}}
    (folder / "report.json").write_text(json.dumps(q))
    (folder / "skeleton.json").write_text(json.dumps({"rows": rows}))
    return folder


DOC = "# A\n<!-- table: elbow -->\nold 99.9\n<!-- end of table -->\ntext stays\n<!-- table: failures -->\n<!-- end of table -->\n<!-- table: totals -->\n<!-- end of table -->\n"


def run(tmp_path, a, b, doc=DOC, **k):
    f = tmp_path / "doc.md"
    f.write_text(doc)
    cv.main(["--report", f"Old={a}", "--report", f"New={b}", "--fill", str(f), "--new", "New", "--json", str(tmp_path / "all.json")])
    return f.read_text()


def test_tables_say_what_the_reports_say(tmp_path):
    a = report(tmp_path / "a", [row("elbow.sideways", "right", "fail", 22.391), row("elbow.sideways", "left", "warn", -3.456)])
    b = report(tmp_path / "b", [row("elbow.sideways", "right", "ok", 0.0004), row("elbow.sideways", "left", "ok", 0.0), row("elbow.plane_smooth", "both", "fail", 1234.5, unit="points")])
    t = run(tmp_path, a, b)
    assert "| **22.4** / *−3.46* | 0 |" in t, "right first, bold for a failure, slanted for a warning, one value when both sides are alike"
    assert "| Title of elbow.plane_smooth (points) | up to 2 | – | **1,234** |" in t or "**1,235**" in t
    assert "old 99.9" not in t and "text stays" in t
    assert "| New | Title of elbow.plane_smooth: it is off | both | elbow | 7 |" in t and "\n| Old |" not in t, "every failure of the new version is listed, the old ones are not"
    assert "0 / 1 / 1" in t and "2 / 0 / 1" in t


def test_what_became_of_every_check_and_everything_that_got_worse(tmp_path):
    a = report(tmp_path / "a", [row("skin.stretch.arm", "right", "fail", 9.0), row("skin.stretch.arm", "left", "warn", 1.7), row("elbow.sideways", "both", "ok", 0.5), row("scapula.off_ribs", "both", "ok", 1.0)])
    b = report(tmp_path / "b", [row("skin.stretch.arm", "right", "ok", 1.1), row("skin.stretch.arm", "left", "fail", 2.5), row("elbow.sideways", "both", "warn", 3.0), row("muscle.pull", "both", "ok", 1.0)])
    f = tmp_path / "doc.md"
    f.write_text("<!-- table: change -->\n<!-- end of table -->\n<!-- table: worse -->\n<!-- end of table -->\n")
    cv.main(["--report", f"Old={a}", "--report", f"New={b}", "--fill", str(f), "--pair", "Old>New"])
    t = f.read_text()
    assert "| Old → New | failed: 1 | 1 | 0 | 0 |" in t and "| Old → New | warning: 1 | 0 | 0 | 1 |" in t and "| Old → New | in order: 1 | 0 | 1 | 0 |" in t
    assert "only in one of the two: 1 old, 1 new" in t
    assert t.count("| Old → New | Title of") == 2, "both checks that got worse are listed, the improved one is not"
    assert "| left | elbow | *1.70* | **2.50** |" in t


def test_a_range_that_depends_on_the_pose_is_shown_with_every_value(tmp_path):
    a = report(tmp_path / "a", [row("reference.ST_upward_rotation", "right", "warn", 15.1, unit="deg", expected=[17.0, 25.1]), row("reference.ST_upward_rotation", "left", "ok", 18.3, unit="deg", expected=[-0.9, 25.1])])
    b = report(tmp_path / "b", [row("reference.ST_upward_rotation", "both", "ok", 15.2, unit="deg", expected=[13.6, 20.1])])
    t = run(tmp_path, a, b, doc="<!-- table: published -->\n<!-- end of table -->\n")
    assert "| range in brackets | *15.1* (17.0 to 25.1) / 18.3 (−0.9 to 25.1) | 15.2 (13.6 to 20.1) |" in t


def test_the_published_file_holds_no_coordinates(tmp_path):
    a = report(tmp_path / "a", [row("elbow.sideways", "both", "ok", 1.0)])
    b = report(tmp_path / "b", [row("elbow.sideways", "both", "fail", 3.0)])
    run(tmp_path, a, b)
    text = (tmp_path / "all.json").read_text()
    j = json.loads(text)
    assert "highlight" not in text and "3.75" not in text and str(tmp_path) not in text
    assert j["versions"]["New"]["rows"][0]["value"] == 3.0 and j["versions"]["New"]["summary"]["fail"] == 1


def test_a_sampled_report_is_shown_as_a_sample(tmp_path):
    a = report(tmp_path / "a", [row("elbow.sideways", "both", "ok", 1.0)])
    b = report(tmp_path / "b", [row("elbow.sideways", "both", "ok", 1.0, complete=False)], complete=False)
    assert "| looked at | everything | **a sample only** |" in run(tmp_path, a, b)


def test_different_dumbbells_and_unknown_tables_are_refused(tmp_path):
    a = report(tmp_path / "a", [row("elbow.sideways", "both", "ok", 1.0)])
    with pytest.raises(SystemExit, match="same dumbbells"):
        run(tmp_path, a, report(tmp_path / "b", [row("elbow.sideways", "both", "ok", 1.0)], radius=0.02))
    with pytest.raises(SystemExit, match="unknown table"):
        run(tmp_path, a, report(tmp_path / "c", [row("elbow.sideways", "both", "ok", 1.0)]), doc="<!-- table: elbows -->\n<!-- end of table -->")


def test_every_check_of_the_reports_can_be_reached_by_a_table():
    """No table asks for a check that does not exist any more (names are written down in the source of the checks)."""
    source = "".join(p.read_text() for p in (ROOT / "hgpt_engine").glob("*_checks.py")) + (ROOT / "hgpt_engine" / "axilla.py").read_text() + (ROOT / "hgpt_engine" / "reference.py").read_text()
    for ids in cv.TABLES.values():
        for i in ids:
            head, _, tail = i.partition(".")
            assert f'"{i}"' in source or f'f"{head}.' in source or f'"{tail}"' in source or f"{head}.{tail.split('.')[0]}" in source, i


def test_small_differences_of_the_file_are_written_out_and_the_largest_counts(tmp_path):
    """A skin that is 0.0746 mm off must not read as 0, and a sample must not read as everything."""
    a, b = report(tmp_path / "a", [row("elbow.sideways", "both", "ok", 0.5)]), report(tmp_path / "b", [row("elbow.sideways", "both", "ok", 0.4)])
    place = lambda r, where: {**r, "region": where}
    rows = [place(row("export.positions", "both", "ok", v, expected="up to 1"), w) for v, w in ((0.0746, "whole body"), (0.0007, "shoes"), (0.0215, "clothing"))]
    rows += [row("export.normals", "both", "ok", 0.3613, unit="deg", expected="up to 3"), row("export.joints", "both", "warn", 0.2), row("export.vertex_map", "both", "ok", 113350.0)]
    for part, cover in (("export", "COMPLETE"), ("viewer", "INCOMPLETE")):
        (b / f"{part}.json").write_text(json.dumps({"summary": {"ok": 5, "warn": 1, "fail": 0, "checks": 6, "coverage": cover}, "rows": rows}))
    t = run(tmp_path, a, b, "<!-- table: playback -->\n<!-- end of table -->\n")
    assert "| New | the file and the source | 5 / 1 / 0 | 0.0746 | 0.0215 | 0.36 | 0.2000 | – | everything |" in t
    assert "| New | the viewer and the source | 5 / 1 / 0 | 0.0746 | 0.0215 | 0.36 | 0.2000 | – | **a sample only** |" in t
    assert "| Old |" not in t and "| *up to 1* | *up to 1* | *up to 3* |" in t
    assert json.loads((tmp_path / "all.json").read_text())["versions"]["New"]["playback"]["export"]["skin"]["value"] == 0.0746
