# Hammer curl transfer trial

The corrected wrist motion in CURL_TRIAL.md is the comparison baseline. The first hammer run changed only roll_degrees from [0,90] to [0,0]. No generator edits or manual pose fixes were required. This result covers the V12-based Trial05 motion cache only.

Follow CURL_TRIAL.md to build the corrected standard curl in /private/curl. From engine/ run

```sh
python tools/build_curl.py /private/motion recipes/hammer_curl.json /private/hammer
blender -b -t 2 --python-exit-code 1 -P tools/check_seated_press.py -- /private/hammer $(seq 0 40) > /private/hammer/contacts.log
python tools/verify_curl.py /private/motion /private/hammer /private/hammer/contacts.log
python tools/check_hammer_transfer.py /private/curl /private/hammer
```

Use the same fixed 45 degree camera for both films. The transfer check compares shoulder, elbow, wrist and weight centres at every frame. It requires the handle direction to stay fixed relative to the hammer forearm and to diverge from the standard grip at peak flexion. Using the standard curl twice must fail.

The 160-frame trial matched the baseline paths to numerical precision. Grip drift was below 0.001 mm. No crossings were detected in the shared curl checks. Keep this draft out of the app pending visual review and revalidation on the final model.
