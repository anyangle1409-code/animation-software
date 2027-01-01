# One file per person, one small file per exercise

A finished exercise file holds a whole person: skin, clothes, hair, skeleton, pictures. For one exercise that is simple and right. For a library it would mean loading and storing
the same person again with every exercise. `hgpt_engine/shared.py` therefore takes a finished file apart, **without changing a number**:

| File | Holds | Belongs to |
| --- | --- | --- |
| `NAME.person.hgpk` | the standing person: surfaces, skeleton, bone weights, pictures, and the person's own shapes (lids, breath, lift of the chest, hair; names beginning with `life_`) | the person, once |
| `EXERCISE.exercise.hgpk` | bone curves by the **name** of the bone, the shapes the surface needs in this exercise by the **name** of the surface, strengths of all shapes over time, equipment | one exercise of this person |

The two are put together again in the app. The result is the finished file: same triangles, same numbers, same picture. This is proved for every file when it is made
(`tools/share_model.py`), not assumed.

## Making them

    python3 tools/phone_copy.py FULL_1.glb PHONE_1.glb FULL_2.glb PHONE_2.glb --picture 2048 --thin .1 --light 4
    python3 tools/share_model.py OUT_DIR PERSON_NAME PHONE_1.glb PHONE_2.glb --check-js

The first step is the phone copy as before. Given several exercises of one person it keeps the **same points** in all of them: a point is left out only if no exercise needs it
(`mobile.points_for_all`). The second step writes the person once and every exercise by itself. It refuses files that do not hold exactly the same person and says what differs.
Without the first step the same is done with files of full quality.

Before that, two things have to be the same in all exercises of a person, because they are part of the person: the **signs of life** (`tools/add_life.py … --shapes FILE`, made once with
the first exercise) and the **set of skin that is left out under the clothes** (`garments.hide` of the package and the covered triangles of the play case).

## What ties an exercise to a person

An exercise names its person by a **fingerprint** over points, triangles, bone weights and the standing skeleton. It is refused for any other.

- **Free to change, every exercise stays valid:** pictures (skin, clothes), colours, and the person's own shapes: a better blink, a deeper breath. An exercise made before the
  person had a shape simply leaves it at rest.
- **Needs new exercise files:** anything that moves, adds or removes a point of the standing person, its skeleton or its weights. That is a new version of the person; its exercises are
  exported again from their saved sources.

**The bone weights belong to the person, not to the exercise.** They were fitted to the first exercise (at most four bones per point). Every further exercise must be built with
exactly these weights (`tools/build_runtime.py --weights FILE`); what they do not reach is taken up by the shapes of that exercise. If later a set of several exercises shows that other weights
would make all files smaller, that is a new version of the person, decided once for the whole library.

## Smaller without loss

`.hgpk` is the same data packed: every stretch of numbers is written in the one of three ways that packs best (as it is, bytes sorted by their place, or the same after taking the
difference to the point before), then deflated. Unpacked, every byte is the same again; a checksum proves it. Browsers unpack it with their built-in `DecompressionStream`; for
those without one the loader brings its own unpacker. Nothing is loaded from outside.

## In the app and in the viewer

`viewer/src/shared.js` is the counterpart in the players: `open` (unpack), `join`, `glb` (an ordinary file for any other player). The app plug-in exports

    hgptOpen(person)             // once; keep it in memory
    hgptOpen(person, exercise)   // what hgptRenderer takes as bytes

`hgptRenderer` itself and the contract with the app are unchanged, and it still takes whole files. The viewer opens a person and an exercise when both files are chosen together.
The fingerprint is calculated anew when the files are made and by the Python side; the players only compare the two marks. The app should go on checking the SHA-256 of every downloaded file.

## Limits

- One exercise is joined with one person at a time; cross-fading from one exercise to the next would need both sets of shapes at once. Not built.
- An exercise does not fit another person. Man and woman have their own exercise files, because their surfaces and their movement differ.
- The clip used to prove that two clips share one person is a plain standing clip (breathing and blinking). It is a technical proof, not an addition to the exercise library.

`tests/test_shared.py` checks all of this on an artificial arm, with the players' own loader too.
