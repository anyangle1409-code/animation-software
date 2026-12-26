"""Are a model's own corrective shapes in the right pose, do they work against each other, and what do they cause?

    python3 tools/audit_correctives.py CASE.json OUT.json [--authored POSES.npz] [--frames 0,20,45] [--parts audit,shares,pose_space] [--workers 4]

``--authored``: bone poses of the source file's own motion (arrays ``names``, ``pose``, ``rest``), for models whose adapter names no build recipe.

audit       every driven shape against the pose it was made in, for every frame; pairs that work against each other; what a single raised arm does to the
            other side; what is left in the standing pose
shares      at the given frames: how much of the stretch, squeeze, volume change and self-crossing each family of shapes causes (Shapley shares over all
            on/off combinations, on the model's own skinning, before the engine's flesh)
pose_space  the engine's solved skin as pose-space shapes: built from every third pose, tested on the others, and what they do outside their poses
Nothing is changed in the model. The report contains names, angles and millimetres, no coordinates.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import correctives as co                          # noqa: E402
from hgpt_engine import meshops as mo                              # noqa: E402
from hgpt_engine.case import Case                                  # noqa: E402
from hgpt_engine.deform import apply, rest_delta                   # noqa: E402
from hgpt_engine.isb import Frames                                 # noqa: E402
from hgpt_engine.parallel import Workers                           # noqa: E402

_G = {}


def side_of(sk, name):
    """Anatomical side of a key from its bone suffix (ELBOW_L_90, CREST_R44_L), or both."""
    m = [q for q in name.split("_") if q in ("L", "R")]
    return "both" if not m else "R" if sk.side_bone("hand", "R").endswith("_" + m[-1].lower()) else "L"


def authored(sk, cfg, ev, mesh, npz=None):
    """{key: {"side", "poses", "why"}} from the adapter's build recipes or from the source file's own motion."""
    spec, out = cfg["deformation"].get("authored_poses", {}), {}
    for k, a in spec.get("keys", {}).items():
        B, q = {}, {x: v for x, v in a.items() if x != "side"}
        for s in "RL" if a["side"] == "both" else a["side"]:
            B.update(co.recipe_basis(sk, s, **q))
        P = sk.fk(B)
        words = ", ".join(f"{x.replace('_', ' ')} {v:g}" for x, v in q.items())
        out[k] = {"side": a["side"], "poses": [co.ArmPose.of(sk, P, "R" if a["side"] == "both" else a["side"])], "why": words, "own_value": ev.key_values(mesh, ev.pose(B))[k]}
    if npz is not None:
        z = np.load(npz)
        names = [str(n) for n in z["names"]]
        poses = [dict(zip(names, p)) for p in z["pose"].astype(float)]
        val = [ev.key_values(mesh, p) for p in poses]
        F0 = {s: Frames(sk, sk.fk({}), s) for s in "RL"}
        arm = {s: [co.ArmPose.of(sk, p, s, F0[s]) for p in poses] for s in "RL"}
        for k in mesh.key_drivers:
            v = np.abs([q[k] for q in val])
            if v.max() < 0.02:
                continue
            i, s = np.where(v >= 0.8 * v.max())[0], side_of(sk, k)
            use = i[np.unique(np.linspace(0, len(i) - 1, min(len(i), 12)).round().astype(int))]
            out[k] = {"side": s, "poses": [arm["R" if s == "both" else s][j] for j in use], "why": f"the source's own press, frames {int(z['frames'][i[0]])}-{int(z['frames'][i[-1]])}", "own_value": float(v.max())}
    for n, keys in families(cfg, mesh).items():
        for k in keys:
            if k in out:
                out[k]["uses"] = cfg["deformation"]["corrective_families"][n].get("depends_on")
    return out


def families(cfg, mesh):
    """{family: its driven keys} as the adapter groups them."""
    out = {}
    for n, f in cfg["deformation"]["corrective_families"].items():
        k = [q for q in mesh.key_drivers if any(q.startswith(p + "_") or q == p for p in f.get("keys", []))]
        if k:
            out[n] = k
    return out


def _subset(a):
    f, on = a
    st, fam, m = _G["stage"], _G["families"], _G["stage"].body
    P = st.pose(f)
    v, s = st.ev.key_values(m, P), st.ev.static_values(m)
    use = dict(s)
    for n in on:
        use.update({k: v[k] for k in fam[n]})
    X = apply(st.matrices(m, f), m.with_keys(use))
    out = {}
    for z, mask in _G["zones"].items():
        E = _G["edges"][mask[_G["edges"]].any(1)]
        r = np.linalg.norm(X[E[:, 0]] - X[E[:, 1]], axis=1) / np.maximum(np.linalg.norm(_G["rest"][E[:, 0]] - _G["rest"][E[:, 1]], axis=1), 1e-9)
        out[f"stretch {z}"] = float(np.percentile(r, 99.9))
        out[f"squeeze {z}"] = float(1 / max(np.percentile(r, 0.1), 1e-6))
    pairs = mo.intersecting_triangles(X, m.tris)[0]
    out["crossings"] = float(len({tuple(sorted(p)) for p in pairs.tolist()} - _G["rest_pairs"]))
    out["body volume change %"] = float((mo.signed_volume(X, m.tris) / _G["volume"] - 1) * 100)
    return f, on, out


def shares(st, fam, frames, workers):
    m, R = st.body, st.regions()
    rest = np.asarray(st.rest(), float)
    names = list(fam)
    _G.update(stage=st, families=fam, edges=m.edges, rest=rest, volume=mo.signed_volume(rest, m.tris), zones={"shoulder and armpit": R.v02_shoulder, "elbows": R.mask("elbow")},
              rest_pairs={tuple(sorted(p)) for p in mo.intersecting_triangles(rest, m.tris)[0].tolist()})
    import itertools
    jobs = [(f, c) for f in frames for r in range(len(names) + 1) for c in itertools.combinations(names, r)]
    with Workers(workers) as ex:
        res = {(f, frozenset(c)): o for f, c, o in ex.map(_subset, jobs)}
    out = []
    for f in frames:
        for q in next(iter(res.values())):
            s = co.shares(names, lambda c: res[(f, frozenset(c))][q])
            out.append({"frame": f, "measure": q, **{k: ({n: round(x, 3) for n, x in v.items()} if isinstance(v, dict) else [sorted(v[0]), round(v[1], 3)] if k == "best" else round(v, 3)) for k, v in s.items()}})
    return out


def pose_space(st, every=3):
    """Solved skin -> shapes in pose space -> tested on poses that were not used."""
    m, out = st.body, []
    standing = None
    for s, r in st.tissue.side.items():
        F0 = Frames(st.sk, st.sk.fk({}), s)
        standing = co.ArmPose.of(st.sk, st.sk.fk({}), s, F0)
        fr = [int(f) for f in r["frames"]]
        idx = r["idx"][r["w"] > 0.02]
        plain, D, arm, B_ = m.with_keys(st.ev.static_values(m))[idx], [], [], []
        for f in fr:
            B = st.matrices(m, f)
            X = st.tissue.blend(m.name, m.name, apply(B, m.with_keys(st.ev.static_values(m))), f)
            D.append(rest_delta(B[idx], X[idx], plain)[0])
            B_.append(B[idx])
            arm.append(co.ArmPose.of(st.sk, st.pose(f), s, F0))
        order = np.argsort([a.elevation for a in arm])
        use = list(order[::every]) + ([order[-1]] if (len(order) - 1) % every else [])
        S = co.CorrectiveSet(co.PoseSpace([arm[i] for i in use], standing), np.array([D[i] for i in use]), limit_m=0.25)
        err, none = [], []
        for i in range(len(fr)):
            if i in use:
                continue
            d, rec = S.at(arm[i])
            turn = lambda v: np.linalg.norm(np.einsum("vij,vj->vi", B_[i][:, :, :3], v), axis=1) * 1000
            err.append((fr[i], turn(d - D[i]), rec))
            none.append(turn(D[i]))
        worst = max(err, key=lambda e: np.percentile(e[1], 99.9))
        poses = {"standing pose": standing, "arm forward, elbow straight": co.ArmPose([1, 0, 0], swing=90), "arm sideways, elbow straight": co.ArmPose([0, 0, 1], swing=90),
                 "elbow curl, arm hanging": co.ArmPose(standing.direction, elbow=110), "middle of the press": arm[order[len(order) // 2]]}
        out.append({"side": s, "vertices": len(idx), "poses_used": len(use), "poses_tested": len(err), "frames_tested": [e[0] for e in err],
                    "error_mm": {"max": round(float(max(e[1].max() for e in err)), 2), "p99.9": round(float(max(np.percentile(e[1], 99.9) for e in err)), 2), "mean": round(float(np.mean([e[1].mean() for e in err])), 3), "worst_frame": worst[0]},
                    "without_shapes_mm": {"max": round(float(max(n.max() for n in none)), 2), "mean": round(float(np.mean([n.mean() for n in none])), 3)},
                    "elsewhere": {k: {a: v for a, v in S.at(p)[1].items() if a in ("distance", "inside", "fade", "largest_mm")} for k, p in poses.items()}})
    return out


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    t0 = time.time()
    case, st = (c := Case.load(a[0])), c.stage
    m, parts = st.body, opt.get("parts", "audit,shares,pose_space").split(",")
    frames = [int(f) for f in opt.get("frames", "0,20,45").split(",")]
    out = {"format": "hgpt.correctives/1", "model": case.label, "version": case.version, "coverage": {}}
    if "audit" in parts:
        poses = [st.pose(f) for f in range(st.n)]
        src = authored(st.sk, st.cfg, st.ev, m, opt.get("authored"))
        out["audit"] = co.audit_keys(st.sk, m, st.ev, poses, src)
        for r in out["audit"]["keys"]:
            if r["key"] in src:
                r["value_in_its_own_pose"] = round(float(src[r["key"]]["own_value"]), 3)
        arm = lambda s: [st.sk.side_bone(b, s) for b in ("clavicle", "scapula", "upperarm", "forearm", "forearm_tw0", "forearm_tw1", "hand") if st.sk.side_bone(b, s) in st.sk.bones] + [k for k, v in st.cfg["ownership"].get("engine_follower", {}).get("follows", {}).items() if v == st.sk.side_bone("scapula", s)]
        out["audit"]["one_arm_raised_moves_the_other_side_mm"] = {f"{w} arm raised": co.crosstalk(st.sk, st.ev, m, st.basis(45), arm(o), s) for s, o, w in (("R", "L", "right"), ("L", "R", "left"))}
        out["coverage"]["audit"] = f"every one of the {st.n} frames, every driven shape of {m.name}"
    if "shares" in parts:
        fam = families(st.cfg, m)
        out["families"], out["shares"] = fam, shares(st, fam, frames, int(opt.get("workers", 4)))
        out["coverage"]["shares"] = f"frames {frames} only; the model's own skinning without the engine's flesh; all {2 ** len(fam)} on/off combinations"
    if "pose_space" in parts and st.tissue is not None:
        out["pose_space"] = pose_space(st)
        out["coverage"]["pose_space"] = "every distinct pose of the press: a third to build the shapes, the others to test them"
    out["seconds"] = round(time.time() - t0, 1)
    Path(a[1]).write_text(json.dumps(out, indent=1))
    for r in out.get("audit", {}).get("keys", []):
        if r["frames_active"]:
            print(f"{r['key']:28s} max {r['largest_value']:6.3f} at f{r['frame']:<3d} active {r['frames_active']:3d} frames, outside its pose {r.get('frames_outside', '-')!s:>4s}  {('because of ' + ', '.join(r['outside'])) if r.get('outside') else ''}  standing {r['standing_mm']} mm")
    for p in out.get("audit", {}).get("pairs", []):
        if p["verdict"] != "independent":
            print("  pair", *p["keys"], p["verdict"], f"agreement {p['agreement']}, {p['shared_mm']} mm at f{p['frame']}")
    if "audit" in out:
        print("  crosstalk", out["audit"]["one_arm_raised_moves_the_other_side_mm"])
    for r in out.get("shares", []):
        print(f"f{r['frame']:<3d} {r['measure']:30s} without {r['without_any']:8.3f} with {r['with_all']:8.3f}  shares {r['share']}  best {r['best']}")
    for r in out.get("pose_space", []):
        print("pose space", json.dumps(r))
    print(f"{a[1]}  {out['seconds']} s")


if __name__ == "__main__":
    main(sys.argv[1:])
