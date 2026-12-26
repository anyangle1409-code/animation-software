"""The entry check of a model: a sound one passes whatever its bones are called, and every kind of mistake is found by the question meant for it."""
import copy
import json

import numpy as np
import pytest

import synthetic
from hgpt_engine import model_check as mc
from hgpt_engine.deform import ModelPackage

TOP = np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0], [0, 0, -1]], float)
BEAD = np.array([[0, 1, 2], [0, 2, 3], [0, 3, 4], [0, 4, 1], [5, 2, 1], [5, 3, 2], [5, 4, 3], [5, 1, 4]])


def person(suffix="_l"):
    """A skeleton with a closed bead round the middle of every bone that carries skin; as (profile, points, triangles, bone of every point)."""
    prof = synthetic.build(suffix)
    P, T, B = [], [], []
    for b in prof["bones"]:
        if not b["deform"] or b["name"].startswith("scap_glide"):
            continue
        M = np.array(b["matrix_local"])
        small = any(q in b["name"] for q in ("_0", "metacarpal")) and "spine" not in b["name"]
        c = M[:3, 3] + M[:3, 1] * b["length"] * (1.0 if b["name"] == "head" else 0.5)
        T.append(BEAD + 6 * len(P))
        P.append(TOP * (0.003 if small else 0.02) + c)
        B += [b["name"]] * 6
    return prof, np.vstack(P), np.vstack(T), B


def written(path, prof, P, T, bones, weights=None, name="person", sha="aa", more=None):
    path.mkdir(parents=True, exist_ok=True)
    names = [b["name"] for b in prof["bones"]]
    w = np.ones(len(P)) if weights is None else np.asarray(weights, float)
    on = w > 0
    np.savez(path / "package.npz", m0_co=P, m0_loop_v=T.ravel(), m0_poly_start=np.arange(len(T)) * 3, m0_poly_total=np.full(len(T), 3), m0_poly_smooth=np.zeros(len(T), bool), m0_poly_mat=np.zeros(len(T), int),
             m0_w_start=np.concatenate([[0], np.cumsum(on.astype(int))]), m0_w_group=np.array([names.index(b) for b in bones])[on], m0_w_val=w[on])
    rec = [{"name": b["name"], "parent": b["parent"], "deform": b["deform"], "length": b["length"], "matrix_local": b["matrix_local"], "inherit_rotation": True, "inherit_scale": "FULL", "use_local_location": True, "use_connect": False,
            "rotation_mode": "XYZ", "constraints": []} for b in prof["bones"]]
    mesh = {"index": 0, "name": "skin", "role": "body", "vertices": len(P), "polygons": len(T), "vertex_groups": names, "smooth_polygons": 0, "custom_normals": False, "modifiers": [{"type": "ARMATURE", "name": "a", "show_render": True}], "materials": [],
            "shape_keys": None, "uv": False, **(more or {})}
    (path / "package.json").write_text(json.dumps({"format": "hgpt.model_package/1", "name": name, "source_file": "", "source_sha256": sha, "blender": "", "armature": "R", "armature_matrix_identity": True, "armature_action": None, "bones": rec,
                                                   "bone_drivers": [], "meshes": [mesh], "privacy": ""}))
    return ModelPackage(path)


def adapter(prof, **more):
    c = prof["conventions"]
    return {"format": "hgpt.model_adapter/1", "model": "person", "sex": "male", "source_sha256": "aa", "side_mapping": {"right": c["right_suffix"], "left": c["left_suffix"]}, "axes": {"forward": [0, -1, 0], "up": [0, 0, 1]},
            "ownership": {"engine_anatomical": {"meaning": "", "bones": [b["name"] for b in prof["bones"]]}}, "deformation": {}, "landmark_rules": {}, "limitations": [], **more}


def answers(cl):
    out = {}
    for r in cl.rows:
        if r["id"] not in out or ("ok", "warn", "fail").index(r["level"]) > ("ok", "warn", "fail").index(out[r["id"]]["level"]):
            out[r["id"]] = r
    return out


