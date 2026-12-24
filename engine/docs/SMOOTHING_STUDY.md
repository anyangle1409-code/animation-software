# HGPT_ShoulderSmooth and the other Blender-only skin layers of the female r78

Status: finished measurement on isolated copies. **The original file was opened read-only and never saved.** Nothing in this study changes the female model;
what to do about it is for the owner and the female model's own team to decide.

Tool: `tools/study_smoothing.py`. Rules of measurement: `hgpt_engine/smoothing.py`, tested in `tests/test_smoothing.py` with movements whose answer is known.

## What was measured

The body of the source file has a stack of 14 parts after its skeleton. Five of them smooth the skin, five are geometry-node shape layers:

| Order | Part | What it is |
|---|---|---|
| 1–2 | skeleton and arm-volume skinning, corrective shapes | the skin as the rig makes it |
| 3 | `HGPT_ShoulderSmooth` | corrective smoothing, 30 passes at 0.8, 9,124 vertices at more than half strength |
| 4–5 | `HGPT_PitSmooth`, `HGPT_PitSmooth2` | the same around the armpit, 40 and 60 passes at 0.9 |
| 6–7 | `HGPT_FoldRelax_L`, `HGPT_FoldRelax_R` | plain smoothing without any memory of the standing shape, switched on by the height of the elbow |
| 8–12 | armpit, biceps and underside shapes | geometry nodes, switched on by the height of the elbow |

One copy of the body per stage was made in memory, each with one more part switched on, and Blender itself evaluated every one of them. Three movements were used:

| Movement | Poses measured | Coverage |
|---|---|---|
| the file's own press | 80 | **sampled**: every second frame |
| v0.2 press on the correct body | 67 | every distinct pose of the motion |
| v0.3 press | 30 | every distinct pose of the motion |

## How far each part moves the skin

Worst pose / average over the poses, in millimetres, over the vertices the part touches.

| Part | Movement | Vertices | Largest | Average | RMS | 95th percentile | 99th percentile |
|---|---|---|---|---|---|---|---|
| `HGPT_ShoulderSmooth` | file's own press | 11,759 | 58.3 / 38.6 | 4.3 / 3.0 | 8.6 / 5.6 | 20.3 / 12.5 | 38.6 / 24.2 |
| | v0.2 | 11,272 | 54.2 / 38.7 | 4.5 / 3.5 | 8.5 / 6.0 | 20.9 / 14.1 | 35.2 / 23.6 |
| | v0.3 | 11,259 | 55.0 / 38.7 | 4.7 / 3.5 | 8.9 / 6.1 | 22.1 / 14.6 | 37.3 / 24.6 |
| `HGPT_PitSmooth` | v0.3 | 1,290 | 3.5 / 2.4 | 0.4 / 0.3 | 0.8 / 0.6 | 2.1 / 1.4 | 3.1 / 2.0 |
| `HGPT_PitSmooth2` | v0.3 | 2,866 | 25.8 / 17.7 | 3.1 / 2.2 | 5.5 / 3.9 | 13.8 / 9.8 | 21.3 / 14.9 |
| `HGPT_FoldRelax_L` | v0.3 | 811 | 20.8 / 10.5 | 6.6 / 3.2 | 8.4 / 4.1 | 17.5 / 8.8 | 20.1 / 10.1 |
| `HGPT_FoldRelax_R` | v0.3 | 789 | 20.5 / 10.3 | 6.4 / 3.1 | 8.2 / 4.0 | 16.9 / 8.5 | 19.6 / 9.9 |
| the five shape layers | v0.3 | 15,177 | 87.8 / 60.8 | 15.5 / 10.8 | 24.1 / 16.3 | 58.8 / 38.2 | 75.6 / 51.7 |
| **all five smoothers together** | v0.3 | 11,259 | 68.2 / 48.0 | 6.2 / 4.4 | 12.0 / 8.0 | 28.9 / 18.7 | 50.5 / 33.0 |
| **everything after the correctives** | v0.3 | 15,524 | 128.2 / 87.6 | 17.9 / 12.5 | 28.6 / 19.2 | 69.4 / 45.7 | 93.5 / 62.2 |

The figures of the file's own press are almost the same as those of the engine's two presses. The large movements are therefore a property of the model, not of the engine's motion.

Standing still, `HGPT_ShoulderSmooth` moves the skin by up to 1.8 mm; the shape layers move it by up to 33 mm.

