"""Faceted look: is it in the file, in the picture, or in the shape? Flat and smooth copies of the same ball and arm.

The spec asks for the cause of the faceted look to be found and fixed in the surface directions, never by smoothing the shape. These tests make
sure that the comparison tool tells the two apart and that the exporter writes smooth directions even when the source model is stored as flat.
"""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

import synthetic as syn

pytest.importorskip("scipy")
pytest.importorskip("PIL")
from hgpt_engine import meshops as mo                          # noqa: E402
from hgpt_engine.export import export_case                    # noqa: E402
from hgpt_engine.gltf import Glb                              # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("compare_shading", ROOT / "tools" / "compare_shading.py")
cs = sys.modules["compare_shading"] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)


def ball(rings=14, seg=20):
    P, T = syn.tube(rings=rings, seg=seg, radius=0.05, length=0.1)
    return P, T


def file_with(path, P, N, T):
    g = Glb()
    n = g.rigid_mesh("ball", P.astype(np.float32), N.astype(np.float32), T, g.material("m"))
    g.j["scenes"][0]["nodes"].append(g.node(name="ball", mesh=n) if not isinstance(n, dict) else g.node(**n))
    g.write(path)
    return cs.seams(path, 0.0)["ball"]


def test_flat_directions_in_a_file_are_found_and_split_points_alone_are_not_blamed(tmp_path):
    P, T = ball()
    N = mo.vertex_normals(P, T)
    F = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
    F /= np.linalg.norm(F, axis=1, keepdims=True)
    apart = np.arange(3 * len(T)).reshape(-1, 3)
    smooth = file_with(tmp_path / "smooth.glb", P, N, T)
    split = file_with(tmp_path / "split.glb", P[T.ravel()], N[T.ravel()], apart)          # every corner stored on its own, same directions: still smooth
    flat = file_with(tmp_path / "flat.glb", P[T.ravel()], np.repeat(F, 3, 0), apart)
    assert smooth["edges_with_a_jump_over_1_deg_%"] == split["edges_with_a_jump_over_1_deg_%"] == 0
    assert split["vertices"] == 3 * len(T) and split["points_of_the_surface"] == smooth["points_of_the_surface"] == len(P)
    side = {}
    for i, (a, b, c) in enumerate(T):
        for e in ((a, b), (b, c), (c, a)):
            side.setdefault(tuple(sorted(e)), []).append(i)
    bend = np.array([np.degrees(np.arccos(np.clip(F[i] @ F[j], -1, 1))) for i, j in side.values()])      # how far neighbouring triangles really lean
    assert flat["edges_with_a_jump_over_1_deg_%"] == pytest.approx(100 * (bend > 1).mean(), abs=0.02) and (bend > 1).mean() > 0.3
    assert flat["jump_p95_deg"] == pytest.approx(np.percentile(bend, 95), abs=0.02)


def test_the_exporter_writes_smooth_directions_although_the_source_is_stored_flat(tmp_path):
    case = syn.played_case(tmp_path / "pkg")
    assert not case.stage.body.poly_smooth.any()                                        # the source says: flat
    export_case(case, tmp_path / "a.glb")
    for name, r in cs.seams(tmp_path / "a.glb", 0.2).items():
        if "umbbell" not in name:
            assert r["edges_with_a_jump_over_1_deg_%"] == 0, name


def test_facets_are_seen_as_jumps_in_brightness():
    y, x = np.mgrid[-1:1:200j, -1:1:200j]
    inside = x ** 2 + y ** 2 < 0.8
    z = np.sqrt(np.maximum(1 - x ** 2 - y ** 2, 0))
    n = np.stack([x, -y, z], -1)
    q = np.round(n * 8) / 8                                                              # the same ball with one direction per facet
    q = q / np.maximum(np.linalg.norm(q, axis=-1, keepdims=True), 1e-9)
    v = np.broadcast_to([0.0, 0.0, 1.0], n.shape)
    look = lambda a: 255 * cs.viewer_light(a, v, np.array([.72, .53, .42]), .62, np.array([1.0, 0, 0]), np.array([0, 0, -1.0]))
    assert cs.jumps(look(q), inside) > 3 * cs.jumps(look(n), inside)


def test_blender_tells_flat_from_smooth_on_the_same_shape(tmp_path):
    pytest.importorskip("bpy")
    P, T = ball()
    cam = {"right": [1, 0, 0], "up": [0, 1, 0], "into": [0, 0, -1], "eye": [0, 0, 0.5], "fovy": 0.4, "width": 60, "height": 60, "background": [.1, .1, .1]}

    def build(smooth):
        def f(bpy):
            m = bpy.data.meshes.new("ball")
            m.from_pydata(P.tolist(), [], T.tolist())
            m.polygons.foreach_set("use_smooth", np.full(len(T), smooth))
            o = bpy.data.objects.new("ball", m)
            bpy.context.scene.collection.objects.link(o)
            return [(o, 0)]
        return f
    parts = [{"name": "ball", "colour": [.72, .53, .42], "rough": .62}]
    a, b = (cs.picture(*cs.blender_normals(build(s), cam, tmp_path), cam, parts) for s in (False, True))
    inside = cs.eroded(np.minimum(a[1], b[1]) > .999, 2)
    assert inside.sum() > 200
    assert cs.jumps(a[0], inside) > 1.5 * cs.jumps(b[0], inside)
