# The rules of movement and shape

Written by `tools/rule_table.py` from `data/rule_register_v1.json`. Status: DRAFT.

Every rule of movement and shape the engine works with. basis: definition = follows from what the thing is; published = a published finding, read from excerpts; assumption = chosen, reason given in the code. sources: records of the evidence register. Rules of other development sessions enter through tools/import_a41.py and are listed here once they were tested.

Not in yet: rules of the male development (a41 to a43); rules of the female handover package.

## 1. Skeleton

| Rule | Where it comes from | Limits | Code | Tests |
|---|---|---|---|---|
| The skeleton decides. Flesh, skin, clothes and weights follow it and never move a bone. | definition | – | `exercise`, `stage` | `test_engine`, `test_tissue` |
| Bones keep their length and joints stay together, in every frame and half-way between frames. | definition | only 1 mm is allowed at a joint centre | `arm`, `legs`, `skeleton_checks` | `test_shoulder`, `test_moves` |
| All shoulder, arm and leg angles use the axes and the order of rotation of the International Society of Biomechanics; the left side is mirrored into the right one. | definition | – | `isb` | `test_conventions` |
| Joint centres come from bony landmarks found on the standing body by the same rules for both sexes, not from where a rig happens to start its bones. A rig bone is never moved; the movement is worked out round the true centre. | assumption: `scapula_size`, `cage_dimensions` | about 3 mm of uncertainty | `adapter`, `arm`, `legs` | `test_adapter` |

## 2. Shoulder girdle

| Rule | Where it comes from | Limits | Code | Tests |
|---|---|---|---|---|
| Going up, the arm turns 2.3 degrees in the shoulder joint for every degree the shoulder blade turns up. | published: `braman_2009_rhythm` | free reaching without a weight | `girdle` | `test_shoulder` |
| A hanging arm starts almost without the blade; its share grows over the first 30 degrees. | published: `inman_1944_setting_phase` | second-hand; the form of the soft start is an assumption | `girdle` | `test_moves` |
| Towards the raised arm the collarbone goes back 15, up 8 and rolls back 30 degrees. | published: `ludewig_reynolds_2009_clavicle` | second-hand quotation | `girdle` | `test_shoulder` |
| The whole inner face of the blade keeps its standing distance from an inner rib cage. Tipping back and turning out are not prescribed; they follow from this. | definition: `cage_dimensions`, `scapula_size`, `scapula_rest_posture` | the rib cage is built from published sizes and the model's own chest, not from a scan | `thorax`, `contact`, `girdle` | `test_shoulder` |
| No extra lifting of the shoulder for a heavy weight; the option exists and is off. | published: `eldridge_2024_load` | studies disagree and none measured a dumbbell press | `girdle` | `test_shoulder` |

## 3. Muscles

| Rule | Where it comes from | Limits | Code | Tests |
|---|---|---|---|---|
| Muscle lines run round ribs, blade and upper arm, never through them. | definition | – | `muscle_layer` | `test_muscles` |

## 4. Elbow and forearm

| Rule | Where it comes from | Limits | Code | Tests |
|---|---|---|---|---|
| The elbow is a hinge: it bends about one axis that is fixed in the upper arm and never sideways. | definition | a living elbow allows a degree or two | `arm` | `test_engine` |
| The axis lies 28.6 mm in front of the back of the ulna at 1.77 m stature, plus 5 mm of skin. | published: `dry_ulnae`, `murray_2000_triceps_arm` | the skin's 5 mm are an assumption; a joint within 8 mm of this is left alone | `adapter` | `test_adapter` |
| The turn of the forearm is spread evenly along its length. | assumption | the two bones of the forearm are not modelled singly | `carrier` | `test_forearm_turn` |

## 5. Hand

| Rule | Where it comes from | Limits | Code | Tests |
|---|---|---|---|---|
| The fingers close round the handle until their flesh stops them; every joint stays inside its range, the thumb lies across the fingers. | published: `shimawaki_2019`, `hand_proportions_2010` | how far flesh gives way is an assumption | `grip`, `finger_chain`, `thumb_base` | `test_grip`, `test_finger_chain`, `test_thumb_base` |
| The wrist is bent back a little and stays straight sideways; the handle finds its slant in the palm. | assumption: `forearm_wrist_range` | – | `grip`, `arm` | `test_grip` |

## 6. Legs and trunk

| Rule | Where it comes from | Limits | Code | Tests |
|---|---|---|---|---|
| Feet that stand stay flat and still; hips and knees follow from the depth of the movement. | definition | – | `body`, `legs` | `test_legs`, `test_moves` |
| The knee turns about an axis at the lower part of the kneecap, not where the rig starts its shin bone. | published: `knee_axis_mri` | derived with 8 to 10 mm of uncertainty | `legs`, `joints` | `test_legs` |
| In a squat the shin turns inwards as the knee bends. | published: `kono_2018_shin_turn` | people and set-ups differ widely | `legs` | `test_legs` |
| The common centre of mass of body and weights stays over the feet. | definition: `deleva_1996_segments` | slow movement is assumed | `balance`, `moves` | `test_moves`, `test_body_checks` |
| When both arms go overhead the upper back bends backwards by about 11 degrees, from shoulder height on and in step with the arms. Hips and lower back stay, the face stays level. | published: `edmondston_2012_arm_elevation`, `crosbie_2008_spine_and_arms`, `thoracic_low_elevation_2026`, `thoracic_regions_review` | measured on men without a load; used for women and for a loaded press as well. The rib cage of the rigs is one piece, so a part of the bend shows at the neck. One arm alone: half (assumption) | `upper_back`, `press`, `moves`, `body` | `test_upper_back` |

