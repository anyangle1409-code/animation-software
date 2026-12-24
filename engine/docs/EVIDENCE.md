# Where the movement comes from, and what judges it

Data: `data/evidence_v1.json` (all sources), `data/girdle_prior_v2.json` (the guide). Code: `hgpt_engine/girdle.py` (uses the guide), `hgpt_engine/reference.py` (the judge).
Tests: `tests/test_shoulder.py`.

## 1. Read this first

**No full paper was read.** The sites that hold them (publishers, PubMed Central) cannot be reached from the development machine. Every number below comes from a search result showing the abstract or a review.
All records are therefore marked *unverified against the full text*, and every check that uses them is marked provisional. Nothing here is a claim of clinical or scientific accuracy.

**No measurement of a loaded standing dumbbell press was found.** The nearest study of a press (Ichihashi 2014) gave directions in the excerpt, but no angles. The nearest free movement is overhead reaching (Braman 2009).

## 2. Guide and judge are different studies

A movement that is made from a table will always agree with that table. v0.2 did exactly that: it generated from remembered values and then checked against the same values.

In v0.3 every source has one role, and a test makes sure that no source has two:

| Role | Sources | Used by |
|---|---|---|
| Guide | Braman 2009 (rhythm), Ludewig and Reynolds 2009 (collarbone) | the solver |
| Judge | McClure 2001, Sahara 2007, inclinometer study 2012, Van Roy 2005, Paraskevas 2004; Ichihashi 2014 for directions | the checks |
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
- In real presses the upper back straightens by 12–15° (McKean and Burkett 2015). Here the trunk is still.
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

`mckean_2015_overhead_press` · **BACKGROUND: not used by any rule**

| | |
|---|---|
| Authors | McKean MR, Burkett BJ |
| Year | 2015 |
| Where | J Sport Health Sci 4(3):250-257; doi 10.1016/j.jshs.2013.11.007 |
| How it was measured | 3D motion capture |
| Who | 33 participants |
| Movement | seated barbell overhead press |
| Plane of the arm | front and behind |
| Load | barbell |
| Zero position | seated |
| Angle convention | segment angles |
| Kind of number | range |
| Values | `thoracic_extension_range` 12 / 15 |
| Spread | reported per group in the paper |
| What it says about a standing dumbbell press | shows that the trunk extends in real presses; this engine still holds the trunk still |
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

`forearm_wrist_range` · **LIMIT: normal range of a joint, a movement beyond it is reported**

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

<!-- end of sources -->
