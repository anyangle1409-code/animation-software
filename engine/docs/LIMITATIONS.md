# What v0.3 cannot do yet, and what comes next

Status: **DRAFT.** Nothing here is accepted. A failure stays a failure and a warning stays a warning until it is cured or the owner decides.
The tables of failures and warnings are written by `tools/compare_versions.py` from the reports.

## 1. What still fails

<!-- table: failures -->
| Version | What is wrong | Side | Area | Worst frame | Measured | In order | Comes from |
|---|---|---|---|---|---|---|---|
| Man v0.3 | No artificial creases round the armpit: sharp creases appear that the standing model does not have | right | armpit hollow | 36 | 144 mm of crease | up to 40 (fails above 120) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Armpit skin stretched like a web: the skin spans from arm to trunk like a web instead of following the joint | right | armpit hollow | 0 | 2.20 x arm radius | up to 1.7 (fails above 2.2) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Armpit hollow is open: the hollow between the two folds has filled in or collapsed | right | armpit hollow | 25.5 | 1.45 mm deep | at least 8 (fails below 3) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Armpit hollow is open: the hollow between the two folds has filled in or collapsed | left | armpit hollow | 20 | 2.15 mm deep | at least 8 (fails below 3) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin that already crosses in the source model: the source mesh is wired so that skin runs through skin before anything moves | both | forearm, hand and fingers | 0 | 131 crossing triangle pairs | none | source mesh |
<!-- end of table -->

| Failure | Reason, as far as it was measured | What could cure it | Who decides |
|---|---|---|---|
| Man, creases at the right armpit | the step that steadies the skin over time; the same pose solved on its own leaves less than half | steady the flesh under the skin, not the skin | engine work |
| Man, web at the right armpit at the start | the solved skin runs as a broad sheet between arm and back (2.20; the limit is 2.2). With skin weights alone it is 1.6, but torn | a better shape of the back armpit fold with the arm at shoulder height | engine work, then the owner's eye |
| Woman, armpit hollow closed in the middle of the lift | her standing model has no pocket under the arm; skin that is not there cannot fold in. None of the mechanisms tried opens one | a small change of the standing model at the armpit | **owner** and the female model's team |
| Woman, skin that already crosses in the source | 77 crossings in the standing model and 54 more beside them, mainly at the left thumb, which was wired to the wrong side of the wrist | new meshing of that thumb | the female model's team |

## 2. What is only a warning, and why it matters

- **Skin stretch between 1.6 and 2.2 times** in most areas of the shoulder on both models. Measured on the man's standing surface, the way from waist to upper arm *must* stretch at least 1.64 to 1.66 times to reach this pose, whatever the method. The limit of 1.6 was not moved.
- **The engine shares the pull out.** Forearm, belly, waist and shoulder-blade area of the man give more than in v0.2 (section 4 of `COMPARISON_V02_V03.md`). Nothing tears, but the forearm at 2.1 times is close to failing.
- **Body volume of the man:** −2.87 % at the top (limit 2 %).
- **Shoulder blades:** the lower outer edge stands 8.3 to 8.4 mm (man) and 11.3 to 11.5 mm (woman) off the rib model; upward rotation at the start is slightly below the published range; the man's blades turn 3° inwards where people turn outwards.
- **Clothes, shoes and hair:** small places where skin and cloth cross: 35 triangle pairs at the bra, 5 at the shorts, 327 and 300 at the shoes, 126 at the ponytail. None has more than the source already has while she stands.

## 3. What the engine does not model

**Movement**
- One exercise only: the standing dumbbell shoulder press. Other presses need a new definition; other kinds of movement need a new generator.
- The trunk and legs stand still. People bend the upper back 12 to 15° backwards and sway a little.
- Lowering is the exact reverse of lifting, and the second repetition equals the first. In people the shoulder blade follows a slightly different rhythm on the way down.
- Tiredness, breathing and the bending of the wrist under a heavier load are not modelled.

