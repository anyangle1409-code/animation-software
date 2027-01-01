# What runs where: Windows, iPhone, Blender

Status: development notes for v0.3. Nothing here is an approval, and **no iPhone has been used for testing**. What was tested is stated; everything else is a plan.

## 1. The parts and what they need

The table is written by `tools/dependency_map.py` from the source code itself and checked by `tests/test_portability.py`. "At import" is what a computer needs to load the part at all;
"when used" is needed by single functions only.

<!-- table: tools/dependency_map.py -->
| Part | What it does | Needs at import | Needs when used | Modules | Tools |
|---|---|---|---|---|---|
| Exercise generation | exercise file to joint targets, timing, equipment path | numpy | scipy | press, moves, clearance, body, upper_back, support, two_hands, exercise, equipment, a41, balance | generate_motion, import_a41 |
| Anatomical solving | skeleton, landmarks, rib cage, shoulder girdle, arm | numpy | – | skeleton, rotations, isb, adapt, adapter, thorax, girdle, arm, legs, biomech, contact, ik, muscle_layer, ownership | build_adapter, add_leg_landmarks, carry_calibration |
| Deformation solving | flesh, skin, fabric, hand flesh; authoring only | numpy | PIL, scipy | hidden_fold, lattice, tissue, timeline, skin_rules, skin_layer, hand_tissue, finger_chain, thumb_base, grip, garment, dressing, repair, layers, runtime, compact, wrist_weights, finger_webs, seams, eyelids, life, neck, rounding | adapt_copy, tidy_model, soften_model, soften_picture, dress_copy, solve_tissue, fit_garments, build_runtime, compact_movement, repair_model, even_seams, hand_over, close_loop, make_exercise, round_part, add_life |
| Deformation evaluation | posing the model's own rig, measuring surfaces, finding causes | numpy | scipy | deform, joints, carrier, stage, case, meshops, regions, diagnosis, axilla, correctives, smoothing, solids, moments, replay, causes | diagnose_layers, audit_correctives, attribute_girdle |
| Verification | checks, coverage, independent references | numpy | scipy | coverage, checks, parallel, skeleton_checks, reference, mesh_checks, cloth_checks, equipment_checks, export_checks, muscle_checks, shape_checks, transfer_checks, smooth_checks, face_checks, life_checks, standing_checks, hand_checks, body_checks, uncertainty, check_register, model_check | verify, check_model, check_export, run_tests, compare_versions, report_page, evidence_table |
| Export | glTF file, inspection file, viewer page | numpy | PIL, scipy | gltf, export, mobile, thin, shared, inspection, joint_graphs | picture_sheet, mend_picture, clean_border, export_glb, export_standing, phone_copy, share_model, export_inspection, build_viewer, build_app_player, app_entry |
| Runtime playback | what a phone or the app has to do | numpy | – | player | – |
| Pictures for reviews | software renderer and sheets | PIL, numpy | bpy, scipy | raster | render_review, heat_sheet, compare_shading |
| References made elsewhere | animations made by hand, recorded and compared with the engine's own; never the source of a movement | numpy | scipy | reference_clip, reference_compare | import_reference, compare_reference, rule_table |
| Blender only | reading .blend files, the independent Blender witness, studies of Blender modifiers | bpy, numpy | PIL, scipy | – | extract_model_blender, record_animation_blender, extract_profile_blender, extract_assets_blender, blender_reference, bake_blender, bake_motion_blender, study_smoothing |
| Kept from v0.2 | unchanged, so that v0.2 can be run again | numpy | – | muscles, verify | run_exercise |
<!-- end of table -->

- **numpy** is the only thing the engine needs to load, to generate an exercise and to verify the skeleton. A test runs the whole press with every other package blocked.
- **scipy** (BSD licence) is an *offline authoring* helper for sparse equation systems: flesh, skin, fabric, the flesh of the hand, the repair of a source defect and two of the diagnosis experiments.
  Everything else works without it. This was checked, not assumed: with scipy hidden no test fails (`tools/run_tests.py --without-scipy`), and the 120 checks of hands, dumbbells and armpits of both models give exactly the same numbers on every frame.
  It is never needed to play or to inspect a finished exercise. Searching for nearest points uses it when it is there and an exact search of our own when it is not.
