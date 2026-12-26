"""Turn a recorded animation into a reference case that the engine can check and compare. See hgpt_engine/reference_clip.py.

    python3 tools/import_reference.py CLIP_DIR PACKAGE PROFILE.json ADAPTER OUT_CASE.json --exercise ID/VERSION [--label TEXT] [--equipment EQUIPMENT.json]

CLIP_DIR comes from tools/record_animation_blender.py. PACKAGE must have been extracted from the same file; PROFILE is the calibration of that model.
Writes OUT_CASE.json, OUT_CASE_motion.json and OUT_CASE_notes.json (what was noticed: bones that leave their joint or change size, size of the dumbbells,
meshes that were not recorded). All of them are private. Nothing is overwritten.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import reference_clip as rc                      # noqa: E402
from hgpt_engine.deform import ModelPackage                      # noqa: E402
from hgpt_engine.skeleton import Skeleton                        # noqa: E402


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    folder, package, profile, adapter, out = a[:5]
    out = Path(out)
    files = {k: out.with_name(out.stem + k) for k in ("_motion.json", "_notes.json")}
    for p in (out, *files.values()):
        if p.exists():
            raise SystemExit(f"{p} exists already; choose another name")
    clip, pkg, sk = rc.Clip(folder), ModelPackage(package), Skeleton.from_profile(profile)
    exercise, version = opt["exercise"].split("/")
    equipment = json.loads(Path(opt["equipment"]).read_text()) if "equipment" in opt else {"type": "dumbbell", "shape": "hex", "handle_radius": 0.016, "clear_length": 0.135, "head_length": 0.083, "head_circumradius": 0.0694}
    try:
        motion, notes = rc.motion_of(clip, sk, exercise, version, equipment)
    except rc.ReferenceProblem as e:
        raise SystemExit(f"not imported: {e}") from None
    use, stand, left = rc.surfaces(clip, pkg)
    notes |= {"same_source_file": pkg.meta.get("source_sha256") == clip.info["source_sha256"], "surfaces": list(use), "standing_surfaces": list(stand), "surfaces_left_out": left}
    text = {"_motion.json": json.dumps(motion), "_notes.json": json.dumps(notes, indent=1)}      # both can be written, or neither is
    for k, v in text.items():
        files[k].write_text(v)
    out.write_text(json.dumps({"label": opt.get("label", f"reference: {clip.info['source_file']}"), "version": "reference", "reference": True, "package": str(Path(package).resolve()), "adapter": adapter,
                               "profile": str(Path(profile).resolve()), "equipment": equipment, "motion": str(files["_motion.json"].resolve()), "followers": "rest", "hidden": "model",
                               "recorded": use, "recorded_rest": stand}, indent=1))
    print(json.dumps(notes, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
