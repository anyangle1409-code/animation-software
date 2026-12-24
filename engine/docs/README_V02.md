> **This is the README of v0.2, kept unchanged below as a record.** The current one is `../README.md`.
> Two sentences in it are wrong: the Files app of an iPhone does *not* run the viewer (`PORTABILITY.md`, section 4),
> and "all sampled frames" was a sample: every 7th point on 17 frames (`COMPARISON_V02_V03.md`).

# Home Gym PT exercise engine (`engine/`)

**Status: DEVELOPMENT, isolated from production.** Nothing here changes the approved Male 07c,
any female checkpoint, or the PT-App. Every output is `DRAFT` or `TEST ONLY` until the owner
records an approval in `APPROVALS.md`.

The engine is an anatomically informed exercise generator and verifier. It is pure Python 3 +
numpy at runtime. Blender (`bpy`) is used only by the two offline tools that read a model
file or write a baked copy. The viewer is one HTML file: no React, no npm, no network.

## Layers

| # | Layer | Code / data |
|---|---|---|
| 1 | Skeleton (source of truth): bones, FK, side audit, landmarks | `hgpt_engine/skeleton.py`, `adapt.py` |
| 2 | Biomechanics: ISB joint frames and angles, joint limits, shoulder-girdle rules | `isb.py`, `biomech.py`, `data/joint_limits_v1.json`, `data/girdle_rules_v1.json` |
| 3 | Exercise motion: JSON schema, timeline, constrained arm IK, grip, girdle coupling | `exercise.py`, `ik.py`, `exercises/*.json` |
| 4 | Model adaptation: landmark offsets scaled by stature, back-skin surface from the mesh | `adapt.py`, `contact.py`, `tools/extract_profile_blender.py` |
| 5 | Muscle map (invisible): origins, insertions, wrap, lengths, expected trends | `muscles.py`, `data/muscle_map_v1.json` |
| 6 | Equipment: dumbbell geometry, grip, clearance | `equipment.py` |
| 7 | Verification: skeletal, temporal, equipment, muscle (Python); mesh and export (Blender) | `verify.py`, `tools/bake_motion_blender.py` |
| 8 | Export and playback: baked .blend copy, GLB, per-frame fidelity; offline viewer | `tools/bake_motion_blender.py`, `viewer/index.html` |

Layer 5's soft-tissue/corrective *engine* and layer 6's clothing are not implemented. The bake
uses each model's existing correctives and garments as they are, and measures the result.

## Validation status levels

`DRAFT` → `SKELETON_VERIFIED` (no skeletal fail) → `MESH_VERIFIED` (no mesh fail) →
`EXPORT_VERIFIED` (GLB matches Blender) → `REVIEW_CANDIDATE` (muscle trends also as expected) →
`APPROVED`. The code never returns `APPROVED`. Only the owner can grant it, in `APPROVALS.md`.

## How to run

```sh
# tests (no private files needed: uses a synthetic 1.82 m skeleton)
cd engine && python3 -m unittest discover -s tests -v

# 1. skeleton profile from a model (opens the file read-only, never saves it)
python3 tools/extract_profile_blender.py -- MODEL.blend PROFILE.json --name NAME   # needs bpy

# 2. generate + verify an exercise (numpy only)
python3 tools/run_exercise.py PROFILE.json exercises/standing_dumbbell_shoulder_press.json OUT \
        --summary OUT_summary.json

# 3. bake onto a NEW copy of the model, export GLB, check mesh and fidelity (needs bpy)
python3 tools/bake_motion_blender.py -- MODEL.blend OUT_motion.json OUT_DIR --name NEW_NAME \
        --expect-sha <sha256 of MODEL.blend> --profile PROFILE.json [--body MESH] [--with A,B] [--step 4]

# 4. review: open viewer/index.html in any browser (Windows, iPhone Files app, file://),
#    then pick the .glb and the report .json files
```

Profiles, motions and full reports contain model coordinates. Keep them with the private model
files. Only the coordinate-free summaries in `results/` are committed.

## Reference exercise: standing dumbbell shoulder press

The exercise is `exercises/standing_dumbbell_shoulder_press.json`: 160 frames at 20 fps, 2 repetitions, two 10 kg dumbbells.
The rack keypose is HT elevation 78°, elbow flexion 100°. The lockout keypose is HT 160°, elbow 10°.

| | Male 07c (approved standing) | Female r78 (TEST ONLY) |
|---|---|---|
| Profile | 81 bones, 1.82 m, SHA `e9448c68…` unchanged | 73 bones, 1.64 m, SHA `614de6f5…` unchanged |
| Generate / verify | 9 s / 0.7 s | 8 s / 0.7 s |
| Skeletal + temporal + equipment | 56 ok, 14 warn, 2 fail | 61 ok, 9 warn, 2 fail |
| Grip error, AC gap | 0.0 mm, 0.0 mm | 0.0 mm, 0.0 mm |
| Scapulohumeral ratio | 1.92 | 1.92 |
| Blender vs engine skeleton | 0.0005 mm, 0.09° | 0.004 mm, 0.6° |
| GLB vs Blender (all sampled frames) | 0.020 mm | 0.027 mm |
| Mesh checks | 1 ok, 1 warn, 6 fail | 2 ok, 6 fail |
| Status | **DRAFT** | **DRAFT** |

