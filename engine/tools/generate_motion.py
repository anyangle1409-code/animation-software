"""Exercise definition + model -> motion with a solved grip (offline authoring; the grip needs scipy).

    python3 tools/generate_motion.py PACKAGE PROFILE ADAPTER EXERCISE.json OUT_DIR [--grips keep|solve] [--hands DIR] [--solver v04|v03] [--prior GUIDE.json]
        [--load 0..1] [--clearance yes|no] [--joints-of PACKAGE]
        [--hand-skin NAME=VALUE,...]

``--hands``: take the closed hands from the folder of another exercise of the same model with the same dumbbell instead of solving them again.
``--joints-of``: the model this one was reshaped from (tools/soften_model.py): the finger joints are found from its skin, so that fuller fingertips do not move them.
``--hand-skin``: settings of the closed hand's skin that differ from the engine's, for instance area_limit=0.6:1.6,area_gain=300,bend_mm=2.6 against crushed webs between fingers.
An exercise that moves the legs (``"legs": "planted"``) needs a profile with leg landmarks (tools/add_leg_landmarks.py).

``--solver``: v04 (default) finds the finger joints from the hand's own skin, closes the fingers until the flesh on the handle stops them, takes digits
for oval, and turns the forearm's skin bones evenly from elbow to wrist (the case then needs ``"carrier": true``, which spreads the skin over them); v03
repeats version 0.3 (joints as rigged, round digits, no closing pull, one skin bone with 0.6 of the turn; use it with the exercise file of version 2).
``--prior`` replaces the engine's own guide for the shoulder girdle (data/girdle_prior_v2.json), for example by one made from an imported
rule table (tools/import_a41.py). The motion records which guide was used.
``--load`` (or ``"girdle_load"`` in the exercise file) lets the shoulder girdle answer to a weight in the hand as published for raising a loaded arm
(data/girdle_load_v1.json). Off by default: nobody has measured it for a dumbbell press.

``--clearance no`` leaves the arms exactly as written even where a dumbbell then runs into the body; by default they swing out just enough (hgpt_engine/clearance.py).

Writes into OUT_DIR (private data, never committed):
  motion.json              the motion (every frame, both arms, both dumbbells)
  grip_R.json, grip_L.json how each hand closes round the handle
  hand_R.npz, hand_L.npz   the skin of the closed hand (constant during the exercise)
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.adapter import load_config, thorax_of            # noqa: E402
from hgpt_engine.arm import EVEN_TURN, ArmChain                    # noqa: E402
from hgpt_engine.balance import Balance                            # noqa: E402
from hgpt_engine.clearance import Clearance                    # noqa: E402
from hgpt_engine.deform import ModelPackage                        # noqa: E402
from hgpt_engine.girdle import GirdleSolver                        # noqa: E402
from hgpt_engine.skin_layer import DEFAULTS                            # noqa: E402
from hgpt_engine.grip import CLOSED_HAND, HAND_SKIN, POWER_GRIP, GripSolver, HandModel, HandSkin, contact_report  # noqa: E402
from hgpt_engine.legs import LegChain                              # noqa: E402
from hgpt_engine.moves import generator, load_definition           # noqa: E402
from hgpt_engine.ownership import make_evaluator                   # noqa: E402
from hgpt_engine.reference_clip import refuse                      # noqa: E402
from hgpt_engine.skeleton import Skeleton                          # noqa: E402
from hgpt_engine.solids import DumbbellSolid                       # noqa: E402
from hgpt_engine.support import back_points                       # noqa: E402
from hgpt_engine.two_hands import BOTH, GobletHold, held_by_both  # noqa: E402


def setup(pkg_dir, profile, adapter, prior=None, version="v04", load=0.0):
    sk, pkg, cfg = Skeleton.from_profile(profile), ModelPackage(pkg_dir), load_config(adapter)
    guide = json.loads(Path(prior).read_text()) if prior else None
    if guide and guide.get("format") != "hgpt.girdle_prior/2":
        raise SystemExit(f"{prior} is not a girdle guide (format hgpt.girdle_prior/2)")
    return sk, pkg, cfg, make_evaluator(pkg, cfg), ArmChain(sk, GirdleSolver(sk, thorax_of(sk), prior=guide, load=load), twist_share=TURN[version])


TURN = {"v04": EVEN_TURN, "v03": 0.6}
HANDS = {"v04": ("skin", POWER_GRIP, CLOSED_HAND, "elastic"), "v03": ("rig", None, None, "auto")}


def solve_hand(args):
    pkg_dir, profile, adapter, exercise, out, side, keep, prior, version, *more = args
    joints, how_to_grip, skin, flesh = HANDS[version]
    if len(more) > 1 and more[1]:
        from solve_tissue import settings
        skin = {**(skin or {}), **settings(more[1], {**DEFAULTS, **HAND_SKIN})}
    sk, pkg, cfg, ev, ch = setup(pkg_dir, profile, adapter, prior, version)
    d = load_definition(exercise)
    e = next(q for q in d["equipment"] if q["hand"] == side)
    me, solid = pkg.body, DumbbellSolid(e)
    rest = me.with_keys(ev.key_values(me, ev.pose({})))
    old = None
    if more and more[0]:                                         # the finger joints of the model this one was reshaped from
        pkg0, ev0 = setup(more[0], profile, adapter, prior, version)[1:4:2]
        old = pkg0.body.with_keys(ev0.key_values(pkg0.body, ev0.pose({})))
        if len(old) != len(rest):
            raise SystemExit(f"{more[0]} is not the same skin")
    h = HandModel(pkg, sk, side, ch.side[side], rest, me.tris, joints=joints, joints_from=old)
    f, t = Path(out) / f"grip_{side}.json", time.time()
    if keep and f.exists():
        rep = json.loads(f.read_text())
    else:
        G = GripSolver(h, solid, how_to_grip)
        rep, _, dh, dp = G.result(G.solve())
        rep["bones_only_contact"] = contact_report(h, dh, dp)
        rep["hands"] = version
        f.write_text(json.dumps(rep))
    K = HandSkin(pkg, ev, h, solid, rest, skin)
    y, w, rec = K.solve(rep, flesh)
    rec["thumb_gap_mm"], total = round(1000 * K.thumb_gap(y, rep), 2), 0.0
    for _ in range(3):                                           # an irregular thumb stops short of the finger it should rest on: close it by what the real skins leave open
        if rec["thumb_gap_mm"] <= 1.0:
            break
        total += rec["thumb_gap_mm"] / 1000
        r = GripSolver(h, solid, how_to_grip).close_thumb(rep, total)
        a = K.solve(r, flesh)
        a[2]["thumb_gap_mm"], a[2]["thumb_closed_by_mm"] = round(1000 * K.thumb_gap(a[0], r), 2), r["thumb_closed_by_mm"]
        bad = lambda q: (q["crossings"], q["too_deep"], q["thumb_gap_mm"])
        if bad(a[2]) >= bad(rec):
            break
        (y, w, rec), new = a, r
        f.write_text(json.dumps(new))
    rec["seconds"] = round(time.time() - t, 1)
    np.savez_compressed(Path(out) / f"hand_{side}.npz", idx=K.idx, w=w, P=y, meta=json.dumps(rec))
    return side, rec


def take_hands(folder, out, equipment):
    """Copies the grips of another exercise, if its dumbbells have the same shape."""
    shape = lambda e: {k: v for k, v in e.items() if k not in ("id", "mass_kg")}
    old = json.loads((folder / "motion.json").read_text())
    refuse(old, "generate_motion.py")
    old = old["equipment"]
    for e in equipment:
        s = e["hand"]
        if s not in old or shape(old[s]["definition"]) != shape(e):
            raise SystemExit(f"{folder} holds no hand for this dumbbell ({s})")
        for f in (f"grip_{s}.json", f"hand_{s}.npz"):
            if (folder / f).resolve() != (out / f).resolve():
                (out / f).write_bytes((folder / f).read_bytes())


def _back(pkg, ev, sk):
    worn = [m for m in pkg.meshes if m is pkg.body or m.role == "garment"]
    return back_points(worn, [m.with_keys(ev.static_values(m)) for m in worn], pkg.order, sk)


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    pkg_dir, profile, adapter, exercise, out = a[:5]
    version = opt.get("solver", "v04")
    if version not in TURN:
        raise SystemExit(f"unknown solver {version}")
    d = load_definition(exercise)
    Path(out).mkdir(parents=True, exist_ok=True)
    held = [e["hand"] for e in d.get("equipment", []) if e["hand"] != BOTH]           # an empty hand keeps the shape the model has
    if opt.get("hands") and held:
        take_hands(Path(opt["hands"]), Path(out), d.get("equipment", []))
    elif held:
        with ProcessPoolExecutor(2) as ex:
            for side, rec in ex.map(solve_hand, [(pkg_dir, profile, adapter, exercise, out, s, opt.get("grips") == "keep", opt.get("prior"), version, opt.get("joints-of"), opt.get("hand-skin")) for s in held]):
                print(side, json.dumps(rec), flush=True)
    load = float(opt.get("load", d.get("girdle_load", 0)))
    sk, pkg, cfg, ev, ch = setup(pkg_dir, profile, adapter, opt.get("prior"), version, load)
    ch.grip = {s: json.loads((Path(out) / f"grip_{s}.json").read_text()) for s in held}
    follow = cfg.get("ownership", {}).get("engine_follower", {}).get("follows", {})
    legs = LegChain(sk) if d.get("modules", {}).get("legs") == "planted" else None
    stand = Balance(sk, sk.meta["sex"], pkg.body.with_keys(ev.static_values(pkg.body)), soles=[m.with_keys(ev.static_values(m)) for m in pkg.meshes if m.role == "footwear"]) if legs else None
    back = _back(pkg, ev, sk) if d.get("support") else None
    one = held_by_both(d)
    hold = GobletHold(sk, ch, ev, pkg, DumbbellSolid(one), d["hold"]) if one else None
    g = generator(sk, d, ch, follow, legs, stand, back, hold)
    if hold:
        print("hold", json.dumps(hold.record))
    kept = Clearance(pkg, sk, ev, d).solve(g) if not hold and hasattr(g, "swing") and opt.get("clearance", "yes") == "yes" else None
    m = g.generate()
    if kept:
        m["clearance"] = kept
        print("dumbbells and arms kept clear of the body:", json.dumps(kept), flush=True)
    guide = ch.girdle.prior
    m["girdle_guide"] = {k: guide.get(k) for k in ("id", "status", "sources", "table_sha256", "origin_not_stated") if guide.get(k) is not None}
    if load:
        m["girdle_guide"]["load"] = {"share": load, "sources": ch.girdle.load_data["sources"]}
    (Path(out) / "motion.json").write_text(json.dumps(m))
    H = np.array([[q[s]["wjc"] for s in "RL"] for q in m["solver"]])
    print("frames", len(m["frames"]), "loop closes to %.6f mm" % (np.linalg.norm(H[0] - H[-1], axis=1).max() * 1000))


if __name__ == "__main__":
    main(sys.argv[1:])
