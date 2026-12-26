"""Compare the engine's own press with a reference made elsewhere. See hgpt_engine/reference_compare.py.

    python3 tools/compare_reference.py REFERENCE_CASE.json OWN_CASE.json OUT.json [--table OUT.md]

Both cases must use the same skeleton. The numbers contain no coordinates of the model: angles, shares and distances from the body's own middle only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import reference_compare as rc                  # noqa: E402
from hgpt_engine.skeleton import Skeleton                        # noqa: E402


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    spec = [json.loads(Path(p).read_text()) for p in a[:2]]
    at = lambda i, k: Path(a[i]).parent / spec[i][k]
    motion = [json.loads(at(i, "motion").read_text()) for i in (0, 1)]
    if motion[0].get("origin") != "reference":
        raise SystemExit("the first case is not a recorded reference")
    if motion[1].get("origin") == "reference":
        raise SystemExit("the second case must be a movement of the engine")
    sk = [Skeleton.from_profile(at(i, "profile")) for i in (0, 1)]
    if max(abs(sk[0].bones[n].rest - sk[1].bones[n].rest).max() for n in sk[0].order) > 1e-6:
        raise SystemExit("the two cases have different skeletons")
    c = rc.compare(sk[1], *motion)
    c["reference"], c["own"] = spec[0]["label"], spec[1]["label"]
    Path(a[2]).write_text(json.dumps(c, indent=1))
    if "table" in opt:
        Path(opt["table"]).write_text(f"# {c['reference']} / {c['own']}\n\nRight arm, going up; first number the reference, second number the engine.\n\n{rc.table(c)}\n")
    return c


if __name__ == "__main__":
    main(sys.argv[1:])
