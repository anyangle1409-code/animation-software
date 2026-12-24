# v0.2 against v0.3

**Neither version is approved.** Everything here is DRAFT. This document shows what v0.3 changed, what became worse, and what still fails.
All tables are written by `tools/compare_versions.py` straight from the check reports. **Bold** = fails, *slanted* = warning, plain = in order; right / left side of the person, or one value when both sides are alike.

## 1. How the comparison was kept fair

- v0.2 was not taken at its word. Its two movements were run again through the same checks as v0.3: all 160 frames and the 159 moments half-way between them, every point and triangle.
- Same limits for both. No limit was loosened.
- Same dumbbell for both: the dimensions measured on the approved dumbbell. v0.2 had been checked against invented round plates.
- Same frames, same timing marks (rack, press, lockout, lowering, twice), same cameras and light in every picture.
- Same model sources. The man is the approved 07c in both.

The woman needs three columns. v0.2 was built on the wrong body mesh of her file, one with the source's own press pose baked into it. That is why her shoulders looked raised.

| Column | Body | Movement |
|---|---|---|
| Woman v0.2 as delivered | the wrong, baked body | v0.2 |
| Woman, v0.2 movement on the right body | the correct standing body | v0.2 |
| Woman v0.3 | the correct standing body | v0.3 |

The step from the first to the second column is a **correction of the model source**, not an achievement of the new engine. Only the step from the second to the third is.

## 2. At a glance

Number of checks in order / with a warning / that fail:

<!-- table: totals -->
| | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|
| skeleton and movement | 37 / 14 / 35 | 79 / 7 / 0 | 50 / 8 / 26 | 50 / 8 / 26 | 80 / 4 / 0 |
| muscle lines | – | 6 / 0 / 0 | – | – | 6 / 0 / 0 |
| skin | 37 / 33 / 39 | 48 / 61 / 0 | 31 / 20 / 58 | 44 / 20 / 45 | 75 / 33 / 1 |
| armpits | 24 / 12 / 6 | 28 / 12 / 2 | 21 / 3 / 18 | 29 / 3 / 12 | 39 / 3 / 2 |
| clothes | – | – | 12 / 4 / 4 | 12 / 4 / 4 | 15 / 5 / 0 |
| hands and dumbbells | 8 / 0 / 9 | 16 / 1 / 0 | 9 / 0 / 8 | 9 / 0 / 8 | 16 / 1 / 0 |
| **all checks: in order / warning / fails** | **106 / 59 / 89** | **177 / 81 / 2** | **123 / 35 / 114** | **144 / 35 / 95** | **231 / 46 / 3** |
| number of checks | 254 | 260 | 272 | 274 | 280 |
| looked at | everything | everything | everything | everything | everything |
<!-- end of table -->

What became of every single check:

<!-- table: change -->
| From → to | was | in order now | warning now | fails now |
|---|---|---|---|---|
| Man v0.2 → Man v0.3 | failed: 89 | 52 | 36 | 1 |
| Man v0.2 → Man v0.3 | warning: 59 | 27 | 31 | 1 |
| Man v0.2 → Man v0.3 | in order: 106 | 92 | 14 | 0 |
| | only in one of the two: 0 old, 6 new | | | |
| Woman, v0.2 movement on the right body → Woman v0.3 | failed: 95 | 61 | 31 | 3 |
| Woman, v0.2 movement on the right body → Woman v0.3 | warning: 35 | 27 | 8 | 0 |
| Woman, v0.2 movement on the right body → Woman v0.3 | in order: 144 | 137 | 7 | 0 |
| | only in one of the two: 0 old, 6 new | | | |
<!-- end of table -->

The muscle-line checks exist only for v0.3, because v0.2 had no muscle lines that could be checked this way.

## 3. Six kinds of change, kept apart

**Software improvements** (they work for any model and any arm exercise)
- Flesh and skin of shoulder and arm are solved instead of only following the bones. This removes the tearing and all crossings that the movement causes.
- The hand is fitted to the real handle by distance to its surface, over the whole skin and not only at its points. The thumb is closed by the gap measured between the real skins. The dumbbell is rigid with the hand.
- Clothes are fitted to the skin that is really played.
- Every bone has exactly one owner. The male's `scap_glide` bones, which in v0.2 slid but did not turn with the shoulder blade, now follow it exactly once.
- Every finding names the step that caused it, found by measuring each layer.

**Improvements that belong to one model** (kept in its adapter or its private data, not in the engine)
- Landmarks and rib cage measured on each model again.
- Woman: the correct body mesh; both thumbs, stored inside out in the source, repaired in the engine's copy; the right hiding group for the bra.
- Man: bone owners for `scap_glide`; the names of his shapes, whose `_L` means the person's right.

**Corrections of the measurement** (the movement did not change, only what we know about it)

