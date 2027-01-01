#!/usr/bin/env python3
"""Give coarse parts of a finished person (ears, corners of the jaw) a finer, rounded net.

    python3 tools/round_part.py CASE_play.json PARTS.json OUT_FOLDER TAG

PARTS.json: {"format": "hgpt.round_part/1", "parts": [...]}, the parts as hgpt_engine/rounding.py describes them, in metres of the standing model; private model
data. Writes, beside the old files, a copy of the package and of the playable form, and a play case that joins them. Nothing is overwritten. Bone weights,
shapes and picture coordinates of the new points are mixtures of their neighbours'. Run it before tools/add_life.py."""
import copy
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from add_life import finer_form, finer_package                          # noqa: E402
from hgpt_engine import rounding                                       # noqa: E402
from hgpt_engine.case import Case                                      # noqa: E402
from hgpt_engine.deform import skin_matrices                           # noqa: E402
from hgpt_engine.eyelids import point_normals                          # noqa: E402


def seams(package, T, mesh=0):
    """What differs on the two sides of a seam of the body: picture coordinates and material, at every corner of its triangles."""
    p = np.load(package / "package.npz")
    at = p[f"m{mesh}_poly_start"][:, None] + np.arange(3)
    if not np.array_equal(p[f"m{mesh}_loop_v"][at], T):
        raise ValueError("the triangles of the package are in another order")
    what = [np.repeat(p[f"m{mesh}_poly_mat"][:, None, None].astype(float), 3, 1)]
    if f"m{mesh}_uv" in p:
        what.append(p[f"m{mesh}_uv"][at].astype(float))
    return np.concatenate(what, 2)


def main(case, parts, folder, tag):
    case, folder = Path(case), Path(folder)
    spec, d = json.loads(case.read_text()), json.loads(Path(parts).read_text())
    if d.get("format") != "hgpt.round_part/1":
        raise ValueError("the file of the parts must have the format hgpt.round_part/1")
    out = {q: folder / f"{tag}_{q}" for q in ("package", "run.npz", "play.json", "round.json")}
    if any(p.exists() for p in out.values()):
        raise ValueError("one of the files exists already; nothing is overwritten")
    folder.mkdir(parents=True, exist_ok=True)
    st = Case.load(case).stage
    if st.runtime is None:
        raise ValueError("build the playable form first (tools/build_runtime.py)")
    r = st.runtime.meshes[st.body.name]
    X, T = np.asarray(st.rest(st.body), float), np.asarray(st.body.tris)
    at = lambda p: Path(p) if Path(p).is_absolute() else case.parent / p
    net = rounding.made(X, T, d["parts"], seams(at(spec["package"]), T))
    Y, before = net.X, np.asarray(net.mixture() @ X)
    gone = np.linalg.norm(Y[:len(X)] - X, axis=1)
    divided = np.zeros(len(T), bool)
    divided[net.up[np.bincount(net.up, minlength=len(T))[net.up] > 1]] = True
    if not divided.any() and not gone.max():
        raise ValueError("no triangle lies in one of these parts")
    inside = divided | (gone[T] > 0).any(1)
    inside[net.up[~net.whole()]] = True
    touched = np.unique(net.T[inside[net.up]])
    shaped = np.intersect1d(r.vertices, np.unique(T[inside])) if len(r.vertices) else np.zeros(0, int)
    weakest = float(r.weights[np.unique(T[inside])].max(1).min())
    N = point_normals(Y, net.T)
    off = np.einsum("ij,ij->i", Y - before, N)
    old = copy.copy(r)
    finer_form(r, net)
    r.base = Y
    r.n0[touched] = rounding.light(r.n0, N, rounding.most_share(before, d["parts"]))[touched]
    ride = rounding.carried(old, r, net.mixture(), [(f, skin_matrices(st.pkg, st.pose(f))) for f in range(len(r.curve))])
    finer_package(at(spec["package"]), out["package"], net, points=Y, note="ears or other coarse parts in a finer, rounded net")
    st.runtime.save(out["run.npz"])
    spec.update(package=str(out["package"].resolve()), runtime=str(out["run.npz"].resolve()))
    out["play.json"].write_text(json.dumps(spec, indent=1))
    L = lambda P, t: np.linalg.norm(P[t[:, [0, 1, 2]]] - P[t[:, [1, 2, 0]]], axis=2)
    told = {"case": tag, "status": "DRAFT, not approved", "triangles_divided": int(divided.sum()), "points": [len(X), len(Y)],
            "old_points_moved_mm": [float(np.median(gone[gone > 0]) * 1000), float(gone.max() * 1000)],
            "surface_moved_mm_50_99_most": [float(q) for q in np.percentile(np.abs(off[touched]) * 1000, [50, 99, 100])], "edge_mm_before_after": [float(np.median(L(X, T[inside])) * 1000), float(np.median(L(Y, net.T[inside[net.up]])) * 1000)],
            "points_of_the_part_with_movement_shapes": int(len(shaped)), "smallest_share_of_the_leading_bone": weakest,
            "shapes_worked_out_anew": {"points": ride["points"], "off_the_skin_mm_before_after": [ride["off_before_m"] * 1000, ride["off_after_m"] * 1000]}}
    out["round.json"].write_text(json.dumps(told, indent=1))
    print(json.dumps(told, indent=1))
    print("written", out["play.json"])


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])
