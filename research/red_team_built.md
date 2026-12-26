# Red team: are the $40M streets really stressful, unbuilt and unfunded?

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
