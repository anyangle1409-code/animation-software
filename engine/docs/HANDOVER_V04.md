# Handover, engine v0.4

Status: **DRAFT.** No model, movement or file is approved for production; only the owner approves (`APPROVALS.md`). One thing is approved for its appearance: version 12 of the man (owner, 2026-12-31, section 4).
This repository is **public**. Characters, movements with coordinates, `.glb` files, films and full reports are not in it; the owner has them as files.

## 1. Which version is which

| Name | What it is |
|---|---|
| a37 | the owner's preferred historical checkpoint of the man's press. Untouched |
| a36 | the rollback. Untouched |
| a39, a40, a41, a42, a43 | later experiments of the model work, not approved. Read for their findings only |
| base of a43 | the standing man of that series in shorts and shoes. **The engine's main man**; it uses the standing model, never the baked press |
| man of v12 | the base of a43 laid over generated reference models, in the slimmer build the owner chose; same skeleton, hands and face. **Approved by the owner on 2026-12-31 as the final visual version of the man** (visual baseline). Not approved for production |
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
| Arms against the trunk | hanging arms ran up to 37 mm through the flank of a broad body, and held elbows 33 mm | the arm swings out by the smallest angle that clears trunk and thighs; with one weight in both hands the elbows go round the trunk while the palms stay on it |
| Arm not in line at the top of the press | elbow 5 cm in front of the shoulder joint | the elbow is brought to 1.5 cm in front of it; checked in every pose (`press.arm_in_line`) |
| Sharp crease behind the raised shoulder | the steadying over time pressed a crease that is still closed a few poses earlier into the open pose | neighbouring poses steady only where the skin slides to, not how deep it lies; fine muscle lines fade only where skin is pushed together across them |
| Waist and belly in every hinge and squat | the thigh bones held skin up to 25 cm above the hip joint; belly and lower back were dragged and creased although pelvis and spine turn as one | a thigh holds skin and cloth only up to the fold of the hip, the rest follows the trunk (`joints.py`) |
| Deeply bent knee and hip | thigh and calf, belly and thigh ran through each other; a pocket of skin stuck out at the knee, a notch at the shorts | they meet at the plane half-way between them (`joints.py`) |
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

State of 2026-12-29. "Complete" means every frame, every moment half-way between frames and every point was examined. A technical pass is **not** a visual approval and **not** a proof against recorded people.

### Shoulder press, man (a43 base), version 5

| Check | ok / warning / failure |
|---|---|
| all checks of the played form, 160 frames and 159 in-between moments | 338 / 165 / **20** of 523 |
| exported file against the engine | 19 / 0 / 0, complete |
| viewer against the engine | 17 / 0 / 0, complete |

Coverage of the full check is not complete: at 55 % of the upper arm one cross-section cannot be measured because arm and trunk are joined there while standing.
The first version of today had 25 failures. The 20 that remain:

| Where | Worst value | Limit |
|---|---|---|
| skin pushed together over 1 cm: inside of the elbow, forearm beside it, front of the upper arm | 7.8x, 6.3x, 4.1x | 4x |
| skin stretched over 1 cm: front shoulder, chest, front fold, outer armpit wall, back of the hand; armpit hollow | 2.9x, 2.7x, 2.3x, 2.3x, 2.2x; 2.5x | 2.2x |
| folds of the armpit bend sharply (back both sides, front right) | 73 degrees | 65 |
| skin between arm and trunk at the bottom, right | 2.21 arm radii | 2.2 |
| the same measure changes suddenly, left | 0.51 per frame | 0.5 |
| step along the upper arm half-way up, both sides | 11.3 mm | 8 |

Two of them (upper arm 4.1x, sudden change 0.51) are new since the skin is steadied less over time; in return the sharp crease behind the shoulder is gone.
At the elbow the picture is clean: real skin tucks into a fold there, this mesh has no fold and can only bunch up. The limit was not changed.

#### v06b: the file for the app (2026-12-29)

Movement and shape are those of version 5 (v05d) above; the table stays valid. New is the look and the way into the app:

- Skin, hair, shorts and shoes carry the model's own pictures (`picture_sheet.py`). The skin picture had hard colour edges under the arm that a standing man never shows; `mend_picture.py`
  finds them by measuring and works the colour out anew from the skin around. Shape untouched. One nipple that the supplied softened picture had lost is taken from the original picture.
- The zigzag border between handle and head of the dumbbell is cut as a ring (`clean_border.py`); surface area before and after 0.1242981 m2.
- Exported file 19 / 0 / 0 and viewer 17 / 0 / 0, complete. Phone copy 15.1 MB, at most 0.105 mm and 0.009 degrees from the full file.
- Tried in an isolated copy of the newest app version (Chromium at phone size, no real iPhone): loads in 1.9 s, without network in 0.9 s, three speeds, four views, zoom, background, graphics loss.
  The app's player had no drag to turn although its document names it; the package adds it. The app's own tests give the same result with and without the package while the entry is `pending`.
- Seen in the pictures and still open: small lumps on the biceps beside the bent elbow, a small bump in the outline behind the upper arm at the top, a crease behind the left shoulder at the bottom,
  slim fingertips, deeply carved lines under the shoulder blades and a wider waist than the original (both in the standing model), an uneven waistband.

#### v07 trial (2026-12-29), not approved; v06b stays the app test candidate

Same skeleton movement, bones, frames, camera and app format as v06b. All checks of the played form: 409 / 102 / **12** of 523 (v06b: 20 failures), three contour checks not fully examined (standing, the upper
arm touches the trunk there, as in v06b). Exported file 19 / 0 / 0, viewer 17 / 0 / 0, complete. No threshold changed.

- **Gone (13):** every chest, front-shoulder and armpit stretch failure, the front-fold stretch, biceps and elbow squeeze, right forearm squeeze, the right armpit web, the uneven opening of the left hollow.
- **Left from v06b (7):** left forearm squeezed 4.06x (limit 4; was 6.1x), one point of the right hand 2.2075x (limit 2.2), right front fold 66.7 degrees and back folds 73.5 / 75.7 (limit 65; the measure already reads
  55 on straight walls), step along the arm 10.8 / 9.6 mm (limit 8; it reads the bend at the tip of the elbow).
