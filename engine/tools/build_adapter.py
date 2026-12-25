"""Calibrate a model adapter from a private model package (no Blender needed).

    python3 tools/build_adapter.py PACKAGE_DIR ADAPTER_NAME OUT_DIR [--rules v3|v4]

Writes OUT_DIR/<model>_calibration.json and <model>_profile_v3.json, or with ``--rules v4`` <model>_calibration_v4.json and <model>_profile_v4.json
(adapter.RULES says what is new). The files contain coordinates of a private model: keep them with the private files.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hgpt_engine.adapter import calibrate_model, load_config  # noqa: E402
from hgpt_engine.deform import ModelPackage  # noqa: E402
from hgpt_engine.ownership import make_evaluator  # noqa: E402


def main(a):
    if len(a) < 4:
        raise SystemExit(__doc__)
    rules = a[a.index("--rules") + 1] if "--rules" in a else "v3"
    pkg, cfg, out = ModelPackage(a[1]), load_config(a[2]), Path(a[3])
    if pkg.meta["source_sha256"] != cfg["source_sha256"]:
        raise SystemExit("package and adapter refer to different source files")
    owned = {b for d in cfg["ownership"].values() for b in d["bones"]}
    missing = [n for n in pkg.order if n not in owned]
    if missing:
        raise SystemExit(f"bones without an owner: {missing}")
    ev = make_evaluator(pkg, cfg)                                 # the standing surface exactly as the engine will show it
    stand = ev.pose({})
    sk, cal = calibrate_model(pkg, cfg, {m.name: ev.key_values(m, stand) for m in pkg.meshes}, rules)
    out.mkdir(parents=True, exist_ok=True)
    conv = lambda o: o.tolist() if isinstance(o, np.ndarray) else float(o)
    json.dump(cal, open(out / f"{cfg['model']}_calibration{'' if rules == 'v3' else '_' + rules}.json", "w"), indent=1, default=conv)
    json.dump(sk.to_profile(), open(out / f"{cfg['model']}_profile_{rules}.json", "w"), default=conv)
    bad = [r for r in cal["landmark_validation"] if not r["ok"]]
    print(json.dumps({"model": cfg["model"], "landmarks": len(sk.landmarks), "checked": len(cal["landmark_validation"]),
                      "implausible": [(r["landmark"], r["depth_mm"], r["problem"]) for r in bad],
                      "joint_centres": cal["joint_centres"], "scapula_fit": cal["scapula_fit"],
                      "thorax": cal["thorax"]["calibration"]}, indent=1, default=conv))


if __name__ == "__main__":
    main(sys.argv)