@pytest.mark.parametrize("suffix", ["_l", "_r"])
def test_a_sound_model_passes_whatever_its_sides_are_called(tmp_path, suffix):
    prof, P, T, B = person(suffix)
    cl = mc.check_model(written(tmp_path / "a", prof, P, T, B), adapter(prof))
    assert [r["id"] for r in cl.rows if r["level"] != "ok"] == [], [(r["id"], r["value"], r["problem"]) for r in cl.rows if r["level"] != "ok"]
    assert cl.summary()["coverage"] == "COMPLETE"
    text = mc.table(cl, "Entry check of person")
    assert text.count("\n| ") == len(cl.rows) + 1 and "**no**" not in text


def scaled(prof, k):
    q = copy.deepcopy(prof)
    for b in q["bones"]:
        M = np.array(b["matrix_local"])
        M[:3, 3] *= k
        b["matrix_local"], b["length"] = M.tolist(), b["length"] * k
    return q


MISTAKES = {
    "sides swapped in the adapter": ("model.sides", "fail"), "looks the other way": ("model.faces", "fail"), "centimetres": ("model.size", "fail"), "half a metre above the floor": ("model.floor", "fail"), "a hand is missing": ("model.bones", "fail"),
    "forearm hangs on the trunk": ("model.chains", "fail"), "points without a bone": ("model.weights", "fail"), "a hand follows a foot": ("model.weights_near", "warn"), "a part inside out": ("model.inside_out", "warn"),
    "two parts cross": ("model.crossings", "warn"), "a hole": ("model.surface", "warn"), "a bone nobody owns": ("model.owners", "fail"), "an unknown modifier": ("model.extras", "warn"), "another file": ("model.source", "warn"),
    "one arm longer": ("model.pairs", "warn"), "short legs": ("model.proportions", "warn"), "the file shows something else": ("model.shown", "warn")}


@pytest.mark.parametrize("mistake", MISTAKES)
def test_every_mistake_is_found_by_the_question_meant_for_it(tmp_path, mistake):
    prof, P, T, B = person()
    A, w, more, shown, sha, B = adapter(prof), np.ones(len(P)), None, None, "aa", list(B)
    of = lambda n: np.array([b == n for b in B])
    bone = lambda n: next(b for b in prof["bones"] if b["name"] == n)
    if mistake == "sides swapped in the adapter":
        A["side_mapping"] = {"right": "_r", "left": "_l"}
    elif mistake == "looks the other way":
        A["axes"]["forward"] = [0, 1, 0]
    elif mistake == "centimetres":
        prof, P = scaled(prof, 100), P * 100
    elif mistake == "half a metre above the floor":
        P = P + [0, 0, 0.5]
        for b in prof["bones"]:
            b["matrix_local"][2][3] += 0.5
    elif mistake == "a hand is missing":
        gone = {b["name"] for b in prof["bones"] if b["name"].endswith("_l") and any(q in b["name"] for q in ("hand", "metacarpal", "index", "middle", "ring", "pinky", "thumb"))}
        prof["bones"] = [b for b in prof["bones"] if b["name"] not in gone]
        B = ["forearm_l" if b in gone else b for b in B]
    elif mistake == "forearm hangs on the trunk":
        bone("forearm_l")["parent"] = "spine_03"
    elif mistake == "points without a bone":
        w[:4] = 0
    elif mistake == "a hand follows a foot":
        B = ["foot_l" if b == "hand_l" else b for b in B]
    elif mistake == "a part inside out":
        t = of("thigh_l")[T].all(1)
        T[t] = T[t][:, ::-1]
    elif mistake == "two parts cross":
        P[of("shin_r")] += P[of("shin_l")].mean(0) - P[of("shin_r")].mean(0) + [0.012, 0.003, 0.004]
    elif mistake == "a hole":
        T = T[1:]
    elif mistake == "a bone nobody owns":
        A["ownership"]["engine_anatomical"]["bones"].remove("neck")
    elif mistake == "an unknown modifier":
        more = {"modifiers": [{"type": "ARMATURE", "name": "a", "show_render": True}, {"type": "CORRECTIVE_SMOOTH", "name": "b", "show_render": True}]}
    elif mistake == "another file":
        sha = "bb"
    elif mistake == "one arm longer":
        M = np.array(bone("hand_l")["matrix_local"])
        M[:3, 3] += M[:3, 1] * 0.03
        bone("hand_l")["matrix_local"] = M.tolist()
    elif mistake == "short legs":
        for s in ("_l", "_r"):
            for n in ("foot", "toe"):
                M = np.array(bone(n + s)["matrix_local"])
                M[2, 3] += 0.2
                bone(n + s)["matrix_local"] = M.tolist()
    elif mistake == "the file shows something else":
        shown = {"skin": P + np.where(of("spine_03")[:, None], [0, 0.004, 0], 0)}
    cl = mc.check_model(written(tmp_path / "a", prof, P, T, B, w, sha=sha, more=more), A, shown=shown)
    row, level = MISTAKES[mistake]
    got = answers(cl)
    assert got[row]["level"] == level, got[row]
    assert got[row]["problem"]
    allowed = {"looks the other way": {"model.sides"}, "sides swapped in the adapter": set(), "centimetres": {"model.weights_near", "model.floor"}, "forearm hangs on the trunk": set(), "short legs": {"model.weights_near"}}.get(mistake, set())
    others = {k for k, r in got.items() if r["level"] != "ok"} - {row}
    assert others <= allowed, (others, "are not to blame for this")


