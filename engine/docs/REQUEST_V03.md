# The v0.3 request, point by point

**done** = built, checked on every frame, covered by tests. **partly** = works, but something named here is missing or still fails. **open** = waits for something from outside.
Measured values stand in `COMPARISON_V02_V03.md` and `LIMITATIONS.md`; this page only says where each point is answered.

| Asked for | State | What there is, what is missing, where to read |
|---|---|---|
| 1. Protect existing work | done | Both source models have the same checksum as on the first day. v0.2 and its 24 tests are unchanged. All new work lies in `engine/`; no file of the app or of production was changed. |
| 2. Software, not sculpting | done | The engine holds no correction for single points of a model. What belongs to one model is in its adapter, its calibration, or a repair the engine computes itself (the woman's inside-out thumbs). Read: `LANDMARKS_AND_ADAPTERS` |
| 3. Complete checking | done | Full mode: all 160 frames, the moments half-way between them, every point. Fast mode is labelled "SAMPLED - INCOMPLETE". Every single check says what it looked at. Read: `ARCHITECTURE` 6 |
| 4. Follow the deformation layer by layer | done | Twelve layers, measured one by one. The stretch was real and starts where the bones carry the skin. Read: `LAYERS_AND_STRETCH` |
| 5. Model adapters | done | Names, sides, axes, joint centres, landmarks and dependencies of each model outside the engine. The odd start of the shoulder-blade bone is a rigging choice; no bone was moved. Read: `LANDMARKS_AND_ADAPTERS`, `SCAPULAR_CONTACT` 6 |
| 6. Helper bones | done | Every bone has one owner and is moved once. The two `scap_glide` bones, left out in v0.2, are measured like all others. Read: `LANDMARKS_AND_ADAPTERS` |
| 7. Shoulder blade on the ribs | partly | A rib cage apart from the skin, closed joints, contact over the whole blade. **Missing:** the lower outer edge still stands too far off the ribs on both models, and the man's blades do not turn outwards as people's do. Read: `SCAPULAR_CONTACT` |
| 8. Evidence instead of assumptions | partly | 15 records. The studies that guide the movement are not the ones that judge it. **Missing:** the papers could be read in search excerpts only, and four values of v0.2 stay unverified. Read: `EVIDENCE` |
| 9. The a41 files | open | The import is ready and tested with invented files. The real files were not found in any place this work can reach. Read: `A41_IMPORT` |
| 10. Muscles | partly | The ten named muscles get shorter and thicker or longer and thinner between fixed ends, press on each other, and the skin slides over them. Shape only: nothing is said about force. **Missing:** the man's body loses more volume at the top than wanted, and a lobe of flesh hangs behind his armpits. Read: `MUSCLES_AND_SKIN` |
| 11. Armpit | partly | All ten regions are named and all eight kinds of fault are looked for; the folds come from the flesh around them, nothing is sculpted. **Still failing:** two checks on the man's right side; the hollow on both sides of the woman. Read: `MUSCLES_AND_SKIN` 5, `LIMITATIONS` 1 |
| 12. Which corrective shape does what | done | Range, influence, conflicts and leaks of every shape, found by switching them off one after the other. Shapes that depend on the whole pose of the arm instead of one angle are built and tested, but not used in the two animations. Read: `LAYERS_AND_STRETCH` 7, 8 |
| 13. Smoothing in her file (`HGPT_ShoulderSmooth`) | done | Measured on a copy; the original keeps it. The engine does not need it. Read: `SMOOTHING_STUDY` |
| 14. Hands and dumbbells | partly | Handle, palm, fingers and thumb are fitted to each other by distance between their surfaces; the dumbbell keeps its size. No check fails. **Missing:** the hands do not look like a firm fist. Read: `ELBOW_AND_PRESS` 5 |
| 15. Elbow and upper arm | done | The elbows no longer bend sideways, the forearm leans only as far as the lift needs, both repetitions are judged one by one. Read: `ELBOW_AND_PRESS` |
| 16. Faceted look | done | A flat-shading flag in the source file. Corrected in the exported surface directions; the shape was not touched. Read: `SHADING` |
| 17. File and playback | done | Every point of every frame: source against file, viewer and a Blender copy. Points are matched by number, not by nearness. Read: `COMPARISON_V02_V03` 6 |
| 18. Viewer | done | All sixteen additions. Tried at phone size in a desktop browser. Read: `README`, `PORTABILITY` |
| 19. Windows and iPhone | partly | The parts and what each of them needs are separated; only reading a Blender file, the Blender cross-check and the study of Blender's own modifiers need Blender. **Missing:** no run on Windows or on a real iPhone; changing an exercise on the phone does not exist. Read: `PORTABILITY` |
| 20. Permanent tests | done | Each of the 18 named faults is planted and found. Read: `ARCHITECTURE` 6 |
| 21. Order of work | done | P0 to P4 in that order. No other exercise was started. |
| 22. Better than v0.2 | partly | Better in most of the twelve required points, not in all: see below. **The final target is not reached:** two checks fail on the man and three on the woman. No limit was loosened. Read: `COMPARISON_V02_V03`, `LIMITATIONS` |
| 23. One review pack | done | 21 folders, handed over privately. |
| 24. Working rules | done | Everything is DRAFT. Nothing was approved by the software or by its developer. Read: `APPROVALS.md` |

## The twelve required improvements (point 22), one by one

Compared with the v0.2 movement on the same bodies. The values stand in section 7 of `COMPARISON_V02_V03.md`.

| Required | Man | Woman |
|---|---|---|
| All 160 frames looked at | yes | yes |
| Landmarks calibrated | yes | yes; her source places the shoulder joint a little too close under the skin |
| One owner for every bone | yes | yes |
| Every deformation layer measured on its own | yes | yes |
| Shoulder blade on the ribs | better: no longer pressed into them, and much closer to them | mixed: no longer pressed into them, but it stands further off them than before |
| Less extreme stretch and squeeze at the shoulder | much better | much better |
| Armpit | better: no sharp pinch, no hook, far fewer ridges and creases. **Worse:** the web on the right, which now fails | better, **except the hollow**, which is as closed as before |
| Transitions between muscles | **not better:** from shoulder and chest into the arm the skin gives more than before | better |
| Hands and dumbbells | much better | much better |
| Surface directions | corrected | were in order; the skin picture was wrong and is corrected |
| Standing shape kept | yes, exactly | yes, exactly |
| Playback proved | yes | yes |

## The final target (point 22), and how far away it is

| Target | Man | Woman |
|---|---|---|
| No skin running through skin | **reached**: none in any frame (v0.2: up to 25 at the shoulder, 228 at the elbows, 413 at the hands) | **not reached**: the movement adds none of its own, but the source file has 77 crossings while she stands, and up to 131 in motion, mainly at the left thumb |
| No clothes running through skin | he wears none | **not reached**: up to 35 triangle pairs at the bra (v0.2: 564), and what the source has at the shorts (5), shoes (327 and 300) and ponytail (126) |
| No dumbbell inside the body | **nearly**: at least 26 mm away from the body. The skin of the hand is pressed in 1.9 mm (right) and 2.1 mm (left); 2 is wanted, 4 fails | **nearly**: at least 21 mm away from the body. The hand is pressed in 1.9 mm (right) and 2.2 mm (left) |
| Natural movement | **partly**: most joints move within published ranges, but the blades turn 3° inwards instead of outwards, the collarbones go back a fraction too little, and trunk and legs stand still | **partly**: most joints move within published ranges; the upward turn of the blades is slightly below them, and trunk and legs stand still |
| Natural muscles and skin | **not reached**: web and creases at the right armpit, a lobe of flesh behind both armpits, forearms stretched up to 2.1 times | **not reached**: no hollow in the armpits |
| Movement backed by independent sources | **partly**: judged by studies that did not guide it, but these were read in excerpts only, and the a41 files are missing | the same |
| File and playback exact | **reached in a desktop browser**: within 0.0012 mm. Not tried on an iPhone | **reached in a desktop browser**: within 0.075 mm. Not tried on an iPhone |
