# Where the skin first breaks, layer by layer

A finished frame is the sum of several layers. `tools/diagnose_layers.py` rebuilds every frame of the press layer by layer and measures each result with the same instruments,
so that a fault can be traced to the step that makes it. Everything here covers all 160 frames, every vertex and every triangle of the body.

## 1. The answer in short

1. **The extreme stretch of v0.2 (6.76 times) is real.** The measuring method was tested first and is exact.
2. **It starts in one place: ordinary bone skinning.** As soon as the bones carry the skin (layer 4), the man's armpit, inner upper arm and broad back muscle are already torn to about six and a half times their length, the woman's armpit and upper arm to more than ten times. Nothing before it is at fault, and nothing after it repairs it.
3. **Better skin weights alone do not solve it.** Weights that change as gradually as possible still leave 4.9 times on the man and 2.7 on the woman, and the body loses 12 % and 8 % of its volume.
4. **The models' own corrective shapes do not repair it.** On the man they touch about 50 points of one armpit only. On the woman they help a little at the start of the press and create new faults at the top.
5. **The engine's flesh and skin repair it** (layer 8): 6.07 → 1.85 on the man, 9.20 → 1.69 on the woman (limits: warning 1.6, failure 2.2, both unchanged since v0.2). The skin no longer crosses itself.
6. **Nothing is lost afterwards.** The played form, the exported file, Blender and the viewer show the same surface: on whole frames to about a thousandth of a millimetre, half-way between two frames within 0.08 mm (`COMPARISON_V02_V03.md`, section 6).
7. **The price:** the strain is spread out. Places that were quiet before, the man's waist and forearms above all, now stretch about two times. That is a warning, not a failure, and it is listed in `LIMITATIONS.md`.

## 2. The ruler first

Before any number was believed, the ruler was tried on the real meshes with a known answer:

| Test | Expected | Measured |
|---|---|---|
| body stretched to double length, pushed to half width | 2.0 and 0.5 | 2.0 and 0.5 |
| body turned and moved, not deformed | 1.0 everywhere | largest error 0.00000013 |
| rest and posed mesh have the same points in the same order | yes | yes |
| edges of no length left out | – | none exist |

Then v0.2's own numbers for the man were calculated again with this ruler. They agree to the last digit reported:

| At frame 44 of v0.2, man | v0.2 said | Measured again |
|---|---|---|
| shoulder, 99.9 % of edges stay under: stretch, squeeze | 6.006, 4.51 | 6.006, 4.51 |
| shoulder, longest single edge | 6.76 | 6.76 |
| edges over 1.6 times | 2,594 | 2,594 on the whole body: 1,883 at the shoulder, 11 at the hands, 700 on the trunk (points led by the spine and neck bones) |
| shoulder, most squeezed single edge, worst frame | 9.65, every fourth frame | 9.65 at the same frames; 10.35 when every frame is looked at |

The same tests run on small synthetic meshes in `tests/test_meshops.py`. All layers are compared in the same space: positions of the model's own points, metres, standing pose as reference.

## 3. The twelve layers

| Layer | What it is | Man | Woman |
|---|---|---|---|
| 1 | resting mesh as stored | used | used |
| 2 | resting mesh with its fixed shapes: **the reference** | used | used |
| 3 | skeleton pose | bones only, no skin; see the skeleton report | same |
| 4 | bones and skin weights alone | used | used |
| 5 | helper bones moved by constraints | the model has none | upper-arm and shoulder helpers |
| 6 | helper bones moved by drivers | shoulder-blade follower, moved once by the engine | follow the same rule |
| 7 | the model's own corrective shapes | used | used |
| 8 | the engine's flesh, skin and hands | v0.3 only | v0.3 only |
| 8b | played form: four weights per point and a few shapes | v0.3 only | v0.3 only |
| 9 | Blender smoothing modifiers | the model has none | not used by the engine; taken apart in `SMOOTHING_STUDY.md` |
| 10 | complete surface evaluated by Blender | used | used |
| 11 | exported file | used | used |
| 12 | surface in the viewer | used | used |

For every layer the report holds: how far it moves the skin, stretch and squeeze of edges, growth and loss of triangle area, turning of the surface, volume of the body and of twelve parts, crossings, all by named body area and side
(`layers.json`, private because it belongs to a private model; coloured pictures: `tools/heat_sheet.py`).

