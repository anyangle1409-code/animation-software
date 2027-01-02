# Twelve draft exercises • review 01

The private review uses 20 fps, a fixed front-left 45 degree camera and eight seconds per exercise. The lateral raise uses wider framing. Select clips by number. Nothing is approved for release.

## Lower body

Use the private hammer curl cache described in HAMMER_CURL.md. Run from engine/ with fresh destination subfolders.

```sh
python tools/build_lower_trial.py /private/hammer /private/lower 01,02,03,04
```

01 bodyweight squat, 02 dumbbell squat, 03 bodyweight hip hinge and 04 dumbbell calf raise use evaluated geometry. The two bodyweight caches omit both dumbbells. Play frames 0 through 40 then 39 through 1, twice. The squat and hinge solve for the knee position from the two segment lengths, ankle position, prescribed hip offset and lateral knee path. The surface bend approximates the skin and shorts. The calf raise uses an approximate forefoot pivot. These are geometry previews without full skeletal exports, force simulation or balance validation. Review knee and hip folds, hand position and toe contact. The standing arms come from the hammer cache, so the hands remain closed.

## Upper body

05 uses Raise Trial05. 06 and 07 alternate the corrected standing curl and hammer curl, holding the other arm and its dumbbell at frame zero. 08 uses recipes/reverse_curl.json with build_curl.py. The standard curl alignment check alone cannot verify pronation.

09 delays seated curl rotation until progress 0.55, smoothing to full roll by 0.96. 10 uses the hammer curl. The seated transfer must preserve arm vertices identified at the arms-down pose, including the grip, by translating them with the trunk. Classifying by the current horizontal position can distort the hand as it turns. 11 and 12 use the neutral and semi-neutral press drafts with the proxy bench. Existing hand and handle intersections remain in the press sources. Seated, alternating and camera edits in this review were offline trials. They are not included in the lower-body builder.

Spot checks do not establish full collision clearance. Recheck every accepted movement with the final face, hands, rig and approved equipment.
