# Fact check of eight claims

Checked December 26, 2026. All web pages were opened that day unless marked "search extract". City documents are at `https://services.austintexas.gov/edims/document.cfm?id=` plus the number shown.

## Findings

| # | Claim | Verdict |
|---|---|---|
| 5 | Unit prices | **Corrected.** Beacon price is about half the current City estimate. Side path and rebuild prices look low. |
| 8 | MetroBike | **Corrected.** The -8% belongs to pairs *without* a calm route. |
| 7 | Safety, -13% | **Reproduces, but misleading.** Confirmed-injury crashes did not fall. The range is too narrow. |
| 1 | SB 441 | **Bill reading confirmed. The 19% to 51% needs a new label and a wider low end.** |
| 6 | Pace, about 2054 | **Arithmetic confirmed. Give a range, about 2054 to 2059.** |
| 3 | 2020 bond balances | **Confirmed, but misleading alone.** Staff call the bikeway money fully committed. |
| 4 | $1.15B for about 800 miles | **Confirmed.** It leaves out the Urban Trails Network. |
| 2 | 2028 bond | **Confirmed.** No size or election date is set. |

## Corrections

### 5. Unit prices

- **Pedestrian hybrid beacon: use about $575,000, not $300,000 (92% higher, and above our $480,000 high).** City Auditor, "Pedestrian Safety", May 2026, Exhibit 4 (edims 473583): "Pedestrian Hybrid Beacons $575,000", with the note "Vision Zero staff provided an estimated individual cost per treatment as of 2026". The copy is marked DRAFT. The same table gives $60,000 for a crossing island (ours is $40,000) and $100,000 for a rapid flashing beacon.
  - Evidence the other way: state filings put two North Lamar beacons at $500,000 together (search extract). The 2023 sidewalk plan said $190,000 to $230,000.
  - Knock-on: `crossings.md` lines 11 and 80 use $300,000. Its 25 crossings would cost about $14.4M, not $7.5M.
- **Side path, $4.7M a mile: probably low. Suggest about $6M, range $4M to $9M (my judgment).** Our figure rests on Yager Lane, "The $4.7 million project" (edims 472157), finished in 2023. Airport Boulevard from MLK to the MoKan bridge has $11,361,865 allocated (edims 483646, September 30, 2026) for about 1.33 miles, or $8.5M a mile. Stassney was about $5.4M a mile (search extract). Not shown to be 50% off on average.
- **Full rebuild with paths, $18M a mile: a low-end figure.** Burnet Road allocations (edims 483646) work out to $18M, $23M and $26M a mile for three segments. South Lamar is $24,996,956, up to $27,496,652, for "one and a half miles" (edims 486201, December 3, 2026), or $17M to $18M a mile. These jobs include drainage and other work.
- **Urban trail, $10M a mile: fine as a program average, poor for one project.** The Urban Trails Plan says "an average estimated trail cost of $10 million per mile (2023 dollars...)", including design and land. Northern Walnut Creek is $8,699,656, up to $9,569,621, for 3.78 miles (edims 486198, December 3, 2026), or about $2.3M to $2.5M a mile for construction alone.
- **Quick-build lane, $0.6M a mile: holds.** Bicycle Plan totals imply about $0.62M. That total includes some concrete intersections.

### 8. MetroBike

- In the code, the flag is 1 when the calm route is at least 1.30 times the direct one. So -8% (-26 to +14) describes pairs **without** a calm route, off campus. I refit it with my own code: -9% (-27 to +13). Flipped, pairs **with** a calm route had about 9% more trips (-12 to +35). Neither is distinguishable from zero.
- That is a subset. The main result, all pairs, was +24% (-32 to +127) for pairs without a calm route.
- The 7% is inferred from trip times, not GPS. The standard error is 8 points, so the range is about 0% to 23%.
- It covers current riders only, nearly all on e-bikes since mid-2024. People kept away by traffic are not in the data.

> Better: Trip times suggest most current MetroBike riders take the direct street even when a calmer route exists (about 7% detour, plausibly 0% to 23%). Off campus, station pairs without a calm route had 8% fewer trips, which is within the noise (-26% to +14%). This says little about people who do not ride today.

### 7. Safety

- The figure reproduces: 865 to 757 injury crashes on treated streets, 2,152 to 2,021 on comparison streets, -13% (-26 to +2).
- **The range is too narrow.** Comparison streets are reused, and the published range ignores that. Resampling both groups gives **-30% to +8%**.
- **The drop is only in "possible injury" crashes** (-32%). Without them, treated streets went from 442 to 445 crashes: **+3% (-15 to +22)**.
- **The baseline matters.** Against the 12 months just before completion, which include construction, the change is +2% (-15 to +20). The raw ratio was already falling before completion, but a formal test found no clear earlier trend (+4%, -14 to +25).
- The pandemic does not explain it. Dropping 2021 gives -20% (-33 to -4).
- The City says 2020 bond projects are "associated with" a "35% reduction in total crashes" and a "41% reduction in serious injury/fatal crashes" (edims 486889, December 10, 2026). The slide shows no comparison group.

> Better: On 56 finished corridors, reported injury crashes fell about 13% more than on similar streets, but the data cannot rule out no change (-30% to +8%). The drop was only in "possible injury" crashes. Crashes with a confirmed injury did not fall.

### 1. SB 441

