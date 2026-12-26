# Red team: are the $40M streets really stressful, unbuilt and unfunded?

*A second pass on the corrected list is at the end.*

December 26, 2026. Independent check of every stretch of 0.25 mile or longer in the three lists (`projects_40M.csv`, `robust_core_projects.csv`, `practical_strict_40M.csv`): 99 stretches, 62.7 miles. One verdict and its evidence per stretch: `data/outputs/packages/red_team/built_check.csv`.

**Scale.** The score is the average share of short commutes and everyday trips with a calm, direct route, on the half of trips held back for testing. It is modeled, not counted. Start is 52.94. The $40M list scores 69.66, a gain of 16.7 points.

## Findings

1. **Five streets are already funded and should come off the lists now.** E Oltorf, N Lamar (W Powell to Thurmond), W William Cannon (0.27 mi between Southwest Parkway and US 290), Stonelake, and S Lamar south of Barton Springs Rd. A sixth, Greystone, already has the calming the list proposes (finished June 2024). Together: 1.9 miles and $2.0M of the $40M list (3% of miles, 5% of cost).
2. **Ten more look calm already.** The model had no speed limit for nine of them and assumed one; it used OpenStreetMap's for W 26th. The City's own speed layer says 25 or 30 mph, and at that limit the project's own rule scores them calm with no work. Counting partial blocks, this and finding 1 cover **6.3 miles and $4.6M of the $40M list (11% and 12%)**.
3. **Another 13 have records that disagree** about whether money or a facility is in place. In the worst case, with every one of them wrong, 12.2 miles and $8.7M are affected (21% and 22%).
4. **The headline shrinks but survives.** Taking out the funded and already calm stretches drops the $40M list from 69.7 to 68.0. Against an honest start, the gain is 15.3 points, not 16.7. In the worst case it is 13.3.
5. **The speed limit problem is bigger than these lists.** Using City limits everywhere moves the start from 52.9 to 55.9 before anything is built. The $40M list then gains 14.6 points.
6. **No listed stretch already has a continuous protected bikeway.** 68 of 99 stretches (47.6 miles) hold up on every record we could reach.
7. **Eight treatments are not plausible as described,** 5 of them among the 41 most expensive or highest-ranked. E Dean Keeton, the first project of real length in every list's order, is one.

## How much of each list is affected

Nested sets. A: already built or funded. B: A plus calm at the City's recorded limit. C: B plus every other conflict.

| List | Set | Miles out | Cost out | Score with those removed | Start if they are already calm | Gain from that start |
|---|---|---|---|---|---|---|
| $40M list (58.3 mi, $40.0M) | as published | | | 69.66 | 52.94 | 16.72 |
| | A | 1.9 (3%) | $2.0M (5%) | 68.98 | 53.54 | 16.12 |
| | B | 6.3 (11%) | $4.6M (12%) | 68.04 | 54.32 | 15.35 |
| | C | 12.2 (21%) | $8.7M (22%) | 66.12 | 56.77 | 13.30 |
| $25M core (44.5 mi, $25.2M) | as published | | | 67.04 | 52.94 | 14.10 |
| | A | 1.7 (4%) | $1.0M (4%) | 66.63 | 53.54 | 13.74 |
| | B | 5.2 (12%) | $3.1M (12%) | 65.83 | 54.32 | 13.06 |
| | C | 9.6 (21%) | $5.0M (20%) | 64.28 | 56.77 | 11.34 |
| Strict list (44.7 mi, $40.0M) | as published | | | 64.05 | 52.94 | 11.11 |
| | A | 1.0 (2%) | $1.5M (4%) | 63.65 | 53.54 | 10.80 |
| | B | 2.9 (6%) | $2.6M (7%) | 63.33 | 54.32 | 10.51 |
| | C | 9.0 (20%) | $8.9M (22%) | 61.39 | 56.77 | 8.29 |

- The start with refuted stretches built uses all three lists' refuted stretches at once, so it is the same for each list.
- Money freed is not re-spent, so these are floors for a corrected list.
- Removing the same mileage at random costs about as much: 67.6 for the $40M list (12 draws, standard deviation 0.5) against 68.0 for set B. The refuted stretches were not propping up the result.
- Set C is an upper bound. It includes streets getting a plain bike lane that would still be high-stress.

