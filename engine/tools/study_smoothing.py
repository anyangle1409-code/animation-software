"""What a model's Blender-only smoothing really does: skin before and after every modifier, over whole movements.

    python3 tools/study_smoothing.py SOURCE.blend OUT.json CASE.json [CASE2.json ...] [--source-press 1] [--step 1] [--keep DIR] [--recorded DIR] [--workers 4]

The source file is opened read-only and never saved. In memory the body is copied once per stage, each copy with one more part of the modifier stack
switched on, so every stage is Blender's own evaluation of the same pose:

    keys off   skin weights only (standing shape, no correctives)
    keys       with the model's corrective shapes = everything before the smoothing
    <name>     after each smoothing modifier in the order of the stack
    complete   after the geometry-node shape layers (masks stay off, so that all stages have the same vertices)

Every distinct pose of every CASE (an engine motion on this model) and, with ``--source-press``, of the file's own action is measured: movement of the skin
caused by each step, by body area; how much of it is broad reshaping instead of removing small bumps; stretch, squeeze, self-crossings, sharp edges, armpit
folds and volume before and after; and how many runtime shapes it would take to play it without Blender.
The report has no coordinates. ``--keep`` stores the surfaces (PRIVATE); ``--recorded`` measures such surfaces again without Blender.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hgpt_engine import axilla as ax                               # noqa: E402
from hgpt_engine import meshops as mo                              # noqa: E402
from hgpt_engine.case import Case                                  # noqa: E402
from hgpt_engine.diagnosis import Zones                            # noqa: E402
from hgpt_engine.parallel import Workers                           # noqa: E402
from hgpt_engine.smoothing import low_pass, moved                  # noqa: E402

_J = {}


# ------------------------------------------------------------------ Blender: one copy per stage
def record(blend, body, cases, source_press, step):
    """{motion: (frames, {stage: (poses, vertices, 3)})}, [stage names], rest (vertices, 3)"""
    import bpy
    from blender_reference import apply_motion_frame, helper_bones
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    sc = bpy.context.scene
    ob = bpy.data.objects[body]
    arm = ob.parent
    for o in list(bpy.data.objects):                             # only the body and its rig are needed
        if o not in (ob, arm) and o.type in ("MESH", "CURVE"):
            o.hide_viewport = True
    mods = [m.name for m in ob.modifiers]
    kind = {m.name: m.type for m in ob.modifiers}
    smooth = [m for m in mods if kind[m] == "CORRECTIVE_SMOOTH"]
    masks = [m for m in mods if kind[m] == "MASK"]
    first = mods.index(smooth[0])
    upto = {"keys": mods[:first]}
    for m in smooth:
        upto[m] = mods[:mods.index(m) + 1]
    upto["complete"] = [m for m in mods if m not in masks]
    copies = {}
    for n, on in {"keys off": mods[:first], **upto}.items():
        c = ob.copy()
        c.name = "stage_" + n
        if n == "keys off":
            c.data = ob.data.copy()
        sc.collection.objects.link(c)
        c.hide_viewport = c.hide_render = False
        for m in c.modifiers:
            m.show_viewport = m.name in on
        copies[n] = c
    ob.hide_viewport = True
    off = copies["keys off"].data.shape_keys
    driven = {d.data_path.split('"')[1] for d in off.animation_data.drivers}
    for d in list(off.animation_data.drivers):
        off.animation_data.drivers.remove(d)
    for k in off.key_blocks[1:]:
        if k.name in driven:
            k.value = 0.0

    def read():
        dg = bpy.context.evaluated_depsgraph_get()
        out = {}
        for n, c in copies.items():
            e = c.evaluated_get(dg)
            me = e.to_mesh()
            x = np.empty(len(me.vertices) * 3, np.float32)
            me.vertices.foreach_get("co", x)
            e.to_mesh_clear()
            out[n] = x.reshape(-1, 3)
        return out

    got = {}
    if source_press:
        fr, S = list(range(sc.frame_start, sc.frame_end + 1, step)), []
        for f in fr:
            sc.frame_set(f)
            S.append(read())
        got["the file's own press"] = (fr, {n: np.stack([s[n] for s in S]) for n in copies})
    # the engine's motions: the file's own time curves (breathing, blinking, bones) are taken off, its drivers stay
    held = {"R54_BREATH": 0.0}
    for d in (ob.data.shape_keys, off):
        if d.animation_data and d.animation_data.action:
            names = {fc.data_path.split('"')[1] for lay in d.animation_data.action.layers for st in lay.strips for cb in st.channelbags for fc in cb.fcurves}
            d.animation_data.action = None
            for k in names:
                d.key_blocks[k].value = held.get(k, 0.0)
    arm.animation_data.action = None
    helpers = helper_bones(arm)
    for b in arm.pose.bones:
        if b.name not in helpers:
            b.matrix_basis.identity()
    bpy.context.view_layer.update()
    rest = read()
    for label, motion, frames in cases:
        S = []
        for f in frames:
            apply_motion_frame(arm, motion["frames"][f], helpers)
            bpy.context.view_layer.update()
            S.append(read())
        got[label] = (frames, {n: np.stack([s[n] for s in S]) for n in copies})
    return got, list(copies), rest


def store(folder, got, stages, rest):
    folder.mkdir(parents=True, exist_ok=True)
    for i, (n, v) in enumerate(got.items()):
        np.savez(folder / f"motion_{i}.npz", label=n, frames=v[0], **{f"stage_{k}": v[1][s] for k, s in enumerate(stages)})
    np.savez(folder / "standing.npz", stages=stages, **{f"stage_{k}": rest[s] for k, s in enumerate(stages)})


def load(folder):
    z = np.load(folder / "standing.npz")
    stages = [str(s) for s in z["stages"]]
    got = {}
    for p in sorted(folder.glob("motion_*.npz")):
        m = np.load(p)
        got[str(m["label"])] = ([int(f) for f in m["frames"]], {s: m[f"stage_{k}"] for k, s in enumerate(stages)})
    return got, stages, {s: z[f"stage_{k}"] for k, s in enumerate(stages)}


# ------------------------------------------------------------------ measuring one pose
def _measure(a):
    label, k = a
    J = _J
    X = {n: J["data"][label][1][n][k].astype(float) for n in J["stages"]}
    out, V = {"frame": J["data"][label][0][k], "stages": {}, "steps": {}}, {n: J["zones"].ratios(x) for n, x in X.items()}
    for n, x in X.items():
        r, ok = mo.edge_stretch(J["rest"], x, J["edges"])
        r = np.where(ok, r, np.nan)
        z = J["zone"][J["edges"]].any(1)
        pairs = mo.intersecting_triangles(x, J["tris"], subset=J["near"])[0]
        sharp = [J["creases"][s].measure(x) for s in "RL"]
        out["stages"][n] = {"stretch p99.9": float(np.nanpercentile(r[z], 99.9)), "stretch max": float(np.nanmax(r[z])), "squeeze p0.1 (1/x)": float(1 / np.nanpercentile(r[z], 0.1)),
                            "crossings": len({tuple(sorted(p)) for p in pairs.tolist()} - J["rest_pairs"]), "body volume change %": float((mo.signed_volume(x, J["tris"]) / J["volume"] - 1) * 100),
                            "sharp new ridges mm": float(sum(q[0] for q in sharp) * 1000), "sharp new creases mm": float(sum(q[1] for q in sharp) * 1000),
                            "invalid edges": int(((r > 2.2) | (r < 0.25)).sum()),
                            "curvature rms 1/m": float(np.sqrt(np.mean(np.clip(mo.mean_curvature_normal(x, J["tris"])[J["zone"]], -400, 400) ** 2)))}
    order = [n for n in J["stages"] if n != "keys off"]
    for before, after in list(zip(order, order[1:])) + [(order[0], [n for n in order if n != "complete"][-1]), (order[0], "complete")]:
        d = X[after] - X[before]
        name = after if (before, after) in zip(order, order[1:]) else f"{'all smoothing' if after != 'complete' else 'everything after the correctives'}"
        N = mo.vertex_normals(X[before], J["tris"])
        r, ok = mo.edge_stretch(J["rest"], X[before], J["edges"])
        bad = np.zeros(len(d), bool)
        bad[J["edges"][ok & ((r > 2.2) | (r < 0.25))].ravel()] = True
        out["steps"][name] = {**moved(d, N, J["area"], J["low"], J["regions"], mo.grow(bad, J["edges"], 3)),
                              "volume_change_% of standing": {f"{q}:{s}": (V[after][q, s] - V[before][q, s]) * 100 for q, s in V[before]}}
    return label, k, out


def shapes_needed(D, limits=(0.15, 0.5, 1.0)):
    """How many fixed shapes with one weight curve each are needed to play a set of displacement fields, for several tolerances (mm)."""
    A = D.reshape(len(D), -1).astype(float)
    U, s, Vt = np.linalg.svd(A, full_matrices=False)
    out = {}
    for t in limits:
        for k in range(len(s) + 1):
            if np.linalg.norm(((U[:, :k] * s[:k]) @ Vt[:k] - A).reshape(len(D), -1, 3), axis=2).max() * 1000 < t:
                out[f"{t:g} mm"] = k
                break
    return out


def summary(rows):
    """Over all poses: the largest and the average of every number, and the pose of the largest."""
    out = {}
    for k in rows[0]:
        if isinstance(rows[0][k], dict):
            out[k] = summary([r[k] for r in rows if k in r])
        elif isinstance(rows[0][k], (int, float)) and k != "frame":
            v = np.array([r.get(k, np.nan) for r in rows], float)
            i = int(np.nanargmax(np.abs(v))) if np.isfinite(v).any() else 0
            out[k] = {"worst": round(float(v[i]), 3), "mean": round(float(np.nanmean(v)), 3), "pose": i}
    return out


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    t0, args = time.time(), [x for i, x in enumerate(a) if not x.startswith("--") and (i == 0 or not a[i - 1].startswith("--"))]
    blend, out_path, case_files = args[0], args[1], args[2:]
    cases = [Case.load(c) for c in case_files]
    st = cases[0].stage
    from extract_model_blender import sha256
    if sha256(blend) != st.pkg.meta.get("source_sha256"):
        print("note: the model package was made from another file than", Path(blend).name)
    todo = []
    for c in cases:
        seen, fr = {}, []
        for f in range(c.stage.n):
            k = np.round(np.concatenate([np.asarray(v)[:3].ravel() for _, v in sorted(c.stage.bases[f].items())]), 7).tobytes()
            if k not in seen:
                seen[k] = f
                fr.append(f)
        todo.append((f"{c.version} press", c.motion, fr))
    keep = Path(opt["keep"]) if "keep" in opt else None
    if "recorded" in opt:                                        # surfaces kept by an earlier run: no Blender needed
        got, stages, rest0 = load(Path(opt["recorded"]))
    else:
        got, stages, rest0 = record(blend, st.body.name, todo, "source-press" in opt, int(opt.get("step", 1)))
        if keep:
            store(keep, got, stages, rest0)
    print(f"recorded {sum(len(v[0]) for v in got.values())} poses x {len(stages)} stages, {time.time() - t0:.0f}s", flush=True)
    R, m = st.regions(), st.body
    rest = rest0["keys"].astype(float)
    zone = {s: mo.grow(R.mask("front_fold", "back_fold", "armpit_hollow", "armpit_inner_wall", "armpit_outer_wall", side=s), m.edges, 6) for s in "RL"}
    area = np.zeros(m.n)
    np.add.at(area, m.tris, np.linalg.norm(np.cross(rest[m.tris[:, 1]] - rest[m.tris[:, 0]], rest[m.tris[:, 2]] - rest[m.tris[:, 0]]), axis=1)[:, None] / 6)
    touched = R.v02_shoulder.copy()                             # the shoulder, and all skin that any stage moves differently from another
    for _, v in got.values():
        for n in stages[1:]:
            touched |= np.linalg.norm(v[n] - v["keys"], axis=2).max(0) > 1e-5
    near = np.where(touched[m.tris].any(1))[0]
    _J.update(near=near, data=got, stages=stages, rest=rest, tris=m.tris, edges=m.edges, zone=R.v02_shoulder, rest_pairs={tuple(sorted(p)) for p in mo.intersecting_triangles(rest, m.tris, subset=near)[0].tolist()},
              volume=mo.signed_volume(rest, m.tris), creases={s: ax.EdgeCreases(rest, m.tris, zone[s]) for s in "RL"}, area=area, low=low_pass(rest, m.tris, 0.015), regions=R, zones=Zones(SimpleNamespace(regions=R, tris=m.tris, rest=rest)))
    out = {"format": "hgpt.smoothing_study/1", "model": cases[0].label, "standing_pose": {}, "motions": {}}
    order = [n for n in stages if n != "keys off"]
    for before, after in zip(order, order[1:]):
        d = np.linalg.norm(rest0[after] - rest0[before], axis=1) * 1000
        out["standing_pose"][after] = {"moves_skin_mm_max": round(float(d.max()), 3), "vertices_moved_over_0.1_mm": int((d > 0.1).sum())}
    jobs = [(n, k) for n, v in got.items() for k in range(len(v[0]))]
    rows = {n: [None] * len(v[0]) for n, v in got.items()}
    with Workers(int(opt.get("workers", 4))) as ex:
        for n, k, r in ex.map(_measure, jobs, chunksize=2):
            rows[n][k] = r
    for n, q in rows.items():
        S = got[n][1]
        last = [s for s in order if s != "complete"][-1]
        smooth = S[last] - S["keys"]
        i = np.where(np.linalg.norm(smooth, axis=2).max(0) > 5e-5)[0]
        D = S["complete"] - S["keys"]
        j = np.where(np.linalg.norm(D, axis=2).max(0) > 5e-5)[0]
        out["motions"][n] = {"coverage": f"{len(q)} poses = every distinct pose of the motion" if opt.get("step", "1") == "1" or n != "the file's own press" else f"every {opt['step']}. frame only", "frames": got[n][0],
                             "stages": summary([r["stages"] for r in q]), "steps": summary([r["steps"] for r in q]),
                             "runtime_shapes_needed": {"all smoothing": {**shapes_needed(smooth[:, i]), "vertices": len(i)}, "everything after the correctives": {**shapes_needed(D[:, j]), "vertices": len(j)}}}
    out["seconds"] = round(time.time() - t0, 1)
    Path(out_path).write_text(json.dumps(out, indent=1))
    for n, v in out["motions"].items():
        print("==", n, v["coverage"], v["runtime_shapes_needed"])
        for s, q in v["stages"].items():
            print(f"   {s:24s}", "  ".join(f"{k} {x['worst']:g}" for k, x in q.items()))
        for s, q in v["steps"].items():
            print(f"   {s:34s}", "  ".join(f"{k} {x['worst']:g}/{x['mean']:g}" for k, x in q.items() if "worst" in x))
    print("standing pose", out["standing_pose"])
    print(f"{out_path}  {out['seconds']} s")


if __name__ == "__main__":
    main(sys.argv[1:])
