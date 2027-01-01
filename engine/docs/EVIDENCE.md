# Where the movement comes from, and what judges it

Data: `data/evidence_v1.json` to `data/evidence_v4.json` (all sources; every later file adds records: v2 and v3 those of version 0.4, v4 those of the blink), `data/girdle_prior_v2.json` (the guide for the shoulder),
`data/upper_back_v1.json` (the guide for the upper back). Code: `hgpt_engine/girdle.py` and `hgpt_engine/upper_back.py` (use the guides), `hgpt_engine/reference.py` and `hgpt_engine/body_checks.py` (the judges).
Which rule rests on which source: `docs/RULES.md`. Tests: `tests/test_shoulder.py`, `tests/test_upper_back.py`, `tests/test_conventions.py`, `tests/test_rules.py`.

## 1. Read this first

**No full paper was read.** The sites that hold them (publishers, PubMed Central) cannot be reached from the development machine. Every number below comes from a search result showing the abstract or a review.
All records are therefore marked *unverified against the full text*, and every check that uses them is marked provisional. Nothing here is a claim of clinical or scientific accuracy.

**No measurement of a loaded standing dumbbell press was found.** The nearest study of a press (Ichihashi 2014) gave directions in the excerpt, but no angles. The nearest free movement is overhead reaching (Braman 2009).

## 2. Guide and judge are different studies

A movement that is made from a table will always agree with that table. v0.2 did exactly that: it generated from remembered values and then checked against the same values.

Since v0.3 every source has one role, and a test makes sure that no source has two:

| Role | Sources | Used by |
|---|---|---|
| Guide | Braman 2009 (rhythm), Ludewig and Reynolds 2009 (collarbone); since v0.4 Inman 1944 (soft start of the shoulder blade), Edmondston 2012 and Crosbie 2008 (upper back), Kono 2018 (turn of the shin) | the solver |
| Judge | McClure 2001, Sahara 2007, inclinometer study 2012, Van Roy 2005, Paraskevas 2004; Ichihashi 2014 for directions; since v0.4 McKean and Burkett 2015 (upper back in a press), Shimawaki 2019 (closed hand) | the checks |
| Size | rib cage from CT, shoulder-blade measurements, standing posture | calibration |

When the judge disagreed with the movement, the guide was **not** adjusted to please it. Such disagreements are in the reports as warnings.

## 3. Four kinds of numbers that must not be mixed

| Kind | Example | How v0.3 uses it |
|---|---|---|
| Absolute angle | "the arm is at 164°" | only within one convention (ISB), never across studies |
| Change from standing | "the blade turns 50° between hanging and fully raised" | the form in which guide and judge are used |
| Change from the start position of the press | "44° from rack to lockout" | not used: no source states it for this press |
| Ratio | "2.3° of arm for 1° of blade" | overall rhythm only |

Angles also depend on the axes a study chose. All angles here are turned into the recommendation of the International Society of Biomechanics before they are compared.
Published values are for the fully raised arm; at a lower arm the expected range is scaled in proportion. That scaling is our assumption and is one reason why the checks are provisional.

## 4. What became of the values of v0.2

They were remembered values without a source. They are kept in `data/girdle_rules_v1.json` as the experimental baseline, and v0.2 can still be run with them.

| v0.2 value | Finding | v0.3 |
|---|---|---|
| Arm raised to 160° at the top | the trunk axis leaned back, so the arms were really 10° (male) and 20° (female) behind the vertical | the forearm and the dumbbell decide the pose; the raised arm follows (about 164° on the male) |
| Upper arm 114° against the blade | no source found for a press; depends on the axes used | not prescribed; follows from the rhythm |
| Blade turns 44° from rack to lockout | no source found that states it from the rack | not prescribed; the change from standing is guided by Braman 2009 and judged by McClure 2001 |
| Elbow 10° at the top | no source found | kept as a choice of exercise technique (elbows not locked), and labelled as one |

Every one of these remains **unverified**.

## 5. How the movement compares with the judges

Played files, all frames, both repetitions. "Expected" is the range at that height of the arm.

| | Male v0.2 | Male v0.3 | Female v0.2 (correct body) | Female v0.3 |
|---|---|---|---|---|
| Comparisons outside the range | 10 warnings, 4 failures | 5 warnings, 0 failures | 2 warnings, 4 failures | 2 warnings, 0 failures |
| Rhythm (arm : blade; expected 1.36 – 2.81) | 2.5 / 2.4 | 2.5 / 2.5 | 2.5 / 2.5 | 2.6 / 2.6 |
| Elbow bends sideways (up to 2°) | 22.4° / 27.9° | 0° / 0° | 7.9° / 7.9° | 0° / 0° |

What v0.3 still misses, always by a small amount:

- male, start position: blade turned upward 13.4° on the left (13.5 – 19.9 expected); collarbone drawn back 5.2° / 5.0° (at least 5.3 / 5.2);
- male, on the way up: blade turned outward −3.2° / −3.4° (at least −0.6 / −0.7);
- female, start position: blade turned upward 13.2° / 13.2° (13.6 – 20.1).

## 6. Not modelled

- Lowering has a slightly different rhythm from raising (2.7 against 2.3 in Braman 2009). Here lowering is the exact reverse of raising.
- The upper back was still up to version 0.3. Since version 0.4 it bends backwards with the raised arms (`hgpt_engine/upper_back.py`): 11° when both arms are fully raised, from
  the radiographs and photographs of 21 men (Edmondston 2012). McKean and Burkett 2015 found 12–15° in a seated press and judge the result. The rib cage of the rigs is one rigid
  piece: 9° of the 11 turn the chest, the rest shows at the base of the neck. Leaning and turning with a single raised arm is not modelled.
