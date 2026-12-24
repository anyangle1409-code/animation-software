# Muscles, flesh, skin and the armpit

How v0.3 makes the soft parts of the shoulder follow the bones, what was tried, and what it cannot do yet.

Code: `muscle_layer.py`, `lattice.py`, `tissue.py`, `skin_layer.py`, `axilla.py`, `hand_tissue.py`, `garment.py`; data: `data/muscle_layer_v2.json`.
Tests: `tests/test_tissue.py`, `tests/test_skin_layer.py`, `tests/test_axilla.py`, `tests/test_cloth.py`.

**This is geometry.** It says how long, thick and wide a muscle is in a pose. It does not say whether the muscle is working, how hard, or what force it makes. The attachment lines follow standard descriptions from anatomy books,
placed on this model's landmarks; they were not measured from scans.

## 1. The muscle map

Fifteen muscles or muscle parts per side: front, side and back of the deltoid; upper and lower part of the chest muscle; latissimus; teres major; infraspinatus; upper, middle and lower trapezius; serratus; biceps; long and lateral head of the triceps.

For every one the data file holds: a line of origin and a line of insertion, each fixed to its bone; the number of fibres between them; sheet or round belly; thickness; how much of either end is tendon;
which bones and surfaces the fibres have to go round; and its neighbours.

- **Fibre paths.** Every fibre takes the shortest way that does not cut through the ribs, the ball of the joint or the shaft of the upper arm.
- **Belly and tendon.** Only the belly gets shorter or longer. Tendons keep their length.
- **Volume.** A belly that gets shorter becomes thicker, one that gets longer becomes thinner, at the same volume. A muscle never just swells because it is "used".
- **Neighbours.** All muscles share one block of flesh, so one that thickens pushes the next one aside.

Relative lengths through the press (1.00 = standing), start → top:

| Muscle | Male | What it means for the shape |
|---|---|---|
| Deltoid (three parts) | 0.62 – 0.94 | shorter and thicker: the cap of the shoulder rises |
| Chest, upper part | 0.71 – 0.77 | shorter |
| Chest, lower part | 0.83 → 1.38 | goes from slack to stretched: the front fold |
| Latissimus | 1.04 → 1.51 | strongly stretched: the back fold |
| Teres major | 1.43 – 1.51 | strongly stretched from the start |
| Triceps, long head | 1.13 – 1.20 | a little longer |
| Biceps | 0.94 – 0.95 | nearly unchanged |

The woman's figures are similar (latissimus up to 1.61, teres major up to 1.64). Fibres that still cut a little into a bone model: latissimus 2.3 mm and teres major 3.2 mm on the male, teres major 5.5 mm on the female; all others 0.

## 2. The flesh

The space between ribs, blade, upper arm and skin is filled with small elastic cells (10–11 mm). Every cell resists being squeezed or stretched, keeps its volume as well as it can, and follows its muscle's change of shape.
Flesh is fastened to bone only where it is fastened in life. Elsewhere it glides: the deltoid over the head of the upper arm, the blade over the ribs, the latissimus over the ribs. The armpit is filled with very soft tissue.

## 3. The skin

Skin is not glued to the flesh. It lies on it, slides along it and spreads a stretch over a wide area instead of concentrating it in one strip. It irons out small bumps, keeps the relief of the standing model, never passes through itself,
and moves steadily from pose to pose. A crease of the standing model is forgotten once its two walls have moved apart.

Nothing here is sculpted and no vertex is named. The same rules, with the same numbers, run on both characters and both sides.

**In the standing pose all of this is exactly zero.** Measured leakage: 0.000002 mm.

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
| sharp outward and inward edges the standing model does not have | artificial ridges and creases |
| stretch and squeeze along the way blade → back fold and deltoid → front fold | torn or crowded transitions |

All limits are provisional: no published norm for them was available. Every fault in this list was built on purpose in a test, and is found.

## 6. What was tried, and what it did

| Mechanism | Result | Status |
|---|---|---|
| Skin slides along the flesh | removes most of the extreme stretch | in use |
| Skin that is stretched or squeezed too far pulls harder, short edges hardest | largest stretch on the male's left falls from 4.5 to 3.4 | in use |
| Sharply bent single triangles are rounded off; opened creases ironed out | ridges 186 → 102 mm, creases 247 → 189 mm (male left, solved skin) | in use |
| Points lying almost on top of each other move as one | cures a 0.69 mm edge on the male's shoulder blade; largest stretch there falls from 3.4 to 2.3 | in use |
| Ligament from the coracoid that lifts the armpit floor from 50° on | helps the shape of the floor; opens no hollow on the female | in use, experimental |
| Flesh of a stretched muscle led to the muscle's shortest way round the bones | crushes flesh between muscle and ribs, up to 125 self-crossings; the bulge behind the armpit stays | **rejected** |
| Tension along the fibres of a stretched muscle | no crossings, but no visible gain either | **rejected** |

## 7. What it cannot do yet

- **Male, top of the lift:** a lobe of flesh hangs behind the armpit at the lower outer edge of the shoulder blade, with a fold above it. It is flesh of the latissimus region that does not get out of the way when the blade's lower corner swings forward.
- **Male, left side:** 89 mm of sharp ridges (limit 60) and 142 mm of sharp creases (limit 120) round the armpit at the top.
- **Male, start position:** the skin between arm and trunk reads 2.20 times the standing arm's radius (limit 2.2). The standing model already joins arm and back down to about 160–170 mm below the joint, so little can be done without changing the approved model.
- **Female, middle of the lift:** the hollow is only 1.3 and 2.1 mm deep (at least 8 expected). Her standing model has no hidden pocket there; none of the mechanisms opens one. Changing the model is the owner's decision.
- **Stretch:** the least stretch any method could reach on the male's standing surface is about 1.61–1.62 even with 20 mm of slip at both ends. The warning limit of 1.6 can therefore not be met without changing the model. The limit stays.
- The skin bridges up to 40 mm over the flesh below it and slides up to about 115 mm (male) and 80 mm (female) along it at the top. Both are more than in life.
- 184–194 of the male's inner flesh cells (53–64 of the female's) turn inside out at the top. This is not visible, but it is an error of the solver.
