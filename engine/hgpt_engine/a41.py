"""Import of the movement rules of another investigation ("a41", its successor "a42", ...) without guessing.

None of their files is in this repository, so nothing here reproduces or imitates their contents. A folder may carry a small file
``hgpt_import.json`` that gives the set its name and says which file plays which part; without it the folder is read as "a41" with the file
names below. The module says precisely what is needed
(:data:`ITEMS`), looks through a folder, and turns what it finds into engine data under strict rules:

* Python files are read as text. Only literal constants are taken; nothing is executed. Rules written as code are listed by name, so that a
  person can transcribe them.
* A number is used only when its unit, its angle type (absolute, change from rest, change from the rack) and its convention are stated.
* The table is either the generator's guide or a yardstick for judging. It can never be both, and a rule that was itself taken from a study
  which judges the engine's motion cannot guide that motion.
* Offsets, movement measurements and deformation measurements belong to one model file. They are compared with the engine only when the
  model's SHA-256 is the same; otherwise the values are kept as information and marked as not comparable.
"""
from __future__ import annotations

import ast
import copy
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

QUANTITIES = {
    "ST_upward_rotation": "shoulder blade turning upward", "ST_posterior_tilt": "shoulder blade tipping backward", "ST_internal_rotation": "shoulder blade turning inward",
    "SC_retraction": "collarbone moving backward", "SC_elevation": "collarbone lifting", "SC_posterior_rotation": "collarbone rolling backward",
}
ANGLE_TYPES = ("absolute", "change_from_rest", "change_from_rack", "rate")
ROLES = ("generator", "validator")
MEASURE_FIELDS = ("quantity", "side", "frame", "value", "unit")

ITEMS = [
    {"key": "rules_code", "file": "girdle_rules_v1.py", "purpose": "the girdle rules as they were computed", "use": "source of constants and formulas for the mapping",
     "format": "Python source, UTF-8; read as text, never run", "needs": ["constants as literals at module level", "a comment or docstring naming the unit and the reference posture of every rule"]},
    {"key": "rule_table", "file": "girdle_rule_table_v1.json", "purpose": "girdle angles over arm elevation", "use": "generator guide or validator, never both",
     "format": "JSON; numbers in equal-length lists over one strictly increasing list of elevations", "needs": ["elevation list (which zero, which plane)", "one list per angle", "unit, sign, angle type and convention per angle", "where each number comes from"]},
    {"key": "model_offsets", "file": "male_model_offsets_v1.py", "purpose": "joint centres and landmarks relative to the rig's bones", "use": "second opinion on the engine's calibration",
     "format": "Python source with literal dictionaries; read as text, never run", "needs": ["SHA-256 or exact file name of the model", "bone each offset belongs to", "axes and unit (metres or millimetres)"]},
    {"key": "landmarks", "file": "a41_landmarks.json", "purpose": "definition of every landmark that was used", "use": "to translate names; differences in definition are shown, not averaged",
     "format": 'JSON list: {"name", "side", "definition", "bone", "local_m": [x, y, z] or "armature_m": [x, y, z]}', "needs": ["one entry per landmark", "side as anatomical right or left"]},
    {"key": "calibration", "file": "a41_calibration.json", "purpose": "calibration of the model the results belong to", "use": "decides whether results can be compared at all",
     "format": 'JSON: {"model_file", "model_sha256", "height_m", "right_suffix", "rest_pose", "notes"}', "needs": ["model_sha256", "which bone suffix is the anatomical right"]},
    {"key": "movement", "file": "a41_movement.csv", "purpose": "earlier movement measurements", "use": "comparison on the same model only",
     "format": "CSV with the columns model_sha256, motion, frame, fps, side, quantity, value, unit, angle_type, convention", "needs": ["frame number and frame rate", "the motion they were taken from (file name and SHA-256)"]},
    {"key": "deformation", "file": "a41_deformation.csv", "purpose": "earlier deformation measurements", "use": "comparison on the same model only",
     "format": "CSV with the columns model_sha256, motion, frame, side, region, quantity, value, unit, definition", "needs": ["how each number is defined (edge or area, maximum or percentile, which region)"]},
]


MANIFEST = "hgpt_import.json"


class ImportProblem(ValueError):
    """Something is missing or ambiguous; the message says what to add."""