**Flesh and skin**
- One solution belongs to one exercise and one model. The shapes in the file are right for this press only.
- The muscle layer describes shape (length, thickness, direction). It says nothing about force or activation.
- The skin slides up to 115 mm (man) and 82 mm (woman) along the flesh and bridges up to 42 mm and 35 mm. Both are more than in life.
- Up to 212 inner cells of the man's flesh turn inside out at the top. This is not visible but an error of the solver.
- On the man a lobe of flesh hangs behind the armpit at the top. It is the muscle mass on the shoulder blade: its sharp lower edge belongs to the standing shape, and when the blade swings out that edge becomes an overhang. Four general cures were tried, two in the flesh and two in the skin; none removed it without harm elsewhere (`MUSCLES_AND_SKIN.md`, section 6). The next idea is a muscle there that changes its shape as it lengthens.
- Hair, shoes and shorts are carried along or fitted; there is no cloth or hair movement.
- The hand has one shape for the whole exercise. Fingers do not tighten or loosen.
- The man's fingertips end at the front of the handle instead of curling back to the palm, and the woman's left thumb is a short stump below it. The handle is enclosed in all four hands, but it does not look like a firm fist (`ELBOW_AND_PRESS.md`, section 5).

**Checks**
- The rib cage is a calibrated approximation, not a scan. Distances to it are distances to that model.
- The readings "fold runs without a break" and "ridge" at the armpit jump between neighbouring cuts. Their size is right to about ten degrees or ten millimetres, not better.
- The turn of the forearm is certain to about 10°.
- Limits marked "provisional" rest on our own judgement.
- Coverage is complete for frames and half-frames of this file. It says nothing about other speeds or blends with other animations.

**Evidence**
- The studies were read in search excerpts, not in full: the literature sites cannot be reached from here. Each value says so.
- The files of the earlier shoulder investigation ("a41") were not available. The import is ready (`A41_IMPORT.md`).

**Devices**
- Not tested on a real iPhone, on a real iPad or on Windows. The viewer was tested in a desktop browser at phone size, without a graphics card.

## 4. Findings about the source models

For the teams that work on them. Nothing was changed in any source file.

**Woman (r78)**
- Both thumbs are stored inside out; the left one is wired to the back of the wrist. The engine repairs its own copy only.
- The body mesh with the baked press pose looks like the finished body and is easy to pick by mistake. That happened in v0.2.
- The shoulder joint lies only about 26 mm under the skin (at least 28 expected).
- `BICEPS_R51` is the exact reverse of `SHOULDER_BULGE_FIX_R29` where both act. `ELBOW_POINT` is switched on but empty. The forearm shape is stored twice and both are on.
- Every shape is triggered by one height or one distance, so in other exercises they would act in the wrong pose.
- The look of the shoulder depends on smoothing that exists only in Blender and moves the skin by centimetres (`SMOOTHING_STUDY.md`).
- The mask of the bra points to the other bra design. Bra hems, shorts, shoes and ponytail cross themselves a little in the source.
- The file was saved at full breath.

**Man (07c, approved standing model)**
- All faces are stored flat-shaded, which caused the faceted look.
- The armpit shapes `FOLD_*` exist only on his left side, are triggered by either arm and by the twist of the arm as well as its height.
- Turning modes of the bones are mixed (21 of one kind, 60 of another). That is what stopped the `scap_glide` bones from turning in v0.2.
- The knuckle joint of the little finger lies outside the hand, about 17 mm (right) and 12 mm (left) behind the skin. The right ring finger's lies about 4 mm outside. These fingers swing too wide and cannot close firmly round a handle.
- A small pit below each collarbone. A few points of the shoulder-blade area lie less than 2 mm apart.

**Dumbbell**
- The colour border between steel and rubber at the end of the handle is jagged in the asset itself.

## 5. Decisions only the owner can make

1. Whether the look of these two animations is good enough to go on in this direction. The numbers cannot decide that.
2. Whether the woman's standing model may get a small armpit pocket.
3. Whether the engine's files may be tried inside the Home Gym PT app, which is the only sensible way to run the viewer on an iPhone (`PORTABILITY.md`).
4. Whether the missing a41 files can be found.

## 6. Next steps, in order

1. The owner's review of the two drafts at normal speed.
2. Steadying the flesh instead of the skin (creases), and the back armpit fold at the start position (web).
3. A trunk that moves a little, and a lowering phase with its own rhythm.
4. Corrected turning points for the man's fingers in his model adapter, so that the hand closes to a firm fist. His source file stays untouched.
5. The two source corrections for the woman (thumb, armpit pocket), if approved.
6. A test on a real iPhone and on Windows.
7. Only then other exercises.

## 7. Every remaining warning

