# Importing the movement rules of the male development session ("a41", "a42" and later sets)

**Status: the interface is ready and tested with made-up example files. None of the real files has been supplied**, neither a41 nor a42, so nothing in the
engine uses, imitates or claims to reproduce them.

Every set is a folder of its own. The name of the set goes through everything that is written (`a42_rules.json`, `girdle_prior_a42.json`,
`a42_comparison.json`, the id of the guide in a motion file), so that results of two sets can never be mixed up.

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

### Other file names, and sets that follow each other

If the files of a set are called differently, a small list in the folder says which file plays which part. `python3 tools/import_a41.py FOLDER --names a42`
writes that list (`hgpt_import.json`) ready to be corrected by hand:

| Entry | Meaning |
|---|---|
| `format` | `hgpt.rule_set/1` |
| `name` | name of the set, e.g. `a42` |
| `follows` | the set it replaces or extends, e.g. `a41`; empty if none |
| `files` | for every part of the table above the name of the file in this folder |

A part whose file is not in the folder is listed as missing; nothing takes its place. An unknown part in the list stops the import. When two sets have been read,
`python3 tools/import_a41.py --compare a41_rules.json a42_rules.json` lists for every angle the largest difference and the elevation where it occurs, the mean
difference, angles that only one set has, and whether convention, source, the way the values were given or the studies behind them changed. Two sets that count
the elevation of the arm differently are refused. Nothing is averaged and the newer set never wins by itself: which one guides a motion is chosen with
`--prior`, and that choice is written into the motion. Whether two sets belong to the same model file is not compared here; it is stated in the calibration
file of each set.

`python3 tools/import_a41.py --list` prints the list of files. `python3 tools/import_a41.py FOLDER` says what a folder contains and what is missing.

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

* `"role": "generator"`: writes `girdle_prior_<set>.json`; generate a motion with `tools/generate_motion.py … --prior girdle_prior_a42.json`.
  Contact with the ribs, the AC joint limits and smoothness still apply; backward tip and inward turn of the blade are never looked up.
  Beyond the ends of the table the engine's own curve continues from the last value. **A rule derived from a study that judges the motion is
  refused.** If the origin is not stated, that is recorded in the motion and the reference check may no longer count as independent.
* `"role": "validator"`: writes `<set>_rules.json`; `--motion` and `--profile` compare a motion with it. Only elevations covered by the table
  are compared. A row passes or fails only if the table states a deviation; otherwise the difference is information.

Imported data keep the status `IMPORTED_UNVERIFIED`. Offsets and measurements taken on another version of the model are kept as information
and marked "not comparable".
