"""Write the played form of a case as one GLB file.

    python3 tools/export_glb.py CASE.json OUT.glb [--equipment equipment.npz] [--textures MESH=picture.jpg,MESH=picture.jpg]

A mesh with several pictures takes a sheet: MESH=sheet.json (tools/picture_sheet.py). Needs only Python and numpy. Private data: never committed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.case import Case                # noqa: E402
from hgpt_engine.export import export_case       # noqa: E402


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    tex = dict(q.split("=", 1) for q in opt["textures"].split(",")) if opt.get("textures") else None
    rec = export_case(Case.load(a[0]), a[1], tex, opt.get("equipment"))
    Path(a[1]).with_suffix(".export.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