- **New (5):** edge of the left front fold 110.6 degrees at frame 19 (limit 85): a thin strand between two hollows, visible; right upper arm outline turns 92 degrees more than standing at frame 13 (limit 45), at the
  crease of the elbow; and three standing checks, because the waist was changed on purpose: 35.3 mm largest shift, 5.3 mm beside the old skin, 2.10 % volume. The standing change needs the owner's approval.
- **How:** `tidy_model.py` made a new model copy: trunk outline between 1.06 and 1.27 m taken from the original model, waistband evened, 533 edges turned so that they run along veins and tendons (no point moved
  by that). `skin_layer`: `squeeze_gain` holds squeezed skin harder, `settle_rounds` lets the last pass find its pulls anew; taken over from the earlier pass they had pushed the elbow skin together again.
- **Tried and dropped:** `bend_open_mm` 19 instead of 14: 13 failures, chest skin squeezed 6.2x at the top.
- **Still seen:** carved lines under the shoulder blades (in the source sculpt, unchanged), a fainter crease behind the left shoulder, a bump behind the upper arm at the top, small lumps on the biceps beside the bent
  elbow, faint picture lines in the right armpit, a small pointed skin edge under the right arm from behind, slim fingertips.

#### v07b trial (2026-12-30), not approved; v06b stays the app test candidate

Same body as v07 (the owner accepted the slimmer waist), new shoulder-girdle movement (`standing_dumbbell_shoulder_press_v6.json`), hands and dumbbells on the path of version 5.
All checks of the played form: 387 / 114 / **22** of 523 (v06b 20, v07 12 failures), three contour checks not fully examined. Exported file 19 / 0 / 0, viewer 17 / 0 / 0, complete. No threshold changed.

- **Neck and trapezius (owner's finding):** the crest of the trapezius was carried down by the turning blade and the solved area ended at the base of the neck. Now the girdle is loaded (`girdle_load`; published loaded-arm
  shoulder lift, not measured for a dumbbell press), the upper trapezius glides over the blade (`trapezius_glide`) and the solved area reaches further up. The shoulders sit 5 to 9 mm higher, mostly from the bottom on, so the
  extra rise during the press itself is small.
- **Strand in the left armpit:** gone in the pictures (`crease_line_bend_mm`). The arch check there still reads 93 degrees (v07 110.6, limit 85).
- **Bump under the right armpit (new in v07):** `bend_open_mm` 14 was too soft, `even_seams` added a point. Now 17, and evening may not leave a point. Price: a shallower hollow (single poses, right 14.3 to 11.4 mm at frame 13,
  17.3 to 12.8 mm at frame 44) and more skin squeezed at the chest.
- **Jump where the repetition starts again:** `smooth_in_time` took the lowering for a mirror of the lift. It now runs round when the poses do; `close_loop.py` shares out what the solver leaves. 3.6 mm to 0.6 mm per frame and frame.
  `fit_garments.py` still calls it for a mirrored movement; no fabric moves in this exercise. To be changed before clothes are fitted to a loaded movement.
- **Failures:** skin squeezed: chest 5.5x / 5.4x, side of the left shoulder 5.8x, right elbow 4.26x, left forearm 4.26x (limit 4); skin stretched: right hand 2.21x, left front fold 2.25x, left armpit 2.27x (2.2); web on the
  right 2.23 (2.2); folds 67 / 73 / 75 degrees (65); front-fold arch right 121, left 93 degrees (85); ridges left 69.7 mm (60); left hollow opens 0.57 per frame (0.5); arm step 10.5 / 9.9 mm (8); left upper arm outline
  45.2 degrees (45); three standing checks because of the accepted waist. The flagged places at the chest, left shoulder and both armpits were looked at in the viewer: nothing visible there.
- **Still seen:** carved lines under the shoulder blades (source sculpt; the owner has not decided), a bump behind the upper arm at the top, small lumps on the biceps, faint picture lines in the right armpit, slim fingertips.
- **App package:** same player and contract; exchange with v06b tested both ways. Phone copy 19.8 MB (v06b 15.1 MB): 80 distinct poses instead of 30.

#### v08 trial (2026-12-30), not approved; v06b stays the app test candidate

Same skeleton, movement, timing and dumbbell path as v07b. New copy of the body (`tools/soften_model.py`, `tools/soften_picture.py`), new skin of shoulders and hands. No threshold changed.
All checks of the played form: 429 / 84 / **10** of 523 (v07b 22, v07 12 failures), three contour checks not fully examined.

- **Why v07b rose from 12 to 22:** the skin solver limited only the length of edges. In the small hollow by the collarbone triangles kept their edges and collapsed to a fifth of their area; the stiffer armpit settings of
  v07b pushed more skin there. `area_limit` 0.6:1.6 with `area_gain` 300 limits the whole triangle: chest 5.5x to 1.9x, left shoulder 5.8x to 1.8x, right elbow 4.3x to 2.2x, left forearm 4.3x to 2.4x.
- **Settings:** right `bend_open_mm` 17, `bend_wide_mm` 15, `fold_wide_m` 0.10:0.135, `crease_line_bend_mm` 12; left 14 and 12. Softer (4) crumples the skin beside the hollow, stiffer (28) flattens it.
- **Hands** (`generate_motion.py --hand-skin`): left `area_limit=0.6:1.6,area_gain=300,bend_mm=2.6`, right `area_limit=0.6:1.6,area_gain=100,bend_mm=2.2,slide_mm=10`. The setting of the left hand made the right little finger
  collapse although nothing crossed; `faults()` now reports such a finger (`COLLAPSED`). Always read it before a hand is used. The settings are therefore options, not new defaults.