- Breathing, swaying and blinking.
- Fatigue, load and differences between people.

## 7. What was not found

- the tables of Ludewig 2009 (J Bone Joint Surg Am 91:378-389), the main bone-pin study of all shoulder joints;
- any measured movement of a loaded standing dumbbell press;
- how far skin stretches in the armpit while an arm is raised;
- the files of the earlier "a41" investigation. `A41_IMPORT.md` says exactly what is needed.

With the full papers the ranges in `evidence_v1.json` can be replaced without touching any code.

## 8. The sources

<!-- sources: tools/evidence_table.py -->

### In vivo assessment of scapulohumeral rhythm during unconstrained overhead reaching in asymptomatic subjects

`braman_2009_rhythm` · **GUIDE: shapes the movement, may not judge it**

| | |
|---|---|
| Authors | Braman JP, Engel SC, LaPrade RF, Ludewig PM |
| Year | 2009 |
| Where | J Shoulder Elbow Surg 18(6):960-967; PMC2841046 |
| How it was measured | transcortical bone pins, electromagnetic tracking |
| Who | asymptomatic adults (count not in the excerpt) |
| Movement | unconstrained overhead reach, raising and lowering |
| Plane of the arm | self-selected |
| Load | none |
| Zero position | arm at the side |
| Angle convention | ISB |
| Kind of number | rate of change (ratio), independent of zero position |
| Values | `GH_per_ST_raising` 2.3; `GH_per_ST_lowering` 2.7; `ST_upward_per_GH_deg_raising` 0.43; `ST_upward_per_GH_deg_lowering` 0.37 |
| Spread | not in the excerpt |
| What it says about a standing dumbbell press | overhead reach, unloaded; the closest free movement to an overhead press found |
| Confidence | medium |

### The association of scapular kinematics and glenohumeral joint pathologies

`ludewig_reynolds_2009_clavicle` · **GUIDE: shapes the movement, may not judge it**

| | |
|---|---|
| Authors | Ludewig PM, Reynolds JF |
| Year | 2009 |
| Where | J Orthop Sports Phys Ther 39(2):90-104; PMC2730194 |
| How it was measured | review of bone-pin and surface studies |
| Who | healthy adults (review) |
| Movement | humerothoracic elevation |
| Plane of the arm | several |
| Load | none |
| Zero position | arm at the side |
| Angle convention | ISB |
| Kind of number | change from rest to full elevation |
| Values | `SC_posterior_rotation` 30; `SC_retraction` 15; `SC_elevation_below` 10 |
| Spread | stated as typical values |
| What it says about a standing dumbbell press | clavicle motion pattern |
| Confidence | medium (second-hand quotation) |

### Direct 3-dimensional measurement of scapular kinematics during dynamic movements in vivo

`mcclure_2001_scapula` · **JUDGE: compared with the movement, may not shape it**

| | |
|---|---|
| Authors | McClure PW, Michener LA, Sennett BJ, Karduna AR |
| Year | 2001 |
| Where | J Shoulder Elbow Surg 10(3):269-277 |
| How it was measured | two 1.6 mm bone pins in the scapular spine, electromagnetic tracking |
| Who | 8 healthy volunteers (5 men, 3 women) |
| Movement | active scapular-plane elevation to maximum |
| Plane of the arm | scapular plane |
| Load | none |
| Zero position | arm at the side |
| Angle convention | Euler sequence external rotation, upward rotation, posterior tilt |
| Kind of number | change from rest to maximum elevation |
| Values | `ST_upward_rotation` 50 / 4.8; `ST_posterior_tilt` 30 / 13.0; `ST_external_rotation` 24 / 12.8; `GH_per_ST` 1.7 |
| Spread | standard deviations as given |
| What it says about a standing dumbbell press | scapular plane is close to the press; unloaded, taken to maximum elevation |
| Confidence | medium-high (numbers from the abstract) |

### Three-dimensional clavicular and acromioclavicular rotations during arm abduction using vertically open MRI

`sahara_2007_clavicle_ac` · **JUDGE: compared with the movement, may not shape it**

| | |
|---|---|
| Authors | Sahara W, Sugamoto K, Murai M, Yoshikawa H |
| Year | 2007 |
| Where | J Orthop Res 25(9):1243-1249; doi 10.1002/jor.20407 |
| How it was measured | vertically open MRI, 3D bone models |
| Who | healthy volunteers (count not in the excerpt) |
| Movement | arm abduction to maximum, static positions |
| Plane of the arm | coronal (abduction) |
| Load | none |
| Zero position | arm at the side |
| Angle convention | Euler, clavicle to thorax and scapula to clavicle |
| Kind of number | change from rest to maximum abduction |
| Values | `SC_retraction` 30.6; `SC_elevation` 7.3; `SC_posterior_rotation` 33.2; `AC_protraction` 15.6; `AC_upward_rotation` 21.5; `AC_posterior_tilt` 22.2 |
| Spread | not in the excerpt; a provisional +/-15 deg band is used |
| What it says about a standing dumbbell press | abduction plane lies behind the press plane, so more retraction is expected there than in a press |
| Confidence | medium |

### Scapulohumeral rhythm measured with two digital inclinometers

`inclinometer_rhythm_2012` · **JUDGE: compared with the movement, may not shape it**

| | |
|---|---|
| Authors | not recorded in the excerpt |
| Year | 2012 |
| Where | PMC3377910 |
| How it was measured | surface digital inclinometers |
| Who | 13 healthy subjects |
| Movement | shoulder elevation |
| Plane of the arm | abduction / scapular |
| Load | none |
| Zero position | arm at the side |
| Angle convention | projected angles |
| Kind of number | ratio over the whole range |
| Values | `GH_per_ST` 2.34 |
| Spread | review range quoted elsewhere 1.7 to 2.4 |
| What it says about a standing dumbbell press | overall rhythm only |
| Confidence | low-medium |

