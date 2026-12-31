# The rules of movement and shape

Written by `tools/rule_table.py` from `data/rule_register_v1.json`. Status: DRAFT.

Every rule of movement and shape the engine works with. basis: definition = follows from what the thing is; published = a published finding, read from excerpts; assumption = chosen, reason given in the code. sources: records of the evidence register. Rules of other development sessions enter through tools/import_a41.py and are listed here once they were tested.

Not in yet: rules of the female handover package.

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
| Skin and cloth of the waist follow pelvis and spine, not the thighs: round the hip joint the largest share of a thigh falls from all to nothing between two heights, low at the groin, higher at the outside and behind. | assumption | from 60 mm below to 50 mm above the hip joint in front, 100/100 outside, 130/95 behind, 110/10 inside, for a stature of 1.75 m; judged from the place of groin crease, trochanter and pelvic crest, no measured source; needs the solved flesh of the shoulders, because the skin of the trunk is only handed over then | `joints` | `test_joints` |
| Behind a deeply bent knee thigh and calf lie against each other, in a deeply bent hip belly and thigh: neither crosses the plane half-way between them. | assumption | sets in between 25 and 70 degrees of bend; the skin comes to rest within 3 mm of the plane and keeps 1.5 mm and a little more away from the crease; the belly gives way over its whole width; flesh does not bulge out sideways; engineering choices | `joints` | `test_joints` |
| In a squat the shin turns inwards as the knee bends. | published: `kono_2018_shin_turn` | people and set-ups differ widely | `legs` | `test_legs` |
| The common centre of mass of body and weights stays over the feet. | definition: `deleva_1996_segments` | slow movement is assumed | `balance`, `moves` | `test_moves`, `test_body_checks` |
| When both arms go overhead the upper back bends backwards by about 11 degrees, from shoulder height on and in step with the arms. Hips and lower back stay, the face stays level. | published: `edmondston_2012_arm_elevation`, `crosbie_2008_spine_and_arms`, `thoracic_low_elevation_2026`, `thoracic_regions_review` | measured on men without a load; used for women and for a loaded press as well. The rib cage of the rigs is one piece, so a part of the bend shows at the neck. One arm alone: half (assumption) | `upper_back`, `press`, `moves`, `body` | `test_upper_back` |
| At the top of a press the elbow stands over the shoulder seen from the side. Each arm is turned about its length as far as its own elbow needs for that; the forearm and the dumbbell keep their direction. | assumption | at most 3 degrees forward asked for, 6 and 9 checked; engineering values without a measured source | `press` | `test_upper_back` |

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
| The furrow in which the hidden fold between arm and trunk runs out over the back and front of the shoulder is pressed in by the hanging arm. It is released together with the fold; furrows that do not begin at the fold belong to the muscles and stay. New bends of the skin over the shoulder spread over about 14 mm. | assumption | lengths chosen by comparing pictures and the turn of the surface on one male body; 32 mm made lumps in the outline of the chest | `skin_layer` | `test_skin_layer` |
| Skin that is pushed together across the fine lines of the standing model loses them: a shallow line between two muscles pushed to two thirds of its width at full depth would stand up as a cut. A muscle that shortens along its lines keeps them. | assumption | fades from 90 to 55 percent of the width; chosen by comparing pictures on one male body, no measured source | `skin_layer` | `test_skin_layer` |
| Neighbouring poses steady where the skin has slid to, not how deep it lies: its depth follows from the flesh of its own pose. Otherwise a crease that is still closed a few poses earlier is pressed into a pose in which it is open. | assumption | weight 0.5 of the pull of the flesh; chosen by comparing pictures and the time checks on one male body, no measured source | `skin_layer` | `test_skin_layer` |
| A pose whose folded skin still crosses itself is solved again, starting from the way the skin lies in a neighbouring clean pose, one pose after the other. | assumption | only taken over when the crossings get fewer; does not cure every pose: with the arm hanging some of the closed armpit stays tangled | `skin_layer` | `test_skin_layer` |
| Working copies keep every point of the standing model where it was. New points may be added where two surfaces were joined. | definition | – | `hidden_fold`, `standing_checks` | `test_armpit_copy` |
| No crease is sharper than the net can show: where the surface turns by more than 24 to 34 degrees from one point to the next, a player draws a saw edge. A crease the standing model has itself (and 3 degrees more) stays. | assumption | degrees and at most 1 mm of way chosen by comparing pictures on one male body | `skin_rules` | `test_skin_rules` |
| In a fine net the rule for creases sees nothing, for no single edge turns by much. There the turn over some 3 mm counts: ridges and the bottoms of grooves that the movement adds are no tighter than 6.5 mm. Otherwise a beaded bright line shows, as in the groove between the shoulder cap and the upper arm. | assumption | radius, length and at most 3 mm of way chosen by comparing pictures on one male body | `skin_rules` | `test_skin_rules` |
| Where a joint folds the skin tightly (the crook of the elbow), folds finer than two or three points of the net are only notches on the screen. They are averaged out over some 1.5 mm, straight in or out; wider folds stay. Nothing is done while the joint is nearly straight. | assumption | width and range of the joint angle (none at 25, all from 65 degrees) chosen by comparing pictures on one male body with 1.9 mm between the points | `skin_rules` | `test_skin_rules` |
| A movement adds no roughness finer than some 6 mm that neither the standing model nor its references have. | assumption | at most 0.7 mm of way | `skin_rules` | `test_skin_rules` |
| Where single edges are stretched or squeezed too far, the skin slides along its own surface until they are not; the shape stays. It has to come from a wider area: taken from the nearest edges only, the stretch moves into the next centimetre. Both are watched, single edges and patches of one centimetre. | definition | how far it slides is an assumption; the limits of the checks are not touched | `skin_rules`, `mesh_checks` | `test_skin_rules` |
| A correction of some millimetres that belongs to the angle of a joint comes and goes over ten frames or more (at 20 a second). Faster, the light on the skin moves unevenly although the shape is right at every moment. | assumption | seen on one male body: about 5 frames failed the time check, about 12 passed | `skin_rules`, `smooth_checks` | `test_skin_rules`, `test_whole_body_checks` |
| The end of one repetition and the start of the next are a moment like any other: the skin may not change its speed there more than elsewhere. | definition | warning from 2, failure from 3 mm per frame squared, counted at the single worst point | `smooth_checks` | `test_whole_body_checks` |
| Where rebuilt skin was joined to a model, triangles far smaller than their neighbours that crumple are carried as one fixed combination of the skin round them, the same for every moment; a patch is put back if it does not help or makes skin cross. | assumption | 0.35 of the usual area, 40 degrees, 0.6 of the usual edge and 4 mm are engineering choices; the standing model is not changed | `seams` | `test_supports` |

