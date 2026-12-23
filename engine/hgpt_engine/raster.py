"""Small software renderer (numpy only) for review stills, heatmaps and videos.

It exists so that evidence images do not depend on a GPU, a browser or Blender and are
bit-for-bit repeatable: the same camera, light and exposure for every version compared.
Shading uses the normals it is given and never touches geometry. ``flat=True`` shades with
face normals on purpose (used to show what a missing-normals export looks like).
"""
from __future__ import annotations

import math
import struct
import zlib
from dataclasses import dataclass

import numpy as np

from .meshops import face_normals, vertex_normals


@dataclass
class Camera:
    """Perspective camera in armature space (+Z up). ``azimuth`` 0 looks at the front of a -Y facing model."""
    target: tuple
    distance: float
    azimuth: float = 0.0          # deg; + turns the camera to the model's left (viewer's right)
    elevation: float = 0.0
    fov: float = 26.0             # vertical field of view, deg

    def matrices(self):
        az, el = math.radians(self.azimuth), math.radians(self.elevation)
        d = np.array([math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)])
        eye = np.asarray(self.target, float) + d * self.distance
        f = -d
        r = np.cross(f, [0, 0, 1.0])
        r /= np.linalg.norm(r)
        u = np.cross(r, f)
        return eye, np.vstack([r, u, f])


def fit_camera(point_sets, azimuth=0.0, elevation=0.0, fov=26.0, aspect=0.75, margin=1.06):
    """Camera that keeps EVERY given point set in frame (pass all frames of an animation)."""
    P = np.concatenate([np.asarray(p, float).reshape(-1, 3) for p in point_sets])
    lo, hi = P.min(axis=0), P.max(axis=0)
    c = (lo + hi) / 2
    cam = Camera(tuple(c), 1.0, azimuth, elevation, fov)
    _, R = cam.matrices()
    q = (P - c) @ R.T
    t = math.tan(math.radians(fov / 2))
    # move the target so the projection is centred, then find the distance that contains all points
    for _ in range(3):
        dist = np.max(np.maximum(np.abs(q[:, 0]) / (t * aspect), np.abs(q[:, 1]) / t) - q[:, 2]) * margin
        z = q[:, 2] + dist
        cx = (np.max(q[:, 0] / z) + np.min(q[:, 0] / z)) / 2 * dist
        cy = (np.max(q[:, 1] / z) + np.min(q[:, 1] / z)) / 2 * dist
        c = c + R[0] * cx + R[1] * cy
        q = (P - c) @ R.T
    dist = np.max(np.maximum(np.abs(q[:, 0]) / (t * aspect), np.abs(q[:, 1]) / t) - q[:, 2]) * margin
    return Camera(tuple(c), float(dist), azimuth, elevation, fov)


LIGHTS = (((-0.45, -0.80, 0.60), 0.72), ((0.75, -0.25, 0.25), 0.26), ((0.1, 0.9, 0.5), 0.34))
CLAY = (0.80, 0.70, 0.62)
METAL = (0.32, 0.33, 0.35)


def shade(normals, colour, light_scale=1.0):
    n = normals / np.maximum(np.linalg.norm(normals, axis=1), 1e-30)[:, None]
    L = np.full(len(n), 0.20)
    for d, s in LIGHTS:
        d = np.asarray(d) / np.linalg.norm(d)
        L += s * np.clip(n @ d, 0, None)
    return np.clip(np.asarray(colour) * (L * light_scale)[:, None], 0, 1)


