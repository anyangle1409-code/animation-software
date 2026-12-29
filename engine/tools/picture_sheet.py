"""One picture for a mesh that uses several: a phone then draws the mesh in one go, and the exporter needs one set of picture coordinates.

    python3 tools/picture_sheet.py OUT.jpg PICTURE_OF_MATERIAL_0:SIZE PICTURE_OF_MATERIAL_1:SIZE ... [--quality 92]

The pictures stand side by side, each SIZE points square; the space left over gets the mean colour of the first one, so that smaller copies of the sheet take
no foreign colour in at the edges. Writes OUT.json beside it: the picture and the box of every material in picture coordinates (0 to 1, from the bottom left).
``tools/export_glb.py --textures MESH=OUT.json`` uses it. Needs PIL. Private data: never committed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def main(a):
    from PIL import Image

    quality = int(a[a.index("--quality") + 1]) if "--quality" in a else 92
    items = [q.rsplit(":", 1) for q in (a[1:a.index("--quality")] if "--quality" in a else a[1:])]
    size = [int(s) for _, s in items]
    W, H = sum(size), max(size)
    pics = [Image.open(p).convert("RGB") for p, _ in items]
    out, x, boxes = Image.new("RGB", (W, H), pics[0].resize((1, 1), Image.BOX).getpixel((0, 0))), 0, []
    for im, s in zip(pics, size):
        out.paste(im.resize((s, s), Image.LANCZOS), (x, H - s))
        boxes.append([x / W, 0.0, s / W, s / H])
        x += s
    out.save(a[0], "JPEG", quality=quality, subsampling=0)
    Path(a[0]).with_suffix(".json").write_text(json.dumps({"picture": Path(a[0]).name, "boxes": boxes}))
    print(json.dumps({"size": [W, H], "bytes": Path(a[0]).stat().st_size, "boxes": boxes}))


if __name__ == "__main__":
    main(sys.argv[1:])