- **Hollow at the top (frame 44):** left 8.2 to 16.5 mm, right 13.8 to 13.6 mm (v07 16.3 / 19.0). The right one has a cleaner fold, not more depth.
- **Bump behind the upper arm:** it was the nape seen past the arm in the side view, 5 to 6 mm further back than in v07; back to v07. The broad rounding below it is the shoulder blade: it stays the same with all muscle
  shortening switched off, so it follows the skeleton.
- **Failures (10):** back folds right 73 / left 75 degrees (65; straight walls alone measure most of that); front-fold arch right 93 (v07b 121), left 124 (v07b 93, worse with the deeper hollow; limit 85); **new:** right hollow
  opens by 0.59 per frame at frame 12.5 (0.5); step along the arm 10.0 / 9.8 mm (8), as in every version; three standing checks because of the accepted waist and the softened back.
- **Still seen:** faint picture lines in and below the armpits (in the source picture).

#### v08b trial (2026-12-30), not approved; v06b stays the app test candidate

Owner: "the face changes dramatically in the upright position and the chin and face become smaller", on man and woman. Everything except the skin at the front of the neck is v08.

- **Cause:** the head does not move against its bone. The solved flesh of the shoulders reached up to the chin; when the girdle rises it pushed the skin under the chin up by up to 17.6 mm and swallowed the jaw line. No check saw it: that skin is hardly stretched.
- **Fix:** `throat_lower_m`, `throat_deg`, `throat_width_m` (tissue.py): at the front of the neck the solved flesh hands over lower, sides and nape stay. v08b: `throat_lower_m=0.045,throat_deg=20:120,throat_width_m=0.09:0.14`, applied with
  `tools/hand_over.py` to the solved skins of v08. A more abrupt border (0.08, 60:110, 0.07:0.11) crumples the side of the neck. Off by default; use it in every new solve that reaches the neck.
- **New check** `face.follows_the_skull` (limits 3 / 6 mm, an assumption): v07b 16.8 and v08 16.8 mm fail; v08b 4.85 mm, a warning, at the lowest edge of the examined area on the throat.
- **All checks:** 428 / 86 / **10** of 524; the same ten failures as v08. Two places changed from ok to a small warning (squeeze 2.10 at the left chest, 2.04 between left neck and shoulder; warning from 2.0), one went from warning to ok.
- **Woman (diagnosis only, no new version):** 12.9 mm fails; the same rule with the same numbers gives 8.0 mm, still a failure. About 4 to 5 mm of it come from her own rig weights, which tie chin and jaw only about half to the head.

**Owner's decision (2026-12-30):** "Make v08b the working version and keep the female paused". v08b replaces v07b as the working development version of the man's press. It is **not** visually approved and not for production;
v06b stays the app testing candidate. The woman's chin (see above) waits until the owner starts her again. Private backup of v08b: 63 of 63 files verified by a fresh download, the file rebuilt from it is identical.

#### v09 trial (2026-12-30), not approved; v08b stays the working version

- **Owner's request:** "start on the armpit folds". One change against v08b: the skin along the armpit folds. Model, movement, hands, face and pictures are the same.
- **Cause of the sharp corner behind the armpit:** the skin of the opened fold was too soft there. The switch from "just opened" to "pulled wide" (`fold_wide_m` 0.10:0.135) was always fully on in this press, because the
  opened fold is about 160 mm wide with low arms and 280 mm at the top. Now 0.19:0.26, with firmer skin while the arms are low (right `bend_open_mm=24,bend_wide_mm=15,crease_line_bend_mm=13`; left 20 / 14 / 12; both `crease_line_wide_mm=12`).
- **New check** `armpit.corner_back` (limits 60 / 85 degrees, those of the front arch): left about 60 in v08b, 43.7 in v09; right about 30, now 23.9.
- **Solver:** a spot that cannot be kept apart is spared locally; before, the stretch limit was dropped for the whole side of that pose.
- **Checks:** 429 ok / 87 warnings / 10 failures of 526 (v08b 428 / 86 / 10 of 524). No limit was changed. Gone: arch of the left front fold (123.7 degrees, now a warning). New: outline of the left upper arm at frame 10, 47.8 degrees
  (limit 45; v08b 44.8, just below it). Worse: uneven opening of the right hollow 0.68 (v08b 0.59, limit 0.5). Still failing: both back folds (71.9 and 72.1, limit 65), arch of the right front fold (87.0, limit 85), step along both upper arms (10.1 and 9.8 mm, limit 8),
  and the three standing checks that record the deliberate change of waist and shoulder blades. Coverage INCOMPLETE: three contour checks did not examine everything.
- **To the eye** the change is modest: the corner behind the armpit is rounder; from the front nearly nothing changes.
- **App package and backup:** swap from v06b and back gives exactly the v06b app; loads, turns and plays offline in the isolated copy; `coach-docs` and `moves-database` fail there, as they do without the patch. Private backup: 73 of 73 files verified by a
  fresh download, the file rebuilt from it is identical. Not tested on a real iPhone.

#### v10 trial, begun 2026-12-30: the double lump at the front of the armpit