**The bill** ([text](https://capitol.texas.gov/tlodocs/90R/billtext/html/SB00441I.htm)). Filed November 19, 2026, with no later action. No companion, and no similar bill among those filed by December 26.

- It covers a project that "reallocates existing vehicular roadway space, including a turn lane, to another use, including a bike lane", or "narrows existing marked lanes on a roadway to reallocate roadway space for a use other than the creation of an additional general purpose lane".
- "A local governmental entity may not implement a roadway project described by Section 472.052 on a roadway maintained by the entity." State-maintained roads are outside it.
- There is no exemption for safety, low traffic, federal money, voter-approved bonds or projects under way.
- The penalty is loss of state housing department aid through the end of the next fiscal year, or until a successful appeal. There is no fine.
- It takes effect at once with two-thirds of each house, otherwise September 1, 2027.
- Our write-up omits: Section 472.054 (project materials must carry TxDOT complaint contacts), and the change to home-rule cities' "exclusive" control of streets.

**The estimate.** It reproduces: 67.8 to 181.4 miles, 19% to 51%. Three cautions:

1. **The base is 355 miles of high-stress street, not all unfunded miles** (about 534 inside Austin).
2. **Lane-width assumptions move the low end more than the law does.** Tight lanes give 2%, wide lanes 25%. The top stays near 51%.
3. **It assumes in-street designs.** Paths behind the curb everywhere would leave about 0% to 1% affected.

How other readings of the bill move 19% / 51%:

| Reading | Low / high | Direction |
|---|---|---|
| Parking and shoulders count as "vehicular roadway space" | 21 / 51 | up |
| They do not count | 19 / 49 | down |
| Centerline-only streets lack "clearly marked lanes" | 17 / 45 | down |
| Only lane removal counts (text does not support this) | 13 / 51 | down |
| City builds a path where no in-street design fits | 19 / 40 | down |
| City removes a lane where nothing else fits | 31 / 51 | up |
| Adding posts to an existing bike lane counts as narrowing | 23 / 52 | up |
| Paths with unknown right-of-way count as unclear | 19 / 53 | up |
| State roads are covered too | 21 / 59 | up |

> Better: As filed, SB 441 bars Texas cities from removing or narrowing marked traffic lanes for bike lanes on streets they maintain. If Austin built the plan as in-street lanes, we estimate it would stop about a fifth of the 355 miles of high-stress street (2% to 25%, depending on lane widths), and up to half if every unclear case went against the City. Paths behind the curb and state-maintained roads are not covered.

**Also filed:** [HB 841](https://capitol.texas.gov/tlodocs/90R/billtext/html/HB00841I.htm) would require "at least 60 percent of the voters" to approve general obligation bonds from September 1, 2027. That bears directly on a 2028 bond. For scale: Austin's $720 million mobility bond passed with 59.1% in 2016 ([Ballotpedia](https://ballotpedia.org/Austin,_Texas,_Bond_Election_(November_2016))), which would have failed this test. The $460 million bond passed with 67.05% in 2020 ([Ballotpedia](https://ballotpedia.org/Austin,_Texas,_Proposition_B,_Transportation_Bond_Issue_(November_2020))). HB 841 was filed November 9, 2026, with no later action.

### 6. Delivery pace

- The arithmetic holds: 28.5 miles a year in 2021-25, 768 miles left, 2054. A separate mileage method gave 2053 to 2054.
- The 2023-25 pace (about 25 a year) gives 2057 to 2059. The 2022-26 pace gives about 2056. Counting every facility the City counts gives about 2059.
- Wider scenarios: 2042 if growth continues, 2046 at the City's 40 miles a year, 2083 at the 2016-20 pace. So 2054 is not "the optimistic end".
- 2021 includes the 3.1-mile Veloway and 2.75 miles of pandemic "Healthy Streets". Without them the answer is about 2055.
- City view: "On-track with council adopted targets", "394 miles complete", "40 miles to be added each year" (edims 487514, October 20, 2026).

> Better: At the pace of recent years, the rest of the network would be finished in the mid-to-late 2050s (about 2054 to 2059).

## Confirmed

- **3. Bond balances.** Edims 486866, slide 6, as of September 16, 2026: Bikeways $40M, $33M obligated, $7M not. Vision Zero $65M, $50M, $15M. But the April 21, 2026 briefing (edims 472157) says "Funding is fully committed and expected to be spent by the end of 2027". Say: "About $7M of the $40M was not yet under contract in September 2026, but staff say it is already committed to projects."
- **4. $1.15B.** The [Bicycle Plan](https://www.austintexas.gov/transportation-public-works/austin-bicycle-plan) says: "Excluding the Urban Trails Network and portions funded by other entities, the cost of the approximately 800 miles of remaining unfunded network has a planning level cost of $1.15 billion." It is a 2023 plan. The Urban Trails Plan asks another $860M for its next phase, so $1.15B is not the whole cost.
- **2. 2028 bond.** Resolution 20261008-036 (edims 483392): the "six-year bond cycle will begin with a FY2028 omnibus bond proposal that will adequately account for" transportation, parks, housing and more. Passed October 8, 2026, 11-0 (edims 483851, item 36). Staff plan to start in "Spring 2027" (edims 486866, slide 10). It directs staff and does not call an election. The fiscal year ends September 30, 2028, while a staff memo (edims 478366) refers to November 2028.

## Limits

- The proxy refused txdot.gov, tdlr.texas.gov, bts.gov and speakupaustin.org. I could not open an official construction cost index or the state project filings, so I give no inflation rate.
- Costs per mile are my division of a budget or contract by length. Allocations can change, and scopes differ.
- Mileage affected by SB 441 is modeled from street widths, not measured. This is not legal advice.
- Crash counts are observed. The comparison with similar streets is a model.

## Reproduce

Scripts are scratch only, in `/tmp/claude-0/s/513774818725/scratchpad/red_facts/`: `sb1.py`, `sb2.py` and `sb_readings.csv` (claim 1), `pace.py` (6), `safe.py` and `event.py` (7), `mb.py` (8). Downloaded sources are in `web/`. Run with the repo's `.venv/bin/python`.
