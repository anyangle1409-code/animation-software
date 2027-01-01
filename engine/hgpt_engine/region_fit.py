"""Blend independently registered reference patches on a single welded mesh."""
import numpy as np
from .reference_fit import fit, register, mesh


def skin_regions(joints, weights, groups):
    """Sum influence per joint group. Row zero receives the remaining weights."""
    ids, w = np.asarray(joints), np.asarray(weights, float)
    if (ids.shape != w.shape or ids.ndim != 2 or ids.dtype.kind not in 'iu'
            or not np.isfinite(w).all() or np.any(w < 0) or np.any(w.sum(1) <= 0)):
        raise ValueError('Invalid skin influences')
    if not len(groups):
        raise ValueError('At least one joint group required')
    seen, rows = set(), []
    w = w / w.sum(1, keepdims=True)
    for group in groups:
        nodes = set(group)
        if not nodes or seen.intersection(nodes):
            raise ValueError('Expected nonempty disjoint joint groups')
        seen.update(nodes)
        rows.append((w * np.isin(ids, list(nodes))).sum(1))
    return np.vstack([np.maximum(0, 1 - np.sum(rows, axis=0)), *rows])


def regional_fit(p, faces, editable, regions, patches, tolerance, *, shared=False):
    """Each patch is (points, triangles, reference landmarks, rig landmarks)."""
    mix, w = np.asarray(regions, float), np.asarray(editable, float)
    if (mix.shape != (len(patches), len(p)) or len(patches) < 2
            or not np.isfinite(mix).all() or np.any(mix < 0)
            or not np.allclose(mix.sum(0), 1, atol=1e-6, rtol=0)
            or w.shape != (len(p),) or not np.isfinite(w).all()
            or np.any((w < 0) | (w > 1))
            or not np.isfinite(tolerance) or tolerance < 0):
        raise ValueError('Invalid region partition, edit mask or tolerance')
    mix = mix / mix.sum(0)
    if shared:
        from mathutils.bvhtree import BVHTree
        p, faces = mesh(p, faces)
        target = BVHTree.FromPolygons(p.tolist(), faces.tolist(), all_triangles=True)
    offsets, coverage, errors = [], [], []
    for i, (points, triangles, anchors, rig) in enumerate(patches):
        q, err = register(points, anchors, rig)
        if err.max() > tolerance:
            raise ValueError(f'Region {i} exceeds registration tolerance')
        influence = w * mix[i]
        if not np.any(influence > 0):
            raise ValueError(f'Region {i} has no editable vertices')
        if shared:
            # Transfer region support from nearby posed triangles after alignment.
            # A face may support several regions at a blended shoulder.
            q, triangles = mesh(q, triangles)
            support = np.any(influence[faces] > 0, axis=1)
            near = np.zeros(len(q), bool)
            for k, point in enumerate(q):
                _, _, face, _ = target.find_nearest(point, .025)
                near[k] = face is not None and support[face]
            triangles = triangles[np.any(near[triangles], axis=1)]
            if not len(triangles):
                raise ValueError(f'Region {i} has no nearby reference faces')
        d, accepted = fit(p, faces, q, triangles, influence)
        offsets.append(d)
        coverage.append(accepted)
        errors.append(err.max())
    # Keep rejected shares at zero. Never amplify a weak neighbour to fill a gap.
    return np.sum(offsets, axis=0), np.array(coverage), np.array(errors)
