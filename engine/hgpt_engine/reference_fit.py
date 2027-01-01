"""Draft pose fitting in metres. Surface and contact queries use Blender."""
import numpy as np


def mesh(vertices, triangles):
    p = np.asarray(vertices, dtype=float)
    f = np.asarray(triangles)
    if (p.ndim != 2 or p.shape[1] != 3 or not np.isfinite(p).all()
            or f.ndim != 2 or f.shape[1] != 3 or not len(f)
            or f.dtype.kind not in 'iu' or f.min() < 0 or f.max() >= len(p)):
        raise ValueError("Invalid triangular mesh")
    return p, f


def register(points, landmarks, rig):
    """Proper similarity transform from paired, non-collinear landmarks."""
    a, b = (np.asarray(x, float) for x in (landmarks, rig))
    if (a.shape != b.shape or a.ndim != 2 or a.shape[1] != 3
            or not np.isfinite([a, b]).all()):
        raise ValueError("Expected paired 3D landmarks")
    x, y = a - a.mean(0), b - b.mean(0)
    u, s, vt = np.linalg.svd(x.T @ y)
    if s[1] <= max(1e-14, s[0]*1e-6):
        raise ValueError("Ambiguous registration")
    sign = np.array([1, 1, np.sign(np.linalg.det(u @ vt))])
    rotation = (u * sign) @ vt
    scale = (s @ sign) / np.sum(x*x)
    residual = np.linalg.norm(scale*x @ rotation - y, axis=1)
    return (points - a.mean(0)) @ rotation * scale + b.mean(0), residual


def area_vectors(p, f):
    return np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])


def normals(p, f):
    area = area_vectors(p, f)
    n = np.zeros_like(p, dtype=float)
    for col in f.T:
        np.add.at(n, col, area)
    return n / np.maximum(1e-15, np.linalg.norm(n, axis=1, keepdims=True))


def fit(vertices, faces, reference, ref_faces, weights, *, radius=.025, cap=.012):
    """Bounded normal displacement for one aligned, region-specific reference."""
    from mathutils.bvhtree import BVHTree
    p, f = mesh(vertices, faces)
    q, g = mesh(reference, ref_faces)
    w = np.asarray(weights, float)
    if (w.shape != (len(p),) or not np.isfinite(w).all() or w.min() < 0
            or w.max() > 1 or not 0 < cap <= radius or not np.isfinite(radius)):
        raise ValueError("Invalid influence or search bounds")
    tree = BVHTree.FromPolygons(q.tolist(), g.tolist(), all_triangles=True)
    n = normals(p, f)
    raw = np.zeros(len(p))
    accepted = np.zeros(len(p), bool)
    for i in np.flatnonzero(w):
        hit, direction, _, distance = tree.find_nearest(p[i], radius)
        if hit is None or direction is None or np.dot(n[i], direction) < .65:
            continue
        raw[i] = np.clip((np.asarray(hit)-p[i]) @ n[i], -cap, cap)
        accepted[i] = True
    if not accepted.any():
        raise ValueError("No compatible surface in the editable region")
    # Smooth the scalar correction only. Rejected samples never contribute.
    a, b = f.ravel(), np.roll(f, -1, axis=1).ravel()
    src, dst = np.r_[a,b], np.r_[b,a]
    use = accepted[src] & accepted[dst]
    src, dst = src[use], dst[use]
    degree = np.bincount(dst, minlength=len(p))
    values = raw.copy()
    for _ in range(4):
        total = np.bincount(dst, weights=values[src], minlength=len(p))
        values = (raw + .5*total) / (1 + .5*degree)
    return w*values, accepted


def apply(vertices, faces, progress, knots, offsets):
    """Apply scalar normal offsets or three-component posed-space fields."""
    p, f = mesh(vertices, faces)
    t, d = np.asarray(knots, float), np.asarray(offsets, float)
    if (t.ndim != 1 or len(t) < 2 or not np.isfinite(t).all()
            or np.any(np.diff(t) <= 0) or not t[0] <= progress <= t[-1]
            or d.shape not in ((len(t), len(p)), (len(t), len(p), 3)) or not np.isfinite(d).all()):
        raise ValueError("Incompatible pose keys")
    i = min(len(t)-2, np.searchsorted(t, progress, side='right')-1)
    u = (progress-t[i])/(t[i+1]-t[i])
    blend = u*u*(3-2*u)
    shift = d[i]*(1-blend) + d[i+1]*blend
    if shift.ndim == 2:
        return p + shift
    moved = shift != 0
    out = p.copy()
    out[moved] += normals(p, f)[moved]*shift[moved,None]
    return out


def flipped(before, after, faces):
    """Local orientation guard. Independent collision checks are still needed."""
    a, b = area_vectors(before, faces), area_vectors(after, faces)
    return np.flatnonzero((np.sum(a*a, axis=1)>1e-24) & (np.sum(a*b, axis=1)<=0))


def limit_motion(poses, faces, progress, knots, offsets, *, check_contacts=False):
    """Find one shared per-vertex gain, so the correction cannot flicker by frame."""
    d = np.asarray(offsets, float)
    if len(poses) != len(progress) or not len(poses):
        raise ValueError("One progress value required per pose")
    gain = np.ones(d.shape[1])
    scans = []
    for pose, t in zip(poses, progress):
        p, f = mesh(pose, faces)
        delta = apply(p, f, t, knots, d) - p
        active = f[np.any(np.any(delta != 0, axis=1)[f], axis=1)]
        scans.append((p, delta, active))
    if check_contacts:
        from mathutils.bvhtree import BVHTree
        triangles = f.tolist()
        editable = np.flatnonzero(np.any(np.any(d != 0, axis=0)[f],axis=tuple(range(1, d.ndim))))
        region = f[editable].tolist()
    if d.ndim == 3:
        # A sharp change of gain across a short edge can itself invert faces.
        # Spread attenuation over a fixed neighbourhood on the original mesh.
        edges = np.concatenate([f[:,[0,1]], f[:,[1,2]], f[:,[2,0]]])
        a, b = edges.T
        moving = np.any(d != 0, axis=(0,2))
        use = moving[a] & moving[b]
        a, b = a[use], b[use]
        costs = np.clip(np.linalg.norm(scans[0][0][a]-scans[0][0][b],axis=1)/.032, .025, 1.)
    for step in range(12):
        affected = np.zeros(len(gain), bool)
        for p, delta, active in scans:
            bad = flipped(p, p + delta*gain[:,None], active)
            affected[active[bad].ravel()] = True
        if not affected.any() and check_contacts and region:
            for p, delta, active in scans:
                points = (p + delta*gain[:,None]).astype(np.float32).tolist()
                full = BVHTree.FromPolygons(points, triangles, all_triangles=True)
                local = BVHTree.FromPolygons(points, region, all_triangles=True)
                for i,j in local.overlap(full):
                    if set(region[i]).isdisjoint(triangles[j]):
                        affected[region[i]] = True
                        affected[triangles[j]] = True
        if not affected.any():
            return d*(gain[:,None] if d.ndim == 3 else gain), gain
        gain[affected] *= .5 if step < 8 else 0
        if d.ndim == 3:
            for _ in range(40):
                prev = gain.copy()
                np.minimum.at(gain, a, prev[b]+costs)
                np.minimum.at(gain, b, prev[a]+costs)
                if np.array_equal(gain, prev):
                    break
    # Fail closed if touching a neighbouring face introduced another fold.
    raise ValueError("Unresolved triangle inversions or self-contacts")