## Stretches that fail or are in doubt

**A. Funded or built**

| Street | Miles | Evidence |
|---|---|---|
| E Oltorf St | 0.30 | City bikeway tracker #1857 Active; in the City's 2026 bikeway plan; 2020-bond safety corridor Active |
| N Lamar Blvd | 0.35 | Tracker #2260 Active; corridor layer at bid and award, construction dated February to October 2027 (status field says Hold); 2016 bond |
| W William Cannon Dr (unit 2053) | 0.27 | Tracker #2321 Active; corridor layer says Completed. Built or not is unclear, funded is not |
| Stonelake Blvd | 0.37 | Tracker #1581 Active, protected lanes; project layer says Construction |
| S Lamar Blvd, south part | 0.22 of 0.58 | Corridor layer Active, bid and award, 2027 to 2030; TxDOT lists it in final plans for 2029 with $6.2M. The part north to the river was cancelled and is not funded |
| Greystone Dr | 0.81 | Speed management Complete June 2024, 2020 bond; City limit 30 |

**B. Calm at the City's recorded limit:** E 6th (25 mph), Govalle (30), Elmont (30), Hunters Trace (25), Wood Hollow (25), Fireoak (30), Mairo (30), Ben Garza (25), Turtle Creek (25), W 26th (25). Parts of Rockwood, Thompkins and Blue Meadow too. The 30 mph ones pass only because traffic is under 3,000 a day, and for Mairo that count is TxDOT's stock 195.

**C. Records disagree**

| Street | Miles | Conflict |
|---|---|---|
| E Dean Keeton St | 0.59 | Bond layer: redesign of the street Active, 2020 bond; TxDOT lists a design study. Protected lanes undecided |
| E Braker Ln | 0.84 | Project layer: buffered lanes Complete May 2025 (would be calm at 30 mph). Two other City layers say plain lane |
| W Rundberg Ln | 0.90 | City and CapMetro bus project under construction; bike content not stated |
| E Riverside Dr (strict list) | 0.81 | On the light rail route for its full length. Federal approval January 2026, grant not signed |
| Menchaca Rd | 0.66 | Tracker Active, but the only funded item found is a study finished in 2020 |
| Quicksilver Blvd, two stretches | 0.77 | In the 2026 bikeway plan and an active 2020-bond item; tracker says On hold |
| W William Cannon Dr (units 2055, 3607) | 0.40 of 0.55 | Tracker Active; corridor layer on hold, scope being redone |
| W Braker Ln, Jollyville to Seton | 0.39 of 0.57 | Under construction, but as a plain bike lane, still high-stress at 45 mph |
| Balcones Woods Dr | 0.20 of 0.32 | Same, 183 North project |
| Amherst Dr | 0.59 | Layout field says buffered (calm), facility field says plain |
| La Crosse Ave (unit 3291) | 0.49 | Speed management planned in one layer, on hold in another |
| E 7th St, Chicon to Prospect | 0.31 | Tracker Active, "ramp to sidewalk"; no money found |

**Cannot tell:** Old Manchaca Rd and City Park Rd. No speed limit on record for 67% and 76% of them.

## Treatments

Reviewed: 41 stretches (25 most expensive on any list plus the first 25 in order) and 5 others that stood out. Of the 41: 18 plausible, 16 doubtful, 5 not plausible, 2 not judged for lack of a street layout.

