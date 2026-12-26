"""How the upper back follows arms that are raised high, for any exercise done standing or sitting upright.

A person who raises both arms overhead bends the thoracic spine backwards by some ten degrees: hardly at all below shoulder height, in step with the arms above it.
A chest that stays rigid makes the shoulder pay for this: arm, collarbone and shoulder blade have to go about ten degrees further than they do in life.

``data/upper_back_v1.json`` holds the numbers with their sources. The rib cage of the rigs is one rigid piece, so the bend is shared out: what happens below the ribs that carry
the shoulder blades (and half of what happens between them) turns the chest; the rest shows as the tilt of the neck's base. The lower back stays as it is, the face stays level.
A raised arm counts for half: with one arm overhead the back bends half as far (assumption; people also lean and turn then, which is not modelled).
"""
from __future__ import annotations

import json

import numpy as np

from .biomech import DATA
from .rotations import axis_angle, unit

BONES = ("spine_02", "spine_03", "neck", "head")


class UpperBack:
    def __init__(self, sk, rule=None):
        self.sk = sk
        self.rule = r = rule or json.loads((DATA / "upper_back_v1.json").read_text())
        self.rest = sk.fk({})
        self.axis = unit(np.cross(sk.up, sk.forward))            # turning about it by a positive angle tips the body forward
        if not 0 < r["onset_deg"][0] < r["onset_deg"][1] < r["full_at_deg"]:
            raise ValueError("upper back: onset must lie between hanging arms and full elevation")

    def share(self, elevation):
        """0 with hanging arms ... 1 with the arm raised fully; ``elevation`` of the upper arm in the room, degrees. Starts softly, then goes in step with the arm."""
        a, b = self.rule["onset_deg"]
        m = (a + b) / 2
        x = float(elevation)
        k = 0.0 if x <= a else (x - a) ** 2 / (2 * (b - a)) if x < b else x - m
        return k / (self.rule["full_at_deg"] - m)

    def bend(self, elevations):
        """Degrees by which the thoracic spine is bent backwards for the elevations of both upper arms."""
        return self.rule["full_deg"] * float(np.mean([self.share(e) for e in elevations]))

    def joints(self, bend):
        """{bone: turn against the bone below it}, degrees, + = forward."""
        r = self.rule
        chest, neck = r["chest_share"] * bend, r["neck_share"] * bend
        return {**{b: -chest * k for b, k in r["joints"].items()}, "neck": chest - neck, "head": neck}

    def movement(self, bend, below=None):
        """Movement of chest, neck and head from standing: {bone: 4x4, armature space}. ``below``: movement of the bone under ``spine_02`` (None: it stands still)."""
        q, last, out = self.joints(bend), np.eye(4) if below is None else np.asarray(below, float), {}
        for b in BONES:
            X, p = np.eye(4), self.rest[b][:3, 3]
            X[:3, :3] = axis_angle(self.axis, q.get(b, 0.0))
            X[:3, 3] = p - X[:3, :3] @ p
            last = out[b] = last @ X
        return out
