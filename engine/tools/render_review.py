"""Matched review pictures: the same cameras, light, frames and scale for every version.

    python3 tools/render_review.py OUT.png CASE.json [CASE2.json ...] --frames standing,0,20,45 --views front,front34R,side,back34R,back [--region body]
        [--heat stretch|squeeze|move] [--size W,H] [--no-equipment]

One row per case and frame, one column per view. Regions: body, shoulderR, shoulderL, armpitR, armpitL, back, elbowR, elbowL, handR, handL.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine import meshops as mo, raster as ra            # noqa: E402
from hgpt_engine.case import Case                               # noqa: E402
from hgpt_engine.parallel import Workers                        # noqa: E402

# azimuth, elevation; anatomical right is the viewer's left from the front
VIEWS = {"front": (0, 3), "front34R": (-40, 5), "front34L": (40, 5), "sideR": (-90, 3), "sideL": (90, 3), "back34R": (-140, 5), "back34L": (140, 5),
         "back": (180, 3), "insideR": (60, 0), "insideL": (-60, 0), "upR": (-35, -25), "upL": (35, -25), "top": (0, 60)}
NAMES = {"front": "front", "front34R": "front 3/4, right", "front34L": "front 3/4, left", "sideR": "right side", "sideL": "left side", "back34R": "back 3/4, right",
         "back34L": "back 3/4, left", "back": "back", "insideR": "from the midline, right", "insideL": "from the midline, left", "upR": "from below, right", "upL": "from below, left", "top": "from above"}


def words(text, width, size=17):
    """The font and the lines a label needs in a picture of this width."""
    from PIL import ImageFont
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size)
    except OSError:
        f = ImageFont.load_default()
    lines = [""]
    for w in text.split(" "):
        if lines[-1] and f.getlength(lines[-1] + " " + w) > width - 18:
            lines.append(w)
        else:
            lines[-1] = (lines[-1] + " " + w).lstrip() if lines[-1] else w
    return f, lines


def label(img, text, rows=None, size=17):
    """The picture with its label in a strip above it, so that the label never covers anything. ``rows``: lines the strip has room for, the same for all pictures of a sheet."""
    from PIL import Image, ImageDraw
    f, lines = words(text, img.shape[1], size)
    strip = 8 + (size + 4) * max(rows or 0, len(lines))
    im = Image.fromarray(np.vstack([np.full((strip, *img.shape[1:]), (245, 245, 243), np.uint8), img]))
    ImageDraw.Draw(im).multiline_text((9, 5), "\n".join(lines), fill=(25, 25, 25), font=f, spacing=3)
    return np.array(im)


def heat_colours(case, t, kind):
    """Per-vertex colours: blue = squeezed or pushed together, white = as at rest, red = stretched too far."""
    st, b = case.stage, case.stage.body
    R = st.rest()
    X = R if t is None else st.positions(t)
    if kind == "move":
        return mo.ramp(np.linalg.norm(X - R, axis=1), 0, 0.05)
    s, ok = mo.edge_stretch(R, X, b.edges)
    v = np.log2(np.where(ok, s, 1))
    hi, lo = np.zeros(b.n), np.zeros(b.n)
    for k in (0, 1):
        np.maximum.at(hi, b.edges[:, k], v)
        np.minimum.at(lo, b.edges[:, k], v)
    x = hi if kind == "stretch" else lo
    lim = np.log2(2.2) if kind == "stretch" else 2.0                       # full colour where the check fails
    return mo.ramp(np.clip(x / lim, -1, 1), -1, 1)


def region_target(case, region, t, height):
    if region == "body":
        return None
    sk = case.stage.sk
    P = sk.rest_pose() if t is None else case.stage.pose(t)
    s = region[-1] if region[-1] in "RL" else "R"
    j = lambda b: P[sk.side_bone(b, s)][:3, 3]
    sx = -1 if s == "R" else 1
    if region.startswith("shoulder"):
        return j("upperarm") + np.array([-0.02 * sx, 0, 0.0]), 0.40 * height
    if region.startswith("armpit"):
        return j("upperarm") + np.array([-0.03 * sx, 0, -0.075]), 0.33 * height
    if region == "back":
        return 0.5 * (P[sk.side_bone("scapula", "R")][:3, 3] + P[sk.side_bone("scapula", "L")][:3, 3]) + np.array([0, 0, -0.05]), 0.60 * height
    if region.startswith("elbow"):
        return j("forearm"), 0.26 * height
    if region.startswith("hand"):
        return 0.5 * (j("hand") + j("middle_01")), 0.20 * height
    raise SystemExit(f"unknown region {region}")


_C = {}


def caption(k, t, view):
    return f"{_C[k].version or _C[k].label}  {'standing' if t is None else f'frame {t:g}'}  {NAMES[view]}"


def tile(a):
    k, t, view, region, heat, size, equipment, cam, rows = a
    case = _C[k]
    az, el = VIEWS[view]
    if region == "body":
        cm = ra.Camera(tuple(cam[0]), cam[1], az, el, 24)
    else:
        c, h = region_target(case, region, t, cam[2])
        cm = ra.Camera(tuple(c), h / (2 * np.tan(np.radians(6))), az, el, 12)
    col = heat_colours(case, t, heat) if heat else None
    return label(ra.render(case.objects(t, col, equipment), cm, size, 2), caption(k, t, view), rows)


def framing(cases):
    """One camera distance and target that keeps body and dumbbells of every case in view over the whole exercise."""
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for c in cases:
        for t in (0, 20, 30, 45):
            for o in c.objects(t):
                if len(o["P"]):
                    lo, hi = np.minimum(lo, o["P"].min(0)), np.maximum(hi, o["P"].max(0))
    h = hi[2] - lo[2]
    return ((lo + hi) / 2 * [0, 1, 1], 1.06 * max(h, 0) / (2 * np.tan(np.radians(12))) + 0.35, h / 1.25)


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--") and not a[i + 1].startswith("--")}
    stop = next((i for i, x in enumerate(a) if x.startswith("--")), len(a))
    out, cases = a[0], [Case.load(p) for p in a[1:stop]]
    frames = [None if x == "standing" else float(x) for x in opt.get("frames", "0,20,45").split(",")]
    views = opt.get("views", "front,front34R,sideR,back34R,back").split(",")
    region = opt.get("region", "body")
    size = tuple(int(x) for x in opt.get("size", "420,620" if region == "body" else "430,430").split(","))
    cam = framing(cases)
    _C.update(enumerate(cases))
    shown = [(k, t, v) for t in frames for k in range(len(cases)) for v in views]
    rows = max(len(words(caption(*q), size[0])[1]) for q in shown)
    jobs = [(*q, region, opt.get("heat"), size, "--no-equipment" not in a, cam, rows) for q in shown]
    with Workers(4) as ex:
        im = list(ex.map(tile, jobs))
    n = len(views)
    ra.write_png(out, ra.vstack([ra.hstack(im[i:i + n]) for i in range(0, len(im), n)]))
    print("saved", out)


if __name__ == "__main__":
    main(sys.argv[1:])
