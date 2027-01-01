"""Write the list of sources in docs/EVIDENCE.md from data/evidence_v*.json, so that text and data cannot differ.

    python3 tools/evidence_table.py [--check]

``--check`` changes nothing and ends with an error when the document is out of date.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
START, END = "<!-- sources: tools/evidence_table.py -->", "<!-- end of sources -->"
ROLE = {"generator_prior": "GUIDE: shapes the movement, may not judge it", "validator": "JUDGE: compared with the movement, may not shape it",
        "validator_direction_only": "JUDGE of directions only (no numbers were given)", "calibration": "SIZE: used to build the rib cage and the shoulder blade", "context": "BACKGROUND: not used by any rule",
        "limit": "LIMIT: normal range of a joint or of a blink, a movement beyond it is reported"}
FIELDS = [("authors", "Authors"), ("year", "Year"), ("location", "Where"), ("method", "How it was measured"), ("population", "Who"), ("movement", "Movement"), ("plane", "Plane of the arm"), ("loading", "Load"),
          ("reference_posture", "Zero position"), ("convention", "Angle convention"), ("angle_type", "Kind of number"), ("values", "Values"), ("variability", "Spread"), ("applicability", "What it says about a standing dumbbell press"),
          ("confidence", "Confidence")]


def value(v):
    if isinstance(v, dict):
        return "; ".join(f"`{k}` {value(x)}" for k, x in v.items())
    if isinstance(v, list):
        return " / ".join(str(x) for x in v)
    return str(v)


def table(d):
    out = []
    for r in d["records"]:
        out += [f"### {r['title']}", "", f"`{r['id']}` · **{ROLE[r['role']]}**", "", "| | |", "|---|---|"]
        out += [f"| {name} | {value(r[k])} |" for k, name in FIELDS if str(r.get(k, "-")) not in ("-", "")]
        out.append("")
    return "\n".join(out)


def main(a):
    doc = ROOT / "docs" / "EVIDENCE.md"
    text = doc.read_text()
    i, j = text.index(START) + len(START), text.index(END)
    new = text[:i] + "\n\n" + table({"records": [r for f in sorted((ROOT / "data").glob("evidence_v*.json")) for r in json.loads(f.read_text())["records"]]}) + "\n" + text[j:]
    if "--check" in a:
        return 0 if new == text else 1
    doc.write_text(new)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