- **Cause:** the strip beside the old crease was given softer skin (12 to 13 mm) than the rest of the opened fold (20 to 24 mm). The skin sinks into the slot behind the chest and leaves a ledge standing beside it: two lumps.
- **Tried on single poses and dropped:** a looser hold of the skin on the flesh, laying the lips of the flesh flat (no effect), drawing the flesh taut between the lips (a web between arm and trunk), firm lips with a soft middle (a hard line at the back).
- **Remedy:** firm strip, softer middle (right `bend_open_mm=14,crease_line_bend_mm=22`; left 20 / 16): slot and ledge become one hollow. Round a did this but left a sharp corner behind the right armpit (outline of the right upper arm 86.2 degrees, limit 45).
- **Round b (= v10):** the same, and on the right the back end of the fold has a firmness of its own (`bend_back_mm=24`, new, off by default): that outline is 40.5 degrees again. The left side is that of round a.
- **Checks:** 423 ok / 95 warnings / 8 failures of 526 (v09: 429 / 87 / 10), coverage incomplete as before. No longer failing: right front arch (87.0 to 59.9 degrees), outline of the left upper arm (47.8 to 44.3). Still failing: back folds (72.8 right, 72.0 left; limit 65), opening of the right hollow (0.532; limit 0.5), step along both upper arms (10.2 and 9.7 mm; limit 8), three standing checks.
- **Price:** eight more warnings. The hollows are shallower (right 9.6 to 7.8 mm, below the 8 mm warning line; left 11.0 to 8.8 mm); right forearm dip 3.6 mm (v09 0.1, v08b 1.9).
- **Delivered 2026-12-30** for the owner's decision: film, picture sheet, offline comparison with v09, viewer, app package (exported file 19 / 19, viewer 17 / 17; in private app copies the swap from v06b and back gives the same tree, 58 of 60 app jobs pass, the other two also fail without the package). Private backup on its own branch; from a fresh download 81 of 81 checksums hold and the rebuilt file is identical.
- **Seen in the pictures:** on the right the lower outer edge of the chest is less defined than in v09, because the slot beside it is gone.
- **Found on the way:** firmness in the armpit pulls the skin of the whole upper arm along like a sleeve, about 5 mm towards the shoulder, so the skin at the bent elbow differs between versions. (Corrected while working on v11: a setting DOES act there. Skin that has lost its standing relief, as in the crook of the elbow, takes the firmness meant for the opened armpit, `bend_open_mm` / `bend_back_mm`.) Right elbow with the arm low, mean change of shape against v08b: v09 1.6 mm, v10 0.7 mm.

**Owner's decision (2026-12-30):** v10 is the new working development version, **not** approved for production. v08b and v09 stay as rollback checkpoints, v06b stays the app testing candidate.

**Quality standard set by the owner (2026-12-30), valid for all further work:** imperfections are not dismissed because they are hard to see at phone size; users can turn and zoom, so every model and animation has to withstand close inspection from every angle. Anatomical accuracy, natural movement, realistic muscle definition, clean skin and professional presentation come before speed. In practice: besides the automatic checks every candidate is looked at in close-up from all round at several points of the movement, and what is found is listed.

#### v11 trial, begun 2026-12-30, on v10

