# Standing dumbbell curl trial

Both arms lift together. The palms start facing inward and turn upwards. This offline draft uses the V12-based grip from the private HGPT Offline Runner 01 Raise Trial05 motion stage. It requires the motion directory with scene.json, world0, grip/frame0 and idx0 through idx8. Preserve those files privately. The vertex regions and node numbers are specific to that revision.

Run from engine/ with NumPy, SciPy and Blender. Choose a new output directory. Keep the contact log with that build.

```sh
python tools/build_curl.py /private/motion recipes/dumbbell_curl.json /private/curl
blender -b -t 2 --python-exit-code 1 -P tools/check_seated_press.py -- /private/curl $(seq 0 40) > /private/curl/contacts.log
python tools/verify_curl.py /private/motion /private/curl /private/curl/contacts.log
```

The shared checker supports nine meshes without a bench. It checks body and shorts self-crossings, body against shorts and body against both weights. The verifier compares all returned poses and the second rep byte for byte with the 41 checked poses. Use the press_review_camera.json 45 degree preset, original textures and index buffers to review at 20 fps.

## Review findings

The first build retained fixed elbow centres and forearm lengths, with level handles. Grip drift within 80 mm of the load origins peaked at 0.000063 mm. No crossings were detected in the listed checks. These tests cannot establish realistic wrist effort or soft tissue deformation. The recipe gives rotations relative to the starting pose, not anatomical joint angles.

The trial freezes the torso and face. Review the inner elbow fold, wrist angle, biceps and shoulder stability against independent curl references. Recalibrate the mesh selection and hand controls on the final rig and check blinking. The output is a private offline frame cache. App playback and physical device testing remain open. Reserve hammer curls for a separate transfer test.
