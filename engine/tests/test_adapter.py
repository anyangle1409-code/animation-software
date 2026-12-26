"""Adapter, landmarks and rib-cage model (synthetic known-good and known-bad cases, no private data)."""
import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hgpt_engine import adapter as ad  # noqa: E402
from hgpt_engine import meshops as mo  # noqa: E402
from hgpt_engine import thorax as tx  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def tube(cx, cy, rx, ry, z0, z1, n=48, m=12):
    th = np.linspace(0, 2 * np.pi, n, endpoint=False)
    V = np.vstack([np.column_stack([cx + rx * np.cos(th), cy + ry * np.sin(th), np.full(n, z)]) for z in np.linspace(z0, z1, m)])
    T = []
    for i in range(m - 1):
        for j in range(n):
            a, b, c, d = i * n + j, i * n + (j + 1) % n, (i + 1) * n + j, (i + 1) * n + (j + 1) % n
            T += [[a, b, d], [a, d, c]]
    return V, np.array(T)


@pytest.mark.parametrize("name", ["male07c", "female_r78w"])
def test_shipped_adapters_are_valid_and_carry_no_coordinates(name):
    c = ad.load_config(name)
    assert ad.validate_config(c) == []
    text = json.dumps(c)
    assert "matrix" not in text and "co\"" not in text          # rules only, no model geometry
    owned = [b for d in c["ownership"].values() for b in d["bones"]]
    assert len(owned) == len(set(owned))


def test_a_bone_owned_twice_is_rejected():
    c = ad.load_config("male07c")
    bad = copy.deepcopy(c)
    bad["ownership"]["model_helper"]["bones"].append("scap_glide_l")       # engine follower AND model helper
    assert any("owned twice" in e for e in ad.validate_config(bad))


def test_section_loops_separate_the_arm_from_the_trunk():
    Va, Ta = tube(0, 0, .16, .11, 0, 1)
    Vb, Tb = tube(.30, 0, .05, .05, 0, 1)
    V, T = np.vstack([Va, Vb]), np.vstack([Ta, Tb + len(Va)])
    loops = mo.section_loops(V, T, [0, 0, .5], [0, 0, 1])
    assert len(loops) == 2 and all(c for _, c in loops)
    trunk = mo.enclosing_loop(loops, np.array([0, 0, .5]), [0, 0, 1])
    arm = mo.enclosing_loop(loops, np.array([.30, 0, .5]), [0, 0, 1])
    assert abs(np.ptp(trunk[:, 0]) - .32) < 1e-3 and abs(np.ptp(arm[:, 0]) - .10) < 1e-3
    r = mo.ray_radius(trunk[:, :2], np.radians([0, 90, 180]))
    assert np.allclose(r, [.16, .11, .16], atol=1e-3)


def make_thorax():
    skin = lambda z: (-0.12, 0.12, lambda cy, th: np.full(len(th), 0.19))
    lm = {"C7": np.array([0, .07, 1.52])}
    p = tx.calibrate(skin, lm, 1.76, "male", np.array([0, -1.0, 0]))
    return tx.ThoraxModel(p, np.eye(4), np.array([0, -1.0, 0]))


def test_rib_surface_gap_is_a_distance_and_signed():
    t = make_thorax()
    V, T = t.mesh(60, 120)
    mid = V[(V[:, 2] > t.z[3]) & (V[:, 2] < t.z[-3])][::37]
    assert np.abs(t.gap_rest(mid)[0]).max() < 6e-4              # points on the surface read zero
    sd = mo.SurfaceDistance(V, T)
    rng = np.random.default_rng(3)
    P = mid + rng.normal(size=mid.shape) * 0.006
    assert np.abs(np.abs(sd.query(P)[0]) - np.abs(t.gap_rest(P)[0])).max() < 2e-3
    inside = np.array([[0, 0.0, 1.35]])
    assert t.gap_rest(inside)[0][0] < 0 < t.gap_rest(np.array([[0, .3, 1.35]]))[0][0]


def test_rib_surface_follows_the_thorax_bone_only():
    t = make_thorax()
    X = np.array([[.05, .10, 1.38], [-.08, .09, 1.33]])
    M = np.eye(4)
    c, s = np.cos(.3), np.sin(.3)
    M[:3, :3] = [[c, -s, 0], [s, c, 0], [0, 0, 1]]
    M[:3, 3] = [.02, -.03, .05]
    moved = X @ M[:3, :3].T + M[:3, 3]
    assert np.allclose(t.gap({"spine_03": M}, moved), t.gap({"spine_03": np.eye(4)}, X), atol=1e-9)


