# Landmarks, model adapters and who moves which bone

Code: `hgpt_engine/adapter.py`, `ownership.py`, `thorax.py`, `arm.py`; data: `adapters/male07c.json`, `adapters/female_r78w.json`; tests: `tests/test_adapter.py`, `tests/test_shoulder.py`.

## 1. What an adapter is

The engine itself knows no character. What is special about one is written down in two places:

| | Contents | Where |
|---|---|---|
| **Adapter** (JSON, public) | sides, bone names and roles, who owns which bone, axes, rules for finding landmarks, corrective families and the poses they were made for, clothes, known limits of the model | `adapters/<model>.json` |
| **Calibration** (JSON, private) | the measured landmark positions, joint centres, axes, rib cage and offsets, each with a note on how it was found and how sure it is | next to the private model files |

An adapter names the fingerprint (SHA-256) of the one model file it belongs to. With any other file the tools say so.

Sides deserve a warning: on both models the bones ending in `_l` are on the character's **own right**. The adapter states it once (`side_mapping`), and everything else speaks of the anatomical right and left.

## 2. Landmarks are not bones

A rig places its bones where they skin well, not where anatomy has its joints. The engine therefore keeps every anatomical point as an offset inside the frame of the bone it moves with.

| Landmarks | What they are for |
|---|---|
| IJ, PX, C7, T8 | breastbone and spine; give the trunk its axes and the rib cage its place |
| SC, AC | both ends of the collarbone |
| GH, GC | centre of the ball; centre of the socket |
| TS, AI, AA, SA, inner border, outer border | spine root, lower corner, tip, upper corner and edges of the shoulder blade |
| EJC, EL, EM | elbow centre and the two bony points beside it; the hinge axis runs through EJC |
| WJC | wrist centre |

All axes follow the recommendation of the International Society of Biomechanics (Wu and others, 2005), and the left side is mirrored so that the same number means the same movement on both sides.

They are found from the standing surface: heights as shares of the body height, depth under the skin along the inward direction, and for the blade a template scaled to the visible relief.
`adapter.check_landmarks` then asks of every one whether it lies inside the body, at a believable depth, and whether the distances between them fit published sizes. Whatever does not fit is reported and not adjusted until it does.

| Check | Male 07c | Female r78 |
|---|---|---|
| Length of the shoulder-blade spine against the published average | +1.0 standard deviations | −0.6 |
| Joint centres of trunk and arm inside the body at a believable depth | yes, all | **no:** the shoulder joint is about 26 mm under the skin, at least 28 expected |
| Finger joints of the rig inside the skin | **no:** the knuckle and the middle joint of both little fingers and the right ring finger's knuckle lie outside | yes, all |
| Carrying angle of the elbow when standing (right / left) | 16.4° / 19.6° | 10.4° / 10.7° |

Distances between the rig's bone and the joint it stands for, on the male: collarbone's inner end 39 mm, elbow 21 / 27 mm, wrist 24 / 22 mm. Moving the bone instead of the joint was the reason why joints came apart in v0.2.
The finger joints are still taken from the rig as they are. For the man's little finger that is wrong by 12 to 17 mm at the knuckle (`ELBOW_AND_PRESS.md`, section 5); corrected turning points in his adapter are a next step.
The offset of the shoulder-blade bone is discussed in `SCAPULAR_CONTACT.md`, section 6.

**To look at them:** open an exercise with its inspection file in the viewer and switch on "Landmarks", "Joint axes", "Skeleton" and "Shoulder blade and ribs".

## 3. What was wrong with the landmarks of v0.2

| Finding | Effect |
|---|---|
| The trunk's vertical axis leaned back by 20° (male) and 32° (female), because the breastbone and spine points were misplaced; two of them lay outside the body | "arm raised to 160°" really meant arms leaning 10° and 20° behind the vertical |
| The spine of the shoulder blade was 187 mm long on the male; published average about 134 mm | every distance to the ribs and every angle of the blade was measured on a blade that was far too large |
| Elbow and wrist turned about the rig's bone instead of the joint | the elbow opened by 12 / 17 mm, the wrist by 18 / 22 mm |
| The elbow had no fixed axis | it bent sideways by up to 22° (right) and 28° (left) at the top |

The skeleton checks of v0.3 find the opened joints and the sideways elbow in the v0.2 movement (`COMPARISON_V02_V03.md`); the landmark check finds an oversized blade and points outside the body (`tests/test_adapter.py`).

## 4. Who moves which bone

| Owner | Bones | Rule |
|---|---|---|
| **Engine, anatomical** | trunk, collarbone, shoulder blade, upper arm, forearm, forearm turn, hand, fingers, legs | posed by the engine; nothing else may move them |
| **Engine, follower** | male: `scap_glide_*` | driven once by the engine from the real movement of the blade; its own drivers are switched off in the played file |
| **Model** | the model's helper bones (for example `upperarm_tw0_*`, `shoulder_helper_*` on the female) | keep the rule the model's author gave them; the engine works that rule out and applies it once |
| **Not moved** | reference and unused helpers | carry no skin; listed, not hidden |

### The `scap_glide` question

- **What it is:** two helper bones of the male that carry skin over the shoulder blade (total weight 42 and 46 vertices). They hang from the trunk, not from the blade.
- **What its own drivers do:** turn it with the *height of the arm* and lift it by up to 15 mm, whatever the blade is really doing.
- **What happened in v0.2:** the engine turned the shoulder blade by 46–48°, while `scap_glide` did not turn at all (the export had put every bone into a rotation mode in which its driver had no effect) but was still lifted.
  The report left the bone out, so nobody was told. It was **not** a doubled movement: it was a missing one.
- **What v0.3 does:** the helper receives the real movement of the blade, scaled once, and its own drivers are off. The check measures the turn of the skin-carrying bones against the turn of the blade: ratio 1.0.
- **What guards it:** `ownership.audit` lists every bone that carries skin, its owner and how often each movement reaches it. A test applies the movement twice and not at all; both are found.
