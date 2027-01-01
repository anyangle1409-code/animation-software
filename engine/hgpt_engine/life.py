"""Small signs of life on top of an exercise: blinking, breathing, a hint of head movement, the lift of a supported chest, and the swing of tied-back hair.

An exercise is solved first; this layer is added afterwards and never changes it. Each sign of life is a *named shape* of the person (or a small
turn of a head bone) with a *time course of its own*, so the same shapes serve every later exercise and only the time courses are made anew.

What is measured and what is chosen: the amounts of the chest lift are read from reference shapes of the person; blinking and breathing follow the order of
published values where there are any (docs/LIFE.md lists them); everything else is a design choice. None of it is measured human movement.

Nothing in here knows a model: heights, widths and lid lines come from the file of the person (tools/add_life.py).
"""
from __future__ import annotations

import numpy as np

NAMES = ("life_lid_half", "life_lid_closed", "life_chest_lift", "life_breath", "life_hair_side", "life_hair_fore")


# ---------------------------------------------------------------------- time courses (all of them run round: the end meets the beginning)
def follow(target, fps, hz, damping):
    """How something soft and sprung follows ``target`` (one value per frame of a movement that repeats): it starts late and settles."""
    f = np.fft.rfftfreq(len(target), 1 / fps)
    return np.fft.irfft(np.fft.rfft(target) * hz ** 2 / (hz ** 2 - f ** 2 + 2j * damping * hz * f), len(target))


def chest_lift(elevation_deg, fps, full_deg=171.0, power=1.3, hz=2.2, damping=0.6, standing_deg=0.0):
    """Share 0..1 (a little above while it settles) of the full lift for the elevation of the upper arms: raised arms pull the skin of the chest upwards.
    ``standing_deg``: the elevation in the standing model, whose chest hangs as it is modelled: no lift there."""
    share = lambda e: (np.clip(e, 0, None) / full_deg) ** power
    none = share(standing_deg)
    return follow(np.clip((share(elevation_deg) - none) / (1 - none), 0, None), fps, hz, damping)


def breath(progress, fps, late_s=0.25, soft_s=0.45):
    """Filling of the chest 0..1: breathed in while the weight comes down, out while it is lifted. ``progress`` 0 (start) .. 1 (weight up), one value per frame."""
    p = 1 - np.asarray(progress, float)
    f = np.fft.rfftfreq(len(p), 1 / fps)
    v = np.fft.irfft(np.fft.rfft(p) * np.exp(-0.5 * (2 * np.pi * f * soft_s / 2.355) ** 2 - 2j * np.pi * f * late_s), len(p))
    v -= v.min()
    return v / max(v.max(), 1e-12)


def calm_breath(n, fps, per_minute=14.0, inhale=0.4):
    """Filling of the chest 0..1 while nothing is lifted: even breaths of a chosen rate, a whole number of them in the clip."""
    rounds = max(1, round(n / fps * per_minute / 60))
    t = np.arange(n) * rounds / n % 1.0
    return np.where(t < inhale, 0.5 - 0.5 * np.cos(np.pi * t / inhale), 0.5 + 0.5 * np.cos(np.pi * (t - inhale) / (1 - inhale)))


def blink(n, fps, at_s, close_s=0.10, hold_s=0.05, open_s=0.20):
    """Closure of the lids 0..1 per frame. ``at_s``: when each blink begins. Closing is quicker than opening."""
    c = np.zeros(n)
    for t0 in at_s:
        t = (np.arange(n) / fps - round(t0 * fps) / fps) % (n / fps)     # a blink begins on a frame: it then reaches "half" and "closed" exactly
        u = np.where(t < close_s, t / close_s, np.where(t <= close_s + hold_s, 1.0, 0.0))
        o = (t - close_s - hold_s) / open_s
        u = np.where((o > 0) & (o < 1), (1 - np.clip(o, 0, 1)) ** 1.6, u)
        c = np.maximum(c, u)
    return np.round(c, 6)                                              # open means open: no remainder of a blink stays in the file


