# How a model gets into the engine

The same steps for a man and a woman, for a first import and for a later version of a model that is already in use. Nothing here changes the source file.

| Step | Command | Result |
|---|---|---|
| 1 Read the model | `extract_model_blender.py -- MODEL.blend PACKAGE --name NAME` | a **package**: bones, skin weights, shapes, drivers, meshes, fingerprint of the file (private) |
| 2 Describe it | copy the nearest file of `adapters/` and fill it in | an **adapter**: what is special about this model, no coordinates (public) |
| 3 Record how Blender shows it standing | `record_animation_blender.py -- MODEL.blend FOLDER --frames 1-1` | the standing surface with every modifier (private) |
| 4 **Entry check** | `check_model.py PACKAGE ADAPTER OUT.md --source MODEL.blend --shown FOLDER [--against OLD_PACKAGE]` | yes / look / no to every question of section 2 |
| 5a Later version, same bones | `carry_calibration.py KNOWN_PROFILE PACKAGE ADAPTER OUT` | the known landmarks taken over unchanged; refused when a bone has moved (instead of step 5) |
| 5 Find the landmarks | `build_adapter.py PACKAGE ADAPTER OUT --rules v4`, then `add_leg_landmarks.py` | a **profile**: joint centres, bony points and axes, each with the rule it was found by (private) |
| 6 Entry check again, with `--profile` | as step 4 | also asks whether the landmarks lie at a believable depth |
| 7 Working copy, only if needed | `adapt_copy.py`, `dress_copy.py` | a copy with a pocket in the armpit, corrected wrists or thumbs, fingers parted down to the web (`--fingers yes`), other clothes; every point of the original keeps its place and number |
| 8 Movement, flesh, clothes, checks, export | `generate_motion.py`, `solve_tissue.py`, `fit_garments.py`, `verify.py`, `build_runtime.py`, `export_glb.py` | see `ARCHITECTURE.md` |

An animation made by hand comes in through its own door: `record_animation_blender.py`, then `import_reference.py`. It becomes a *reference*. It can be measured and compared; every tool that makes a movement
or a file for playing refuses it (`hgpt_engine/reference_clip.py`).

Clothes whose cut or thickness comes from modifiers are read with `--as-shown MESH`: standing, exactly as Blender shows them.

## 1. What the engine asks of a model

- one skeleton and one body skin; clothes, hair and shoes as meshes of their own. A garment without bone weights is no problem, `dress_copy.py` binds it to the skin;
- the bones `root, pelvis, spine_01, spine_02, spine_03, neck, head` and on both sides `clavicle, scapula, upperarm, forearm, hand, metacarpal_*, index/middle/ring/pinky/thumb_01–03, thigh, shin, foot, toe`, hanging together in that order.
  More bones are welcome; the adapter has to say who moves them;
- a relaxed standing pose with hanging arms. It need not be symmetrical;
- any scale, any direction: they are checked, not guessed. The two models in use stand in metres, look along −Y and have +Z up;
- any name for the sides. In both models `_l` is the character's **own right**. The adapter states it once and the check compares it with the place of the bones.

What it does not ask for: a pose library, corrective shapes, textures or an animation. Where a model brings corrective shapes, the adapter says in which poses they were made to act.

## 2. The questions of the entry check

| Question | "No" stops the work | Why it is asked |
|---|---|---|
| Is it the file the adapter was written for? | | a later version may have other shapes and helpers |
| Was the package made from this file? | yes | otherwise everything after it describes another model |
| Do rig or meshes carry a scale or turn of their own? | | |
| As tall as an adult, in metres? Feet at height zero? | yes | centimetres, another scale |
| Is every bone there, do they hang together? | yes | |
| Is right the model's own right? Does it look forward? | yes | swapped sides are the most common silent mistake |
| Are right and left limbs equally long, are limbs as long as those of most people? | | reported only: proportions are the owner's decision |
| Is every point carried by a bone, and by one that is near? | yes, for the body | points that stay behind or follow the wrong limb |
| Is the skin whole, no part inside out, nothing passing through itself while standing? | | faults that were there before any movement must not be blamed on the movement |
| Are neighbouring fingers separate down to the web? | yes, beyond 25 mm | generated hands often have fingers melted together; they cannot close round a handle one by one |
| Is it decided for every bone who moves it? Are all modifiers known? | yes, for bones | two owners of one bone, or none, was the main fault of v0.2 |
| Does the engine stand the model the way its own file shows it? | | modifiers and switched-on shapes can change the standing model |
| Do landmarks lie at a believable depth? | | |
| *With an older version:* same bones in the same places, same skin, same weights? | yes, for bones | stored movements stay valid only while the bones are the same |

## 3. The two models in use

| | Man 07c | Woman r78 |
|---|---|---|
| Answers | 19 yes | 41 yes, 12 to look at, none "no" |
| Stands in the engine as in Blender | yes, within 0.0002 mm | **no: up to 37.6 mm**, 8,842 of 50,090 points by more than 1 mm. With the file's own modifiers the shoulders stand higher and the waist is narrower |
| Passes through itself while standing | no | 77 places on the body after the repair of the thumbs; hems, shoes and ponytail as well |
| Landmarks | all at a believable depth | shoulder joints only 25 and 26 mm under the skin (at least 28 expected) |

The engine works with the woman's skin **without** those modifiers. Which of the two standing surfaces is the approved one is the owner's decision; the engine can take either.

Code: `hgpt_engine/model_check.py`. Tests: `tests/test_model_check.py` puts each mistake into a sound model by hand and asks whether the question meant for it finds it.