| Not plausible | Why |
|---|---|
| E Dean Keeton: posts on existing lane | The bike lane runs between parked cars and traffic on 86% or more of it. Posts would fence in the parking. Parking has to move first |
| W Braker (MoPac to Burnet): road diet | 27,000 vehicles a day, six lanes, 45 mph on 0.69 mi. The usual diet guidance covers four lanes to three, up to about 20,000 to 25,000 |
| S Lamar, north unit (strict list): path behind curb | Includes the road bridge over Lady Bird Lake, with no space behind the curb and the Pfluger bike bridge next to it |
| E Riverside (strict list): $3.8M path | Light rail is planned to rebuild the street from 2027; 11% of it is bridge |
| Old Manchaca: road diet | It has two lanes. There is none to remove |
| RM 2222: posts on existing lane | The "lane" is a highway shoulder: state road, 36,700 a day, 45 mph |
| FM 1825: narrower lanes | State road, 28,700 to 30,100 a day, 45 mph |
| W William Cannon (units 2055, 3607): narrower lanes | 28,700 a day, 40 to 45 mph, up to six lanes, poor street record |

Main doubts among the other 18: W 5th and W 6th are one-way, so one lane protects one direction while the model credits both. E 7th and W Anderson cross I-35 and MoPac. S Congress is a state highway at 45 mph. Reasons for each are in the CSV.

Diets that look right: S 1st, Jollyville, E Stassney, W Gate, Menchaca, Red River, W 24th.

## A code problem behind several of these

`src/atx_bike/analysis/prioritize_existing.py` (line 171) sorts City projects so that Complete, Construction and Active win over Potential. `conflate_lines_by_buffer_and_bearing` in `src/atx_bike/spatial.py` (line 117) then re-sorts by overlap and angle, which discards that order. It also takes the end-to-end direction of each whole project line, so long or curved projects are missed. E Oltorf and Stonelake matched no project at all, though the tracker lists both as Active. N Lamar and Menchaca were marked Potential although an Active line covers them. We did not change shared code.

## Limits

- Records, not a field check. "Holds" means no record against it was found.
- Speed is the City's sign record, not measured speed. The citywide test (finding 5) turned 56 miles calm and 39 miles stressful. Some of that is matching error, mostly the 39.
- "Conflicting" is a judgment about which record to believe. The CSV gives both sides.
- The 100 or so stretches under 0.25 mile (7.7 miles of the $40M list) were not checked one by one.
- Partly affected stretches count only the affected blocks, with cost split by length.
- Could not open (network refused): speakupaustin.org, publicinput.com, tdlr.texas.gov, communityimpact.com, atptx.org, projectconnect.com, kxan.com, govinfo.gov. So we could not confirm whether light rail includes bike lanes on E Riverside west of I-35. The City's Dean Keeton and Rundberg fact sheets returned "not found"; Dean Keeton was read only through a search summary.
- **What would change this:** one call with the City's bikeway team on the 13 conflicting stretches, and a drive past the 10 speed limit streets.

## Sources and how to reproduce

