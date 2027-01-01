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


def prism(depth_at, step=4 * MM, length=0.26, push=None, n=240):
    """A closed body along the trunk-to-arm line (z) whose cross-section changes with z."""
    z = np.arange(-length / 2, length / 2 + 1e-9, step)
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


@pytest.mark.parametrize("radius", [0.020, 0.050])
def test_the_edge_of_a_round_fold_turns_evenly_and_a_corner_is_found(radius):
    """The back fold runs down the trunk, bends round and runs up the arm; both walls stand 35 degrees off the line into the armpit."""
    lean = np.radians(55)                                        # what an arm raised by 70 degrees gives for straight walls

    def edge(q, r):
        """Depth of the fold's edge: straight walls joined by an arch of radius r (0 = a corner)."""
        t = r * np.sin(lean)
        return np.where(np.abs(q) < t, r - np.sqrt(np.maximum(r * r - np.minimum(np.abs(q), t) ** 2, 0)), r * (1 - np.cos(lean)) + (np.abs(q) - t) * np.tan(lean))

    def body(r):
        def push(q, xy):
            m = (xy[:, 0] < -0.01) & (xy[:, 1] > 0)
            return np.where(m[:, None], xy + np.column_stack([0 * xy[:, 0], np.full(len(xy), min(edge(q, r), 0.045))]), xy)
        return ax.measure(*prism(lambda q: 24, step=3 * MM, length=0.17, push=push, n=160), FRAME, ARM)
    sound, corner = body(radius), body(0.0)
    want = np.degrees(0.015 / radius)
    assert sound["arch_back_deg"] == pytest.approx(want, abs=8) and verdict("arch_deg", sound["arch_back_deg"]) == "ok"
    assert corner["arch_back_deg"] == pytest.approx(104, abs=10) and verdict("arch_deg", corner["arch_back_deg"]) == "fail"
    assert sound["corner_back_deg"] == pytest.approx(want, abs=8) and verdict("arch_deg", sound["corner_back_deg"]) == "ok"
    assert verdict("arch_deg", corner["corner_back_deg"]) == "fail" and abs(corner["at"]["corner_back"][2]) < 0.012, "the same corner, seen from behind"
    assert abs(corner["at"]["arch_back"][2]) < 0.012 and verdict("arch_deg", corner["arch_front_deg"]) == "ok"
    assert verdict("break_deg", sound["break_back_deg"]) != "ok", "the older measure calls even the round fold too steep"


def flat_fold(corner, wobble=0.06):
    """The back fold is flat for 24 mm, level with a straight edge laid across the hollow. From cut to cut the flat part tips to and fro by ``wobble`` mm."""
    a, way, cross = np.array([38.0, 70.0]), np.array([-0.82, -0.57]), np.array([0.57, -0.82])
    V, T = prism(lambda q: 24, step=4 * MM, length=0.17, n=240)
    n, z = 240, np.unique(V[:-2, 2])
    for k, q in enumerate(z):
        tip = wobble * (1 if k % 2 else -1)
        s = [a + 50 * way - tip * cross * -1, a + 74 * way + tip * cross * -1]
        xy = path([(75, 0), (58, 50), tuple(a + 2 * cross), tuple(a - 2 * way), tuple(a), tuple(a + 25 * way + 22 * cross), tuple(s[0]), tuple(s[1]), (-55, 0), (-75, -10)])
        xy = xy + np.where(xy[:, 1:] > 0, 1, 0) * [0, min(abs(q) * 1.43, 0.045) if corner else 0]
        xy = np.roll(xy, -int(xy[:, 0].argmax()), axis=0)
        V[k * n:(k + 1) * n, :2] = xy[np.linspace(0, len(xy), n, endpoint=False).astype(int)]
    return V, T


