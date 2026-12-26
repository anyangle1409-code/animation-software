"""Check a model before the engine works with it: file, size, directions, sides, bones, weights, surface, helpers, landmarks.

    python3 tools/check_model.py PACKAGE ADAPTER OUT.md [--profile PROFILE.json] [--source MODEL.blend] [--shown RECORDING_DIR] [--against OLD_PACKAGE]

PACKAGE comes from tools/extract_model_blender.py. ``--shown`` names a folder of tools/record_animation_blender.py: the standing surface as Blender shows it, with
every modifier. ``--against`` compares with an earlier version of the same model: same bones, same skin, same weights? Next to OUT.md the same findings are written
as OUT.json. Reads only; exits with 1 when an answer is "no". The reports name points of a private model: keep them private.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.adapter import load_config                                   # noqa: E402
from hgpt_engine.deform import ModelPackage                                   # noqa: E402
from hgpt_engine.model_check import check_model, shown_by_blender, table      # noqa: E402
from hgpt_engine.skeleton import Skeleton                                     # noqa: E402


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    pkg, cfg, out = ModelPackage(a[0]), load_config(a[1]), Path(a[2])
    cl = check_model(pkg, cfg, Skeleton.from_profile(opt["profile"]) if "profile" in opt else None, shown_by_blender(opt["shown"]) if "shown" in opt else None,
                     ModelPackage(opt["against"]) if "against" in opt else None, opt.get("source"))
    out.write_text(table(cl, f"Entry check of {pkg.meta['name']}"))
    out.with_suffix(".json").write_text(json.dumps(cl.to_json(), indent=1))
    print(json.dumps(cl.summary()))
    for r in cl.rows:
        if r["level"] != "ok":
            print(f"  {r['level']:4} {r['title']} [{r['region']}] {r['value']} {r['unit']}: {r['problem']}")
    return int(any(r["level"] == "fail" for r in cl.rows))


if __name__ == "__main__":
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    raise SystemExit(main(sys.argv[1:]))