def test_two_versions_of_a_model_are_told_apart(tmp_path):
    prof, P, T, B = person()
    A = adapter(prof)
    old = written(tmp_path / "old", prof, P, T, B, name="first")
    ask = lambda name, prof=prof, P=P, T=T, B=B: answers(mc.check_model(written(tmp_path / name, prof, P, T, B), A, against=old))
    other = copy.deepcopy(prof)
    tail = other["bones"].pop()                                               # the same bones in another order
    other["bones"].insert(len(other["bones"]) - 3 if other["bones"][-1]["name"] != tail["parent"] else len(other["bones"]), tail)
    same = ask("same", other)
    assert {same[k]["level"] for k in ("model.same_rig", "model.same_skin", "model.same_weights")} == {"ok"}
    moved = copy.deepcopy(prof)
    M = np.array(moved["bones"][5]["matrix_local"])
    M[1, 3] += 0.003
    moved["bones"][5]["matrix_local"] = M.tolist()
    r = ask("moved", moved)["model.same_rig"]
    assert r["level"] == "fail" and r["value"] == pytest.approx(3, abs=1e-6) and prof["bones"][5]["name"] in r["problem"]
    Q = P.copy()
    Q[7] += [0, 0.002, 0]
    r = ask("skin", P=Q)
    assert r["model.same_skin"]["level"] == "warn" and r["model.same_skin"]["value"] == pytest.approx(2) and r["model.same_weights"]["level"] == "ok"
    r = ask("weights", B=["spine_02" if b == "spine_01" else b for b in B])
    assert r["model.same_weights"]["value"] == 6 and r["model.same_skin"]["level"] == "ok"
    r = ask("fewer", P=P, T=T[8:])
    assert r["model.same_skin"]["level"] == "warn" and "model.same_weights" not in r


def test_the_file_itself_is_read_when_it_is_there(tmp_path):
    prof, P, T, B = person()
    f = tmp_path / "rig.blend"
    f.write_bytes(b"a rig")
    sha = mc.sha256(f)
    pkg = written(tmp_path / "a", prof, P, T, B, sha=sha)
    assert answers(mc.check_model(pkg, adapter(prof, source_sha256=sha), source=f))["model.source"]["level"] == "ok"
    f.write_bytes(b"another rig")
    got = answers(mc.check_model(pkg, adapter(prof, source_sha256=sha), source=f))
    assert got["model.source"]["level"] == "warn" and got["model.package"]["level"] == "fail"


@pytest.mark.parametrize("sheet, level", [(0.008, "fail"), (None, "ok")])
def test_fingers_joined_almost_to_the_tip_are_found(tmp_path, sheet, level):
    pytest.importorskip("scipy")
    from hgpt_engine.checks import CheckList
    from test_finger_webs import hand
    sk, pkg = hand(tmp_path / "hand", sheet)
    cl = CheckList("model", "hands", "")
    mc._fingers(cl, pkg, {}, sk, pkg.body.co, lambda **q: mc.Coverage(mc.FULL, {k: (v, v) for k, v in q.items()}, includes=["hands"]))
    assert [(r["id"], r["level"]) for r in cl.rows] == [("model.fingers", level)] * 2
    assert sheet is None or "index-middle" in cl.rows[0]["problem"] and "--fingers" in cl.rows[0]["problem"]