Order given by the owner: step along both upper arms; right forearm dip; both back armpit folds; armpit depth without the double lump; lower outer chest edge; opening of the right armpit. Also: why 95 warnings, and the three incomplete measurements. No limit may be weakened; movement, skeleton, neck, trapezius, waist, grip and timing stay.
- **Step:** it lies in the crook of the elbow, about 85 % down the upper arm, and is already in the flesh (skin within about 3 mm of it); without muscle action it stays (8.8 of 9.4 mm). The elbow folds in a sharp corner where a real one is bridged by tendon and fascia.
- **Incomplete measurements:** the cut at 55 % of the right upper arm is not "joined to the trunk": the measuring patch has a 10 mm gap in the armpit hollow there, so the cut never closes.
- **Forearm dip:** firmness meant for the armpit also acted in the crook of the elbow (see the correction above).
- **Cause of the step (found later the same day):** the raised arm drags the flesh of its inner side up to 56 mm towards the shoulder, because it was tied to the bone by a thin core only; the arm gets thinner and the forearm stands out as a shelf. New in `tissue.py`, off by default: `septa` (the two sheets between the muscles, with the origins of brachialis and inner triceps head, `origins_mm`) and `tendon` (the biceps tendon, slack while standing, pulls only). With `crook_deg=0:10` (the standing crease fades as soon as the elbow bends further) the step falls from 9.8 / 9.7 to 4.6 / 4.9 mm at frame 60. Stiffer skin across the crook did not help and was removed again.
- **Forearm dip:** `bend_flat_mm` (skin layer) gives skin that lost its relief outside the armpit a firmness of its own.
- **Back folds:** `back_reach_m` lets the firm skin at the back end of the fold fade out softly: 64-66 degrees at frame 15 (limit 65). A narrow firm strip alone made a kink under the arm.
- **Incomplete measurements, solved:** where the arm's own patch does not close, `Contours.sections` takes the outline of the whole body; size and forearm safeguards and all limits as before. v10 measured this way shows nothing hidden there (dent -1.3 mm, edge 7 degrees).
- **87 to 95 warnings, v09 to v10:** 12 new, 4 gone. One of the 12 is a former failure (outline of the left upper arm), 8 crossed their limit narrowly, three are real: forearm dip, shallow right hollow, surface direction of the right arm (2.8 to 5.3).
- **Sharp point at the front of the right armpit** (added by the owner): the pressed-shut fold of the standing model stays folded at its front end. `bend_front_mm` / `front_reach_m` / `fold_front_at` round that end only: tightest radius at frame 15 from 1.5 mm (v10) to 27 mm (single pose).
- **Pinched lines behind both shoulders** (added by the owner): narrow kinks of the standing model that travel with the skin, not squeezing. `fine_back_mm` / `fine_reach_m` let shapes narrower than the length fade as the fold opens; broad muscle shapes stay.
- **Small jagged marks inside the raised arms** (also in v10): the finishing step spread groups of close points flat. `spots_keep=1` leaves them as solved once the fold is open.
- **Pit at the back end of the right armpit, half-way up** (also in v10, sharper in round e): once the fold stood wide open the back end lost its own rounding. `bend_back_wide_mm` gives it a value for that state.
- **Round a, whole movement, complete coverage:** 430 ok / 90 warnings / 6 failures of 526 (v10 measured the same way: 423 / 95 / 8). Gone: step along both arms, uneven opening on the right, forearm dip. Left: back folds 66.3 / 70.1 degrees (65), edge in the outline of the left upper arm 47.3 (45), the three standing checks.
- **Rounds b to f** were stopped on purpose, each replaced by a better one.
- **Pit at the back end of the right armpit** (about frame 28, also in v10): wide open, that end fell back to `bend_wide_mm`. `bend_back_wide_mm` (new) gives it a value of its own; depth stays, the pit goes. The left side has no pit.
- **Round g, whole movement, complete coverage:** 402 ok / 113 warnings / 11 failures: rejected, not delivered. Arm steps, forearm dip, hollow depth and left back fold were good; new failures: skin stretched 3.1 / 2.3 / 2.3 times (right armpit, both shoulder blades), right front fold 109 degrees, left shoulder blade with 25 % of its definition at the top.
- **Causes of round g's failures,** found by switching settings off one at a time: (1) the firm back end reached 14 cm along the skin and flattened the shoulder blade (left now 11 cm, `bend_back_wide_mm=12`); (2) the stretch sits at single points: the tip of one standing kink and two points 0.26 mm apart. A stronger general pull (`limit_gain=300`) met the limit but brought a sharp slot back across the right armpit, so it was dropped. `slip_limit` (new, off by default) lets only such points slip along the finished surface, whose shape stays; (3) `bend_open_mm=11` made the right front fold sharp at the bottom (now 14, `bend_front_mm=24`).
- **Lesson:** single-frame trials have to report stretch, definition and fold angles as the full check does, not only the figures being worked on.
- **Round h, whole movement, complete coverage:** 417 ok / 105 warnings / 4 failures: not delivered. Three failures are the known standing checks; the fourth is the left back fold, 66.5 degrees (65). Close-up also showed a new small pinch under the left armpit with the arms low, and the right armpit was shallower than in v10 (7.3 against 7.8 mm).
- **Causes of round h's faults:** (1) the standing model has a pit 3 mm deep at one point of the left crease. The skin is told to lie flat there, but the pit holds spare skin and the limit on squeezing pushed it back in; only firm skin (`back_reach_m`) wins over that. Shortened from 14 to 11 cm it no longer reached the point. The flat left shoulder blade of round g came from `bend_back_wide_mm=28`, not from the reach. (2) `bend_open_mm=14` made the right hollow shallow at frame 18; 11 gives 9.0 mm but a sharper front fold near the bottom (79 degrees), 12.5 gives 8.1 mm and 61 degrees.
- **Lesson:** a single pose solved alone differs by up to 8 mm from the same pose in the whole movement, because neighbouring poses steady each other. Trials now run the real solver on five neighbouring poses with stored flesh (`--frames 8,9,10,11,12`, about 4 minutes); that shows the faults of the whole run (left back fold 65.4 against 66.5 degrees, pinch 49 against 50).
- **Round i, whole movement, complete coverage** (left: reach 14 cm with 12 mm; right: 12.5 mm): 411 ok / 108 warnings / 7 failures: not delivered. New failures: right forearm squeezed 4.04 times at frame 10 (4), outline of the left upper arm 49 degrees at frame 75 (45), right back fold 65.3 (65), right front fold 85.4 (85). The pinch under the left armpit is gone.
- **Cause of the first two:** in the crook of the elbow the harder pull that keeps skin in its range brought back a crossing at one pose. After 12 attempts to part it the solver dropped the limit there altogether, and the neighbouring poses followed. `contact_rounds=24` parts the crossing, so nothing is dropped (left, frames 0 to 8). `spare_share` (new, 0 = as before) would first keep a share of the pull; `spared_at` in the record says where it happened.
- **Front fold, right:** its edge is broad and flat now, so the outermost point jumps by some millimetres between cuts and the figure varies by 15 degrees and more from pose to pose. In v10 the fold is in pieces too short to be judged. The limit stays. Softer (15, 19) or firmer (32) than `bend_front_mm=24` is worse.
- **Rounds j and k, whole movement, complete coverage** (two variants for each side, both with 24 attempts; the harder pull was nowhere given up): j 413 ok / 109 warnings / 4 failures (left upper arm outline 45.03 degrees, limit 45), k 412 / 110 / 4 (light on the right elbow turns 8.8 degrees unevenly, frame 14). Each fault is on another side, so the left of k and the right of j were put together.
- **Restart of the repetition, found by measuring the joined version, not by the checks:** `close_loop.py` refused the left side, because one point at the elbow would have moved 3.04 mm (limit 3). Without it the left elbow jumped by 7.4 mm where the second repetition begins (v10 1.1 mm), and no check called it a failure. Shared out over four poses instead of five it stays within the limit (2.994 mm); the step is 2.4 mm now and falls evenly. The margin is thin. **To do:** a check for the step at the restart, and a cleaner cause (the first pose is solved from the standing body).
- **v11 = left of k, right of j, 24 attempts; whole movement, complete coverage: 411 ok / 112 warnings / 3 failures of 526** (v10 measured the same way 423 / 95 / 8). The three are the known standing checks (the copy differs from the source model on purpose).

| | v10 | v11 | limit |
|---|---|---|---|
| step along the upper arm, right / left (mm) | 10.2 / 9.7 | 6.0 / 6.4 | 8 |
| forearm dip, right (mm) | 3.56 | 0.6 | |
| back armpit fold, right / left (degrees) | 72.8 / 72.0 | 63.2 / 64.3 | 65 |
| uneven opening, right | 0.53 | 0.37 | 0.5 |
| armpit depth, shallowest, right / left (mm) | 7.8 / 8.8 | 7.3 / 9.5 | |
| armpit depth, arms low, right (mm) | about 8.2 | about 10 | |

- **Not better or worse than v10:** the right armpit is 0.5 mm shallower for a moment early in the lift (frames 18 to 24); the crease beside the bent elbow is sharper; the right front fold is close to its limit (80.6 degrees, limit 85). Of the additional warnings most are skin stretched 1.60 to 1.73 times (warning from 1.6, failure from 2.2) and skin squeezed 2.0 to 2.3 times over one centimetre (2 and 4).

- **95 to 112 warnings, v10 to v11:** 35 new, 18 gone. Of the 35: 5 were failures in v10, 4 only changed the side on which the larger value lies, 12 are skin stretched 1.60 to 1.73 times (warning from 1.6), 7 are skin squeezed 2.01 to 2.32 times (warning from 2), 7 are shapes. Real among the shapes: the elbows stand out more (12.7 / 14.3 mm, v10 10.8 / 11.2) and the muscle definition behind the right armpit fell from 64 to 45 % (failure below 30 %). The four values of how far the folds curve are higher because the folds are now in one piece and can be judged at all.

