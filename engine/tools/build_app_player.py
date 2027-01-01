"""Put the player for the Home Gym PT app into one JavaScript module. Needs only Python's standard library.

    python3 tools/build_app_player.py OUT.js

The module exports ``hgptRenderer(canvas, {bytes, asset})``, the function the app registers for its renderer contract 1.
``hgptOpen(person, exercise)`` turns the two files of docs/SHARED_MODEL.md into what hgptRenderer takes as ``bytes``. It holds the same reader
and the same graphics code as the viewer, so what was checked there is what the app shows. It holds no model and is safe to share.
"""
from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "viewer" / "src"
CODE = ("model.js", "shared.js", "measure.js", "render.js")


def module() -> str:
    inner = "\n".join((SRC / c).read_text().replace('"use strict";\n', "", 1) for c in CODE)
    head = "// Home Gym PT demonstration player. Written by tools/build_app_player.py of the animation engine: change it there, not here.\n"
    # the viewer's files share one object on the page; here that object stays inside the module
    return f"{head}const H = {{}};\n(function (globalThis) {{\n{inner}\n}})({{ HGPT: H }});\n{(SRC / 'app_player.js').read_text()}"


def main(a):
    if len(a) != 1:
        sys.exit(__doc__)
    Path(a[0]).write_text(module())
    print("saved", a[0], f"{Path(a[0]).stat().st_size / 1000:.0f} kB")


if __name__ == "__main__":
    main(sys.argv[1:])
