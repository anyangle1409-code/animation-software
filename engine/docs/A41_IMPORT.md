# Importing the earlier shoulder investigation ("a41")

**Status: the interface is ready and tested with made-up example files. None of the real files has been supplied**, so nothing in the
engine uses, imitates or claims to reproduce them.

## Files needed

| File | What it is | What the engine does with it | It must state |
|---|---|---|---|
| `girdle_rules_v1.py` | the girdle rules as they were computed | source of constants for the mapping; parsed as text, **never run** | the unit and the reference posture of every rule |
| `girdle_rule_table_v1.json` | girdle angles over arm elevation | guide for the motion **or** yardstick for judging it, never both | the elevations (zero, plane); one list per angle with unit, sign, angle type and convention; the origin of each rule |
| `male_model_offsets_v1.py` | joint centres and landmarks relative to the rig's bones | second opinion on the engine's calibration; parsed as text, **never run** | the model file (SHA-256), the bone and axes of each offset, the unit |
| `a41_landmarks.json` | definition of every landmark | translation of names; differing definitions are shown, not averaged | name, anatomical side, definition, and position in bone or armature space (metres) |
| `a41_calibration.json` | calibration of the model the results belong to | decides whether results can be compared at all | `model_file`, `model_sha256`, `height_m`, `right_suffix`, `rest_pose` |
| `a41_movement.csv` | earlier movement measurements | compared with the engine **on the same model file only** | columns `model_sha256, motion, frame, fps, side, quantity, value, unit, angle_type, convention` |
| `a41_deformation.csv` | earlier deformation measurements | compared with the engine **on the same model file only** | columns `model_sha256, motion, frame, side, region, quantity, value, unit, definition` |

The first three names are the ones used in the earlier reports. The other four are names chosen here for the landmark definitions, the
model-specific calibration and the historical measurements; the content matters, the name can be changed on arrival.

`python3 tools/import_a41.py --list` prints the same list. `python3 tools/import_a41.py FOLDER` says what a folder contains and what is missing.

## How the rule table is read

The table's layout is unknown, so it is read through a small *mapping* that somebody who has the files fills in
(`python3 tools/import_a41.py FOLDER --template mapping.json`). For every angle the mapping states

* where its list is (`"path"`, for example `"scapula.upward_rotation"`, or `"girdle_rules_v1.py:NAME"` for a constant in the Python file),
* `unit` (`deg` or `rad`) and `sign` (1 or −1, engine directions: retraction, elevation and backward roll of the collarbone positive;
  upward rotation, backward tip and *inward* turn of the shoulder blade positive),
* `angle_type`: `absolute`, `change_from_rest`, `change_from_rack` or `rate`,
* `convention`: ISB, or a description of the axes and their order,
* `rest_value_deg` for absolute angles (the value with the arm hanging),
* `sd_deg` (optional): one deviation, or one per elevation,
* `source`, and `derived_from`: the ids of the studies in `data/evidence_v1.json` it was taken from.

Nothing is assumed. The import stops with a plain message when a unit, type, convention or source is missing, when elevations are not
increasing, when lists have different lengths, when an angle is above 180° (wrong unit), and when an angle is a rate or a change from the
rack: neither can be turned into a change from rest without more data.

## Guide or yardstick

* `"role": "generator"`: writes `girdle_prior_a41.json`; generate a motion with `tools/generate_motion.py … --prior girdle_prior_a41.json`.
  Contact with the ribs, the AC joint limits and smoothness still apply; backward tip and inward turn of the blade are never looked up.
  Beyond the ends of the table the engine's own curve continues from the last value. **A rule derived from a study that judges the motion is
  refused.** If the origin is not stated, that is recorded in the motion and the reference check may no longer count as independent.
* `"role": "validator"`: writes `a41_rules.json`; `--motion` and `--profile` compare a motion with it. Only elevations covered by the table
  are compared. A row passes or fails only if the table states a deviation; otherwise the difference is information.

Imported data keep the status `IMPORTED_UNVERIFIED`. Offsets and measurements taken on another version of the model are kept as information
and marked "not comparable".
