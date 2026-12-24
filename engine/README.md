# Home Gym PT exercise engine

**Version 0.3, DRAFT. Kept apart from the Home Gym PT app and from every approved model.** Nothing it makes is approved. Only the owner can approve, in `APPROVALS.md`.

The engine turns a written exercise and a rigged character into a finished exercise: movement, flesh, skin, hands, clothes, dumbbells, a file for the phone, and a full report on what is right and wrong with it.
It is our own code: Python with numpy, and a viewer in plain JavaScript in one HTML file. No React, no npm packages, no cloud.

## What it can do today

One exercise, the standing dumbbell shoulder press, on two characters: Male 07c and the female test model r78.

Checks in order / with a warning / that fail, always on all 160 frames and half-way between them:

<!-- table: totals -->
| | Man v0.2 | Man v0.3 | Woman v0.2 as delivered | Woman, v0.2 movement on the right body | Woman v0.3 |
|---|---|---|---|---|---|
| skeleton and movement | 37 / 14 / 35 | 79 / 7 / 0 | 50 / 8 / 26 | 50 / 8 / 26 | 80 / 4 / 0 |
| muscle lines | – | 6 / 0 / 0 | – | – | 6 / 0 / 0 |
| skin | 37 / 33 / 39 | 48 / 61 / 0 | 31 / 20 / 58 | 44 / 20 / 45 | 75 / 33 / 1 |
| armpits | 24 / 12 / 6 | 28 / 12 / 2 | 21 / 3 / 18 | 29 / 3 / 12 | 39 / 3 / 2 |
| clothes | – | – | 12 / 4 / 4 | 12 / 4 / 4 | 15 / 5 / 0 |
| hands and dumbbells | 8 / 0 / 9 | 16 / 1 / 0 | 9 / 0 / 8 | 9 / 0 / 8 | 16 / 1 / 0 |
| **all checks: in order / warning / fails** | **106 / 59 / 89** | **177 / 81 / 2** | **123 / 35 / 114** | **144 / 35 / 95** | **231 / 46 / 3** |
| number of checks | 254 | 260 | 272 | 274 | 280 |
| looked at | everything | everything | everything | everything | everything |
<!-- end of table -->

What still fails, what became worse and what is not modelled is written down in `docs/COMPARISON_V02_V03.md` and `docs/LIMITATIONS.md`. Read these first.

## Where to look

| Question | Document |
|---|---|
| How is it built, and how do I add an exercise, a character or a dumbbell? | `docs/ARCHITECTURE.md` |
| What changed since v0.2? | `docs/COMPARISON_V02_V03.md` |
| What does not work yet? What comes next? | `docs/LIMITATIONS.md` |
| What was asked for v0.3, and what became of each point? | `docs/REQUEST_V03.md` |
| Where are joints and landmarks, and which bone belongs to whom? | `docs/LANDMARKS_AND_ADAPTERS.md` |
| How does the shoulder blade glide on the ribs? | `docs/SCAPULAR_CONTACT.md` |
| Elbow, forearm, wrist, hand and the path of the dumbbell | `docs/ELBOW_AND_PRESS.md` |
| Muscles, flesh, skin and armpit | `docs/MUSCLES_AND_SKIN.md` |
| Where does stretched skin come from, layer by layer? | `docs/LAYERS_AND_STRETCH.md` |
| What does the smoothing in the female source do? | `docs/SMOOTHING_STUDY.md` |
| Why did the man look faceted? | `docs/SHADING.md` |
| Which studies are used, and for what? | `docs/EVIDENCE.md` |
| How can the earlier shoulder investigation ("a41") be brought in? | `docs/A41_IMPORT.md` |
| Windows, iPhone, Blender: what runs where? | `docs/PORTABILITY.md` |
| How did v0.2 describe itself? | `docs/README_V02.md` |

## The viewer

Open `viewer/hgpt_viewer.html` in a browser on a computer (a double click is enough; no connection is needed), then choose a `.glb` file and, if you have it, its inspection file.
It shows the exercise from the front three-quarter view first and fits the camera to the whole movement. Areas, layers, colourings, comparison of two versions and a panel with every check in plain words are one tap away.
Choosing a finding jumps to its worst frame and marks the place.

On an iPhone the Files app **cannot** run it: it shows the page but not its scripts. The way for the phone is described in `docs/PORTABILITY.md`. No real iPhone has been used for a test so far.

## Running it

```sh
cd engine
python3 tools/run_tests.py                                                       # all tests, on invented characters; no private file is needed

# a new character (reads the .blend, never writes to it)
python3 tools/extract_model_blender.py -- MODEL.blend PACKAGE_DIR --name NAME     # needs Blender's Python module
python3 tools/build_adapter.py PACKAGE_DIR ADAPTER_NAME OUT_DIR                   # landmarks, rib cage, joint offsets

# an exercise
python3 tools/generate_motion.py PACKAGE PROFILE ADAPTER EXERCISE.json OUT_DIR   # movement, dumbbell path, grip
python3 tools/solve_tissue.py PACKAGE PROFILE ADAPTER MOTION SIDE OUT.npz        # flesh and skin; the slowest step
python3 tools/build_runtime.py CASE.json OUT.npz --only BODY                     # the form a phone plays
python3 tools/fit_garments.py CASE.json GARMENTS.npz                             # clothes, fitted to the skin that is played
python3 tools/build_runtime.py CASE.json OUT.npz --only OTHERS                   # clothes, hair and shoes added
python3 tools/verify.py CASE.json REPORT_DIR                                     # every check on every frame
python3 tools/export_glb.py CASE.json OUT.glb                                    # the file
python3 tools/check_export.py CASE.json OUT.glb REPORT_DIR --viewer --blender MODEL.blend   # file, viewer, Blender
python3 tools/export_inspection.py CASE.json OUT.json --reports REPORT_DIR       # what the viewer needs to look inside

# looking for causes and comparing versions
python3 tools/diagnose_layers.py CASE.json REPORT_DIR                            # which layer spoils the skin first
python3 tools/render_review.py SHEET.png CASE.json [CASE2.json] --frames 0,20,45
python3 tools/compare_versions.py --report "Old=DIR" --report "New=DIR" --fill docs/COMPARISON_V02_V03.md
python3 tools/report_page.py PAGE.html REPORT_DIR/report.json                      # a report as a plain page that needs no scripts
node viewer/movie.cjs viewer/hgpt_viewer.html PLAN.json OUT.mp4                  # film of one or two versions; needs Node, Playwright and ffmpeg
```

Each tool explains itself at the top of its file. A *case* is a small private file that names one model, one version and one motion; `hgpt_engine/case.py` describes it.
`verify.py --fast` looks at samples only and says so in every line; it is for work in between, never for a verdict.

**Needs:** Python 3 (developed and tested with 3.13) and numpy. scipy (BSD licence) only for solving flesh, skin and fabric; without it everything else works, only slower. Pillow only for pictures. Blender's Python module only for reading `.blend` files and as an independent witness.

## What is in the repository and what is not

This repository is public. It holds code, limits, sources and results without coordinates.
Character files, measurements of characters, movements, `.glb` files, pictures and full reports are private and stay out of it.

## Rules that never change

- Approved models and all earlier checkpoints are opened for reading only. A new result gets a new name.
- A limit is never moved to make something pass. Limits that rest on our own judgement are marked provisional.
- A report says exactly what was looked at. "Complete" means every frame, every half-frame, every point.
- What makes the movement never judges it.
- `DRAFT` stays until the owner decides.
