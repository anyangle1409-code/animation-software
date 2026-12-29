"""Solve the soft tissue of one shoulder and arm for every distinct pose of a motion (offline authoring, needs scipy).

    python3 tools/solve_tissue.py PACKAGE PROFILE ADAPTER MOTION SIDE OUT.npz [--solver v04|v03] [--cell MM] [--half F,F] [--frames F,F] [--state DIR]
                                  [--warm DIR] [--flesh-only 1] [--skin key=value,key=value] [--flesh key=value,key=value] [--study 1]

Reads the private model package, never writes to it. The result (private as well) holds, for one side, the owned
vertices, their hand-over weights and the solved skin for each distinct pose, plus the solver's own record.
Garments (package role "garment") are carried by the same flesh and stored alongside.
``--solver v03`` repeats the settings of engine v0.3 exactly (15 muscles, no tension in stretched muscles, no hidden fold). The default uses the
27 muscles, the tension, and the hidden fold between arm and trunk when the package is an adapted copy that has one (tools/make_fold.py).
Every pose is solved twice: at rest, then near its own path evened out over the exercise's timeline, because tissue is damped and cannot snap into a fold.
``--state DIR`` keeps the solved flesh of every pose (both times), so the skin can be worked on without solving the flesh again.
``--skin time_passes=0,bend_open_mm=25`` tries other settings of the skin step (hgpt_engine/skin_layer.py); they are written into the result's record.
``--flesh trapezius_glide=0.04`` does the same for the flesh (hgpt_engine/tissue.py); use a state folder of its own for every such setting.
``--study 1`` allows a recorded reference as MOTION: the same bones with the engine's flesh and skin, to compare two surfaces. Refused otherwise.
``--begin OLD.npz`` keeps the solved skins of an earlier run with the same flesh and only parts tangled poses and evens them over time.
``--warm DIR`` starts every pose from the flesh of a nearly identical motion (same frame numbers); it is still solved to the same tolerance.
"""
from __future__ import annotations

import json
import sys
import time
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.adapter import load_config, thorax_of          # noqa: E402
from hgpt_engine.carrier import Carrier                          # noqa: E402
from hgpt_engine.deform import ModelPackage, blend_matrices, skin_matrices  # noqa: E402
from hgpt_engine.hidden_fold import load_fold                   # noqa: E402
from hgpt_engine.muscle_layer import MuscleLayer                 # noqa: E402
from hgpt_engine.ownership import make_evaluator                 # noqa: E402
from hgpt_engine.reference_clip import refuse                    # noqa: E402
from hgpt_engine.skeleton import Skeleton                        # noqa: E402
from hgpt_engine.skeleton_checks import interpolate_basis, motion_bases  # noqa: E402
from hgpt_engine import skin_layer, tissue                      # noqa: E402
from hgpt_engine.timeline import closes                        # noqa: E402


def distinct(bases, names, tol=1e-7):
    """Group frames with the same pose of the named bones: (representative frames, index per frame)."""
    reps, index, keys = [], [], []
    for f, b in enumerate(bases):
        k = np.concatenate([np.asarray(b.get(n, np.eye(4)))[:3].ravel() for n in names])
        for i, q in enumerate(keys):
            if np.abs(q - k).max() < tol:
                index.append(i)
                break
        else:
            keys.append(k)
            reps.append(f)
            index.append(len(reps) - 1)
    return reps, index