### Kinematic characteristics of the scapula and clavicle during military press exercise and shoulder flexion

`ichihashi_2014_press` · **JUDGE of directions only (no numbers were given)**

| | |
|---|---|
| Authors | Ichihashi N, Ibuki S, Otsuka N, Takashima S, Matsumura A |
| Year | 2014 |
| Where | J Shoulder Elbow Surg 23(5):649-657 |
| How it was measured | electromagnetic motion capture |
| Who | healthy men |
| Movement | military press versus shoulder flexion, 30-120 deg in 10 deg steps |
| Plane of the arm | sagittal comparison |
| Load | 2 kg |
| Zero position | movement start |
| Angle convention | ISB |
| Kind of number | difference between two exercises |
| Values | `press_vs_flexion` `ST_internal_rotation` less; `ST_upward_rotation` more; `ST_posterior_tilt` more; `SC_retraction` more; `SC_elevation` more |
| Spread | no numbers in the excerpt |
| What it says about a standing dumbbell press | the only record found of the press itself: directions, no magnitudes |
| Confidence | medium (direction) |

### Overhead shoulder press - In-front of the head or behind the head?

`mckean_2015_overhead_press` · **JUDGE: compared with the movement, may not shape it**

| | |
|---|---|
| Authors | McKean MR, Burkett BJ |
| Year | 2015 |
| Where | J Sport Health Sci 4(3):250-257; doi 10.1016/j.jshs.2013.11.007 |
| How it was measured | 3D motion capture |
| Who | 33 participants, men and women |
| Movement | seated barbell overhead press |
| Plane of the arm | front and behind |
| Load | barbell |
| Zero position | seated |
| Angle convention | segment angles |
| Kind of number | range |
| Values | `thoracic_extension_range` 12 / 15 |
| Spread | reported per group in the paper |
| What it says about a standing dumbbell press | judges how far the upper back bends backwards in the press (check trunk.upper_back) and that the lower back keeps its shape, since version 0.4; the movement rule itself is made from other studies. Up to version 0.3 the engine held the trunk still |
| Confidence | medium |

### Arthro-kinematics of the elbow: study of the carrying angle

`vanroy_2005_carrying` · **JUDGE: compared with the movement, may not shape it**

| | |
|---|---|
| Authors | Van Roy P, Baeyens JP, Fauvart D, Lanssiers R, Clarijs JP |
| Year | 2005 |
| Where | Ergonomics 48(11-14):1645-1656; doi 10.1080/00140130500101361 |
| How it was measured | 3D electrogoniometry |
| Who | men and women |
| Movement | elbow flexion |
| Load | none |
| Zero position | full extension |
| Angle convention | varus/valgus of the forearm on the arm |
| Kind of number | absolute, as a function of flexion |
| Values | `carrying_extension` `male` 11.6; `female` 16.7; `carrying_full_flexion` `male` -1.8; `female` -1.6 |
| Spread | male/female difference significant only from 0 to 30 deg flexion |
| What it says about a standing dumbbell press | elbow carrying-angle curve used to check that the elbow does not bend sideways |
| Confidence | medium |

### Study of the carrying angle of the human elbow joint in full extension

`paraskevas_2004_carrying` · **JUDGE: compared with the movement, may not shape it**

| | |
|---|---|
| Authors | Paraskevas G, Papadopoulos A, Papaziogas B, Spanidou S, Argiriadou H, Gigis J |
| Year | 2004 |
| Where | Surg Radiol Anat 26:19-23; doi 10.1007/s00276-003-0185-z |
| How it was measured | goniometer |
| Who | 600 students |
| Movement | static extension |
| Load | none |
| Zero position | full extension |
| Angle convention | clinical carrying angle |
| Kind of number | absolute |
| Values | `carrying_extension` `male` 10.97 / 4.27; `female` 15.07 / 4.95 |
| Spread | the standard deviations are recalled, not confirmed by the excerpt |
| What it says about a standing dumbbell press | rest anatomy of the elbow |
| Confidence | medium for the means, low for the deviations |

### Moment arms of the muscles crossing the anatomical shoulder

`ackland_2008_lever_arms` · **JUDGE of directions only (no numbers were given)**

| | |
|---|---|
| Authors | Ackland DC, Pak P, Richardson M, Pandy MG |
| Year | 2008 |
| Where | J Anat 213(4):383-390; PMC2644775 |
| How it was measured | tendon-excursion measurements on whole upper limbs |
| Who | eight cadaver upper limbs |
| Movement | abduction and flexion of the upper arm |
| Plane of the arm | coronal and sagittal |
| Load | none |
| Zero position | not in the excerpt |
| Angle convention | not in the excerpt |
| Kind of number | direction in which a muscle turns the arm |
| Values | `abduction_most_effective` middle deltoid / anterior deltoid; `adduction_most_effective` teres major / latissimus dorsi, middle and lower fibres / pectoralis major, middle and lower fibres; `largest_extension` teres major / posterior deltoid |
| Spread | sizes in millimetres are not in the excerpt and are not used |
| What it says about a standing dumbbell press | judges the direction in which the modelled muscles would turn the arm; says nothing about load, activation or force |
| Confidence | medium |

### Rib cage dimensions from CT

`cage_dimensions` · **SIZE: used to build the rib cage and the shoulder blade**