## 9. Clothes

| Rule | Where it comes from | Limits | Code | Tests |
|---|---|---|---|---|
| Clothes give way to the body, never the body to the clothes, and they never hide a fault: the skin under them is checked as well. | definition | – | `garment`, `cloth_checks` | `test_cloth` |
| A garment without bone weights is bound to the skin under it, whatever file it comes from. | definition | – | `dressing` | `test_dressing` |
| Separate pieces of one garment that lie within 4 mm of each other when standing are sewn together there: the seam stretches like the fabric but cannot slide apart. | assumption | 4 mm and the stiffness of the seam (that of the fabric) are engineering choices | `garment` | `test_cloth` |
| Skin is left out under a fitted garment only where cloth lies straight above it in every pose, and only whole triangles that are covered with all three corners. | assumption | more skin than strictly needed stays in the file; it may show through where cloth passes within a millimetre, which clothes.skin_through measures | `garment`, `stage` | `test_cloth` |

## 10. Equipment

| Rule | Where it comes from | Limits | Code | Tests |
|---|---|---|---|---|
| Weights keep their measured size and lie in the hand; they are never moved or resized to make a grip pass. | definition | – | `equipment`, `equipment_checks` | `test_equipment` |
| In a press the weight stands over the elbow: the forearm decides the pose of the arm. | definition | – | `press` | `test_engine` |
| A dumbbell that would run into the body is carried past it: the whole arm swings outward or forward from the shoulder by the smallest angle that clears skin and clothes, building up and fading over about 7 frames; equal poses get equal swings. | assumption | 13 mm margin, at most 25 degrees and 7 frames are engineering choices, not measurements; the press is not touched by it; judged on the skin that follows the bones, so the final check still has to confirm it | `clearance`, `moves` | `test_clearance` |
| An arm that would hang through the side of a broad trunk is carried past it with the same smallest swing: from 60 percent of the upper arm down to the wrist its skin may touch trunk and thighs and press at most 5 mm into them. With one weight held in both hands the elbows go round the trunk while the palms stay on the weight. | assumption | 5 mm and 60 percent are engineering choices; no measured source | `clearance`, `moves` | `test_clearance` |
| A weight held by both hands stands before the person's own breastbone, clear of skin and clothes; each palm lies against the lower rim of its upper head, pressing inward and up, and the fingers close side by side until the skin meets the metal. | assumption | where joints are at ease and how the palm is turned are choices; forces and friction are not computed; the weight leans with the trunk | `two_hands`, `moves` | `test_supports` |

