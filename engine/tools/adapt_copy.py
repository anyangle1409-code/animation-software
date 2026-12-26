"""Make an experimental copy of a model whose arm and trunk part at the height of a real armpit (offline authoring).

    python3 tools/adapt_copy.py PACKAGE PROFILE ADAPTER NEW_PACKAGE [--report OUT.json] [--hand-edge MM] [--armpit-edge MM] [--thumbs yes] [--wrists yes] [--fingers yes]

The outside of the standing model stays where it is: every original point keeps its number and its place. What is new is the hidden fold between
the inner side of the arm and the side of the trunk, two walls that lie against each other while the arm hangs. The source package is only read;
the copy goes to a folder that must be empty and is marked DRAFT. The report holds sizes and counts, no coordinates.

``--hand-edge 4.5``  also gives the hands a finer mesh: no edge longer than this. New points lie on the old edges, so the hands look as before.
``--armpit-edge 9``  the same for the skin round the new folds, up to ``--armpit-reach`` (70) mm from their edges.
``--wrists yes``     gives the skin round the wrists gradual bone weights (hgpt_engine/wrist_weights.py); the standing shape does not change.
``--fingers yes``    parts neighbouring fingers that are joined further than a real web reaches (hgpt_engine/finger_webs.py); the outside of the hand stays.
``--thumbs yes``     first rebuilds the base of both thumbs (hgpt_engine/thumb_base.py), for a model whose thumbs are joined to the hand at a wrong place.
                     This is the only step that changes the standing shape; the report says by how much and where the change ends (needs scipy).
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import finger_webs as fw                        # noqa: E402
from hgpt_engine import hidden_fold as hf                        # noqa: E402
from hgpt_engine import meshops as mo                             # noqa: E402
from hgpt_engine import wrist_weights as ww                       # noqa: E402
from hgpt_engine.adapter import load_config, thorax_of           # noqa: E402
from hgpt_engine.deform import ModelPackage                       # noqa: E402
from hgpt_engine.ownership import make_evaluator                  # noqa: E402
from hgpt_engine.skeleton import Skeleton                         # noqa: E402


def standing(path, cfg):
    pkg = ModelPackage(path)
    ev = make_evaluator(pkg, cfg)
    return pkg.body, pkg.body.with_keys(ev.key_values(pkg.body, ev.pose({})))


def hands(pkg, sk):
    """Which points belong to the hands (more to hand and fingers than to the forearm)."""
    names = {sk.side_bone("hand", s) for s in "RL"}
    for b in pkg.order:                                          # and everything that hangs on them
        if pkg.bones[b].parent in names:
            names.add(b)
    own = np.isin(pkg.body.w_bone, [pkg.bone_index[n] for n in names])
    return np.where(own, pkg.body.w, 0).sum(1) > 0.5


def thumbs(src, dst, sk, cfg):
    """The copy with rebuilt thumbs and what that did to the standing body."""
    from hgpt_engine import thumb_base as tb
    from hgpt_engine.arm import ArmChain
    from hgpt_engine.girdle import GirdleSolver
    me, rest = standing(src, cfg)
    rec = tb.adapt_package(src, dst, sk, ArmChain(sk, GirdleSolver(sk, thorax_of(sk))), rest)
    m2, rest2 = standing(dst, cfg)
    d = np.linalg.norm(rest2 - rest, axis=1) * 1000
    seams = lambda T: np.unique(np.sort(np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1), axis=0, return_counts=True)[1]
    half = np.vstack([m2.tris[:, [0, 1]], m2.tris[:, [1, 2]], m2.tris[:, [2, 0]]])
    v = lambda P, T: float(np.einsum("ij,ij->", P[T[:, 0]], np.cross(P[T[:, 1]], P[T[:, 2]])) / 6 * 1000)
    a, b = seams(me.tris), seams(m2.tris)
    on = hands(ModelPackage(src), sk)
    reach = [float(np.linalg.norm(rest[(d > 0.05) & (rest[:, 0] * x > 0)] - sk.landmark_world(sk.fk({}), f"WJC_{s}"), axis=1).max() * 1000) if ((d > 0.05) & (rest[:, 0] * x > 0)).any() else 0.0
             for s, x in (("R", sk.anatomical_right[0]), ("L", -sk.anatomical_right[0]))]
    rec["check"] = {"points": len(rest), "points_moved": int((d > 0.05).sum()), "of_these_not_on_a_hand": int(((d > 0.05) & ~on).sum()), "largest_move_mm": round(float(d.max()), 1),
                    "farthest_moved_point_from_the_wrist_mm": [round(x, 1) for x in reach], "open_edges": [int((a == 1).sum()), int((b == 1).sum())],
                    "edges_with_more_than_two_sides": [int((a > 2).sum()), int((b > 2).sum())], "wrong_windings": int((np.unique(half, axis=0, return_counts=True)[1] > 1).sum()),
                    "volume_litres": [round(v(rest, me.tris), 4), round(v(rest2, m2.tris), 4)],
                    "self_crossings": [len(mo.intersecting_triangles(rest, me.tris)[0]), len(mo.intersecting_triangles(rest2, m2.tris)[0])]}
    return rec


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    src, profile, adapter, dst = a[:4]
    sk, cfg = Skeleton.from_profile(profile), load_config(adapter)
    before = None
    with tempfile.TemporaryDirectory(prefix="hgpt_copy_") as tmp:
        if opt.get("thumbs") == "yes":
            before = thumbs(src, Path(tmp) / Path(src).name, sk, cfg)
            src = Path(tmp) / Path(src).name
        me, rest = standing(src, cfg)
        finer = (hands(ModelPackage(src), sk), float(opt["hand-edge"]) / 1000) if "hand-edge" in opt else None
        near = (float(opt.get("armpit-reach", 70)) / 1000, float(opt["armpit-edge"]) / 1000) if "armpit-edge" in opt else None
        r = hf.adapt_package(src, dst, sk, thorax_of(sk), rest, finer=finer, round_fold=near, weights=ww.rule(sk) if opt.get("wrists") == "yes" else None,
                             also=fw.parting(sk) if opt.get("fingers") == "yes" else None)
    m2, rest2 = standing(dst, cfg)
    r["check"] = hf.check_copy(rest, me.tris, rest2, m2.tris)
    if before is not None:
        r["thumbs"] = before
    c = r["check"]
    print(json.dumps(r, indent=1))
    if "report" in opt:
        Path(opt["report"]).write_text(json.dumps(r, indent=1))
    ok = c["largest_move_of_an_original_point_mm"] < 0.05 and c["open_edges"][1] <= c["open_edges"][0] and c["edges_with_more_than_two_sides"][1] <= c["edges_with_more_than_two_sides"][0] \
        and not c["wrong_windings"] and c["self_crossings"][1] <= c["self_crossings"][0]
    if before is not None:
        q = before["check"]
        ok = ok and q["open_edges"][1] <= q["open_edges"][0] and q["edges_with_more_than_two_sides"][1] <= q["edges_with_more_than_two_sides"][0] and not q["wrong_windings"] \
            and q["self_crossings"][1] <= q["self_crossings"][0]
    print("the copy is sound" if ok else "THE COPY HAS A FAULT, see the numbers above")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
