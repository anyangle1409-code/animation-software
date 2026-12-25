"""Make an experimental copy of a model whose arm and trunk part at the height of a real armpit (offline authoring, numpy only).

    python3 tools/adapt_copy.py PACKAGE PROFILE ADAPTER NEW_PACKAGE [--report OUT.json]

The outside of the standing model stays where it is: every original point keeps its number and its place. What is new is the hidden fold between
the inner side of the arm and the side of the trunk, two walls that lie against each other while the arm hangs. The source package is only read;
the copy goes to a folder that must be empty and is marked DRAFT. The report holds sizes and counts, no coordinates.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import hidden_fold as hf                        # noqa: E402
from hgpt_engine.adapter import load_config, thorax_of           # noqa: E402
from hgpt_engine.deform import ModelPackage                       # noqa: E402
from hgpt_engine.ownership import make_evaluator                  # noqa: E402
from hgpt_engine.skeleton import Skeleton                         # noqa: E402


def standing(path, cfg):
    pkg = ModelPackage(path)
    ev = make_evaluator(pkg, cfg)
    return pkg.body, pkg.body.with_keys(ev.key_values(pkg.body, ev.pose({})))


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    src, profile, adapter, dst = a[:4]
    sk, cfg = Skeleton.from_profile(profile), load_config(adapter)
    me, rest = standing(src, cfg)
    r = hf.adapt_package(src, dst, sk, thorax_of(sk), rest)
    m2, rest2 = standing(dst, cfg)
    r["check"] = hf.check_copy(rest, me.tris, rest2, m2.tris)
    c = r["check"]
    print(json.dumps(r, indent=1))
    if "report" in opt:
        Path(opt["report"]).write_text(json.dumps(r, indent=1))
    ok = c["largest_move_of_an_original_point_mm"] < 0.05 and c["open_edges"][1] <= c["open_edges"][0] and c["edges_with_more_than_two_sides"][1] <= c["edges_with_more_than_two_sides"][0] \
        and not c["wrong_windings"] and not c["self_crossings_with_new_triangles"]
    print("the copy is sound" if ok else "THE COPY HAS A FAULT, see the numbers above")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