def test_landmark_check_flags_points_outside_or_too_deep():
    V, T = tube(0, 0, .16, .11, 0, 2, n=96, m=40)

    class Srf:
        sd = mo.SurfaceDistance(V, T)
        depth = lambda self, X: -self.sd.query(np.atleast_2d(X))[0]

    class Sk:
        landmarks = {"IJ": np.array([0, -.10, 1.0]), "PX": np.array([0, -.14, .9]), "C7": np.array([0, 0.0, 1.1])}
        fk = lambda self, b: None
        landmark_world = lambda self, pose, n: self.landmarks[n]

    rows = {r["landmark"]: r for r in ad.validate_landmarks(Srf(), Sk())}
    assert rows["IJ"]["ok"]
    assert rows["PX"]["problem"] == "outside the body"          # the v0.2 sternum error
    assert rows["C7"]["problem"] == "too deep"                  # the v0.2 spine error


def test_v02_landmark_errors_would_be_detected_by_size():
    """The v0.2 male shoulder blade (spine 187 mm) is far outside published adult sizes."""
    mean, sd = ad.PUBLISHED_SCAPULA["male"]["spine_length_mm"]
    assert (187.3 - mean) / sd > 4
    T = {k: np.asarray(v, float) for k, v in ad.SCAPULA_TEMPLATE.items()}
    assert abs((np.linalg.norm(T["AA"] - T["TS"]) - mean) / sd) < 1.5
    assert abs((np.linalg.norm(T["SA"] - T["AI"]) - ad.PUBLISHED_SCAPULA["male"]["height_mm"][0]) / 16) < 1.5


def test_the_elbow_turns_one_ulna_in_front_of_its_back():
    """A rig whose forearm starts at 63 % of the elbow's depth is corrected, one within the tolerance of the rule is left alone, and v0.3 rules change nothing."""
    a = np.linspace(0, 2 * np.pi, 400, endpoint=False)
    r = ad.RULES["v4"]
    oval = lambda back, front: np.column_stack([0.040 * np.cos(a) + 0.004, (front + back) / 2 * np.sin(a) + (front - back) / 2])
    q = oval(0.072, 0.042)
    off, (lo, hi) = ad.elbow_place(q, 1.0, r)
    assert (off + 0.072) * 1000 == pytest.approx(r["elbow_axis_to_ulna_back_mm"] + r["elbow_skin_mm"], abs=0.05)
    assert (lo + hi) / 2 == pytest.approx(0.004, abs=1e-4) and hi - lo < 0.079, "centred on the elbow where the hinge lies"
    y = (off + 0.015) / 0.057
    assert (hi - lo) / 2 == pytest.approx(0.040 * np.sqrt(1 - y * y), abs=2e-4)
    assert (ad.elbow_place(q, 1.05, r)[0] - off) * 1000 == pytest.approx(0.05 * r["elbow_axis_to_ulna_back_mm"], abs=1e-6), "a taller person has a thicker ulna, not thicker skin"
    near = oval(0.036, 0.060)
    assert ad.elbow_place(near, 1.0, r) == (0.0, (near[:, 0].min(), near[:, 0].max()))
    assert ad.elbow_place(q, 1.0, ad.RULES["v3"]) == (0.0, (q[:, 0].min(), q[:, 0].max()))


def test_a_calibration_is_carried_over_only_to_the_same_skeleton(monkeypatch):
    import copy
    import types

    import synthetic
    from hgpt_engine import adapter as ad
    known = synthetic.calibrated()
    pkg = types.SimpleNamespace(meta={"source_sha256": "new"})
    monkeypatch.setattr(ad, "RestSurface", lambda *a: None)
    monkeypatch.setattr(ad, "validate_landmarks", lambda *a: [])

    def carried(change=lambda sk: None, sex=known.meta["sex"]):
        sk = copy.deepcopy(known)
        sk.landmarks = {}
        change(sk)
        monkeypatch.setattr(ad, "_skeleton_from_package", lambda *a: sk)
        return ad.carry_calibration(pkg, {"sex": sex, "model": "later"}, known)[0]
    sk = carried()
    assert sk.landmarks == known.landmarks and sk.meta["source_sha256"] == "new" and sk.meta["adapter"] == "later"

    def moved(sk):
        sk.bones["scapula_l"].rest[0, 3] += 0.0005
    with pytest.raises(ValueError, match="moved: scapula_l"):
        carried(moved)
    with pytest.raises(ValueError, match="missing: scapula_l"):
        carried(lambda sk: sk.bones.pop("scapula_l"))
    with pytest.raises(ValueError, match="sex"):
        carried(sex="female")
