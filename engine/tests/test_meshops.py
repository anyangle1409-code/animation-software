"""The measuring instruments, checked against closed-form answers on synthetic meshes."""
import math
import os
import sys
import unittest

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from hgpt_engine import meshops as mo  # noqa: E402
from hgpt_engine.rotations import axis_angle  # noqa: E402


def grid(nx=8, ny=8, d=0.1):
    v = np.array([[i * d, j * d, 0.0] for j in range(ny + 1) for i in range(nx + 1)])
    t = []
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            t += [[a, a + 1, a + nx + 2], [a, a + nx + 2, a + nx + 1]]
    return v, np.array(t)


def edges_of(t):
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    return np.unique(e, axis=0)


def sphere(r=1.0, n=32, m=16):
    v = [[0, 0, r]]
    for i in range(1, m):
        th = math.pi * i / m
        for j in range(n):
            ph = 2 * math.pi * j / n
            v.append([r * math.sin(th) * math.cos(ph), r * math.sin(th) * math.sin(ph), r * math.cos(th)])
    v.append([0, 0, -r])
    t = []
    ring = lambda i, j: 1 + (i - 1) * n + j % n
    for j in range(n):
        t.append([0, ring(1, j), ring(1, j + 1)])
        t.append([len(v) - 1, ring(m - 1, j + 1), ring(m - 1, j)])
    for i in range(1, m - 1):
        for j in range(n):
            a, b, c, d = ring(i, j), ring(i + 1, j), ring(i + 1, j + 1), ring(i, j + 1)
            t += [[a, b, c], [a, c, d]]
    return np.array(v, float), np.array(t)


class Strain(unittest.TestCase):
    def setUp(self):
        self.v, self.t = grid()
        self.e = edges_of(self.t)

    def test_rigid_motion_has_no_strain(self):
        R = axis_angle((1, 2, 3), 77)
        p = self.v @ R.T + [3, -2, 5]
        s, ok = mo.edge_stretch(self.v, p, self.e)
        self.assertTrue(ok.all())
        self.assertLess(np.abs(s - 1).max(), 1e-12)
        ts = mo.triangle_strain(self.v, p, self.t)
        for k in ("s_max", "s_min", "area_ratio"):
            self.assertLess(np.abs(ts[k] - 1).max(), 1e-9, k)

    def test_uniform_scale(self):
        s, _ = mo.edge_stretch(self.v, self.v * 6.76, self.e)
        self.assertAlmostEqual(float(s.max()), 6.76, places=9)
        ts = mo.triangle_strain(self.v, self.v * 6.76, self.t)
        self.assertAlmostEqual(float(ts["area_ratio"].max()), 6.76 ** 2, places=6)

    def test_simple_shear_principal_stretches(self):
        g = 0.8
        p = self.v.copy()
        p[:, 0] += g * p[:, 1]
        ts = mo.triangle_strain(self.v, p, self.t)
        hi = math.sqrt(1 + g * g / 4) + g / 2
        self.assertLess(np.abs(ts["s_max"] - hi).max(), 1e-9)
        self.assertLess(np.abs(ts["s_min"] - 1 / hi).max(), 1e-9)
        self.assertLess(np.abs(ts["area_ratio"] - 1).max(), 1e-9)

    def test_single_stretched_strip_is_localised(self):
        p = self.v.copy()
        p[p[:, 0] > 0.45, 0] += 0.2                      # one column of quads goes 0.1 -> 0.3
        s, _ = mo.edge_stretch(self.v, p, self.e)
        self.assertAlmostEqual(float(s.max()), 3.0, places=9)
        ts = mo.triangle_strain(self.v, p, self.t)
        self.assertEqual(int((ts["s_max"] > 1.6).sum()), 16)     # 8 quads x 2 triangles

    def test_degenerate_rest_edges_are_excluded_not_clamped(self):
        v = np.vstack([self.v, self.v[0] + [1e-8, 0, 0]])
        e = np.vstack([self.e, [0, len(v) - 1]])
        p = v.copy()
        p[-1] += [0.05, 0, 0]
        s, ok = mo.edge_stretch(v, p, e)
        self.assertFalse(ok[-1])
        self.assertEqual(s[-1], 1.0)

    def test_mismatched_arrays_are_refused(self):
        with self.assertRaises(ValueError):
            mo.edge_stretch(self.v, self.v[:-1], self.e)

    def test_reordered_vertices_do_not_pass_as_a_pose(self):
        """Same shape, wrong vertex order: the correspondence check must say so."""
        rng = np.random.default_rng(1)
        perm = rng.permutation(len(self.v))
        ok, info = mo.correspondence_check(self.v, self.v[perm], self.e)
        self.assertFalse(ok, info)
        ok, info = mo.correspondence_check(self.v, self.v @ axis_angle((0, 1, 0), 40).T, self.e)
        self.assertTrue(ok, info)


