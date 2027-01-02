# Standing dumbbell curl • wrist revision

The original curl at commit 254c34ea06fa11e137d75156d32fbb7c0a06feaa failed visual review at the wrist. Keep it as a comparison only. The revision is an unapproved offline trial.

The earlier checker allowed a bent wrist when the dumbbell stayed level and the grip did not slide. The old rig showed up to about 65 degrees between the elbow-to-wrist and wrist-to-load directions. This measures two rig vectors, not a clinical wrist angle. The revision calibrates the grip in the starting frame and rolls the forearm, hand and weight together. The handles may tilt. Both arms curl together and the palms turn upwards. The recipe also changes the bend range, starting orientation and roll timing. This is a movement revision, not an isolated skin edit.

## Reproduce privately

Use the V12-based HGPT Offline Runner 01 Raise Trial05 motion directory with scene.json, world0, grip/frame0 and idx0 through idx8. The vertex regions and node numbers are specific to that revision. Run from engine/ with NumPy, SciPy and Blender. Choose a new output directory and keep its log with that build.

```sh
python tools/build_curl.py /private/motion recipes/dumbbell_curl.json /private/curl
blender -b -t 2 --python-exit-code 1 -P tools/check_seated_press.py -- /private/curl $(seq 0 40) > /private/curl/contacts.log
python tools/verify_curl.py /private/motion /private/curl /private/curl/contacts.log
```

The shared checker supports nine meshes without a bench. It checks body and shorts self-crossings, body against shorts and body against weights. The verifier compares the return and second rep byte for byte with the 41 checked poses. It checks 547 seam points, wrist alignment, grip drift, elbow centres and forearm lengths. The alignment tolerance is for this straight-line rig target only. Use press_review_camera.json, original textures and index buffers to review at 20 fps.

## Review findings

Peak grip drift within 80 mm of the load origins was below 0.001 mm. No crossings were detected in the listed checks. The older build fails the new wrist test on frame zero. The trial freezes the torso and face. Review the wrist outline, handle tilt, elbow folds and biceps visually. Check the final rig and blinking again before approval. App playback and device testing are pending.
