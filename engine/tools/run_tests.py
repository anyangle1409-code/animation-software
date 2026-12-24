"""Run every test file, several at a time, and keep the result.

    PYTHONPATH=<where scipy lives, if not installed> python3 tools/run_tests.py [OUT.json] [--jobs 4] [--without-scipy]

Tests that need scipy, Node or Playwright are reported as skipped where these are missing, never as passed.
``--without-scipy`` hides scipy, to see on any computer that everything but the offline authoring still works with numpy alone.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


def one(f, before=()):
    t = time.time()
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([*before, str(HERE), str(HERE / "tests"), os.environ.get("PYTHONPATH", "")]), "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rA", str(f)], cwd=HERE, env=env, capture_output=True, text=True)
    rows = re.findall(r"^(PASSED|FAILED|ERROR|SKIPPED)\s+(.*)$", r.stdout, re.M)
    n = {k: sum(a == k for a, _ in rows) for k in ("PASSED", "FAILED", "ERROR", "SKIPPED")}
    names = [b.split("::")[-1].split(" - ")[0] for a, b in rows if a == "PASSED"]
    bad = [b[:300] for a, b in rows if a != "PASSED"]
    return {"file": f.name, "seconds": round(time.time() - t, 1), "passed": n["PASSED"], "failed": n["FAILED"] + n["ERROR"] + (1 if r.returncode not in (0, 5) and not n["FAILED"] + n["ERROR"] else 0), "skipped": n["SKIPPED"],
            "tests": sorted(names), "not_passed": bad}


def last_times():
    """Seconds every test file took in the last kept run, to start the longest first; an empty answer only costs time."""
    try:
        return {r["file"]: r["seconds"] for r in json.loads((HERE / "results" / "tests_v03.json").read_text())["files"]}
    except (OSError, ValueError, KeyError):
        return {}


def main(a):
    jobs = int(a[a.index("--jobs") + 1]) if "--jobs" in a else min(4, os.cpu_count() or 1)
    out = a[0] if a and not a[0].startswith("--") else None
    took = last_times()
    files = sorted((HERE / "tests").glob("test_*.py"), key=lambda f: -took.get(f.name, 1e9))          # new files, then the longest first
    t = time.time()
    with ThreadPoolExecutor(jobs) as ex, tempfile.TemporaryDirectory() as d:
        if "--without-scipy" in a:
            (Path(d) / "scipy.py").write_text('raise ModuleNotFoundError("scipy is hidden in this run", name="scipy")\n')
        rows = sorted(ex.map(lambda f: one(f, [d] if "--without-scipy" in a else []), files), key=lambda r: r["file"])
    s = {k: sum(r[k] for r in rows) for k in ("passed", "failed", "skipped")}
    for r in rows:
        print(f"{r['file']:24} {r['passed']:3} passed {r['failed']:3} failed {r['skipped']:3} skipped  {r['seconds']:5} s", *(["", *r["not_passed"]] if r["not_passed"] else []), sep="\n   " if r["not_passed"] else "")
    print(s, "in %.0f s" % (time.time() - t))
    if out:
        Path(out).write_text(json.dumps({"format": "hgpt.test_results/1", "summary": s, "files": rows}, indent=1) + "\n")
    return 1 if s["failed"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
