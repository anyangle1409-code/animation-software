"""A finding is looked at once more: the same measurement on each layer names the cause, small known changes give the uncertainty (needs scipy)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic  # noqa: E402
from hgpt_engine import causes, check_register, replay, uncertainty  # noqa: E402
from hgpt_engine import shape_checks as sc  # noqa: E402
from hgpt_engine.stage import Stage  # noqa: E402
from test_shape_checks import arm_frame, raised  # noqa: E402

NAMES = {"bones": "bones", "shapes": "shapes", "carrier": "carrier", "flesh": "flesh", "hands": "hand", "played": "played"}
say = lambda share=None, **q: causes.judge({k: (v, 1.0) for k, v in q.items()}, NAMES, share)
on = lambda flesh=0.0, hands=0.0: {"flesh": flesh, "hands": hands}


# ---------------------------------------------------------------------------------------------- the verdict
def test_the_layer_that_carries_the_skin_and_shows_the_fault_first_is_named():
    r = say(on(1.0), bones="fail", shapes="fail", flesh="ok", played="fail")
    assert r["established"] and r["text"] == "played", "what lies under the solved flesh does not show"
    assert say(on(1.0), bones="ok", flesh="warn", played="fail")["text"] == "flesh"
    r = say(on(0.0), bones="ok", shapes="fail", flesh="fail", played="fail")
    assert r["established"] and r["text"] == "shapes"
    assert say(on(0.0), bones="fail", shapes="fail", flesh="fail")["text"] == "bones"
    assert say(on(0.0, 1.0), bones="fail", shapes="fail", flesh="fail", hands="fail", played="fail")["text"] == "hand", "the closed hand replaces what lies under it"


def test_a_hand_over_is_told_from_a_layer():
    r = say(on(0.5), bones="ok", flesh="fail")
    assert r["established"] and r["text"] == "the hand-over from bones to flesh"


def test_unknown_causes_stay_unknown():
    r = say(on(0.5), bones="fail", flesh="fail")
    assert not r["established"] and r["text"].startswith("not established: several layers")
    assert not say(on(1.0), bones="fail", flesh="ok")["established"], "it does not show at this moment alone"
    assert not say(None)["established"]


# ---------------------------------------------------------------------------------------------- on a body
class Dented:
    """Stands for solved flesh: carries the arms, and presses a groove into one of them."""
    side = {"R": 1, "L": 1}

    def __init__(self, w, groove):
        self.w, self.groove = w, groove

    def share(self, mesh, body):
        return self.w

    def blend(self, name, body, X, f, carry=None):
        return X + self.groove(X, f) * self.w[:, None]


@pytest.fixture(scope="module")
def dented(tmp_path_factory):
    d = tmp_path_factory.mktemp("review")
    sk, P, _ = synthetic.upper_body(d / "m")
    motion = {"fps": 20, "frames": [{"rot": raised(sk, a)} for a in (0, 125, 125, 125)]}
    st = Stage(d / "m", motion, {}, sk)
    rest = np.asarray(st.rest())
    u, _, d, _ = arm_frame(sk, st.ev.pose({}), rest)
    arm = (u > 0.25) & (u < 0.95) & (d < 0.09)

    def groove(X, f):                                            # along the outside of the upper arm, 35 % of its radius deep, from the third frame on
        if f < 2:
            return np.zeros_like(X)
        u, r, d, n = arm_frame(sk, st.pose(f), X)
        w = np.cross(n, sk.forward)
        c = r @ (w / np.linalg.norm(w)) / np.maximum(d, 1e-9)
        return -(0.35 * np.exp(-0.5 * ((1 - c) / 0.02) ** 2) * ((u > 0.35) & (u < 0.9) & (d < 0.075)))[:, None] * r
    st.tissue = Dented(arm.astype(float), groove)
    return st, sc.check_shape(st, workers=1)[0].rows


def test_one_moment_alone_measures_what_the_whole_exercise_measured(dented):
    st, rows = dented
    found = [r for r in rows if r["level"] != "ok" and replay.kind_of(r)]
    assert found, "the groove is found"
    for r in found:
        level, value = replay.readings("shape", replay.still(st, replay.moments_of(r, st.n)))[r["id"], r["side"]]
        assert (level, value) == (r["level"], pytest.approx(r["value"], abs=1e-6)), r["id"]


def test_cause_and_uncertainty_are_added_to_every_finding(dented):
    st, rows = dented
    rows = json.loads(json.dumps(rows))
    uncertainty.repeat(st, rows, workers=1)
    n = causes.explain(st, rows, workers=1)
    assert check_register.annotate(rows) == []
    found = [r for r in rows if r["level"] != "ok"]
    dent = [r for r in found if r["id"] in ("shape.dent.upper", "shape.edge.upper") and r["side"] == "right"]
    assert dent and n >= len(dent)
    for r in dent:
        assert r["cause"]["established"] and "flesh" in r["cause"]["text"], (r["id"], r["cause"])
        assert r["uncertainty"]["plus_minus"] > 0 and "landmarks 3 mm" in r["uncertainty"]["how"]
        assert r["uncertainty"]["plus_minus"] < 0.6 * abs(r["value"]), "a groove as deep as this is no matter of landmarks"
    assert all("basis" in r for r in rows) and all("cause" not in r for r in rows if r["level"] == "ok")


def test_small_changes_are_as_small_as_they_say(dented):
    st, _ = dented
    sk = uncertainty.shifted(st.sk, 3)
    for n, l in st.sk.landmarks.items():
        assert np.linalg.norm(np.asarray(sk.landmarks[n].local) - np.asarray(l.local)) == pytest.approx(0.003, abs=1e-9)
    P = np.asarray(st.rest())
    w = np.linalg.norm(uncertainty.waves(P, 1), axis=1)
    assert w.max() == pytest.approx(0.00015, abs=1e-9)
    near = np.linalg.norm(P[st.body.edges[:, 0]] - P[st.body.edges[:, 1]], axis=1)
    q = uncertainty.waves(P, 1)
    assert (np.linalg.norm(q[st.body.edges[:, 0]] - q[st.body.edges[:, 1]], axis=1) / near).max() < 0.06, "soft waves, no roughness"


# ---------------------------------------------------------------------------------------------- the register
def test_every_check_of_the_engine_is_described():
    import re
    ids = set()
    for f in sorted((Path(__file__).resolve().parents[1] / "hgpt_engine").glob("*.py")):
        text = f.read_text()
        ids |= {q for q in re.findall(r"\b(?:cl|out)\.(?:add|series)\(\s*f?\"([a-z_]+\.[^\"]+)\"", text)}
    assert len(ids) > 60
    from hgpt_engine.axilla import KEYS
    ids = {q for q in ids if not q.startswith("armpit.{")} | {f"armpit.{name}" for name, _, _ in KEYS}
    for q in sorted(ids):
        q = re.sub(r"\{[^}]*\}", "x", q)
        found = check_register.entry(q) or ("x" in q.split(".")[1:] and any(e["ids"].startswith(q.split("x")[0]) for e in check_register.load()))
        assert found, f"{q} is not in the register"


def test_the_register_is_complete_and_names_real_sources():
    data = Path(__file__).resolve().parents[1] / "data"
    known = {r["id"] for f in sorted(data.glob("evidence_v*.json")) for r in json.loads(f.read_text())["records"]}
    known |= {json.loads((data / "grip_reference_v1.json").read_text()).get("id", ""), "shimawaki_2019"}
    seen = set()
    for e in check_register.load():
        assert e["basis"] in check_register.BASIS and e["measures"] and e["why"], e["ids"]
        assert e["ids"] not in seen
        seen.add(e["ids"])
        assert set(e["sources"]) <= known, e["ids"]
        if e["basis"] == "published" and not e["sources"]:
            assert "raw data" in e["blind"], f"{e['ids']}: published, but by whom?"


def test_a_layer_that_gave_no_reading_is_not_named_as_the_cause():
    seen = {"flesh": ("warn", 5.0)}                              # the layers under it could not be measured
    got = causes.judge(seen, {"flesh": "the flesh"}, {"flesh": 0.0, "hands": 0.0})
    assert not got["established"] and "could not be measured" in got["text"]