def test_on_a_flat_fold_a_jumping_crest_is_no_corner_but_a_corner_is_still_found():
    """Where the straight edge lies on the skin for 2 cm, the crest falls on one end of the flat or the other by chance. That gave corners the skin does not have."""
    V, T = flat_fold(False)
    line = ax.fold_lines(V, T, FRAME)["back"][0]
    assert np.abs(np.diff(line[:, 1])).max() > 0.008, "the crest itself does jump here"
    assert ax.sharpest_turn(line[:, :3], 0.015)[0] > 20 > 5 > ax.sharpest_turn(line, 0.015)[0], "the line of the crests turns, the straight edge does not"
    flat, corner = ax.measure(V, T, FRAME, ARM), ax.measure(*flat_fold(True), FRAME, ARM)
    assert flat["arch_back_deg"] < 5 and flat["arch_front_deg"] < 5
    assert corner["arch_back_deg"] == pytest.approx(104, abs=10) and verdict("arch_deg", corner["arch_back_deg"]) == "fail"
    assert corner["arch_front_deg"] == pytest.approx(104, abs=10), "here the corner goes through the whole armpit"
    assert abs(corner["at"]["arch_back"][2]) < 0.012


def test_an_edge_that_bends_forward_is_a_corner_too():
    """A fold whose edge stays equally deep but turns forward sharply: on a slanting wall the skin does drop away there."""
    o = np.arange(0, 0.080, 0.004)
    fore = np.abs(o - 0.040) * 1.4
    line = np.column_stack([o, np.full(len(o), 0.1), fore, np.full(len(o), -1.0)])
    assert ax.sharpest_turn(line[:, :3], 0.015)[0] < 1 and verdict("arch_deg", ax.sharpest_turn(line, 0.015)[0]) == "fail"


def test_the_corner_behind_needs_no_fold():
    """Trunk and arm without any hollow between them, as with a low arm: no edge of a fold to follow, but the corner is still there."""
    def body(r):
        def push(q, xy):
            e = max(abs(q) - 0.0, 0) * 1.4 if r == 0 else np.sqrt(r * r + (1.4 * q) ** 2) - r
            return np.where((xy[:, 1] > 0)[:, None], xy + [0, min(e, 0.045)], xy)
        return ax.measure(*prism(lambda q: 0, step=3 * MM, length=0.17, push=push, n=160), FRAME, ARM)
    hard, soft = body(0.0), body(0.06)
    assert np.isnan(hard["arch_back_deg"]) and verdict("arch_deg", hard["corner_back_deg"]) == "fail"
    assert verdict("arch_deg", soft["corner_back_deg"]) == "ok"


def test_a_change_over_to_another_fold_is_not_a_corner_but_a_break_is():
    line = np.column_stack([np.arange(0, 0.06, 0.004), np.full(15, 0.10), np.zeros(15)])
    assert ax.sharpest_turn(line, 0.015)[0] == 0 and np.isnan(ax.sharpest_turn(line[:6], 0.015)[0])
    shift = lambda q, xy: np.where(((xy[:, 0] > 0.02) & (xy[:, 1] > 0))[:, None], xy + [0, 0.030 if q > 0 else 0.0], xy)
    V, T = prism(lambda q: 24, push=shift)
    assert len(ax.fold_lines(V, T, FRAME)["front"]) == 1, "the skin itself drops: one edge with a corner in it"
    assert verdict("arch_deg", ax.measure(V, T, FRAME, ARM)["arch_front_deg"]) != "ok"


def test_the_edge_of_a_fold_is_not_followed_into_a_groove_of_the_arm():
    """The hollow runs from the trunk to z = 2 cm; from there on a shallow groove with higher banks follows on the arm, as between triceps and shoulder muscle."""
    up = lambda q: 0.022 * np.clip((q - 0.020) / 0.008, 0, 1)
    V, T = prism(lambda q: 24 if q < 0.024 else 17, step=2 * MM, push=lambda q, xy: np.where((xy[:, 1] > 0)[:, None], xy + [0, up(q)], xy))
    plain = ax.measure(V, T, FRAME, ARM)
    assert verdict("arch_deg", plain["arch_front_deg"]) != "ok" and plain["grooves"] == 0, "without knowing the skin, the banks of the groove look like the folds of the armpit"
    r = ax.measure(V, T, FRAME, ARM, skin=V[:, 2] < 0.020)
    assert r["grooves"] >= 3 and verdict("arch_deg", r["arch_front_deg"]) == "ok" and verdict("arch_deg", r["arch_back_deg"]) == "ok"
    assert all(r[k] == plain[k] for k in ("hollow_mm", "volume_ml", "pinch_deg", "break_front_deg", "break_back_deg")), "all other rows still count every hollow"


