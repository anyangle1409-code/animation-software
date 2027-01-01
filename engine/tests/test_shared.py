"""One file per person and one small file per exercise (hgpt_engine/shared.py), on an artificial arm.

Known-good: taken apart and put together again nothing has changed, in the engine and in the players' own loader. Known-bad: a changed number, another
person, a damaged file, two files that hold different persons."""
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import synthetic as syn

pytest.importorskip("scipy")
HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "tools"))
import build_app_player                                       # noqa: E402
import share_model                                            # noqa: E402
from hgpt_engine import shared                                # noqa: E402
from hgpt_engine.export import export_case                    # noqa: E402
from hgpt_engine.gltf import read_accessor                    # noqa: E402
from hgpt_engine.mobile import compare, compress, points_for_all    # noqa: E402
from hgpt_engine.player import GlbPlayer                      # noqa: E402

node = pytest.mark.skipif(not shutil.which("node"), reason="needs Node")


def glb(j, b):
    s, b = json.dumps(j, separators=(",", ":")).encode(), bytes(b) + b"\0" * (-len(b) % 4)
    s += b" " * (-len(s) % 4)
    return struct.pack("<III", 0x46546C67, 2, 28 + len(s) + len(b)) + struct.pack("<II", len(s), 0x4E4F534A) + s + struct.pack("<II", len(b), 0x004E4942) + b


def write(j, b, i, v):
    """The same file with other numbers in accessor ``i``."""
    a, b = j["accessors"][i], bytearray(b)
    o = j["bufferViews"][a["bufferView"]].get("byteOffset", 0) + a.get("byteOffset", 0)
    x = v.astype(read_accessor(j, bytes(b), i).dtype).tobytes()
    b[o:o + len(x)] = x
    return bytes(b)


def strengths(j, name):
    k = next(i for i, n in enumerate(j["nodes"]) if n.get("name") == name)
    an = j["animations"][0]
    return next(an["samplers"][c["sampler"]]["output"] for c in an["channels"] if c["target"] == {"node": k, "path": "weights"})


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    """A finished exercise whose last shapes belong to the person, and a second exercise of the same person with other strengths."""
    d = tmp_path_factory.mktemp("shared")
    export_case(syn.played_case(d / "pkg"), d / "a.glb")
    j, b = shared.parse((d / "a.glb").read_bytes())
    for m in j["meshes"]:
        if "targetNames" in m.get("extras", {}):
            m["extras"]["targetNames"][-1] = "life_breath"
    (d / "a.glb").write_bytes(glb(j, b))
    i = strengths(j, "skin")
    (d / "b.glb").write_bytes(glb(j, write(j, b, i, read_accessor(j, b, i)[::-1] * 0.5)))
    return d


def test_taken_apart_and_put_together_it_is_the_same_exercise(files):
    person, exercise = shared.split(files / "a.glb", "test person")
    p, e = shared.parse(person)[0], shared.parse(exercise)[0]
    assert "animations" not in p and len(p["skins"]) == 1 and p["asset"]["extras"]["title"] == "test person"
    assert all(shared.shape_names(m) == ["life_breath"] for m in p["meshes"])                                 # his own shapes stay with him ...
    assert all("life_breath" not in s["names"] and s["names"] for s in e["hgpt"]["shapes"].values())          # ... the others belong to the exercise
    assert "skins" not in e and {n["name"] for n in e["nodes"]} == {"HGPT_Dumbbell_R", "HGPT_Dumbbell_R_dumbbell"}
    assert shared.same(files / "a.glb", shared.join(person, exercise)) == {"same": True, "different": []}
    assert len(person) + len(exercise) < 1.05 * (files / "a.glb").stat().st_size


def test_a_changed_number_is_noticed(files):
    j, b = shared.parse((files / "a.glb").read_bytes())
    for i in (strengths(j, "skin"), j["meshes"][0]["primitives"][0]["attributes"]["POSITION"]):
        v = read_accessor(j, b, i).copy()
        v.reshape(-1)[3] += 1e-4
        r = shared.same(files / "a.glb", glb(j, write(j, b, i, v)))
        assert not r["same"] and len(r["different"]) == 1