- **Seen in the pictures of v11:** one short fine line is still left behind each shoulder with the arms low (softer than in v10); two small notches at the front edge of the right armpit from low in front, also with the arms low; the elbow outline is a little more angular from the side.
- **Delivered 2026-12-31** for the owner's decision: film, picture sheet, offline comparison with v10, viewer, app package (exported file 19 / 19, viewer 17 / 17; in private app copies the swap from v06b and back gives the same tree, 58 of 60 app jobs pass, the other two also fail without the package). Private backup on its own branch; from a fresh download 118 of 118 checksums hold and the rebuilt file is identical. Software tests: 751 passed. **Next action:** wait for the owner's decision; then the check for the step at the restart, the elbow outline and the leftovers named above.

**Owner's decision (2026-12-31):** v11 is the working development checkpoint only, **not** approved for production. v10, v09 and v08b stay as rollback checkpoints, v06b stays the app testing candidate, the woman stays paused.

#### v12 trial, begun 2026-12-31, on v11

Order given by the owner: with the arms up the chest must not run into the upper arm. First direction and taper of the outer chest, the separation of chest, front shoulder and arm, and a natural front fold and hollow (no web, ridge, sharp crease or pit); find the cause before changing anything; keep what v11 gained; afterwards elbows, the lines behind the shoulders and the notches at the right armpit; add the missing check at the restart of a repetition; compare with the reference close-up under the same cameras and light, also as plain clay. No limit may be weakened.

Decided by the owner on the same day, for this man:
- The generated close-up of chest and armpit is what this region has to look like. This replaces, for this man only, the rule that generated models are no anatomical reference.
- A new man may be made from that reference, slimmer than the generated one. Of three builds shown the clearly slimmer one was chosen.
- The generator's own movement is not used: it turns bones only, and the knees of its push-up were wrong. The generated models give the **shape**, the skeleton and movement of this engine give the **movement**; both are unchanged from v11.

**Causes, measured before any change**
- **Not the skeleton:** with the arms up the arm lies 43 mm behind the notch of the breastbone, in the close-up 35 to 40 mm, and the muscle paths computed from the bones run as they should.
- **The flesh of the front shoulder was glued to the arm bone.** Its path shortens to 0.69 of its length, its flesh stayed at 1.01 and folded inwards beside the collarbone; the rounded shoulder that separates chest and arm was missing.
- **The hidden fold of the armpit was too shallow** (roof 74 mm below the joint). Above it arm and trunk were one block of flesh, so skin from 95 to 160 mm down the arm was dragged to its root: the broad hollow without an upper border that looked like a web.
- **The skin step flattened** what separation the flesh had left.
- Tuning the muscles got part of the way only. Laying the man over the reference in fixed positions got all of it, so the tuning was dropped (its rules are not part of this version).

**How v12 is made**
- The reference man in four positions (standing, bottom, half-way, full overhead; at full overhead the close-up itself, one side of it mirrored to the other) is brought to the chosen build. The engine's mesh, with more points where the shape needs them (126,108 instead of 70,209), is laid over each. Skeleton, hands, face and exercise are those of v11.
- **Movement:** a weighted sum of the three positions carried by the skeleton, with a soft time course. A first version stopped at half-way and then made the whole change within five frames; the owner saw it as a jump of chest and armpit.
- **Standing body:** the reference's armpit is an open arch. The skin needed for full overhead lies behind it in a smooth hidden fold; every triangle has its natural size (the middle of all its sizes during the movement).
- **Player's form:** four bones per point, one constant shift and fifteen shapes with one time course each (`compact.py`, `tools/compact_movement.py`). The rewritten movement *is* the movement from then on: it is what all checks measure.
- **Skin rules** (`skin_rules.py`, general, no place of any model in them): no crease sharper than the net can show; ridges and grooves no tighter than 6.5 mm; no roughness finer than the model's own; folds in the crook of the elbow no finer than the net; skin slides where single edges are overstretched; corrections fade in and out over ten frames or more.
- **Phone copy** (`thin.py`, `mobile.py`, `tools/phone_copy.py`): points that change neither shape (0.1 mm) nor light (4 degrees) are left out, in pieces of at most 65,535 points.
- **Viewer:** skin is drawn a little behind the cloth over it, else it shone through as light dots at the outline of the shorts.

The tools that lay a body over a reference are still private scripts of this man. The rules above are engine code with tests.

**Checks corrected on the way** (limits unchanged; v11 measured again for comparison)
- **New:** `smooth.restart.*` measures the step of the skin where one repetition ends and the next begins (warning from 2, failure from 3 mm per frame squared). It fails on the uncorrected v11 round that jumped, and passes v10, v11 and v12.
- **Armpit, edge line (`arch_*`):** with the arm low the check took the shallow groove between rear shoulder and triceps, 10 cm outside the joint, for the armpit. Only the stretch beside the trunk counts now. All 52 rows of v11 stay as they were.
- **Outline of the upper arm:** the middle plane of the elbow is taken from the arm itself. Two rows of v11 change: left edge 44.7 to 41.8 degrees (still a warning), right 41.3 (warning) to 10.2 (passes).

**Measured against the reference, full overhead** (chest above its lower border, front and side of the shoulder, armpit, upper arm; both sides, 3,200 cm2)

| | v11 | v12 |
|---|---|---|
| distance of the skin from the reference, half of it / 95 % (mm) | 9.0 / 29.1 | 0.16 / 2.5 |
| difference in the direction of the surface, half of it / 95 % (degrees) | 16.1 / 56.9 | 1.7 / 13.7 |

The reference was first brought to the chosen build (it is about 13 % larger); the figures compare with that fitted form.

