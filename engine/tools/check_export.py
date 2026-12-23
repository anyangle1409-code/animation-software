"""Is the finished .glb, and what the real viewer draws from it, still the exercise that was verified?

    python3 tools/check_export.py CASE.json FILE.glb OUT_DIR [--viewer [PAGE.html]] [--blender SOURCE.blend] [--keep DIR] [--parts LIST]

Always reads the file with the independent Python player. ``--viewer`` also plays it in the real viewer page in a headless browser
(viewer/record.cjs, needs Node and Playwright) and compares what the graphics memory held. ``--blender`` lets Blender evaluate an isolated copy
(tools/bake_blender.py) and compares that with the engine and, directly, with what the viewer drew. Every frame and every half-way moment
is compared, vertex by vertex through their source numbers. Writes export.json, viewer.json, blender.json and viewer_blender.json next to
the other reports. ``--keep DIR``: keep the recordings there. ``--parts export,viewer,blender,viewer_blender``: only these comparisons, from the
recordings kept earlier.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from hgpt_engine.case import Case                             # noqa: E402
from hgpt_engine.export_checks import check_export            # noqa: E402
from hgpt_engine.player import GlbPlayer, RecordedViewer      # noqa: E402

TITLES = {"export": "exported file", "viewer": "viewer", "blender": "Blender copy", "viewer_blender": "viewer against Blender"}


def run(a):
    part, case, source, out = a
    t = time.time()
    c, ref = Case.load(case), None
    if part == "viewer_blender":
        shown, other = RecordedViewer(source[0]), RecordedViewer(source[1])
        fps, last = c.motion.get("fps", 20), {}

        def ref(t, n):
            if last.get("t") != t:
                last.update(t=t, s={d["name"]: d for d in other.surfaces(t / fps)})
            X = np.array(c.stage.positions(t, c.stage.pkg.mesh(n)))        # only fills in skin that neither of the two shows
            X[last["s"][n]["vid"]] = last["s"][n]["P"]
            return X
    else:
        shown = GlbPlayer(source) if part == "export" else RecordedViewer(source)
    cl, series = check_export(c, shown, stage_name=TITLES[part], fps=c.motion.get("fps", 20), reference=ref)
    (out / f"{part}.json").write_text(json.dumps(cl.to_json(), indent=1))
    (out / f"{part}_series.json").write_text(json.dumps(series))
    s = cl.summary()
    lines = [f"{c.version} {c.stage.pkg.meta['name']} {TITLES[part]}: {s['ok']} ok / {s['warn']} warn / {s['fail']} fail, {s['coverage']}  ({time.time() - t:.0f} s)"]
    return lines + [f"   {r['level'].upper():4} {r['title']}: {r['value']} {r['unit']} (expected {r['expected']})" for r in cl.rows]


def main(a):
    case, glb, out = a[0], a[1], Path(a[2]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    keep = Path(a[a.index("--keep") + 1]).resolve() if "--keep" in a else None
    tmp = keep or Path(tempfile.mkdtemp(prefix="hgpt_play_", dir=out))
    jobs, start = [("export", case, glb, out)], {}
    if "--viewer" in a:
        k = a.index("--viewer") + 1
        page = a[k] if k < len(a) and a[k].endswith(".html") else str(HERE / "viewer/hgpt_viewer.html")
        start["viewer"] = ["node", str(HERE / "viewer/record.cjs"), page, glb, str(tmp / "viewer")]
    if "--blender" in a:
        start["blender"] = [sys.executable, str(HERE / "tools/bake_blender.py"), case, a[a.index("--blender") + 1], "--record", str(tmp / "blender")]
    run_ = {k: subprocess.Popen(c, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for k, c in start.items()}
    for k, p in run_.items():
        text = p.communicate()[0].strip()
        if p.returncode:
            sys.exit(f"{k} failed:\n{text}")
        print(k + ":", text.splitlines()[-1], flush=True)
        jobs.append((k, case, str(tmp / k), out))
    if len(start) == 2:
        jobs.append(("viewer_blender", case, (str(tmp / "viewer"), str(tmp / "blender")), out))
    if "--parts" in a:
        have = {"export": glb, "viewer": str(tmp / "viewer"), "blender": str(tmp / "blender"), "viewer_blender": (str(tmp / "viewer"), str(tmp / "blender"))}
        jobs = [(k, case, have[k], out) for k in a[a.index("--parts") + 1].split(",")]
    with ProcessPoolExecutor(4) as ex:
        for lines in ex.map(run, jobs):
            print("\n".join(lines), flush=True)
    if not keep:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    main(sys.argv[1:]) if len(sys.argv) > 3 else sys.exit(__doc__)
