"""Take the calibration of a model over to a later version of it that has the same skeleton (no Blender needed).

    python3 tools/carry_calibration.py KNOWN_PROFILE.json PACKAGE_DIR ADAPTER OUT_PROFILE.json

For a model whose skin, clothes or textures were edited while its bones stayed where they are: joint centres, rib cage and landmarks are copied, never fitted again.
Stops when a shared bone has moved. Prints how deep every landmark lies under the new skin and which depths are implausible there. An existing file is never
overwritten. The result holds coordinates of a private model.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.adapter import carry_calibration, load_config    # noqa: E402
from hgpt_engine.deform import ModelPackage                        # noqa: E402
from hgpt_engine.ownership import make_evaluator                   # noqa: E402
from hgpt_engine.skeleton import Skeleton                          # noqa: E402


def main(a):
    if len(a) != 4:
        raise SystemExit(__doc__)
    known, pkg, cfg, out = Skeleton.from_profile(a[0]), ModelPackage(a[1]), load_config(a[2]), Path(a[3])
    if out.exists():
        raise SystemExit(f"{out} exists already; choose another name")
    if pkg.meta["source_sha256"] != cfg["source_sha256"]:
        raise SystemExit("package and adapter refer to different source files")
    ev = make_evaluator(pkg, cfg)
    try:
        sk, rows = carry_calibration(pkg, cfg, known, {m.name: ev.key_values(m, ev.pose({})) for m in pkg.meshes})
    except ValueError as e:
        raise SystemExit(str(e)) from None
    out.write_text(json.dumps(sk.to_profile(), default=lambda o: o.tolist() if isinstance(o, np.ndarray) else float(o)))
    print(json.dumps({"model": cfg["model"], "calibration_from": sk.meta["calibration_from"], "landmarks": len(sk.landmarks), "checked": len(rows),
                      "implausible": [(r["landmark"], r["depth_mm"], r["expected_mm"], r["problem"]) for r in rows if not r["ok"]]}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
