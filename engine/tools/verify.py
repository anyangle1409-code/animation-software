#!/usr/bin/env python3
"""Check one version of one model completely: skeleton, muscles, skin, armpits, contours, strain, clothes, hands, dumbbells and the standing model.

    python3 tools/verify.py CASE.json OUT_DIR [--parts skeleton,muscles,...] [--definition EXERCISE.json] [--source PACKAGE] [--layer TEXT]
        [--fast] [--no-review] [--workers 4]

Full verification is the default: every frame, every moment half-way between two frames, every vertex and triangle. ``--fast`` samples frames
and labels every result as sampled and incomplete. The same rules and limits apply to every version.

Every finding is then looked at once more: the same measurement after small known changes gives its uncertainty, the same measurement on every
layer of the surface gives its likely cause, or the statement that none could be established (``--no-review`` leaves this out).
``--source``: the untouched model that a working copy was made from; the standing shape is compared with it.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import causes, check_register, uncertainty                 # noqa: E402
from hgpt_engine.life_checks import LIDS, WITHOUT_LIDS, check_life           # noqa: E402
from hgpt_engine import mesh_checks as mc                                   # noqa: E402
from hgpt_engine.adapter import thorax_of                                   # noqa: E402
from hgpt_engine.axilla import check_armpit                                 # noqa: E402
from hgpt_engine.balance import Balance                                     # noqa: E402
from hgpt_engine.body_checks import check_body                              # noqa: E402
from hgpt_engine.case import Case                                           # noqa: E402
from hgpt_engine.checks import FORMAT, merge                                # noqa: E402
from hgpt_engine.cloth_checks import check_clothes                          # noqa: E402
from hgpt_engine.coverage import FAST, FULL, frame_list, phase_coverage     # noqa: E402
from hgpt_engine.equipment_checks import check_equipment                    # noqa: E402
from hgpt_engine.hand_checks import check_hands                             # noqa: E402
from hgpt_engine.lattice import polar                                       # noqa: E402
from hgpt_engine.muscle_checks import check_muscles                         # noqa: E402
from hgpt_engine.ownership import audit                                     # noqa: E402
from hgpt_engine.shape_checks import check_shape                            # noqa: E402
from hgpt_engine.skeleton_checks import check_skeleton                      # noqa: E402
from hgpt_engine.face_checks import check_face                              # noqa: E402
from hgpt_engine.smooth_checks import check_smooth                          # noqa: E402
from hgpt_engine.standing_checks import check_standing                      # noqa: E402
from hgpt_engine.transfer_checks import check_transfer                      # noqa: E402

HERE = Path(__file__).resolve().parent.parent
PARTS = ("skeleton", "muscles", "skin", "armpit", "clothes", "equipment", "contours", "transfer", "smooth", "standing", "hands", "face", "life")


def named(motion):
    """The exercise file a motion was made from."""
    for f in sorted((HERE / "exercises").glob("*.json")):
        d = json.loads(f.read_text())
        if d.get("id") == motion.get("exercise") and d.get("version") == motion.get("exercise_version"):
            return f
    return HERE / "exercises/standing_dumbbell_shoulder_press_v2.json"


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("case")
    a.add_argument("out")
    a.add_argument("--parts", default=",".join(PARTS))
    a.add_argument("--definition", help="exercise file; without it the one whose id and version the motion names, or the press of version 2")
    a.add_argument("--layer", default="")
    a.add_argument("--source")
    a.add_argument("--fast", action="store_true")
    a.add_argument("--no-review", action="store_true")
    a.add_argument("--workers", type=int)
    o = a.parse_args(argv)
    mode, out = FAST if o.fast else FULL, Path(o.out)
    out.mkdir(parents=True, exist_ok=True)
    c = Case.load(o.case)
    st, version, model = c.stage, c.version, c.stage.pkg.meta["name"]
    definition = json.loads(Path(o.definition or named(c.motion)).read_text())
    legs = "HJC_R" in st.sk.landmarks and "modules" in definition
    stand = Balance(st.sk, st.sk.meta["sex"], st.rest(), soles=[st.rest(m) for m in st.pkg.meshes if m.role == "footwear"]) if legs else None

    def bones(sk, audit):
        cl, series = check_skeleton(sk, c.motion, definition, thorax_of(sk), mode=mode, audit=audit, version=version)
        if legs:
            more, s2 = check_body(sk, c.motion, definition, stand, mode=mode, version=version)
            cl.rows += more.rows
            series.update({k: v for k, v in s2.items() if k not in series})
        return cl, series
    lists, extra = [], {}
    def examine(part):
        """One part of the list: measured, explained, written and told."""
        t0 = time.time()
        if part == "skeleton":
            au = audit(st.pkg, st.cfg, [st.bases[f] for f in range(0, min(46, st.n), 5)], st.ev)
            cl, series = bones(st.sk, au)
            extra["ownership"] = au
        elif part == "muscles":
            if not st.tissue and not st.runtime:                 # nothing in this version is shaped by the modelled muscles
                return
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
                return
            cl, series = check_clothes(st, mode=mode, version=version, workers=o.workers)
        elif part == "equipment":
            cl, series = check_equipment(st, c.motion, mode=mode, version=version, extra=c.others)
        elif part == "contours":
            cl, series = check_shape(st, mode, model=model, version=version, workers=o.workers, layer_hint=o.layer)
        elif part == "transfer":
            cl, series = check_transfer(st, mode, model=model, version=version, workers=o.workers, layer_hint=o.layer)
        elif part == "smooth":
            cl, series = check_smooth(st, mode, model=model, version=version, layer_hint=o.layer)
        elif part == "standing":
            cl, series = check_standing(st, o.source or c.source, model=model, version=version)
        elif part == "hands":
            cl, series = check_hands(st, c.motion, mode=mode, model=model, version=version, workers=o.workers, layer_hint=o.layer)
        elif part == "face":
            cl, series = check_face(st, mode, model=model, version=version, layer_hint=o.layer)
            if not cl.rows:
                return
        elif part == "life":
            cl, series = check_life(st, mode, model=model, version=version, fps=c.motion.get("fps", 20.0), layer_hint=o.layer)
            if not cl.rows:
                return
        else:
            sys.exit(f"unknown part {part!r}")
        if not o.no_review:
            t1, again = time.time(), None
            if part in ("skeleton", "muscles"):                  # read from the bones: only the landmarks can be put elsewhere
                again = (lambda sk: bones(sk, extra.get("ownership"))[0].rows) if part == "skeleton" else \
                    (lambda sk: check_muscles(uncertainty.variant(st, sk=sk), mode=FAST, model=model, version=version, workers=o.workers)[0].rows)
            uncertainty.repeat(st, cl.rows, o.workers, again)
            causes.explain(st, cl.rows, o.workers)
            t0, spent = t0 + time.time() - t1, time.time() - t1
        if left_out:
            for r in cl.rows:
                r["note"] = (r["note"] + "; " if r["note"] else "") + "measured without the blink, which has checks of its own"
        check_register.annotate(cl.rows)
        lists.append(cl)
        (out / f"{part}.json").write_text(json.dumps(cl.to_json(), indent=1))
        (out / f"{part}_series.json").write_text(json.dumps(series))
        s = cl.summary()
        print(f"{version} {model} {part}: {s['ok']} ok / {s['warn']} warn / {s['fail']} fail, {s['coverage']}  ({time.time() - t0:.0f} s" + ("" if o.no_review else f", review {spent:.0f} s") + ")", flush=True)
        for r in cl.rows:
            if r["level"] == "fail":
                u = (r.get("uncertainty") or {}).get("plus_minus")
                print(f"   FAIL {r['title']} [{r['side']}] frame {r['frame']}: {r['value']}{'' if u is None else f' +- {u:.2g}'} {r['unit']} (expected {r['expected']}); cause: {(r.get('cause') or {}).get('text', '-')}", flush=True)

    for part in o.parts.split(","):
        with st.without(LIDS if part in WITHOUT_LIDS else ()) as left_out:
            examine(part)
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
