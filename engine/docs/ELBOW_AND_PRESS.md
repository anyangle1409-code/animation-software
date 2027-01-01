# Elbow, forearm, hand and the path of the press

What was wrong with the arms in v0.2, how v0.3 moves them, and how that is checked. All values are worst cases over all 160 frames, right / left. **Bold** = fails, *slanted* = warning.

## 1. In short

- In v0.2 the man's elbows bent **sideways by 22° and 28°**, and his elbow and wrist joints stood open by up to 22 mm, because the dumbbell's path was drawn first and the arm was pulled after it.
- At the top his forearms were turned 83° and 102° outwards, beyond what people can do. No check looked at that. It does now.
- In v0.3 the elbow is a hinge with a fixed, tilted axis. It cannot bend sideways, and the natural sideways angle of the arm (carrying angle) appears by itself when it straightens.
- The dumbbell is balanced over the elbow. Its path is a result, not an input. The forearm stays within 6.3° of vertical.
- The movement starts and stops softly. The highest speed on the man is about half of what it was in v0.2.

## 2. The comparison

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

<!-- table: joints -->
| Check | In order | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|---|
| Joint between collarbone and breastbone stays together (mm) | up to 1 | **19.4** | 0 | **5.84** | **5.84** | 0 |
| Joint between collarbone and shoulder blade stays together (mm) | up to 1 | **5.76** / **5.93** | 0 | **5.23** / **5.24** | **5.23** / **5.24** | 0 |
| Joint between upper arm and shoulder blade stays together (mm) | up to 1 | 0 | 0 | 0 | 0 | 0 |
| Joint between upper arm and forearm stays together (mm) | up to 1 | **12.4** / **17.4** | 0 | 0.48 / 0.69 | 0.48 / 0.69 | 0 |
| Joint between forearm and hand stays together (mm) | up to 1 | **18.3** / **21.8** | 0 | **13.2** / **17.0** | **13.2** / **17.0** | 0 |
<!-- end of table -->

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

## 3. How the arm is built now

**Elbow (`arm.py`).** One hinge whose axis is fixed in the upper arm. The axis runs through the calibrated joint centre, not through the start of the forearm bone, which lies two to three centimetres beside it on the man.
The axis is tilted so that the sideways angle of the standing arm is shared between upper arm and forearm in the ratio 6.7 : 4.9. That share comes from the published angles of the two bone ends (`EVIDENCE.md`).
At the start of the press the forearm lies nearly in line with the upper arm (within 3°); at the top it stands off by 7 to 15°, inside the published range.

**Forearm.** Turning is measured from true neutral: thumb towards the shoulder with the elbow at a right angle. Positive means palm inwards. 60 % of the turn is handed to the twist bone in the forearm, so the skin turns gradually from elbow to wrist.

**Wrist.** The hand is bent back 12° and stays there; the wrist may tilt sideways by at most 15° to hold the handle level. It is never bent further to rescue a dumbbell path.

**Path (`press.py`).** A key pose says how the forearm stands and how far the elbow is bent and turned out:

| | Elbow bend | Forearm leans in | Forearm leans forward | Elbow in front of the side plane | Palm turned | Wrist back |
|---|---|---|---|---|---|---|
| start (rack) | 102° | 0° | 0° | 30° | 12° | 12° |
| top (lockout) | 10° | 2° | −6° | −10° | 12° | 12° |

Height of the arm, movement of shoulder blade and collarbone, and the path of the dumbbell follow from these. Between the two poses the movement follows a minimum-jerk curve in an even mix of dumbbell height and joint angles. Lowering is the exact reverse of lifting.

**Is a forearm that is not exactly vertical a fault?** No. v0.2 warned about 16.5°, and the question was whether to force it to zero. A small backward lean at the top is needed because the dumbbells must end above the shoulder joints while the elbows stay soft. v0.3 therefore plans 6° there and 0° at the start.
What was wrong in v0.2 was the wandering: the man's forearms leaned 14 to 17° inwards while lifting and then 9 to 13° outwards at the top, the woman's 18 to 20° inwards and then 14° outwards. The load swung from one side of the elbow to the other.

**Is the sudden change of speed a fault?** Yes. In v0.2 the largest change of acceleration from one frame to the next was as big as the movement's own acceleration (ratio 0.99 at frame 22; warning above 0.6), and one bone reached 242° per second.
With the new timing the ratio is 0.31 and the highest speed 123° per second.

## 4. What is checked

