# Muscles, flesh, skin and the armpit

How v0.3 makes the soft parts of the shoulder follow the bones, what was tried, and what it cannot do yet.

Code: `muscle_layer.py`, `muscle_checks.py`, `lattice.py`, `tissue.py`, `skin_layer.py`, `axilla.py`, `hand_tissue.py`, `garment.py`; data: `data/muscle_layer_v2.json`.
Tests: `tests/test_muscles.py`, `tests/test_tissue.py`, `tests/test_skin_layer.py`, `tests/test_axilla.py`, `tests/test_cloth.py`.

**This is geometry.** It says how long, thick and wide a muscle is in a pose. It does not say whether the muscle is working, how hard, or what force it makes. The attachment lines follow standard descriptions from anatomy books,
placed on this model's landmarks; they were not measured from scans.

## 1. The muscle map

Fifteen muscles or muscle parts per side: front, side and back of the deltoid; upper and lower part of the chest muscle; latissimus; teres major; infraspinatus; upper, middle and lower trapezius; serratus; biceps; long and lateral head of the triceps.

For every one the data file holds: a line of origin and a line of insertion, each fixed to its bone; the number of fibres between them; sheet or round belly; thickness; how much of either end is tendon;
which bones and surfaces the fibres have to go round; and its neighbours.

- **Fibre paths.** Every fibre takes the shortest way round its obstacles: the ribs, the ball of the joint, the shaft of the upper arm, the tip of the shoulder blade.
- **The right side of the joint.** Round a ball there are always two ways. For the latissimus and the teres major the data file also says on which side they pass: the ball on its outer lower side, carried along by the shoulder blade, and the shaft on its inner side, in the upper arm's own directions.
- **Belly and tendon.** Only the belly gets shorter or longer. Tendons keep their length.
- **Volume.** A belly that gets shorter becomes thicker, one that gets longer becomes thinner, at the same volume. A muscle never just swells because it is "used".
- **Neighbours.** All muscles share one block of flesh, so one that thickens pushes the next one aside.

Relative lengths through the press (1.00 = standing), average of all fibres, both sides alike to 0.02:

| Muscle | Male, start → top | Female, start → top | What it means for the shape |
|---|---|---|---|
| Front of the deltoid | 0.95 → 0.67 | 1.00 → 0.76 | shorter and thicker |
| Side of the deltoid | 0.88 → 0.65 | 0.92 → 0.73 | shorter and thicker: the cap of the shoulder rises |
| Back of the deltoid | 1.02 → 0.84 | 1.04 → 0.89 | a little shorter |
| Chest, upper part | 0.99 → 0.74 | 1.02 → 0.77 | shorter |
| Chest, lower part | 1.07 → 1.11 | 1.16 → 1.24 | a little longer; its lowest fibres go from slack to stretched and form the front fold |
| Latissimus | 1.25 → 1.43 | 1.28 → 1.51 | strongly stretched: the back fold |
| Teres major | 1.40 → 1.61 | 1.46 → 1.72 | strongly stretched from the start |
| Serratus | 0.94 → 0.81 | 0.91 → 0.72 | shorter: it holds the blade round the ribs |
| Triceps, long head | 1.21 → 1.16 | 1.20 → 1.18 | longer |
| Biceps | 0.85 → 0.95 | 0.89 → 0.98 | nearly unchanged at the top, shorter while the elbow is bent |

### Three checks of the muscles themselves

`muscle_checks.py` looks at every muscle at all 160 frames and half-way between them:

| Check | Limits (provisional) | Male | Female |
|---|---|---|---|
| no muscle runs through a bone | 1 / 5 mm deep | 0.0 mm / 0.0 mm | 0.0 mm / 0.0 mm |
| no muscle jumps from one moment to the next | 5 / 12 mm away from an even movement | 4.4 mm / 4.3 mm | 2.7 mm / 4.1 mm |
| the muscles that lift the arm really lift, those that lower it really lower | 3 mm lever arm in the published direction | all right; smallest 14 mm / 14 mm | all right; smallest 4 mm / 4 mm |

