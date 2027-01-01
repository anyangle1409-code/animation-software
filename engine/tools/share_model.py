"""One file per person and one small file per exercise, made from finished exercise files of the same person.

    python3 tools/share_model.py OUT_DIR PERSON_NAME FULL_1.glb [FULL_2.glb ...] [--check-js]

Writes PERSON_NAME.person.hgpk once and, for every finished file, its name with ``.exercise.hgpk``, and a report. Nothing is rounded or left out: every
exercise is put together again and compared with its source number by number. If the files do not hold exactly the same person, nothing is written.
``--check-js`` also lets the players' own loader (viewer/src/shared.js, needs Node) put them together and compares that. Private data: never committed.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from hgpt_engine import shared                                                                             # noqa: E402


def with_js(person, exercise, full, *more):
    """What the players' loader makes of the two files, compared with the finished file."""
    with tempfile.TemporaryDirectory() as d:
        r = subprocess.run(["node", str(HERE / "viewer/join.cjs"), str(person), str(exercise), f"{d}/j.glb", *more], capture_output=True, text=True)
        if r.returncode:
            return {"same": False, "different": [r.stderr.strip()[-300:]]}
        return {**shared.same(full, f"{d}/j.glb"), **json.loads(r.stdout)}


def main(a):
    js = "--check-js" in a
    a = [x for x in a if x != "--check-js"]
    if len(a) < 3:
        sys.exit(__doc__)
    out, name, fulls = Path(a[0]), a[1], [Path(x) for x in a[2:]]
    made, person = [], None
    for f in fulls:
        p, e = shared.split(f, name)
        if person is None:
            person = p
        elif p != person:
            r = shared.same(person, p)
            sys.exit(f"{f.name} holds another person than {fulls[0].name}: " + ("; ".join(r["different"][:12]) or "the files are laid out differently") + ". Nothing was written.")
        r = shared.same(f, shared.join(person, e))
        if not r["same"]:
            sys.exit(f"{f.name} did not come back unchanged: {r['different'][:12]}. Nothing was written.")
        made.append((f, e))
    out.mkdir(parents=True, exist_ok=True)
    P, q = out / f"{name}.person.hgpk", shared.pack(person)
    if shared.unpack(q) != person:
        sys.exit("the packed person did not come back unchanged. Nothing was written.")
    rep = {"person": {"file": P.name, "bytes": len(q), "unpacked_bytes": len(person), "fingerprint": shared.parse(person)[0]["asset"]["extras"]["fingerprint"]}, "exercises": []}
    P.write_bytes(q)
    for f, e in made:
        E, q = out / f"{f.stem}.exercise.hgpk", shared.pack(e)
        if shared.unpack(q) != e:
            sys.exit(f"{f.name}: the packed exercise did not come back unchanged.")
        E.write_bytes(q)
        r = {"file": E.name, "bytes": len(q), "unpacked_bytes": len(e), "finished_file_bytes": f.stat().st_size, "same_as_the_finished_file": True}
        if js:
            r["players_loader"] = {"browser_unpacker": with_js(P, E, f), "own_unpacker": with_js(P, E, f, "--plain")}
        rep["exercises"].append(r)
    one, all_ = rep["person"]["bytes"], sum(r["bytes"] for r in rep["exercises"])
    rep["bytes"] = {"shared": one + all_, "finished_files": sum(r["finished_file_bytes"] for r in rep["exercises"])}
    (out / f"{name}.shared.json").write_text(json.dumps(rep, indent=1))
    print(json.dumps(rep, indent=1))
    if js and not all(v["same"] for r in rep["exercises"] for v in r["players_loader"].values()):
        sys.exit("the players' loader did not give back the finished file")


if __name__ == "__main__":
    main(sys.argv[1:])
