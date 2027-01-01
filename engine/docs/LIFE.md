# Signs of life: blinking, breathing, the chest with raised arms, a hint of head movement, hair that swings

An exercise is solved first. The signs of life are laid on top afterwards (`tools/add_life.py`) and never change it: each one is a **named shape of the
person** with a **time course of its own**, or a tiny turn of the head bones. The shapes belong to the person and serve every exercise; only the time
courses are made anew for each clip.

| Shape | What it does | Where the amount comes from |
| --- | --- | --- |
| `life_lid_half`, `life_lid_closed` | the upper lid slides down in front of the eye | the person's own lid lines, read from the painted eye |
| `life_chest_lift_R`, `life_chest_lift_L` | the supported chest rises with the raised arm of its side, a little late, and settles | height of the fullest place in the reference models of this person |
| `life_breath` | chest and upper belly fill while the weight comes down, empty while it is lifted | **chosen**, about 4 mm |
| `life_hair_side`, `life_hair_fore` | tied-back hair hangs plumb and lags a little behind the head | **calculated** from the movement of the head, nothing added |
| turn of neck and head | less than one degree, whole rounds per clip | **chosen** |

## What is measured, what is chosen

Nothing here is measured human movement. Searches (January 2027) gave these published values, read from summaries, not from the full papers:

- Blink: closing takes about 75 to 100 ms, the eye is covered for about 40 to 200 ms, the whole blink takes 250 to 450 ms; closing is clearly faster than opening
  (records `blink_review_2023` and `blink_healthy_2008` in `data/evidence_v4.json`, excerpts only).
  Used: closing 100 ms, closed 50 ms, opening 200 ms. At 20 frames per second that is two frames down, one or two closed, four up.
- Blinks per minute at rest differ a lot between people; one small study names 19 for women and 11 for men, others find a difference only while reading. Used: an uneven rhythm of that order.
  Many natural blinks close the eye only by half to three quarters; the models close it fully every time (chosen).
- Breathing: **no values in millimetres for standing people were found.** The order (in while lowering, out while lifting) is common coaching practice.
- Lift of the chest with raised arms: **no values in millimetres were found.** The references of the person give the amount.
- Hair: no source needed for the swing, it is the slowest swing of a hanging rope (`life.hang`, `life.rope`): for 30 cm one swing takes 0.9 s. How quickly it calms down
  (damping 0.2) is **chosen**. In a calm press the free end moves about 7 mm forward and back.

## How the lids are made (`hgpt_engine/eyelids.py`)

The models have closed, painted eyes: one surface runs over lid and eyeball. A lid that only pushes this surface down would pull the painted eye with it.

1. The net round each eye is made finer without leaving the surface (edges 1.6 mm, along the lid 0.8 mm). Every new point is a mixture of the old points
   of its triangle and keeps their bones, weights, shapes and picture co-ordinates in the same mixture.
2. It is cut along the painted edge of the upper lid. The points of the cut exist twice: one row stays at the eye, one belongs to the lid.
3. The lid slides down in front of the eye: the lash line as one piece, the skin above it unrolls, the brow stays. It rests 0.35 mm in front of the eye and ends
   0.3 mm below the line of the lower lid. Two shapes (half, closed) keep it on the curved eye on the way.

With open lids the surface is exactly the old one; the tool measures that and refuses to write anything else.

## Clothes

The lift of the chest and the breath are defined on the skin. A garment that lies on it (`meshes` in the file of the person) takes over the shift of the skin that is under it in
the moment of the largest lift (`life.on_cloth`), not by the same rule of heights and widths: with raised arms other cloth lies over a place of the skin than while
standing, and two shapes made by the same rule came apart by up to 1.5 mm, so that skin showed through a bra by 0.7 mm. Where cloth bridges a hollow it hangs between the
places that lie on.

## How it is checked

A blink stretches the lid skin to three times its length within a tenth of a second, as real lids do. Checks that look for stretched skin, sudden
movement or a changed face must call that a fault. Their limits stay as they are; instead

- the parts *skin, contours, transfer, smooth* and *face* are measured **without the two lid shapes** (`Stage.without`), and say so in every row;
- the part **life** (`hgpt_engine/life_checks.py`) measures the blink itself on every frame and half frame: the eye closes (0.1 / 0.5 mm may stay open), the lid
  stays in front of the eye, lid and eye do not cross, the blink is neither a flicker nor a nap, nothing outside the reach of the lids moves, and between
  the blinks the face is the approved face;
- breathing and the lift of the chest **stay in all other checks**, also in those of the clothes; only their size is noted in addition.

The cut gives points in pairs at the same place. Two triangles on both sides of such a seam are neighbours, not a crossing: `meshops.same_place` tells the
crossing test which points count as one. What crosses elsewhere is found as before (`tests/test_life.py`).

## Use

```
python3 tools/add_life.py CASE_play.json PERSON_life.json OUT_FOLDER TAG                                    # the first exercise of a person
python3 tools/add_life.py OTHER_play.json PERSON_life.json OUT_FOLDER TAG_2 --shapes TAG_shapes.npz          # every further one
```

The shapes are made **once per person**, at their full amount, with the first exercise (`TAG_shapes.npz`, format `hgpt.life_shapes/1`). Every further exercise takes this file and
only works out its own time courses: how much of the full lift, breath or swing is due at every moment. Without that, two exercises would hold two slightly different persons and could
not share one file (`docs/SHARED_MODEL.md`).

- The lift of the chest is counted from the arm angle of the standing model: arms that hang lift nothing.
- While the arms move, the breath follows them. In a clip without lifting the person breathes calmly, 14 times a minute (**chosen**, a usual resting rate), rounded to whole breaths
  per clip so that the clip can be repeated without a jump.

`PERSON_life.json` (format `hgpt.life/1`) holds lid lines, heights and amounts of one person. It contains co-ordinates of a private model and does not
belong into a public place. The tool writes new files only (package with the finer net, played form, movement, case, report) and touches nothing that exists.

## What is missing

- Brows, cheeks and lower lids stay still during a blink; with a real one they move a little.
- The eyes look straight ahead all the time.
- The chest follows the elevation of the arms only. Running and jumping need a movement of their own.
- Hair swings as one soft piece. Loose long hair, or hair that touches the back, needs more than that.
