"""Import the files of the earlier shoulder investigation ("a41"), if and when they are supplied. See docs/A41_IMPORT.md.

    python3 tools/import_a41.py --list                                   what is needed, in which format
    python3 tools/import_a41.py FOLDER [--out DIR]                       what is there, what is missing
    python3 tools/import_a41.py FOLDER --template MAPPING.json           writes an empty mapping to fill in
    python3 tools/import_a41.py FOLDER --mapping MAPPING.json --out DIR  reads the rule table through the mapping

With ``--mapping`` the output is ``a41_rules.json`` and, for a table that guides the motion, ``girdle_prior_a41.json`` for
``tools/generate_motion.py --prior``. For a table that judges, add ``--motion MOTION.json --profile PROFILE.json`` to compare a motion with it.
Python files are parsed, never run. Nothing is overwritten.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import a41                                       # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"


def write(path, data):
    p = Path(path)
    if p.exists():
        raise SystemExit(f"{p} exists already; choose another name")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1))
    print("wrote", p)


def show_needed():
    for q in a41.ITEMS:
        print(f"{q['file']}\n   what it is:  {q['purpose']}\n   used for:    {q['use']}\n   format:      {q['format']}\n   must state:  " + "; ".join(q["needs"]))


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    if "--list" in a or not a:
        return show_needed()
    folder = Path(a[0])
    if not folder.is_dir():
        raise SystemExit(f"{folder} is not a folder")
    if "template" in opt:
        return write(opt["template"], a41.template())
    inv = a41.inventory(folder)
    for q in inv:
        print(("found    " if q["found"] else "MISSING  ") + q["file"])
        for p in q["problems"] if q["found"] else ["needed: " + q["format"]]:
            print("         " + p)
    n = sum(q["found"] for q in inv)
    print(f"{n} of {len(inv)} files found")
    if "mapping" not in opt:
        if "out" in opt:
            write(Path(opt["out"]) / "a41_inventory.json", inv)
        return
    if "out" not in opt:
        raise SystemExit("--mapping needs --out DIR")
    out = Path(opt["out"])
    try:
        rules = a41.normalise(folder, json.loads(Path(opt["mapping"]).read_text()))
        guide = a41.as_prior(rules, json.loads((DATA / "girdle_prior_v2.json").read_text()), json.loads((DATA / "evidence_v1.json").read_text())) if rules["role"] == "generator" else None
    except a41.ImportProblem as e:
        raise SystemExit(f"not imported: {e}") from None
    write(out / "a41_rules.json", rules)
    if guide:
        write(out / "girdle_prior_a41.json", guide)
        if guide["origin_not_stated"]:
            print("note: the origin of these rules is not stated, so the reference check may not be independent of them:", ", ".join(guide["origin_not_stated"]))
        if guide["not_used"]:
            print("note: not used, because the engine finds these angles from contact with the ribs:", ", ".join(guide["not_used"]))
    elif "motion" in opt and "profile" in opt:
        from hgpt_engine import reference
        from hgpt_engine.skeleton import Skeleton
        from hgpt_engine.skeleton_checks import motion_bases
        sk = Skeleton.from_profile(opt["profile"])
        rows = a41.compare_curves(rules, reference.girdle_series(sk, [sk.fk(b) for b in motion_bases(json.loads(Path(opt["motion"]).read_text()))]))
        write(out / "a41_comparison.json", rows)
        for r in rows:
            print(f"{r['quantity']:24s} {r['side']}  " + ("no frame inside the table" if "frame" not in r else f"largest difference {r['difference']:+.1f} deg at frame {r['frame']} ({'no deviation stated, information only' if r['inside'] is None else 'inside its band' if r['inside'] else 'OUTSIDE its band'})"))


if __name__ == "__main__":
    main(sys.argv[1:])