| What v0.2 said about itself | The same movement, measured completely | Why they differ |
|---|---|---|
| shoulder-blade joint closed: 0.00 mm; no bone drifts | man: breastbone 19.4 mm, collarbone end 5.9 mm, elbow 17.4 mm, wrist 21.8 mm apart | it looked at the start points of the bones, which cannot drift by construction, not at the joint surfaces of the body |
| lower corner of the man's shoulder blade 19.9 / 15.8 mm "into the thorax" | not proven, and not the fault: that corner stood 27 to 29 mm **off** the ribs, while the upper corner was pressed 23.1 / 21.7 mm **into** them | measured against the moving back skin instead of ribs |
| crossing skin: shoulder 3 (man), 56 (woman) | 25 and 178 | another area, and four-cornered faces counted instead of triangles |
| crossing skin: hands 217 (man), 631 (woman) | 413 and 819 | the same |
| elbow skin and sideways bending: nothing reported | 228 and 199 crossings; elbows bent sideways by up to 27.9° (man) and 7.9° (woman) | never looked at |
| hand more than 4 mm inside the handle: 120 / 93 points (man), 323 / 315 (woman) | 195 / 156 and 430 / 456 | the dumbbell's heads are now counted too |
| body in a plate: 36 points (man, left) | 1 point | the invented plates were much larger than the real heads |
| stretch 6.01, squeeze 4.51, single edges 6.76 and 9.65, 2,594 edges over the limit (man) | the same at the same frames | **confirmed**: this was a real fault, not a measuring error (`LAYERS_AND_STRETCH.md`, section 2) |
| shoulder-blade bone starts 38 mm inward of and 78 mm below the joint (man) | 28 mm inward, 44 mm backward, 78 mm below | a subtraction error in the notes of v0.2; the backward part was not mentioned |
| stretch 4.18, squeeze 17.2 (woman) | 11.3 and 24.9 | **wrong reference**: the skin was compared with the bare mesh of the old body, which has a press pose baked in and lies up to 55 mm away from her standing shape. Against the bare mesh the same frames give 4.21 |
| shoulder rhythm close to its table | warnings and failures against independent studies | it was judged by the same table that produced it |
| file checked: 0.02 mm | not repeated for the old file: its points carry no numbers | every 7th point, nearest neighbour, 17 frames |

Looking only at every fourth frame, as v0.2 did, happened to hide almost nothing in these two movements, because the worst moments lie in the pauses. A fault in a single frame would have been missed; tests now prove that the full check finds it.

**One correction hit v0.3 itself.** Until the last days the hand was measured at the points of its skin only, in both versions. Between the points the metal can cut deeper: 4.5 mm at the base of the man's left ring finger in v0.3, which the check had passed. The check now covers the whole skin surface, both versions were measured again, and the hands were closed anew. The thumb and the closing of the hand are checked since then as well.

**Corrections of the picture** (`SHADING.md`)
- The faceted look of the man was a shading flag in his source file. v0.3 writes smooth surface directions; his shape was not touched.
- The woman's v0.2 file carried the wrong skin picture (a black eye mask). v0.3 has the right one.
- The viewer frames the whole movement. Nothing is cropped at the top any more.

**Anatomical improvements**
- All joints stay together. The elbow is a real hinge.
- The whole rib-side surface of the shoulder blade glides on a rib cage that does not depend on the skin.
- The forearm stays under control: no turn beyond the human range, the dumbbell balanced over the elbow, soft start and stop.
- The armpit keeps its walls apart; no pinch, no hook.

**Still failing**: section 5.

## 4. What became worse

These checks have a worse mark in v0.3 than in v0.2. None of them is hidden in an average.

<!-- table: worse -->
| From → to | Check | Side | Area | was | is now | In order |
|---|---|---|---|---|---|---|
| Man v0.2 → Man v0.3 | Back fold runs without a break (degrees steep) | left | back armpit fold | 48.5 | *53.8* | up to 50 (fails above 65) |
| Man v0.2 → Man v0.3 | Back fold runs without a break (degrees steep) | right | back armpit fold | 49.8 | *51.9* | up to 50 (fails above 65) |
| Man v0.2 → Man v0.3 | Skin stretch: from the shoulder muscle into the front fold (x rest length) | left | from the shoulder muscle into the front fold | 1.24 | *1.77* | up to 1.6 (fails above 2.2) |
| Man v0.2 → Man v0.3 | Armpit skin stretched like a web (x arm radius) | right | armpit hollow | *1.98* | **2.20** | up to 1.7 (fails above 2.2) |
| Man v0.2 → Man v0.3 | Shoulder blade turning outward matches published measurements (deg) | right | shoulders | 0.07 | *−3.23* | −0.6 to 19.4 |
| Man v0.2 → Man v0.3 | Skin squeezing: front of the shoulder (front deltoid) (x) | right | front of the shoulder (front deltoid) | 1.89 | *2.14* | up to 2x (fails above 4x) |
| Man v0.2 → Man v0.3 | Skin squeezing: shoulder-blade area (x) | left | shoulder-blade area | 1.66 | *3.06* | up to 2x (fails above 4x) |
| Man v0.2 → Man v0.3 | Skin squeezing: shoulder-blade area (x) | right | shoulder-blade area | 1.70 | *2.79* | up to 2x (fails above 4x) |
| Man v0.2 → Man v0.3 | Skin stretch: back of the shoulder (rear deltoid) (x) | right | back of the shoulder (rear deltoid) | 1.49 | *1.69* | up to 1.6x (fails above 2.2x) |
| Man v0.2 → Man v0.3 | Skin stretch: belly and waist (x) | left | belly and waist | 1.13 | *1.93* | up to 1.6x (fails above 2.2x) |
| Man v0.2 → Man v0.3 | Skin stretch: belly and waist (x) | right | belly and waist | 1.11 | *2.01* | up to 1.6x (fails above 2.2x) |
| Man v0.2 → Man v0.3 | Skin stretch: forearm (x) | left | forearm | 1.37 | *2.10* | up to 1.6x (fails above 2.2x) |
| Man v0.2 → Man v0.3 | Skin stretch: forearm (x) | right | forearm | 1.31 | *2.11* | up to 1.6x (fails above 2.2x) |
| Man v0.2 → Man v0.3 | Skin stretch: front of the shoulder (front deltoid) (x) | left | front of the shoulder (front deltoid) | 1.30 | *1.77* | up to 1.6x (fails above 2.2x) |
| Man v0.2 → Man v0.3 | Body volume stays the same (% change) | both | whole body | 1.36 | *2.87* | up to 2 |
| Woman, v0.2 movement on the right body → Woman v0.3 | Shoulder blade stays on the ribs (no winging) (mm) | left | upper back | 6.83 | *11.5* | up to 8 |
| Woman, v0.2 movement on the right body → Woman v0.3 | Skin squeezing: armpit, chest-wall side (x) | left | armpit, chest-wall side | 1.29 | *2.20* | up to 2x (fails above 4x) |
| Woman, v0.2 movement on the right body → Woman v0.3 | Skin squeezing: armpit, chest-wall side (x) | right | armpit, chest-wall side | 1.29 | *2.21* | up to 2x (fails above 4x) |
| Woman, v0.2 movement on the right body → Woman v0.3 | Skin stretch: belly and waist (x) | left | belly and waist | 1.40 | *1.64* | up to 1.6x (fails above 2.2x) |
| Woman, v0.2 movement on the right body → Woman v0.3 | Skin stretch: front of the shoulder (front deltoid) (x) | right | front of the shoulder (front deltoid) | 1.50 | *1.61* | up to 1.6x (fails above 2.2x) |
| Woman, v0.2 movement on the right body → Woman v0.3 | Skin stretch: side of the rib cage (x) | left | side of the rib cage | 1.27 | *1.60* | up to 1.6x (fails above 2.2x) |
| Woman, v0.2 movement on the right body → Woman v0.3 | Skin stretch: side of the rib cage (x) | right | side of the rib cage | 1.18 | *1.60* | up to 1.6x (fails above 2.2x) |
<!-- end of table -->

