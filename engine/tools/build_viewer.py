"""Put the viewer into one HTML file, on its own or together with an exercise. Needs only Python's standard library.

    python3 tools/build_viewer.py OUT.html [--a A.glb] [--ia A.json] [--b B.glb] [--ib B.json]

Without models the file is the plain viewer (viewer/hgpt_viewer.html, safe to share). With models it opens them by itself, without any
server or network; such a file contains a private model and must never be committed or published.
"""
from __future__ import annotations

import base64
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "viewer" / "src"
CODE = ("model.js", "measure.js", "overlays.js", "graphs.js", "render.js", "app.js")


def page(files=None) -> str:
    """The complete page as text. ``files``: {"a": glb, "ia": json, "b": glb, "ib": json}."""
    t = (SRC / "page.html").read_text()
    pack = []
    for k, f in (files or {}).items():
        f = Path(f)
        body = f.read_text().replace("</", "<\\/") if k.startswith("i") else base64.b64encode(f.read_bytes()).decode()
        pack.append(f'<script type="text/plain" id="embed-{k}" data-name="{f.name}">{body}</script>')
    code = "\n".join((SRC / c).read_text() for c in CODE)
    for mark, text in (("/*STYLE*/", (SRC / "style.css").read_text()), ("<!--EMBED-->", "\n".join(pack)), ("/*CODE*/", code)):
        if t.count(mark) != 1:
            raise ValueError(f"page.html must hold {mark} once")
        a, b = t.split(mark)
        t = a + text + b
    return t


def main(a):
    files = {a[i][2:]: a[i + 1] for i in range(1, len(a) - 1) if a[i].startswith("--")}
    if set(files) - {"a", "ia", "b", "ib"}:
        sys.exit(__doc__)
    t = page(files)
    Path(a[0]).write_text(t)
    print("saved", a[0], round(len(t) / 1e6, 2), "MB", "with a private model: do not publish" if files else "")


if __name__ == "__main__":
    main(sys.argv[1:]) if len(sys.argv) > 1 else sys.exit(__doc__)
