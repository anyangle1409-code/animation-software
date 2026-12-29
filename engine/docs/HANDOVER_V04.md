# Handover, engine v0.4

Status: **DRAFT.** No model, movement or file is approved. Only the owner approves (`APPROVALS.md`).
This repository is **public**. Characters, movements with coordinates, `.glb` files, films and full reports are not in it; the owner has them as files.

## 1. Which version is which

| Name | What it is |
|---|---|
| a37 | the owner's preferred historical checkpoint of the man's press. Untouched |
| a36 | the rollback. Untouched |
| a39, a40, a41, a42, a43 | later experiments of the model work, not approved. Read for their findings only |
| base of a43 | the standing man of that series in shorts and shoes. **The engine's main man**; it uses the standing model, never the baked press |
| Male 07c | second man, approved standing appearance, locked. Used to prove that nothing is fitted to one body |
| Female r78 | test source for the woman. The engine works on a separately named copy |
| v0.2, v0.3 | earlier engines, kept with their results (`COMPARISON_V02_V03.md`, `README_V03.md`, `LIMITATIONS_V03.md`) |
| v0.4 | this state |

## 2. Audit of the engine: what was wrong, how it was corrected

Every correction is a rule of the engine and serves all bodies and movements. None is a list of vertices or a pose drawn by hand.

| Area | What was found | Correction |
|---|---|---|
| Armpit: skin like a web, no hollow | the largest cause was not in the movement: in the standing models arm and trunk are joined 122 to 173 mm below the shoulder joint, so there was no skin that could fold in | on engine copies a hidden fold is opened between arm and trunk, up to the height where a real armpit begins; flesh cells are cut along it. The outside of the standing body stays as it was |
| Raised shoulders, stiff girdle | collarbone and shoulder blade followed one fixed ratio, and the blade was steered from the back's skin | the blade glides on a rib-cage model that is independent of the skin; collarbone, blade and arm share the lift by rules with sources (`SCAPULAR_CONTACT.md`, `EVIDENCE.md`) |
| Trunk | stood completely still, or leaned as a whole | the upper back straightens with the raised arms (9 to 10 degrees), the pelvis stays |
| Elbow | plane jumped between frames; forearm turn collected at one place | hinge about the measured axis with its carrying angle; the turn is spread along the forearm |
| Wrist and grip | dumbbells tilted differently left and right; fingers stood open or sank into the handle | both dumbbells share one direction; fingers close joint by joint until they touch; handle and hand move as one, so nothing slips |
| Muscles | bellies grew in all directions or stretched like rubber | 27 muscle lines with tendon and belly; a belly gets thicker as it gets shorter and keeps its volume |
| Shaking skin | every frame was solved for itself | flesh is steadied over time, the skin follows the flesh |
| Steps where solved skin meets rig skin | a sharp line at the edge of the solved area | seams are evened over their neighbourhood (`even_seams.py`) |
| Body against equipment | dumbbells touched the thighs, the head or each other | the path keeps a distance, measured on the played skin |
| Lying on a bench | body floated or sank | the back is laid on the pad by contact; the pad gives way 8 mm |
| Clothes | straps slid off the cups by up to 21 mm; skin left out beside a strap made see-through holes | pieces that belong together are sewn; skin is only left out where cloth lies straight above it in every pose |
| Source faults | woman: both thumbs inside out, left thumb wired to the wrist. a43: neighbouring fingers joined | repaired or declared on the engine's copies; reported to the model work |
| Blender against the exported file | checked point by point | see section 4 |

Not changed: bone lengths, joint positions of the approved skeletons, body proportions, the size of the equipment, and every limit of v0.3.

## 3. How an exercise is made

An exercise is a text file in `exercises/` (key poses, timing, which modules it uses). `ARCHITECTURE.md` describes the format. The modules are: arms (steered by trunk, room or forearm), legs (fixed or planted), upper back, support (bench), hold (one weight in both hands), and timing.

One command does all of it and goes on where it stopped: `python3 tools/make_exercise.py CHARACTER.json exercises/EXERCISE.json NEW_FOLDER`.
The character file never mentions an exercise and the exercise file never mentions a character.

Order of work, one tool each: `generate_motion` → `solve_tissue` (once per side) → `even_seams` → `build_runtime` → `fit_garments` → `verify` → `export_glb` → `check_export` → `phone_copy` → film.

Eight exercises are written this way: shoulder press, biceps curl, lateral raise, bench press, bent-over row, goblet squat, Romanian deadlift, bodyweight squat.

## 4. Results

Being measured. This section is filled from the reports; until then no result is claimed here.