| | |
|---|---|
| Authors | Robinson et al. |
| Year | 2024 |
| Where | Front Bioeng Biotechnol; doi 10.3389/fbioe.2024.1432911; PMC11445027, table 3 |
| How it was measured | CT |
| Who | 1,719 adults aged 25-45 |
| Movement | supine, static |
| Zero position | supine |
| Values | `male_mm` `height` 365.9; `width` 302.8; `depth` 195.3; `female_mm` `height` 334.3; `width` 275.4; `depth` 177.7 |
| Spread | in the paper's table |
| What it says about a standing dumbbell press | size of the rib-cage model; its shape profile is generic |
| Confidence | medium |

### Osseous anatomy of the scapula

`scapula_size` · **SIZE: used to build the rib cage and the shoulder blade**

| | |
|---|---|
| Authors | von Schroeder HP, Kuiper SD, Botte MJ |
| Year | 2001 |
| Where | Clin Orthop Relat Res 383:131-139; PMID 11210947 |
| How it was measured | cadaver measurement |
| Who | cadaver scapulae |
| Values | `length_mm` 155 / 16; `spine_length_mm` 134 / 12; `glenoid_mm` 29 / 36 |
| Spread | standard deviations as given |
| What it says about a standing dumbbell press | size of the scapula template |
| Confidence | medium |

### Resting scapular orientation (several studies)

`scapula_rest_posture` · **SIZE: used to build the rib cage and the shoulder blade**

| | |
|---|---|
| Authors | various |
| Year | 2009 |
| Where | quoted in reviews including PMC2730194 |
| How it was measured | bone pins, electromagnetic sensors |
| Who | healthy adults |
| Movement | standing at rest |
| Load | none |
| Zero position | arm at the side |
| Angle convention | ISB |
| Kind of number | absolute |
| Values | `upward_rotation_range` 2 / 18; `internal_rotation_range` 26.5 / 41.1; `anterior_tilt_range` 2 / 13.5 |
| Spread | ranges across studies |
| What it says about a standing dumbbell press | prior for the resting shoulder blade |
| Confidence | medium |

### Maximum humerothoracic elevation in a reference group

`humeral_elevation_max` · **BACKGROUND: not used by any rule**

| | |
|---|---|
| Authors | not recorded in the excerpt |
| Year | not recorded in the excerpt |
| Where | search excerpt |
| How it was measured | goniometry |
| Who | healthy reference group |
| Movement | active elevation |
| Load | none |
| Kind of number | absolute |
| Values | `max_elevation` 174 / 7.7; `range` 154 / 191 |
| Spread | as given |
| What it says about a standing dumbbell press | upper bound for the top position |
| Confidence | low |

### Normal active range of forearm rotation and of the wrist

`forearm_wrist_range` · **LIMIT: normal range of a joint or of a blink, a movement beyond it is reported**

| | |
|---|---|
| Authors | American Academy of Orthopaedic Surgeons, as reproduced in secondary tables; abstract PubMed 7184689 (authors not shown); Ryu et al. (functional range), as quoted in a literature table |
| Year | 1965 (AAOS); others not recorded in the excerpts |
| Where | pubmed.ncbi.nlm.nih.gov/7184689; cdn-links.lww.com (Hendriks 2020, supplement 1); physio-pedia.com Range of Motion Normative Values; mayoclinic.elsevierpure.com functional ranges of motion of the wrist joint |
| How it was measured | goniometry |
| Who | healthy adults |
| Movement | active range, no load |
| Load | none |
| Zero position | forearm: thumb towards the shoulder at a right-angled elbow; wrist: hand in line with the forearm |
| Angle convention | clinical neutral-zero method |
| Kind of number | absolute |
| Values | `pronation` `at_the_wrist` 75; `other_tables` 80; `with_a_hand_grip` 65; `supination` `at_the_wrist` 80; `other_tables` 80; `with_a_hand_grip` 95; `wrist_extension` `tables` 60 / 70; `needed_in_daily_life` 60; `wrist_flexion` `tables` 60 / 80; `needed_in_daily_life` 54; `towards_the_thumb` `tables` 20; `needed_in_daily_life` 17; `towards_the_little_finger` `tables` 20 / 30; `needed_in_daily_life` 40 |
| Spread | not given in the excerpts |
| What it says about a standing dumbbell press | outer range only; says nothing about the best grip in a press |
| Confidence | medium |

### Observations on the function of the shoulder joint

`inman_1944_setting_phase` · **GUIDE: shapes the movement, may not judge it**

| | |
|---|---|
| Authors | Inman VT, Saunders JB, Abbott LC |
| Year | 1944 |
| Where | J Bone Joint Surg 26:1-30; quoted at https://www.physio-pedia.com/Scapulohumeral_Rhythm |
| How it was measured | bone pins and radiographs of living people (as quoted) |
| Who | not in the excerpt |
| Movement | raising the arm sideways and forwards |
| Plane of the arm | sideways / forwards |
| Load | none |
| Zero position | arm at the side |
| Angle convention | not ISB |
| Kind of number | range of arm elevation |
| Values | `setting_phase_abduction_deg` 30; `setting_phase_flexion_deg` 60 |
| Spread | described as inconsistent between people |
| What it says about a standing dumbbell press | why the shoulder blade starts softly when a hanging arm is raised (first 30 degrees above standing); the shape of the soft start is an assumption |
| Confidence | medium (classic description, second hand) |

### Change of the shoulder girdle's movement with hand-held load

`eldridge_2024_load` · **BACKGROUND: not used by any rule**