class Normals(unittest.TestCase):
    def test_sphere_normals_are_radial(self):
        v, t = sphere()
        n = mo.vertex_normals(v, t)
        self.assertGreater(float(np.einsum("ij,ij->i", n, v).min()), 0.999)

    def test_corner_angle_weighting_is_tessellation_independent(self):
        # a cube corner with one face split into many slivers must keep the (1,1,1) normal
        v = [[0, 0, 0], [-1, 0, 0], [0, -1, 0], [0, 0, -1]]
        k = 9
        for i in range(1, k):
            a = math.pi / 2 * i / k
            v.append([-math.cos(a), -math.sin(a), 0])
        fan = [1] + list(range(4, 4 + k - 1)) + [2]
        t = [[0, fan[i], fan[i + 1]] for i in range(len(fan) - 1)]     # z = 0 face, normal +z
        t += [[0, 2, 3], [0, 3, 1]]
        n = mo.vertex_normals(np.array(v, float), np.array(t))[0]
        self.assertLess(np.abs(np.abs(n) - 1 / math.sqrt(3)).max(), 1e-9)

    def test_nonrigid_normal_change_ignores_rotation(self):
        v, t = sphere()
        R = axis_angle((0, 0, 1), 60)
        d = mo.nonrigid_normal_change(v, v @ R.T, t, np.tile(R, (len(v), 1, 1)))
        self.assertLess(float(d.max()), 1e-6)

    def test_dihedral_sign(self):
        t = np.array([[0, 1, 2], [1, 0, 3]])
        for z, sign in ((-0.5, 1), (0.5, -1)):
            v = np.array([[0, 0, 0], [0, 1, 0], [-1, 0.5, z], [1, 0.5, z]], float)
            # normals up: make winding consistent
            if mo.face_normals(v, t)[0][2] < 0:
                t = t[:, ::-1]
            a = mo.EdgeFaces(t).signed_dihedral(v, t)
            self.assertEqual(len(a), 1)
            self.assertAlmostEqual(abs(float(a[0])), 2 * math.degrees(math.atan(0.5)), places=6)
            self.assertEqual(np.sign(a[0]), sign)


class Volume(unittest.TestCase):
    def test_sphere_volume_and_patch_ratio(self):
        v, t = sphere(0.1, 64, 32)
        self.assertAlmostEqual(mo.signed_volume(v, t) / (4 / 3 * math.pi * 1e-3), 1.0, places=2)
        half = t[(v[t][:, :, 2] >= -1e-12).all(axis=1)]
        vol = mo.capped_region_volume(v, half)
        self.assertAlmostEqual(vol / (2 / 3 * math.pi * 1e-3), 1.0, places=2)
        # squash by 20 % along z: the ratio must read 0.8 wherever the patch sits in space
        p = v * [1, 1, 0.8] + [4, 5, 6]
        self.assertAlmostEqual(mo.capped_region_volume(p, half) / vol, 0.8, places=6)