def test_a_corner_in_the_armpits_own_fold_is_found_whichever_skin_is_named():
    shift = lambda q, xy: np.where(((xy[:, 0] > 0.02) & (xy[:, 1] > 0))[:, None], xy + [0, 0.030 if q > 0 else 0.0], xy)
    V, T = prism(lambda q: 24, push=shift)
    plain, r = ax.measure(V, T, FRAME, ARM), ax.measure(V, T, FRAME, ARM, skin=V[:, 2] < 0.05)
    assert verdict("arch_deg", r["arch_front_deg"]) != "ok" and r["arch_front_deg"] == pytest.approx(plain["arch_front_deg"], abs=1e-6)
    whole = ax.measure(V, T, FRAME, ARM, skin=np.ones(len(V), bool))
    assert whole["grooves"] == 0 and all(whole[k] == plain[k] for k in ("arch_front_deg", "arch_back_deg", "break_front_deg"))


def test_of_two_hollows_the_deepest_one_that_may_count_is_taken():
    xy = path([[74, 0], [60, 60], [45, 38], [28, 62], [0, 62], [-20, 50], [-45, 62], [-74, 0]])
    deep = ax.hollow(xy)
    other = ax.hollow(xy, accept=lambda bottom, front, back: bottom[0] < 0)
    assert deep["arc"][deep["deepest"]][0] > 0.03 and other["arc"][other["deepest"]][0] < -0.01 and other["depth"] < deep["depth"]
    assert ax.hollow(xy, accept=lambda *p: False) is None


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


def test_the_top_of_the_armpit_is_not_a_thin_tip_of_its_area():
    for step in (0.006, 0.003, 0.0015):                                  # whatever the fineness of the net
        g = np.arange(-0.06, 0.0601, step)
        P = np.array([[x, 0, z] for x in g for z in g])
        pit = np.hypot(P[:, 0], P[:, 2] + 0.02) < 0.025                  # the armpit: a patch whose highest place is 5 mm above the middle ...
        top = ax.top_of(P, pit, 0.022)
        assert top[2] == P[pit][:, 2].max()                                # in a sound area it is simply the highest point
        tip = pit | ((np.abs(P[:, 0] - 0.018) < 0.51 * max(step, 0.003)) & (P[:, 2] > -0.02) & (P[:, 2] < 0.045))       # ... with a tongue on it that reaches 40 mm higher
        assert P[tip][:, 2].max() > 0.036
        assert ax.top_of(P, tip, 0.022)[2] < top[2] + 0.015              # the zone stays at the patch and does not go to the end of the tongue


def test_every_limit_has_a_plain_description():
    assert all(len(v) == 3 and v[0] and v[1] for v in ax.PLAIN.values())
    for warn, fail, more in ax.LIMITS.values():
        assert fail > warn if more else fail < warn