| | |
|---|---|
| Authors | Eldridge et al. |
| Year | 2024 |
| Where | PMC10953777; https://pubmed.ncbi.nlm.nih.gov/38501436 |
| How it was measured | three-dimensional tracking (kind not in the excerpt) |
| Who | not in the excerpt |
| Movement | raising and lowering the straight arm |
| Plane of the arm | scapular plane |
| Load | hand-held loads against an empty hand |
| Zero position | arm at the side |
| Angle convention | ISB (as stated) |
| Kind of number | difference between loaded and unloaded |
| Values | `SC_elevation_change_raising` 3.2; `SC_elevation_change_lowering` 3.9; `ST_upward_change_lowering` 4.5 |
| Spread | 95 % ranges 0.9-5.4, 2.8-5.1 and 2.4-6.6 degrees |
| What it says about a standing dumbbell press | only as an option that is off: other studies found nothing or the opposite, and none measured a dumbbell press |
| Confidence | low-medium |

### Shape of the proximal ulna, dry bones

`dry_ulnae` · **SIZE: used to build the rib cage and the shoulder blade**

| | |
|---|---|
| Authors | several anatomical studies |
| Year | 2009-2023 |
| Where | https://link.springer.com/article/10.1007/s00276-023-03249-x and https://pmc.ncbi.nlm.nih.gov/articles/PMC8258984 (which page gave which figure is not certain) |
| How it was measured | calliper measurement |
| Who | 107 dry ulnae for the first figure; sex and age unknown |
| Movement | none |
| Load | none |
| Values | `bone_behind_notch_mm` 17.8; `depth_of_notch_mm` 10.15 / 11.5 |
| Spread | depth 7.3 to 13.7 mm |
| What it says about a standing dumbbell press | how far the elbow's axis lies in front of the back of the bone: 28.6 mm at 1.77 m, plus 5 mm of skin (assumption); corrects the man's elbow |
| Confidence | medium |

### The isometric functional capacity of muscles that cross the elbow

`murray_2000_triceps_arm` · **BACKGROUND: not used by any rule**

| | |
|---|---|
| Authors | Murray WM, Buchanan TS, Delp SL |
| Year | 2000 |
| Where | J Biomech 33:943-952; https://pubmed.ncbi.nlm.nih.gov/10828324/ |
| How it was measured | tendon travel |
| Who | 10 cadaver arms |
| Movement | bending the elbow |
| Load | none |
| Values | `triceps_lever_arm_cm` 2.3 |
| Spread | not in the excerpt |
| What it says about a standing dumbbell press | independent witness for the elbow axis: the axis must lie about this far in front of the triceps tendon |
| Confidence | medium |

### Epicondyles and the axis of the knee

`knee_axis_mri` · **SIZE: used to build the rib cage and the shoulder blade**

| | |
|---|---|
| Authors | several MRI studies |
| Year | 2009-2023 |
| Where | https://pmc.ncbi.nlm.nih.gov/articles/PMC10250280 and https://pmc.ncbi.nlm.nih.gov/articles/PMC4037526 (which page gave which figure is not certain) |
| How it was measured | magnetic resonance images |
| Who | 130 normal knees |
| Movement | none |
| Load | none |
| Values | `lateral_epicondyle_above_joint_line_mm` 24.4 |
| Spread | SD 2.8 mm |
| What it says about a standing dumbbell press | height of the knee's axis above the joint line; that it lies at the lower part of the kneecap, 50 mm behind the skin at 1.82 m, is derived with assumptions (8 to 10 mm) |
| Confidence | medium |

### Rotation of the shin in weight-bearing knee bending

`kono_2018_shin_turn` · **GUIDE: shapes the movement, may not judge it**

| | |
|---|---|
| Authors | Kono et al. |
| Year | 2018 |
| Where | PMC5842511; https://pmc.ncbi.nlm.nih.gov/articles/PMC4237875/table/T1 (a second study) |
| How it was measured | fluoroscopy with bone models |
| Who | eight normal knees |
| Movement | squatting |
| Load | body weight |
| Zero position | straight knee |
| Angle convention | not in the excerpt |
| Kind of number | change from the straight knee |
| Values | `inward_turn_0_40_deg` 13.8; `inward_turn_total_deg` 22.4 |
| Spread | SD 3.0 and 6.1 |
| What it says about a standing dumbbell press | turn of the shin when the knee bends in a squat; a loaded rig found only 4.7 degrees, so people and set-ups differ |
| Confidence | medium |

### Range of motion measurements: reference values and a database for comparison studies

`soucie_2011_rom` · **LIMIT: normal range of a joint or of a blink, a movement beyond it is reported**

| | |
|---|---|
| Authors | Soucie JM, Wang C, Forsyth A, et al. |
| Year | 2011 |
| Where | Haemophilia 17:500-507; https://archive.cdc.gov/www_cdc_gov/ncbddd/jointrom/index.html |
| How it was measured | goniometer, passive |
| Who | healthy people, here the group of 20 to 44 years, women / men |
| Movement | passive bending of single joints |
| Load | none |
| Zero position | anatomical position |
| Angle convention | clinical |
| Kind of number | joint angle |
| Values | `hip_flexion` 133.8 / 130.4; `hip_extension` 18.1 / 17.4; `knee_flexion` 141.9 / 137.7; `ankle_dorsiflexion` 13.8 / 12.7; `ankle_plantar_flexion` 62.1 / 54.6 |
| Spread | not taken over |
| What it says about a standing dumbbell press | outer limits of hip, knee and ankle; an exercise stays well inside them |
| Confidence | medium-high |

### Ankle bend under body weight in the general population

`weight_bearing_dorsiflexion` · **LIMIT: normal range of a joint or of a blink, a movement beyond it is reported**