## 4. The whole shoulder, all versions

Stretch and squeeze are the values that 99.9 % of all edges stay under, worst frame. "Over 1.6" counts edges. Crossings are pairs of triangles that cross and do not when standing.
The table looks at whole frames; the complete check also looks half-way between them. That changes one of these numbers: the squeeze of the old movement on the woman's right body jumps to 10.0 at frame 60.5, between two frames (7.69 on whole frames).

| Version | Measure | 4 weights | 5/6 helpers | 7 model's shapes | 8 engine | 10–12 Blender, file, viewer |
|---|---|---|---|---|---|---|
| Man v0.2 | stretch | **6.01** | 6.01 | 6.01 | – | 6.01 |
| | squeeze | **4.51** | 4.51 | 4.51 | – | 4.51 |
| | edges over 1.6 | 1,886 | 1,883 | 1,883 | – | 1,883 |
| | crossings shoulder / elbow / hand | 25 / 229 / 413 | same | 25 / 228 / 413 | – | same |
| | body volume | −1.3 % | −1.4 % | −1.4 % | – | −1.4 % |
| Man v0.3 | stretch | **6.07** | 6.07 | 6.07 | **1.85** | 1.85 |
| | squeeze | **5.08** | 5.08 | 5.08 | **2.21** | 2.20 |
| | edges over 1.6 | 2,028 | 2,028 | 2,028 | 1,095 | 1,094 |
| | crossings shoulder / elbow / hand | 496 / 223 / 53 | same | 483 / 206 / 53 | **0 / 0 / 0** | 0 / 0 / 0 |
| | body volume | −3.9 % | −3.9 % | −3.9 % | −2.9 % | −2.9 % |
| Woman v0.2, body as delivered | stretch | **11.88** | 11.90 | no driven shapes | – | 11.26 |
| | squeeze | **18.75** | 18.75 | – | – | 24.89 |
| | crossings shoulder / elbow / hand | 328 / 165 / 821 | 44 / 165 / 821 | – | – | 178 / 199 / 817 |
| Woman, v0.2 movement on the right body | stretch | **9.15** | 9.40 | 9.36 | – | not recorded |
| | squeeze | **10.09** | 10.09 | 7.69 | – | not recorded |
| | edges over 1.6 | 2,192 | 895 | 1,051 | – | not recorded |
| | crossings shoulder / elbow / hand | 0 / 228 / 821 | 10 / 228 / 821 | 42 / 224 / 821 | – | not recorded |
| Woman v0.3 | stretch | **8.99** | 9.22 | 9.20 | **1.66** | 1.69 |
| | squeeze | **12.78** | 12.78 | 12.38 | **1.81** | 1.81 |
| | edges over 1.6 | 2,278 | 1,022 | 1,179 | 332 | 339 |
| | crossings shoulder / elbow / hand | 171 / 234 / 384 | 201 / 234 / 384 | 211 / 234 / 384 | **0 / 0 / 0** | 0 / 0 / 0 |
| | body volume | −1.3 % | +0.9 % | −2.0 % | −1.0 % | −1.0 % |

Each number is the worst frame for that measure alone, so the numbers of one row need not come from the same frame. On the woman 54 more pairs remain, at places where her source file already crosses while she stands.

"Woman v0.2, body as delivered" used a body that already had a press shape baked into its resting form. That was a mistake of v0.2 (it also made her shoulders look raised). Her middle row removes it, so that movements are compared on the same body.

Layers 4 to 7 of v0.3 are not better than those of v0.2, and that is the point: **a better movement of the bones does not repair the skin.** The two problems are separate and were solved separately.

## 5. Which parts of the body

Largest stretch of either side. "Before" is layer 7 (everything the model itself does), "after" is what is played. Bold = beyond the failing limit of 2.2.