The third check is independent: the directions come from a study of eight cadaver arms (Ackland and others 2008, see `EVIDENCE.md`), which had no part in building the muscle lines. Only the directions are compared, because the excerpt we could read gives no sizes.
v0.2 had no muscles that shape the body, so these three checks exist for v0.3 only.

### A mistake that was found and repaired

Until the last round the latissimus and the teres major knew nothing of the ball of the joint and ran straight through it: up to 4.6 and 12.9 mm deep on the male, 13.4 and 15.1 mm on the female over the whole lift. An earlier version of this page gave 2.3 to 5.5 mm; those were readings from single poses.
Adding the ball alone was not enough: the lines then slipped to the wrong side of it while the arm went up and jumped by up to 53 mm between two half-frames. Only the fixed side cured both.

| Rule tried for these two muscles | Result |
|---|---|
| ball and shaft as obstacles, no side given | jumps of 18 to 53 mm |
| start every pose from the standing line, carried along by the bones | still slips in several arm positions |
| ball passed on the lower side only | jumps of 11 to 48 mm |
| ball passed on the inner lower side | jumps of 8 to 70 mm |
| **ball on the outer lower side, shaft on the inner side** | **no cut, no jump: in use** |

**The lower tip of the shoulder blade (v0.4, January 2027).** Latissimus and teres major run over the lower tip of the blade or beside it. The tip was a small ball these lines had to pass.
As the blade slides out from under them, a line lies on the ball in one frame and beside it in the next: jumps of 17.3 and 18.2 mm on the slim woman (limit 12), 3.8 and 3.5 mm on the man.
The lines are now laid over the ribs as if the tip were not there. Then every point is lifted straight off the flat of the blade: at the tip by as much as it still needs for 6 mm of flesh
under it, and smoothly less beside it. The lift reaches 35 mm to the side, or three times as far as the tip stands off the ribs if that is more (both are assumptions). Nothing is an obstacle any more, so no
line can flip from one side to the other. On the same movements the largest jump is now 2.5 mm on the woman and 3.4 mm on the man.

Tried on the way and dropped: a low rise of the ribs as an obstacle (woman 7.4 mm, man 10.3 mm: his tip stands 29 mm off the ribs, so the rise is as steep as a wall), a wider rise (man 9.4 mm),
and the same lift along the direction of the ribs (up to 44 mm, because that direction turns abruptly near the tip). `tests/test_muscles.py` slides a blade out from under a line in steps of 2 mm
and checks that a line over the tip keeps its ends.

**Where this holds:** on the test skeleton the lines stay steady (steps of 2 to 5 mm) for lifts from straight sideways to 60° forward with the arm turned up to 60° either way.
At 60° forward *and* turned fully outward they jump by up to 19 mm; at 90° straight forward and turned outward by about 70 mm. A front raise would need another rule for these two muscles. The jump check reports it.

## 2. The flesh

The space between ribs, blade, upper arm and skin is filled with small elastic cells (10–11 mm). Every cell resists being squeezed or stretched, keeps its volume as well as it can, and follows its muscle's change of shape.
Flesh is fastened to bone only where it is fastened in life. Elsewhere it glides: the deltoid over the head of the upper arm, the blade over the ribs, the latissimus over the ribs. The armpit is filled with very soft tissue.

## 3. The skin

Skin is not glued to the flesh. It lies on it, slides along it and spreads a stretch over a wide area instead of concentrating it in one strip. It irons out small bumps, keeps the relief of the standing model, never passes through itself,
and moves steadily from pose to pose. A crease of the standing model is forgotten once its two walls have moved apart.

Nothing here is sculpted and no vertex is named. The same rules, with the same numbers, run on both characters and both sides.

**In the standing pose all of this is exactly zero.** Measured leakage: 0.000002 mm.