class Intersections(unittest.TestCase):
    def test_two_crossing_triangles(self):
        v = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0.2, 0.2, -0.5], [0.3, 0.2, 0.5], [0.2, 0.3, 0.5]], float)
        t = np.array([[0, 1, 2], [3, 4, 5]])
        pairs, pts = mo.intersecting_triangles(v, t)
        self.assertEqual(len(pairs), 1)
        self.assertLess(abs(pts[0][2]), 1e-9)
        v[3:, 2] += 2
        self.assertEqual(len(mo.intersecting_triangles(v, t)[0]), 0)

    def test_neighbours_do_not_count(self):
        v, t = grid()
        self.assertEqual(len(mo.intersecting_triangles(v, t)[0]), 0)

    def test_sheet_folded_through_itself(self):
        v, t = grid(20, 6, 0.05)
        p = v.copy()
        th = np.clip((v[:, 0] - 0.2) / 0.3, 0, 1) * math.radians(250)
        x0 = np.minimum(v[:, 0], 0.2)
        rest = np.clip(v[:, 0] - 0.5, 0, None)
        r = 0.3 / math.radians(250)
        p[:, 0] = x0 + r * np.sin(th) + rest * np.cos(th)
        p[:, 2] = r * (1 - np.cos(th)) + rest * np.sin(th)
        n = len(mo.intersecting_triangles(p, t)[0])
        self.assertGreater(n, 5)
        # brute force agrees with the grid broad phase
        self.assertEqual(n, _brute(p, t))

    def test_between_two_meshes(self):
        v, t = sphere(0.1)
        a, pts = mo.cross_intersections(v, t, v + [0.15, 0, 0], t)
        self.assertGreater(len(a), 10)
        self.assertLess(np.abs(pts[:, 0] - 0.075).max(), 0.01)
        self.assertEqual(len(mo.cross_intersections(v, t, v + [0.25, 0, 0], t)[0]), 0)


def _brute(p, t):
    """Every pair of triangles that shares no vertex, tested directly (no broad phase)."""
    i, j = np.triu_indices(len(t), 1)
    A, B = t[i], t[j]
    keep = ~(A[:, :, None] == B[:, None, :]).any(axis=(1, 2))
    A, B = A[keep], B[keep]
    hit = np.zeros(len(A), bool)
    for X, Y in ((A, B), (B, A)):
        for k in range(3):
            hit |= mo._seg_tri(p[X[:, k]], p[X[:, (k + 1) % 3]], p[Y[:, 0]], p[Y[:, 1]], p[Y[:, 2]])[0]
    return int(hit.sum())


class Distance(unittest.TestCase):
    def test_signed_distance_to_sphere(self):
        v, t = sphere(0.1, 64, 32)
        sd = mo.SurfaceDistance(v, t)
        rng = np.random.default_rng(0)
        d = rng.normal(size=(200, 3))
        d /= np.linalg.norm(d, axis=1)[:, None]
        r = rng.uniform(0.05, 0.2, 200)
        s, *_ = sd.query(d * r[:, None])
        self.assertLess(np.abs(s - (r - 0.1)).max(), 0.0006)

    def test_a_long_triangle_is_found_although_its_corners_are_far_away(self):
        """A coarse floor under a fine ball: the nearest corner points belong to the ball, the nearest surface is the floor."""
        v, t = sphere(0.02, 24, 12)
        floor = np.array([[-1, -1, -.03], [1, -1, -.03], [1, 1, -.03], [-1, 1, -.03], [0, 3, -.03]], float)
        P = np.vstack([v, floor])
        T = np.vstack([t, np.array([[0, 1, 2], [0, 2, 3], [3, 2, 4]]) + len(v)])
        rng = np.random.default_rng(2)
        X = np.vstack([rng.uniform([-.05, -.05, -.05], [.05, .05, .05], (300, 3)), rng.uniform([-.9, -.9, -.04], [.9, .9, .3], (300, 3))])
        d, q, n, tri = mo.SurfaceDistance(P, T).query(X)
        best = np.full(len(X), np.inf)
        for a, b, c in P[T]:
            best = np.minimum(best, np.linalg.norm(mo.closest_on_triangles(X, *(np.repeat(k[None], len(X), 0) for k in (a, b, c))) - X, axis=1))
        self.assertLess(np.abs(np.abs(d) - best).max(), 1e-12)
        self.assertLess(np.abs(np.linalg.norm(q - X, axis=1) - best).max(), 1e-12)
        near = mo.SurfaceDistance(P, T).query(X, max_dist=0.02)
        self.assertTrue(((near[3] >= 0) == (best <= 0.02)).all())
        self.assertTrue(np.isinf(near[0][best > 0.02]).all())

    def test_voxel_inside_volume(self):
        v, t = sphere(0.1, 64, 32)
        h = 0.005
        m = mo.voxel_inside(v, t, [-0.12, -0.12, -0.12], h, (49, 49, 49))
        self.assertAlmostEqual(m.sum() * h ** 3 / (4 / 3 * math.pi * 1e-3), 1.0, places=1)
        self.assertTrue(m[24, 24, 24])
        self.assertFalse(m[0, 0, 0])

    def test_curvature_of_sphere(self):
        v, t = sphere(0.1, 64, 32)
        h = mo.mean_curvature_normal(v, t)
        mid = np.abs(v[:, 2]) < 0.06
        self.assertLess(np.abs(h[mid] - 10).max(), 0.6)


