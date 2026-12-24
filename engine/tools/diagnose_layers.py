#!/usr/bin/env python3
"""Trace skin defects to the layer that causes them: the same measurement after each of the twelve layers.

    python3 tools/diagnose_layers.py CASE.json OUT_DIR [--glb FILE.glb] [--viewer RECORDING_DIR] [--blender RECORDING_DIR] [--frames 0,20,45]
        [--parts layers,attribute,origin,heat] [--workers 4]

``layers``  every frame, every layer -> layers.json (numbers only, no coordinates);
``attribute``  writes the probable layer into the skin and armpit rows of skin.json, armpit.json and report.json in the same folder;
``origin``  one change at a time at rack, half-way and lockout, and the stretch no method can avoid -> origin.json;
``heat``    per-vertex strain of every layer at rack, half-way and lockout -> heat.npz (private) for the coloured pictures (tools/heat_sheet.py).
The recordings come from tools/check_export.py --keep.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import diagnosis as dg                              # noqa: E402
from hgpt_engine import meshops as mo                                # noqa: E402
from hgpt_engine.case import Case                                    # noqa: E402
from hgpt_engine.player import GlbPlayer, RecordedViewer             # noqa: E402


def table(rep):
    used = [i for i, q in enumerate(rep["layers"]) if q["used"]]
    print(f"{'':52}" + "".join(f"{rep['layers'][i]['number']:>8}" for i in used))
    for r in rep["rows"]:
        if r["first_warn"] is None and r["first_fail"] is None:
            continue
        v = "".join(f"{r['values'][i]:8.2f}" for i in used)
        since = rep["layers"][r["failing_since"]]["number"] if r["still_failing"] else "-"
        first = rep["layers"][r["first_fail"]]["number"] if r["first_fail"] is not None else "-"
        print(f"{(r['name'][:38] + ' ' + r['side']):41}{r['measure'][:9]:>11}{v}   first broken {first:>2}  left broken by {since}")


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("case")
    a.add_argument("out")
    a.add_argument("--glb")
    a.add_argument("--viewer")
    a.add_argument("--blender")
    a.add_argument("--frames")
    a.add_argument("--parts", default="layers,attribute,origin,heat")
    a.add_argument("--workers", type=int)
    o = a.parse_args()
    out = Path(o.out)
    out.mkdir(parents=True, exist_ok=True)
    c, t0, parts = Case.load(o.case), time.time(), o.parts.split(",")
    L = dg.chain(c, RecordedViewer(o.blender) if o.blender else None, GlbPlayer(o.glb) if o.glb else None, RecordedViewer(o.viewer) if o.viewer else None)
    if "layers" in parts:
        rep = dg.run(c, L, None if not o.frames else [int(x) for x in o.frames.split(",")], o.workers)
        (out / "layers.json").write_text(json.dumps(rep, indent=1))
        print(c.label, rep["coverage"]["statement"] if "statement" in rep["coverage"] else "", f"{time.time() - t0:.0f} s")
        table(rep)
    st = c.stage
    if "attribute" in parts:
        rep = json.loads((out / "layers.json").read_text())
        for name, named in (("skin", lambda rows: dg.attribute(rows, rep) + dg.attribute_volume(rows, rep)), ("armpit", lambda rows: dg.attribute_armpit(c, L, rows, o.workers))):
            if (out / f"{name}.json").exists():
                j = json.loads((out / f"{name}.json").read_text())
                print(f"{name}: {named(j['rows'])} rows now name their layer", f"{time.time() - t0:.0f} s")
                (out / f"{name}.json").write_text(json.dumps(j, indent=1))
                if (out / "report.json").exists():               # the same rows once more in the complete report
                    full, new = json.loads((out / "report.json").read_text()), {(r["id"], r["side"], r["region"]): r for r in j["rows"]}
                    full["rows"] = [new.get((r["id"], r["side"], r["region"]), r) for r in full["rows"]]
                    (out / "report.json").write_text(json.dumps(full, indent=1))
    if "origin" in parts:
        t1 = time.time()
        rep = dg.origin_tests(c)
        X0, X1, rep["least_stretch"] = next(q for q in L if q.key == "standing").surface(0), st.positions(45), {}
        for s in "RL":
            arm, waist = dg.held_skin(st, s)
            for n, slide in (("skin held", 0.0), ("skin may slip 20 mm at both ends", 0.02)):
                r = dg.least_stretch(X0, st.body.edges, arm, waist, X1, slide)
                rep["least_stretch"][f"{s}, {n}"] = {"at_least": round(r["ratio"], 3), "path_at_rest_mm": round(r["rest_path_m"] * 1000, 1), "distance_at_lockout_mm": round(r["posed_distance_m"] * 1000, 1)}
                if not slide:
                    rep.setdefault("weights_hand_over", {})[s] = dg.hand_over(st.body, st.pkg, st.sk, X0, r["path"], s)
        (out / "origin.json").write_text(json.dumps(rep, indent=1))
        print(json.dumps(rep, indent=1), f"{time.time() - t1:.0f} s")
    if "heat" in parts:
        ref, keep = next(q for q in L if q.key == "standing").surface(0), {}
        E = st.body.edges
        for f in (0, 20, 45):
            prev = None
            for q in L:
                if q.surface is None:
                    continue
                X = np.asarray(q.surface(f), float)
                s, ok = mo.edge_stretch(ref, X, E)
                keep[f"{q.number}_{f}_hi"] = mo.edge_values_to_vertices(len(X), E[ok], s[ok], "max").astype(np.float32)
                keep[f"{q.number}_{f}_lo"] = mo.edge_values_to_vertices(len(X), E[ok], s[ok], "min").astype(np.float32)
                keep[f"{q.number}_{f}_P"] = X.astype(np.float32)
                if prev is not None:
                    keep[f"{q.number}_{f}_move"] = (np.linalg.norm(X - prev, axis=1) * 1000).astype(np.float32)
                prev = X
        np.savez_compressed(out / "heat.npz", layers=json.dumps([q.to_json() for q in L]), label=c.label, **keep)
        print("heat maps saved", f"{time.time() - t0:.0f} s in all")


if __name__ == "__main__":
    main()