| Area | Man before | Man after | Woman before | Woman after |
|---|---|---|---|---|
| armpit hollow | **6.67** | 1.95 | **10.92** | 1.94 |
| armpit, arm side | **6.54** | 1.97 | **13.75** | 1.78 |
| armpit, chest-wall side | **4.53** | 1.69 | **7.77** | 1.91 |
| back armpit fold | **5.67** | 1.71 | **5.00** | 1.69 |
| front armpit fold | **2.51** | 1.79 | **8.96** | 1.61 |
| broad back muscle (latissimus) | **6.46** | 2.14 | **4.47** | 1.71 |
| below the shoulder blade (teres major) | **2.52** | 1.68 | **5.31** | 1.76 |
| side of the rib cage | **4.58** | 1.61 | 1.27 | 1.60 |
| shoulder-blade area | **2.80** | 1.80 | **3.53** | 1.47 |
| upper back | **3.87** | 1.58 | **9.17** | 1.64 |
| lower back | **2.41** | 1.99 | 1.00 | 1.09 |
| chest | **2.93** | 1.59 | **8.89** | 1.63 |
| back of the upper arm | 2.11 | 1.81 | **10.54** | 1.61 |
| front of the upper arm | 1.92 | 1.92 | **5.02** | 1.62 |
| side of the shoulder | 1.26 | 1.43 | **3.44** | 1.65 |
| back of the shoulder | 1.58 | 1.75 | **3.31** | 1.24 |
| front of the shoulder | 1.32 | 1.77 | 1.66 | 1.61 |
| elbow | 1.94 | 1.77 | **3.32** | 1.56 |
| hand and fingers | 1.72 | 1.73 | **6.10** | 1.76 |
| forearm | 1.30 | 2.11 | 1.40 | 1.42 |
| belly and waist | 1.12 | 2.01 | 1.42 | 1.64 |

Squeeze tells the same story. Before: man's elbow 17.1, broad back muscle 15.8, chest 14.0; woman's upper back 23.4, elbow 20.3, shoulder-blade area 14.2. After: at most 3.06 on the man (shoulder-blade area) and 2.21 on the woman (armpit, chest-wall side); failure starts at 4.0.
On the man a few places are squeezed more than before (shoulder-blade area 1.5 → 3.1), because loose skin now has to go somewhere instead of being pulled apart.

## 6. The suspects, one by one

| Suspect | How it was tested | Finding |
|---|---|---|
| the measurement | section 2 | right |
| bones that change size | scale of every bone in every frame | none does (largest deviation 0.003 %) |
| joint centres | v0.2 (joints up to 20 mm apart) against v0.3 (joints closed to 0.01 mm) at layer 4 | no influence on the skin's stretch: 6.01 and 6.07. The open joints were a fault of their own and are repaired |
| **skin weights** | layer 4 alone; then weights made softer and softer | **the origin.** Man at lockout: 6.07 as authored, 5.73 softened, 4.92 as soft as possible; then the arms lose their form (volume −11.7 %). Woman: 8.99, 4.48, 2.73 (volume −7.6 %, squeeze 4.5). On both, the skin still crosses itself in 201 and 475 places |
| stretch bones | list of constraints | the man has none. The woman's helpers halve the number of overstretched edges and leave the worst ones |
| helper-bone drivers | layer 6 against 4 | hardly any influence on the man (0.0–3.6 mm). In v0.2 half of the shoulder-blade follower's movement was lost during baking, see `SCAPULAR_CONTACT.md` |
| wrong activation of corrective shapes | section 7 | yes, but too small to matter for the stretch |
| layers working against each other | section 7 | yes, on the woman |
| wrong reference shape | layer 1 against 2 | yes, for the woman as delivered in v0.2: her stored body differs from its own standing shape by up to 55 mm |
| export and viewer | layers 11 and 12 | no change at all |

**How far could anyone get?** Take the skin of the waist and the skin of the lower quarter of the upper arm. The shortest way between them over the surface is known when standing, and the straight distance between them is known at lockout. Whatever the method, some skin along that way must stretch at least by the ratio of the two:

| Side | Way over the skin, standing | Distance at lockout | Least stretch | If the skin may slip 20 mm at both ends |
|---|---|---|---|---|
| man, right / left | 321 / 322 mm | 525 / 534 mm | 1.64 / 1.66 | 1.51 / 1.54 |
| woman, right / left | 372 / 359 mm | 559 / 555 mm | 1.51 / 1.55 | 1.40 / 1.44 |

This is a lower bound for the average along that way; the worst single place is always above it. With the approved standing surface the man therefore cannot stay under the warning limit of 1.6 by a safe margin. The limit was not moved; the warning stays.
The way itself is what counts: skin weights hand the skin over from trunk to arm within 79 mm (man) and 86 to 91 mm (woman), although about 320 to 370 mm of skin lie between the two. That is the tear.

## 7. The models' own corrective shapes