| | |
|---|---|
| Authors | population study |
| Year | 2018 |
| Where | https://pubmed.ncbi.nlm.nih.gov/30321953/ |
| How it was measured | lunge test |
| Who | adults of a population study (count not in the excerpt) |
| Movement | lunge |
| Load | body weight |
| Kind of number | joint angle |
| Values | `range_deg` 8 / 52 |
| Spread | the range itself |
| What it says about a standing dumbbell press | why the ankle may bend more in a squat than on the couch |
| Confidence | low-medium |

### Adjustments to Zatsiorsky-Seluyanov's segment inertia parameters

`deleva_1996_segments` · **SIZE: used to build the rib cage and the shoulder blade**

| | |
|---|---|
| Authors | de Leva P |
| Year | 1996 |
| Where | J Biomech 29:1223-1230; https://wiki.has-motion.com/Adjusted_Zatsiorsky-Seluyanov%27s_segment_inertia_parameters |
| How it was measured | gamma-ray scans, adjusted to joint centres |
| Who | young adults, 100 men and 15 women |
| Movement | none |
| Load | none |
| Values | `used` share of body mass and place of the centre for every part |
| Spread | not taken over |
| What it says about a standing dumbbell press | centre of mass of the body, for balance in squat and deadlift; the engine's own volume calculation agrees within 1.8 % of the stature |
| Confidence | medium-high |

### Bending of the finger joints when gripping cylinders, computed tomography

`shimawaki_2019` · **JUDGE: compared with the movement, may not shape it**

| | |
|---|---|
| Authors | Shimawaki S, et al. |
| Year | 2019 |
| Where | https://www.ncbi.nlm.nih.gov/pmc/articles/PMC6339738/ |
| How it was measured | computed tomography of the right hand |
| Who | 10 healthy Japanese men |
| Movement | gripping cylinders of 10 to 60 mm |
| Load | no weight, no overhead movement |
| Angle convention | flexion, 0 = straight |
| Kind of number | joint angle |
| Values | `used` data/grip_reference_v1.json |
| Spread | standard deviations in the data file |
| What it says about a standing dumbbell press | judges how far index and middle finger close round the handle; between the diameters a straight line is assumed |
| Confidence | medium |

### Proportions of hand segments

`hand_proportions_2010` · **SIZE: used to build the rib cage and the shoulder blade**

| | |
|---|---|
| Authors | Buryanov A, Kotiuk V |
| Year | 2010 |
| Where | Int J Morphol 28:755-758; https://scielo.cl/pdf/ijmorphol/v28n3/art15.pdf |
| How it was measured | radiographs |
| Who | adults (count not in the excerpt) |
| Movement | none |
| Load | none |
| Values | `used` lengths of finger bones as shares of the hand |
| Spread | not taken over |
| What it says about a standing dumbbell press | places the finger joints inside the skin of the hand |
| Confidence | medium |

### 2012 Anthropometric Survey of U.S. Army Personnel

`ansur2_armpit_height` · **SIZE: used to build the rib cage and the shoulder blade**

| | |
|---|---|
| Authors | Gordon CC, et al. |
| Year | 2014 |
| Where | https://www.openlab.psu.edu/ansur2/ |
| How it was measured | body measurement |
| Who | 4,082 men |
| Movement | none |
| Load | none |
| Values | `armpit_below_acromion_mm` 117; `at_stature_mm` 1858 |
| Spread | not taken over |
| What it says about a standing dumbbell press | height of the armpit's roof; no figure for women was found, the men's share of the stature is used for the woman as well and that is an assumption |
| Confidence | high for men, assumption for women |

### Lumbar spine and pelvis in forward bending

`trunk_bending_men` · **BACKGROUND: not used by any rule**

| | |
|---|---|
| Authors | not in the excerpt |
| Year | 2014 |
| Where | https://pubmed.ncbi.nlm.nih.gov/24246115/ |
| How it was measured | motion tracking |
| Who | 8 men |
| Movement | bending forward with straight knees |
| Load | none |
| Kind of number | change from standing |
| Values | `lumbar_deg` 60.2; `pelvis_deg` 53.0; `chest_deg` 121 |
| Spread | SD 8.6 / 5.2 / 9.9 |
| What it says about a standing dumbbell press | free forward bending with a rounded back; a Romanian deadlift keeps the back's shape, so this is no target |
| Confidence | medium |

### Romanian deadlift at 70 % of the maximum

`rdl_70_percent` · **BACKGROUND: not used by any rule**

| | |
|---|---|
| Authors | not in the excerpt |
| Year | 2018 |
| Where | https://pmc.ncbi.nlm.nih.gov/articles/PMC6323186 |
| How it was measured | motion capture |
| Who | 21 men |
| Movement | Romanian deadlift with a barbell |
| Load | 70 % of one repetition maximum |
| Kind of number | joint angle |
| Values | `hip_deg` 80; `knee_deg` 34 |
| Spread | not in the excerpt |
| What it says about a standing dumbbell press | order of size only: which joint each number belongs to follows from the reading order |
| Confidence | low |

### Pelvis in deep squats

`squat_hip_pelvis` · **BACKGROUND: not used by any rule**

| | |
|---|---|
| Authors | not in the excerpt |
| Year | 2021 |
| Where | https://pmc.ncbi.nlm.nih.gov/articles/PMC8439674 |
| How it was measured | motion capture |
| Who | not in the excerpt |
| Movement | squat |
| Load | body weight and load |
| Kind of number | joint angle |
| Values | `hip_flexion_when_pelvis_tilts_back_deg` 110 |
| Spread | not in the excerpt |
| What it says about a standing dumbbell press | deeper than this the lower back starts to round; the test squat stops near it |
| Confidence | low-medium |

### Upper limb muscle volumes in adult subjects

`holzbaur_2007_volumes` · **BACKGROUND: not used by any rule**

