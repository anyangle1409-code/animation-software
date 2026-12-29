"""One command from a written exercise to a checked file for the app: every step of the engine in order.

    python3 tools/make_exercise.py CHARACTER.json EXERCISE.json OUT_DIR [--flesh yes|no] [--until movement|flesh|played|checked|file] [--workers N] [--viewer no] [--dry]

CHARACTER.json (private) names what belongs to the model and never changes from one exercise to the next:
  {"name": "...", "package": DIR, "profile": FILE, "adapter": NAME, "equipment": {...}, "hands": DIR (optional), "garments": true|false,
   "export": {"equipment": FILE, "textures": "MESH=picture.jpg,..."} (optional)}
Nothing about the exercise stands there, and nothing about the model stands in the exercise file: no step takes hand-made corrections.

A step whose result is there is not repeated, so an interrupted run goes on where it stopped. The folder belongs to one character and one exercise file;
if either has changed, the command stops instead of mixing two versions: take a new folder. ``--flesh no`` plays the skin that follows the bones (quick, for
judging a movement). ``--dry`` only lists the steps. A finished run is a DRAFT: the checks do not approve anything.
Writes case.json, play.json, motion/, report/, NAME_EXERCISE.glb, NAME_EXERCISE_phone.glb, report_file/, log/ and steps.json (what ran and for how long).
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ORDER = ("movement", "flesh", "played", "checked", "file")


def fingerprint(character, exercise):
    return hashlib.sha256(json.dumps([character, exercise], sort_keys=True).encode()).hexdigest()


def plan(character, exercise, exercise_file, out, flesh=True, until="file", workers=None, viewer=True):
    """The steps as (stage, name, tool, arguments, result file). Steps of one name prefix ``=`` can run side by side."""
    c, o = character, Path(out)
    name = f"{c['name']}_{exercise['id']}"
    model = [str(c["package"]), str(c["profile"]), c["adapter"]]
    motion = o / "motion" / "motion.json"
    hands = bool(exercise.get("equipment")) and "hold" not in exercise
    w = ["--workers", str(workers)] if workers else []
    s = [("movement", "movement", "generate_motion", [*model, str(exercise_file), str(o / "motion"), *(["--hands", str(c["hands"])] if hands and c.get("hands") else [])], motion)]
    if flesh:
        s += [("flesh", f"=flesh {q}", "solve_tissue", [*model, str(motion), q, str(o / f"flesh_{q}.npz"), "--state", str(o / "state" / q)], o / f"flesh_{q}.npz") for q in "RL"]
        s += [("flesh", f"=seams {q}", "even_seams", [str(o / "solved.json"), str(o / f"flesh_{q}.npz"), str(o / f"even_{q}.npz")], o / f"even_{q}.npz") for q in "RL"]
    if c.get("garments"):
        s += [("played", "played body", "build_runtime", [str(o / "case.json"), str(o / "body.npz"), "--only", "BODY"], o / "body.npz"),
              ("played", "clothes", "fit_garments", [str(o / "dressing.json"), str(o / "garments.npz")], o / "garments.npz"),
              ("played", "played others", "build_runtime", [str(o / "play.json"), str(o / "played.npz"), "--only", "OTHERS"], o / "played.done")]
    else:
        s += [("played", "played body", "build_runtime", [str(o / "case.json"), str(o / "played.npz")], o / "played.npz")]
    s += [("checked", "checks", "verify", [str(o / "play.json"), str(o / "report"), "--definition", str(exercise_file), "--no-review", *w], o / "report" / "report.json")]
    e = c.get("export") or {}
    s += [("file", "file", "export_glb", [str(o / "play.json"), str(o / f"{name}.glb"), *[x for k in ("equipment", "textures") if e.get(k) for x in ("--" + k, str(e[k]))]], o / f"{name}.glb"),
          ("file", "phone copy", "phone_copy", [str(o / f"{name}.glb"), str(o / f"{name}_phone.glb")], o / f"{name}_phone.glb"),
          ("file", "check of the file", "check_export", [str(o / "play.json"), str(o / f"{name}.glb"), str(o / "report_file"), *(["--viewer"] if viewer else [])], o / "report_file" / "export.json")]
    return [x for x in s if ORDER.index(x[0]) <= ORDER.index(until)]


def cases(character, exercise, out, flesh):
    """The small files that tell every tool which results belong together."""
    c, o = character, Path(out)
    base = {k: c[k] for k in ("package", "profile", "adapter", "equipment", "source") if k in c}
    base.update(label=f"{c['name']}, {exercise['title']}", version=str(exercise["version"]), motion=str(o / "motion" / "motion.json"))
    h = {s: o / "motion" / f"hand_{s}.npz" for s in "RL"}
    if all(p.exists() for p in h.values()):
        base["hands"] = {s: str(p) for s, p in h.items()}
    solved = dict(base, carrier=True, tissue={s: str(o / f"flesh_{s}.npz") for s in "RL"}) if flesh else base
    case = dict(solved, tissue={s: str(o / f"even_{s}.npz") for s in "RL"}) if flesh else base
    play = dict(case, runtime=str(o / "played.npz"))
    out = {"solved": solved, "case": case, "play": play}
    if c.get("garments"):
        out["dressing"] = dict(case, runtime=str(o / "body.npz"))
        if not (o / "garments.none").exists():                                          # nothing slides under the clothes in this exercise: they follow the body as the model wears them
            play["garments"] = str(o / "garments.npz")
    return out


def run(step, out):
    stage, name, tool, args, result = step
    log = Path(out) / "log" / (name.strip("=").replace(" ", "_") + ".txt")
    t = time.time()
    with open(log, "w") as f:
        code = subprocess.run([sys.executable, str(TOOLS / f"{tool}.py"), *args], stdout=f, stderr=subprocess.STDOUT, cwd=TOOLS.parent).returncode
    checking = stage == "checked" or name == "check of the file"                         # these answer 1 when a check fails; that is a finding, not a crash
    ok = Path(result).exists() if checking else code == 0
    if name == "clothes" and not ok and "no garment moves" in log.read_text():
        (Path(out) / "garments.none").touch()
        ok = True
    return {"step": name.strip("="), "seconds": round(time.time() - t), "exit": code, "ok": ok, "log": str(log)}


def main(a):
    opt, pos, i = {"flesh": "yes", "until": "file", "viewer": "yes"}, [], 0
    while i < len(a):
        if a[i] == "--dry":
            opt["dry"] = True
        elif a[i].startswith("--"):
            opt[a[i][2:]] = a[i + 1]
            i += 1
        else:
            pos.append(a[i])
        i += 1
    if len(pos) != 3 or opt["until"] not in ORDER:
        sys.exit(__doc__)
    character, exercise, out = json.loads(Path(pos[0]).read_text()), json.loads(Path(pos[1]).read_text()), Path(pos[2]).resolve()
    flesh = opt["flesh"] == "yes"
    steps = plan(character, exercise, Path(pos[1]).resolve(), out, flesh, opt["until"], opt.get("workers"), opt["viewer"] == "yes")
    if opt.get("dry"):
        for s in steps:
            print(f"{s[0]:9} {s[1].strip('='):18} {s[2]:16} {'there' if Path(s[4]).exists() else 'to do'}")
        return 0
    (out / "log").mkdir(parents=True, exist_ok=True)
    mark, key = out / "steps.json", fingerprint([character, flesh], exercise)
    book = json.loads(mark.read_text()) if mark.exists() else {"status": "DRAFT, not approved", "made_from": key, "steps": []}
    if book["made_from"] != key:
        sys.exit(f"{out} was made from another character or exercise file. Nothing is overwritten: take a new folder.")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    while steps:
        group = [steps.pop(0)]
        while steps and group[0][1][0] == "=" == steps[0][1][0] and steps[0][2] == group[0][2]:
            group.append(steps.pop(0))
        todo = [s for s in group if not Path(s[4]).exists() and not (s[1] == "clothes" and (out / "garments.none").exists())]
        if (out / "motion" / "motion.json").exists():
            for k, d in cases(character, exercise, out, flesh).items():
                (out / f"{k}.json").write_text(json.dumps(d, indent=1))
        if todo and todo[0][1] == "played others":                                       # clothes, hair and shoes are added to a copy of the played body
            (out / "played.npz").write_bytes((out / "body.npz").read_bytes())
        with ThreadPoolExecutor(len(todo) or 1) as ex:
            done = list(ex.map(lambda s: run(s, out), todo))
        for s, r in zip(todo, done):
            print(f"{r['step']:18} {'done' if r['ok'] else 'FAILED'} in {r['seconds']} s", flush=True)
            if r["ok"] and Path(s[4]).suffix == ".done":
                Path(s[4]).touch()
            if not r["ok"] and Path(s[4]).is_file() and Path(s[4]).suffix != ".json":    # half a result must not pass for a finished one
                Path(s[4]).rename(str(s[4]) + ".broken")
        book["steps"] += done
        mark.write_text(json.dumps(book, indent=1))
        if not all(r["ok"] for r in done):
            sys.exit("stopped; see " + ", ".join(r["log"] for r in done if not r["ok"]))
    rep = out / "report" / "report.json"
    if rep.exists():
        print("checks:", json.dumps(json.loads(rep.read_text()).get("summary")))
    print("DRAFT, not approved:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
