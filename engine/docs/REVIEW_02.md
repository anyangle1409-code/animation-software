# Exercise review 02

Experimental geometry corrections only. Keep 05 and 07 unchanged. The inputs are the private Review 01 caches. Preserve those inputs and choose a new output folder. This offline pass is specific to the V12 topology. It does not generate app-ready animation tracks.

From the private cache root, provide press/source.glb, hammer/ with layout and indices, w5/ for the corrected standing curl, batch/prone/ for the reverse curl, batch/01 through 04 and batch/10 through 12. For 09, generate rev/grad with the standard curl recipe using linear interpolation of roll_degrees against phase t in build_curl.chain. This gives a half-cosine turn over two seconds. The review command also reads batch/10 for the seated body and shifts the hands and weights together.

```sh
OPENBLAS_NUM_THREADS=1 python /path/to/engine/tools/review_corrections.py new-review 01,02,03,04,06,08,09,10,11,12
```

Render 0 through 40 then 39 through 1 twice at 20 fps. For the presses play 0 through 79 twice. For 06 alternate arms using the original standing x coordinate and hold the inactive arm and dumbbell at frame 0. Hide mesh parts 5 through 8 for 01 and 03. The original weight buffers remain solely for format compatibility.

Knee, hand and arm corrections operate on the evaluated surface. Both squats protect the shorts hem. The calf trial lifts the back section of the shoe by about 99 mm. The rotating seated curl moves the forearms out slightly during the turn. The existing overlap in the hand and handle contact findings remain open on both seated presses. Inspect corrected surfaces visually, especially knee shape, elbow folds and wrist alignment. Recalibrate with the final model before promotion.
