"""Add the landmarks of hip, knee and ankle to a model profile, read from the model's standing skin (hgpt_engine/legs.py).

    python3 tools/add_leg_landmarks.py PACKAGE PROFILE ADAPTER OUT_PROFILE.json

Every other landmark stays exactly as it is; an existing file is never overwritten. The result holds coordinates of a private model.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.adapter import load_config                       # noqa: E402
from hgpt_engine.deform import ModelPackage                        # noqa: E402
from hgpt_engine.legs import add_leg_landmarks                     # noqa: E402
from hgpt_engine.ownership import make_evaluator                   # noqa: E402
from hgpt_engine.skeleton import Skeleton                          # noqa: E402


def main(a):
    if len(a) != 4:
        raise SystemExit(__doc__)
    pkg, sk, out = ModelPackage(a[0]), Skeleton.from_profile(a[1]), Path(a[3])
    if out.exists():
        raise SystemExit(f"{out} exists already; choose another name")
    ev = make_evaluator(pkg, load_config(a[2]))
    me = pkg.body
    found = add_leg_landmarks(sk, me.with_keys(ev.key_values(me, ev.pose({}))), me.tris)
    out.write_text(json.dumps(sk.to_profile(), default=lambda o: o.tolist() if isinstance(o, np.ndarray) else float(o)))
    for s, q in found.items():
        print(f"{'right' if s == 'R' else 'left'} knee: axis at {q['level_of_stature']:.3f} of the stature, {q['rig_joint_below_mm']:.0f} mm above the rig's joint; "
              f"the knee stands out {q['stands_out_mm']:.1f} mm there")


if __name__ == "__main__":
    main(sys.argv[1:])
