"""The register of rules: every rule names real code, real tests and real sources."""
import json
import subprocess
import sys
from pathlib import Path

from hgpt_engine.reference import load_evidence

ROOT = Path(__file__).resolve().parent.parent
REG = json.loads((ROOT / "data" / "rule_register_v1.json").read_text())


def test_every_rule_names_code_and_tests_that_exist():
    ids = [r["id"] for r in REG["rules"]]
    assert len(set(ids)) == len(ids)
    for r in REG["rules"]:
        assert r["where"] and r["tests"], r["id"]
        assert all((ROOT / "hgpt_engine" / f"{m}.py").exists() for m in r["where"]), r["id"]
        assert all((ROOT / "tests" / f"{t}.py").exists() for t in r["tests"]), r["id"]


def test_what_is_called_published_has_a_source_on_file():
    known = {q["id"] for q in load_evidence()["records"]}
    for r in REG["rules"]:
        assert set(r["sources"]) <= known, r["id"]
        assert r["basis"] in ("published", "definition", "assumption") and (r["basis"] != "published" or r["sources"]), r["id"]
    for c in REG["conflicts"]:
        assert set(c["evidence"]) <= known


def test_a_conflict_without_evidence_is_never_called_decided():
    for c in REG["conflicts"]:
        assert c["status"] == "decided" and c["evidence"] or c["status"].startswith("open"), c["id"]


def test_the_document_is_current():
    assert subprocess.run([sys.executable, str(ROOT / "tools" / "rule_table.py"), "--check"]).returncode == 0


def test_every_rule_taken_over_points_to_one_of_ours():
    d = json.loads((ROOT / "data" / "rule_register_v1.json").read_text())
    ours, rows = {r["id"] for r in d["rules"]}, d["taken_over"]["rules"]
    assert len({r["their_rule"] for r in rows}) == len(rows) == 54
    for r in rows:
        assert (r["our_rule"] in ours) if r["result"] in ("adopted", "same as ours", "see the conflicts") else r["note"] or r["result"] == "facts of one model", r["their_rule"]
