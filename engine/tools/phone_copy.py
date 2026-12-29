"""Write the phone's copy of an exported exercise and compare it with the full-quality file on every frame.

    python3 tools/phone_copy.py FULL.glb PHONE.glb [--picture 1024] [--quality 88]

``--picture`` also makes pictures smaller than so many points a side (needs PIL). Private data: never committed.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.mobile import compare, compress     # noqa: E402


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
    r = compress(a[0], a[1], smaller(int(opt["picture"]), int(opt.get("quality", 88))) if "picture" in opt else None)
    r["against_the_full_file"] = compare(a[0], a[1])
    Path(a[1]).with_suffix(".phone.json").write_text(json.dumps(r, indent=1))
    print(json.dumps(r))


if __name__ == "__main__":
    main(sys.argv[1:])