def settings(text, known):
    """``key=value,key=value`` as a dictionary; a pair of numbers is written as 0.02:0.06. Unknown keys are an error, not ignored."""
    out = {}
    for q in filter(None, text.split(",")):
        k, v = q.split("=")
        if k not in known:
            raise SystemExit(f"unknown setting: {k}")
        out[k] = tuple(float(x) for x in v.split(":")) if ":" in v else type(known[k])(float(v))
    return out


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    pkg_dir, profile, adapter, motion, side, out = a[:6]
    t0 = time.time()
    sk, pkg, cfg = Skeleton.from_profile(profile), ModelPackage(pkg_dir), load_config(adapter)
    me, m = pkg.body, json.loads(Path(motion).read_text())
    if opt.get("study") != "1":                                  # flesh and skin on a recorded reference: only to compare surfaces, never for a movement of the engine
        refuse(m, "solve_tissue.py")
    ev, th = make_evaluator(pkg, cfg), thorax_of(sk)
    B = [ev.on_the_trunk(b) for b in motion_bases(m)]            # solved on a standing trunk; Stage carries the result along when the trunk moves
    rest = me.with_keys(ev.key_values(me, ev.pose({})))
    solver = opt.get("solver", "v04")
    if solver not in ("v03", "v04"):
        raise SystemExit(f"unknown solver {solver}")
    new = solver == "v04"
    fold = load_fold(pkg_dir)[side] if new and (Path(pkg_dir) / "fold.npz").exists() else None
    M = MuscleLayer(sk, th, side, "v3" if new else "v2")
    T = tissue.ShoulderTissue(sk, th, side, rest, me.tris, muscles=M, fold=fold, options={**({} if new else tissue.V03), **settings(opt.get("flesh", ""), tissue.DEFAULTS), "cell_mm": float(opt.get("cell", 11))})
    M.bind(T.lattice, *((T.joint | T.axilla, "all") if new else (T.joint, "near")))
    K = skin_layer.SkinLayer(rest, me.tris, T.idx, T.w, {**(skin_layer.SHOULDER if new else {}), **settings(opt.get("skin", ""), skin_layer.DEFAULTS)}, fold=fold)
    worn = {}
    for g in pkg.meshes:
        if g.role == "garment":
            co = g.with_keys(ev.static_values(g))
            q = T.own(co, g.tris)
            if len(q.idx):
                worn[g.name] = (q, [])
    bones = [sk.side_bone(b, side) for b in ("clavicle", "scapula", "upperarm", "forearm")]
    reps, index = distinct(B, bones)
    poses = [(float(f), B[f]) for f in reps]
    for h in [float(x) for x in opt.get("half", "").split(",") if x]:    # truth between frames, for runtime checks
        poses.append((h, interpolate_basis(B[int(h)], B[int(h) + 1], h - int(h))))
    if "frames" in opt:
        w = [float(x) for x in opt["frames"].split(",")]
        poses = [p for p in poses if p[0] in w]
    print(f"{sk.meta.get('model', '')} {side}: {len(T.lattice)} cells, {len(T.idx)} skin vertices, {len(poses)} distinct poses, set-up {time.time() - t0:.1f}s", flush=True)
    leak = float(np.abs(T.skin(T.lattice.q, ev.pose({})) - rest[T.idx]).max() * 1000)
    poses.sort(key=lambda p: p[0])                               # in the order of the exercise, so that every solve starts from its neighbour
    state = Path(opt["state"]) if "state" in opt else None
    if state:
        state.mkdir(parents=True, exist_ok=True)
    kept = lambda f: state / f"x_{f:g}.npy" if state else None
    cached = lambda f: state is not None and kept(f).exists() and np.load(kept(f), mmap_mode="r").shape == T.lattice.q.shape
    warm = Path(opt["warm"]) if "warm" in opt else None

    def near(f):
        p = warm / f"x_{f:g}.npy" if warm else None
        if p is not None and p.exists() and np.load(p, mmap_mode="r").shape == T.lattice.q.shape:
            return np.load(p)
    x = T.lattice.q.copy()
    if not cached(poses[0][0]) and near(poses[0][0]) is None:
        for u in np.linspace(0, 1, 7)[1:]:
            x, info = T.solve(ev.pose(interpolate_basis({}, poses[0][1], u)), x, iterations=15)
    res, rec, vol, flesh, xs = {}, [], T.lattice.rest_volume_share(), [], []
    Ps = [ev.pose(b) for _, b in poses]
    share = lambda x: round(float((np.linalg.det(T.lattice.deformation(x)) * vol).sum()), 4)
    for (f, b), P in zip(poses, Ps):
        if cached(f):
            x, info = np.load(kept(f)), {"iterations": 0, "inverted_cells": int((np.linalg.det(T.lattice.deformation(np.load(kept(f)))) <= 0).sum())}
        else:
            w = near(f)
            x, info = T.solve(P, x if w is None else w, iterations=45 if not rec else 30)
            if state:
                np.save(kept(f), x)
        info["flesh_volume_ratio"] = share(x)
        rec.append({"frame": f, "flesh": info})
        xs.append(x)
        print(f"  frame {f:g} {info}, {time.time() - t0:.0f}s", flush=True)
    # which pose every frame shows, as far as it is among those solved here; between-frame poses are shown by none and stay at rest
    at = {f: i for i, (f, _) in enumerate(poses)}
    shown = [at[float(reps[i])] for i in index if float(reps[i]) in at]
    loop = "frames" not in opt and closes(B[0], B[-1])
    if T.opt["steady"] and len(poses) > 2:                       # once more near the path evened out over time
        tag = zlib.crc32(json.dumps([[f for f, _ in poses], shown, loop]).encode())
        again = state / f"steady_{T.opt['steady']:g}_{T.opt['steady_weight']:g}_{tag:08x}" if state else None
        if again:
            again.mkdir(exist_ok=True)
        path = T.evened(xs, Ps, shown, loop)
        for i, ((f, _), P) in enumerate(zip(poses, Ps)):
            q = again / f"x_{f:g}.npy" if again else None
            if q is not None and q.exists() and np.load(q, mmap_mode="r").shape == xs[i].shape:
                x, info = np.load(q), {"iterations": 0, "inverted_cells": int((np.linalg.det(T.lattice.deformation(np.load(q))) <= 0).sum())}
            else:
                x, info = T.solve(P, path[i], iterations=30, near=(path[i], T.opt["steady_weight"]))
                if q is not None:
                    np.save(q, x)
            info.update(flesh_volume_ratio=share(x), largest_change_mm=round(float(np.linalg.norm(x - xs[i], axis=1)[T._watch if hasattr(T, "_watch") else slice(None)].max()) * 1000, 2))
            rec[i]["steadied"], xs[i] = info, x
            print(f"  frame {f:g} steadied {info}, {time.time() - t0:.0f}s", flush=True)
    if "flesh-only" not in opt:
        for x, P in zip(xs, Ps):
            flesh.append((T.skin(x, P), T.skin_gradient(x), T.relief(P)))
            for g in worn.values():
                g[1].append(T.skin(x, P, g[0]))
    if "flesh-only" in opt:
        return
    more = {}
    if new:                                                      # the slide of the skin is compared over time as seen from the bones that carry it
        more = {"index": shown, "loop": loop, "turns": [K.turn(blend_matrices(me, skin_matrices(pkg, P))[T.idx][:, :, :3]) for P in Ps]}
    if "begin" in opt:                                          # the flesh is the same: only untangle and even out the skins of an earlier run
        old = np.load(opt["begin"])
        at = {float(f): i for i, f in enumerate(old["frames"])}
        if not np.array_equal(old["idx"], T.idx):
            raise SystemExit("the earlier run is of another skin")
        more["begin"] = [old["P"][at[float(f)]] for f, _ in poses]
    Y, sk_rec = K.relax_sequence(*zip(*flesh), **more)
    if new:                                                      # beside a deeply bent elbow the solved skin hands over to skin that lies centimetres away from it
        share = np.zeros(me.n)
        share[T.idx] = T.w
        C = Carrier(pkg, ev, sk, cfg, lambda q: share if q.name == me.name else np.zeros(q.n), turn=m.get("forearm_turn"))
        for i, P in enumerate(Ps):
            Y[i], before, after = K.joined(Y[i], C.positions(me, P, True)[T.idx], T.w)
            sk_rec[i]["crossings_at_hand_over"] = [before, after]
    for r, y, s in zip(rec, Y, sk_rec):
        res[r["frame"]], r["skin"] = y, s
        print(f"  frame {r['frame']:g} skin {s}", flush=True)
    print(f"  skin done, {time.time() - t0:.0f}s", flush=True)
    order = sorted(res)
    srt = np.argsort([f for f, _ in poses])
    extra = {}
    for i, (name, g) in enumerate(worn.items()):
        extra.update({f"g{i}_name": name, f"g{i}_idx": g[0].idx, f"g{i}_w": g[0].w, f"g{i}_P": np.stack(g[1])[srt].astype(np.float32)})
    np.savez_compressed(out, **extra, idx=T.idx, w=T.w, frames=np.array(order), P=np.stack([res[f] for f in order]).astype(np.float32),
                        rep_of_frame=np.array([reps[i] for i in index], float),
                        meta=json.dumps({"side": side, "leak_mm": leak, "options": {**T.opt, "skin": K.o}, "record": rec, "cells": len(T.lattice), "solver": solver, "hidden_fold": fold is not None,
                                         "seconds": round(time.time() - t0, 1), "muscle_spec": M.spec["id"]}))
    print("saved", out, f"{time.time() - t0:.0f}s")


if __name__ == "__main__":
    main(sys.argv[1:])