| Check | How | Limit |
|---|---|---|
| sideways bend | forearm against the hinge plane fixed in the upper arm, in every frame **and half-way between frames** | 2° warning, 5° fail |
| each repetition | the same, worst value of repetition 1 and repetition 2 named separately | same |
| smooth plane | change of the turning of the hinge axis from frame to frame | 2° / 5°, provisional |
| carrying angle | near full extension, against published measurements that the generator does not use | published band |
| bend at the top | elbow never forced straight | at least 3° |
| forearm turn, wrist back and forward, wrist sideways | against published ranges; normal range = narrowest published figure, hard limit = widest | provisional |
| joint gaps | distance between the joint centre carried by one bone and the same centre carried by the other | 1 mm warning, 3 mm fail |
| forearm upright | angle of the forearm to the vertical | 9° warning, 15° fail |
| hand in the metal | deepest place of the whole skin surface in handle or heads | 2 mm warning, 4 mm fail |
| thumb | distance to the handle or to a finger, whichever is nearer | 2 mm warning, 15 mm fail, provisional |
| hand closed | largest part of the handle, in degrees round its axis, with no skin within 5 mm | 120° warning, 180° fail, provisional |

Tests plant each fault on purpose: a sideways bend in one frame that looking at every fourth frame misses, a twist in a single frame, a fault in the second repetition only, a forearm turned too far, a folded wrist.

## 5. Hand and dumbbell (`grip.py`, `hand_tissue.py`, `equipment_checks.py`)

**How the hand closes.** The handle keeps its measured size and is rigid with the hand. A solver bends every finger joint within its normal range until fingers, palm and thumb lie on the handle, and it finds the place of the handle in the hand at the same time. Then the skin is closed over the bones: creases press flat, fingers do not enter each other, and the skin stops at the metal. Soft skin may give way by up to 2 mm.
The hand has this one shape for the whole exercise.

**Corrected at the end of v0.3.** Close-ups of the hands showed three gaps in our own checks:

- **Skin between its points.** The check looked at the points of the skin only. Where the skin is coarse, the metal can cut through *between* them. At the base of the man's left ring finger it went 4.5 mm deep, hidden under the finger, and the check had passed it. Now the whole surface is measured, of hand and body, and the solver holds the whole surface out.
- **The thumb.** No check looked at it. The solver takes digits for round, so the woman's flat thumbs stopped 3.7 mm (right) and 2.1 mm (left) short of the index finger. The gap between the real skins is measured now, and the thumb alone is closed by that amount. 0.3 mm and 1.0 mm are left. On her left hand three bones share the skin of the thumb and none has half of it; each point therefore counts for the bone that pulls it most, so that none is overlooked.
- **A hand that does not close.** Four touching fingers do not prove a grip. The check now also measures the largest part of the handle that no skin covers.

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

**Tried and not adopted:** pressing the handle 5, 9 and 13 mm into the man's palm (right hand), so that his fingers reach further round. At 5 mm they reached 7 to 21° further, but the thumb lifted 4 mm off the handle. At 13 mm the skin of the hand crossed itself.

**Options added in January 2027** (all off unless asked for, so every hand solved before stays as it was; `tests/test_grip.py`):

| Option | What it does |
|---|---|
| `beside` | the free parts of the four fingers lie side by side with half a millimetre of air, as in a firm fist; before, slim fingers stood 8 mm apart (test hand: 8.2 → 0.8 mm) |
| `spread_limit` | how far the knuckles may spread for that (degrees; 12 unless given) |
| `fixed` | values that must not change. A hand can be closed anew under a movement that already exists: the handle stays exactly where that movement holds it |

**What still does not look like a real fist**
- The man's fingertips end at the front of the handle instead of curling back towards the palm. One cause is in the source: the bones of his ring and little fingers lie close to the back of the hand, with 33 to 41 mm of flesh between them and the palm (woman: 6 to 20 mm). The knuckle joint of the little finger lies outside the skin altogether, by about 17 mm on the right and 12 mm on the left. A finger that turns about such a point swings too wide. The cure is a corrected turning point in the model adapter, as the shoulder already has; the source stays as it is. That is not done yet.
- The woman's left thumb stays a short stump below the handle. In the source it grows from the back of the wrist.

## 6. What is not certain

- The turn of the forearm is measured with wrist landmarks that are estimates riding on the hand bone. It is certain to about 10°.
- The published ranges for forearm and wrist were read in tables that quote other papers, not in the papers themselves.
- The two repetitions are alike by design (within 0.1°), and lowering mirrors lifting. People lower more slowly and slightly differently. This is a simplification, listed in `LIMITATIONS.md`.
- The trunk stands still. Published presses show 12 to 15° of backward bending of the upper trunk.