**The skull carries its own skin (`neck.py`, January 2027).** Weights made by a program for a standing model let the neck carry a part of the face (on the woman's source 45 % at the mouth, 15 % at
the eyes). As soon as an exercise makes her nod, the chin gets shorter and the face looks smaller, in both models. The share of the head now follows a rule: everything above a plane from the
floor of the mouth to the base of the skull at the nape belongs to the head alone, below it the share fades out evenly over 48 mm down the neck. Places are found from the surface and
the joints, so the rule needs no numbers of a model. `tests/test_face_checks.py` tests it on a made-up head; the check `face.follows_the_skull` measures the result.

## 4. The model's own corrective shapes

Inside the area the engine solves (shoulder, armpit, upper arm, upper back), the engine's surface replaces the model's skinning and with it the model's `FOLD_*`, `ELBOW_*` and similar shapes. Outside that area they work as before.
They are not switched off across the board, and nothing is changed in the model. Why they do not fit the engine's poses is shown in `LAYERS_AND_STRETCH.md`.

## 5. The armpit

`axilla.py` lays 13 cuts through the armpit, following the arm, in every frame in which the arm is at least 60° away from the trunk. It names the parts by their position between trunk line and arm: front fold (chest muscle), back fold (latissimus and teres major),
inner wall, outer wall, hollow and its deepest point, and the transitions to chest, back and deltoid. The same rules serve both characters.

| It measures | So that it can find |
|---|---|
| length and steepness of both folds, thickness behind the crest | broken folds, sheets of skin instead of muscle |
| depth of the hollow, its change from frame to frame | collapsed or popping hollows |
| skin between joint and armpit, compared with the standing arm | webbing between arm and trunk |
| the sharpest inward corner, air between facing walls, crossings | V-shaped pinches, skin bridges |
| outline running back under itself | hooks |
| the edge of each fold from trunk to arm: height of a straight edge laid across the hollow, followed from cut to cut | corners in a fold that should be an arch |
| sharp outward and inward edges the standing model does not have | artificial ridges and creases |
| stretch and squeeze along the way blade → back fold and deltoid → front fold | torn or crowded transitions |

All limits are provisional: no published norm for them was available. Every fault in this list was built on purpose in a test, and is found.

**A measuring rule that was corrected (January 2027).** The edge of a fold used to be the line through the points where the straight edge touches. On the soft, flat back fold of a slim
woman it touches over 1 to 3 cm, and the point jumped from one end to the other: readings of up to 157° on a fold without any corner. Now the height of the straight edge itself is
followed at the place of the crest. The limits stayed the same. Largest readings over one repetition (every second frame; † every fourth):

| Version | front, old → new | back, old → new |
|---|---|---|
| man v12 | 32.7 / 30.3 → 23.4 / 23.0 | 68.3 / 70.2 → 68.2 / 68.5: the real bend of this fold is still reported |
| man v11 † | 74.7 / 54.6 → 53.0 / 50.0 | 56.8 / 25.3 → 23.2 / 23.2 |
| man v10 † | 55.7 / 56.6 → 24.6 / 49.2 | 25.8 / 35.1 → 34.6 / 23.6 |
| older body of the woman † | 27.2 / 39.6 → **78.4 / 80.2** | 36.1 / 24.5 → 60.7 / 58.9: bends forward that the old rule did not see |
| slim woman, round v1c | 15.5 / 14.0 → 34.0 / 24.9 | 157.5 / 110.5 → 44.7 / 44.7 |

## 6. What was tried, and what it did

