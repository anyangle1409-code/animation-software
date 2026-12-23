#!/usr/bin/env python3
"""Measure the skin of one version of one model, in every frame.

    python3 tools/verify_surface.py --package PKG --adapter NAME --profile PROFILE.json --motion MOTION.json \\
        --version v0.3 --out report.json [--tissue R.npz L.npz] [--recorded VERTS.npy] [--followers engine|model|v02] \\
        [--keys model|none] [--fast] [--series series.json]

``--recorded`` measures surface positions written by another program (Blender, the exported file, the viewer)
instead of this package's own evaluation. The same rules and limits apply to all of them.
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import numpy as np

from hgpt_engine import mesh_checks as mc
from hgpt_engine.coverage import FAST, FULL
from hgpt_engine.layers import TissueResult
from hgpt_engine.stage import Stage


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--package", required=True)
    a.add_argument("--adapter", required=True)
    a.add_argument("--profile", required=True)
    a.add_argument("--motion", required=True)
    a.add_argument("--version", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--series")
    a.add_argument("--tissue", nargs=2, metavar=("RIGHT", "LEFT"))
    a.add_argument("--recorded")
    a.add_argument("--followers", default="engine")
    a.add_argument("--keys", default="model")
    a.add_argument("--layer-hint", default="")
    a.add_argument("--fast", action="store_true")
    a.add_argument("--workers", type=int)
    o = a.parse_args(argv)
    t0 = time.time()
    st = Stage(o.package, json.load(open(o.motion)), o.adapter, o.profile, keys=o.keys, followers=o.followers,
               tissue=TissueResult({"R": o.tissue[0], "L": o.tissue[1]}) if o.tissue else None)
    if o.recorded:
        st.recorded[st.body.name] = np.load(o.recorded, mmap_mode="r")
        if st.recorded[st.body.name].shape[1] != st.body.n:
            sys.exit("the recorded surface has a different number of vertices than the model")
    rest = st.rest()
    ctx = mc.SurfaceContext(rest, st.body.tris, st.body.edges, st.regions(), st.body.name)
    rot = None
    from hgpt_engine.lattice import polar
    rot = lambda t: polar(st.matrices(st.body, t)[:, :, :3])[0]
    cl, series = mc.check_surface(ctx, st.positions, st.n, None, mode=FAST if o.fast else FULL, model=st.pkg.meta["name"], version=o.version,
                                  workers=o.workers, rotations=rot, rest_positions=rest, layer_hint=o.layer_hint)
    out = cl.to_json()
    out["limits"] = {"stretch_p99_9": mc.STRETCH, "squeeze": mc.SQUEEZE, "status": "provisional, unchanged from v0.2"}
    json.dump(out, open(o.out, "w"), indent=1)
    if o.series:
        json.dump(series, open(o.series, "w"))
    s = out["summary"]
    i = int(np.argmax(series["stretch_p99_9"]))
    print(f"{o.version} {st.pkg.meta['name']}: {s['ok']} ok / {s['warn']} warn / {s['fail']} fail, {s['coverage']}, {series['distinct_geometries']} distinct surfaces, {time.time() - t0:.0f}s")
    print(f"  stretch p99.9 {series['stretch_p99_9'][i]:.2f} at {series['times'][i]}, max {max(series['stretch_max']):.2f}; squeezed to {min(series['stretch_min']):.3f}, p0.1 {min(series['squeeze_p0_1']):.3f}; "
          f"edges >1.6 {max(series['over_1_6'])}, >2.5 {max(series['over_2_5'])}, <0.5 {max(series['under_0_5'])}")
    print("  skin cutting through itself, worst frame:", {k: max(v) for k, v in series["crossings"].items()})


if __name__ == "__main__":
    main()
