# Engine v0.4: how it is built

This engine turns a written exercise and a rigged character into a finished, checked, playable exercise. It is our own code (Python and plain JavaScript).
It is separate from the Home Gym PT application and does not touch it. **Everything it produces is DRAFT until the owner approves it.**

Other documents: `LANDMARKS_AND_ADAPTERS.md`, `SCAPULAR_CONTACT.md`, `ELBOW_AND_PRESS.md`, `MUSCLES_AND_SKIN.md`, `LAYERS_AND_STRETCH.md`, `SMOOTHING_STUDY.md`, `SHADING.md`, `EVIDENCE.md`,
`A41_IMPORT.md`, `MODEL_INTERFACE.md` (what a new model must bring), `RULES.md` (every rule and where it is kept), `PORTABILITY.md`, `COMPARISON_V02_V03.md`, `LIMITATIONS.md`, `REQUEST_V03.md` (the request, point by point).

## 1. The path from an exercise to a phone

```
 model.blend ──(read once)──► model package ──► entry check ──► (repaired copy) ──► calibration ──┐
                                                                    model adapter ────────────────┤
 exercise.json ──► generate (arms, legs, upper back, balance, grip) ──► motion ───────────────────┤
                                                              ┌───────────────────────────────────┘
                                                              ▼
        rig skin ─► solved flesh ─► solved skin ─► hand skin ─► clothes ─► PLAYED FORM ─► .glb ─► viewer / app
                                                                              │             │         │
                                                              full check ◄────┘   export ◄──┘         │
                                                                                  check   ◄───────────┘
                                                                        Blender copy as independent witness
```

What is checked is always the **played form**: four bones per vertex and a few shapes with one curve each, exactly what a phone would show. Not the richer surface it was made from.

| Step | Tool | Result |
|---|---|---|
| 1 | `extract_model_blender` | model package: bones, meshes, weights, shapes, drivers, constraints as plain arrays |
| 1a | `check_model` | 44 questions to a model that was handed over: file, bones, sides, weights, surface, fingers, fit to the rig. No model goes on without it |
| 1b | `adapt_copy` | only where the standing model cannot carry the movement: an experimental copy with a real fold between arm and trunk, and fingers that are joined parted. The points of the source do not move |
| 2 | `build_adapter`, `add_leg_landmarks`, `carry_calibration` | landmarks, rib cage and joint offsets measured on this model; or carried over from another version of the same skeleton after proving it is the same |
| 3 | `generate_motion` | joint turns, dumbbell path, grip |
| 4 | `solve_tissue` | flesh and skin of each shoulder and arm, one solution per different pose |
| 5 | `build_runtime --only BODY` | the skin as a phone plays it |
| 6 | `fit_garments`, `build_runtime --only OTHERS` | clothes fitted to the skin that is really played |
| 7 | `verify` | every check on every frame |
| 8 | `export_glb`, `check_export` | the file; and proof that file, viewer and Blender show the same |
| 9 | `export_inspection`, `build_viewer` | everything the viewer needs to look inside |
| 10 | `compare_versions` | tables that set versions side by side, written straight from their reports |

A *case* (`case.py`) is a small private file that names one model, one version and one motion. Every tool from step 5 on takes a case, so two versions can only differ in their data, never in how they are measured or drawn.

## 2. Parts and responsibilities

| Part | Modules | Knows nothing about |
|---|---|---|
| Exercise generation | `press`, `exercise`, `moves`, `clearance`, `equipment`, `a41` | meshes, skin |
| Anatomical solving | `skeleton`, `adapter`, `thorax`, `girdle`, `arm`, `isb`, `ownership`, `muscle_layer`, `joints`, `body`, `legs`, `balance`, `upper_back` | the exercise, the skin |
| Model preparation | `model_check`, `hidden_fold`, `finger_webs`, `finger_chain`, `thumb_base`, `wrist_weights`, `dressing` | the exercise |
| Deformation solving | `lattice`, `tissue`, `skin_layer`, `hand_tissue`, `grip`, `garment`, `repair`, `layers`, `timeline`, `runtime` | which exercise it is |
| Deformation evaluation | `deform`, `stage`, `case`, `meshops`, `regions`, `diagnosis`, `axilla`, `correctives`, `smoothing`, `solids` | how the surface was made |
| Verification | `coverage`, `checks`, `parallel`, `skeleton_checks`, `muscle_checks`, `reference`, `mesh_checks`, `cloth_checks`, `equipment_checks`, `export_checks`, `body_checks`, `shape_checks`, `transfer_checks`, `smooth_checks`, `standing_checks`, `hand_checks`, `moments`, `replay`, `causes`, `uncertainty`, `check_register` | how the movement was made |
| Comparison with a finished animation | `reference_clip`, `reference_compare` | how the engine makes a movement |
| Export | `gltf`, `export`, `inspection`, `joint_graphs` | – |
| Playback | `player` (numpy), `viewer/src` (JavaScript, WebGL 2) | – |

`tools/dependency_map.py` writes this list with the packages every part needs, straight from the source code, and a test keeps it true (`PORTABILITY.md`).

