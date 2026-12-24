#!/usr/bin/env python3
"""Check one version of one model completely: skeleton, muscles, skin, armpits, clothes, hands and dumbbells.

    python3 tools/verify.py CASE.json OUT_DIR [--parts skeleton,muscles,skin,armpit,clothes,equipment] [--definition EXERCISE.json] [--layer TEXT]
        [--fast] [--workers 4]

Full verification is the default: every frame, every moment half-way between two frames, every vertex and triangle. ``--fast`` samples frames
and labels every result as sampled and incomplete. The same rules and limits apply to every version.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import mesh_checks as mc                                   # noqa: E402
from hgpt_engine.adapter import thorax_of                                   # noqa: E402
from hgpt_engine.axilla import check_armpit                                 # noqa: E402
from hgpt_engine.case import Case                                           # noqa: E402
from hgpt_engine.checks import FORMAT, merge                                # noqa: E402
from hgpt_engine.cloth_checks import check_clothes                          # noqa: E402
from hgpt_engine.coverage import FAST, FULL, frame_list, phase_coverage     # noqa: E402
from hgpt_engine.equipment_checks import check_equipment                    # noqa: E402
from hgpt_engine.lattice import polar                                       # noqa: E402
from hgpt_engine.muscle_checks import check_muscles                         # noqa: E402
from hgpt_engine.ownership import audit                                     # noqa: E402
from hgpt_engine.skeleton_checks import check_skeleton                      # noqa: E402

HERE = Path(__file__).resolve().parent.parent
PARTS = ("skeleton", "muscles", "skin", "armpit", "clothes", "equipment")


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("case")
    a.add_argument("out")
    a.add_argument("--parts", default=",".join(PARTS))
    a.add_argument("--definition", default=str(HERE / "exercises/standing_dumbbell_shoulder_press_v2.json"))
    a.add_argument("--layer", default="")
    a.add_argument("--fast", action="store_true")
    a.add_argument("--workers", type=int)
    o = a.parse_args(argv)
    mode, out = FAST if o.fast else FULL, Path(o.out)
    out.mkdir(parents=True, exist_ok=True)
    c = Case.load(o.case)
    st, version, model = c.stage, c.version, c.stage.pkg.meta["name"]
    definition = json.loads(Path(o.definition).read_text())
    lists, extra = [], {}
    for part in o.parts.split(","):
        t0 = time.time()
        if part == "skeleton":
            au = audit(st.pkg, st.cfg, [st.bases[f] for f in range(0, min(46, st.n), 5)], st.ev)
            cl, series = check_skeleton(st.sk, c.motion, definition, thorax_of(st.sk), mode=mode, audit=au, version=version)
            extra["ownership"] = au
        elif part == "muscles":
            if not st.tissue and not st.runtime:                 # nothing in this version is shaped by the modelled muscles
                continue
            cl, series = check_muscles(st, mode=mode, model=model, version=version, workers=o.workers)
        elif part == "skin":
            rest = st.rest()
            ctx = mc.SurfaceContext(rest, st.body.tris, st.body.edges, st.regions(), st.body.name)
            cl, series = mc.check_surface(ctx, st.positions, st.n, None, mode=mode, model=model, version=version, workers=o.workers, rest_positions=rest,
                                          rotations=lambda t: polar(st.matrices(st.body, t)[:, :, :3])[0], layer_hint=o.layer)
        elif part == "armpit":
            cl, series = check_armpit(st, mode=mode, model=model, version=version, workers=o.workers, layer_hint=o.layer)
        elif part == "clothes":
            if not c.others:
                continue
            cl, series = check_clothes(st, mode=mode, version=version, workers=o.workers)
        elif part == "equipment":
            cl, series = check_equipment(st, c.motion, mode=mode, version=version, extra=c.others)
        else:
            sys.exit(f"unknown part {part!r}")
        lists.append(cl)
        (out / f"{part}.json").write_text(json.dumps(cl.to_json(), indent=1))
        (out / f"{part}_series.json").write_text(json.dumps(series))
        s = cl.summary()
        print(f"{version} {model} {part}: {s['ok']} ok / {s['warn']} warn / {s['fail']} fail, {s['coverage']}  ({time.time() - t0:.0f} s)", flush=True)
        for r in cl.rows:
            if r["level"] == "fail":
                print(f"   FAIL {r['title']} [{r['side']}] frame {r['frame']}: {r['value']} {r['unit']} (expected {r['expected']})", flush=True)
    rows = merge(*lists)
    done = {f.stem: json.loads(f.read_text()) for f in (out / f"{p}.json" for p in PARTS) if f.exists()}
    rows = merge(*done.values())
    count = {k: sum(r["level"] == k for r in rows) for k in ("ok", "warn", "fail")}
    rep = {"format": FORMAT, "subject": "complete", "label": c.label, "model": model, "version": version, "mode": mode, "parts": list(done), "status": "DRAFT",
           "summary": {**count, "checks": len(rows), "coverage": "COMPLETE" if all(r["coverage"]["complete"] for r in rows) else "INCOMPLETE"},
           "phases": phase_coverage(frame_list(st.n, mode), definition["timeline"]), "equipment_dimensions": {s: e["definition"] for s, e in c.motion["equipment"].items()},
           "limits": {"stretch_p99_9": mc.STRETCH, "squeeze": mc.SQUEEZE, "status": "provisional, unchanged from v0.2"}, "rows": rows, **extra}
    (out / "report.json").write_text(json.dumps(rep, indent=1))
    print("==", c.label, rep["summary"])


if __name__ == "__main__":
    main()