The model's shapes are switched on by simple triggers: one angle or one height. `tools/audit_correctives.py` compares, for every shape and every frame, the arm's real pose with the pose the shape was sculpted for,
in six quantities: direction of the upper arm, its twist, shoulder-blade rotation, collarbone, elbow bend, forearm rotation.

Note on names: in both source files `_L` is the person's **right** side and `_R` the left. This text always means the person's own side.

**Man.** Every shape reaches full strength in its own pose, so the triggers work as built. In the press they meet other poses:

| Shape | Strongest | Active | In a pose it was not made for |
|---|---|---|---|
| FOLD_105 | 0.98 at f19 | all 160 frames | all: the upper arm is twisted differently |
| FOLD_170 | 0.92 at f39 | 100 frames | all: shoulder blade and collarbone stand differently |
| FOLD_55 | 0.22 at f0 | 52 frames | all: twist |
| ELBOW_90, right / left | 0.98 / 0.96 | 72 / 76 frames | none |
| ELBOW_115, right / left | 0.39 / 0.49 at f0 | 52 / 56 frames | 16 / 4 frames |

- The three FOLD shapes consist of 40 to 49 points **on his left side only**. The right armpit has no corrective at all, and lifting the right arm alone moves the skin of the left armpit by up to 18 mm.
- FOLD_105 and FOLD_55, and ELBOW_90 and ELBOW_115, are on at the same time and add up (up to 6.9 mm shared).
- None of them changes the stretch of the shoulder. The elbow shapes reduce crossings (up to 30 pairs at f20) and increase the squeeze of the elbow there (6.9 → 10.1).

**Woman.** Her elbow shapes fit. All shapes of shoulder, armpit and upper arm work in poses they were not made for.

- Where `BICEPS_R51` and `SHOULDER_BULGE_FIX_R29` both act (800 to 900 points of the upper arm), one is exactly the reverse of the other: about 20 mm at f0 that cancel out. Probably the later shape was made to take back part of the earlier one; the female team can tell.
- `ARMS_OUT` and `PIT_HOLLOW` work against each other in part (7 mm, one side only).
- `PIT_HOLLOW` is driven to strength −2, twice as far as it was sculpted, and backwards. That is how the rig was built, not a fault of the engine: the press stored in the source file drives it to −1.96.
- `ELBOW_POINT` is switched on fully and does nothing: the shape is empty.
- The group "shoulder shape" lowers the stretch in the lower half (5.17 → 3.61 at f0) and costs 2.8 % of body volume. At lockout it is the **only** cause of the elbow's stretch (1.04 → 2.87) and squeeze (1.08 → 2.45), and it adds 27 of the crossings.

These shares are Shapley values: every group is switched on and off in all combinations, and the change is divided fairly. They were measured in frames 0, 20 and 45 (rack, middle, lockout), not in all frames.

**No shape of either model is active in the standing pose** (0.0 mm).

**What the engine does with them.** Nothing is deleted or switched off in general. Inside the area the engine solves, its own surface replaces skinning and shapes together; the report states for every area how much of it is rebuilt. Outside, they work as before.

## 8. Shapes that know their pose

`correctives.py` offers a better trigger for later use. A shape is tied to complete arm poses in the six quantities above, not to one angle. Between known poses it is mixed smoothly; in the standing pose it is exactly zero; far from every known pose it fades to zero instead of guessing.

Test: the engine's solved skin was turned into shapes at 11 poses of the press and compared at the 19 others. Largest error 8.2 mm on the man and 2.7 mm on the woman, average 0.1 to 0.2 mm, where leaving the shapes out would be wrong by up to 140 and 124 mm.
In poses outside the press (arm straight forward, arm sideways, elbow curl with the arm hanging) the shapes switch themselves off completely. So they need more solved poses before they can serve another exercise.
**Status: experimental, tested, not used in the delivered animations.**

## 9. Repeating it

```
python3 tools/diagnose_layers.py CASE.json OUT_DIR --glb FILE.glb --viewer RECORDING --blender RECORDING
python3 tools/heat_sheet.py CASE.json OUT_DIR/heat.npz strain.png --frame 45
python3 tools/heat_sheet.py CASE.json OUT_DIR/heat.npz moved.png --show move
python3 tools/heat_sheet.py CASE.json - shapes.png --show shapes
python3 tools/audit_correctives.py CASE.json shapes.json --parts audit,shares,pose_space
```
