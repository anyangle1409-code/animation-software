# Home Gym PT animation development plan

Draft for review. The goal is a library of movements that can be combined with supported bodies and equipment through data files. An exercise family is a way to organise testing. It grants no approval to a new animation.

## First proof of reuse

1. Freeze the approved male standing dumbbell shoulder press as the visual comparison. Replay it privately from a clean checkout and preserve its original findings. Establish the skeleton path, local surface corrections, contacts, camera views and exported playback comparison.
2. Finish the lateral raise test. Compare against genuine pose references, especially where the arms leave the torso and at shoulder height. Evaluate the concealed fold and the return path. Keep the raise as a separate movement.
3. Hold back the standing neutral-grip dumbbell press from tuning. Describe grip, elbow path, wrist orientation and equipment in a recipe. Run it without changing shared code. Compare to independent references. Record what required manual work. If the engine needs a fix, rerun all earlier cases and reserve another unseen variation.
4. Test the press on the female rig with her own standing shape, reference poses and clothing. Preserve the separate female development checkpoint. Compare body alone and clothed. This tests character transfer separately from motion transfer.
5. Add a seated back-supported press to test seat, backrest, thigh and foot contacts. Keep these contact rules reusable for seated exercises.

## Proposed sequence

| Family | First example | Held-back example | Main feature to verify |
|---|---|---|---|
| Vertical press | Standing dumbbell press | Neutral-grip press | Shoulder rhythm, elbow and grip path |
| Shoulder raise | Lateral raise | Front raise | Direction-dependent shoulder shape |
| Elbow flexion | Dumbbell curl | Hammer curl | Forearm rotation and elbow fold |
| Knee-dominant | Bodyweight squat | Goblet squat | Foot contact, knee tracking, load position |
| Hip hinge | Dumbbell Romanian deadlift | Barbell Romanian deadlift | Hip motion, trunk, rigid shared bar |
| Horizontal press | Dumbbell floor press | Flat bench press | Support height, depth and load clearance |
| Horizontal pull | Two-arm dumbbell row | Bench-supported single-arm row | Trunk support, asymmetric loading and scapular motion |
| Split stance | Static split squat | Reverse lunge | Foot placement, balance and transitions |
| Vertical pull | Cable pulldown | Neutral-grip pulldown | Cable path and overhead reach |
| Elbow extension | Cable press-down | Rope press-down | Attachment constraints and elbow stability |
| Floor support | Forearm plank | High plank | Sustained contact, wrist alignment and breathing |

Choose later examples against the actual exercise catalogue and available equipment. Add separate tests for loaded rotation, unstable contacts and cyclic machines when needed. A shared muscle group alone never determines compatibility.

## What the engine should store

* A character record holds the rig, rest mesh, skin weights, surface landmarks, clothing, identity and limits. Each body gets its own fitted shapes.
* A movement recipe describes the joints, path, timing, range, stance and phase progression. The skeleton drives the mesh.
* Equipment and support records describe dimensions, grasp points, permitted contacts and clearance. A rigid two-hand object constrains both hands together.
* A private reference record tracks the model revision, pose, orientation, source, editable regions and reviewed matches. Reuse verified compatible references and request new ones for uncovered shapes only.
* A validation record holds every check, comparison film, manual intervention and approval status. Keep source geometry, private records and generated models out of the code repository.

## Release decision per exercise

Run two reps at 20 fps for 160 frames for standard dynamic trials. Use a suitable duration for holds. Check every frame, both directions and the loop. Verify joint limits, path, hand contact, equipment, clothing, self-intersections, face orientation, skin stretch and sudden motion. Compare with locked baselines and preserve existing thresholds and findings. Record unique pose count and any repeated frames. Review front, both three-quarter angles, side and rear, with close-ups at the hardest positions.

Compare the actual phone export with the offline result, including playback on a physical iPhone. Keep every new exercise in draft until the checks and owner review are complete. A family is ready for more variations when a held-back recipe runs without exercise-specific code or manual frame edits and passes its own review.