**Rounds**
- **j, whole movement, complete coverage:** 372 ok / 148 warnings / 6 failures. The first version checked in all twelve parts; close looks showed sharp nicks in the crook of the left elbow, stretched skin at the armpits and a beaded line in the groove between chest and arm.
- **l:** elbow crease mirrored from the better side, ridges and grooves rounded to 6.5 mm, softer lips. **m, rejected:** averaging the fold of the elbow let its two walls touch, and the automatic repair of the playable form pushed out a small nub. Contact is now removed from the movement itself, not from its playable form.
- **n, not delivered:** at the bottom the chest carried a second groove, and nipples stood in two places, because its form had been joined from two sources that differ by several millimetres. The distance from the reference may now change only slowly along the skin, and each nipple is raised once, where the skin picture has it.
- **o, complete coverage:** 367 ok / 158 warnings / 5 failures. Before it the back at full overhead was corrected: two crescent dents came from the half-way form, where they belong beside the shoulder blade; at the top the blade has moved about 7 cm outwards and the reference is smooth there. The close-up itself has a straight line across the back where its source picture ended; that line is ironed out before use.
- **p = v12:** two small places at full overhead given a larger radius: an oval hollow at the roof of the armpit (it is in the reference too, but reads as a slit in the viewer) and the groove between chest and ribs. **Whole movement, complete coverage: 366 ok / 159 warnings / 5 failures of 530** (v11: 411 / 112 / 3 of 526).

| | v11 | v12 | limit |
|---|---|---|---|
| outline of the upper arm, right / left (degrees; v11 with the corrected plane) | 10.2 / 41.8 | 12.9 / 13.8 | 45 |
| outline of the forearm, right / left (degrees) | 37.9 / 39.0 | 11.7 / 9.3 | 45 |
| size of the forearm, largest change, right / left (%) | 6.5 / 8.2 | 1.8 / 1.4 | 10 |
| definition left at the rear shoulder, right / left (%) | 48 / 45 | 92 / 104 | 30 |
| definition left at the upper back, right / left (%) | 61 / 57 | 91 / 109 | 30 |
| definition left at the front shoulder, right / left (%) | 70 / 66 | 90 / 86 | 30 |
| curve of the front armpit fold, right / left (degrees) | 80.6 / 66.5 | 64.2 / 31.1 | 85 |
| armpit depth, shallowest, right / left (mm) | 7.3 / 9.5 | 8.3 / 9.8 | |
| step along the upper arm, right / left (mm) | 6.0 / 6.4 | 7.7 / 7.5 | 8 |
| back armpit fold between neighbouring cuts, right / left (degrees) | 63.2 / 64.3 | **66.1 / 70.5** | 65 |
| uneven opening, right / left | 0.37 / 0.30 | 0.45 / 0.34 | 0.5 |
| skin stretched most over one centimetre (right armpit, arm side) | 1.60 | 2.18 | 2.2 |
| skin squeezed most (crook of the left elbow) | 1.98 | 3.49 | 4 |
| restart of the repetition (mm per frame and frame) | 1.06 | 1.02 | 3 |

- **The five failures.** Three are the standing checks: the body differs from its source model on purpose (new man). Two are the back armpit fold between neighbouring cuts. There the measure leaves the fold: in one of the cuts (at -23.7 mm) the sharpest place it finds is the groove at the *front* of the arm, and on the left the figure jumps from 54 to 70 between two moments while the arm stands still. The reference itself measures 60 / 55 this way. The fold is smooth in close-up. Neither the limit nor the rule was touched; the two rows stay failures until the check is told front from back.
- **112 to 159 warnings:** 80 new, 33 gone (two of those became the failures above). 65 of the new ones are skin squeezed 2.0 to 3.5 times (limit 4) or stretched 1.6 to 2.2 times (limit 2.2) in armpit, front shoulder and front of the arm: far more shape now changes between bottom and top than in v11, and the reserve of skin is a hidden fold. Several are close to the limit (see the table). Real among the shapes, at full overhead: the groove on the inner side of the upper arm near its root (5.1 / 4.8 mm, limit 6) and the soft side below the armpit (11.2 / 12.1 mm, limit 18); the reference has both.
- **Not better than v11:** the step along the arm (still in the crook of the elbow; with fuller muscles above and below it 7.7 and 7.5 of 8 mm), the slope from neck to shoulder at full overhead is fuller than in v11, two or three fine lines at the lower edge of the front shoulder are softer than in the close-up, the navel is soft, the painted nipple lies 1 to 2 cm lower and further out than in the reference.
- **Seen in v11 only while making v12** (not reported then): fine ripples on belly and waist, dents at the throat, scratches at the right side of the neck, two hairlines beside the spine, lines of the skin picture behind both armpits, a ragged edge and light dots on the shorts, stepped lips and brows. All corrected in v12.
- **App:** the app's player had no rule for skin under cloth; single light dots showed on the shorts. The rule (six lines, already in the viewer) is part of both patches of the package now. In 24 test pictures 266 dots before, 4 after. In private app copies: the swap from v06b and back gives the same tree, a fresh installation equals the swap, 58 of 60 app jobs and 690 of 690 smoke checks pass (the other two jobs also fail without the package), loads and plays without a network, nothing is requested from outside. No test on a real phone.
- **Delivered 2026-12-31** for the owner's decision: film, picture sheets (skin, and clay beside the reference close-up), offline comparison with v11, viewer, app package. Exported file 19 / 19, viewer 17 / 17; the phone copy (22.4 of 56.0 MB) differs by 0.09 mm at most at its points and 0.66 mm between them. Private backup on a new branch of the private models repository (sources, every step from v11 to the delivered files, reports, the reference models): downloaded afresh, 511 of 511 checksums agree and the model rebuilt from it is bit for bit the delivered one. Software tests: 781 of 781 passed. The next steps are in section 5.

**Owner's decision (2026-12-31):** "Make v12 the new working version, not approved for production". v12 replaces v11 as the working development version of the man's press. It is **not** approved for production. v11, v10, v09 and v08b stay as rollback checkpoints, v06b stays the app testing candidate, the woman stays paused.

**Owner's visual approval (2026-12-31, later the same day):** "I am approving v12 as the final visual version of the male model. I am happy with its appearance and do not want any further cosmetic refinement." From then on v12 is the **approved visual baseline of the man** and the benchmark for the woman. What the approval does not cover, and what stays open:

