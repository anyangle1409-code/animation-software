"""Give solved skin a new border, without solving it again.

    python3 tools/hand_over.py CASE.json SOLVED.npz SIDE OUT.npz --flesh NAME=VALUE,...

The settings that say how strongly the solved flesh owns a point of the skin (``trunk_fade_m``, ``above_gh_m``, ``spine_lower_m``, ``throat_lower_m`` ...) only
matter where solved skin and rig are blended. This tool computes that share anew and writes it into a copy; the solved positions stay. ``--flesh`` must repeat
the settings the skin was solved with, plus the new ones. The border may only shrink: a point that was never solved has no position to use.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hgpt_engine import tissue                                        # noqa: E402
from hgpt_engine.adapter import thorax_of                             # noqa: E402
from hgpt_engine.case import Case                                     # noqa: E402
from hgpt_engine.hidden_fold import load_fold                         # noqa: E402
from solve_tissue import settings                                     # noqa: E402


def shrink(idx, w, new_idx, new_w):
    """The old shares, nowhere above the new ones; points the new border leaves out get 0."""
    share = np.zeros(max(idx.max(), new_idx.max()) + 1)
    share[new_idx] = new_w
    return np.minimum(w, share[idx])


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    case, solved, side, out = a[:4]
    if Path(out).exists():
        raise SystemExit(f"{out} exists")
    st = Case.load(case).stage
    fold = load_fold(st.pkg.path)
    T = tissue.ShoulderTissue(st.sk, thorax_of(st.sk), side, st.rest(), st.body.tris, fold=fold[side] if fold else None,
                              options=settings(opt.get("flesh", ""), tissue.DEFAULTS))
    z = np.load(solved, allow_pickle=True)
    d = {k: z[k] for k in z.files}
    w = shrink(d["idx"], d["w"], T.idx, T.w)
    print(f"{side}: {int((w < d['w'] - 1e-6).sum())} of {len(w)} points handed back in part, {int(((w == 0) & (d['w'] > 0)).sum())} of them completely")
    d["w"] = w.astype(d["w"].dtype)
    np.savez_compressed(out, **d)


if __name__ == "__main__":
    main(sys.argv[1:])