def manifest(folder) -> dict:
    """{"name", "files": {item key: file name}, "follows"} of a folder; the names of a41 where it has no manifest."""
    out = {"name": "a41", "files": {q["key"]: q["file"] for q in ITEMS}, "follows": None}
    p = Path(folder) / MANIFEST
    if p.exists():
        try:
            m = json.loads(p.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise ImportProblem(f"{MANIFEST} cannot be read: {e}") from None
        if m.get("format") != "hgpt.rule_set/1" or not str(m.get("name", "")).strip():
            raise ImportProblem(f"{MANIFEST} needs the format 'hgpt.rule_set/1' and a name such as 'a42'")
        unknown = sorted(set(m.get("files", {})) - set(out["files"]))
        if unknown:
            raise ImportProblem(f"{MANIFEST} names unknown parts {', '.join(unknown)}; known: {', '.join(out['files'])}")
        out = {"name": m["name"], "files": {**out["files"], **m.get("files", {})}, "follows": m.get("follows")}
    return out


def manifest_template(name="a42") -> dict:
    return {"format": "hgpt.rule_set/1", "name": name, "follows": "a41, or null", "files": {q["key"]: f"file name of: {q['purpose']}" for q in ITEMS}}


def sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------------ reading without running
def python_constants(text: str) -> dict:
    """Literal constants of a Python source, and the names of everything that is computed. The code is parsed, never executed."""
    tree = ast.parse(text)
    const, computed, functions = {}, [], []
    for q in tree.body:
        if isinstance(q, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            functions.append(q.name)
        target = q.targets if isinstance(q, ast.Assign) else ([q.target] if isinstance(q, ast.AnnAssign) and q.value is not None else [])
        for t in target:
            if isinstance(t, ast.Name):
                try:
                    const[t.id] = ast.literal_eval(q.value)
                except (ValueError, TypeError, SyntaxError):
                    computed.append(t.id)
    return {"constants": const, "computed": computed, "functions": functions, "docstring": ast.get_docstring(tree) or ""}


def _outline(v, depth=0):
    """Names and shapes of a JSON value, without its numbers."""
    if isinstance(v, dict):
        return {k: _outline(q, depth + 1) for k, q in v.items()} if depth < 4 else f"{len(v)} entries"
    if isinstance(v, list):
        return f"list of {len(v)} numbers" if v and all(isinstance(q, (int, float)) for q in v) else f"list of {len(v)}"
    return type(v).__name__


def read_item(item, path) -> dict:
    p, out = Path(path), {"key": item["key"], "file": item["file"], "found": True, "sha256": sha256(path), "bytes": Path(path).stat().st_size, "problems": []}
    try:
        text = p.read_text(encoding="utf-8")
        if p.suffix == ".py":
            c = python_constants(text)
            out.update(constants={k: _outline(v) for k, v in c["constants"].items()}, computed=c["computed"], functions=c["functions"])
            if c["functions"] or c["computed"]:
                out["problems"].append("contains rules written as code; transcribe them into the mapping: " + ", ".join(c["functions"] + c["computed"]))
        elif p.suffix == ".json":
            out["outline"] = _outline(json.loads(text))
        else:
            rows = list(csv.DictReader(text.splitlines()))
            want = item["format"].split("columns ")[1].split(", ")
            out["rows"] = len(rows)
            missing = [w for w in want if not rows or w not in rows[0]]
            if missing:
                out["problems"].append("missing columns: " + ", ".join(missing))
    except (UnicodeDecodeError, SyntaxError, json.JSONDecodeError) as e:
        out["problems"].append(f"cannot be read: {e}")
    return out


def inventory(folder) -> list[dict]:
    """One entry per required item: what was found, what it contains by name, what is missing."""
    out, names = [], manifest(folder)["files"]
    for item in ({**q, "file": names[q["key"]]} for q in ITEMS):
        hits = sorted(Path(folder).rglob(item["file"]))
        if not hits:
            out.append({"key": item["key"], "file": item["file"], "found": False, "format": item["format"], "needs": item["needs"], "problems": ["not supplied"]})
        elif len({sha256(h) for h in hits}) > 1:
            out.append({"key": item["key"], "file": item["file"], "found": True, "problems": [f"{len(hits)} different files with this name; keep only the right one"]})
        else:
            out.append(read_item(item, hits[0]))
    return out


# ------------------------------------------------------------------ the rule table
def template() -> dict:
    """An empty mapping, to be filled in by whoever has the files."""
    return {"format": "hgpt.a41_mapping/1", "role": "generator OR validator", "table_file": "girdle_rule_table_v1.json",
            "independent": {"path": "dotted path to the list of elevations", "unit": "deg", "quantity": "humerothoracic_elevation", "zero": "what 0 degrees means", "plane": "plane of elevation"},
            "rules": [{"quantity": q, "path": "dotted path to its list, or constant name in girdle_rules_v1.py after a colon", "unit": "deg or rad", "sign": 1, "angle_type": " | ".join(ANGLE_TYPES),
                       "convention": "ISB or a description of axes and order", "rest_value_deg": None, "sd_deg": None, "source": "study, model test or estimate",
                       "derived_from": "list of ids from data/evidence_v1.json, or [] if from none of them"} for q in QUANTITIES]}


def _at(data, path):
    for k in path.split("."):
        try:
            data = data[int(k)] if isinstance(data, list) else data[k]
        except (KeyError, IndexError, ValueError, TypeError):
            raise ImportProblem(f"the mapping points to {path!r}, which does not exist in the table") from None
    return data


def normalise(folder, mapping: dict) -> dict:
    """The rule table in the engine's terms: degrees, change from rest, engine signs. Raises :class:`ImportProblem` on anything unstated."""
    if mapping.get("format") != "hgpt.a41_mapping/1":
        raise ImportProblem("the mapping has no format 'hgpt.a41_mapping/1'")
    if mapping.get("role") not in ROLES:
        raise ImportProblem("state the role: 'generator' (guides the motion) or 'validator' (judges it), not both")
    f = next(iter(sorted(Path(folder).rglob(mapping["table_file"]))), None)
    if f is None:
        raise ImportProblem(f"{mapping['table_file']} is not in the folder")
    data, who = json.loads(f.read_text()), manifest(folder)
    code = next(iter(sorted(Path(folder).rglob(who["files"]["rules_code"]))), None)
    const = python_constants(code.read_text())["constants"] if code else {}
    get = lambda p: _at(const, p.split(":", 1)[1]) if ":" in p else _at(data, p)
    iv = mapping["independent"]
    for k in ("path", "unit", "quantity", "zero", "plane"):
        if not iv.get(k):
            raise ImportProblem(f"the independent variable does not state its {k}")
    if iv["quantity"] != "humerothoracic_elevation":
        raise ImportProblem("only tables over humerothoracic elevation can be used directly")
    deg = {"deg": 1.0, "rad": 180 / np.pi}
    e = np.asarray(get(iv["path"]), float) * deg[iv["unit"]]
    if e.ndim != 1 or len(e) < 2 or not np.isfinite(e).all() or (np.diff(e) <= 0).any():
        raise ImportProblem("the elevations must be at least two finite, strictly increasing numbers")
    out = []
    for r in mapping["rules"]:
        q = r.get("quantity")
        if q not in QUANTITIES:
            raise ImportProblem(f"unknown quantity {q!r}; known: {', '.join(QUANTITIES)}")
        for k in ("path", "unit", "angle_type", "convention", "source"):
            if not r.get(k):
                raise ImportProblem(f"{q} does not state its {k}")
        if r["angle_type"] not in ANGLE_TYPES:
            raise ImportProblem(f"{q}: angle type must be one of {', '.join(ANGLE_TYPES)}")
        if r.get("sign", 1) not in (1, -1):
            raise ImportProblem(f"{q}: sign must be 1 or -1")
        v = np.asarray(get(r["path"]), float) * deg[r["unit"]] * r.get("sign", 1)
        if v.shape != e.shape or not np.isfinite(v).all():
            raise ImportProblem(f"{q} needs one finite number for each of the {len(e)} elevations")
        if np.abs(v).max() > 180:
            raise ImportProblem(f"{q} contains angles above 180 degrees; check the unit")
        if r["angle_type"] == "absolute":
            if r.get("rest_value_deg") is None:
                raise ImportProblem(f"{q} is absolute: state its value with the arm hanging (rest_value_deg), otherwise it cannot be compared across models")
            v = v - r["rest_value_deg"] * r.get("sign", 1)
        elif r["angle_type"] != "change_from_rest":
            raise ImportProblem(f"{q}: a {r['angle_type'].replace('_', ' ')} cannot be turned into a change from rest without more data; supply the values from the hanging arm on")
        sd = r.get("sd_deg")
        if sd is not None:
            sd = np.asarray(get(sd) if isinstance(sd, str) else sd, float) * deg[r["unit"]]
            if sd.shape not in ((), e.shape) or not (sd > 0).all():
                raise ImportProblem(f"{q}: the deviation must be one positive number, or one for each elevation")
            sd = np.broadcast_to(sd, e.shape).round(4).tolist()
        d = r.get("derived_from")
        if d is not None and not isinstance(d, list):
            raise ImportProblem(f"{q}: derived_from must be a list of evidence ids (an empty list if it comes from none of them)")
        out.append({"quantity": q, "at": e.round(4).tolist(), "value": v.round(4).tolist(), "sd": sd, "convention": r["convention"], "source": r["source"],
                    "given_as": r["angle_type"], "derived_from": d})
    if len({r["quantity"] for r in out}) != len(out):
        raise ImportProblem("a quantity is mapped twice")
    return {"format": "hgpt.a41_rules/1", "set": who["name"], "follows": who["follows"], "status": "IMPORTED_UNVERIFIED", "role": mapping["role"], "table_sha256": sha256(f), "independent": {k: iv[k] for k in ("quantity", "zero", "plane")}, "rules": out}


def as_prior(rules: dict, base: dict, evidence: dict) -> dict:
    """A copy of the engine's guide whose curves come from the imported table. Only for a table with the role of a generator.

    ``evidence``: the evidence file; a rule derived from a study that judges the motion is refused. Where the origin of a rule is not stated,
    that is recorded: the reference check is then not known to be independent of it.
    """
    if rules["role"] != "generator":
        raise ImportProblem("this table is a yardstick; it must not guide the motion it judges")
    judge = {r["id"] for r in evidence["records"] if r["role"].startswith("validator")}
    for r in rules["rules"]:
        both = sorted(judge & set(r["derived_from"] or ()))
        if both:
            raise ImportProblem(f"{r['quantity']} was taken from {', '.join(both)}, which judges the motion; it cannot guide it as well")
    p, free = copy.deepcopy(base), base.get("no_prior", [])
    used = [r for r in rules["rules"] if r["quantity"] not in free]
    p["table"] = {r["quantity"]: {"at": r["at"], "value": r["value"]} for r in used}
    name = f"{rules.get('set', 'a41')}_rule_table_v1"
    p.update(id=name, status="IMPORTED_UNVERIFIED", sources=sorted({name} | {q for r in used for q in r["derived_from"] or ()}), table_sha256=rules["table_sha256"])
    p["not_used"] = [r["quantity"] for r in rules["rules"] if r["quantity"] in free]
    p["origin_not_stated"] = [r["quantity"] for r in used if r["derived_from"] is None]
    return p


def compare_sets(old: dict, new: dict, step=5.0) -> list[dict]:
    """What one imported set of rules changes against another: per angle the largest difference where both say something, and what only one of them has."""
    a, b = ({r["quantity"]: r for r in q["rules"]} for q in (old, new))
    if any(old["independent"][k] != new["independent"][k] for k in ("quantity", "zero", "plane")):
        raise ImportProblem("the two sets count the elevation of the arm differently; they cannot be compared number by number")
    out = []
    for q in QUANTITIES:
        if q not in a and q not in b:
            continue
        row = {"quantity": q, "only_in": None if q in a and q in b else (old if q in a else new).get("set", "a41")}
        if row["only_in"] is None:
            lo, hi = max(a[q]["at"][0], b[q]["at"][0]), min(a[q]["at"][-1], b[q]["at"][-1])
            if lo < hi:
                e = np.unique(np.r_[np.arange(lo, hi, step), hi])
                d = np.interp(e, b[q]["at"], b[q]["value"]) - np.interp(e, a[q]["at"], a[q]["value"])
                i = int(np.abs(d).argmax())
                row.update(compared_deg=[lo, hi], largest_difference=round(float(d[i]), 2), at_deg=round(float(e[i]), 1), mean_difference=round(float(d.mean()), 2))
            else:
                row["compared_deg"] = None
            row["changed"] = [k for k in ("convention", "source", "given_as", "derived_from") if a[q][k] != b[q][k]]
        out.append(row)
    return out


def compare_curves(rules: dict, series: dict, min_elevation=30.0) -> list[dict]:
    """A motion beside an imported table with the role of a validator.

    ``series`` is :func:`reference.girdle_series`. Compared only at elevations the table covers. A row passes or fails only if the table states a
    deviation (band: two of them, at least 3 degrees for reading landmarks); without one the difference is information.
    """
    if rules["role"] != "validator":
        raise ImportProblem("this table guided the motion; it cannot judge it")
    out = []
    for r in rules["rules"]:
        key, sign = ("ST_external_rotation", -1.0) if r["quantity"] == "ST_internal_rotation" else (r["quantity"], 1.0)
        for s, d in series.items():
            e = np.array([f["HT_elevation"] for f in d["frames"]])
            on = (e >= max(min_elevation, r["at"][0])) & (e <= r["at"][-1])
            row = {"quantity": r["quantity"], "side": s, "frames_compared": int(on.sum()), "frames_outside_table": int((~on).sum())}
            if on.any():
                at0 = float(np.interp(d["rest_elevation"], r["at"], r["value"]))
                v = sign * np.array([f[key] for f in d["frames"]])
                want = np.interp(e, r["at"], r["value"]) - at0
                half = np.maximum(2 * np.interp(e, r["at"], r["sd"]), 3.0) if r["sd"] else None
                dev = np.where(on, np.abs(v - want) / (1.0 if half is None else half), -1)
                i = int(dev.argmax())
                row.update(frame=i, elevation=round(float(e[i]), 1), value=round(float(v[i]), 2), table=round(float(want[i]), 2), difference=round(float(v[i] - want[i]), 2),
                           band=None if half is None else round(float(half[i]), 2), inside=None if half is None else bool(dev[i] <= 1))
            out.append(row)
    return out


# ------------------------------------------------------------------ results that belong to one model
def comparable(model_sha256: str, engine_sha256: str) -> tuple[bool, str]:
    if not model_sha256:
        return False, "the file does not say which model it belongs to"
    if model_sha256 != engine_sha256:
        return False, "measured on another version of the model: information only, not a comparison"
    return True, "same model file"


def compare_offsets(landmarks: list, engine_landmarks: dict, model_sha256: str, engine_sha256: str) -> dict:
    """Distance in millimetres between their landmarks and the engine's (both in armature space, metres), if both belong to one model."""
    ok, why = comparable(model_sha256, engine_sha256)
    if not ok:
        return {"comparable": False, "why": why, "rows": []}
    rows = []
    for q in landmarks:
        n = f"{q['name']}_{q['side'][0].upper()}" if q.get("side") else q["name"]
        if n in engine_landmarks and q.get("armature_m") is not None:
            rows.append({"landmark": n, "distance_mm": round(float(np.linalg.norm(np.subtract(q["armature_m"], engine_landmarks[n]))) * 1000, 2), "their_definition": q.get("definition", "not stated")})
        else:
            rows.append({"landmark": n, "distance_mm": None, "their_definition": q.get("definition", "not stated")})
    return {"comparable": True, "why": why, "rows": rows}


def compare_measurements(path, engine_values: dict, engine_sha256: str) -> list[dict]:
    """Rows of a movement or deformation CSV beside the engine's value for the same (quantity, side, frame), or the reason why not."""
    out = []
    for r in csv.DictReader(Path(path).read_text(encoding="utf-8").splitlines()):
        missing = [k for k in MEASURE_FIELDS if not r.get(k)]
        ok, why = comparable(r.get("model_sha256", ""), engine_sha256)
        mine = engine_values.get((r.get("quantity"), r.get("side"), int(float(r["frame"])))) if not missing else None
        if missing:
            ok, why = False, "missing: " + ", ".join(missing)
        elif ok and mine is None:
            ok, why = False, "the engine has no value of this name for this frame"
        out.append({**{k: r.get(k) for k in MEASURE_FIELDS}, "comparable": ok, "why": why, "engine": mine if ok else None, "difference": round(mine - float(r["value"]), 4) if ok else None})
    return out
