"""The record the Home Gym PT app wants beside a demonstration file (its docs/animation-integration.md), measured from the file itself.

    python3 tools/app_entry.py FILE.glb EXERCISE_ID female|male MODEL_ID MODEL_VERSION ANIMATION_VERSION OUT.json [--equipment dumbbells=1]

The camera is measured on every frame, so that at zoom 1 the person and the equipment are in view from every angle. The approval is always written as
"pending": only the owner can approve, and the app shows nothing that is not approved.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hgpt_engine.gltf import C                   # noqa: E402
from hgpt_engine.player import GlbPlayer          # noqa: E402

MARGIN, PITCH_DEG = 0.05, 4.0
FOV_DEG = float(re.search(r"const FOV = ([\d.]+) \*", (Path(__file__).resolve().parent.parent / "viewer/src/app_player.js").read_text()).group(1))      # one number, kept in one place


def camera(clouds) -> dict:
    """Target and distance (metres, y up) from which every point of every cloud is in view from all round, in a picture at least as wide as high."""
    low = min(float(P[:, 1].min()) for P in clouds)
    high = max(float(P[:, 1].max()) for P in clouds)
    lo = np.min([P[:, [0, 2]].min(0) for P in clouds], 0)
    hi = np.max([P[:, [0, 2]].max(0) for P in clouds], 0)
    x, z = (lo + hi) / 2
    r = max(float(np.hypot(P[:, 0] - x, P[:, 2] - z).max()) for P in clouds)
    half, t, p = (high - low) / 2, math.radians(FOV_DEG / 2), math.radians(PITCH_DEG)
    up = half * math.cos(p) + r * math.sin(p)                   # seen slightly from above, the near and far edge of the turning circle stand higher and lower
    tall = up / (math.tan(t) * (1 - MARGIN)) + r * math.cos(p) + half * math.sin(p)
    wide = r / math.sin(math.atan(math.tan(t) * (1 - MARGIN))) + half * math.sin(p)
    return {"view": "three-quarter", "distance": round(max(tall, wide), 4), "target": [round(x, 4), round((low + high) / 2, 4), round(z, 4)]}


def entry(path, exercise, body, model, model_version, animation_version, equipment=()) -> dict:
    path, G = Path(path), GlbPlayer(path)
    data, e = path.read_bytes(), G.j["asset"].get("extras", {})
    n, fps = int(e["frames"]), float(e["fps"])
    clouds = [np.vstack([s["P"] for s in G.surfaces(f / fps, normals=False)]) @ C.T for f in range(n)]
    return {"exerciseId": exercise, "modelId": model, "modelVersion": model_version, "body": body, "animationVersion": animation_version, "equipment": [{"id": i, "version": v} for i, v in equipment],
            "frameCount": n, "frameRate": fps, "durationMs": round(1000 * n / fps), "camera": camera(clouds), "file": path.name, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
            "compatibility": 1, "approval": {"status": "pending", "by": "", "at": "", "reference": ""}}


def main(a):
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
    glb, exercise, body, model, mv, av, out = a[:7]
    E = entry(glb, exercise, body, model, mv, av, [tuple(q.split("=")) for q in opt.get("equipment", "").split(",") if q])
    Path(out).write_text(json.dumps(E, indent=1))
    print(json.dumps(E))


if __name__ == "__main__":
    main(sys.argv[1:])