Why: v0.2 tore the skin in a narrow ring round the shoulder and left everything outside it alone. v0.3 spreads the same pull over a larger area. The ring is no longer torn, but belly, waist, forearm and shoulder-blade area now give a little.
The body volume of the man falls by 2.87 % at the top, because solved flesh is not perfectly incompressible.

## 5. What still fails in v0.3

<!-- table: failures -->
| Version | What is wrong | Side | Area | Worst frame | Measured | In order | Comes from |
|---|---|---|---|---|---|---|---|
| Man v0.3 | No artificial creases round the armpit: sharp creases appear that the standing model does not have | right | armpit hollow | 36 | 144 mm of crease | up to 40 (fails above 120) | layer 8: the engine's flesh, skin and hands |
| Man v0.3 | Armpit skin stretched like a web: the skin spans from arm to trunk like a web instead of following the joint | right | armpit hollow | 0 | 2.20 x arm radius | up to 1.7 (fails above 2.2) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Armpit hollow is open: the hollow between the two folds has filled in or collapsed | right | armpit hollow | 25.5 | 1.45 mm deep | at least 8 (fails below 3) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Armpit hollow is open: the hollow between the two folds has filled in or collapsed | left | armpit hollow | 20 | 2.15 mm deep | at least 8 (fails below 3) | layer 8: the engine's flesh, skin and hands |
| Woman v0.3 | Skin that already crosses in the source model: the source mesh is wired so that skin runs through skin before anything moves | both | forearm, hand and fingers | 0 | 131 crossing triangle pairs | none | source mesh |
<!-- end of table -->

Because of these the animations stay DRAFT. The reasons, and what could be done, are in `LIMITATIONS.md`.

## 6. The file, the viewer and Blender

Is what people see what the engine calculated? Every point of the files carries the number of its source point, so nothing is matched by nearness. Four comparisons, each on all 160 frames and the 159 moments half-way between them;
the numbers are the largest difference found anywhere.

<!-- table: playback -->
| Version | Compared | In order / warning / fails | Skin, mm | Clothes, shoes, hair, mm | Surface direction, ° | Joints, mm | Dumbbells, mm | Looked at |
|---|---|---|---|---|---|---|---|---|
| | *in order* | | *up to 1* | *up to 1* | *up to 3* | *up to 0.1* | *up to 0.1* | |
| Man v0.3 | the file and the source | 9 / 0 / 0 | 0.0008 | – | 0.26 | 0.0004 | 0.0002 | everything |
| Man v0.3 | the viewer and the source | 8 / 0 / 0 | 0.0008 | – | 0.26 | 0.0004 | 0.0002 | everything |
| Man v0.3 | a Blender copy and the source | 8 / 0 / 0 | 0.0012 | – | 0.01 | 0.0008 | 0.0002 | everything |
| Man v0.3 | the viewer and the Blender copy | 8 / 0 / 0 | 0.0012 | – | 0.26 | 0.0004 | 0.0002 | everything |
| Woman v0.3 | the file and the source | 26 / 0 / 0 | 0.0746 | 0.0215 | 0.36 | 0.0005 | 0.0002 | everything |
| Woman v0.3 | the viewer and the source | 23 / 0 / 0 | 0.0746 | 0.0215 | 0.36 | 0.0005 | 0.0002 | everything |
| Woman v0.3 | a Blender copy and the source | 23 / 0 / 0 | 0.0010 | 0.0007 | 1.17 | 0.0004 | 0.0001 | everything |
| Woman v0.3 | the viewer and the Blender copy | 23 / 0 / 0 | 0.0747 | 0.0214 | 0.36 | 0.0005 | 0.0002 | everything |
<!-- end of table -->

- **The rows about the viewer** are measured in the running viewer page itself, not in a copy of its rules.
- **The Blender copy** is an independent witness: Blender plays the same movement on a copy of the source file.
- The woman's 0.07 mm appears only half-way between two frames. There the engine works out her shoulder's helper bones anew, while the file blends their positions. On whole frames all skins and clothes are within 0.001 mm.
- The v0.2 files as delivered could not be tested this way, because their points carry no numbers. The two files with the v0.2 movement in the pack were written by the new exporter for the comparison. They pass the same file check, with one warning for the woman: half-way between two frames a bone is turned 0.14° differently (0.1° allowed).

## 7. All tables

### Shoulder blade and joints