def sway(n, fps, parts):
    """A very small unrest in degrees. ``parts``: [(amount, rounds per clip, phase 0..1), ...]; whole rounds only, so the clip repeats without a jump."""
    t = np.arange(n) / n
    if any(abs(r - round(r)) > 1e-9 for _, r, _ in parts):
        raise ValueError("the unrest must make whole rounds within the clip")
    return sum((a * np.sin(2 * np.pi * (r * t + p)) for a, r, p in parts), np.zeros(n))


def hang(anchor, turn, offset, fps, damping=0.2, gravity=9.81):
    """How tied-back hair hangs and swings while the head moves: shift of its free end in metres, in the directions of the standing model, one row per frame.

    ``anchor``: where its upper end is in every frame (n, 3); ``turn``: how the head is turned against the standing model (n, 3, 3); ``offset``: from the upper to the free end
    while standing. The sum of two things: gravity keeps the hair plumb when the head tilts, and it lags behind and swings through when the head is moved (a hanging rope in its
    slowest swing, small angles). Nothing is added for effect: a calm head gives calm hair."""
    a, r0 = np.asarray(anchor, float), np.asarray(offset, float)
    w0 = 1.2024 * np.sqrt(gravity / np.linalg.norm(r0))                  # slowest swing of a hanging rope, in radians per second
    w = 2 * np.pi * np.fft.rfftfreq(len(a), 1 / fps)[:, None]
    lag = np.fft.irfft(np.fft.rfft(a, axis=0) * w ** 2 / (w0 ** 2 - w ** 2 + 2j * damping * w0 * w), len(a), axis=0)
    lag[:, 2] = 0
    return np.einsum("nji,nj->ni", np.asarray(turn, float), r0 + lag) - r0


def rope(share):
    """How far a hanging rope swings out at ``share`` of the way from its upper end (0) to its free end (1), as a share of the free end."""
    from scipy.special import j0
    return np.maximum(j0(2.404825557695773 * np.sqrt(np.clip(1 - np.asarray(share, float), 0, 1))), 0)


# ---------------------------------------------------------------------- shapes
def nodes(x, points):
    """Smooth curve through [[place, value], ...], without overshoot, constant beyond the ends."""
    from scipy.interpolate import PchipInterpolator
    q = np.asarray(points, float)
    return PchipInterpolator(q[:, 0], q[:, 1])(np.clip(x, q[0, 0], q[-1, 0]))


def lift_shape(X, N, height, width, amount_m, front=0.12, middle_x=0.0, facing=(-0.05, 0.35)):
    """Shift of every point for the full lift. ``height``, ``width``: curves over the height and over the distance from the middle; ``N`` standing normals: only
    the front of the trunk moves. The shift goes straight up and a little forward (``front`` per unit up)."""
    from .eyelids import smooth01
    k = nodes(X[:, 2], height) * nodes(np.abs(X[:, 0] - middle_x), width) * smooth01((-N[:, 1] - facing[0]) / (facing[1] - facing[0]))
    return amount_m * k[:, None] * np.array([0.0, -front, 1.0])


def breath_shape(X, height, axis_y, amount_m, sides=0.55, back=0.12, up=0.3, rise=None, half_width=None):
    """Shift of every point for a full breath: away from the axis of the trunk, most at the front. ``axis_y``: [[height, depth of the axis], ...]; ``rise``: curve over the
    height for the part that goes up with the ribs; ``half_width``: [[distance from the middle, share], ...] so that hanging arms are left alone."""
    y = X[:, 1] - nodes(X[:, 2], axis_y)
    r = np.maximum(np.hypot(X[:, 0], y), 1e-9)
    a = np.arctan2(np.abs(X[:, 0]), -y)                                # 0 front, pi/2 side, pi back
    share = np.interp(a, [0, np.pi / 2, np.pi], [1.0, sides, back])
    u = 0.5 - 0.5 * np.cos(np.pi * np.clip(a / (np.pi / 2), 0, 1)) if sides < 1 else np.zeros(len(X))
    share = np.where(a < np.pi / 2, 1 + (sides - 1) * u, share)
    k = nodes(X[:, 2], height) * (nodes(np.abs(X[:, 0]), half_width) if half_width is not None else 1.0)
    d = np.column_stack([X[:, 0] / r, y / r, np.zeros(len(X))]) * share[:, None]
    if rise is not None:
        d[:, 2] = up * nodes(X[:, 2], rise) * np.where(a < np.pi / 2, np.cos(a) ** 2, 0)
    return amount_m * k[:, None] * d