# ------------------------------------------------------------------ the whole check, from joints to report
class TwoArmpits:
    """A stage with a synthetic skeleton that raises both arms, a body piece with an armpit at each shoulder, and an arm below it."""

    COARSE = {"step": 8 * MM, "n": 96}                                              # quick enough to be run every time

    def __init__(self, n=3, spoil=None):
        from types import SimpleNamespace

        import synthetic
        from hgpt_engine.rotations import axis_angle
        self.sk, self.n, self.spoil = synthetic.calibrated(), n, spoil
        V, T = prism(lambda q: 24, **self.COARSE)
        tube, tt = synthetic.tube(24, 20, 0.05, 0.16)
        axis = int(np.ptp(tube, axis=0).argmax())
        tube = np.column_stack([tube[:, [k for k in range(3) if k != axis]], tube[:, axis] - tube[:, axis].min()])
        self.V, self.arm, self.angle = V, tube, axis_angle
        tris, side, at = [], [], 0
        for s in "RL":
            for P, F, body in ((V, T, True), (tube, tt, False)):
                X = self.place(P, s, self.sk.fk({}), body)
                tris.append((F if mo.signed_volume(X, F) > 0 else F[:, ::-1]) + at)
                side += [s] * len(P)
                at += len(P)
        self.tris, side = np.vstack(tris), np.array(side)
        self.body, self.tissue, self.recorded = SimpleNamespace(name="body", tris=self.tris, edges=synthetic.edges_of(self.tris)), None, {}
        q = np.vstack([V, np.full((len(tube), 3), 9.0)] * 2)                          # places inside the armpit piece: forward, into the armpit, towards the arm
        skin, x, z = np.abs(q).max(1) < 1, q[:, 0], q[:, 2]
        names = {"front_fold": skin & (x > .02) & (q[:, 1] > 0) & (np.abs(z) < .05), "back_fold": skin & (x < -.02) & (q[:, 1] > 0) & (np.abs(z) < .05), "armpit_hollow": skin & (np.abs(x) < .02) & (q[:, 1] > 0) & (np.abs(z) < .02),
                 "armpit_inner_wall": skin & (np.abs(x) < .02) & (q[:, 1] > 0) & (z < -.02) & (z > -.05), "armpit_outer_wall": skin & (np.abs(x) < .02) & (q[:, 1] > 0) & (z > .02) & (z < .05),
                 "front_shoulder": skin & (x > .02) & (q[:, 1] > 0) & (z > .05), "chest": skin & (x > .02) & (z < -.05), "teres": skin & (x < -.02) & (q[:, 1] > 0) & (z < -.05), "lat": skin & (x < -.02) & (q[:, 1] < 0)}
        none = np.zeros(len(q), bool)
        self.map = SimpleNamespace(side=side, mask=lambda *n, side=None: np.any([names.get(k, none) for k in n], axis=0) & (True if side is None else self.map.side == side))
        self.names, self.q = names, q

    def place(self, P, s, pose, body):
        fr = ax.armpit_frame(self.sk, pose, s)
        if body:
            return fr["g"] + P @ np.stack([fr["f"], fr["b"], fr["q"]])
        side = np.cross(fr["arm"], fr["f"])
        return fr["g"] + P @ np.stack([np.cross(side, fr["arm"]), side, fr["arm"]]) + 0.45 * fr["length"] * fr["arm"]

    def regions(self):
        return self.map

    def pose(self, t):
        """Both arms go up sideways from 75 to 115 degrees away from hanging."""
        a, B = 55 + 40 * t / (self.n - 1), {}
        for s in "RL":
            b = self.sk.side_bone("upperarm", s)
            R, sign = self.sk.bones[b].rest[:3, :3], np.sign(np.cross(self.sk.forward, [0, 0, -1.0]) @ self.sk.anatomical_right) * (1 if s == "R" else -1)
            B[b] = R.T @ self.angle(np.asarray(self.sk.forward, float), sign * a) @ R
        return self.sk.fk(B)

    def rest(self):
        return self.positions(None)

    def positions(self, t):
        pose, out = self.sk.fk({}) if t is None else self.pose(t), []
        for s in "RL":
            V = self.V if t is None or self.spoil is None else self.spoil(t, s, self.V.copy())
            out += [self.place(V, s, pose, True), self.place(self.arm, s, pose, False)]
        return np.vstack(out)


def rows(cl, *keys):
    return {(r["id"].split("armpit.")[1], r["side"]): r for r in cl.rows if not keys or any(k in r["id"] for k in keys)}


def test_whole_check_passes_a_sound_armpit():
    cl, _ = ax.check_armpit(TwoArmpits(), workers=1)
    bad = {k: (r["value"], r["expected"]) for k, r in rows(cl).items() if r["level"] != "ok" and k[0] != "cover"}      # the block does not turn with the bone under it
    assert not bad
    assert all(np.isfinite(r["value"]) for r in rows(cl, "web", "hollow").values()), "really measured, on both sides"