<!-- table: shoulder_blade -->
| Check | In order | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|---|
| Shoulder blade does not press into the ribs (mm) | up to 5 | **23.1** / **21.7** | 3.22 / 3.41 | **17.3** / **14.0** | **17.3** / **14.0** | 3.32 / 3.37 |
| Shoulder blade stays on the ribs (no winging) (mm) | up to 8 | **32.2** / **31.7** | *8.33* / *8.39* | *10.3* / 6.83 | *10.3* / 6.83 | *11.3* / *11.5* |
| Shoulder blade is outside the rib model (mm) | at least 1 | 18.6 / 17.4 | 16.0 / 15.6 | 1.15 / *−1.17* | 1.15 / *−1.17* | 8.56 / 8.32 |
| Shoulder-blade movement reaches the skin exactly once (x the shoulder blade) | 1.0 | **0** | 1.00 | – | – | – |
<!-- end of table -->

<!-- table: joints -->
| Check | In order | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|---|
| Joint between collarbone and breastbone stays together (mm) | up to 1 | **19.4** | 0 | **5.84** | **5.84** | 0 |
| Joint between collarbone and shoulder blade stays together (mm) | up to 1 | **5.76** / **5.93** | 0 | **5.23** / **5.24** | **5.23** / **5.24** | 0 |
| Joint between upper arm and shoulder blade stays together (mm) | up to 1 | 0 | 0 | 0 | 0 | 0 |
| Joint between upper arm and forearm stays together (mm) | up to 1 | **12.4** / **17.4** | 0 | 0.48 / 0.69 | 0.48 / 0.69 | 0 |
| Joint between forearm and hand stays together (mm) | up to 1 | **18.3** / **21.8** | 0 | **13.2** / **17.0** | **13.2** / **17.0** | 0 |
<!-- end of table -->

### Against published measurements that the movement was not made from

The published range depends on how high the arm is at the worst moment. It is therefore given with every value.

<!-- table: published -->
| Check | In order | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|---|
| Shoulder blade turning upward matches published measurements (deg) | range in brackets | *15.1* (17.0 to 25.1) / *15.2* (17.0 to 25.1) | 13.7 (13.6 to 20.1) / *13.4* (13.5 to 19.9) | **13.4** (18.1 to 26.7) / **13.4** (18.1 to 26.8) | **13.4** (18.1 to 26.7) / **13.4** (18.1 to 26.8) | *13.2* (13.6 to 20.1) |
| Shoulder blade tipping backward matches published measurements (deg) | range in brackets | *1.08* (1.7 to 23.6) / *0.88* (1.7 to 23.6) | 24.2 (3.0 to 41.8) / 8.91 (1.3 to 18.7) | 5.83 (1.8 to 25.1) / 5.99 (1.8 to 25.1) | 5.83 (1.8 to 25.1) / 5.99 (1.8 to 25.1) | 8.08 (1.3 to 18.9) / 8.06 (1.4 to 18.9) |
| Shoulder blade turning outward matches published measurements (deg) | range in brackets | 0.07 (−0.9 to 29.2) / *−1.29* (−0.9 to 29.3) | *−3.23* (−0.6 to 19.4) / *−3.41* (−0.7 to 21.4) | 2.40 (−0.7 to 22.3) | 2.40 (−0.7 to 22.3) | −0.21 (−0.7 to 21.6) / −0.13 (−0.7 to 21.6) |
| Collarbone moving backward matches published measurements (deg) | range in brackets | *5.53* (9.2 to 26.9) / *6.07* (8.8 to 25.7) | *5.20* (5.3 to 15.4) / *5.01* (5.2 to 15.2) | 6.98 (7.0 to 20.5) / 7.06 (7.0 to 20.5) | 6.98 (7.0 to 20.5) / 7.06 (7.0 to 20.5) | 6.17 (5.3 to 15.4) / 6.19 (5.3 to 15.4) |
| Collarbone lifting matches published measurements (deg) | range in brackets | −1.70 (−2.3 to 15.0) / −1.86 (−2.5 to 16.0) | 2.73 (−0.9 to 5.8) / 2.97 (−0.9 to 5.8) | −0.51 (−1.5 to 9.7) / −0.52 (−1.6 to 10.1) | −0.51 (−1.5 to 9.7) / −0.52 (−1.6 to 10.1) | 3.08 (−0.9 to 5.8) / 3.10 (−0.9 to 5.8) |
| Collarbone rolling backward matches published measurements (deg) | range in brackets | *6.61* (7.7 to 20.3) / *6.47* (7.7 to 20.3) | 6.17 (6.1 to 16.3) / 6.09 (6.1 to 16.1) | *4.99* (8.2 to 21.6) / *4.98* (8.2 to 21.6) | *4.99* (8.2 to 21.6) / *4.98* (8.2 to 21.6) | 6.15 (6.1 to 16.2) / 6.17 (6.1 to 16.3) |
| Shoulder blade turning upward on the collarbone matches published measurements (deg) | range in brackets | 18.4 (3.8 to 21.5) / 19.3 (3.8 to 21.5) | 10.1 (2.4 to 13.6) / 10.8 (2.7 to 14.9) | 22.5 (5.3 to 29.7) / 16.2 (3.8 to 21.3) | 22.5 (5.3 to 29.7) / 16.2 (3.8 to 21.3) | 14.9 (6.3 to 35.4) / 15.1 (6.3 to 35.5) |
| Shoulder blade tipping backward on the collarbone matches published measurements (deg) | range in brackets | **−3.95** (3.0 to 15.7) / **−3.88** (3.0 to 15.7) | 13.2 (3.8 to 19.6) / 17.4 (5.3 to 27.6) | 3.34 (3.2 to 16.7) / 3.51 (3.2 to 16.7) | 3.34 (3.2 to 16.7) / 3.51 (3.2 to 16.7) | 25.4 (7.0 to 36.1) / 25.5 (7.0 to 36.2) |
| Shoulder blade turning forward on the collarbone matches published measurements (deg) | range in brackets | *−0.33* (0.3 to 12.9) / 1.31 (0.3 to 14.6) | 17.5 (0.4 to 22.8) / 17.4 (0.4 to 22.7) | 2.78 (0.3 to 13.7) / 2.87 (0.3 to 13.7) | 2.78 (0.3 to 13.7) / 2.87 (0.3 to 13.7) | 19.0 (0.5 to 27.3) / 19.1 (0.5 to 27.3) |
| Share of upper-arm movement to shoulder-blade movement matches published measurements | 1.36 to 2.81 | 2.51 / 2.41 | 2.50 / 2.49 | 2.50 / 2.47 | 2.50 / 2.47 | 2.59 / 2.61 |
| Sideways angle of the elbow matches published measurements (deg) | range in brackets | **−8.62** (2.7 to 19.8) / **−12.7** (2.8 to 19.9) | 8.58 (−3.0 to 14.1) / 14.5 (2.2 to 19.3) | **−0.27** (6.6 to 26.4) / **−1.16** (6.5 to 26.3) | **−0.27** (6.6 to 26.4) / **−1.16** (6.5 to 26.3) | 7.61 (6.6 to 26.4) / 6.76 (6.6 to 26.4) |
<!-- end of table -->