## 7. Flesh

| Rule | Where it comes from | Limits | Code | Tests |
|---|---|---|---|---|
| Flesh is an elastic solid between bones and skin: it bulges where it is pressed and keeps its volume. | definition | one stiffness for all people | `lattice`, `tissue` | `test_tissue` |
| A muscle grows thick when it shortens and thin when it is stretched, along its own path. Length is not activation. | definition: `ackland_2008_lever_arms` | the activity of muscles was not measured | `muscle_layer`, `tissue` | `test_muscles`, `test_tissue` |
| Arm and chest are separate up to the roof of the armpit, 0.063 of the stature below the top of the shoulder. Models that join them lower get a hidden pocket there; nothing changes on the standing surface. | published: `ansur2_armpit_height` | a figure for men, also used for women | `hidden_fold`, `axilla` | `test_armpit_copy`, `test_axilla` |

## 8. Skin

| Rule | Where it comes from | Limits | Code | Tests |
|---|---|---|---|---|
| Skin slides over flesh, bends no sharper than it can, and never passes through itself. | definition | sliding ranges are assumptions | `skin_layer` | `test_skin_layer` |
| Skin of the trunk follows the trunk, not the shoulder blade or the arm. | assumption | – | `carrier` | `test_forearm_turn`, `test_blender` |
| Flesh and skin move evenly from frame to frame; the evening-out never moves a bone. | assumption | – | `timeline`, `skin_layer` | `test_timeline`, `test_skin_layer` |
| Working copies keep every point of the standing model where it was. New points may be added where two surfaces were joined. | definition | – | `hidden_fold`, `standing_checks` | `test_armpit_copy` |

## 9. Clothes

| Rule | Where it comes from | Limits | Code | Tests |
|---|---|---|---|---|
| Clothes give way to the body, never the body to the clothes, and they never hide a fault: the skin under them is checked as well. | definition | – | `garment`, `cloth_checks` | `test_cloth` |
| A garment without bone weights is bound to the skin under it, whatever file it comes from. | definition | – | `dressing` | `test_dressing` |

## 10. Equipment

| Rule | Where it comes from | Limits | Code | Tests |
|---|---|---|---|---|
| Weights keep their measured size and lie in the hand; they are never moved or resized to make a grip pass. | definition | – | `equipment`, `equipment_checks` | `test_equipment` |
| In a press the weight stands over the elbow: the forearm decides the pose of the arm. | definition | – | `press` | `test_engine` |

## 11. Rules that contradicted each other

Decided by evidence and by the same measurement on both movements. What is only a matter of technique stays open for the owner.

| About | One side | The other side | Evidence | Decision | Status |
|---|---|---|---|---|---|
| tipping of the shoulder blade at the top | press made by hand for the female model (r78, same movement in r79 and r80): 14 degrees forwards | engine: 29 degrees backwards | `mcclure_2001_scapula` | engine's rule kept: living people tip it backwards (4 to 50 degrees at this height of the arm) | decided |
| upward turn of the shoulder blade at the top | press made by hand for the female model (r78, same movement in r79 and r80): 23 degrees, none at all until a quarter of the lift | engine: 38 degrees, from the start | `mcclure_2001_scapula`, `braman_2009_rhythm` | engine's rule kept: the published range is 36 to 54 degrees | decided |
| height of the shoulder joint at the top | press made by hand for the female model (r78, same movement in r79 and r80): 55 mm against the chest, collarbone up 18 degrees | engine: 27 mm against the chest, collarbone up 6 degrees | `ludewig_reynolds_2009_clavicle` | engine's rule kept: the collarbone's published range ends at 16 degrees, and the owner found raised shoulders unnatural on this model | decided |
| sideways bend of the elbow | press made by hand for the female model (r78, same movement in r79 and r80): 13 degrees between bottom and top | engine: none | `vanroy_2005_carrying` | engine's rule kept: a hinge does not bend sideways | decided |
| movement of the upper back | press made by hand for the female model (r78, same movement in r79 and r80): leans back 2 to 3 degrees all the time, no further at the top | engine, press up to version 3: none | `edmondston_2012_arm_elevation`, `mckean_2015_overhead_press` | both corrected: from version 4 the upper back bends backwards with the raised arms, as in people | decided |
| distance of the weights from the middle at the top | press made by hand for the female model (r78, same movement in r79 and r80): 300 mm, arms open like a V | engine: 187 mm, forearms almost upright | none found | a question of technique, set in the exercise file; the engine's press is the common one with weights over the shoulders. The owner may choose otherwise | open: technique, for the owner |
| direction of the handles seen from above | press made by hand for the female model (r78, same movement in r79 and r80): straight across | engine: 20 degrees turned, thumb end back | none found | a question of technique, set in the exercise file | open: technique, for the owner |
| tempo of lowering | press made by hand for the female model (r78, same movement in r79 and r80): 1.5 seconds | engine: 1.05 seconds, as fast as lifting | none found | a question of technique, set in the exercise file | open: technique, for the owner |