if __name__ == "__main__":
    unittest.main()


def test_marked_patches_are_told_apart():
    E = np.array([(i, i + 1) for i in range(99)])
    m = np.ones(100, bool)
    m[[30, 31, 70]] = False
    lab = mo.pieces(m, E)
    assert (lab[:30] == 0).all() and (lab[32:70] == 32).all() and (lab[71:] == 71).all() and (lab[[30, 31, 70]] == -1).all()
    assert (mo.pieces(np.zeros(100, bool), E) == -1).all()


@pytest.mark.parametrize("search", ["as installed", "without scipy"])
def test_gap_between_two_pieces_of_surface(search, monkeypatch):
    if search == "without scipy":
        monkeypatch.setattr(mo, "nearest_index", mo._BruteKNN)
    # two flat patches 7 mm apart whose corners never face each other: only the inside of the triangles is that near
    a = np.array([[-0.05, -0.03, 0], [0.05, -0.03, 0], [0, 0.06, 0]])
    b = np.array([[0, -0.004, 0.007], [0.002, 0.004, 0.02], [-0.002, 0.004, 0.02]])
    X, ta, tb = np.vstack([a, b]), np.array([[0, 1, 2]]), np.array([[3, 4, 5]])
    ia, ib = np.arange(3), np.arange(3, 6)
    corners = np.linalg.norm(a[:, None] - b[None], axis=2).min()
    assert corners > 0.03 and mo.gap(X, ia, ta, ib, tb) == pytest.approx(0.007) == mo.gap(X, ib, tb, ia, ta)
    # against brute force on two random bodies
    rng = np.random.default_rng(3)
    P, T = rng.normal(size=(60, 3)) * 0.02, rng.integers(0, 60, (90, 3))
    T = T[(T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])]
    Q = P + [0.11, 0.01, 0]
    Y, i, j = np.vstack([P, Q]), np.arange(60), np.arange(60, 120)
    slow = min(np.linalg.norm(mo.closest_on_triangles(np.repeat(p[None], len(t), 0), *(Y[t[:, k]] for k in range(3))) - p, axis=1).min()
               for pts, t in ((P, T + 60), (Q, T)) for p in pts)
    assert mo.gap(Y, i, T, j, T + 60) == pytest.approx(slow, rel=1e-9)
    assert mo.gap(X, ia, ta, ib[:0], tb[:0]) == float("inf")


def test_the_search_without_scipy_answers_in_the_same_form():
    rng = np.random.default_rng(3)
    P, X = rng.normal(size=(40, 3)), np.vstack([rng.normal(size=(25, 3)), np.zeros((1, 3))])
    P[7] = 0                                                                         # one place lies exactly on a point
    away = np.linalg.norm(X[:, None] - P[None], axis=2)
    d, i = mo._BruteKNN(P).query(X)
    assert d.shape == i.shape == (26,) and np.array_equal(i, away.argmin(1)) and np.array_equal(d, away.min(1)) and d[25] == 0 and i[25] == 7
    d, i = mo._BruteKNN(P).query(X, k=60, distance_upper_bound=0.9)
    assert d.shape == i.shape == (26, 60) and np.array_equal(np.isfinite(d).sum(1), (away < 0.9).sum(1)) and (i[~np.isfinite(d)] == 40).all()


def test_the_search_without_scipy_gives_the_answers_of_scipy():
    cKDTree = pytest.importorskip("scipy.spatial").cKDTree
    rng = np.random.default_rng(4)
    P, X = rng.normal(size=(300, 3)), rng.normal(size=(120, 3))
    for k, reach in ((1, np.inf), (1, 0.25), (8, np.inf), (8, 0.25), (400, np.inf)):
        for got, true in zip(mo._BruteKNN(P).query(X, k=k, distance_upper_bound=reach), cKDTree(P).query(X, k=k, distance_upper_bound=reach)):
            assert got.shape == true.shape
            np.testing.assert_allclose(got, true, rtol=1e-12)
    for got, true in zip(mo._BruteKNN(P).query(X[0], k=2), cKDTree(P).query(X[0], k=2)):
        np.testing.assert_allclose(got, true, rtol=1e-12)
