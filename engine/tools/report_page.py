"""A report as a plain page to read: every check in words, worst first. No scripts, so a phone's file preview shows it too.

    python3 tools/report_page.py OUT.html REPORT.json [REPORT2.json ...] [--title TEXT] [--parts skeleton,skin,...]

Any file with checks can be given (``report.json`` of verify.py, or the export, viewer and Blender files of check_export.py).
Findings come first; what is in order is folded away but complete. Nothing is judged here, the page only repeats the report.
"""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path

STATE = {"fail": ("✕", "fails"), "warn": ("!", "warning"), "ok": ("✓", "in order"), "info": ("i", "note")}
STYLE = """:root{--ink:#17191d;--soft:#5b626d;--line:#d9dce1;--bg:#fff;--card:#f6f7f9;--fail:#b3261e;--warn:#8a5a00;--ok:#1b6e3c}
@media(prefers-color-scheme:dark){:root{--ink:#eceef1;--soft:#a4abb6;--line:#343941;--bg:#15171b;--card:#1e2126;--fail:#ff8a80;--warn:#f1b84b;--ok:#6fd195}}
*{box-sizing:border-box}body{margin:0 auto;max-width:860px;padding:16px;font:16px/1.45 -apple-system,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--bg)}
h1{font-size:23px;margin:4px 0}h2{font-size:19px;margin:28px 0 6px;border-top:1px solid var(--line);padding-top:14px}h3{font-size:16px;margin:18px 0 6px}p{margin:6px 0}
.soft{color:var(--soft)}.row{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:9px 12px;margin:7px 0;overflow-wrap:anywhere}.row b{display:block}
.fail b i{color:var(--fail)}.warn b i{color:var(--warn)}.ok b i{color:var(--ok)}i{font-style:normal;font-weight:700}.v{display:flex;flex-wrap:wrap;gap:2px 18px;margin-top:3px}.v span{color:var(--soft)}
summary{cursor:pointer;padding:8px 0;font-weight:600}"""


def number(v):
    if isinstance(v, (list, tuple)):
        return " to ".join(number(x) for x in v)
    if v is None or isinstance(v, bool) or isinstance(v, str):
        return "–" if v is None else str(v)
    return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:.4g}"


def part_of(row):
    return row["id"].split(".")[0]


def card(r):
    e = lambda x: html.escape(str(x))
    mark, word = STATE.get(r["level"], STATE["info"])
    side = {"right": "right", "left": "left", "both": "both sides"}.get(r.get("side") or "", "")
    out = [f'<div class="row {e(r["level"])}"><b><i>{mark} {word}</i> {e(r["title"])}{", " + side if side else ""}</b>']
    if r.get("problem") and r["level"] != "ok":
        out.append(f"<div>{e(r['problem'])}</div>")
    fact = [("measured", f"{number(r.get('value'))} {r.get('unit') or ''}".strip()), ("expected", number(r.get("expected") or None))]
    if r.get("frame") is not None:
        fact.append(("worst frame", number(r["frame"])))
    if r.get("layer") and r["level"] != "ok":
        fact.append(("comes from", r["layer"]))
    out.append('<div class="v">' + "".join(f"<div><span>{k}</span> {e(v)}</div>" for k, v in fact) + "</div>")
    note = [r["note"]] if r.get("note") else []
    if r.get("provisional"):
        note.append("the limit is provisional: our own judgement")
    if r.get("source"):
        note.append("source: " + str(r["source"]))
    if note:
        out.append(f'<div class="soft">{e("; ".join(note))}</div>')
    return "".join(out) + "</div>"


def section(rep, parts=None):
    rows = [r for r in rep["rows"] if not parts or part_of(r) in parts]
    n = {k: [r for r in rows if r["level"] == k] for k in ("fail", "warn", "ok", "info")}
    e, out = html.escape, []
    out.append(f"<h2>{e(rep.get('label') or ' '.join(str(rep.get(k, '')) for k in ('model', 'version', 'subject')))}</h2>")
    seen = sorted({(r.get("coverage") or {}).get("label") or "coverage not recorded" for r in rows})
    seen += sorted({f"left out: {x}" for r in rows for x in (r.get("coverage") or {}).get("excludes") or []})
    whole = bool(rows) and all((r.get("coverage") or {}).get("complete") for r in rows)
    out.append(f"<p><b>{len(rows)} checks: {len(n['ok'])} in order, {len(n['warn'])} warnings, {len(n['fail'])} fail.</b> {e(rep.get('status') or 'DRAFT')}.</p>")
    out.append(f"<p class='soft'>{'Every check looked at everything it names.' if whole else 'NOT everything was looked at.'}</p><details><summary>What was looked at</summary>" + "".join(f"<p class='soft'>{e(s)}</p>" for s in seen) + "</details>")
    for k, title in (("fail", "What fails"), ("warn", "Warnings")):
        if n[k]:
            out.append(f"<h3>{title}</h3>" + "".join(card(r) for r in n[k]))
    if n["info"]:
        out.append("<h3>Notes</h3>" + "".join(card(r) for r in n["info"]))
    out.append(f"<details><summary>In order ({len(n['ok'])})</summary>" + "".join(card(r) for r in n["ok"]) + "</details>")
    return "".join(out)


def page(reports, title, parts=None):
    head = f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title><style>{STYLE}</style></head>'
    return head + f"<body><h1>{html.escape(title)}</h1>" + "".join(section(r, parts) for r in reports) + "</body></html>"


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    files = [x for i, x in enumerate(a) if not x.startswith("--") and (i == 0 or not a[i - 1].startswith("--"))]
    reports = [json.loads(Path(f).read_text()) for f in files[1:]]
    Path(files[0]).write_text(page(reports, opt.get("title", "Exercise report"), opt["parts"].split(",") if "parts" in opt else None), encoding="utf-8")
    print("saved", Path(files[0]).name, sum(len(r["rows"]) for r in reports), "checks in the files given")


if __name__ == "__main__":
    main(sys.argv[1:])
