"""Write the private companion file of an exported exercise: joints, landmarks, muscles, regions, contacts and every check result.

    python3 tools/export_inspection.py CASE.json OUT.json [--reports DIR,DIR] [--solved CASE.json] [--definition EXERCISE.json]

``--reports``: folders written by verify.py and check_viewer.py. ``--solved``: the case before it was reduced to its played form, for the
source comparison in the viewer. Holds coordinates of a private model: never committed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from hgpt_engine.case import Case                 # noqa: E402
from hgpt_engine.inspection import build          # noqa: E402

PARTS = ("skeleton", "skin", "clothes", "equipment", "export", "viewer")


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    case = Case.load(a[0])
    rep = [json.loads(f.read_text()) for d in opt.get("reports", "").split(",") if d for f in (Path(d) / f"{p}.json" for p in PARTS) if f.exists()]
    d = json.loads(Path(opt.get("definition", HERE / "exercises/standing_dumbbell_shoulder_press_v2.json")).read_text())
    r = build(case, rep, Case.load(opt["solved"]) if "solved" in opt else None, d["fps"], timeline=d["timeline"])
    Path(a[1]).write_text(json.dumps(r, separators=(",", ":")))
    print("saved", a[1], round(Path(a[1]).stat().st_size / 1e6, 2), "MB", r["summary"], "poses", len(r["pose_frames"]), "phases", len(r["phases"]))


if __name__ == "__main__":
    main(sys.argv[1:])