### Elbow, forearm, wrist

<!-- table: elbow -->
| Check | In order | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|---|
| Elbow bends like a hinge, not sideways (deg) | up to 2 | **22.4** / **27.9** | 0 | **7.90** | **7.90** | 0 |
| Elbow stays a hinge in each repetition on its own (deg) | up to 2 in every repetition | **22.4** / **27.9** | 0 | **7.90** | **7.90** | 0 |
| The plane of the elbow turns smoothly (deg from frame to frame) | up to 2 | **7.11** / *2.83* | 0.34 | *2.52* / *2.11* | *2.52* / *2.11* | 0.35 |
| Sideways angle of the elbow matches published measurements (deg) | range in brackets | **−8.62** (2.7 to 19.8) / **−12.7** (2.8 to 19.9) | 8.58 (−3.0 to 14.1) / 14.5 (2.2 to 19.3) | **−0.27** (6.6 to 26.4) / **−1.16** (6.5 to 26.3) | **−0.27** (6.6 to 26.4) / **−1.16** (6.5 to 26.3) | 7.61 (6.6 to 26.4) / 6.76 (6.6 to 26.4) |
| Elbow is never forced straight (deg) | at least 3 | 14.3 / 12.2 | 10.3 | 9.04 / 11.0 | 9.04 / 11.0 | 10.1 |
| Forearm stays close to vertical under the weight (deg) | up to 9 | **17.6** / *14.3* | 6.32 | **21.6** / **22.8** | **21.6** / **22.8** | 6.32 |
| Forearm turns within the normal range (deg) | -80 to 65 (never beyond -95 to 80) | *−82.9* / **−102** | −25.1 / −30.5 | *−89.0* / −76.6 | *−89.0* / −76.6 | 24.8 / 27.4 |
| Wrist bends back and forward within the normal range (deg) | -54 to 60 (never beyond -80 to 70) | 9.78 / 7.69 | 12.0 / 12.1 | −4.68 / 6.69 | −4.68 / 6.69 | 12.3 / 12.1 |
| Wrist bends sideways within the normal range (deg) | -20 to 17 (never beyond -40 to 20) | −6.11 / −2.01 | 4.53 / 9.58 | 4.23 / −6.88 | 4.23 / −6.88 | 12.0 / 5.36 |
<!-- end of table -->

### Movement

<!-- table: movement -->
| Check | In order | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|---|
| No bone moves unnaturally fast (deg/s) | up to 300 | 242 | 123 | 173 | 173 | 126 |
| Movement speeds up and slows down smoothly (ratio) | up to 0.6 | *0.99* | 0.31 | *0.60* | *0.60* | 0.32 |
| Last frame meets the first (deg) | up to 0.5 | 0.09 | 0.09 | 0.06 | 0.06 | 0.06 |
| Second repetition matches the first (lifting) (deg) | up to 1 | 0.09 | 0.09 | 0.06 | 0.06 | 0.06 |
| Second repetition matches the first (lowering) (deg) | up to 1 | 0.09 | 0.09 | 0.06 | 0.06 | 0.06 |
| Both arms are raised equally (deg) | up to 3 | 0.38 | 1.17 | 0.39 | 0.39 | 0.53 |
| Feet stay planted (mm) | up to 1 | 0 | 0 | 0 | 0 | 0 |
<!-- end of table -->

### Skin

<!-- table: skin -->
| Check | In order | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|---|
| Skin stretch, whole shoulder (area as defined in v0.2) (x) | up to 1.6 | **6.01** | *1.85* | **11.3** | **9.36** | *1.69* |
| Skin squeezing, whole shoulder (area as defined in v0.2) (x) | up to 2 | **4.51** | *2.20* | **24.9** | **10.0** | 1.81 |
| Skin cutting through itself: shoulder, chest, back or armpit (crossing triangle pairs) | none | **25** | 0 | **178** | **42** | 0 |
| Skin cutting through itself: elbow and forearm (crossing triangle pairs) | none | **228** | 0 | **199** | **224** | 0 |
| Skin cutting through itself: hand and fingers (crossing triangle pairs) | none | **413** | 0 | **819** | **821** | 0 |
| Skin that already crosses in the source model (crossing triangle pairs) | none | 0 | 0 | **1,290** | **139** | **131** |
| Body volume stays the same (% change) | up to 2 | 1.36 | *2.87* | 1.90 | 1.87 | 1.03 |
| The approved standing shape is untouched | up to 0.01 mm | 0 | 0 | 0 | 0 | 0 |
<!-- end of table -->

### Stretch by area

