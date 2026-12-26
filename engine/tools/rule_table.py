"""Write docs/RULES.md from data/rule_register_v1.json, so that text and data cannot differ.

    python3 tools/rule_table.py [--check]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def text(d):
    out = ["# The rules of movement and shape", "", "Written by `tools/rule_table.py` from `data/rule_register_v1.json`. Status: " + d["status"] + ".", "", d["note"], ""]
    if d.get("waiting"):
        out += ["Not in yet: " + "; ".join(d["waiting"]) + ".", ""]
    groups = list(dict.fromkeys(r["group"] for r in d["rules"]))
    for i, g in enumerate(groups, 1):
        out += [f"## {i}. {g[0].upper() + g[1:]}", "", "| Rule | Where it comes from | Limits | Code | Tests |", "|---|---|---|---|---|"]
        for r in d["rules"]:
            if r["group"] == g:
                src = r["basis"] + (": " + ", ".join(f"`{s}`" for s in r["sources"]) if r["sources"] else "")
                out.append(f"| {r['rule']} | {src} | {r['limits'] or '–'} | {', '.join(f'`{m}`' for m in r['where'])} | {', '.join(f'`{t}`' for t in r['tests'])} |")
        out.append("")
    out += [f"## {len(groups) + 1}. Rules that contradicted each other", "", "Decided by evidence and by the same measurement on both movements. What is only a matter of technique stays open for the owner.", "",
            "| About | One side | The other side | Evidence | Decision | Status |", "|---|---|---|---|---|---|"]
    for c in d["conflicts"]:
        out.append(f"| {c['about']} | {c['one']['who']}: {c['one']['says']} | {c['other']['who']}: {c['other']['says']} | {', '.join(f'`{s}`' for s in c['evidence']) or 'none found'} | {c['decision']} | {c['status']} |")
    if d.get("taken_over"):
        t = d["taken_over"]
        out += ["", f"## {len(groups) + 2}. What became of every rule of the {t['from']}", "", "| Their rule | Result | Our rule | Note |", "|---|---|---|---|"]
        out += ["| " + " | ".join((r["their_rule"], r["result"], f"`{r['our_rule']}`" if r["our_rule"] else "–", r["note"] or "–")) + " |" for r in t["rules"]]
    return "\n".join(out) + "\n"


def main(a):
    doc, new = ROOT / "docs" / "RULES.md", text(json.loads((ROOT / "data" / "rule_register_v1.json").read_text()))
    if "--check" in a:
        return 0 if doc.exists() and doc.read_text() == new else 1
    doc.write_text(new)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
