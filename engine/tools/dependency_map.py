"""Which part of the engine needs what: reads the source code and writes the table in docs/PORTABILITY.md.

    python3 tools/dependency_map.py            rewrites the table between the markers
    python3 tools/dependency_map.py --check    fails if the table is out of date (used by tests/test_portability.py)

Modules are read with ``ast``, never executed. "At import" is what a computer needs to load the part at all; "when used" is imported inside a
function, so everything else in the part works without it.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTSIDE = ("numpy", "scipy", "bpy", "bmesh", "mathutils", "PIL")
REPLACEABLE = {"meshops"}                                          # uses scipy's faster search when it is there and its own exact one when not

# stage -> (what it does, modules of hgpt_engine, tools)
STAGES = {
    "Exercise generation": ("exercise file to joint targets, timing, equipment path", ["press", "moves", "clearance", "body", "upper_back", "support", "two_hands", "exercise", "equipment", "a41", "balance"], ["generate_motion", "import_a41"]),
    "Anatomical solving": ("skeleton, landmarks, rib cage, shoulder girdle, arm", ["skeleton", "rotations", "isb", "adapt", "adapter", "thorax", "girdle", "arm", "legs", "biomech", "contact", "ik", "muscle_layer", "ownership"], ["build_adapter", "add_leg_landmarks", "carry_calibration"]),
    "Deformation solving": ("flesh, skin, fabric, hand flesh; authoring only", ["hidden_fold", "lattice", "tissue", "timeline", "skin_rules", "skin_layer", "hand_tissue", "finger_chain", "thumb_base", "grip", "garment", "dressing", "repair", "layers", "runtime", "compact", "wrist_weights", "finger_webs", "seams", "eyelids", "life", "neck", "rounding"], ["adapt_copy", "tidy_model", "soften_model", "soften_picture", "dress_copy", "solve_tissue", "fit_garments", "build_runtime", "compact_movement", "repair_model", "even_seams", "hand_over", "close_loop", "make_exercise", "round_part", "add_life"]),
    "Deformation evaluation": ("posing the model's own rig, measuring surfaces, finding causes", ["deform", "joints", "carrier", "stage", "case", "meshops", "regions", "diagnosis", "axilla", "correctives", "smoothing", "solids", "moments", "replay", "causes"], ["diagnose_layers", "audit_correctives", "attribute_girdle"]),
    "Verification": ("checks, coverage, independent references", ["coverage", "checks", "parallel", "skeleton_checks", "reference", "mesh_checks", "cloth_checks", "equipment_checks", "export_checks", "muscle_checks", "shape_checks", "transfer_checks", "smooth_checks", "face_checks", "life_checks", "standing_checks", "hand_checks", "body_checks", "uncertainty", "check_register", "model_check"], ["verify", "check_model", "check_export", "run_tests", "compare_versions", "report_page", "evidence_table"]),
    "Export": ("glTF file, inspection file, viewer page", ["gltf", "export", "mobile", "thin", "shared", "inspection", "joint_graphs"], ["picture_sheet", "mend_picture", "clean_border", "export_glb", "export_standing", "phone_copy", "share_model", "export_inspection", "build_viewer", "build_app_player", "app_entry"]),
    "Runtime playback": ("what a phone or the app has to do", ["player"], []),
    "Pictures for reviews": ("software renderer and sheets", ["raster"], ["render_review", "heat_sheet", "compare_shading"]),
    "References made elsewhere": ("animations made by hand, recorded and compared with the engine's own; never the source of a movement", ["reference_clip", "reference_compare"], ["import_reference", "compare_reference", "rule_table"]),
    "Blender only": ("reading .blend files, the independent Blender witness, studies of Blender modifiers", [], ["extract_model_blender", "record_animation_blender", "extract_profile_blender", "extract_assets_blender", "blender_reference", "bake_blender", "bake_motion_blender", "study_smoothing"]),
    "Kept from v0.2": ("unchanged, so that v0.2 can be run again", ["muscles", "verify"], ["run_exercise"]),
}


def imports(path):
    """({outside packages at import}, {outside packages when used}, {own modules})."""
    tree, top, late, own = ast.parse(path.read_text()), set(), set(), set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            names = [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            if n.level or (n.module or "").split(".")[0] == "hgpt_engine":
                base = (n.module or "").split(".")[-1]
                own |= {a.name for a in n.names} if base in ("", "hgpt_engine") else {base}
                continue
            names = [n.module or ""]
        else:
            continue
        (top if n in tree.body else late).update(x.split(".")[0] for x in names if x.split(".")[0] in OUTSIDE)
    if path.stem in REPLACEABLE:
        late.discard("scipy")
    return top, late - top, own


def modules():
    return {p.stem: p for p in sorted((ROOT / "hgpt_engine").glob("*.py")) if p.stem != "__init__"}


def tools():
    return {p.stem: p for p in sorted((ROOT / "tools").glob("*.py")) if p.stem != "__init__"}


def needs(names, found, done=None):
    """Outside packages of the given modules and of everything they load: (at import, when used)."""
    done = set() if done is None else done
    top, late = set(), set()
    for n in names:
        if n in done or n not in found:
            continue
        done.add(n)
        a, b, own = found[n]
        c, d = needs([q for q in own if q in found], found, done)
        top |= a | c
        late |= b | d
    return top, late - top


def table():
    M, T = {n: imports(p) for n, p in modules().items()}, {n: imports(p) for n, p in tools().items()}
    rows = ["| Part | What it does | Needs at import | Needs when used | Modules | Tools |", "|---|---|---|---|---|---|"]
    show = lambda s: ", ".join(sorted(s - {"bmesh", "mathutils"})) or "–"
    for stage, (what, mods, tls) in STAGES.items():
        a, b = needs(mods, M)
        for t in tls:
            x, y, own = T[t]
            c, d = needs([q for q in own if q in M], M)
            a, b = a | x | c, b | y | d
        rows.append(f"| {stage} | {what} | {show(a)} | {show(b - a)} | {', '.join(mods) or '–'} | {', '.join(tls) or '–'} |")
    return "\n".join(rows)


def main(a):
    doc = ROOT / "docs" / "PORTABILITY.md"
    text, (start, end) = doc.read_text(), ("<!-- table: tools/dependency_map.py -->", "<!-- end of table -->")
    i, j = text.index(start) + len(start), text.index(end)
    new = text[:i] + "\n" + table() + "\n" + text[j:]
    if "--check" in a:
        return 0 if new == text else 1
    doc.write_text(new)
    print(table())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