- **Blender** is needed for three things only: reading a `.blend` file once, producing an independent second opinion on the finished movement, and studying Blender's own modifiers.
  No module of `hgpt_engine` imports it.
- **Pillow** writes review pictures. Nothing else uses it.

## 2. The interfaces between the parts

Every step reads and writes files with a format name, so any step can be replaced by another program without touching its neighbours.

| Interface | Written by | Read by | Content |
|---|---|---|---|
| model package (`hgpt.model_package/1`, folder of arrays) | `extract_model_blender` | everything | bones, rest transforms, meshes, all bone weights, shape keys, drivers, constraints, polygons and shading flags |
| model adapter (`hgpt.model_adapter/1`, JSON) | people | adapter, ownership, regions | names, sides, who owns which bone, landmark rules, known limits of the model |
| calibration (`hgpt.model_calibration/1`) and profile (JSON) | `build_adapter` | solvers and checks | measured landmarks, rib cage, joint offsets |
| exercise (`hgpt.exercise/2`, JSON) | people | `press` | key poses, timing, tempo, equipment |
| motion (`hgpt.motion/1`, JSON) | `generate_motion` | everything after it | joint turns, equipment path, solver record per frame |
| solved surfaces (arrays) | `solve_tissue`, `fit_garments`, hand skin | `build_runtime`, checks | positions per distinct pose |
| played form (arrays) | `build_runtime` | checks, exporter | four bones per vertex, few shapes, one curve each |
| `.glb` (glTF 2.0) | `export_glb` | viewer, any engine | what is shown; no driver, no modifier, no constraint |
| inspection file (`hgpt.inspection/1`, JSON) | `export_inspection` | viewer | landmarks, ribs, muscles, contacts, check results |
| reports (`hgpt.checks/2`, `hgpt.layers/1`, `hgpt.export/1`; JSON) | `verify`, `check_export`, `diagnose_layers` | people, viewer | checks with coverage |

Only the first interface needs Blender. A model that arrives as a glTF file could be read by a small first-party reader instead; the package has no field that only Blender could fill
(drivers and constraints are described by their rule, not by Blender code).

## 3. Windows

Everything except the reading of `.blend` files is plain Python with numpy (and scipy for authoring), with no compiled code of our own, no network and no server.
It was developed and run on Linux. **It has not been run on Windows yet.** What could differ there was looked for:

- Parallel work uses separate processes that share the loaded model (the `fork` start method), which Windows does not have. `parallel.py` notices that and does the pieces one after the other instead.
  A test runs the same work both ways and compares the results: they are equal. On Windows the heavy steps therefore take longer, but they do not fail.
- All paths go through `pathlib`; no shell commands are used except starting Node for the browser tests, which are development only.
- The viewer is one HTML file. Double-clicking it opens it in Edge or Chrome, and it then works without a connection. Tested in Chromium from `file://`, with a check that it asks no network for anything.

## 4. iPhone

### What was found out about the device

| Question | Finding | Kind of source |
|---|---|---|
| Can the Files app open the viewer page? | Its preview shows a page but **does not run its scripts**, so the viewer stays empty there. The sentence in the v0.2 README that suggested this way was wrong. | users' reports and a test by a hosting company [1, 2]; Apple does not document it |
| Can Safari open a local `.html` file? | Reported as no longer possible on current systems. | one report [1] |
| Does a page from a web address run its scripts and open local files? | Yes; the normal file picker gives a page the files a person chooses. | users' report [3]; standard web feature |
| Is WebGL 2 there? | On all recent devices since Safari 15; reported as not working on A8 devices (iPad mini 4, iPad Air 2). | Khronos wiki [4], WebKit bug list |
| How much memory may a page use? | No fixed number. The system ends a page depending on pressure; reports speak of 384 MB for all canvases together on iOS 15 and of pages ended from about 1.25 GB on. | blog [5], WebKit bug list |
| Could the Python engine itself run there? | Python with numpy and scipy exists as WebAssembly and has been shown on iPhones with a heap of about 300 MB. It would be a new external dependency and needs the owner's decision. | one developer's report [6] |