- City layers, under `https://services.arcgis.com/0L95CJ0VTaxqcmED/arcgis/rest/services/`: `All_Ages_and_Abilities_Bicycle_Network_Moped` (the tracker), `Moped_Project_Components_Complete_and_Construction_Public_view`, `InfrastructureProjectsBond`, `CDS_Action_Plan_Projects_VIEW_layer_PUBLIC_Read_Only` (corridors), `MAP_2025_Projects`, `MAP_2026_Projects`, `Comprehensive_Transportation_Network_Maint_Speed_Limitview`, `Bike_Level_of_Comfort_CTN`, `Markings_Specialty_Line_Read_Only`, `LightRailRoute_Buffer`, and the pavement plans. TxDOT's project layer for state work.
- City pages: [Project Connect status](https://www.austintexas.gov/transportation-public-works/mobility-matters/whats-status-project-connect), [downtown plan slides, March 2026](https://services.austintexas.gov/edims/document.cfm?id=469050).
- Method: points every 10 m along each stretch, matched to lines within 20 to 30 m and 25 degrees of the local direction. A block counts as affected if half its points match. Scoring uses `referee` trips with `everyday_fixed.pkl`; it reproduces 52.94, 69.66, 67.04 and 64.05 for the start and the three lists before any change.
- Scripts are in `/tmp/claude-0/s/513774818725/scratchpad/red_built/` (`dl.py`, `cov.py`, `spd2.py`, `verdict.py`, `rescore.py`, `city.py`). That folder is temporary; copy it if the check needs to be rerun.

## Second pass: the corrected list

December 26, 2026. Covers `opt_final/robust_core_projects.csv` (105 stretches, 37.7 mi, $23.0M), the 21 stretches not seen before, and `src/atx_bike/packages/corrections.py`. Same method and verdicts. One row per stretch: `data/outputs/packages/red_team/built_check_pass2.csv`. Scores are modeled, on the corrected problem.

**Findings**

1. **Strike 16 of the 105 core stretches: 0.84 mi, $1.46M.** The core score goes from 70.75 to **69.96**, start 60.60, so the gain is 9.4 points instead of 10.2. That leaves 89 stretches, 36.8 mi, $21.5M.
2. **Twelve of the 16 are map artifacts, not streets.** Three are I-35 turnaround ramps, including the first project on the list. The rest are driveways, gaps in a median, a neighborhood traffic circle and a turn lane counted as a third lane. They cost $1.12M and carry 0.5 of the 0.8 points lost, because modeled routes use them to get across. Fix those spots on the map rather than list them as projects.
3. **Two are funded and two score calm already.** W William Cannon (#8) and E William Cannon (#12) are funded. Hunters Trace (#47) and Exposition (#39) are calm under the project's own rule.
4. **Another 15 core stretches need a question to the City** (4.8 mi, $2.9M). If all 15 came off too, the core would score 68.66.
5. **The new stretches mostly hold: 18 of 21.** Pleasant Valley, Quicksilver and Research Blvd have conflicting records. Only Quicksilver is in the core, and it was already flagged.
6. **`corrections.py` counts studies as funded.** About 7.9 of its 23.8 funded miles rest only on a study, a held or cancelled project, or the Loop 360 path that TxDOT pays for only at interchanges. It also misses 1.8 mi of Burnet Rd path now in construction.
7. **The speed limit step reads the right sign every time we checked (20 of 20), but uses only good news.** It leaves out 20.2 mi that the same City data says is worse than the model assumed.

Striking costs more than chance: the same mileage removed at random costs 0.2 points (8 draws, standard deviation 0.2), against 0.8 here.

**Strike from the core**

| Core order | Street | Why |
|---|---|---|
| 1, 24, 96 | Unnamed links at I-35 | Turnaround ramps at Slaughter, Oltorf and Slaughter Creek |
| 6, 85, 90, 91 | "W 24th St" and unnamed links | Driveways off W 24th, E Cesar Chavez, Stassney and E William Cannon |
| 65, 94, 98 | Unnamed links | 12 to 19 m gaps in the medians of W Braker, Amherst and W Howard |
| 86 | Unnamed link, W Annie St | Neighborhood traffic circle on a finished shared street |
| 56 | Croftwood Dr | 44 m where a turn lane is counted as a third lane. The other ten blocks are calm |
| 8 | W William Cannon Dr | Leftover of the funded project (#2321). Its other two map lines were caught |
| 12 | E William Cannon Dr | Protected lanes in construction over all of it (#1213) |
| 47 | Hunters Trace | City limit 25 mph. Missed because the City spells it HUNTERS TRCE |
| 39 | Exposition Blvd | City striping, street plan and TxDOT show two lanes, not three. A bike lane at 30 mph then scores calm |

Of the 43 pieces under 0.25 mi: 23 are real street gaps, 6 are real crossings the size of an intersection, 12 are artifacts, 1 is the funded leftover, and 1 (Esperanza Crossing, #104) is part real.

**Ask the City before showing**

| Core order | Street | Question |
|---|---|---|
| 2 | E Braker | Were painted buffers finished in May 2025 (project 3195)? If yes, it comes off |
| 18, 92 | W Braker | Project 2888 lists a plain bike lane on 58% and 70%. Can it be protected while crews are there? |
| 45 | W Rundberg | Does project 3550 put a bikeway between Collinfield and Northgate? The path being built (1715) stops about 50 m short |
| 61 | Quicksilver | Going in with the 2026 resurfacing, or on hold (project 3290)? |
| 87 | City Park Rd | What is the posted limit? None on record for 76%. At 25 mph it is already calm |
| 93 | E Dean Keeton | Is the redesign (Transit Enhancement Project 23) funded through construction, with protected lanes? Posts will not fit as drawn |
| 97 | La Crosse | Is speed management 22B on hold or scheduled for 2026? |
| 105 | Balcones Woods | 183 North lists a plain bike lane on 59%. Is it in, and can posts be added? |
| 10 | W Dean Keeton | Same redesign as #93 |
| 3 | Tech Ridge at I-35 | Does the I-35 North work rebuild this approach? |
| 52 | Scotland Well | Two lanes or three? With two it is calm already. A traffic count would settle it |
| 58 | W Courtyard | Does the Loop 360 interchange project include a bikeway on Courtyard Dr? |
| 79 | Lyndhurst | Two bits at intersections, 204 cars a day. Does the Lakeline widening cover them? A $0.27M path is not justified |
| 102 | E 51st at Airport | Does the Red Line Trail work close this 30 m gap? |

Of the nine carried over from the first pass, only Hunters Trace has evidence strong enough to take it off now.

**Review of `corrections.py`**

Samples are random draws of 20 street names from each step (seed 20261226, streets with at least 0.05 mi).

| Step | Right | Wrong | Partly wrong | Cannot confirm |
|---|---|---|---|---|
| Funded match, 20 of 58 streets, 6.5 mi | 9 | 4 | 2 | 5 |
| Speed limit, 20 of 116 streets, 8.7 mi | 13 | 1 | 1 | 5 |

- **Funded, wrong:** Loop 360 (listed under two names), Vega Ave, W Riverside. By length that is 3.4 of 6.5 mi, nearly all Loop 360. "Cannot confirm" means the tracker says Active and no bond or state record backs it.
- **Speed, wrong:** Barbara Jordan and half of Tamarron have four lanes in the City street plan. The five unproven ones are calm at 30 mph only because the traffic count is missing or a stock 195. Across the whole step that is 18.1 of 46.6 mi.

| Problem in the code | Size | Start | Core | Core minus strikes |
|---|---|---|---|---|
| As shipped | | 60.60 | 70.75 | 69.96 |
| Studies, held and cancelled work counted as funded: Loop 360 #2278, Brodie #2294, YBC Trail #1724, Menchaca #2107, W William Cannon #2264 | 7.9 mi | 59.56 | 69.63 | 68.87 |
| Worse City limits computed (`stress_at_city_limit`) but never applied | 20.2 mi | 59.84 | 69.85 | 69.08 |
| Only the tracker layer is read. The City's completed and construction layer adds Burnet Rd (Burnet Ln to Ohlen) and the E William Cannon piece | 2.2 mi | 61.08 | 71.20 | 70.52 |
| Street endings not normalized (TRACE and TRCE, SKYWAY and SKWY, HOLLOW and HOLW) | 1.1 mi | 60.69 | 70.82 | 70.07 |
| **All four fixed** | | **59.39** | **69.25** | **68.66** |

The gain from the core stays near 10 points in every row (9.9 fully fixed, 9.3 after strikes). The start moves more than the gain does.

Smaller points:
- The $50,000 floor is applied per map unit, not per job as documented. River Place pays it three times and E Braker twice. About $0.1M too much on those two.
- The facility filter lets in "Bike Lane - Ramp to Sidewalk" (0.98 mi, all E 7th St). That is a ramp, not a bikeway.
- The match needs 3 of 5 points within 20 m, block by block. Long blocks beside a funded project can fall through, as W William Cannon did.
- A driveway or median link can enter the list as a project. Dropping unnamed links under 100 m would have removed 9 of the 12.

**Limits.** Records and map geometry only, no field visit. "Wrong" for Loop 360 means we found no funded project outside the interchanges, not that TxDOT has none. The samples count streets, not miles, so they do not give a citywide error rate by length. Money freed by the strikes is not re-spent. If the funded, calm and small artifact pieces are treated as open from the start and only the ramps stay closed, the start is 60.97 and the core minus strikes scores 70.38.

Scripts: `p2_*.py` in the scratch folder named above; also temporary.
