"""Generate and verify an exercise for one model profile (pure Python + numpy; no Blender).

    python3 tools/run_exercise.py PROFILE.json EXERCISE.json OUT_PREFIX [--summary SUMMARY.json]

Writes OUT_PREFIX_motion.json (hgpt.motion/1) and OUT_PREFIX_report.json (hgpt.verification/1).
Both contain model-specific positions (landmarks, muscle paths): keep them with the private model
files. --summary writes a shareable copy holding only the check rows (no coordinates).
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hgpt_engine.exercise import ExerciseGenerator, load_definition  # noqa: E402
from hgpt_engine.skeleton import Skeleton  # noqa: E402
from hgpt_engine.verify import verify_motion  # noqa: E402


def summarise(report, profile_name, extra=None):
    out = {"format": "hgpt.verification_summary/1", "model": profile_name, "status": report["status"],
           "summary": report["summary"],
           "rows": [{k: r.get(k) for k in ("check", "side", "level", "value", "frame", "bound", "detail")}
                    for r in report["rows"]]}
    if "muscles" in report and "trends" in report["muscles"]:
        out["muscle_trends"] = report["muscles"]["trends"]
    out.update(extra or {})
    return out


def main(argv):
    if len(argv) < 4:
        raise SystemExit(__doc__)
    prof, ex, out = argv[1], argv[2], argv[3]
    sk = Skeleton.from_profile(prof)
    d = load_definition(ex)
    t = time.time()
    m = ExerciseGenerator(sk, d).generate()
    tg = time.time() - t
    json.dump(m, open(out + "_motion.json", "w"))
    t = time.time()
    r = verify_motion(sk, m, d)
    tv = time.time() - t
    json.dump(r, open(out + "_report.json", "w"))
    if "--summary" in argv:
        path = argv[argv.index("--summary") + 1]
        json.dump(summarise(r, sk.name, {"exercise": d["id"], "generate_s": round(tg, 1), "verify_s": round(tv, 1)}),
                  open(path, "w"), indent=1)
    print(f"generate {tg:.1f}s  verify {tv:.1f}s  {r['summary']}  {r['status']}")
    for row in r["rows"]:
        if row["level"] != "ok":
            v = None if row["value"] is None else round(row["value"], 2)
            print(row["level"], row["check"], row["side"] or "", "frame", row["frame"], v)


if __name__ == "__main__":
    main(sys.argv)
