# Engine v0.3: how it is built

This engine turns a written exercise and a rigged character into a finished, checked, playable exercise. It is our own code (Python and plain JavaScript).
It is separate from the Home Gym PT application and does not touch it. **Everything it produces is DRAFT until the owner approves it.**

Other documents: `LANDMARKS_AND_ADAPTERS.md`, `SCAPULAR_CONTACT.md`, `ELBOW_AND_PRESS.md`, `MUSCLES_AND_SKIN.md`, `LAYERS_AND_STRETCH.md`, `SMOOTHING_STUDY.md`, `SHADING.md`, `EVIDENCE.md`,
`A41_IMPORT.md`, `PORTABILITY.md`, `COMPARISON_V02_V03.md`, `LIMITATIONS.md`.

## 1. The path from an exercise to a phone

```
 model.blend ──(read once)──► model package ──► calibration ──┐
                                model adapter ────────────────┤
 exercise.json ──► generate ──► motion ───────────────────────┤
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
| 2 | `build_adapter` | landmarks, rib cage and joint offsets measured on this model |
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
| Exercise generation | `press`, `exercise`, `equipment`, `a41` | meshes, skin |
| Anatomical solving | `skeleton`, `adapter`, `thorax`, `girdle`, `arm`, `isb`, `ownership`, `muscle_layer` | the exercise, the skin |
| Deformation solving | `lattice`, `tissue`, `skin_layer`, `hand_tissue`, `grip`, `garment`, `repair`, `layers`, `runtime` | which exercise it is |
| Deformation evaluation | `deform`, `stage`, `case`, `meshops`, `regions`, `diagnosis`, `axilla`, `correctives`, `smoothing`, `solids` | how the surface was made |
| Verification | `coverage`, `checks`, `parallel`, `skeleton_checks`, `muscle_checks`, `reference`, `mesh_checks`, `cloth_checks`, `equipment_checks`, `export_checks` | how the movement was made |
| Export | `gltf`, `export`, `inspection` | – |
| Playback | `player` (numpy), `viewer/src` (JavaScript, WebGL 2) | – |

`tools/dependency_map.py` writes this list with the packages every part needs, straight from the source code, and a test keeps it true (`PORTABILITY.md`).

## 3. Rules the code keeps

**One owner per bone.** `ownership.py` sorts every bone of a model into: moved by the engine; moved by the engine as a follower; moved by the model's own rule; not moved. Every movement is applied exactly once,
and a test proves that a doubled shoulder-blade movement is found. No bone that carries skin may be left out of a check without being listed.

**Anatomy is not the rig.** Joint centres, axes and landmarks are described independently of where the rig has its bones (`LANDMARKS_AND_ADAPTERS.md`).

**Nothing about one model in the general code.** Whatever is special about a character is in `adapters/<model>.json` or in its private calibration. No vertex numbers appear in the engine.

**The standing model is sacred.** Every layer that changes skin is exactly zero in the standing pose, and that is measured, not assumed.

**The judge never sees the guide.** The movement is made from one set of sources and judged by another. Both roles are recorded in `data/evidence_v1.json`, and a table can be used as one or the other, never as both.

**Say what was looked at.** Every check carries its coverage: frames, half-frames, vertices, triangles, layers, both repetitions. Only two modes exist.
*Full* means all 160 frames, both repetitions, all four phases, the last frame, the change between the repetitions and every moment half-way between two frames. *Fast* is labelled **sampled and incomplete** in every row.
A full check may measure two frames once only when their surfaces are proven identical; the report says so.

**Limits are not moved.** Limits that rest on our own judgement are marked provisional. A result that fails stays a failure.

## 4. Status of a result

`DRAFT` → `SKELETON_VERIFIED` → `MESH_VERIFIED` → `EXPORT_VERIFIED` → `REVIEW_CANDIDATE` → `APPROVED`

Every tool of v0.3 writes `DRAFT` on whatever it makes, because failures are still open and because only the owner decides. The levels in between describe what a result without failures would have earned.
**`APPROVED` can only be set by the owner**, in `APPROVALS.md`; no tool writes to that file.

## 5. Adding things

- **Another exercise for the arms:** write a definition like `exercises/standing_dumbbell_shoulder_press_v2.json` (key poses, timing, equipment). Flesh, skin, clothes, checks, export and viewer do not change.
  Movements other than forearm-led presses need a new generator beside `press.py`.
- **Another character:** run step 1, write an adapter (names, sides, bone owners), run step 2 and look at the landmarks in the viewer before going on.
- **Another dumbbell:** give its measured handle radius, clear length, head length and head radius. The grip is solved again for that handle; the dumbbell is never resized to fit the hand.

## 6. Tests

`python3 tools/run_tests.py` runs all files at the same time (about a minute on four cores). The rule for tests: an instrument is first tried on something whose answer is known, and every check must find a fault that was planted on purpose,
among them a fault in a single frame that looking at every fourth frame would miss.
