# Offline reference fitting • experimental

Run from the engine directory in a fresh Blender process. Blender 4.3.2 and its bundled NumPy were used in development. Use trusted local assets and keep all reference files and output private.

    blender -b --factory-startup --python-exit-code 1 -P tests/test_reference_fit.py -P tests/test_region_fit.py
    blender -b --factory-startup --python-exit-code 1 -P tools/fit_references.py -- /work/job.npz /work/draft.npz

The output must be a new file. The program never edits an input, updates a rig or calls a generation service. Use a separate directory for each job.

## Input contract

Create the input using numpy.savez with numeric arrays. All positions use glTF world axes, Y up, in metres. Use a consistently wound, seam-welded working surface with stable vertex order. Keep a mapping back to the original vertices.

| Array | Contents |
| --- | --- |
| poses | All distinct posed surfaces in an F × N × 3 array |
| faces | Common triangle indices, M × 3 |
| weights | N values in [0,1]. Zero locks a vertex. Taper borders and exclude the face, hands, clothing, grip, equipment and any hidden fold that lacks a reliable reference. |
| progress | F values along the exercise path. Use the same value on return for matched poses. |
| keys | Indices into poses ordered by strictly increasing progress, spanning all frames |
| max_alignment_m | Maximum tolerated distance between any registered landmark and its rig target |
| anchors_0, rig_0 | Corresponding reference and target landmarks, K × 3, at least three non-collinear points. Repeat for each key with suffixes _1, _2 and so on. |

Supply reference_0.glb, reference_1.glb and so on beside the job. Use pre-reviewed, static untextured self-contained triangle meshes. Alternatively include points_0 and triangles_0 arrays for each key in the job. A reference may use different topology. Landmark selection, pose matching, and influence masks still need human review. The default mode uses one similarity transform per reference. Use the regional mode below when body parts need different transforms.

## Independent torso and limb alignment

Keep the same job and command. Add a scalar boolean shared_reference set to True for one complete reference per key. Supply one of the following.

* An R × N array named regions with nonnegative influence per region and welded vertex. Each column must sum to one.
* N × I arrays named skin_joints and skin_weights for I joint influences per welded vertex. Use the same ID space for skin_joints and joint_groups. The latter is a 2D integer table with one row per limb, padded with -1 as needed. Groups must be disjoint. Region zero receives all remaining influence. For two arm groups the order is torso, first arm, second arm. Keep all unrelated areas locked with the original weights array.

For each key j and each region r provide anchors_j_r and rig_j_r. For example, the first key with two arms needs anchors_0_0, anchors_0_1 and anchors_0_2 and their three rig counterparts. Include off-axis landmarks to constrain twist. Use points in the original reference coordinates and the matching posed rig coordinates. The fitter aligns each region separately, then selects candidate triangles near its posed skin support. The 25 mm neighbourhood can include the wrong side of a close fold. Review the resulting coverage and lock ambiguous areas.

For previously cropped patches omit shared_reference and supply reference_j_r.glb or points_j_r and triangles_j_r instead. Both regional modes blend the corrections using the supplied or derived influences before running one limiter across the whole motion. A rejected sample contributes zero. The solver never redistributes its share to the other regions.

The output coverage contains the accepted fraction of editable weight per key and region. Inspect this with the accepted masks and max_residual_m. A high fraction does not prove anatomical correspondence.

## Result

Within a 25 mm search radius, the fitter rejects incompatible normals, limits signed movement to 12 mm and smooths accepted offsets across adjacent vertices. These are experimental solver settings, independent of release tolerances. Check accepted masks for coverage and max_residual_m for registration error. The gain array records how much each vertex retained across all poses. The solver attenuates triangle reversals and intersections with non-adjacent triangles involving the edited region. Unresolved findings stop output.

Apply the saved fields in Python using hgpt_engine.reference_fit.apply(poses[i], faces, progress[i], result['knots'], result['offsets']). Recompute normals for display. The input skeleton, UVs, weights and topology remain separate. Keep the original model intact.

The output is a draft correction field. Inspect all frames, seams, armpits, section shapes, clothing, equipment and contact distances before export. Check the exported player separately. Existing full engine checks and owner review remain required. The solver cannot infer hidden anatomy, resolve existing rig errors or approve an exercise.

## Optional skin sliding

Use this mode when corresponding points are known. The correction can move along the surface as well as normal to it. The default scalar job remains available. Run tests/test_surface_guides.py with the same Blender command as the other tests.

* For reviewed pairs, supply guide_indices (M distinct editable welded vertex IDs) and guide_targets (K × M × 3). Targets must already be aligned in the posed rig coordinates. Each key uses the same body IDs.
* For previously fitted key shapes with confirmed identical vertex order, supply guide_rest (N × 3), guide_zones (disjoint boolean rows of N editable vertices), guides_per_zone (positive integer), aligned_keys (K × N × 3) and aligned_faces (identical connectivity to faces). The tool chooses evenly spread IDs once on the rest body and reuses them. Confirm identity before use. Connectivity alone cannot establish matching anatomy. Never use this shortcut with raw generated meshes.
* Supply guide_width_m for either mode. This is the Gaussian influence width in metres. Choose it for the model and zone. The kernel uses straight-line distance, so keep opposing folds under review. Exclude inaccessible areas in weights.

The tool rejects guide discrepancies above 25 mm and caps the combined correction at 12 mm multiplied by the edit weight. The limiter tapers local reductions along mesh edges. Guided offsets are K × N × 3 posed-space vectors. Use apply with the original motion and coordinate system. Refit after a rig or exercise change. Do not reuse these vectors on another pose path. Review guide_error_m and check the complete export. A lower vertex error does not guarantee improved visible shape or timing.