| | |
|---|---|
| Authors | Holzbaur KRS, Murray WM, Gold GE, Delp SL |
| Year | 2007 |
| Where | J Biomech 40:742-749; https://nmbl.stanford.edu/publications/pdf/Holzbaur2007a.pdf |
| How it was measured | magnetic resonance images |
| Who | 10 adults |
| Movement | none |
| Load | none |
| Values | `deltoid_share_percent` 15.2; `total_cm3` 1427 / 4426 |
| Spread | deltoid SD 1 percentage point |
| What it says about a standing dumbbell press | order of size of the engine's muscle volumes; the sets of muscles differ, so it judges nothing |
| Confidence | medium |

### Clinical and radiological investigation of thoracic spine extension motion during bilateral arm elevation (title from memory)

`edmondston_2012_arm_elevation` · **GUIDE: shapes the movement, may not judge it**

| | |
|---|---|
| Authors | Edmondston SJ, et al. |
| Year | 2012 |
| Where | https://ro.ecu.edu.au/ecuworks2012/448 |
| How it was measured | lateral radiographs and photographs |
| Who | 21 asymptomatic men |
| Movement | raising both arms |
| Plane of the arm | both arms, plane not in the excerpt |
| Load | none |
| Zero position | arms down |
| Kind of number | change from arms down |
| Values | `thoracic_extension_radiographs_deg` 12.8; `thoracic_extension_photographs_deg` 10.5 |
| Spread | SD 7.6 (radiographs) and 4.4 (photographs): people differ a lot |
| What it says about a standing dumbbell press | how far the upper back bends backwards when both arms go overhead; the rule uses 11 degrees for women as well, which is an assumption |
| Confidence | medium |

### Scapulohumeral rhythm and associated spinal motion

`crosbie_2008_spine_and_arms` · **GUIDE: shapes the movement, may not judge it**

| | |
|---|---|
| Authors | Crosbie J, Kilbreath SL, Hollmann L, York S |
| Year | 2008 |
| Where | Clin Biomech 23:184-192 (from memory); https://researchers.westernsydney.edu.au/en/publications/scapulohumeral-rhythm-and-associated-spinal-motion/ |
| How it was measured | three-dimensional tracking (kind not in the excerpt) |
| Who | 32 women |
| Movement | raising one arm and both arms |
| Load | none |
| Values | `used` the thoracic spine moves in step with the arms |
| Spread | no degrees in the excerpt |
| What it says about a standing dumbbell press | shape of the rule above shoulder height |
| Confidence | low-medium |

### Thoracic angle while both arms are raised with a light load

`thoracic_low_elevation_2026` · **GUIDE: shapes the movement, may not judge it**

| | |
|---|---|
| Authors | not in the excerpt |
| Year | 2026 |
| Where | Rigakuryoho Kagaku 41(3):63; https://www.jstage.jst.go.jp/article/rika/41/3/41_63/_article/-char/en |
| How it was measured | not in the excerpt |
| Who | seated healthy adult men (count not in the excerpt) |
| Movement | raising both arms from 15 to 90 degrees |
| Load | 0.5 kg |
| Zero position | seated |
| Values | `used` the thoracic angle changed little between 15 and 90 degrees |
| Spread | not in the excerpt |
| What it says about a standing dumbbell press | why the rule starts at shoulder height |
| Confidence | medium |

### Thoracic spine function, assessment and self-management

`thoracic_regions_review` · **GUIDE: shapes the movement, may not judge it**

| | |
|---|---|
| Authors | review in a coaching journal |
| Year | not in the excerpt |
| Where | https://cdn.uksca.org.uk/assets/pdfs/UkscaIqPdfs/thoracic-spine-function-assessment-and-self-management-636821226638540721.pdf |
| How it was measured | review; the study behind the figures is not named |
| Who | not stated |
| Movement | raising both arms |
| Load | none |
| Values | `upper_thoracic_deg` 3.7; `lower_thoracic_deg` 7.0 |
| Spread | not stated |
| What it says about a standing dumbbell press | how the bend is shared between the chest of the rig and the base of its neck |
| Confidence | low |

### Position and slope of the normal skin web between the fingers

`finger_web_position` · **SIZE: used to build the rib cage and the shoulder blade**

| | |
|---|---|
| Authors | surgical descriptions of the normal web (three texts) |
| Year | various |
| Where | https://pmc.ncbi.nlm.nih.gov/articles/PMC5115922; https://musculoskeletalkey.com/syndactyly/; https://www.ncbi.nlm.nih.gov/books/NBK557704/ |
| How it was measured | descriptive anatomy |
| Who | not stated |
| Movement | none |
| Load | none |
| Zero position | open hand |
| Angle convention | seen from the side of the finger |
| Values | `slope_deg` 45; `palm_side_edge` about the middle of the first finger bone; `other_text` about two thirds of the length of the first finger bone |
| Spread | not in the excerpts; the texts disagree between one half and two thirds of the first bone |
| What it says about a standing dumbbell press | where fingers that a model has joined by skin should part; one half is used, the other texts would part them less |
| Confidence | medium |

### Barbell against dumbbell bench press, results: angular kinematics

`dumbbell_bench_ranges` · **SIZE: used to build the rib cage and the shoulder blade**

| | |
|---|---|
| Authors | student laboratory report, University of Michigan |
| Year | 1998 |
| Where | https://public.websites.umich.edu/~mvs330/w98/benchpress/results2.html |
| How it was measured | video analysis |
| Who | very small, not stated in the excerpt |
| Movement | flat dumbbell bench press |
| Load | not in the excerpt |
| Zero position | not in the excerpt |
| Angle convention | horizontal movement of the shoulder and bend of the elbow |
| Values | `shoulder_range_deg` 81; `elbow_range_deg` 117 |
| Spread | none given |
| What it says about a standing dumbbell press | only an order of size for the test exercise, whose elbow moves through 90 degrees and so stays well inside |
| Confidence | low |