## 11. Body

| Rule | Where it comes from | Limits | Code | Tests |
|---|---|---|---|---|
| Lying, the person's own back decides the position: buttocks and upper back both touch the pad, which gives way by 8 mm; the hips are as far from the feet as the asked bend of the knees allows; the neck lets the head down until it rests. | assumption | the back is not flattened by its weight and shows no extra arch; 8 mm and the 30 degree limit of the neck are choices | `support`, `moves` | `test_supports`, `test_moves` |

## 12. Support

| Rule | Where it comes from | Limits | Code | Tests |
|---|---|---|---|---|
| Long hair that would lie under the head on a bench is laid over the top of the head: turned about its fastening just far enough that it rests on the pad. | assumption | the hair keeps its shape and does not spread on the pad | `support`, `case`, `stage` | `test_supports` |

## 13. Rules that contradicted each other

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
| how far the shoulder joint must rise in a press | male handover package: 25 to 75 mm from bottom to top | engine: 17 and 18 mm; all other limits of the package are met | `ludewig_reynolds_2009_clavicle`, `sahara_2007_clavicle_ac` | movement left as it is: the 25 mm are worked out, not measured, for a press that starts lower; the collarbone's lift lies inside the published range. The missed limit stays reported | open: no measurement of the joint's rise in a dumbbell press was found |
| trunk during a press | male handover package: leans at most 2 degrees | engine: hips and lower back still, upper back bends backwards 9 to 10 degrees | `edmondston_2012_arm_elevation`, `mckean_2015_overhead_press` | engine's rule kept: both studies saw the upper back move, with a normal lower back | decided |
| outward turn of the shoulder blade | press made by hand for the male model (a43, K3v1): about 1 degree | engine: about 1 degree the same way | `mcclure_2001_scapula` | none: people measured without a load turn it out much further (24 degrees on average, with a wide spread); neither movement reaches the average | open: a known gap of both movements |
| sideways bend of the elbow in the male reference | press made by hand for the male model (a43, K3v1): 3 degrees off the plane, by the package's own measure | engine's measure of the same movement: 33 to 56 degrees on the way up, against the elbow axis of the standing model | `vanroy_2005_carrying` | not settled which turn of the upper arm the reference means; the engine's own press bends about one fixed axis by either measure | open: question for the model session |

## 14. What became of every rule of the handover package of the male model (a43)