<!-- table: stretch_by_area -->
| Check | In order | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|---|
| Skin stretch: chest (pectoralis) | up to 1.6x (fails above 2.2x) | **2.76** / **3.07** | 1.58 / 1.59 | **3.49** / **3.22** | **3.84** / **8.92** | *1.60* / *1.63* |
| Skin stretch: front of the shoulder (front deltoid) | up to 1.6x (fails above 2.2x) | 1.31 / 1.30 | 1.53 / *1.77* | *1.65* / 1.36 | 1.50 / *1.64* | *1.61* / 1.57 |
| Skin stretch: side of the shoulder (middle deltoid) | up to 1.6x (fails above 2.2x) | 1.24 / 1.28 | 1.43 / 1.39 | *1.87* / *1.75* | **2.50** / **3.33** | *1.65* / 1.43 |
| Skin stretch: back of the shoulder (rear deltoid) | up to 1.6x (fails above 2.2x) | 1.49 / *1.64* | *1.69* / *1.75* | **4.05** / **5.58** | **2.56** / **2.65** | 1.19 / 1.24 |
| Skin stretch: front of the upper arm (biceps) | up to 1.6x (fails above 2.2x) | *1.96* / *1.98* | *1.75* / *1.92* | **3.82** / **5.64** | **4.89** / **4.59** | *1.62* |
| Skin stretch: back of the upper arm (triceps) | up to 1.6x (fails above 2.2x) | *2.08* / *2.14* | *1.78* / *1.81* | **2.89** / **3.49** | **9.64** / **8.75** | *1.62* / 1.59 |
| Skin stretch: elbow | up to 1.6x (fails above 2.2x) | *1.80* / *1.69* | *1.76* / *1.77* | *2.05* / *1.87* | **2.24** / **3.32** | 1.50 / 1.56 |
| Skin stretch: forearm | up to 1.6x (fails above 2.2x) | 1.31 / 1.37 | *2.11* / *2.10* | 1.57 / 1.48 | 1.57 / 1.45 | 1.37 / 1.42 |
| Skin stretch: hand and fingers | up to 1.6x (fails above 2.2x) | *1.74* / *1.84* | 1.44 / *1.73* | **5.47** / **6.12** | **5.47** / **6.10** | *1.74* / *1.76* |
| Skin stretch: front armpit fold | up to 1.6x (fails above 2.2x) | **2.63** / **2.52** | *1.72* / *1.79* | **6.15** / **4.32** | **6.80** / **8.93** | *1.61* / 1.57 |
| Skin stretch: back armpit fold | up to 1.6x (fails above 2.2x) | **5.61** / **5.63** | *1.67* / *1.71* | **3.68** / **2.87** | **4.24** / **3.15** | *1.69* / *1.67* |
| Skin stretch: armpit hollow | up to 1.6x (fails above 2.2x) | **6.39** / **6.70** | *1.95* / *1.78* | **4.02** / **5.42** | **7.40** / **10.7** | *1.94* / *1.78* |
| Skin stretch: armpit, chest-wall side | up to 1.6x (fails above 2.2x) | **4.44** / **4.31** | *1.69* / *1.68* | **5.27** / **3.22** | **4.84** / **7.89** | *1.91* / *1.74* |
| Skin stretch: armpit, arm side | up to 1.6x (fails above 2.2x) | **6.43** / **6.49** | *1.94* / *1.97* | **7.00** / **4.38** | **9.00** / **13.1** | *1.78* / *1.77* |
| Skin stretch: broad back muscle (latissimus) | up to 1.6x (fails above 2.2x) | **5.58** / **6.36** | *2.13* / *2.14* | **2.87** / **2.89** | **4.28** / **4.53** | *1.67* / *1.71* |
| Skin stretch: below the shoulder blade (teres major) | up to 1.6x (fails above 2.2x) | **2.47** / *2.15* | *1.65* / *1.68* | **17.5** / **6.45** | **4.20** / **4.45** | *1.65* / *1.76* |
| Skin stretch: side of the rib cage | up to 1.6x (fails above 2.2x) | **4.78** / **4.21** | *1.61* | *1.83* / **2.22** | 1.18 / 1.27 | *1.60* |
| Skin stretch: shoulder-blade area | up to 1.6x (fails above 2.2x) | **2.41** / **2.99** | *1.77* / *1.80* | **3.96** / **6.13** | **3.22** / **2.81** | 1.46 / 1.47 |
| Skin stretch: upper back | up to 1.6x (fails above 2.2x) | **3.95** / **3.89** | 1.56 / 1.58 | **11.8** / **11.3** | **9.11** / **9.50** | *1.64* / *1.63* |
| Skin stretch: neck to shoulder (upper trapezius) | up to 1.6x (fails above 2.2x) | *1.99* / *2.19* | 1.43 / 1.47 | 1.40 / 1.32 | 1.29 | 1.29 |
| Skin stretch: belly and waist | up to 1.6x (fails above 2.2x) | 1.11 / 1.13 | *2.01* / *1.93* | 1.04 | 1.42 / 1.40 | 1.56 / *1.64* |
| Skin stretch: lower back | up to 1.6x (fails above 2.2x) | *2.16* / **2.26** | *1.91* / *1.99* | 1.00 / 1.01 | 1.00 | 1.07 / 1.09 |
| Skin stretch: head and neck | up to 1.6x (fails above 2.2x) | 1.07 / 1.09 | 1.09 | 1.12 | 1.00 | 1.00 |
| Skin stretch: elsewhere | up to 1.6x (fails above 2.2x) | **5.02** / **5.17** | *1.68* / *1.69* | 1.16 / 1.12 | 1.12 | 1.08 / 1.10 |
<!-- end of table -->

### Squeeze by area

