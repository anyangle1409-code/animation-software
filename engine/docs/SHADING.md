# Why the model looked faceted, and what was changed

**Answer:** the facets were never in the shape. All 56,954 polygons of the approved male model are *stored* with the "flat" shading flag. The v0.2 exporter copied that
flag faithfully: it cut the skin into separate triangle corners, each with the direction of its own triangle. v0.3 writes one smooth surface direction per skin point,
calculated from the unchanged geometry. No point was moved, no smoothing of the shape is involved, and the approved model file was not touched.

Tool: `tools/compare_shading.py` · tests: `tests/test_shading.py`, `tests/test_export.py` · pictures are private and part of the review pack.

## How it was tested

The same moment (frame 45, arms at the top), the same camera, the same projection, the same light and the same size, in six versions. Blender only supplies the surface
direction it would shade with at every point; camera, light and shading formula are the viewer's own. So the pictures can only differ by geometry and by surface directions.
Every picture has 3 × 3 samples per pixel.

"Roughness" is how abruptly brightness changes from pixel to pixel inside the body, compared with Blender's smooth picture (1.00).

| Picture | Male: roughness | Male: average difference from the viewer (of 255) | Female: roughness | Female: average difference |
|---|---|---|---|---|
| v0.2 file in the viewer | **3.21** | other pose and shape | 2.98 | other pose and shape |
| Blender, shading as stored in the source model | **3.08** | 2.9 | 1.00 | 0.4 |
| Blender, smooth | 1.00 | 0.5 | 1.00 | 0.4 |
| v0.3 file loaded back into Blender | 1.06 | 0.2 | 1.07 | 0.3 |
| the same, points along picture seams joined | 1.06 | 0.2 | 1.02 | 0.2 |
| v0.3 file in the viewer | **1.07** | – | **1.02** | – |

The surface directions inside the files say the same:

| | v0.2 | v0.3 |
|---|---|---|
| Male skin: stored points for 56,677 real points | 227,034 | 56,677 |
| Male skin: edges at which the shading jumps by more than 1° | 61.1 % | 0.0 % |
| Male skin: size of the jump (95 % are smaller) | 17.5° | 0.0° |
| Dumbbells: edges with a jump | 51.8 % (simple blocks) | 0.0 % (real dumbbell) |

## Every possible cause, one by one

| Possible cause | Result |
|---|---|
| Flat shading | **This was it**, for the man. The woman's model is stored smooth; her v0.2 picture is rough because the armpit was torn, not because of shading |
| Missing surface directions | No. Both files contain them for every point |
| Wrong interpolation in the viewer | No. The viewer interpolates between points; with smooth directions it equals Blender |
| Surface directions not turned with the bones | No. They are turned with the skin, and compared with the evaluated surface at all 160 frames and 159 moments in between: 99 % are within 0.27° (man) and 0.38° (woman) |
| Corrective shapes without their own directions | Checked. v0.3 stores the change of direction for every shape, so the light is right while a shape acts |
| Points stored several times | A consequence of the flat flag, not a cause: v0.2 stored the male skin four times over |
| Export | The exporter did what the flag said. v0.3 ignores the flag for skin and cloth and calculates smooth directions |
| Viewer shader | No. The formula was repeated in Python and gives the viewer's picture to within about half a brightness level on average |
| The shape itself | No. The same shape is smooth in Blender as soon as the flag is changed |

## Two things that look like faults and are not

- **A thin crooked line in the woman's right armpit** appears only when the v0.3 file is loaded into *Blender*. Files of this kind must store points twice where the pieces of
  the skin picture meet. Blender then calculates the light on both sides of that border separately. With Blender's own option that joins such points the line is gone, and
  the viewer never shows it. In the file the two copies are exactly equal, in position and in direction.
- **Single light or dark pixels** (32 of about 500,000 in the woman's picture, none in the man's). They lie on ordinary triangle edges of the bra. An exact calculation puts the
  fabric 6 to 38 mm in front of the skin at every one of them, the stored surface has no gap there, and Blender does not show them. They come from the software graphics
  driver of the test machine, which has no graphics card. Whether a real phone or PC shows any has not been tested.

## Limits

- The shoes keep the hard edges of the source model: it stores their points separately along the seams of the sole and the panels.
- The comparison was made at one moment from the main review angle. The surface directions themselves are checked at every frame (`tools/check_export.py`).
- Tested in a desktop browser without a graphics card, not on an iPhone.
