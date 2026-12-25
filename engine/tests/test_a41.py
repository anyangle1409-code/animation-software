"""Import interface for the earlier shoulder investigation. All numbers in these files are made up for the tests."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hgpt_engine import a41  # noqa: E402

BASE = json.loads((ROOT / "data" / "girdle_prior_v2.json").read_text())
EVIDENCE = json.loads((ROOT / "data" / "evidence_v1.json").read_text())


@pytest.fixture
def folder(tmp_path):
    f = tmp_path / "a41"
    f.mkdir()
    (f / "girdle_rule_table_v1.json").write_text(json.dumps({"made_up": True, "elev": [20, 60, 100, 140], "scapula": {"up": [-5.0, 0.0, 15.0, 30.0]}, "clav": {"back_rad": [0.0, 0.05, 0.1, 0.15]}}))
    (f / "girdle_rules_v1.py").write_text('"""Made-up example."""\nELEV_DEG = [0.0, 1.0, 2.0, 3.0]\nLIMIT = 3 * 4\ndef rule(x):\n    raise SystemExit("must never run")\nopen("ran.txt", "w").write("ran")\n')
    return f


def mapping(**change):
    r = {"quantity": "ST_upward_rotation", "path": "scapula.up", "unit": "deg", "sign": 1, "angle_type": "absolute", "convention": "ISB YXZ", "rest_value_deg": -5.0, "source": "made up", "derived_from": []}
    r.update(change)
    return {"format": "hgpt.a41_mapping/1", "role": "generator", "table_file": "girdle_rule_table_v1.json",
            "independent": {"path": "elev", "unit": "deg", "quantity": "humerothoracic_elevation", "zero": "arm along the trunk", "plane": "scapular plane"}, "rules": [r]}


def test_what_is_missing_is_said_file_by_file(folder):
    inv = {q["file"]: q for q in a41.inventory(folder)}
    assert len(inv) == 7 and inv["girdle_rule_table_v1.json"]["found"]
    for f in ("male_model_offsets_v1.py", "a41_landmarks.json", "a41_calibration.json", "a41_movement.csv", "a41_deformation.csv"):
        assert not inv[f]["found"] and inv[f]["needs"] and inv[f]["format"]


def test_python_files_are_read_but_never_run(folder, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    q = next(q for q in a41.inventory(folder) if q["key"] == "rules_code")
    assert q["constants"] == {"ELEV_DEG": "list of 4 numbers"} and q["computed"] == ["LIMIT"] and q["functions"] == ["rule"]
    assert not (tmp_path / "ran.txt").exists() and "transcribe" in q["problems"][0]


def test_absolute_angles_become_changes_from_rest(folder):
    r = a41.normalise(folder, mapping())
    assert r["status"] == "IMPORTED_UNVERIFIED" and r["rules"][0]["value"] == [0, 5, 20, 35]
    rad = a41.normalise(folder, mapping(quantity="SC_retraction", path="clav.back_rad", unit="rad", sign=-1, angle_type="change_from_rest"))
    assert np.allclose(rad["rules"][0]["value"], -np.degrees([0, .05, .1, .15]), atol=1e-3)


@pytest.mark.parametrize("change,word", [
    ({"unit": None}, "unit"), ({"convention": ""}, "convention"), ({"source": ""}, "source"), ({"angle_type": "degrees"}, "angle type"), ({"rest_value_deg": None}, "arm hanging"),
    ({"angle_type": "rate"}, "rate"), ({"angle_type": "change_from_rack"}, "rack"), ({"path": "scapula.down"}, "does not exist"), ({"path": "girdle_rules_v1.py:LIMIT"}, "does not exist"),
    ({"unit": "rad"}, "above 180"), ({"quantity": "shrug"}, "unknown quantity"), ({"sd_deg": -1}, "deviation")])
def test_nothing_is_assumed(folder, change, word):
    with pytest.raises(a41.ImportProblem, match=word):
        a41.normalise(folder, mapping(**change))


def test_elevations_must_increase_and_role_must_be_one(folder):
    m = mapping()
    m["role"] = "both"
    with pytest.raises(a41.ImportProblem, match="not both"):
        a41.normalise(folder, m)
    m = mapping()
    m["independent"]["path"] = "scapula"
    (folder / "girdle_rule_table_v1.json").write_text(json.dumps({"scapula": [20, 60, 60, 80]}))
    with pytest.raises(a41.ImportProblem, match="increasing"):
        a41.normalise(folder, m)


def test_a_judging_study_cannot_guide_as_well(folder):
    judge = next(r["id"] for r in EVIDENCE["records"] if r["role"].startswith("validator"))
    with pytest.raises(a41.ImportProblem, match="judges the motion"):
        a41.as_prior(a41.normalise(folder, mapping(derived_from=[judge])), BASE, EVIDENCE)
    g = a41.as_prior(a41.normalise(folder, mapping(derived_from=None)), BASE, EVIDENCE)
    assert g["origin_not_stated"] == ["ST_upward_rotation"], "an unknown origin is recorded, not hidden"
    v = a41.normalise(folder, {**mapping(), "role": "validator"})
    with pytest.raises(a41.ImportProblem, match="yardstick"):
        a41.as_prior(v, BASE, EVIDENCE)
    with pytest.raises(a41.ImportProblem, match="cannot judge"):
        a41.compare_curves(a41.normalise(folder, mapping()), {})


def test_an_imported_guide_steers_the_solver(folder):
    from hgpt_engine.girdle import GirdleSolver
    g = GirdleSolver.__new__(GirdleSolver)
    g.side = {"R": {"elev_rest": 20.0}}
    g.prior = BASE
    own = {e: g.prior_at("R", e) for e in (20, 60, 100, 140, 165)}
    g.prior = a41.as_prior(a41.normalise(folder, mapping()), BASE, EVIDENCE)
    new = {e: g.prior_at("R", e) for e in own}
    assert [round(float(new[e][3]), 6) for e in (20, 60, 100, 140)] == [0, 5, 20, 35], "inside the table: its values"
    assert new[165][3] == pytest.approx(35 + own[165][3] - own[140][3]), "beyond its end the engine's own curve goes on without a step"
    for e in own:
        assert np.allclose(np.delete(new[e], 3), np.delete(own[e], 3)), "angles that were not imported stay as they are"


def test_angles_found_from_contact_are_never_looked_up(folder):
    g = a41.as_prior(a41.normalise(folder, mapping(quantity="ST_posterior_tilt")), BASE, EVIDENCE)
    assert g["not_used"] == ["ST_posterior_tilt"] and not g["table"]


def test_a_yardstick_needs_a_deviation_to_pass_or_fail(folder):
    frames = [{"HT_elevation": e, "ST_upward_rotation": v} for e, v in ((25, 1.0), (100, 18.0), (140, 25.0), (170, 60.0))]
    series = {"R": {"rest_elevation": 20.0, "frames": frames}}
    row = a41.compare_curves(a41.normalise(folder, {**mapping(), "role": "validator"}), series)[0]
    assert (row["frame"], row["difference"], row["inside"]) == (2, -10.0, None) and row["frames_outside_table"] == 2
    row = a41.compare_curves(a41.normalise(folder, {**mapping(sd_deg=4), "role": "validator"}), series)[0]
    assert row["inside"] is False and row["band"] == 8


def test_results_of_another_model_version_are_not_compared(tmp_path):
    mark = [{"name": "AC", "side": "right", "armature_m": [0.1, 0.0, 1.0], "definition": "made up"}, {"name": "XY", "side": "left"}]
    ours = {"AC_R": [0.1, 0.0, 1.01]}
    assert not a41.compare_offsets(mark, ours, "a" * 64, "b" * 64)["comparable"] and not a41.compare_offsets(mark, ours, "", "b" * 64)["comparable"]
    c = a41.compare_offsets(mark, ours, "a" * 64, "a" * 64)
    assert c["rows"][0]["distance_mm"] == 10.0 and c["rows"][1]["distance_mm"] is None
    f = tmp_path / "a41_movement.csv"
    f.write_text("model_sha256,motion,frame,fps,side,quantity,value,unit,angle_type,convention\n" + "a,m,3,30,R,GH,100,deg,absolute,ISB\nb,m,3,30,R,GH,100,deg,absolute,ISB\na,m,4,30,R,GH,100,deg,absolute,ISB\na,m,3,30,R,GH,100,,absolute,ISB\n")
    r = a41.compare_measurements(f, {("GH", "R", 3): 97.5}, "a")
    assert [q["comparable"] for q in r] == [True, False, False, False] and r[0]["difference"] == -2.5
    assert "another version" in r[1]["why"] and "no value" in r[2]["why"] and "unit" in r[3]["why"]


def test_tool(folder, tmp_path):
    run = lambda *a: subprocess.run([sys.executable, str(ROOT / "tools" / "import_a41.py"), *map(str, a)], capture_output=True, text=True)
    t = run("--list").stdout
    assert all(q["file"] in t for q in a41.ITEMS)
    doc = (ROOT / "docs" / "A41_IMPORT.md").read_text()
    assert all(f"`{q['file']}`" in doc for q in a41.ITEMS), "the document lists the same files"
    assert "2 of 7 files found" in run(folder).stdout
    m = tmp_path / "m.json"
    assert run(folder, "--template", m).returncode == 0 and json.loads(m.read_text()) == a41.template()
    r = run(folder, "--mapping", m, "--out", tmp_path / "o")
    assert r.returncode and "not imported: state the role" in r.stderr, "an unfilled template is refused"
    m.write_text(json.dumps(mapping()))
    r = run(folder, "--mapping", m, "--out", tmp_path / "o")
    assert r.returncode == 0 and json.loads((tmp_path / "o" / "girdle_prior_a41.json").read_text())["status"] == "IMPORTED_UNVERIFIED"
    assert run(folder, "--mapping", m, "--out", tmp_path / "o").returncode, "nothing is overwritten"


# ------------------------------------------------------------------ a second set with its own file names
@pytest.fixture
def second(tmp_path):
    f = tmp_path / "a42"
    f.mkdir()
    (f / "rules_of_november.json").write_text(json.dumps({"elev": [20, 60, 100, 150], "scapula": {"up": [-5.0, 2.0, 18.0, 32.0]}, "tilt": [0, 1, 2, 3]}))
    (f / a41.MANIFEST).write_text(json.dumps({"format": "hgpt.rule_set/1", "name": "a42", "follows": "a41", "files": {"rule_table": "rules_of_november.json"}}))
    return f


def test_a_later_set_brings_its_own_file_names_and_is_compared_with_the_first(folder, second):
    inv = {q["key"]: q for q in a41.inventory(second)}
    assert inv["rule_table"]["found"] and inv["rule_table"]["file"] == "rules_of_november.json" and not inv["rules_code"]["found"]
    m = mapping()
    m["table_file"] = "rules_of_november.json"
    m["rules"].append({**m["rules"][0], "quantity": "ST_posterior_tilt", "path": "tilt", "angle_type": "change_from_rest"})
    new, old = a41.normalise(second, m), a41.normalise(folder, mapping())
    assert (old["set"], new["set"], new["follows"]) == ("a41", "a42", "a41")
    assert a41.as_prior(new, BASE, EVIDENCE)["id"] == "a42_rule_table_v1"
    d = {r["quantity"]: r for r in a41.compare_sets(old, new)}
    assert d["ST_posterior_tilt"]["only_in"] == "a42"
    r = d["ST_upward_rotation"]
    assert r["compared_deg"] == [20, 140] and r["at_deg"] == 100 and r["largest_difference"] == 3.0 and r["changed"] == []
    with pytest.raises(a41.ImportProblem, match="differently"):
        a41.compare_sets(old, {**new, "independent": {**new["independent"], "zero": "arm hanging"}})


def test_a_manifest_that_names_nonsense_is_refused(second):
    for bad, word in (({"format": "hgpt.rule_set/1", "name": ""}, "name"), ({"format": "x", "name": "a42"}, "format"), ({"format": "hgpt.rule_set/1", "name": "a42", "files": {"magic": "x"}}, "unknown parts")):
        (second / a41.MANIFEST).write_text(json.dumps(bad))
        with pytest.raises(a41.ImportProblem, match=word):
            a41.inventory(second)


def test_the_tool_reads_a_later_set(folder, second, tmp_path):
    run = lambda *a: subprocess.run([sys.executable, str(ROOT / "tools" / "import_a41.py"), *map(str, a)], capture_output=True, text=True)
    m = mapping()
    (tmp_path / "m1.json").write_text(json.dumps(m))
    (tmp_path / "m2.json").write_text(json.dumps({**m, "table_file": "rules_of_november.json"}))
    for f, q in ((folder, "m1.json"), (second, "m2.json")):
        r = run(f, "--mapping", tmp_path / q, "--out", tmp_path / "out")
        assert r.returncode == 0, r.stderr
    assert (tmp_path / "out" / "a42_rules.json").exists() and (tmp_path / "out" / "girdle_prior_a42.json").exists()
    r = run("--compare", tmp_path / "out" / "a41_rules.json", tmp_path / "out" / "a42_rules.json")
    assert r.returncode == 0 and "+3.0 deg at 100 deg" in r.stdout