def test_an_exercise_is_refused_for_another_person(files):
    person, exercise = shared.split(files / "a.glb")
    j, b = shared.parse(person)
    i = j["meshes"][0]["primitives"][0]["attributes"]["POSITION"]
    v = read_accessor(j, b, i).copy()
    v[0] += 0.001
    other = write(j, b, i, v)
    with pytest.raises(ValueError, match="another person"):
        shared.join(glb(j, other), exercise)                     # changed, but still with the old mark
    j["asset"]["extras"]["fingerprint"] = shared.fingerprint(j, other)
    with pytest.raises(ValueError, match="another person"):
        shared.join(glb(j, other), exercise)
    with pytest.raises(ValueError, match="not an exercise"):
        shared.join(person, person)


def older(exercise):
    """The same exercise, made before its person had a breath."""
    j, b = shared.parse(exercise)
    for a in j["animations"]:
        for c in a["channels"]:
            if c["target"]["path"] == "weights":
                s, have = a["samplers"][c["sampler"]], j["hgpt"]["strengths"][c["target"]["name"]]
                v = read_accessor(j, b, s["output"]).reshape(-1, len(have))[:, :-1].astype("<f4")
                b += b"\0" * (-len(b) % 4)
                j["bufferViews"].append({"buffer": 0, "byteOffset": len(b), "byteLength": v.nbytes})
                j["accessors"].append({"bufferView": len(j["bufferViews"]) - 1, "componentType": 5126, "count": v.size, "type": "SCALAR"})
                s["output"], b = len(j["accessors"]) - 1, b + v.tobytes()
                have.pop()
    j["buffers"][0]["byteLength"] = len(b)
    return glb(j, b)


def test_an_exercise_made_before_a_person_learned_to_breathe_still_plays(files):
    person, exercise = shared.split(files / "a.glb")
    (files / "old.glb").write_bytes(shared.join(person, older(exercise)))
    A, B = GlbPlayer(files / "a.glb"), GlbPlayer(files / "old.glb")
    for t in A.times:
        for (i, v), (k, w) in zip(sorted(A.world(t)[1].items()), sorted(B.world(t)[1].items())):
            assert i == k and np.array_equal(v[:-1], w[:-1]) and w[-1] == 0


