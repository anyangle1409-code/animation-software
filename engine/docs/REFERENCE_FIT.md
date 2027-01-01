# Offline reference fitting • experimental

Run from the engine directory in a fresh Blender process. Blender 4.3.2 and its bundled NumPy were used in development. Use trusted local assets and keep all reference files and output private.

    blender -b --factory-startup --python-exit-code 1 -P tests/test_reference_fit.py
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

Supply reference_0.glb, reference_1.glb and so on beside the job. Use pre-reviewed, static untextured self-contained triangle meshes. Alternatively include points_0 and triangles_0 arrays for each key in the job. A reference may use different topology. Landmark selection, pose matching, and influence masks still need human review. Each reference receives one similarity transform. For independently moving segments supply separately prepared regions. There is no automatic segmentation.

## Result

Within a 25 mm search radius, the fitter rejects incompatible normals, limits signed movement to 12 mm and smooths accepted offsets across adjacent vertices. These are experimental solver settings, independent of release tolerances. Check accepted masks for coverage and max_residual_m for registration error. The gain array records how much each vertex retained across all poses. The solver attenuates triangle reversals and intersections with non-adjacent triangles involving the edited region. Unresolved findings stop output.

Apply the saved fields in Python using hgpt_engine.reference_fit.apply(poses[i], faces, progress[i], result['knots'], result['offsets']). Recompute normals for display. The input skeleton, UVs, weights and topology remain separate. Keep the original model intact.

The output is a draft correction field. Inspect all frames, seams, armpits, section shapes, clothing, equipment and contact distances before export. Check the exported player separately. Existing full engine checks and owner review remain required. The solver cannot infer hidden anatomy, resolve existing rig errors or approve an exercise.
