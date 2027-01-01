"""Where the weight of the body is: centre of mass from joint centres and published shares of the body's parts.

Shares and places of the centres: de Leva 1996 (adjusted from Zatsiorsky's gamma-ray measurements of young adults). The table is written from memory; head,
trunk, upper arm, forearm and the woman's thigh agree with the excerpts that could be read, and each column adds up to 100 %. The body of the fixture is not
the average body, so a second estimate from the volume of its own skin (even density) is available as a cross-check: :func:`from_volume`.
"""
from __future__ import annotations

import numpy as np

# part: (from, to, share of the body's mass man / woman in %, place of the centre from the first point man / woman in % of the length)
PARTS = {"head": ("VERTEX", "CHIN", (6.94, 6.68), (59.76, 58.94)), "trunk": ("IJ", "HIPS", (43.46, 42.57), (44.86, 41.51)),
         "upper_arm": ("GH", "EJC", (2.71, 2.55), (57.72, 57.54)), "forearm": ("EJCF", "WJCF", (1.62, 1.38), (45.74, 45.59)),
         "hand": ("WJC", "KNUCKLE", (0.61, 0.56), (79.00, 74.74)), "thigh": ("HJC", "KJC", (14.16, 14.78), (40.95, 36.12)),
         "shin": ("KJCS", "AJC", (4.33, 4.81), (44.59, 44.16)), "foot": ("HEEL", "TOES", (1.37, 1.29), (44.15, 40.14))}
LIMBS = ("upper_arm", "forearm", "hand", "thigh", "shin", "foot")
CONTACT_M = 0.005                                                # a sole carries weight where it lies within this height of its lowest point; the tip of a shoe is turned up


class Balance:
    """``sex``: "male" or "female". ``foot``: {"R": (heel, tips of the toes), "L": ...} in the standing pose, armature space: from the skin of
    the foot, or, for a person in shoes (``soles``: the points of each shoe), from the part of the sole that touches the floor. The skin inside a shoe may be shaped to
    its lining and then says nothing about the length a person stands on."""

    def __init__(self, sk, sex, skin, soles=()):
        self.sk, self.col = sk, {"male": 0, "female": 1}[sex]
        P, up = sk.fk({}), np.asarray(sk.up, float)
        X = np.asarray(skin, float)
        self.floor = float((X @ up).min())
        self.local = {}                                          # points without a landmark, kept in the coordinates of their bone
        keep = lambda name, bone, p: self.local.__setitem__(name, (bone, np.linalg.inv(sk.bones[bone].rest)[:3, :3] @ (np.asarray(p, float) - sk.bones[bone].rest[:3, 3])))
        top = X[(X @ up).argmax()]
        head = sk.bones["head"].rest[:3, 3]
        keep("VERTEX", "head", head + up * ((top - head) @ up))
        keep("CHIN", "head", head)                               # the head bone starts at the base of the skull, about the height of the jaw's angle
        self.foot = {}
        for s in "RL":
            ankle, toe = P[sk.side_bone("foot", s)][:3, 3], P[sk.side_bone("toe", s)][:3, 3]
            d = toe - ankle
            d = d - (d @ up) * up
            d /= np.linalg.norm(d)
            side = np.cross(up, d)
            near = X[((X - ankle) @ up < 0.02) & (np.abs((X - ankle) @ side) < 0.075)]
            worn = [np.asarray(V, float) for V in soles if np.linalg.norm((np.mean(V, 0) - ankle) - ((np.mean(V, 0) - ankle) @ up) * up) < 0.12]
            if worn:
                near = np.concatenate([V[V @ up < (V @ up).min() + CONTACT_M] for V in worn])
            t = (near - ankle) @ d
            base = ankle - ((ankle @ up) - self.floor) * up
            self.foot[s] = (base + d * t.min(), base + d * t.max())
            keep(f"HEEL_{s}", sk.side_bone("foot", s), self.foot[s][0] + up * 0.03)
            keep(f"TOES_{s}", sk.side_bone("foot", s), self.foot[s][1] + up * 0.01)
            keep(f"KNUCKLE_{s}", sk.side_bone("hand", s), P[sk.side_bone("middle_01", s)][:3, 3])

    def point(self, pose, name):
        if name == "HIPS":
            return (self.sk.landmark_world(pose, "HJCP_R") + self.sk.landmark_world(pose, "HJCP_L")) / 2
        if name in self.local:
            b, v = self.local[name]
            return pose[b][:3, :3] @ v + pose[b][:3, 3]
        return self.sk.landmark_world(pose, name)

    def centre(self, pose, loads=()):
        """Centre of mass of the body and what it holds; ``loads``: [(mass as a share of the body's, point), ...]."""
        m, c = 0.0, np.zeros(3)
        for part, (a, b, share, place) in PARTS.items():
            for s in "RL" if part in LIMBS else ("",):
                p, q = (self.point(pose, f"{n}_{s}" if s else n) for n in (a, b))
                c += share[self.col] * (p + (q - p) * place[self.col] / 100)
                m += share[self.col]
        for share, p in loads:
            c += 100 * share * np.asarray(p, float)
            m += 100 * share
        return c / m

    def support(self):
        """(heel, toes) of both feet together along the forward direction: the length on which the weight can rest, as two numbers (metres forward)."""
        fw = np.asarray(self.sk.forward, float)
        return max(self.foot[s][0] @ fw for s in "RL"), min(self.foot[s][1] @ fw for s in "RL")


def from_volume(X, tris):
    """Centre of the enclosed volume of a closed surface (all parts equally dense)."""
    a, b, c = (np.asarray(X, float)[tris[:, i]] for i in range(3))
    v = np.einsum("ij,ij->i", a, np.cross(b, c)) / 6
    return ((a + b + c) / 4 * v[:, None]).sum(0) / v.sum()