def render(objects, cam: Camera, size=(900, 1200), ss=2, background=(0.955, 0.955, 0.95), lines=(), points=()):
    """objects: dicts with ``P``, ``tris`` and optional ``N`` (vertex normals), ``colour`` (3,) or (n,3), ``flat``.

    ``lines``: (points (k,3), rgb, width px) drawn on top; ``points``: (xyz (k,3), rgb, radius px).
    """
    W, H = size[0] * ss, size[1] * ss
    eye, R = cam.matrices()
    t = math.tan(math.radians(cam.fov / 2))
    fpx = (H / 2) / t
    zbuf = np.full(W * H, np.inf)
    img = np.empty((W * H, 3))
    img[:] = background

    def project(P):
        q = (np.asarray(P, float) - eye) @ R.T
        z = np.maximum(q[:, 2], 1e-6)
        return np.column_stack([W / 2 + fpx * q[:, 0] / z, H / 2 - fpx * q[:, 1] / z, q[:, 2]])

    for ob in objects:
        P, T = np.asarray(ob["P"], float), np.asarray(ob["tris"])
        q = project(P)
        a, b, c = q[T[:, 0]], q[T[:, 1]], q[T[:, 2]]
        area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
        front = (area < -1e-9) & (a[:, 2] > 0.01) & (b[:, 2] > 0.01) & (c[:, 2] > 0.01)
        idx = np.where(front)[0]
        if not len(idx):
            continue
        a, b, c, area = a[idx], b[idx], c[idx], area[idx]
        lo = np.ceil(np.minimum(np.minimum(a[:, :2], b[:, :2]), c[:, :2]) - 0.5).astype(int)
        hi = np.floor(np.maximum(np.maximum(a[:, :2], b[:, :2]), c[:, :2]) - 0.5).astype(int)
        lo = np.maximum(lo, 0)
        hi = np.minimum(hi, [W - 1, H - 1])
        sp = np.maximum(hi - lo + 1, 0)
        cnt = sp.prod(axis=1)
        r = np.repeat(np.arange(len(idx)), cnt)
        if not len(r):
            continue
        k = np.arange(len(r)) - np.repeat(np.concatenate([[0], np.cumsum(cnt)[:-1]]), cnt)
        px = lo[r, 0] + k % sp[r, 0]
        py = lo[r, 1] + k // sp[r, 0]
        x, y = px + 0.5, py + 0.5
        w1 = ((x - a[r, 0]) * (c[r, 1] - a[r, 1]) - (c[r, 0] - a[r, 0]) * (y - a[r, 1])) / area[r]
        w2 = ((b[r, 0] - a[r, 0]) * (y - a[r, 1]) - (x - a[r, 0]) * (b[r, 1] - a[r, 1])) / area[r]
        inside = (w1 >= 0) & (w2 >= 0) & (w1 + w2 <= 1)
        r, px, py, w1, w2 = r[inside], px[inside], py[inside], w1[inside], w2[inside]
        w0 = 1 - w1 - w2
        iz = w0 / a[r, 2] + w1 / b[r, 2] + w2 / c[r, 2]
        z = 1 / iz
        pix = py * W + px
        np.minimum.at(zbuf, pix, z)
        win = z <= zbuf[pix] * (1 + 1e-12)
        r, pix, w0, w1, w2, z = r[win], pix[win], w0[win], w1[win], w2[win], z[win]
        TT = T[idx[r]]
        # perspective-correct weights
        W3 = np.column_stack([w0 / a[r, 2], w1 / b[r, 2], w2 / c[r, 2]]) * z[:, None]
        if ob.get("flat"):
            n = face_normals(P, T[idx])[r]
        else:
            N = ob.get("N")
            if N is None:
                N = vertex_normals(P, T)
            n = np.einsum("ik,ikj->ij", W3, N[TT])
        col = np.asarray(ob.get("colour", CLAY), float)
        if col.ndim == 2:
            col = np.einsum("ik,ikj->ij", W3, col[TT]) if len(col) == len(P) else col[idx[r]]
        img[pix] = shade(n, col, ob.get("light", 1.0)) if ob.get("lit", True) else np.broadcast_to(col, (len(pix), 3))
    im = img.reshape(H, W, 3)
    for pts, rgb, width in lines:
        q = project(np.asarray(pts, float).reshape(-1, 3))
        for p0, p1 in zip(q[:-1], q[1:]):
            _line(im, p0, p1, rgb, width * ss)
    for pts, rgb, rad in points:
        for p in project(np.asarray(pts, float).reshape(-1, 3)):
            _disc(im, p, rgb, rad * ss)
    if ss > 1:
        im = im.reshape(size[1], ss, size[0], ss, 3).mean(axis=(1, 3))
    return (np.clip(im, 0, 1) ** (1 / 1.15) * 255 + 0.5).astype(np.uint8)


def _disc(im, p, rgb, rad):
    H, W = im.shape[:2]
    x0, x1 = int(max(p[0] - rad, 0)), int(min(p[0] + rad + 1, W))
    y0, y1 = int(max(p[1] - rad, 0)), int(min(p[1] + rad + 1, H))
    if x1 <= x0 or y1 <= y0:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1]
    m = (xx + 0.5 - p[0]) ** 2 + (yy + 0.5 - p[1]) ** 2 <= rad * rad
    im[y0:y1, x0:x1][m] = rgb


def _line(im, p0, p1, rgb, width):
    H, W = im.shape[:2]
    d = np.array([p1[0] - p0[0], p1[1] - p0[1]])
    L = float(np.hypot(*d))
    if L < 1e-6 or not np.isfinite(L):
        return
    h = width / 2
    x0, x1 = int(max(min(p0[0], p1[0]) - h, 0)), int(min(max(p0[0], p1[0]) + h + 1, W))
    y0, y1 = int(max(min(p0[1], p1[1]) - h, 0)), int(min(max(p0[1], p1[1]) + h + 1, H))
    if x1 <= x0 or y1 <= y0:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1]
    vx, vy = xx + 0.5 - p0[0], yy + 0.5 - p0[1]
    t = np.clip((vx * d[0] + vy * d[1]) / (L * L), 0, 1)
    m = (vx - t * d[0]) ** 2 + (vy - t * d[1]) ** 2 <= h * h
    im[y0:y1, x0:x1][m] = rgb


def write_png(path, img):
    h, w = img.shape[:2]
    raw = np.concatenate([np.zeros((h, 1), np.uint8), img.reshape(h, -1)], axis=1).tobytes()

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def hstack(images, gap=6, value=255):
    h = max(i.shape[0] for i in images)
    out = []
    for i, im in enumerate(images):
        if im.shape[0] < h:
            im = np.vstack([im, np.full((h - im.shape[0], im.shape[1], 3), value, np.uint8)])
        out.append(im)
        if i < len(images) - 1:
            out.append(np.full((h, gap, 3), value, np.uint8))
    return np.hstack(out)


def vstack(images, gap=6, value=255):
    w = max(i.shape[1] for i in images)
    out = []
    for i, im in enumerate(images):
        if im.shape[1] < w:
            im = np.hstack([im, np.full((im.shape[0], w - im.shape[1], 3), value, np.uint8)])
        out.append(im)
        if i < len(images) - 1:
            out.append(np.full((gap, w, 3), value, np.uint8))
    return np.vstack(out)
