"""Sparse corresponding surface points in posed space, expressed in metres."""
import numpy as np


def guide_shift(vertices, weights, indices, targets, width, cap=.012):
    """Interpolate paired displacements. Preserve zero weights and bound movement."""
    p, w = np.asarray(vertices, float), np.asarray(weights, float)
    ids, q = np.asarray(indices), np.asarray(targets, float)
    if (p.ndim != 2 or p.shape[1] != 3 or not np.isfinite(p).all()
            or w.shape != (len(p),) or not np.isfinite(w).all()
            or np.any((w < 0) | (w > 1)) or not 0 < width < np.inf
            or not 0 < cap < np.inf):
        raise ValueError('Invalid surface, weights or distance bounds')
    if (ids.ndim != 1 or ids.dtype.kind not in 'iu' or not len(ids)
            or ids.min() < 0 or ids.max() >= len(p)
            or len(np.unique(ids)) != len(ids) or np.any(w[ids] == 0)
            or q.shape != (len(ids), 3) or not np.isfinite(q).all()):
        raise ValueError('Expected distinct editable indices and matching 3D points')
    anchors = p[ids]
    shift = q - anchors
    if np.any(np.linalg.norm(shift, axis=1) > .025):
        raise ValueError('Surface guide outside 25 mm search distance')

    def kernel(points):
        dist2 = np.zeros((len(points), len(ids)))
        for axis in range(3):
            dist2 += (points[:, axis, None] - anchors[:, axis])**2
        return np.exp(-dist2 / (2*width**2))

    # Regularisation reduces sensitivity to nearby inconsistent landmarks.
    coefficients = np.linalg.solve(kernel(anchors) + .01*np.eye(len(ids)), shift)
    out = np.zeros_like(p)
    active = np.flatnonzero(w)
    for start in range(0, len(active), 1024):
        block = active[start:start+1024]
        field = kernel(p[block]) @ coefficients
        length = np.linalg.norm(field, axis=1)
        out[block] = field * (w[block]*cap/np.maximum(length, cap))[:, None]
    return out


def combine(guide, residual, unit, weights, cap=.012):
    """Add the remaining normal correction without exceeding the edit budget."""
    delta = guide + residual[:, None]*unit
    maximum = cap*np.asarray(weights)
    length = np.linalg.norm(delta, axis=1)
    return delta * (maximum/np.maximum(1e-15, np.maximum(maximum, length)))[:, None]


def sample_guides(rest, zones, count):
    """Choose spaced vertex IDs once per disjoint zone on the welded rest body."""
    p, z = np.asarray(rest, float), np.asarray(zones)
    if (p.ndim != 2 or p.shape[1] != 3 or not np.isfinite(p).all()
            or z.ndim != 2 or not len(z) or z.shape[1] != len(p)
            or z.dtype.kind != 'b' or np.any(z.sum(0) > 1)
            or not isinstance(count, (int, np.integer)) or count < 1
            or np.any(z.sum(1) < count)):
        raise ValueError('Expected disjoint boolean zones with enough vertices')
    ids = []
    for zone in z:
        pool = np.flatnonzero(zone)
        distance = np.full(len(pool), np.inf)
        for _ in range(count):
            k = int(np.argmax(distance))
            if distance[k] <= 1e-10:
                raise ValueError('Insufficient distinct positions for guides')
            idx = pool[k]
            ids.append(idx)
            distance = np.minimum(distance, np.linalg.norm(p[pool]-p[idx], axis=1))
    return np.array(ids)


def matched_guides(rest, faces, zones, count, aligned, reference_faces):
    """Only for previously fitted surfaces with verified vertex correspondence."""
    ids = sample_guides(rest, zones, count)
    if not np.array_equal(faces, reference_faces):
        raise ValueError('Reference connectivity or vertex order changed')
    points = np.asarray(aligned)
    if (points.ndim != 3 or points.shape[1:] != np.shape(rest)
            or not np.isfinite(points).all()):
        raise ValueError('Expected aligned key surfaces on the same vertex layout')
    return ids, points[:, ids]
