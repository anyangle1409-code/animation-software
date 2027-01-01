"""Write the phone's copy of an exported exercise and compare it with the full-quality file on every frame.

    python3 tools/phone_copy.py FULL.glb PHONE.glb [FULL_2.glb PHONE_2.glb ...] [--picture 1024] [--quality 88] [--thin 0.05 [--light 6]]

``--picture`` also makes pictures smaller than so many points a side (needs PIL). ``--thin`` leaves out points of the surface where it stays the same
within about so many millimetres, and the light on it within ``--light`` degrees, at every moment; the report says how far the copy really lies from the full surface. Several exercises of one person written in one go keep the same points, so that
tools/share_model.py can take the person out of all of them. Private data: never committed.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.mobile import compare, compress, points_for_all, points_needed     # noqa: E402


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
    files = a[:next((i for i, x in enumerate(a) if x.startswith("--")), len(a))]
    if len(files) < 2 or len(files) % 2:
        sys.exit(__doc__)
    full, phone = files[::2], files[1::2]
    thin, light = float(opt.get("thin", 0)), float(opt.get("light", 6))
    need = [points_needed(full[0], thin, light=light)] if len(full) == 1 else points_for_all(full, thin, light=light)
    for src, dst, needed in zip(full, phone, need):
        r = compress(src, dst, smaller(int(opt["picture"]), int(opt.get("quality", 88))) if "picture" in opt else None, needed)
        r["against_the_full_file"] = compare(src, dst, needed=needed)
        Path(dst).with_suffix(".phone.json").write_text(json.dumps(r, indent=1))
        print(json.dumps(r))


if __name__ == "__main__":
    main(sys.argv[1:])