## 3. Rules the code keeps

**One owner per bone.** `ownership.py` sorts every bone of a model into: moved by the engine; moved by the engine as a follower; moved by the model's own rule; not moved. Every movement is applied exactly once,
and a test proves that a doubled shoulder-blade movement is found. No bone that carries skin may be left out of a check without being listed.

**Anatomy is not the rig.** Joint centres, axes and landmarks are described independently of where the rig has its bones (`LANDMARKS_AND_ADAPTERS.md`).

**Nothing about one model in the general code.** Whatever is special about a character is in `adapters/<model>.json` or in its private calibration. No vertex numbers appear in the engine.

**The standing model is sacred.** Every layer that changes skin is exactly zero in the standing pose, and that is measured, not assumed.

**The judge never sees the guide.** The movement is made from one set of sources and judged by another. Both roles are recorded in `data/evidence_v1.json` to `evidence_v4.json`, and a table can be used as one or the other, never as both.

**Say what was looked at.** Every check carries its coverage: frames, half-frames, vertices, triangles, layers, both repetitions. Only two modes exist.
*Full* means all 160 frames, both repetitions, all four phases, the last frame, the change between the repetitions and every moment half-way between two frames. *Fast* is labelled **sampled and incomplete** in every row.
A full check may measure two frames once only when their surfaces are proven identical; the report says so.

**Limits are not moved.** Limits that rest on our own judgement are marked provisional. A result that fails stays a failure.

## 4. Status of a result

`DRAFT` → `SKELETON_VERIFIED` → `MESH_VERIFIED` → `EXPORT_VERIFIED` → `REVIEW_CANDIDATE` → `APPROVED`

Every tool writes `DRAFT` on whatever it makes, because failures are still open and because only the owner decides. The levels in between describe what a result without failures would have earned.
**`APPROVED` can only be set by the owner**, in `APPROVALS.md`; no tool writes to that file.

## 5. Adding things

- **Another exercise:** write a definition (`hgpt.exercise/3`: key poses, timing, equipment) and choose how each part of the body behaves:

  | Part | Ways it can move |
  |---|---|
  | arms | `trunk` (angles seen from the chest), `room` (seen from the room, for a leaning or lying trunk), `forearm` (the forearm leads, for presses). In `room`, a key pose may name the forearm (`lean_in`, `lean_forward`, `flare`) instead of the upper arm: the weight is then balanced over the elbow, as in every press |
  | legs | `fixed`, `planted` (feet stay on the floor, knees and hips are solved, weight stays over the feet) |
  | support | none, or a flat bench: the person lies on their own back, feet stay on the floor, no balance to solve (`support`) |
  | hold | one dumbbell in each hand, or one in both hands before the chest (`two_hands`) |
  | timing | led by the hand or by the hips |
  | upper back | `still`, `with_arms` (straightens as the arms go up) |

  The press, biceps curl, lateral raise, bent-over row, bench press, squat, goblet squat and Romanian deadlift are all written this way; none has its own generator. Flesh, skin, clothes, checks, export and viewer do not change.
- **Another character:** `MODEL_INTERFACE.md`. Run step 1 and the entry check first; look at the landmarks in the viewer before going on.
- **A finished animation to compare with:** `record_animation_blender` and `import_reference` turn it into a case marked as a reference. It is measured with the same checks. It is never read by anything that makes a movement.
- **Another dumbbell:** give its measured handle radius, clear length, head length and head radius. The grip is solved again for that handle; the dumbbell is never resized to fit the hand.

## 6. How a surface is built up (v0.4)

| Order | Layer | Where | What it may change |
|---|---|---|---|
| 1 | rig skin with the model's own shapes | `deform`, `stage` | everything, by the bones |
| 2 | carrier: the turn of the forearm and the bend of the legs spread evenly over the skin; skin on the ribs rides with the chest | `joints`, `stage` | forearm, legs, trunk |
| 3 | flesh: 27 muscle paths on each side, volume kept, gliding surfaces, contact with bone | `muscle_layer`, `lattice`, `tissue` | shoulder, armpit, upper arm, upper forearm |
| 4 | skin sliding over that flesh, with the two walls of the armpit as separate sheets | `skin_layer`, `hidden_fold` | the same area, fading out at its border |
| 4b | crumpled slivers along seams of rebuilt skin carried evenly | `seams` | a few points of the seam |
| 5 | even in time: every pose is solved a second time, held near its own smoothed path | `timeline` | the same area |
| 6 | closed hand | `grip`, `hand_tissue` | hand only |
| 7 | clothes give way to the body, never the other way round | `garment` | clothes only |

Every layer can be left out by itself, and `diagnose_layers` says which one a stretch comes from. How hard a muscle works is not modelled: the engine knows lengths and volumes, not effort.

## 7. Tests

`python3 tools/run_tests.py` runs all files at the same time (two to three minutes on four free cores). The rule for tests: an instrument is first tried on something whose answer is known, and every check must find a fault that was planted on purpose,
among them a fault in a single frame that looking at every fourth frame would miss.

