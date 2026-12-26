"""Import the movement rules of the other investigation ("a41", "a42", ...), if and when they are supplied. See docs/A41_IMPORT.md.

    python3 tools/import_a41.py --list                                   what is needed, in which format
    python3 tools/import_a41.py FOLDER [--out DIR]                       what is there, what is missing
    python3 tools/import_a41.py FOLDER --template MAPPING.json           writes an empty mapping to fill in
    python3 tools/import_a41.py FOLDER --mapping MAPPING.json --out DIR  reads the rule table through the mapping
    python3 tools/import_a41.py FOLDER --names a42                       writes hgpt_import.json into the folder: which file plays which part in this set
    python3 tools/import_a41.py --compare OLD_rules.json NEW_rules.json  what one imported set changes against another

With ``--mapping`` the output is ``<set>_rules.json`` and, for a table that guides the motion, ``girdle_prior_<set>.json`` for
``tools/generate_motion.py --prior``. For a table that judges, add ``--motion MOTION.json --profile PROFILE.json`` to compare a motion with it.
Python files are parsed, never run. Nothing is overwritten.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import a41                                       # noqa: E402
from hgpt_engine.reference import load_evidence                   # noqa: E402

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
    if a[0] == "--compare":
        try:
            rows = a41.compare_sets(*(json.loads(Path(p).read_text()) for p in a[1:3]))
        except a41.ImportProblem as e:
            raise SystemExit(f"not compared: {e}") from None
        for r in rows:
            print(f"{r['quantity']:24s} " + (f"only in {r['only_in']}" if r["only_in"] else "no common elevations" if r["compared_deg"] is None else
                                             f"largest difference {r['largest_difference']:+.1f} deg at {r['at_deg']:g} deg, mean {r['mean_difference']:+.1f}") + (f"; also changed: {', '.join(r['changed'])}" if r.get("changed") else ""))
        return
    folder = Path(a[0])
    if not folder.is_dir():
        raise SystemExit(f"{folder} is not a folder")
    if "template" in opt:
        return write(opt["template"], a41.template())
    if "names" in opt:
        return write(folder / a41.MANIFEST, a41.manifest_template(opt["names"]))
    try:
        inv, name = a41.inventory(folder), a41.manifest(folder)["name"]
    except a41.ImportProblem as e:
        raise SystemExit(f"not imported: {e}") from None
    for q in inv:
        print(("found    " if q["found"] else "MISSING  ") + q["file"])
        for p in q["problems"] if q["found"] else ["needed: " + q["format"]]:
            print("         " + p)
    n = sum(q["found"] for q in inv)
    print(f"{n} of {len(inv)} files found")
    if "mapping" not in opt:
        if "out" in opt:
            write(Path(opt["out"]) / f"{name}_inventory.json", inv)
        return
    if "out" not in opt:
        raise SystemExit("--mapping needs --out DIR")
    out = Path(opt["out"])
    try:
        rules = a41.normalise(folder, json.loads(Path(opt["mapping"]).read_text()))
        guide = a41.as_prior(rules, json.loads((DATA / "girdle_prior_v2.json").read_text()), load_evidence()) if rules["role"] == "generator" else None
    except a41.ImportProblem as e:
        raise SystemExit(f"not imported: {e}") from None
    write(out / f"{name}_rules.json", rules)
    if guide:
        write(out / f"girdle_prior_{name}.json", guide)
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
        write(out / f"{name}_comparison.json", rows)
        for r in rows:
            print(f"{r['quantity']:24s} {r['side']}  " + ("no frame inside the table" if "frame" not in r else f"largest difference {r['difference']:+.1f} deg at frame {r['frame']} ({'no deviation stated, information only' if r['inside'] is None else 'inside its band' if r['inside'] else 'OUTSIDE its band'})"))


if __name__ == "__main__":
    main(sys.argv[1:])