def test_a_hollow_that_pops_between_two_frames_is_found():
    """The hollow is filled in at one half moment only: the check of single frames alone does not see it and must not claim to have looked."""
    from hgpt_engine.coverage import FAST
    filled = prism(lambda q: 1, **TwoArmpits.COARSE)[0]
    spoil = lambda t, s, V: filled if t == 1.5 and s == "R" else V
    r = rows(ax.check_armpit(TwoArmpits(spoil=spoil), workers=1)[0], "hollow", "jump")
    assert r["hollow", "right"]["level"] == r["jump", "right"]["level"] == "fail"
    assert r["hollow", "right"]["frame"] == 1.5 and r["jump", "right"]["frame"] in (1.5, 2.0)
    assert r["hollow", "left"]["level"] == r["jump", "left"]["level"] == "ok"
    cl = ax.check_armpit(TwoArmpits(spoil=spoil), mode=FAST, step=2, workers=1)[0]
    assert rows(cl, "hollow")["hollow", "right"]["level"] == "ok" and not cl.rows[0]["coverage"]["complete"]


def test_torn_and_crowded_transitions_are_found_in_the_right_place():
    """In one frame the skin is pulled apart where two muscles run into each other: behind on the right side, in front on the left. In the last frame
    it is pushed together to a fifth of its length, behind on the right side."""
    where = {"R": ("teres_transition", -.045, -1), "L": ("deltoid_transition", .045, 1)}

    def spoil(t, s, V):
        _, x, way = where[s]
        strip = (V[:, 1] > 0) & (np.abs(V[:, 0] - x) < .03)
        if t == 1:
            V[strip & (way * V[:, 2] > .05), 2] += way * .024
        if t == 2 and s == "R":
            z = way * V[strip, 2]
            V[strip, 2] = way * np.where((z > -.02) & (z < .11), np.interp(z, (-.02, .03, .06, .11), (-.02, .042, .048, .11)), z)
        return V
    b = TwoArmpits(spoil=spoil)
    r = rows(ax.check_armpit(b, workers=1)[0], "stretch", "squeeze")
    for s, side in (("R", "right"), ("L", "left")):
        part, x0, way = where[s]
        q, fr = r[f"stretch.{part}", side], ax.armpit_frame(b.sk, b.pose(1), s)
        assert q["level"] == "fail" and q["frame"] == 1
        x = np.array(q["highlight"]["points"][0]) - fr["g"]
        assert abs(x @ fr["f"] - x0) < .036 and way * (x @ fr["q"]) > .034, "the report points at the torn piece"
    assert r["stretch.deltoid_transition", "right"]["level"] == r["stretch.teres_transition", "left"]["level"] == "ok"
    q = r["squeeze.teres_transition", "right"]
    assert q["level"] == "fail" and q["frame"] == 2 and 4 < q["value"] < 6
    assert r["squeeze.teres_transition", "left"]["level"] == r["squeeze.deltoid_transition", "right"]["level"] == "ok"


def test_an_armpit_defect_names_the_layer_that_made_it():
    """The hollow closes in the corrective shapes. Skin weights before it were in order, and the defect stays to the end."""
    from types import SimpleNamespace

    from hgpt_engine.diagnosis import Layer, attribute_armpit
    filled = prism(lambda q: 1, **TwoArmpits.COARSE)[0]
    good, bad = TwoArmpits(), TwoArmpits(spoil=lambda t, s, V: filled if t == 1.5 and s == "R" else V)
    chain = [Layer("2", "standing", "standing", lambda t: good.rest()), Layer("1", "x", "x"), Layer("3", "skeleton", "bones"), Layer("4", "weights", "weights", good.positions), Layer("7", "correctives", "shapes", bad.positions),
             Layer("8", "engine_flesh", "flesh"), Layer("11", "export", "file", bad.positions)]
    cl = ax.check_armpit(bad, workers=1)[0]
    before = {k: r["level"] for k, r in rows(cl).items()}
    assert attribute_armpit(SimpleNamespace(stage=bad), chain, cl.rows, workers=1) >= 2
    r = rows(cl)
    for k in ("hollow", "jump"):
        q = r[k, "right"]
        assert q["layer"] == "layer 7: shapes" and "7: %.4g" % q["value"] in q["note"], "the reading of the last layer is the one in the report"
    assert "4: 0" not in r["hollow", "right"]["note"]
    assert all(q["layer"] == "" for q in r.values() if q["level"] == "ok"), "rows that are in order are left alone"
    assert {k: q["level"] for k, q in r.items()} == before