Where `HGPT_ShoulderSmooth` moves the skin most (largest movement in any pose, v0.3 press, right / left): chest edge at the armpit 32 / 55 mm, inner armpit wall 36 / 54, hollow 36 / 49, outer wall 47 / 49,
back of the upper arm 43 / 38, front fold 25 / 32, front of the upper arm 22 / 33, latissimus 29 / 29, teres major 22 / 26, upper back 38 / 38, elbow 16 / 16. Front of the shoulder, side ribs and belly stay below 10 mm.

## What that does to the skin

Worst pose of the v0.3 press, whole shoulder region. Limits: stretch fails above 2.2, squeeze above 4.

| Skin after … | Stretch (99.9 %) | Largest stretch | Squeeze (99.9 %) | Self-crossings | New sharp ridges | New sharp creases | Edges beyond the limits | Body volume |
|---|---|---|---|---|---|---|---|---|
| skeleton only | 9.73 | 25.1 | 12.6 | 214 | 1,197 mm | 970 mm | 1,605 | +1.2 % |
| corrective shapes | 9.87 | 24.5 | 12.4 | 237 | 3,121 mm | 3,618 mm | 1,699 | −1.6 % |
| `HGPT_ShoulderSmooth` | 6.13 | 13.6 | 10.3 | 271 | 56 mm | 84 mm | 1,299 | −1.5 % |
| all five smoothers | 5.03 | 10.9 | 10.3 | 195 | 0 mm | 14 mm | 1,298 | −1.6 % |
| the complete Blender surface | 3.57 | 7.5 | 6.1 | 470 | 1,592 mm | 1,719 mm | 1,037 | −2.7 % |

The same table for the file's own press: 10.5 → 6.5 → 5.3 → 3.2 for the stretch and 208 → 125 → 125 → 123 for the crossings.

## The questions, answered

**Does it correct small irregularities?** Only partly. On average 42–46 % of what `HGPT_ShoulderSmooth` does is taking away bumps finer than about 15 mm. The other 54–58 % is broad reshaping of the shoulder.

**Does it conceal invalid geometry from upstream?** Yes, and that is its main effect. On average 69–75 % of its movement, and up to 92 % in the worst poses, happens at skin that was already stretched or squeezed beyond the limits before it.
It takes more than a third off the worst stretch but does not repair it: afterwards the stretch is still 6 times the resting length, and 76 % (1,299 of 1,699) of the invalid edges are still there. It looks smooth and is still wrong.

**Does it remove necessary folds?** Yes. The corrective shapes leave more than 3 m of new ridges and as much of new creases at the top of the lift; after `HGPT_ShoulderSmooth` 56 mm and 84 mm are left, after the two `FoldRelax` parts next to nothing (14 mm of crease).
It cannot tell a false pinch from a true armpit fold, so both go. That is why the file needs geometry-node layers afterwards to bring an armpit shape back.

**Does it shrink the surface?** Not as a whole: the volume of the body changes by less than 0.2 %. Locally it moves volume around. In the worst poses of the three movements the shoulder cap gains 4 %, the side of the chest gains 4–9 %,
the elbow loses 4 %, back and flank change by −2 to +1 %, and the upper arm changes by −4 to +4 % (percent of the zone's standing volume, each zone closed with flat lids). For the armpit itself no percentage is given: that patch of skin encloses next to no volume of its own.

**Does it create something a phone or another program cannot reproduce?** Yes. Neither glTF nor the app has such a modifier. Its result can only be baked in, one movement at a time.
To play the smoothing of one press within 0.15 mm takes 18 extra shapes over 10,900 vertices (v0.3), 19 (v0.2) or 39 (the file's own press); everything after the correctives takes 29, 23 or 48.
The two `FoldRelax` parts and the shape layers are switched on by the height of the elbow above the shoulder. In any exercise where the elbow is high for another reason (lying down, hanging, bending forward) they would act in the wrong pose.

## What this means for the engine

- v0.3 does **not** use any of these parts. The engine starts from the bones, the skin weights and the standing shape, solves flesh and skin itself, and the result is played by four bones per vertex and a few shapes.
- The complete Blender surface of the source and the engine's surface can be compared under the same rules; see `COMPARISON_V02_V03.md`.
- Recommendation for the female model's own team, for information only: the smoothing is a consequence, not a cause. The skin arrives there already stretched almost 10 times by the skinning.
  Taking the smoothers out without replacing what happens before them would show that damage openly. The original file was therefore left exactly as it is.
