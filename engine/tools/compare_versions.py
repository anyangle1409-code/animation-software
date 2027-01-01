#!/usr/bin/env python3
"""Put the check reports of several versions side by side and write the tables straight into the documents.

    python3 tools/compare_versions.py --report "Man v0.2=REPORT_DIR" --report "Man v0.3=REPORT_DIR" ... [--json results/comparison.json] [--fill docs/A.md,docs/B.md] [--new "Man v0.3,Woman v0.3"] [--pair "Man v0.2>Man v0.3"]

A document says where a table belongs with two lines, and everything between them is replaced:

    <!-- table: elbow -->
    <!-- end of table -->

No number is typed by hand: every value comes from the reports of tools/verify.py and tools/check_export.py. The json file holds the same rows for all versions without
any coordinates, so it can be published. **Bold** = fails, *slanted* = warning, plain = in order; right / left side.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.regions import NAMES                       # noqa: E402

FORMAT = "hgpt.comparison/1"
KEEP = ("id", "title", "side", "region", "level", "value", "unit", "expected", "frame", "layer", "provisional", "problem", "source")
PUBLIC = ("id", "title", "side", "level", "value", "unit", "expected", "frame", "layer", "provisional", "complete")
PARTS = {"skeleton": "skeleton and movement", "muscles": "muscle lines", "skin": "skin", "armpit": "armpits", "clothes": "clothes", "equipment": "hands and dumbbells", "contours": "natural contours", "transfer": "strain outside the active region",
         "smooth": "evenness in time", "standing": "standing shape", "hands": "grip and fingers", "face": "face and chin", "life": "signs of life"}
CHAIN = {"export": "the file and the source", "viewer": "the viewer and the source", "blender": "a Blender copy and the source", "viewer_blender": "the viewer and the Blender copy"}      # reports of tools/check_export.py
TABLES = {
    "joints": ["joint.gap.SC", "joint.gap.AC", "joint.gap.GH", "joint.gap.EJ", "joint.gap.WJ"],
    "shoulder_blade": ["scapula.into_ribs", "scapula.off_ribs", "scapula.absolute_gap", "ownership.shoulder_blade_once"],
    "published": ["reference.ST_upward_rotation", "reference.ST_posterior_tilt", "reference.ST_external_rotation", "reference.SC_retraction", "reference.SC_elevation", "reference.SC_posterior_rotation",
                  "reference.AC_upward_rotation", "reference.AC_posterior_tilt", "reference.AC_protraction", "reference.GH_per_ST", "reference.elbow_carrying"],
    "elbow": ["elbow.sideways", "elbow.each_repetition", "elbow.plane_smooth", "reference.elbow_carrying", "elbow.soft_lockout", "press.forearm_vertical", "limits.FA.rotation", "limits.WR.back", "limits.WR.side"],
    "movement": ["motion.speed", "motion.jerk", "motion.loop", "motion.repetitions.press", "motion.repetitions.lower", "symmetry.arm_height", "motion.foot_slide"],
    "skin": ["skin.stretch_v02_region", "skin.squeeze_v02_region", "skin.cuts_through_itself.shoulder", "skin.cuts_through_itself.elbow", "skin.cuts_through_itself.hand", "skin.cuts_through_itself.source",
             "skin.volume", "skin.standing_unchanged"],
    "stretch_by_area": [f"skin.stretch.{k}" for k in NAMES if k != "legs"],
    "squeeze_by_area": [f"skin.squeeze.{k}" for k in NAMES if k != "legs"],
    "armpit": ["armpit.hollow", "armpit.web", "armpit.pinch", "armpit.hook", "armpit.gap", "armpit.ridge", "armpit.crease", "armpit.fold_front", "armpit.fold_back", "armpit.break_front", "armpit.break_back", "armpit.corner_back",
               "armpit.cover", "armpit.jump"],
    "clothes": ["clothes.skin_through", "clothes.cuts_through_itself", "clothes.stretch", "clothes.squeeze"],
    "equipment": ["grip.contact", "grip.closed", "grip.thumb", "grip.too_deep", "grip.heads", "equipment.level", "equipment.slip", "equipment.body", "equipment.pair"],
    "muscles": ["muscle.bone", "muscle.jump", "muscle.pull"],
}


def span(expected):
    """A published range [17.0, 25.1] written the way people write it; everything else as it is."""
    return f"{expected[0]} to {expected[1]}".replace("-", "−") if isinstance(expected, (list, tuple)) else str(expected or "")


def far(report):
    """The largest difference of every kind in one report about the file, over everything it looked at."""
    kind = lambda r: {"export.positions": "skin" if r["region"] == "whole body" else "clothes", "export.normals": "direction", "export.joints": "joints", "export.equipment": "dumbbells"}.get(r["id"])
    out = {"summary": {k: report["summary"][k] for k in ("ok", "warn", "fail", "coverage")}}
    for r in report["rows"]:
        if kind(r) and r["value"] is not None:
            q = out.setdefault(kind(r), {"value": 0.0, "expected": r["expected"]})
            q["value"] = max(q["value"], abs(r["value"]))
    return out


def load(folder):
    """Report of one version, with the summary of every part."""
    d = Path(folder)
    r = json.loads((d / "report.json").read_text())
    parts = {}
    for p in PARTS:
        if (d / f"{p}.json").exists():
            q = json.loads((d / f"{p}.json").read_text())["rows"]
            parts[p] = {k: sum(x["level"] == k for x in q) for k in ("ok", "warn", "fail")}
    chain = {p: json.loads((d / f"{p}.json").read_text()) for p in CHAIN if (d / f"{p}.json").exists()}
    return {"chain": {p: far(q) for p, q in chain.items()}, "label": r["label"], "summary": r["summary"], "parts": parts, "equipment": r.get("equipment_dimensions"), "rows": [{k: q.get(k) for k in KEEP} | {"expected": span(q["expected"]), "complete": q["coverage"]["complete"]} for q in r["rows"]]}


def number(v, unit=""):
    if v is None:
        return "–"
    if float(v).is_integer() and (abs(v) >= 10 or any(w in unit for w in ("pairs", "points", "fingers"))):
        return f"{int(v):,}"
    a = abs(v)
    s = f"{v:,.0f}" if a >= 100 else (f"{v:.1f}" if a >= 10 else f"{v:.2f}")
    return "0" if float(s.replace(",", "")) == 0 else s.replace("-", "−")


def cell(rows, ranges=False):
    """Value of a check in one version: right / left, or one value; each value carries its own mark, and its own range where the range depends on the pose."""
    if not rows:
        return "–"
    order = {"right": 0, "left": 1, "both": 2}
    mark = {"fail": "**{}**", "warn": "*{}*", "ok": "{}"}
    rows = sorted(rows, key=lambda r: order.get(r["side"], 3))
    if len(rows) > 2 or (len(rows) == 2 and rows[0]["side"] == rows[1]["side"]):                       # several pieces of clothing: the worst one
        rank = {"fail": 2, "warn": 1, "ok": 0}
        rows = [max(rows, key=lambda r: (rank[r["level"]], abs(r["value"] or 0)))]
    show = lambda r: "none near" if r["id"] == "armpit.gap" and (r["value"] or 0) >= 99 else number(r["value"], r["unit"] or "")        # 99 stands for: no two walls face each other
    v = [mark[r["level"]].format(show(r)) + (f" ({r['expected']})" if ranges else "") for r in rows]
    return v[0] if len(set(v)) == 1 else " / ".join(v)


def table(ids, versions):
    out = ["| Check | In order | " + " | ".join(versions) + " |", "|" + "---|" * (len(versions) + 2)]
    for i in ids:
        got = {n: [r for r in v["rows"] if r["id"] == i] for n, v in versions.items()}
        first = next((r for q in got.values() for r in q), None)
        if first is None:
            continue
        unit = f" ({first['unit']})" if first["unit"] and first["unit"] not in str(first["expected"]) else ""
        name = first["title"].split(": ")[0] + ", worst piece" if first["id"].startswith("clothes.") else first["title"]
        own = first["id"].startswith("reference.") and len({r["expected"] for q in got.values() for r in q}) > 1          # published range at the pose of the worst frame
        out.append(f"| {name}{unit} | {'range in brackets' if own else first['expected']} | " + " | ".join(cell(q, own) for q in got.values()) + " |")
    return "\n".join(out)


def totals(versions):
    out = ["| | " + " | ".join(versions) + " |", "|" + "---|" * (len(versions) + 1)]
    f = lambda q: "–" if not q else f"{q['ok']} / {q['warn']} / {q['fail']}"
    for p, name in PARTS.items():
        out.append(f"| {name} | " + " | ".join(f(v["parts"].get(p)) for v in versions.values()) + " |")
    out.append("| **all checks: in order / warning / fails** | " + " | ".join(f"**{f(v['summary'])}**" for v in versions.values()) + " |")
    out.append("| number of checks | " + " | ".join(str(v["summary"]["checks"]) for v in versions.values()) + " |")
    out.append("| looked at | " + " | ".join("everything" if v["summary"]["coverage"] == "COMPLETE" else "**a sample only**" for v in versions.values()) + " |")
    return "\n".join(out)


def still_open(versions, level):
    """Every finding of the given versions, none left out."""
    out = ["| Version | What is wrong | Side | Area | Worst frame | Measured | In order | Comes from |", "|---|---|---|---|---|---|---|---|"]
    for n, v in versions.items():
        for r in sorted((r for r in v["rows"] if r["level"] == level), key=lambda r: r["id"]):
            out.append(f"| {n} | {r['title']}: {r['problem']} | {r['side']} | {r['region']} | {'–' if r['frame'] is None else format(r['frame'], 'g')} | {number(r['value'], r['unit'] or '')} {r['unit'] or ''} | {r['expected']} | {r['layer'] or '–'} |")
    return "\n".join(out)


RANK = {"ok": 0, "warn": 1, "fail": 2}


def keyed(v):
    """Rows by check, side and place; clothing rows also by the piece, which only the title names."""
    return {(r["id"], r["side"], r["region"], r["title"] if r["id"].startswith("clothes.") else ""): r for r in v["rows"]}


def change(versions, pairs):
    """What became of every check of the old version: how many failures are in order now, and how many good results went bad."""
    names = {"fail": "failed", "warn": "warning", "ok": "in order"}
    out = ["| From → to | was | in order now | warning now | fails now |", "|---|---|---|---|---|"]
    for a, b in pairs:
        old, new = keyed(versions[a]), keyed(versions[b])
        both = [k for k in old if k in new]
        for lv in ("fail", "warn", "ok"):
            q = [new[k]["level"] for k in both if old[k]["level"] == lv]
            out.append(f"| {a} → {b} | {names[lv]}: {len(q)} | " + " | ".join(str(q.count(x)) for x in ("ok", "warn", "fail")) + " |")
        out.append(f"| | only in one of the two: {len(old) - len(both)} old, {len(new) - len(both)} new | | | |")
    return "\n".join(out)


def worse(versions, pairs):
    """Every check that has a worse mark in the new version than in the old one, none left out."""
    out = ["| From → to | Check | Side | Area | was | is now | In order |", "|---|---|---|---|---|---|---|"]
    for a, b in pairs:
        old, new = keyed(versions[a]), keyed(versions[b])
        for k in sorted(k for k in old if k in new and RANK[new[k]["level"]] > RANK[old[k]["level"]]):
            r = new[k]
            out.append(f"| {a} → {b} | {r['title']} ({r['unit'] or 'value'}) | {r['side']} | {r['region']} | {cell([old[k]])} | {cell([r])} | {r['expected']} |")
    return "\n".join(out)


def playback(versions):
    """The file, the viewer and a Blender copy against what the engine made. Small numbers are written out in full, because a rounded zero would hide them."""
    cols = {"skin": ("Skin, mm", 4), "clothes": ("Clothes, shoes, hair, mm", 4), "direction": ("Surface direction, °", 2), "joints": ("Joints, mm", 4), "dumbbells": ("Dumbbells, mm", 4)}
    got = [(n, p, q) for n, v in versions.items() for p, q in v["chain"].items()]
    limit = lambda k: next((str(q[k]["expected"]) for _, _, q in got if k in q), "–")
    out = ["| Version | Compared | In order / warning / fails | " + " | ".join(t for t, _ in cols.values()) + " | Looked at |", "|" + "---|" * (len(cols) + 4),
           "| | *in order* | | " + " | ".join(f"*{limit(k)}*" for k in cols) + " | |"]
    for n, p, q in got:
        z = q["summary"]
        out.append(f"| {n} | {CHAIN[p]} | {z['ok']} / {z['warn']} / {z['fail']} | " + " | ".join(f"{q[k]['value']:.{d}f}" if k in q else "–" for k, (_, d) in cols.items()) + f" | {'everything' if z['coverage'] == 'COMPLETE' else '**a sample only**'} |")
    return "\n".join(out)


def fill(text, versions, new, pairs=()):
    """Replace every marked table. Unknown names are an error, so that no old table stays unnoticed."""
    make = {**{k: (lambda ids=v: table(ids, versions)) for k, v in TABLES.items()}, "totals": lambda: totals(versions), "change": lambda: change(versions, pairs), "worse": lambda: worse(versions, pairs), "playback": lambda: playback(versions),
            "failures": lambda: still_open({n: versions[n] for n in new}, "fail"), "warnings": lambda: still_open({n: versions[n] for n in new}, "warn")}

    def one(m):
        if m.group(1) not in make:
            raise SystemExit(f"unknown table {m.group(1)!r}")
        return f"<!-- table: {m.group(1)} -->\n{make[m.group(1)]()}\n<!-- end of table -->"
    return re.sub(r"<!-- table: (\w+) -->\n.*?<!-- end of table -->", one, text, flags=re.S)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--report", action="append", required=True, metavar="NAME=DIR")
    a.add_argument("--json")
    a.add_argument("--fill", default="")
    a.add_argument("--new", default="", help="versions whose findings are listed one by one")
    a.add_argument("--pair", action="append", default=[], metavar="OLD>NEW", help="for the tables 'change' and 'worse'")
    o = a.parse_args(argv)
    versions = {n: load(d) for n, d in (q.split("=", 1) for q in o.report)}
    shape = lambda e: {s: [q.get(k) for k in ("shape", "handle_radius", "clear_length", "head_length", "head_circumradius")] for s, q in (e or {}).items()}      # what the checks use
    dims = {json.dumps(shape(v["equipment"]), sort_keys=True) for v in versions.values()}
    if len(dims) > 1:
        raise SystemExit("the versions were not checked with the same dumbbells")
    new = [q for q in o.new.split(",") if q]
    pairs = [tuple(q.split(">", 1)) for q in o.pair]
    for f in [q for q in o.fill.split(",") if q]:
        Path(f).write_text(fill(Path(f).read_text(), versions, new, pairs))
        print("tables written into", f)
    if o.json:
        head = {"format": FORMAT, "status": "DRAFT", "note": "same dumbbells, frames and definitions for every version; values only, no coordinates"}
        lines = [f"{json.dumps(k)}: {json.dumps(v)}" for k, v in head.items()]
        blocks = []
        for n, v in versions.items():
            rows = ",\n   ".join(json.dumps({k: (round(x, 4) if isinstance(x, float) else x) for k, x in r.items() if k in PUBLIC}, ensure_ascii=False) for r in v["rows"])
            blocks.append(f"  {json.dumps(n)}: {{\"summary\": {json.dumps(v['summary'])}, \"parts\": {json.dumps(v['parts'])}, \"playback\": {json.dumps(v['chain'])}, \"rows\": [\n   {rows}]}}")
        Path(o.json).write_text("{" + ",\n ".join(lines) + ",\n \"versions\": {\n" + ",\n".join(blocks) + "}}\n")
        print("rows written to", o.json)
    print(totals(versions))


if __name__ == "__main__":
    main()
