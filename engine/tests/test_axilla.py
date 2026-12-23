"""The armpit module must pass a natural hollow and name every fault that has been seen on the models."""
import numpy as np
import pytest

from hgpt_engine import axilla as ax
from hgpt_engine import meshops as mo

MM = 1e-3
U = np.linspace(74.9, -74.9, 600)


def outline(bottom):
    """Closed cross-section in mm: ``bottom`` is the side that looks into the armpit, from front (+) to back (-)."""
    top = np.column_stack([U[::-1], -50 * np.sqrt(np.clip(1 - (U[::-1] / 75) ** 2, 0, 1))])
    return np.vstack([bottom, top[1:-1]]) * MM


def valley(depth, width=26.0, shape="round"):
    e = 70 * np.sqrt(1 - (U / 75) ** 2)
    d = np.exp(-(U / width) ** 2) if shape == "round" else np.maximum(0, 1 - np.abs(U) / width)
    return outline(np.column_stack([U, e - depth * d]))


def path(points):
    """An outline drawn through corner points, in mm."""
    P = np.array(points, float)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    t = np.linspace(0, s[-1], 900)
    return outline(np.column_stack([np.interp(t, s, P[:, k]) for k in (0, 1)]))


def verdict(name, value):
    warn, fail, more = ax.LIMITS[name]
    return "fail" if (value > fail if more else value < fail) else ("warn" if (value > warn if more else value < warn) else "ok")


def test_natural_hollow_passes_every_limit():
    h = ax.hollow(valley(24))
    assert verdict("hollow_mm", h["depth"] * 1000) == "ok" and 8 < h["depth"] * 1000 < 24
    assert verdict("pinch_deg", h["pinch"]) == "ok" and verdict("hook_mm", h["hook"] * 1000) == "ok"
    assert h["gap"] == np.inf or verdict("gap_mm", h["gap"] * 1000) == "ok"
    assert min(h["fold_front"], h["fold_back"]) > 0.03
    assert h["crest_front"][0] > 0 > h["crest_back"][0]


def test_filled_in_armpit_has_no_hollow():
    h = ax.hollow(valley(0))
    assert h is None or verdict("hollow_mm", h["depth"] * 1000) == "fail"


def test_sharp_v_is_a_pinch():
    assert verdict("pinch_deg", ax.hollow(valley(30, 6, "sharp"))["pinch"]) == "fail"
    assert verdict("pinch_deg", ax.hollow(valley(20, 40, "sharp"))["pinch"]) == "ok", "a wide, open V is not a pinch"


def test_thin_sheet_of_skin_is_not_a_fold():
    web = path([(75, 0), (60, 45), (47, 56), (46, 100), (42, 100), (41, 57), (0, 60), (-40, 64), (-62, 40), (-75, 0)])
    h = ax.hollow(web)
    assert verdict("fold_mm", h["fold_front"] * 1000) == "fail" and verdict("fold_mm", h["fold_back"] * 1000) == "ok"


def test_hook_and_plain_overhang():
    hook = path([(75, 0), (62, 60), (45, 90), (12, 95), (12, 88), (40, 80), (42, 55), (0, 50), (-40, 66), (-62, 40), (-75, 0)])
    assert verdict("hook_mm", ax.hollow(hook)["hook"] * 1000) == "fail"


def test_walls_that_nearly_touch():
    slit = path([(75, 0), (60, 55), (30, 78), (0.6, 80), (0.5, 40), (-0.5, 40), (-0.6, 80), (-30, 78), (-60, 55), (-75, 0)])
    h = ax.hollow(slit)
    assert verdict("gap_mm", h["gap"] * 1000) != "ok"
    assert h["gap_at"] is not None


def test_one_small_crease_does_not_make_a_fold_thin():
    """A 1 mm notch behind the crest of a thick fold: it is still a thick fold."""
    xy = valley(24)
    h = ax.hollow(xy)
    P = ax.even_outline(xy)
    c = P[np.linalg.norm(P - h["crest_front"], axis=1).argmin()]
    i = np.argmin(np.abs(np.linalg.norm(P - c, axis=1) - 0.013) + 10 * (P[:, 0] > c[0]) + 10 * (P[:, 1] < 0.02))
    Q = np.vstack([P[:i], P[i] + [-0.0005, -0.004], P[i + 1:]])
    q = ax.hollow(Q)
    assert q["fold_front"] > 0.6 * h["fold_front"]