[1] https://discussions-jp-prz.apple.com/thread/256102223
[2] https://hostsmith.net/blog/open-html-file-on-iphone/
[3] https://discussions.apple.com/thread/251419258
[4] https://wikis.khronos.org/webgl/Implementations/SafariiOS
[5] https://www.pqina.nl/blog/total-canvas-memory-use-exceeds-the-maximum-limit/
[6] https://blog.thecoatlessprofessor.com/posts/python-in-your-pocket-with-pyodios/

### What that means

1. **The viewer belongs inside the Home Gym PT app**, as one more page of it. It is a single file without dependencies, so the app can store it together with its other files and show it without a connection.
   Nothing was changed in the app; that step needs the owner's approval.
2. **Playback is light enough to be plausible.** See the measurements below. They were made in a desktop browser with the processor slowed down. That says how much work a frame is; it is not a test on an iPhone.
3. **Inspection** (layers, colourings, checks, comparison) is computed by the page itself and needs nothing else.
4. **Adjusting a movement on the phone does not exist yet.** It is possible in principle for the light parts. Exercise generation and the skeletal checks are small-matrix arithmetic without scipy, about 1,900 lines, and could be translated to JavaScript.
   The flesh, skin and fabric solvers take minutes on a desktop processor and should stay there.

<!-- load: viewer/measure_load.cjs -->

### How heavy the final files are

Measured with `node viewer/measure_load.cjs`, four runs each on an otherwise idle computer (4 cores, 2.1 GHz, no graphics card, phone-sized window). A range is the lowest and highest of the four runs.

| File | Processor | Opening | One pose, typical | One pose, slowest | Memory of the page |
|---|---|---|---|---|---|
| Man v0.3: 9.5 MB, 91,367 points, 181,902 triangles | full speed | 0.8–1.1 s | 7–10 ms | 13 ms | 31 MB |
| | slowed 4 times | 4.0–6.5 s | 38–62 ms | 70 ms | 31 MB |
| | slowed 6 times | 6.4–7.2 s | 55–65 ms | 84 ms | 31 MB |
| Woman v0.3: 19.5 MB, 139,321 points, 221,587 triangles | full speed | 1.3–2.0 s | 11–15 ms | 37 ms | 52 MB |
| | slowed 4 times | 7.2–7.8 s | 68–73 ms | 126 ms | 52 MB |
| | slowed 6 times | 8.4–12.1 s | 91–139 ms | 206 ms | 52 MB |

- "One pose" is the work for one moment of the movement: bones, shapes and skin directions of every point. Drawing it comes on top and was not timed, because this computer has no graphics card.
- The movement has 20 frames a second, so a pose should take less than 50 ms. With the processor slowed 4 times the man's file is right at that limit. **The woman's is beyond it**: about 14 poses a second, which would look jerky.
- Her body is the largest part (50,513 points with 14 shapes); the two dumbbells add 34,690 points and the shoes 28,290. If a real phone turns out to be that slow, the file needs fewer points or the posing has to move to the graphics chip. Neither has been done.
- None of this is a test on an iPhone. That still has to be made on a real one.

<!-- end of load -->

## 5. Next steps, in order

1. Open the viewer on a real iPhone from a web address and from inside a copy of the app; measure frame time and memory with Safari's own tools.
2. Run the full test suite on Windows. If the waiting time is a problem there, let `parallel.py` start its own processes (`spawn`) and hand the model over once per process.
3. Reader for models that arrive as glTF, so that a new model needs no Blender at all.
4. Decide on translating the generator to JavaScript or allowing Python as WebAssembly.
