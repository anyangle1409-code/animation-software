#!/usr/bin/env python3
"""Coloured pictures of the strain after each layer, from the numbers tools/diagnose_layers.py saved.

    python3 tools/heat_sheet.py CASE.json HEAT.npz OUT.png [--frame 45] [--layers 4,7,8,8b,10,12] [--views front34R,back34R,front34L,back34L]
        [--show strain|move] [--region shoulders|body] [--size 330,360]

Red = stretched, blue = pushed together, grey = as when standing. The colour is full where the check fails (2.2 times longer, 4 times shorter).
``--show move``: how far each layer moves the skin of the layer before it. Clothes are drawn as in the finished animation.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hgpt_engine import raster as ra                               # noqa: E402
from hgpt_engine.case import COLOUR, Case                          # noqa: E402
from hgpt_engine.mesh_checks import SQUEEZE, STRETCH               # noqa: E402
from hgpt_engine.parallel import Workers                           # noqa: E402
from render_review import NAMES, VIEWS                             # noqa: E402

RED = ((0.937, 0.937, 0.937), (0.957, 0.694, 0.694), (0.925, 0.275, 0.278), (0.62, 0.10, 0.12))
BLUE = ((0.937, 0.937, 0.937), (0.616, 0.784, 0.969), (0.145, 0.490, 0.878), (0.055, 0.239, 0.494))


def arm(x, stops):
    t = np.clip(x, 0, 1) * (len(stops) - 1)
    i = np.minimum(t.astype(int), len(stops) - 2)
    S = np.asarray(stops)
    return S[i] * (1 - (t - i))[:, None] + S[i + 1] * (t - i)[:, None]


def strain_colour(hi, lo):
    """One colour per vertex: the stronger of stretch and squeeze, each on its own scale up to its failing limit."""
    a, b = np.log(np.maximum(hi, 1)) / np.log(STRETCH[1]), -np.log(np.clip(lo, 1e-3, 1)) / np.log(SQUEEZE[1])
    return np.where((a >= b)[:, None], arm(a, RED), arm(b, BLUE))


def font(size):
    from PIL import ImageFont
    try:
        return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size)
    except OSError:
        return ImageFont.load_default()


def text(img, lines, xy, size=17, colour=(25, 25, 25)):
    from PIL import Image, ImageDraw
    im = Image.fromarray(img)
    d = ImageDraw.Draw(im)
    for k, q in enumerate(lines):
        d.text((xy[0], xy[1] + k * (size + 6)), q, fill=colour, font=font(size))
    return np.array(im)


def legend(width, show, limit):
    h = 74
    img = np.full((h, width, 3), 255, np.uint8)
    n, x0 = min(520, width - 420), 18
    u = np.linspace(0, 1, n)
    if show == "move":
        img[16:38, x0:x0 + n] = (arm(u, BLUE) * 255).astype(np.uint8)[None]
        return text(text(text(img, ["0 mm"], (x0, 44), 15), [f"{limit:.0f} mm or more"], (x0 + n - 110, 44), 15), ["moved by this layer"], (x0 + n + 24, 18), 17)
    half = n // 2
    img[16:38, x0:x0 + half] = (arm(1 - np.linspace(0, 1, half), BLUE) * 255).astype(np.uint8)[None]
    img[16:38, x0 + half:x0 + 2 * half] = (arm(np.linspace(0, 1, half), RED) * 255).astype(np.uint8)[None]
    for x, t in ((0, f"{SQUEEZE[1]:g}x shorter"), (half - 38, "unchanged"), (2 * half - 88, f"{STRETCH[1]:g}x longer")):
        img = text(img, [t], (x0 + x, 44), 15)
    return text(img, ["full colour = beyond the failing limit"], (x0 + n + 24, 18), 17)


_G = {}


def tile(a):
    k, f, v, show, cam, size, limit = a
    z, case = _G["z"], _G["case"]
    az, el = VIEWS[v]
    st = case.stage
    c = strain_colour(z[f"{k}_{f}_hi"], z[f"{k}_{f}_lo"]) if show == "strain" else arm(z[f"{k}_{f}_move"] / limit, BLUE)
    obs = [{"P": z[f"{k}_{f}_P"].astype(float), "tris": st.body.tris[st.visible_tris()], "colour": c}] + [{"P": st.positions(f, m), "tris": m.tris, "colour": COLOUR[m.role]} for m in case.others]
    return ra.render(obs, ra.Camera(tuple(cam[0]), cam[1], az, el, 18), size, 2)


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    case, z, out = Case.load(a[0]), np.load(a[1]), a[2]
    L = {q["number"]: q for q in json.loads(str(z["layers"]))}
    f, show = int(opt.get("frame", 45)), opt.get("show", "strain")
    ks = [k for k in opt.get("layers", "4,7,8,8b,10,12").split(",") if f"{k}_{f}_hi" in z and (show == "strain" or f"{k}_{f}_move" in z)]
    views, size = opt.get("views", "front34R,back34R,front34L,back34L").split(","), tuple(int(x) for x in opt.get("size", "330,360").split(","))
    data = {k: z[k] for k in z.files if any(k.startswith(f"{q}_{f}_") for q in ks)}
    _G.update(z=data, case=case)
    sk, P, h = case.stage.sk, case.stage.pose(f), case.stage.sk.meta.get("mesh_height_m", 1.77)
    mid = 0.5 * (P[sk.side_bone("upperarm", "R")][:3, 3] + P[sk.side_bone("upperarm", "L")][:3, 3])
    body = opt.get("region", "shoulders") == "body"
    cam = ((0, 0, h * 0.62), h * 1.5 / (2 * np.tan(np.radians(9)))) if body else (mid + np.array([0, 0, -0.06 * h]), 0.42 * h / (2 * np.tan(np.radians(9))))
    limit = float(opt.get("limit", 30))
    with Workers(4) as ex:
        im = list(ex.map(tile, [(k, f, v, show, cam, size, limit) for k in ks for v in views]))
    n, W = len(views), len(views) * size[0]
    rows = [text(np.full((56, W, 3), 255, np.uint8), [f"{case.label}, frame {f}"], (18, 16), 22), legend(W, show, limit)]
    for i, k in enumerate(ks):
        rows.append(text(np.full((36, W, 3), 245, np.uint8), [f"{L[k]['number']}  {L[k]['title']}"], (18, 8), 18))
        rows.append(np.hstack([text(q, [NAMES[v]], (9, 7), 14, (90, 90, 90)) for q, v in zip(im[i * n:i * n + n], views)]))
    ra.write_png(out, np.vstack(rows))
    print("saved", out)


if __name__ == "__main__":
    main(sys.argv[1:]) if len(sys.argv) > 3 else sys.exit(__doc__)