- the five failed checks and 159 warnings stay as they are in the report; none was accepted or taken out;
- no production approval, no test on a real iPhone or Windows machine, no comparison with measured people;
- v11, v10, v09 and v08b stay as rollback checkpoints, v06b stays the app testing candidate.

**Saved and proven (2027-01-01).** The complete package of the approved man lies in the private models repository on a new branch, `assets/male-a43-v12-approved-visual-baseline-20270101` (commit `3f2b4cbf`, 891 files; the proof beside it in commit `51c946ea`). No older branch was touched. It was downloaded afresh and tested with the work folder and this repository hidden from it: all 890 checksums agree; standing model and press, both in full quality and as phone copy, come out bit for bit the same; the editable Blender source agrees with the played form within 0.0011 mm; the complete check gives the same value in every row, the five failures included; and the whole movement, built again from the fitted key shapes in 24 steps, agrees within 0.001 mm.

`tools/export_standing.py` writes the standing model of a case as its own rigged file without a movement (test: it is exactly the standing surface, and it refuses a played form that starts from another surface). It is the first half of sharing one body file between exercises.

### Shoulder press, woman (engine's copy of r78, a test source)

| Check | ok / warning / failure |
|---|---|
| all checks of the played form | 393 / 128 / **7** of 528, complete |
| exported file against the engine | 25 / 0 / 0, complete |
| viewer against the engine | 23 / 0 / 0, complete |

The 7: skin stretched at the front fold (2.8x and 2.4x), back fold (2.2x) and behind the armpit (2.3x), limit 2.2x; one sharp bend of the back fold (65.2 degrees, limit 65); forearm skin
at the seam (squeezed 2.4x); her right little finger stays open.

### Seven other movements: skeleton, equipment and hands

Measured on the bodies as the bones carry them, every frame, complete. The solved skin of these movements is still being made and is **not** covered by this table.

| Movement | Man a43 | Man 07c | Woman r78 |
|---|---|---|---|
| Romanian deadlift | 158 / 9 / 0 | 158 / 9 / 0 | 158 / 6 / 1 |
| biceps curl | 139 / 6 / 0 | 140 / 5 / 0 | 137 / 5 / 1 |
| lateral raise | 151 / 14 / 0 | 152 / 13 / 0 | 155 / 7 / 1 |
| bodyweight squat | 111 / 8 / 0 | 111 / 8 / 0 | 112 / 5 / 0 |
| bent-over row | 162 / 3 / 0 | 162 / 3 / 0 | 157 / 5 / 1 |
| bench press | 157 / 10 / 0 | 159 / 8 / 0 | 158 / 6 / 1 |
| goblet squat | 106 / 1 / 0 | 106 / 1 / 0 | 104 / 1 / 0 |

The woman's one failure is always the same: her right little finger does not close round the handle; her hands are small in the source.
All 21 came from the same seven exercise files, without a correction for a single body.

## 5. Remaining problems and the exact next action

What blocks a release is in `LIMITATIONS.md`.

**The owner's order of 2026-12-31: save the approved man completely, prove the backup, then bring the woman to the same standard with the method of v12 and with reference models of her own; then all 160 frames, one review package, and a file layout that shares one body between exercises. No other exercise.**

| State on 2027-01-01 | |
|---|---|
| man, visual baseline | v12, approved by the owner for its appearance; not approved for production |
| woman | in work again; her existing checkpoints stay untouched |
| rollback checkpoints | v11, v10, v09, v08b (older ones are kept too) |
| app testing candidate | v06b |
| approved for production | none |

Next, in this order:

1. *Done on 2027-01-01:* the package of the approved man is saved in the private models repository and proven from a fresh download (section 4).
2. **The woman, in work.** Owner's wishes of 2027-01-01: reference models made the same way as for the man; a slightly fuller bust; not as muscular as the man but slim, with subtle detail; the sports bra runs straight across the middle of the chest and does not follow the valley under it.
   - *Done:* reference models for standing, bottom, half-way and overhead in that slim build, made from pictures of her own skeleton in exactly these positions, never from the man. The clothes are taken off the references by following the edge of the cloth, so that the body under the bra exists as a surface of its own and can be inspected by itself. Her upper body has a new, even, mirror-symmetrical net of four-cornered faces, joined to her own head, hands and legs. It lies within 0.1 mm (95 % of the points) on the references in all four positions. Where a reference leans differently from her skeleton, the difference is spread as one smooth shift between trunk and arm; the skeleton stays as it is.
   - *Next:* the standing armpit with its hidden reserve of skin, the movement through the positions, the compact form, a new even skin picture with her own face kept, then bra, shorts and hair.
3. All 160 frames, comparison with the references and with the man, one review package for the owner.
4. One body file for each person and one small file for each exercise, with the same picture as the complete file.
5. The tools that lay a body over a reference become general code of the engine. Every further exercise needs them.
6. The check of the back armpit fold learns to tell front from back.
7. The owner decides whether a later version replaces v06b as the app testing candidate. `swap_v06b_to_v12.patch` in the v12 package does the exchange (the entry in the list of demonstrations and six lines of the app's player) and, reversed, gives v06b back exactly. The entry stays `pending` until the owner has approved. Then the test on a real iPhone.
8. Only then the paused exercises. Deadlift, curl and lateral raise are solved and exported; squat is solved but not played; row and bench are partly solved. All of them still with the former man.

Known open points of v12, recorded and not worked on (the owner wants no further cosmetic change): the step in the crook of the elbow (7.7 and 7.5 mm, limit 8), the slope from neck to shoulder at full overhead, soft lines at the lower edge of the front shoulder, the navel, the place of the nipples.

Private sources are stored in the private models repository, one branch for each version: `assets/male-a43-shoulder-press-v06b-20261229` (frozen) to `assets/male-a43-shoulder-press-v12-trial-20261231`, the approved man complete on `assets/male-a43-v12-approved-visual-baseline-20270101`, and `assets/paused-exercise-work-20261229`. Each version has a script that makes the same file again, bit for bit; the one of v12 was tested from a fresh download.
