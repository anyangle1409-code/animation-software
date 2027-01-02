# Home Gym PT | Movement Lab 01

Private draft. Use MovementLab.blend at 30 fps, frames 0–1679. Press Space to play, or use the named timeline markers. Each strip lasts four seconds. The GLB contains individual actions with a closing key at four seconds. The video is a three-quarter review with tighter crops on the upper body. The Blender camera stays wide. No exercise or character approval is implied.

| Start | Frame | Action |
|---|---:|---|
| 00:00 | 0 | Breathing proxy using spine rotation |
| 00:04 | 120 | Look both ways |
| 00:08 | 240 | Nod |
| 00:12 | 360 | Torso turn with partial head compensation |
| 00:16 | 480 | Side bend |
| 00:20 | 600 | Elbow flexion |
| 00:24 | 720 | Forearm rotation with elbow flexion |
| 00:28 | 840 | Wrist motion with elbow flexion |
| 00:32 | 960 | Forward reach |
| 00:36 | 1080 | Side raise |
| 00:40 | 1200 | Hip hinge |
| 00:44 | 1320 | Partial squat |
| 00:48 | 1440 | Lateral weight shift |
| 00:52 | 1560 | Alternating diagonal reach with turn and shift |

## Rebuild privately

From engine/ with Python, NumPy, SciPy and Blender 4.3.2 with SciPy available. Use a fresh output folder. Only the first command needs the private input GLB. For a subset append --only hinge squat to that command. Run the hip sweep only for a V12 build containing the hinge or squat.

```sh
python tools/build_movement_lab.py /private/press/source.glb /private/lab
blender -b --python-exit-code 1 -P tools/inspect_movement_lab.py -- /private/lab
blender -b --python-exit-code 1 -P tools/check_lab_hips.py -- /private/lab
```

The solver uses the inverse bind skeleton in metres, positive Y up and positive Z forward. Named controls drive global bind-relative rotations, which are converted back into local tracks. Foot targets are fixed with two-bone inverse kinematics. The pose function accepts combinations such as pose(rig, turn=.3, single=.6, shift=.4). Test new combinations before reuse. The phase curves and movement ranges are design choices for inspection. They have no clinical interpretation.

The export is an authoring asset. The builder replaces exercise tracks on a copy, drops detached equipment nodes and retains source binary data including unused buffers. Do not ship this GLB to the phone. The source hash gates the V12-specific hip and waistband weighting patch. The original file must remain unchanged.

## Checks and handoff

* checks.json records reloaded action samples including the closing key, joint error, length drift, loop position, foot and toe drift, and maximum step. Failure threshold for position errors is 0.01 mm. The root-to-pelvis translation is intentional. Step size is diagnostic.
* garment.json records neutral and three samples per action in Blender using the complete body and shorts. Inspect any nonzero pairs before approval. This script expects the V12 object names.
* hip_sweep.json records every keyed sample for the hinge and squat in the V12 hip region of body primitive 0 and shorts primitive 0. The region uses rest vertices 0.65–1.17 m high and within 0.25 m of the centre plane. This excludes the upper body, other clothing and self-intersections.
* First rerun on a separate copy of the final male character. Check the joint hierarchy, helpers, axes, materials, lid controls, garment weights and deformation targets. Bind the actual blink controls explicitly. Generic shape names have no assumed meaning. Recalibrate the garment patch and collision regions whenever geometry changes. Repeat separately for the female model.
* Review shoulder and elbow skin, wrist axes, knee shape, crease compression and planted soles from multiple views. The current motion uses a simplified shoulder rhythm and an open hand. The press-specific corrective shapes are not driven. Add overhead reach, finger closure, equipment contacts, ankle travel and stepping before resuming the exercise batch. This is a kinematic test with no force or dynamic balance simulation.

Keep all character assets and rendered results private. The app and approved demonstrations remain unchanged.