def test_packing_gives_back_every_byte_and_notices_damage(files):
    for data in (*shared.split(files / "a.glb"), (files / "a.glb").read_bytes()):
        small = shared.pack(data)
        assert len(small) < 0.8 * len(data) and shared.unpack(small) == data and shared.unpack(data) == data
        for at in (40, len(small) // 2, len(small) - 30):
            bad = bytearray(small)
            bad[at] ^= 0x5A
            with pytest.raises(ValueError):
                shared.unpack(bytes(bad))
        with pytest.raises(ValueError):
            shared.unpack(small[:-200])


def test_two_exercises_share_one_person(files, capsys):
    share_model.main([str(files / "out"), "arm", str(files / "a.glb"), str(files / "b.glb")])
    r = json.loads((files / "out/arm.shared.json").read_text())
    assert sorted(f.name for f in (files / "out").iterdir()) == ["a.exercise.hgpk", "arm.person.hgpk", "arm.shared.json", "b.exercise.hgpk"]
    assert r["bytes"]["shared"] < 0.6 * r["bytes"]["finished_files"] and all(x["same_as_the_finished_file"] for x in r["exercises"])
    person = shared.unpack((files / "out/arm.person.hgpk").read_bytes())
    for n in "ab":
        assert shared.same(files / f"{n}.glb", shared.join(person, shared.unpack((files / f"out/{n}.exercise.hgpk").read_bytes())))["same"]


def test_files_of_different_persons_are_not_mixed(files):
    j, b = shared.parse((files / "b.glb").read_bytes())
    i = j["meshes"][0]["primitives"][0]["attributes"]["POSITION"]
    v = read_accessor(j, b, i).copy()
    v[0] += 0.001
    (files / "c.glb").write_bytes(glb(j, write(j, b, i, v)))
    with pytest.raises(SystemExit, match="another person"):
        share_model.main([str(files / "none"), "arm", str(files / "a.glb"), str(files / "c.glb")])
    assert not (files / "none").exists()
    with pytest.raises(ValueError, match="same surface"):
        points_for_all([files / "a.glb", files / "c.glb"], 0.5, light=90, longest=0.2)


def test_phone_copies_of_two_exercises_still_share_one_person(files):
    full = [files / "a.glb", files / "b.glb"]
    need = points_for_all(full, 0.5, light=90, longest=0.2)
    got = []
    for f, q in zip(full, need):
        r = compress(f, files / f"{f.stem}_phone.glb", needed=q)
        assert r["points_left_out"] > 0
        c = compare(f, files / f"{f.stem}_phone.glb", needed=q)
        assert c["position_mm"] < 0.2 and c["between_mm"] < 1.5
        got.append(shared.split(files / f"{f.stem}_phone.glb", "arm")[0])
    assert got[0] == got[1]


@node
def test_the_players_put_together_the_very_same_file(files):
    person, exercise = shared.split(files / "a.glb")
    for name, e in (("now", exercise), ("old", older(exercise))):
        whole = files / f"{name}_py.glb"
        whole.write_bytes(shared.join(person, e))
        for small in (shared.pack, bytes):
            (files / "p.hgpk").write_bytes(small(person))
            (files / "e.hgpk").write_bytes(small(e))
            for more in ((), ("--plain",)):                      # the browser's unpacker, and the players' own for browsers without one
                r = share_model.with_js(files / "p.hgpk", files / "e.hgpk", whole, *more)
                assert r["same"] and r["frames"] == len(GlbPlayer(whole).times), r


@node
def test_the_players_refuse_what_does_not_belong_together(files):
    person, exercise = shared.split(files / "a.glb")
    j, b = shared.parse(person)
    j["asset"]["extras"]["fingerprint"] = "0" * 64
    (files / "other.glb").write_bytes(glb(j, b))
    (files / "e.hgpk").write_bytes(shared.pack(exercise))
    r = share_model.with_js(files / "other.glb", files / "e.hgpk", files / "a.glb")
    assert not r["same"] and "another person" in r["different"][0]
    bad = bytearray(shared.pack(person))
    bad[len(bad) // 2:] = bad[len(bad) // 2:-100]
    (files / "bad.hgpk").write_bytes(bytes(bad))
    for more in ((), ("--plain",)):
        r = share_model.with_js(files / "bad.hgpk", files / "e.hgpk", files / "a.glb", *more)
        assert not r["same"] and "failed" in r["different"][0]


@node
def test_the_app_plug_in_opens_a_person_and_an_exercise(files):
    person, exercise = shared.split(files / "a.glb")
    (files / "p.hgpk").write_bytes(shared.pack(person))
    (files / "e.hgpk").write_bytes(shared.pack(exercise))
    (files / "player.mjs").write_text(build_app_player.module())
    (files / "try.mjs").write_text("""import { hgptOpen } from "./player.mjs"; import { readFileSync } from "fs";
const p = await hgptOpen(readFileSync("p.hgpk")), one = await hgptOpen(p, readFileSync("e.hgpk")), two = await hgptOpen(readFileSync("p.hgpk"), readFileSync("e.hgpk"));
console.log(JSON.stringify({ same: JSON.stringify(one.json) === JSON.stringify(two.json), clips: one.json.animations.length, nodes: one.json.nodes.length, bytes: one.bin.byteLength }));""")
    r = subprocess.run(["node", "try.mjs"], cwd=files, check=True, capture_output=True, text=True, timeout=60)
    o = json.loads(r.stdout)
    assert o["same"] and o["clips"] == 1 and o["nodes"] == len(shared.parse((files / "a.glb").read_bytes())[0]["nodes"])