### Scapular kinematics and task specificity: the effect of load direction

`scapula_press_task` · **SIZE: used to build the rib cage and the shoulder blade**

| | |
|---|---|
| Authors | not in the excerpt |
| Year | 2025 |
| Where | https://pubmed.ncbi.nlm.nih.gov/40886433/ |
| How it was measured | biplane x-ray video with motion capture |
| Who | 10 healthy adults |
| Movement | weighted press-up task against weighted pull-down task |
| Plane of the arm | 3-D |
| Load | cable machine |
| Zero position | not in the excerpt |
| Angle convention | humerothoracic, glenohumeral, scapulothoracic |
| Values |  |
| Spread | not in the excerpt |
| What it says about a standing dumbbell press | the closest known 3-D measurement of a loaded press; no numbers could be read, so nothing is calibrated with it. First paper to obtain in full |
| Confidence | unused |

### Comparison of different rowing exercises: trunk muscle activation and lumbar spine motion, load, and stiffness

`bent_row_spine` · **SIZE: used to build the rib cage and the shoulder blade**

| | |
|---|---|
| Authors | Fenwick, Brown, McGill |
| Year | 2009 |
| Where | https://pubmed.ncbi.nlm.nih.gov/19197209/ |
| How it was measured | surface EMG, position sensor at the spine, video |
| Who | 7 healthy men |
| Movement | standing bent-over barbell row |
| Plane of the arm | sagittal |
| Load | not in the excerpt |
| Zero position | not in the excerpt |
| Values |  |
| Spread | not in the excerpt |
| What it says about a standing dumbbell press | why the row is checked for a still trunk and an unchanged back: the bent-over row loads the spine most of the rows compared. The lean of 52 degrees is a choice; the excerpt names none |
| Confidence | medium |

### Kinematic and EMG activities during front and back squat variations in maximum loads

`front_loaded_squat_trunk` · **SIZE: used to build the rib cage and the shoulder blade**

| | |
|---|---|
| Authors | not in the excerpt |
| Year | 2015 |
| Where | https://pubmed.ncbi.nlm.nih.gov/25630691/ |
| How it was measured | motion capture and EMG |
| Who | not in the excerpt |
| Movement | front and back squat |
| Plane of the arm | sagittal |
| Load | maximum |
| Zero position | not in the excerpt |
| Values |  |
| Spread | not in the excerpt |
| What it says about a standing dumbbell press | a weight in front goes with a more upright trunk and the same knee movement; therefore the goblet squat leans 26 degrees against 32 without a weight. No study of the goblet squat itself was found |
| Confidence | medium |

### Eye blinks: review article (its title is not shown in the excerpts)

`blink_review_2023` · **LIMIT: normal range of a joint or of a blink, a movement beyond it is reported**

| | |
|---|---|
| Authors | Willett, Maenner, Mayo |
| Year | 2023 |
| Where | https://www.frontiersin.org/articles/10.3389/fnsys.2023.1242654 |
| How it was measured | review |
| Who | healthy people, many studies |
| Movement | blink |
| Load | none |
| Zero position | open eye |
| Values | `closing_ms` 75 / 100; `fully_closed_ms` 10 / 50; `eye_covered_ms` 40 / 200; `whole_blink_ms` 250 / 450; `closing_against_opening` about twice as fast |
| Spread | differs with the kind of blink; the closing phase is what distinguishes the kinds |
| What it says about a standing dumbbell press | limit for the time the eye is covered. The times of the blink in the models (100 ms down, 50 ms closed, 200 ms up) were chosen from the same review, so the check proves that the models do what was intended, not more |
| Confidence | medium |

### Spontaneous blinking in healthy persons: an optoelectronic study of eyelid motion

`blink_healthy_2008` · **GUIDE: shapes the movement, may not judge it**

| | |
|---|---|
| Authors | not in the excerpt |
| Year | 2008 |
| Where | https://pubmed.ncbi.nlm.nih.gov/18565090/ |
| How it was measured | optoelectronic movement analysis |
| Who | 25 younger adults (20 to 30 years) and 19 older adults (over 50) |
| Movement | spontaneous blinks at rest |
| Load | none |
| Zero position | open eye |
| Values | `blinks_per_minute_women` 19; `blinks_per_minute_men` 11; `closing_faster_than_opening_percent` 40 / 47 |
| Spread | small groups; a study of 1997 (pubmed.ncbi.nlm.nih.gov/9399231) found a difference between women and men only while reading. Many natural blinks, above all those of women, close the eye only by half to three quarters |
| What it says about a standing dumbbell press | order of size for the rhythm of the blinks and for closing faster than opening; the models close the eye fully at every blink (chosen) |
| Confidence | medium |

### High-speed camera characterization of voluntary eye blinking kinematics

`blink_phases` · **BACKGROUND: not used by any rule**

| | |
|---|---|
| Authors | not in the excerpt |
| Year | not in the excerpt |
| Where | https://www.repository.cam.ac.uk/handle/1810/245779 |
| How it was measured | high-speed camera |
| Who | not in the excerpt |
| Movement | voluntary blinks |
| Load | none |
| Zero position | open eye |
| Values | `phases` closing, closed, early opening, late opening |
| Spread | not in the excerpt |
| What it says about a standing dumbbell press | shape of the course: the eye opens in a quicker and a slower part |
| Confidence | medium |

<!-- end of sources -->