| Mechanism | Result | Status |
|---|---|---|
| Skin slides along the flesh | removes most of the extreme stretch | in use |
| Skin that is stretched or squeezed too far pulls harder, short edges hardest | largest stretch on the male's left falls from 4.5 to 3.4 | in use |
| Sharply bent single triangles are rounded off; opened creases ironed out | ridges 186 → 102 mm, creases 247 → 189 mm (male left, solved skin) | in use |
| Points lying almost on top of each other move as one | cures a 0.69 mm edge on the male's shoulder blade; largest stretch there falls from 3.4 to 2.3 | in use |
| Ligament from the coracoid that lifts the armpit floor from 50° on | helps the shape of the floor; opens no hollow on the female | in use, experimental |
| The same ligament pulling earlier (from 30°), or with twice the force over twice the distance (man, single poses, equal terms) | the web at the start of the press falls by less than 3 %; creases fall on one side and grow on the other; the strongest setting turns inner cells inside out | tried, **not adopted** |
| Steadying the skin over time with less force, or rounding off folds from 38° instead of 50° (man's right side, ten poses) | see section 7: little and uneven difference in the creases; ridges disappear with the earlier rounding | tried, **not adopted** |
| Flesh of a stretched muscle led to the muscle's shortest way round the bones | crushes flesh between muscle and ribs, up to 125 self-crossings; the bulge behind the armpit stays | **rejected** |
| Tension along the fibres of a stretched muscle | no crossings, but no visible gain either | **rejected** |
| Taut skin may leave a groove of the flesh and span it (both sides of both models, nine single poses) | sharp creases shrink in four poses (man at the top: right 65 → 12 mm, left 286 → 99 mm), grow in two (man at frame 36: right 40 → 60 mm, left 60 → 147 mm) and are absent before and after in three; stretch rises by up to 0.04; the bulge behind the armpit stays and lens-shaped folds appear below the right armpit | tried, **not adopted** |
| Skin drawn out in one direction forgets the relief it has when standing (man's right side at the top, three strengths) | the bulge gets softer only at the stronger settings; stretch rises from 2.08 to 2.44–2.60 and squeeze from 2.03 to 3.33–3.60; notches appear beside the neck, the strongest setting makes the skin cross itself | **rejected** |
| Latissimus and teres major led round the ball of the joint on a fixed side | no more cuts through bone; the crease on top of the male's left shoulder is softer; the bulge behind the armpit stays | in use |

## 7. What it cannot do yet

- **Male, top of the lift:** a lobe of flesh hangs behind the armpit at the lower outer edge of the shoulder blade, with a fold above it. It is flesh of the latissimus region that does not get out of the way when the blade's lower corner swings forward.
- **Male, right side:** 144 mm of sharp creases (limit 120) round the armpit at the top. On the left it is 87 mm (a warning). They come from the engine's own step that steadies the skin over time:
  solving the pose of frame 36 on its own leaves 66 mm. That step is there to keep the skin from trembling from frame to frame. Weaker steadying and earlier rounding were tried on ten poses; the worst pose stays at 138 to 162 mm either way.
  The next thing to try is to steady the *flesh* under the skin instead of the skin itself.
- **Male, start position:** the skin between arm and trunk reads 2.20 times the standing arm's radius (limit 2.2) on the right and 2.16 on the left. This is the engine's own doing, not the approved model's:
  with the skin weights alone the same spot reads 1.61 and 1.57, but there the skin is torn to 4.2 times its length. With the skin held together, the pull runs over a broad sheet between arm and back, and the floor of the hollow ends up about 14 cm below the joint.
- **Female, middle of the lift:** the hollow is only 1.4 and 2.2 mm deep (at least 8 expected). Her standing model has no hidden pocket there; none of the mechanisms opens one. Changing the model is the owner's decision.
- **Stretch:** the skin between waist and upper arm must stretch at least 1.64 to 1.66 times on the male's standing surface, and still 1.51 to 1.54 times if it may slip 20 mm at both ends, whatever the method. That is the average along the way; the worst place always lies above it. The warning limit of 1.6 can therefore hardly be met without changing the model. The limit stays.
- The skin bridges up to 42 mm (male) and 35 mm (female) over the flesh below it and slides up to about 115 mm and 82 mm along it at the top. Both are more than in life.
- 194–212 of the male's inner flesh cells (52–62 of the female's) turn inside out near the top. This is not visible, but it is an error of the solver.