<!-- table: squeeze_by_area -->
| Check | In order | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|---|
| Skin squeezing: chest (pectoralis) | up to 2x (fails above 4x) | **5.47** / **6.00** | *2.07* / *2.25* | *2.69* / *2.94* | 1.39 / 1.37 | 1.65 / 1.68 |
| Skin squeezing: front of the shoulder (front deltoid) | up to 2x (fails above 4x) | 1.89 / *2.28* | *2.14* / *2.24* | *3.08* / *3.17* | 1.63 / 1.77 | 1.80 |
| Skin squeezing: side of the shoulder (middle deltoid) | up to 2x (fails above 4x) | *3.36* / **4.40** | *2.17* / *2.06* | **7.36** / **5.10** | *2.87* / *2.69* | *2.03* / *2.15* |
| Skin squeezing: back of the shoulder (rear deltoid) | up to 2x (fails above 4x) | *2.08* / *2.15* | 1.67 / 1.74 | *2.66* / *2.20* | *2.83* / *2.85* | 1.67 / 1.68 |
| Skin squeezing: front of the upper arm (biceps) | up to 2x (fails above 4x) | *2.84* / *2.90* | 1.92 / 2.00 | **5.76** / **5.16** | *3.24* / **4.62** | 1.76 / 1.75 |
| Skin squeezing: back of the upper arm (triceps) | up to 2x (fails above 4x) | 1.49 / 1.55 | 1.78 / 1.71 | **5.24** / **5.72** | *2.43* / *3.74* | 1.67 / 1.70 |
| Skin squeezing: elbow | up to 2x (fails above 4x) | **5.14** / *2.72* | 1.93 / 1.82 | **59.2** / **98.4** | **23.3** / **23.6** | 1.78 / 1.86 |
| Skin squeezing: forearm | up to 2x (fails above 4x) | 1.29 / 1.35 | 1.66 / 1.68 | 1.70 / 1.52 | 1.64 / 1.54 | 1.63 / 1.70 |
| Skin squeezing: hand and fingers | up to 2x (fails above 4x) | **8.84** / **9.52** | *2.17* / *2.16* | **5.07** / **4.67** | **4.27** / *3.65* | 1.88 / 1.82 |
| Skin squeezing: front armpit fold | up to 2x (fails above 4x) | **4.41** / **8.26** | 1.96 / *2.04* | **5.99** / **6.73** | *2.16* / *2.04* | 1.68 / 1.64 |
| Skin squeezing: back armpit fold | up to 2x (fails above 4x) | *2.69* / *2.97* | *2.88* / *2.71* | **4.40** / **5.36** | 1.51 / 1.38 | 1.72 / 1.71 |
| Skin squeezing: armpit hollow | up to 2x (fails above 4x) | *2.61* / *2.73* | *2.90* / *2.06* | *3.85* / *3.79* | *2.37* / **7.13** | 1.86 / 1.76 |
| Skin squeezing: armpit, chest-wall side | up to 2x (fails above 4x) | *2.10* / *3.23* | *3.05* / *2.91* | *3.21* / **4.41** | 1.29 | *2.21* / *2.20* |
| Skin squeezing: armpit, arm side | up to 2x (fails above 4x) | *2.17* / *2.56* | *2.19* / *2.46* | **17.3** / **15.7** | *2.54* / *2.48* | 1.87 / 1.89 |
| Skin squeezing: broad back muscle (latissimus) | up to 2x (fails above 4x) | **14.2** / **18.6** | *2.23* / *2.15* | *2.78* / *2.49* | 1.94 / 1.90 | 1.65 |
| Skin squeezing: below the shoulder blade (teres major) | up to 2x (fails above 4x) | 1.48 / 1.99 | 1.87 / 1.99 | **6.27** / **12.2** | *3.40* / *3.17* | *2.03* / 1.99 |
| Skin squeezing: side of the rib cage | up to 2x (fails above 4x) | *2.51* / *2.56* | 1.91 / *2.50* | 1.75 / *2.40* | 1.04 | 1.33 |
| Skin squeezing: shoulder-blade area | up to 2x (fails above 4x) | 1.70 / 1.66 | *2.79* / *3.06* | **4.75** / **8.04** | *3.70* / *3.99* | 1.77 / 1.80 |
| Skin squeezing: upper back | up to 2x (fails above 4x) | *3.28* / *2.77* | 1.81 / 1.73 | **6.30** / **9.47** | **4.48** / **4.05** | 1.52 / 1.54 |
| Skin squeezing: neck to shoulder (upper trapezius) | up to 2x (fails above 4x) | 1.44 / 1.43 | 1.71 / 1.99 | *2.22* / *2.67* | *2.26* / *2.08* | 1.63 / 1.60 |
| Skin squeezing: belly and waist | up to 2x (fails above 4x) | 1.02 | 1.24 / 1.33 | 1.11 / 1.08 | 1.04 / 1.03 | 1.23 / 1.22 |
| Skin squeezing: lower back | up to 2x (fails above 4x) | 1.46 / 1.53 | 1.77 / 1.73 | 1.00 | 1.00 | 1.00 |
| Skin squeezing: head and neck | up to 2x (fails above 4x) | 1.06 / 1.04 | 1.05 / 1.04 | 1.13 / 1.12 | 1.00 | 1.00 |
| Skin squeezing: elsewhere | up to 2x (fails above 4x) | 1.91 / *2.51* | 1.83 / 1.95 | 1.09 / 1.02 | 1.09 / 1.02 | 1.11 / 1.13 |
<!-- end of table -->

### Armpit