| Their rule | Result | Our rule | Note |
|---|---|---|---|
| U-CONV-01 | same as ours | `skeleton.isb` | the chest landmarks lie elsewhere (up to 56 mm), so angles against the chest are compared as changes only |
| U-GIRDLE-01 | see the conflicts | `girdle.on_the_ribs` | their curves come from the study that judges our movement; they serve as a second comparison, not as a source |
| U-GIRDLE-02 | same as ours | `skeleton.lengths` | – |
| U-GIRDLE-03 | same as ours | `girdle.on_the_ribs` | – |
| U-GIRDLE-04 | same as ours | `girdle.collarbone` | our press stays inside their range |
| U-GIRDLE-05 | same as ours | `girdle.rhythm` | – |
| U-CONTACT-01 | same as ours | `girdle.on_the_ribs` | their tolerance is 4 mm on lines of points; ours looks at the whole inner face |
| U-ELBOW-01 | same as ours | `elbow.hinge` | measured in different ways, see the conflict |
| U-ELBOW-02 | same as ours | `elbow.axis` | their angle is taken between rig bones, ours between joint centres |
| U-FOREARM-01 | same as ours | `forearm.turn` | – |
| U-WRIST-01 | same as ours | `hand.wrist` | – |
| U-VOLUME-01 | adopted | `flesh.volume` | their girth bands are now a check (shape.girth) |
| U-SKIN-01 | same as ours | `skin.slides` | – |
| U-SKIN-02 | same as ours | `skin.steady` | – |
| U-SKIN-03 | same as ours | `skin.slides` | – |
| U-AXILLA-01 | same as ours | `flesh.armpit` | – |
| U-PEC-01 | same as ours | `flesh.muscles` | – |
| U-DELT-01 | same as ours | `flesh.muscles` | – |
| U-LAT-01 | same as ours | `flesh.muscles` | – |
| U-TRUNK-01 | see the conflicts | `trunk.upper_back` | – |
| U-TIME-01 | same as ours | `skin.steady` | – |
| X-CARRY-01 | same as ours | `elbow.axis` | follows from each skeleton |
| X-BREAST-01 | same as ours | `cloth.gives_way` | – |
| X-SOFT-01 | not adopted | – | no thickness was given; the standing surface of each model decides |
| X-FRAME-01 | same as ours | `skeleton.first` | – |
| X-GIRDLE-01 | same as ours | `girdle.rhythm` | – |
| M-RIG-01 | facts of one model | – | kept in the adapter |
| M-RIG-02 | facts of one model | – | kept in the adapter |
| M-RIG-03 | facts of one model | – | kept in the adapter |
| M-RIG-04 | facts of one model | – | not used: the engine solves the contact itself |
| M-WEIGHT-01 | facts of one model | – | – |
| M-KEYS-01 | not adopted | – | shapes sculpted for this one press |
| M-DEFORM-01 | not adopted | – | smoothing that hides faults |
| M-MESH-01 | facts of one model | – | both sides are solved separately |
| M-MESH-02 | adopted | `flesh.armpit` | the cause of the web; opened on a copy |
| M-CLOTH-01 | facts of one model | – | – |
| M-STAND-01 | facts of one model | – | decision of the owner |
| E-PRESS-01 | not adopted | – | timing of the reference; ours is set in the exercise file |
| E-PRESS-02 | not adopted | – | their lowest pose is deeper than they document themselves |
| E-PRESS-03 | see the conflicts | `girdle.collarbone` | – |
| E-PRESS-04 | same as ours | `hand.power_grip` | – |
| E-PRESS-05 | same as ours | `weight.over_elbow` | – |
| E-PRESS-06 | see the conflicts | `trunk.upper_back` | – |
| E-PRESS-07 | adopted | `girdle.rhythm` | no claim is made outside it |
| E-PRESS-08 | same as ours | `girdle.on_the_ribs` | the same limit is met here |
| T-01 | not adopted | – | a workaround by the package's own words |
| T-02 | not adopted | – | a workaround by the package's own words |
| T-03 | not adopted | – | a workaround by the package's own words |
| T-04 | not adopted | – | a workaround by the package's own words |
| T-05 | not adopted | – | a workaround by the package's own words |
| T-06 | not adopted | – | a workaround by the package's own words |
| T-07 | not adopted | – | a workaround by the package's own words |
| T-08 | not adopted | – | a workaround by the package's own words |
| T-09 | not adopted | – | a workaround by the package's own words |
