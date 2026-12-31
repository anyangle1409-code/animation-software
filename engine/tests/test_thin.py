"""Points a surface does not need (hgpt_engine/thin.py), on shapes whose answer is known."""
import unittest

import numpy as np

from hgpt_engine import thin as th


def sheet(m=21, side=0.04):
    x = np.linspace(0, side, m)
    P = np.array([[a, b, 0.0] for b in x for a in x])
    i = np.arange(m * m).reshape(m, m)
    q = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
    return P, np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]])


def area(P, T):
    return np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1).sum() / 2


def ball(m=5, r=0.05):
    P = [np.array(p, float) for p in [(0, 0, 1), (1, 0, 0), (0, 1, 0), (-1, 0, 0), (0, -1, 0), (0, 0, -1)]]
    T = [(0, 1, 2), (0, 2, 3), (0, 3, 4), (0, 4, 1), (5, 2, 1), (5, 3, 2), (5, 4, 3), (5, 1, 4)]
    for _ in range(m):
        seen, new = {}, []

        def mid(a, b):
            k = (min(a, b), max(a, b))
            if k not in seen:
                q = P[a] + P[b]
                P.append(q / np.linalg.norm(q))
                seen[k] = len(P) - 1
            return seen[k]
        for a, b, c in T:
            x, y, z = mid(a, b), mid(b, c), mid(c, a)
            new += [(a, x, z), (x, b, y), (z, y, c), (x, y, z)]
        T = new
    return np.array(P) * r, np.array(T)


def height(P, T, at):
    """Height of the net above the places ``at``."""
    w = th._within(np.c_[at, np.zeros(len(at))][:, None] * [1, 1, 0], *(P[T[:, k]][None] * [1, 1, 0] for k in range(3)))
    i = w.min(2).argmax(1)
    j = np.arange(len(at))
    return (np.clip(w[j, i], 0, 1) * P[T[i]][:, :, 2]).sum(1)


class Thin(unittest.TestCase):
    def test_a_flat_sheet_needs_few_points_and_keeps_its_border(self):
        P, T = sheet()
        keep, new = th.thin(P, T, 1e-5)
        rim = th.border(T, len(P))
        self.assertTrue(np.isin(np.flatnonzero(rim), keep).all())
        self.assertLess(len(keep) - rim.sum(), 0.25 * (~rim).sum())
        self.assertAlmostEqual(area(P, new), area(P, T), places=12)
        self.assertTrue(np.isin(new, keep).all())

    def test_a_ball_stays_within_the_tolerance_and_closed(self):
        P, T = ball()
        keep, new = th.thin(P, T, 2e-4, turn=25)
        self.assertLess(len(keep), 0.6 * len(P))
        self.assertFalse(th.border(new, len(P))[keep].any())
        self.assertLess(abs(np.linalg.norm(P[new].mean(1), axis=1) - 0.05).max(), 5e-4)      # the middle of a side lies deepest

    def test_light_and_shadow_stay(self):
        """A ripple far lower than the tolerance is still seen by its shading."""
        P, T = sheet(41)
        P[:, 2] = 1e-4 * np.sin(P[:, 0] * 2 * np.pi / 0.01)                                      # a tenth of a millimetre, four degrees steep
        from hgpt_engine.meshops import vertex_normals
        N, n = vertex_normals(P, T), {}
        for light in (1.5, 90.0):
            keep, new = th.thin(P, T, 5e-4, light=light)
            gone = np.setdiff1d(np.arange(len(P)), keep)
            flat = P * [1, 1, 0]
            w = th._within(flat[gone][:, None], *(flat[new[:, k]][None] for k in range(3)))
            i, j = w.min(2).argmax(1), np.arange(len(gone))
            f = (w[j, i][:, :, None] * N[new[i]]).sum(1)
            turn = np.degrees(np.arccos(np.clip((f * N[gone]).sum(1) / np.linalg.norm(f, axis=1), -1, 1)))
            n[light] = (len(keep), turn.max())
        self.assertLess(n[1.5][1], 1.6)
        self.assertGreater(n[90.0][1], 2.5)
        self.assertGreater(n[1.5][0], n[90.0][0])

    def test_a_wrinkle_of_one_pose_keeps_its_points(self):
        P, T = sheet(31)
        Q = P.copy()
        at = abs(P[:, 0] - 0.02) < 0.0045
        Q[:, 2] = 0.0012 * np.cos((P[:, 0] - 0.02) / 0.0045 * np.pi / 2) ** 2 * at
        one, _ = th.thin(P, T, 3e-5)
        two, new = th.thin(np.stack([P, Q]), T, 3e-5)
        inside = at & ~th.border(T, len(P))
        self.assertGreater(np.isin(np.flatnonzero(inside), two).sum(), 3 * np.isin(np.flatnonzero(inside), one).sum())
        self.assertLess(abs(Q[:, 2] - height(Q, new, Q[:, :2])).max(), 1.5e-4)

    def test_points_named_to_stay_do_stay(self):
        P, T = sheet()
        stay = np.zeros(len(P), bool)
        stay[[45, 100, 222]] = True
        keep, _ = th.thin(P, T, 1e-4, stay=stay)
        self.assertTrue(np.isin([45, 100, 222], keep).all())

    def test_the_picture_does_not_slide(self):
        P, T = sheet()
        uv = P[:, :2] / 0.04
        bent = uv.copy()
        bent[:, 0] = uv[:, 0] + 0.12 * np.sin(uv[:, 0] * np.pi * 4) / (4 * np.pi) * 4      # the picture is stretched unevenly
        a, _ = th.thin(P, T, 1e-4, uv=uv, slide=1e-4)
        b, _ = th.thin(P, T, 1e-4, uv=bent, slide=1e-4)
        self.assertGreater(len(b), 1.25 * len(a))


if __name__ == "__main__":
    unittest.main()
