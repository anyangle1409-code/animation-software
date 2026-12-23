"""Is the finished .glb, and what the real viewer draws from it, still the exercise that was verified?

    python3 tools/check_export.py CASE.json FILE.glb OUT_DIR [--viewer [PAGE.html]] [--keep]

Always reads the file with the independent Python player. ``--viewer`` also plays it in the real viewer page in a headless browser
(viewer/record.cjs, needs Node and Playwright) and compares what the graphics memory held. Every frame and every half-way moment is compared,
vertex by vertex through their source numbers. Writes export.json and viewer.json next to the other reports.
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

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from hgpt_engine.case import Case                             # noqa: E402
from hgpt_engine.export_checks import check_export            # noqa: E402
from hgpt_engine.player import GlbPlayer, RecordedViewer      # noqa: E402


def run(a):
    part, case, source, out = a
    t = time.time()
    c = Case.load(case)
    shown = GlbPlayer(source) if part == "export" else RecordedViewer(source)
    cl, series = check_export(c, shown, stage_name="exported file" if part == "export" else "viewer", fps=c.motion.get("fps", 20))
    (out / f"{part}.json").write_text(json.dumps(cl.to_json(), indent=1))
    (out / f"{part}_series.json").write_text(json.dumps(series))
    s = cl.summary()
    lines = [f"{c.version} {c.stage.pkg.meta['name']} {part}: {s['ok']} ok / {s['warn']} warn / {s['fail']} fail, {s['coverage']}  ({time.time() - t:.0f} s)"]
    return lines + [f"   {r['level'].upper():4} {r['title']}: {r['value']} {r['unit']} (expected {r['expected']})" for r in cl.rows]


def main(a):
    case, glb, out = a[0], a[1], Path(a[2])
    out.mkdir(parents=True, exist_ok=True)
    jobs, tmp = [("export", case, glb, out)], None
    if "--viewer" in a:
        k = a.index("--viewer") + 1
        page = a[k] if k < len(a) and a[k].endswith(".html") else str(HERE / "viewer/hgpt_viewer.html")
        tmp = tempfile.mkdtemp(prefix="hgpt_view_", dir=out)
        print(subprocess.run(["node", str(HERE / "viewer/record.cjs"), page, glb, tmp], check=True, capture_output=True, text=True, cwd=str(out)).stdout.strip(), flush=True)
        jobs.append(("viewer", case, tmp, out))
    with ProcessPoolExecutor(2) as ex:
        for lines in ex.map(run, jobs):
            print("\n".join(lines), flush=True)
    if tmp and "--keep" not in a:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    main(sys.argv[1:]) if len(sys.argv) > 3 else sys.exit(__doc__)
