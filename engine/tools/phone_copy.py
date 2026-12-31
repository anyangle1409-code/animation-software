"""Write the phone's copy of an exported exercise and compare it with the full-quality file on every frame.

    python3 tools/phone_copy.py FULL.glb PHONE.glb [--picture 1024] [--quality 88] [--thin 0.05 [--light 6]]

``--picture`` also makes pictures smaller than so many points a side (needs PIL). ``--thin`` leaves out points of the surface where it stays the same
within about so many millimetres, and the light on it within ``--light`` degrees, at every moment; the report says how far the copy really lies from the full surface. Private data: never committed.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.mobile import compare, compress, points_needed     # noqa: E402


def smaller(side, quality):
    from PIL import Image

    def f(data, mime):
        im = Image.open(io.BytesIO(data))
        if max(im.size) > side:
            im = im.resize([max(1, round(q * side / max(im.size))) for q in im.size], Image.LANCZOS)
        out = io.BytesIO()
        im.convert("RGB").save(out, "JPEG", quality=quality)
        return (out.getvalue(), "image/jpeg") if out.tell() < len(data) else (data, mime)
    return f


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    needed = points_needed(a[0], float(opt.get("thin", 0)), light=float(opt.get("light", 6)))
    r = compress(a[0], a[1], smaller(int(opt["picture"]), int(opt.get("quality", 88))) if "picture" in opt else None, needed)
    r["against_the_full_file"] = compare(a[0], a[1], needed=needed)
    Path(a[1]).with_suffix(".phone.json").write_text(json.dumps(r, indent=1))
    print(json.dumps(r))


if __name__ == "__main__":
    main(sys.argv[1:])