def test_the_reading_does_not_pop_while_a_fold_moves_outwards():
    """The back fold wanders from 0.40 to 0.56 arm lengths away from the joint; the hollow in front of it stays the same."""
    d = []
    for far in (118, 128, 134, 140, 150, 160):
        xy = path([(75, 0), (62, 60), (40, 72), (10, 40), (-20, 66), (-40, far - 14), (-55, far - 8), (-75, 20)])
        h = ax.hollow(xy, reach=ax.REACH * 0.3)
        d.append(h["depth"] * 1000)
    assert min(d) > 15 and np.abs(np.diff(d)).max() < 8


def test_a_breast_or_the_other_arm_is_not_a_fold():
    """Without the reach limit the edge would run from a far bulge to the shoulder and report a huge hollow."""
    far = path([(75, -20), (190, 20), (195, 60), (170, 70), (90, 20), (60, 50), (30, 66), (0, 70), (-30, 66), (-60, 45), (-75, 0)])
    h = ax.hollow(far)
    assert h is None or h["depth"] < 0.006
    assert ax.hollow(far, reach=0.4)["depth"] > 0.02, "the same outline without the limit"


def prism(depth_at, step=4 * MM, length=0.26, push=None):
    """A closed body along the trunk-to-arm line (z) whose cross-section changes with z."""
    z = np.arange(-length / 2, length / 2 + 1e-9, step)
    n = 240
    V, T = [], []
    for k, q in enumerate(z):
        xy = ax.even_outline(valley(depth_at(q)))
        s = np.linspace(0, len(xy), n, endpoint=False).astype(int)
        # the same material point in every ring: start at the front corner
        xy = np.roll(xy, -int(xy[:, 0].argmax()), axis=0)[s]
        if push is not None:
            xy = push(q, xy)
        V.append(np.column_stack([xy, np.full(n, q)]))
    for k in range(len(z) - 1):
        a, b = k * n + np.arange(n), k * n + (np.arange(n) + 1) % n
        T += [np.column_stack([a, b, b + n]), np.column_stack([a, b + n, a + n])]
    V = np.vstack(V + [[[0, 0, z[0]]], [[0, 0, z[-1]]]])
    m = len(V)
    a, b = np.arange(n), (np.arange(n) + 1) % n
    T += [np.column_stack([b, a, np.full(n, m - 2)]), np.column_stack([a + (len(z) - 1) * n, b + (len(z) - 1) * n, np.full(n, m - 1)])]
    return V, np.vstack(T)


FRAME = {"g": np.zeros(3), "f": np.array([1.0, 0, 0]), "b": np.array([0, 1.0, 0]), "q": np.array([0, 0, 1.0]), "arm": np.array([0, 0, 1.0]), "length": 0.3, "raised_deg": 120.0}
ARM = 0.05


def test_whole_armpit_good_and_bad():
    V, T = prism(lambda q: 24)
    assert mo.signed_volume(V, T) > 0
    r = ax.measure(V, T, FRAME, ARM)
    assert r["raised"] and r["hollow_mm"] > 8 and r["web"] < 1.7
    assert r["break_front_deg"] < 10 and r["break_back_deg"] < 10
    assert r["volume_ml"] > 5
    flat = ax.measure(*prism(lambda q: 0), FRAME, ARM)
    assert verdict("hollow_mm", flat["hollow_mm"]) == "fail"
    low = ax.measure(V * [1, 2.6, 1], T, FRAME, ARM)
    assert verdict("web", low["web"]) == "fail", "skin that hangs far below the joint is a web"


def test_fold_that_breaks_off_is_found():
    def shift(q, xy):
        m = xy[:, 0] > 0.02
        return np.where((m & (xy[:, 1] > 0))[:, None], xy + [0, 0.030 if q > 0 else 0.0], xy)
    r = ax.measure(*prism(lambda q: 24, push=shift), FRAME, ARM)
    assert verdict("break_deg", r["break_front_deg"]) != "ok" and verdict("break_deg", r["break_back_deg"]) == "ok"
    assert abs(np.array(r["at"]["break_front"])[2]) < 0.02


def test_new_ridges_and_creases_are_counted_and_old_ones_are_not():
    V, T = prism(lambda q: 24)
    zone = np.ones(len(V), bool)
    zone[-2:] = False
    c = ax.EdgeCreases(V, T, zone)
    assert c.measure(V)[:2] == (0.0, 0.0), "the standing model is its own reference"
    X = V.copy()
    X[np.isclose(V[:, 2], 0.002) & (V[:, 1] > 0.03), 1] += 0.004                     # one row pushed out by 4 mm: a ridge between two creases
    ridge, crease, at, _ = c.measure(X)
    assert ridge > 0.05 and crease > 0.05 and abs(at[2]) < 0.01


def test_every_limit_has_a_plain_description():
    assert all(len(v) == 3 and v[0] and v[1] for v in ax.PLAIN.values())
    for warn, fail, more in ax.LIMITS.values():
        assert fail > warn if more else fail < warn
