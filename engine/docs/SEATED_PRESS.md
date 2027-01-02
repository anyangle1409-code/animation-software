# Upright seated press trial

Offline draft for the private v12 standing press. Use a fresh output path for each run. From engine/ with Node, Python, NumPy and Blender installed, run

```sh
node tools/press_frames.mjs /private/source.glb /private/base
python tools/build_seated_press.py /private/source.glb /private/base recipes/seated_press.json /private/chair
blender -b -t 2 --python-exit-code 1 -P tools/check_seated_press.py -- /private/base > /private/standing.log
blender -b -t 2 --python-exit-code 1 -P tools/check_seated_press.py -- /private/chair > /private/seated.log
blender -b --python-exit-code 1 --python-expr "import sys,os,unittest;sys.path.insert(0,os.getcwd());assert unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('tests')).wasSuccessful()"
```

Append frame numbers after the folder to sample individual frames. Check for 160 distinct PRESS_CHECK records per full log. The checker reports observations and does not grant approval. Keep buffers, source and renders private.

The recipe assumes metres, Y up, +Z forward, stationary legs and the named joints in the corresponding GLB. Mesh order is body twice, shorts, shoes twice and four weight parts. Check mappings before reuse. The solver translates the upper body and loads together, pitches the thighs to meet the floor constraint and moves each shin and shoe together. A separate approximation bends the evaluated skin and shorts. The proxy bench has a compressible upper pad. No force or cloth simulation is performed.

Output comprises layout.json, checks.json, index buffers, world matrices and per-frame float32 positions followed by normals per mesh, with bench parts appended. This is an offline review format. Render at the same front-left 45 degrees throughout, 600 by 1000, 20 fps, two reps over eight seconds.

## First run

Both sole minima stayed at floor level. The minimum shorts height was 0.38 mm above seat height. Peak back pad displacement was 13.24 mm. No bench crossings, shorts self-crossings or body to shorts crossings were detected. The same body triangle pair (45217, 45374) overlaps in the same 86 frames in both runs. The body versus weight overlap counts differ by one triangle pair on frames 2, 57, 59, 82 and 137 (zero based). Measured local grip drift was below 0.001 mm. Counts include existing grip penetration. Review this separately.

Inspect knees, hip folds and shorts visually. Some lower mesh edges shrank to 28% or stretched to 185% of standing length. Recheck the final rig, blinking, all contact pairs and the approved bench before app export. No runtime or device approval.