The 24 tests of v0.2 (`tests/test_engine.py`) and all 310 of v0.3 are kept and run with the others. The 18 faults the owner listed for v0.3:

| Fault asked for | A sound example passes | The fault is planted and found |
|---|---|---|
| incomplete frame coverage | `test_mesh_checks::test_unchanged_surface_passes_with_complete_coverage` | `test_mesh_checks::test_defect_in_a_frame_the_old_sampling_skipped`, `test_export::test_sampled_mode_says_so_and_misses_what_it_did_not_look_at` |
| faults between two looked-at frames | `test_mesh_checks::test_unchanged_surface_passes_with_complete_coverage` | `test_mesh_checks::test_defect_between_two_frames`, `test_axilla::test_a_hollow_that_pops_between_two_frames_is_found`, `test_equipment::test_a_finger_in_the_metal_is_found_in_one_unsampled_frame` |
| points matched in the wrong order | `test_export::test_the_untouched_file_passes_everywhere` | `test_meshops::test_reordered_vertices_do_not_pass_as_a_pose`, `test_export::test_vertices_in_another_order_are_found`, `test_mesh_checks::test_shuffled_vertices_do_not_pass_as_deformation` |
| shoulder-blade movement applied twice | `test_deform::test_helper_bone_follows_its_driver_once` | `test_shoulder::test_shoulder_blade_motion_applied_twice_or_not_at_all_is_detected` |
| landmarks in the wrong place | `test_adapter::test_landmark_check_flags_points_outside_or_too_deep` | `test_adapter::test_landmark_check_flags_points_outside_or_too_deep`, `test_adapter::test_v02_landmark_errors_would_be_detected_by_size` |
| shoulder blade in or off the ribs | `test_shoulder::test_contact_keeps_the_whole_costal_surface_on_the_ribs` | `test_shoulder::test_invalid_scapular_contact_is_reported` |
| corrective shapes that switch on wrongly | `test_correctives::test_exactly_one_at_its_own_pose_and_nothing_when_standing` | `test_correctives::test_planted_faults_of_a_rig_are_found`, `test_correctives::test_one_raised_arm_that_moves_the_other_side_is_found` |
| movement that leaks into the standing pose | `test_mesh_checks::test_standing_pose_leak_is_found` | `test_mesh_checks::test_standing_pose_leak_is_found` |
| extreme stretch | `test_meshops::test_rigid_motion_has_no_strain` | `test_mesh_checks::test_known_stretch_is_measured_correctly`, `test_meshops::test_single_stretched_strip_is_localised` |
| extreme squeeze | `test_meshops::test_rigid_motion_has_no_strain` | `test_mesh_checks::test_known_squeezing_is_measured_correctly` |
| armpit folds that are not possible | `test_axilla::test_natural_hollow_passes_every_limit`, `test_axilla::test_whole_check_passes_a_sound_armpit` | `test_axilla::test_fold_that_breaks_off_is_found`, `test_axilla::test_filled_in_armpit_has_no_hollow`, `test_axilla::test_sharp_v_is_a_pinch` |
| muscles drawn through bone | `test_muscles::test_the_check_passes_the_real_muscle_file_and_states_what_it_looked_at` | `test_muscles::test_a_muscle_drawn_through_the_joint_is_found`, `test_muscles::test_a_line_that_slips_over_the_joint_in_one_half_frame_is_found` |
| hand in the handle | `test_equipment::test_a_closed_hand_on_the_handle_passes` | `test_equipment::test_a_finger_in_the_metal_is_found_in_one_unsampled_frame`, `test_equipment::test_metal_between_the_skin_points_is_found_at_the_hand_and_at_the_body` |
| hand in the weights | `test_equipment::test_a_closed_hand_on_the_handle_passes` | `test_equipment::test_hand_in_the_head_and_body_in_the_head_are_told_apart` |
| fingers in each other | `test_grip::test_skin_of_the_closed_hand_lies_on_the_handle_and_not_in_itself`, `test_grip::test_a_finger_inside_its_neighbour_is_found` | `test_grip::test_a_finger_inside_its_neighbour_is_found` |
| wrong surface directions | `test_export::test_the_untouched_file_passes_everywhere`, `test_shading::test_the_exporter_writes_smooth_directions_although_the_source_is_stored_flat` | `test_export::test_wrong_surface_directions_are_found_although_the_shape_is_right`, `test_shading::test_facets_are_seen_as_jumps_in_brightness` |
| wrong blending between shapes | `test_viewer::test_the_viewer_shows_what_the_engine_meant_between_frames_too` | `test_export::test_a_wrong_rule_between_the_frames_is_found_by_the_half_frames_only`, `test_viewer::test_a_viewer_that_jumps_from_frame_to_frame_is_caught` |
| overhead pose cut off by the camera | `test_viewer::test_nothing_is_cropped_and_nothing_leaves_the_device` | `test_viewer::test_a_camera_that_stands_too_close_is_caught` |

Where both columns name the same test, it contains both examples. `tests/test_portability.py` checks that every test named in the documents exists.