<!-- table: warnings -->
| Version | What is wrong | Side | Area | Worst frame | Measured | In order | Comes from |
|---|---|---|---|---|---|---|---|
| Man v0.3 | Back fold runs without a break: the back fold breaks off instead of running on from back to arm | right | back armpit fold | 12 | 51.9 degrees steep | up to 50 (fails above 65) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Back fold runs without a break: the back fold breaks off instead of running on from back to arm | left | back armpit fold | 11 | 53.8 degrees steep | up to 50 (fails above 65) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Front fold runs without a break: the front fold breaks off instead of running on from chest to arm | right | front armpit fold | 14.5 | 60.8 degrees steep | up to 50 (fails above 65) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Front fold runs without a break: the front fold breaks off instead of running on from chest to arm | left | front armpit fold | 18.5 | 52.6 degrees steep | up to 50 (fails above 65) | layer 8b: played form: four weights and a few shapes |
| Man v0.3 | No artificial creases round the armpit: sharp creases appear that the standing model does not have | left | armpit hollow | 32.5 | 87.1 mm of crease | up to 40 (fails above 120) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | The hollow opens steadily: the hollow pops from one moment to the next | right | armpit hollow | 17 | 0.26 x change per frame | up to 0.25 (fails above 0.5) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | No artificial ridges round the armpit: sharp ridges appear that the standing model does not have | right | armpit hollow | 18 | 29.9 mm of ridge | up to 20 (fails above 60) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | No artificial ridges round the armpit: sharp ridges appear that the standing model does not have | left | armpit hollow | 37 | 36.7 mm of ridge | up to 20 (fails above 60) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeeze: from the shoulder muscle into the front fold: the skin is squeezed together here | right | from the shoulder muscle into the front fold | 39 | 2.05 x shorter | up to 2 (fails above 4) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeeze: from the shoulder muscle into the front fold: the skin is squeezed together here | left | from the shoulder muscle into the front fold | 33.5 | 2.45 x shorter | up to 2 (fails above 4) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: from the shoulder muscle into the front fold: the skin is stretched too far here | left | from the shoulder muscle into the front fold | 28 | 1.77 x rest length | up to 1.6 (fails above 2.2) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Armpit skin stretched like a web: the skin spans from arm to trunk like a web instead of following the joint | left | armpit hollow | 0 | 2.16 x arm radius | up to 1.7 (fails above 2.2) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Hand sinking into the dumbbell: the hand passes into the metal | left | hand | 24.5 | 2.12 mm inside at the deepest place | up to 2, soft skin gives (fails above 4) | grip |
| Man v0.3 | Collarbone moving backward matches published measurements: outside the range measured in people | right | shoulders | 0 | 5.20 deg | 5.3 to 15.4 | shoulder-girdle solver |
| Man v0.3 | Collarbone moving backward matches published measurements: outside the range measured in people | left | shoulders | 0 | 5.01 deg | 5.2 to 15.2 | shoulder-girdle solver |
| Man v0.3 | Shoulder blade turning outward matches published measurements: outside the range measured in people | right | shoulders | 72 | −3.23 deg | −0.6 to 19.4 | shoulder-girdle solver |
| Man v0.3 | Shoulder blade turning outward matches published measurements: outside the range measured in people | left | shoulders | 70 | −3.41 deg | −0.7 to 21.4 | shoulder-girdle solver |
| Man v0.3 | Shoulder blade turning upward matches published measurements: outside the range measured in people | left | shoulders | 0 | 13.4 deg | 13.5 to 19.9 | shoulder-girdle solver |
| Man v0.3 | Shoulder blade stays on the ribs (no winging): the outer border, lower part lifts off the rib model | right | upper back | 39 | 8.33 mm | up to 8 | scapular solver |
| Man v0.3 | Shoulder blade stays on the ribs (no winging): the outer border, lower part lifts off the rib model | left | upper back | 39 | 8.39 mm | up to 8 | scapular solver |
| Man v0.3 | Skin squeezing: armpit hollow: the skin is squeezed together too much here | right | armpit hollow | 38 | 2.90 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: armpit hollow: the skin is squeezed together too much here | left | armpit hollow | 35 | 2.06 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: armpit, chest-wall side: the skin is squeezed together too much here | right | armpit, chest-wall side | 39 | 3.05 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: armpit, chest-wall side: the skin is squeezed together too much here | left | armpit, chest-wall side | 33.5 | 2.91 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: armpit, arm side: the skin is squeezed together too much here | right | armpit, arm side | 37 | 2.19 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: armpit, arm side: the skin is squeezed together too much here | left | armpit, arm side | 36 | 2.46 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: back armpit fold: the skin is squeezed together too much here | right | back armpit fold | 38 | 2.88 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: back armpit fold: the skin is squeezed together too much here | left | back armpit fold | 33.5 | 2.71 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: chest (pectoralis): the skin is squeezed together too much here | right | chest (pectoralis) | 39 | 2.07 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: chest (pectoralis): the skin is squeezed together too much here | left | chest (pectoralis) | 39 | 2.25 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: front armpit fold: the skin is squeezed together too much here | left | front armpit fold | 33.5 | 2.04 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: front of the shoulder (front deltoid): the skin is squeezed together too much here | right | front of the shoulder (front deltoid) | 35 | 2.14 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: front of the shoulder (front deltoid): the skin is squeezed together too much here | left | front of the shoulder (front deltoid) | 34 | 2.24 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: hand and fingers: the skin is squeezed together too much here | right | hand and fingers | 33 | 2.17 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: hand and fingers: the skin is squeezed together too much here | left | hand and fingers | 13 | 2.16 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: broad back muscle (latissimus): the skin is squeezed together too much here | right | broad back muscle (latissimus) | 33 | 2.23 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: broad back muscle (latissimus): the skin is squeezed together too much here | left | broad back muscle (latissimus) | 35 | 2.15 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: shoulder-blade area: the skin is squeezed together too much here | right | shoulder-blade area | 12 | 2.79 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: shoulder-blade area: the skin is squeezed together too much here | left | shoulder-blade area | 39 | 3.06 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: side of the rib cage: the skin is squeezed together too much here | left | side of the rib cage | 30.5 | 2.50 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: side of the shoulder (middle deltoid): the skin is squeezed together too much here | right | side of the shoulder (middle deltoid) | 35 | 2.17 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing: side of the shoulder (middle deltoid): the skin is squeezed together too much here | left | side of the shoulder (middle deltoid) | 30.5 | 2.06 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin squeezing, whole shoulder (area as defined in v0.2): the skin is squeezed together too much | both | shoulder and upper arm | 39 | 2.20 x | up to 2 | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: armpit hollow: the skin is stretched too far here | right | armpit hollow | 37 | 1.95 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: armpit hollow: the skin is stretched too far here | left | armpit hollow | 36 | 1.78 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: armpit, chest-wall side: the skin is stretched too far here | right | armpit, chest-wall side | 35 | 1.69 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: armpit, chest-wall side: the skin is stretched too far here | left | armpit, chest-wall side | 31 | 1.68 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: armpit, arm side: the skin is stretched too far here | right | armpit, arm side | 35.5 | 1.94 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: armpit, arm side: the skin is stretched too far here | left | armpit, arm side | 35.5 | 1.97 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: back armpit fold: the skin is stretched too far here | right | back armpit fold | 39 | 1.67 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: back armpit fold: the skin is stretched too far here | left | back armpit fold | 35 | 1.71 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: back of the shoulder (rear deltoid): the skin is stretched too far here | right | back of the shoulder (rear deltoid) | 0 | 1.69 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: back of the shoulder (rear deltoid): the skin is stretched too far here | left | back of the shoulder (rear deltoid) | 15 | 1.75 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: belly and waist: the skin is stretched too far here | right | belly and waist | 33 | 2.01 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: belly and waist: the skin is stretched too far here | left | belly and waist | 39 | 1.93 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: elbow: the skin is stretched too far here | right | elbow | 39 | 1.76 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: elbow: the skin is stretched too far here | left | elbow | 39 | 1.77 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: forearm: the skin is stretched too far here | right | forearm | 39 | 2.11 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: forearm: the skin is stretched too far here | left | forearm | 39 | 2.10 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: front armpit fold: the skin is stretched too far here | right | front armpit fold | 39 | 1.72 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: front armpit fold: the skin is stretched too far here | left | front armpit fold | 30.5 | 1.79 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: front of the shoulder (front deltoid): the skin is stretched too far here | left | front of the shoulder (front deltoid) | 28 | 1.77 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: hand and fingers: the skin is stretched too far here | left | hand and fingers | 33 | 1.73 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: broad back muscle (latissimus): the skin is stretched too far here | right | broad back muscle (latissimus) | 33 | 2.13 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: broad back muscle (latissimus): the skin is stretched too far here | left | broad back muscle (latissimus) | 39 | 2.14 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: lower back: the skin is stretched too far here | right | lower back | 33 | 1.91 x | up to 1.6x (fails above 2.2x) | layer 4: bones and skin weights alone |
| Man v0.3 | Skin stretch: lower back: the skin is stretched too far here | left | lower back | 39 | 1.99 x | up to 1.6x (fails above 2.2x) | layer 4: bones and skin weights alone |
| Man v0.3 | Skin stretch: elsewhere: the skin is stretched too far here | right | elsewhere | 31.5 | 1.68 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: elsewhere: the skin is stretched too far here | left | elsewhere | 30 | 1.69 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: shoulder-blade area: the skin is stretched too far here | right | shoulder-blade area | 0 | 1.77 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: shoulder-blade area: the skin is stretched too far here | left | shoulder-blade area | 16 | 1.80 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: side of the rib cage: the skin is stretched too far here | right | side of the rib cage | 33 | 1.61 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: side of the rib cage: the skin is stretched too far here | left | side of the rib cage | 39 | 1.61 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: below the shoulder blade (teres major): the skin is stretched too far here | right | below the shoulder blade (teres major) | 39 | 1.65 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: below the shoulder blade (teres major): the skin is stretched too far here | left | below the shoulder blade (teres major) | 39 | 1.68 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: back of the upper arm (triceps): the skin is stretched too far here | right | back of the upper arm (triceps) | 38 | 1.78 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: back of the upper arm (triceps): the skin is stretched too far here | left | back of the upper arm (triceps) | 35 | 1.81 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: front of the upper arm (biceps): the skin is stretched too far here | right | front of the upper arm (biceps) | 39 | 1.75 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch: front of the upper arm (biceps): the skin is stretched too far here | left | front of the upper arm (biceps) | 39 | 1.92 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Skin stretch, whole shoulder (area as defined in v0.2): the skin is stretched too far | both | shoulder and upper arm | 35.5 | 1.85 x | up to 1.6 | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Body volume stays the same: the body grows or shrinks | both | whole body | 39 | 2.87 % change | up to 2 | layer 4: bones and skin weights alone |
| Woman v0.3 | No artificial creases round the armpit: sharp creases appear that the standing model does not have | right | armpit hollow | 39 | 62.5 mm of crease | up to 40 (fails above 120) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: from the shoulder blade into the back fold: the skin is stretched too far here | right | from the shoulder blade into the back fold | 39 | 1.68 x rest length | up to 1.6 (fails above 2.2) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: from the shoulder blade into the back fold: the skin is stretched too far here | left | from the shoulder blade into the back fold | 36 | 1.68 x rest length | up to 1.6 (fails above 2.2) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin showing through: HGPT_Female_SportsBra_Supplied: skin and cloth pass through each other where it can be seen | both | clothing | 27 | 35 crossing triangle pairs | none | garment |
| Woman v0.3 | Skin showing through: HGPT_Female_Shorts_Supplied: skin and cloth pass through each other where it can be seen | both | clothing | 0 | 5 crossing triangle pairs | none | garment |
| Woman v0.3 | Skin showing through: HGPT_Female_Shoe_Trainer_L: skin and cloth pass through each other where it can be seen | both | shoes | 0 | 327 crossing triangle pairs | none | garment |
| Woman v0.3 | Skin showing through: HGPT_Female_Shoe_Trainer_R: skin and cloth pass through each other where it can be seen | both | shoes | 0 | 300 crossing triangle pairs | none | garment |
| Woman v0.3 | Skin showing through: HGPT_Female_Ponytail: skin and cloth pass through each other where it can be seen | both | hair | 0 | 126 crossing triangle pairs | none | garment |
| Woman v0.3 | Hand sinking into the dumbbell: the hand passes into the metal | left | hand | 26.5 | 2.23 mm inside at the deepest place | up to 2, soft skin gives (fails above 4) | grip |
| Woman v0.3 | Shoulder blade turning upward matches published measurements: outside the range measured in people | right | shoulders | 0 | 13.2 deg | 13.6 to 20.1 | shoulder-girdle solver |
| Woman v0.3 | Shoulder blade turning upward matches published measurements: outside the range measured in people | left | shoulders | 0 | 13.2 deg | 13.6 to 20.1 | shoulder-girdle solver |
| Woman v0.3 | Shoulder blade stays on the ribs (no winging): the outer border, lower part lifts off the rib model | right | upper back | 39 | 11.3 mm | up to 8 | scapular solver |
| Woman v0.3 | Shoulder blade stays on the ribs (no winging): the outer border, lower part lifts off the rib model | left | upper back | 39 | 11.5 mm | up to 8 | scapular solver |
| Woman v0.3 | Skin squeezing: armpit, chest-wall side: the skin is squeezed together too much here | right | armpit, chest-wall side | 39 | 2.21 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin squeezing: armpit, chest-wall side: the skin is squeezed together too much here | left | armpit, chest-wall side | 39 | 2.20 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin squeezing: side of the shoulder (middle deltoid): the skin is squeezed together too much here | right | side of the shoulder (middle deltoid) | 34 | 2.03 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin squeezing: side of the shoulder (middle deltoid): the skin is squeezed together too much here | left | side of the shoulder (middle deltoid) | 39 | 2.15 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin squeezing: below the shoulder blade (teres major): the skin is squeezed together too much here | right | below the shoulder blade (teres major) | 36 | 2.03 x | up to 2x (fails above 4x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: armpit hollow: the skin is stretched too far here | right | armpit hollow | 33 | 1.94 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: armpit hollow: the skin is stretched too far here | left | armpit hollow | 29.5 | 1.78 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: armpit, chest-wall side: the skin is stretched too far here | right | armpit, chest-wall side | 33 | 1.91 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: armpit, chest-wall side: the skin is stretched too far here | left | armpit, chest-wall side | 31 | 1.74 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: armpit, arm side: the skin is stretched too far here | right | armpit, arm side | 36 | 1.78 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: armpit, arm side: the skin is stretched too far here | left | armpit, arm side | 29.5 | 1.77 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: back armpit fold: the skin is stretched too far here | right | back armpit fold | 39 | 1.69 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: back armpit fold: the skin is stretched too far here | left | back armpit fold | 39 | 1.67 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: belly and waist: the skin is stretched too far here | left | belly and waist | 39 | 1.64 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: chest (pectoralis): the skin is stretched too far here | right | chest (pectoralis) | 32 | 1.60 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: chest (pectoralis): the skin is stretched too far here | left | chest (pectoralis) | 33 | 1.63 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: front armpit fold: the skin is stretched too far here | right | front armpit fold | 39 | 1.61 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: front of the shoulder (front deltoid): the skin is stretched too far here | right | front of the shoulder (front deltoid) | 39 | 1.61 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: hand and fingers: the skin is stretched too far here | right | hand and fingers | 13 | 1.74 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: hand and fingers: the skin is stretched too far here | left | hand and fingers | 23 | 1.76 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: broad back muscle (latissimus): the skin is stretched too far here | right | broad back muscle (latissimus) | 39 | 1.67 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: broad back muscle (latissimus): the skin is stretched too far here | left | broad back muscle (latissimus) | 39 | 1.71 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: side of the rib cage: the skin is stretched too far here | right | side of the rib cage | 34 | 1.60 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: side of the rib cage: the skin is stretched too far here | left | side of the rib cage | 35 | 1.60 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: side of the shoulder (middle deltoid): the skin is stretched too far here | right | side of the shoulder (middle deltoid) | 39 | 1.65 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: below the shoulder blade (teres major): the skin is stretched too far here | right | below the shoulder blade (teres major) | 39 | 1.65 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: below the shoulder blade (teres major): the skin is stretched too far here | left | below the shoulder blade (teres major) | 22.5 | 1.76 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: back of the upper arm (triceps): the skin is stretched too far here | right | back of the upper arm (triceps) | 31.5 | 1.62 x | up to 1.6x (fails above 2.2x) | layer 8b: played form: four weights and a few shapes |
| Woman v0.3 | Skin stretch: front of the upper arm (biceps): the skin is stretched too far here | right | front of the upper arm (biceps) | 34 | 1.62 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: front of the upper arm (biceps): the skin is stretched too far here | left | front of the upper arm (biceps) | 34 | 1.62 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: upper back: the skin is stretched too far here | right | upper back | 39 | 1.64 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch: upper back: the skin is stretched too far here | left | upper back | 39 | 1.63 x | up to 1.6x (fails above 2.2x) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin stretch, whole shoulder (area as defined in v0.2): the skin is stretched too far | both | shoulder and upper arm | 35 | 1.69 x | up to 1.6 | layer 8: the engine's flesh, skin and hands |
<!-- end of table -->
