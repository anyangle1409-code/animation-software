# Offline press variation trial

This development tool starts with a private, upright two-dumbbell press GLB. It expects the existing press skeleton, the body primitives first, a front-facing Y-up rig centred on X=0 in metres, identical packed float animation times, and handles running along local Z. The first pose must be the rack. Node names in the recipe are explicit because the rig and equipment use different side conventions.

## Run

From the engine directory, use Python with NumPy and SciPy, Node and Blender. Pick a fresh output directory. Allow about 2 GB per run for 160 frames of this rig.

    python tools/build_press_trial.py /private/source.glb recipes/neutral_press.json /private/run1
    blender -b -t 2 --python-exit-code 1 -P tools/check_press_trial.py -- /private/run1

For another trial replace the recipe with recipes/semi_neutral_press.json and choose a new directory. The source stays unchanged. The only inputs to vary a grip are the recipe and the private clip. The two supplied recipes are experiments. Their values have not been validated as coaching instructions.

## How it works

1. The recipe sets how far each elbow turns forward at rack and top, the handle direction relative to forward, and rotation shares for the forearm and shoulder helpers. Wrist height controls the transition. The original timing, body shapes, clothing, and hand-to-load transform are retained.
2. The first-party evaluator samples the original and intermediate rigs. The surface transfer starts from the original posed mesh. It turns the skin around the two joint centres, blends rotations over arm length and updates normals. This is a shared press tool. It makes no manual frame edits.
3. Use the review folder for corrected geometry. Each frame file contains the engine meshes in layout.json order with little-endian float32 positions followed by normals per primitive. Use the rig folder for world matrices, indices and layout. The source supplies materials and UVs. These buffers are for offline review only.
4. Inspect review/checks.json for reversed faces and changes in hand geometry within 90 mm of each load centre in its local coordinates. A small value means contact is preserved and does not establish that contact was correct initially.
5. The Blender command checks nonadjacent triangle intersections on the upper body above 1.03 m. The floor is specific to this adult rig. It compares trial findings against the same source frame. Optional frame indices after the output directory select a subset. Look for PRESS records. Both new and inherited findings need review. The command does not check clothing, joint safety or grip penetration.

## Limits

The intermediate_only.glb file contains the changed rig with original skin corrections. It can produce shoulder and wrist folds if played alone. Never ship it. The corrected surface requires the additional transfer step. A compact export, independent movement references, the full production validator, physical iPhone playback and owner review are still required. The generator is scoped to this press family. It does not establish transfer to a different character, seat or barbell.