Remaining fails (see `results/*.json`):

- **Scapulothoracic.**
  - Male: the inferior angle moves 16–20 mm into the rest back surface.
  - Female: the medial border moves 15–19 mm into it.
  - The girdle rule table drives the scapula about the AC joint, and the contact solver can only use ±0.9 of each rule tolerance.
  - Either the unverified rule values or the AC-pivot model is wrong for these skeletons. This is the same question as the a41 "inferior-angle depth" item. It needs the primary tables (below).
- **Mesh.**
  - Dumbbell handle inside the closed hand (more than 4 mm): 120 / 93 vertices (R/L) on the male, about 320 per hand on the female. The grip radius is taken from the finger bones, not the skin.
  - Plate contact: 0 / 36 vertices on the male.
  - Hand self-intersections: 217 on the male, 631 on the female (finger-palm contact in the closed grip).
  - Shoulder edge strain (99.9th percentile): 6.0 on the male, 4.2 on the female.
  - Female shoulder self-intersections: 56.
  - These are model/skin results measured on the bake, not engine bugs. The engine does not modify the models to hide them.

## Skeleton audit findings (Male 07c; same convention on female r78)

1. **Side labels are swapped relative to anatomy.** Bones suffixed `_l` lie at −X, which is the model's *anatomical right*: the model faces −Y with +Z up, so right = forward × up. The engine records this as `right_suffix: "_l"` in the profile and reports angles by anatomical side (R/L). The rig is not renamed.
2. **The scapula bone head is not at the AC joint.** It sits 3.8 cm medial and 7.8 cm below the clavicle tail. The engine therefore pivots the scapula about the clavicle tail (AC) and keys a scapula location so the AC gap stays 0.0 mm. The rig's own `scap_glide_*` (male) and `shoulder_helper_*` / `upperarm_tw0_*` (female) are driven by constraints. They are excluded from the fidelity comparison and reported.

## Shoulder-girdle questions from the a41 brief

The files `girdle_rules_v1.py`, `girdle_rule_table_v1.json` and `male_model_offsets_v1.py` were **not found**. They are not in animation-software, PT-App or Home-Gym-PT-Models, including its branches and releases.

`data/girdle_rules_v1.json` is a new table:
- It is marked `REFERENCE_RANGE_UNVERIFIED`.
- Values are from memory of Ludewig 2009 and Inman 1944.
- The primary papers could not be fetched from this environment.

The engine reports what it can measure on its own motion:

| a41 question | Engine measurement (male, this draft) |
|---|---|
| Shoulder-joint elevation 37–44 mm | GH centre rise 19–20 mm (about 41 mm before the AC-pivot fix) |
| GH elevation 117–118° | GH max about 114° at HT 160° (limit 125°) |
| Posterior tilt about 8° | rule + contact correction; deviation from rule ≤ 7.2° (warn) |
| Inferior-angle depth up to 14 mm | 16–20 mm into the rest surface (fail) |
| Clavicular axial rotation | computed per frame (`isb.clavicle_axial_rotation`), rule 0–30° |

The `HGPT_ShoulderSmooth` displacement (about 259 mm in a41/X106a) was **not investigated**:
- The a41/X106a file is not available.
- The female r78 working file contains a modifier of that name, on `HGPT_Female_Body_ChestRebuild_WORKING`. The baked export mesh `R78T_Body` does not have it.
- An ablation on that working mesh is possible, but it is ChatGPT Work's active file, so it was not touched.

## Fixes made to the tooling during this work

- Fidelity of the bones driven by the rig itself (`scap_glide_*`) is excluded and reported. It had shown as a 15 mm mismatch.
- **GLB re-import.**
  - The scene fps is now set before import.
  - The imported NLA strips, including morph weights, are activated.
  - Corrective shape keys that are driven are baked to keys on the copy, because glTF cannot carry drivers.
  - Before these fixes the GLB showed 400–500 mm of error. It now shows 0.02 mm.
- Loose vertices (which glTF drops) are excluded from fidelity: 58 on the female.
- **Shape-key actions from other animations.** A keyed shape-key action authored for another animation (female r78) is muted in the baked copy and reported. It was firing correctives at the wrong frames, and shoulder self-intersections fell from 105 to 56 with it muted.
- Edge strain is reported as a 99.9th percentile; the single worst edge is in the detail.
- The elbow flexion angle is signed, so hyperextension is caught. Both hands curl palm-ward (mirror-correct finger grip).

## Not done / blocked

- **The a41 files and the a41/X106a .blend.** These are needed to reproduce the 259 mm smoothing displacement and the 37–44 mm figures.
- **Primary literature tables.** The PMC hosts are unreachable from this container, so the girdle and limit tables remain unverified.
- **OpenSim reference data.** Not integrated. Licences have not been checked, so no external data is included.
- **Exercises.** Only the elbow/forearm chain used by the press is solved. The spine, pelvis, knee and ankle have frames and limits but no exercise yet.
- **Engine modules not built.** The soft-tissue/corrective engine, the axillary module and clothing simulation are not implemented.
- **Viewer testing.** The viewer was tested in headless Chromium (desktop size) on the baked GLB with all three reports. It has not been tested on a physical iPhone. The baked GLB is about 22 MB.
