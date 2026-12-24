# The shoulder blade on the rib cage

What was wrong in v0.2, where the reported 19.93 mm and 15.81 mm came from, and what v0.3 does instead.

Code: `hgpt_engine/thorax.py` (rib cage), `hgpt_engine/girdle.py` (solver), `hgpt_engine/skeleton_checks.py` (checks), `tools/attribute_girdle.py` (attribution).
Tests: `tests/test_shoulder.py`, `tests/test_adapter.py`.

## 1. The rib cage is a model of its own

v0.2 measured the blade against the **skin of the back**. Skin is not bone: the back muscles and the blade itself lie between the two, and the skin moves with the blade.

v0.3 has a rib cage of its own, independent of the skin: an egg-shaped closed surface whose width, depth and height come from the model's breastbone and spine landmarks and from published rib-cage sizes.
It is a **calibrated geometric approximation**, not a scan. It knows the curved back of the rib cage, the surface the blade glides on (with a layer of muscle between), and the vertical axis of the trunk.

| Model | Width | Depth |
|---|---|---|
| Male 07c | 335 mm | 223 mm |
| Female r78 | 233 mm | 149 mm |

## 2. The solver looks at the whole contact area

Seven points on the rib side of the blade are tracked together: upper corner, root of the spine, two points on the inner border, lower corner, the middle of the blade and the lower part of the outer border.
All heights of the arm are solved together in one optimisation, so the result is one smooth movement and not a set of separate frames. It balances:

- the collarbone turns about its joint with the breastbone and the blade about its joint with the collarbone (AC joint): both joints stay closed exactly, by construction, and the ball of the upper arm stays in the socket;
- all seven points keep the distance to the ribs they have in the standing pose, neither pressed in nor standing off;
- upward rotation and the collarbone are pulled softly towards the movement guide (`girdle_prior_v2`);
- backward tilt and outward turn have **no** guide: they follow from the contact with the ribs and from the range of the AC joint;
- the movement stays even.

No single point is solved at the expense of the others.

## 3. Where 19.93 mm (right) and 15.81 mm (left) came from

v0.2 reported how far the lower corner of the blade sank "into the back" during the press. Four things went into that number: the landmarks of the blade, the surface it was measured against,
the movement rules, and the solver. `tools/attribute_girdle.py` replays the v0.2 press and exchanges each of the four for its v0.3 counterpart, alone and in all 16 combinations.
It reproduces the reported numbers exactly (19.93 and 15.81 mm). The shares are Shapley values: each part's average effect over every order in which the parts can be exchanged. They add up to the whole difference.

| Part exchanged | Right | Left |
|---|---|---|
| Reported by v0.2 | 19.93 mm | 15.81 mm |
| **Reference surface** (skin → rib cage) | −7.74 | −6.60 |
| **Movement rules** (remembered table → sourced guide) | −5.39 | −4.87 |
| **Landmarks** (v0.2 guesses → measured on the model) | −5.26 | −2.41 |
| **Solver** | +0.03 | −0.18 |
| With everything exchanged | 1.58 mm | 1.74 mm |

Exchanging only the surface (measuring v0.2's movement against the ribs instead of the skin) already turns the number into −0.6 mm: no movement into the ribs at all.
**So the number never showed a bone going into the ribs.** It showed the blade moving under skin that was used as a stand-in for the ribs.

## 4. The real fault of v0.2 was a different one

The movement v0.2 delivered, measured again with the v0.3 landmarks against the rib cage (right / left):

| Point of the blade | v0.2 as delivered | v0.3 |
|---|---|---|
| Lower corner | stands **27–29 mm off** the ribs | 1.6–1.7 mm in, at most 0.4 mm off |
| Upper corner | pressed **23 / 22 mm in** | at most 3.4 mm in (limit 5) |
| Root of the spine of the blade | 13–17 mm in | at most 3.4 mm in (limit 5) |
| Outer border, lower part | about 32 mm off | 8.3 / 8.4 mm off (limit 8: warning) |

In v0.2 the blade was tipped: pushed into the ribs at the top and winging away at the bottom. The skin-based check could not see that and even reported the opposite at the lower corner.

Two more faults came to light with a check of the joints themselves: in v0.2 the collarbone moved 19.4 mm out of its joint with the breastbone and the blade 5.8–5.9 mm out of the AC joint. In v0.3 both stay closed.

## 5. What is still open

- Outer border, lower part: 8.3 / 8.4 mm off the ribs at the top on the male, 11.3 / 11.5 mm on the female (limit 8 mm). Reported as a warning on both.
- Upward rotation in the start position is 13.4° on the male's left (expected 13.5–19.9°) and 13.2° on the female (expected from 13.6°). Reported as a warning.
- The female's shoulder joint lies only about 26 mm under the skin, where at least 28 mm would be expected. This is a finding about the model; the limit was not loosened.
- The rib cage is an approximation. The distances above are distances to that approximation, and are always called that in the reports.
- `scapula/clavicle` guide values come from published means that were read in search excerpts, not in the full papers; see `EVIDENCE.md`.

## 6. Why the blade's bone starts in a strange place

The question was whether the scapula bone lying inward of and below the AC joint is a mistake. Measured from the AC landmark (inward / backward / downward):

| Model | Right | Left | Bone length |
|---|---|---|---|
| Male 07c | 21 / 39 / 68 mm | 19 / 40 / 68 mm | 92 mm |
| Female r78 | 5 / 38 / 14 mm | 5 / 38 / 14 mm | 108 mm |

Measured from the end of the collarbone's bone instead, the male has 28 / 44 / 78 mm (right) and 26 / 45 / 78 mm (left). v0.2 reported 38 mm inward and 78 mm downward. The downward figure agrees. **The 38 mm was a subtraction error in the v0.2 notes:** the two positions written down there are 28 mm apart, as measured now. The 44 mm backward were not mentioned at all.

- It is the same on both sides of one model and different between the models, so it is neither a coordinate-conversion error nor a landmark error.
- The script that built the male rig moves the outer end of the collarbone with the shoulder joint, but the scapula bone by only 60 % of that. That explains the direction of the offset; it has not been retraced step by step.
- It is therefore an **intentional rigging layout, not anatomy**. The bone's start is only the point the skinning turns about.

**The rig's bones were not moved.** The engine describes every anatomical point separately from the bones: a landmark is a fixed offset inside a bone's own frame. The solver moves the *landmarks* correctly and derives from that how the bone has to turn and shift.
The offsets are drawn in the viewer (switch on "Skeleton" and "Landmarks" together).