def turned(X, T, shift):
    """Change of the vertex normals when the surface moves by ``shift``."""
    from .eyelids import point_normals
    return point_normals(X + shift, T) - point_normals(X, T)


def on_cloth(cloth, tris, skin, shift, near_m=0.004, far_m=0.008, neighbours=6):
    """The shift of the skin handed on to a piece of cloth that lies on it. All places (``cloth``, ``skin``) and the ``shift`` of the skin in one and the same position.

    With raised arms other cloth lies over a place of the skin than while standing, so the cloth cannot have a shape by the same rule: it takes the shift of
    the skin that is right under it. Where it bridges a hollow (between the breasts, over the groove of the spine) it hangs between the places that lie on."""
    import scipy.sparse as sp
    from scipy.sparse.linalg import splu
    from scipy.spatial import cKDTree
    from .eyelids import smooth01
    d, j = cKDTree(skin).query(cloth, k=neighbours)
    w = 1 / (d ** 2 + 1e-8)
    S = (shift[j] * (w / w.sum(1, keepdims=True))[..., None]).sum(1)
    lies = 1 - smooth01((d[:, 0] - near_m) / (far_m - near_m))
    e = np.unique(np.sort(np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), 1), axis=0)
    w = 1 / np.maximum(np.linalg.norm(cloth[e[:, 0]] - cloth[e[:, 1]], axis=1), 1e-5)
    w = w / np.median(w)
    n = len(cloth)
    A = sp.coo_matrix((np.r_[w, w], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), (n, n)).tocsr()
    L = sp.diags(np.asarray(A.sum(1)).ravel()) - A
    hold = 2.0 * lies + 1e-6                                             # soft: unevenness of a millimetre or two along the skin is not copied into the cloth
    return splu((L + sp.diags(hold)).tocsc()).solve(hold[:, None] * S)


# ---------------------------------------------------------------------- on the playable form
def add_shapes(mesh, new, least_m=2e-6, least_turn=1e-3):
    """Append named shapes to a :class:`runtime.RuntimeMesh`. ``new``: [(name, shift (n, 3), turn (n, 3), curve (frames,)), ...]. What was there stays as it was."""
    old = mesh.curve.shape[1]
    frames = len(new[0][3])
    if old and len(mesh.curve) != frames:
        raise ValueError("the time courses must cover the same frames")
    n = len(mesh.base)
    for which, floor, at in (("shapes", least_m, 1), ("turns", least_turn, 2)):
        points = "vertices" if which == "shapes" else "normal_vertices"
        have = getattr(mesh, points)
        hit = np.zeros(n, bool)
        hit[have] = True
        for q in new:
            hit |= np.abs(q[at]).max(1) > floor
        idx = np.where(hit)[0]
        S = np.zeros((old + len(new), len(idx), 3))
        if old:
            S[:old, np.searchsorted(idx, have)] = getattr(mesh, which)
        for k, q in enumerate(new):
            S[old + k] = q[at][idx]
        setattr(mesh, points, idx), setattr(mesh, which, S)
    c = mesh.curve if old else np.zeros((frames, 0))
    mesh.curve = np.column_stack([c] + [q[3] for q in new])
    mesh.report = {**(mesh.report or {}), "life_shapes": [q[0] for q in new]}
    return mesh