<!-- table: armpit -->
| Check | In order | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|---|
| Armpit hollow is open (mm deep) | at least 8 (fails below 3) | 38.9 / 38.5 | 25.6 / 21.4 | *3.06* / **2.94** | **1.93** / **2.87** | **1.45** / **2.15** |
| Armpit skin stretched like a web (x arm radius) | up to 1.7 (fails above 2.2) | *1.98* / *1.99* | **2.20** / *2.16* | 1.20 / 1.23 | 1.47 / 1.53 | 1.52 / 1.51 |
| No sharp pinch in the armpit (degrees open) | at least 75 (fails below 45) | **26.8** / **21.3** | 125 / 123 | **7.29** / **3.49** | 79.8 / 94.9 | 169 / 157 |
| No hook in the armpit outline (mm) | up to 5 (fails above 12) | *9.14* / *7.88* | 0.08 / 0 | *9.33* / **12.5** | 0.05 / 0.50 | 0 |
| Armpit walls keep apart (mm of air) | at least 2 (fails below 0.5) | 12.4 / 16.5 | 21.5 / 21.6 | 11.1 / 3.72 | 14.2 / 16.7 | none near |
| No artificial ridges round the armpit (mm of ridge) | up to 20 (fails above 60) | **452** / **648** | *29.9* / *36.7* | **245** / **549** | **1,021** / **970** | 18.5 / 0 |
| No artificial creases round the armpit (mm of crease) | up to 40 (fails above 120) | **523** / **581** | **144** / *87.1* | **628** / **771** | **1,109** / **972** | *62.5* / 26.2 |
| Front armpit fold is fleshy (mm thick) | at least 12 (fails below 6) | 35.6 / 33.7 | 88.5 / 136 | 17.9 / 63.2 | 25.1 / 26.4 | 105 / 103 |
| Back armpit fold is fleshy (mm thick) | at least 12 (fails below 6) | 64.3 / 52.1 | 67.8 | **4.37** / **0.24** | 35.2 / 86.0 | 122 / 101 |
| Front fold runs without a break (degrees steep) | up to 50 (fails above 65) | *56.4* / *55.1* | *60.8* / *52.6* | **67.9** / *55.7* | 15.7 / 28.8 | 32.7 / 36.6 |
| Back fold runs without a break (degrees steep) | up to 50 (fails above 65) | 49.8 / 48.5 | *51.9* / *53.8* | 40.0 / **67.4** | 19.3 / 25.9 | 20.1 / 30.2 |
| Flesh over the muscle attachments (x standing) | up to 1.8 (fails above 2.6) | *2.12* / *2.09* | 1.36 | 1.57 / 1.66 | **3.41** / **2.85** | 1.49 / 1.53 |
| The hollow opens steadily (x change per frame) | up to 0.25 (fails above 0.5) | *0.38* / *0.36* | *0.26* / 0.24 | **0.75** / **0.57** | 0.16 / **0.62** | 0.14 / 0.10 |
<!-- end of table -->

### Hands and dumbbells

<!-- table: equipment -->
| Check | In order | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|---|
| Fingers lie on the handle (of 4 fingers touching) | 4 | 4 | 4 | 4 | 4 | 4 |
| The hand closes round the handle (degrees of the handle left open) | up to 120 | 3.08 / 4.46 | 23.1 / 41.0 | 1.80 / 1.45 | 1.75 / 1.73 | 54.7 / 4.49 |
| Thumb rests on the handle or on a finger (mm away from both) | up to 2 | 0 | 0 | 0 | 0 | 1.96 / 0.96 |
| Hand sinking into the dumbbell (mm inside at the deepest place) | up to 2, soft skin gives (fails above 4) | **41.5** / **36.9** | 1.89 / *2.12* | **21.9** / **23.6** | **22.8** / **24.6** | 1.87 / *2.23* |
| Hand against the dumbbell heads (mm clearance) | 0 mm or more | **−41.5** / **−36.9** | 13.2 / 15.5 | **−21.9** / **−23.6** | **−22.8** / **−24.6** | 13.4 / 17.4 |
| Handle is held level (degrees from level) | up to 8 | **16.1** / **24.9** | 0 | **17.0** | **17.0** | 0 |
| Handle does not slip in the hand (mm) | up to 0.5 | **2.76** / **3.62** | 0.47 / 0.46 | **4.80** / **4.04** | **4.80** / **4.04** | 0.46 / 0.47 |
| Dumbbell against the body (skin points inside the dumbbell) | none inside, 10 mm clearance | 10.4 / **1** | 26.4 / 32.6 | 18.0 / 23.8 | 17.8 / 24.0 | 21.9 / 25.1 |
| The two dumbbells stay apart (mm between them) | at least 10 | 389 | 155 | 247 | 247 | 42.6 |
<!-- end of table -->

### Clothes

<!-- table: clothes -->
| Check | In order | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|---|
| Skin showing through, worst piece (crossing triangle pairs) | none | – | – | **1,489** | **564** | *327* |
| Cloth cutting through itself, worst piece (crossing triangle pairs) | none | – | – | **94** | **113** | 0 |
| Cloth stretch, worst piece (x) | up to 1.6 | – | – | **7.98** | **4.98** | 1.36 |
| Cloth squeezing, worst piece (x) | up to 2 | – | – | *2.27* | **4.87** | 1.18 |
<!-- end of table -->

### Muscle lines (v0.3 only)

<!-- table: muscles -->
| Check | In order | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|---|
| Muscle lines go round the bones (mm inside) | up to 1 (fails above 5) | – | 0 | – | – | 0 |
| Muscle lines move steadily (mm) | up to 5 (fails above 12) | – | 4.44 / 4.31 | – | – | 2.72 / 4.10 |
| Muscles pull the arm the right way (mm lever arm) | at least 3 in the published direction | – | 14.1 / 14.2 | – | – | 4.40 / 4.30 |
<!-- end of table -->

## 8. Repeating it

```
python3 tools/verify.py CASE.json REPORT_DIR                                  # once for every version
python3 tools/diagnose_layers.py CASE.json REPORT_DIR                         # finds the layer that caused each finding
python3 tools/compare_versions.py --report "Man v0.2=REPORT_DIR" --report "Man v0.3=REPORT_DIR" --pair "Man v0.2>Man v0.3" \
        --new "Man v0.3" --json results/comparison_v02_v03.json --fill docs/COMPARISON_V02_V03.md
```

`results/comparison_v02_v03.json` holds every row of all five versions, without coordinates.
