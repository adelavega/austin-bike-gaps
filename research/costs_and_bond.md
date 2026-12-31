# Unit costs and the 2028 bond calendar

Researched December 25, 2026.

How to read the sourcing:

- **Opened**: I read the City page, PDF or data layer myself.
- **Search extract**: the figure appeared in search results, but I could not open the page. Check it before publishing.
- **Derived**: my arithmetic or judgment from the figures cited. The City has not published this number.

`edims NNNNNN` means `https://services.austintexas.gov/edims/document.cfm?id=NNNNNN`.

## 1. Unit costs

All ranges rest on Austin figures. The low, central and high columns are my selection from the evidence below the table. Only some of the individual values are the City's own.

| Type | Low | Central | High | Unit | Dollar year | Main source for central | Confidence |
|---|---|---|---|---|---|---|---|
| (a) Quick-build protected lanes | $0.2M | $0.6M | $1.3M | mile of street | 2023 | City planning cost, 2023 Bicycle Plan data | Medium-high |
| (a) Concrete-curb protected lanes | $0.5M | $1.0M | $1.8M | mile of street | 2026 | Derived: quick-build plus curb on both sides at edims 487514 prices | Medium-low |
| (a) Retrofit, flex posts only | $2 | $7.50 | $7.50 | foot, one side | 2026 | edims 487514 | High |
| (a) Retrofit, concrete curb only | $30 | $37.50 | $45 | foot, one side | 2026 | edims 487514 (central is the midpoint) | High |
| (b) Shared-use path along an arterial | $4.0M | $4.7M | $7.0M | mile of street | 2026 | Yager Lane, edims 472157 | Medium |
| (b) Full arterial rebuild with paths | $10M | $18M | $21M | mile of street | 2025 | Burnet Road contract, edims 454715 | Low |
| (c) Urban trail, all-in | $4M | $10M | $40M | mile | 2023 | 2023 Urban Trails Plan | High for the average, low for any one trail |
| (d) Neighborhood bikeway | $0.2M | $0.6M | $0.9M | mile of street | 2023 | City planning cost, 2023 Bicycle Plan data | Medium |
| (e) Pedestrian hybrid beacon (PHB) | $190k | $300k | $480k | each | 2023 | City planning cost, 2023 Bicycle Plan data | Medium-high |
| (e) Full traffic signal | $500k | $650k | $1.0M | each | 2023 | Range from the 2023 sidewalk plan; central is a judgment | Medium |
| (f) Refuge island | $20k | $40k | $50k | each | 2023 | 2023 sidewalk plan (central is the midpoint of $30k-$50k) | Medium |
| (g) Bike-ped bridge over a creek | $2.0M | $4.6M | $6.0M | each | 2025 | MoKan Phase 5 bond allocation, edims 483646 | Medium-low |
| (g) Same, by length | $4,200 | $15,600 | $26,400 | foot of span | 2025 | MoKan Phase 5 contract, edims 458865 | Medium-low |
| (g) Bike-ped crossing of a highway or river | $4.5M | $14.5M | $25M | each | 2017 for central | MoPac bike bridges (search extract) | Low |

**Corrected after an independent fact check (`red_team_facts.md`):** use about **$575,000** for a beacon, not $300,000 (City Auditor, May 2026, edims 473583, a copy marked draft). The side path price is probably low: about $6M a mile, range $4M to $9M, fits recent projects better. Full rebuilds run $18M to $26M a mile. The quick-build price holds. The dollar packages use the prices in the table, not these.

Three cautions for the model:

1. **Dollar years are mixed.** Convert to one year before comparing. A federal statistics page says highway construction costs rose 63% from fiscal 2021 to 2025, and slowed to 0.6% most recently (search extract, [BTS](https://www.bts.gov/explore-topics-and-geography/topics/transportation-and-economy/increases-highway-construction-0)). The MoPac figure is in 2017 dollars and would cost much more today.
2. **Scopes are mixed.** The trail average includes design, land and permits. Contract prices do not.
3. **Use one bridge row, not both.** They describe the same thing in different units.

### Evidence by type

**City planning costs.** The City's [2023 Bicycle Plan data layer](https://services.arcgis.com/0L95CJ0VTaxqcmED/arcgis/rest/services/2023_Bicycle_Plan_Final_Draft/FeatureServer/0) carries a cost field, `PlanningUnitCost_PerMiOrEa` (opened):

| Facility | City planning cost |
|---|---|
| Protected lanes, buffered lanes and neighborhood bikeways | $600,000 per mile |
| Shared-use path, urban trail or wide sidewalk | $4,000,000 per mile |
| Dual trail or low-water crossing | $8,000,000 per mile |
| Bridge, tunnel or grade-separated crossing | $22,000,000 per mile |
| PHB | $300,000 each |
| Refuge island | $30,000 each |

These agree with the plan's published totals. The plan puts lanes and neighborhood bikeways at 74% of mileage and $370 million, about $0.63M per mile. It puts trails and shared-use paths at 23% of mileage and $783 million, about $4.3M per mile.

**(a) Protected lanes**

- Flex posts are "~$7.50/ft for contract and $2/ft for in-house". "Concrete barrier curb has been $30 - 45/ft". The fall 2025 Loyola Lane pilot came in at $45, and the City's target is $10 (edims 487514, opened).
- Curb on both sides therefore costs about $317,000 to $475,000 per mile (derived). A two-way lane on one side needs half that.
- The City spent "approximately $5.2 million" on 21,000 flex posts across 82 miles of protected lanes, about $63,000 per mile for the posts (edims 472157, opened).
- Low: Rutland and Rundberg was a "$0.5 million project" (edims 472157). The City tracker shows 2.44 miles on Rutland, so about $0.2M per mile. I could not confirm that the two cover the same extent.
- High: the Barton Springs Road pilot was an "$800 thousand project" (edims 472157) over 0.60 miles in the tracker, about $1.3M per mile.
- Shoal Creek Boulevard was estimated at $3-4 million (search extract, [KUT, 2019](https://www.kut.org/austin/2019-06-18/shoal-creek-boulevard-getting-protected-bike-lanes-despite-neighborhood-opposition)). At 5.59 tracker miles, that is $0.54M-$0.72M per mile, close to the City's $600,000.
- None of these figures shows whether repaving is included. A federal case study says a bikeway built with resurfacing cost "a tenth" of a standalone one (search extract, [FHWA](https://www.fhwa.dot.gov/environment/bicycle_pedestrian/resources/atfft/case-study-zach.cfm)).

**(b) Arterial paths and rebuilds**

- Yager Lane was a "$4.7 million project" (edims 472157, opened) over 0.96 tracker miles, about $4.9M per mile. A City fact sheet, now offline, called it one mile.
- Stassney Lane, Burleson to Teri, was a $7,259,967.50 contract in 2022 (search extract). At 1.34 tracker miles, that is about $5.4M per mile. The $7M high adds about 30% for inflation, which is my assumption.
- Burnet Road, US 183 to Bright Verde Way, was an $18,833,099 contract, not to exceed $20,716,409, for "over one mile" (edims 454715, opened). It covers paths on both sides plus pavement, signals and drainage. The $10M low is my assumption.
- Rebuild prices are road costs. Charging them entirely to bikes would overstate the cost of the bike link.

**(c) Urban trails**

- The [2023 Urban Trails Plan](https://www.austintexas.gov/transportation-public-works/urban-trails-plan) says "average estimated trail cost of $10 million per mile (2023 dollars, which includes but is not limited to design, right-of-way acquisition, permitting, and construction)". It adds that "current project costs range from $4 million to $40 million per mile" (opened).
- The Bicycle Plan uses $4M for the same kind of facility and says trails are "currently $3-6 million a mile". **The two City plans disagree by a factor of 2.5.** I use $10M because it states what it includes.
- Northern Walnut Creek Trail, Springdale, had an $8,699,656 low bid for 3.78 miles, or $2.3M per mile for construction only (edims 486198, opened).
- Country Club Creek Trail was $5,288,591 for about 3,150 feet, or $8.9M per mile, including streambank work (edims 434618, opened).

**(d) Neighborhood bikeways**

- North University-Heritage-Rosedale was allocated $580,000 of 2020 bond money and had spent $476,191 by September 30, 2026 (edims 483646, opened). At 2.76 tracker miles, that is about $0.21M per mile.
- That covers the bond share only, and the report still lists the project as in construction. The $0.9M high is my assumption (central plus 50%).

**(e) PHBs and signals**

- The [2023 Sidewalks, Crossings and Shared Streets Plan](https://www.austintexas.gov/transportation-public-works/sidewalks-crossings-and-shared-streets-plan) says "Signals can cost between $500,000 and $1 million and PHBs can cost between $190,000 and $230,000" (opened). The Bicycle Plan data uses $300,000 per PHB.
- State accessibility filings list estimates of $478,764 for a PHB at [Slaughter and Vinemont](https://www.tdlr.texas.gov/TABS/Search/Print/TABS2021020470) (2021), $300,000 at 55th and Airport, and $500,000 for two on North Lamar (all search extracts).
- East Riverside signals cost $4.3 million. Seven are listed complete, about $0.61M each (edims 465200, opened; the division is mine).

**(f) Refuge islands.** The sidewalk plan gives "$30,000–$50,000" in one place and "$20,000 and $50,000" in another. The Bicycle Plan data uses $30,000.

**(g) Bridges**

- MoKan Phase 5 over Boggy Creek has a $3,421,877 contract, not to exceed $3,764,065 (edims 458865, opened). It covers a 220-foot bridge and about 300 feet of trail (edims 486889, opened). Its 2020 bond allocation is $4,648,524 (edims 483646). News reports put the total at $5.3-5.8 million (search extract).
- **The City's planning cost understates short bridges.** $22M per mile is about $4,200 per foot. MoKan's contract works out to about $15,600 per foot, nearly four times as much. My per-foot figures charge the short trail section to the bridge.
- The sidewalk plan gives grade-separated crossings a range of "$2 million–$20 million".
- The Longhorn Dam "Wishbone" bridge and underpass contract was $20,746,578, not to exceed $22,821,236 (edims 426521, opened). The reported total is $25 million (search extract).
- The MoPac bike bridges over Barton Creek and Loop 360 cost $14.5 million (search extract, [Statesman, 2017](https://www.statesman.com/story/lifestyle/2017/12/19/remember-the-145-million-bike-bridge-peopleforbikes-named-it-one-of-countrys-best-bikeways/10192215007/)).
- The $4.5M low is a 2025 City estimate for the Shoal Creek underpass at RM 2222 (search extract).

**National figures, for comparison only.** A 2013 University of North Carolina study gives a median of $51,460 for a PHB and $10,460 for a median island (search extract, [UNC](https://www.pedbikeinfo.org/downloads/Countermeasure%20Costs_Report_Nov2013.pdf)). Both are far below Austin's figures, so I did not use them.

## 2. Totals and pace

**Full network.** The [2023 Bicycle Plan](https://www.austintexas.gov/transportation-public-works/austin-bicycle-plan) says "the cost of the approximately 800 miles of remaining unfunded network has a planning level cost of $1.15 billion". That is in addition to Urban Trails and to portions funded by others. The Urban Trails Plan asks for another $860 million for its next Tier 1 trails. Both date from 2023.

**Miles complete.** The City's [live tracker](https://services.arcgis.com/0L95CJ0VTaxqcmED/arcgis/rest/services/All_Ages_and_Abilities_Bicycle_Network_(Moped)/FeatureServer/1) showed 401 miles complete on December 25, 2026, with 61 in construction, 261 active and 772 potential. The plan's goals are 380 miles by the end of 2026, 480 by 2029 and 660 by 2033, so the City has met its 2026 goal.

**Miles per year.** I summed the tracker by completion date:

| 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 to date |
|---|---|---|---|---|---|---|---|---|---|---|
| 14.7 | 13.1 | 16.7 | 19.3 | 27.2 | 43.7 | 32.9 | 30.7 | 36.2 | 28.6 | 34.1 |

The 2021-2026 average is about 34 miles a year. The plan calls for 35 a year through 2026 and 40 a year from 2027. These totals include miles built by TxDOT, the toll authority and private developers, so bond money alone did not produce them.

**What past bonds gave:**

| Program | 2016 ($720M mobility) | 2018 ($160M transportation) | 2020 ($460M) |
|---|---|---|---|
| Bikeways | $20M | no separate line | $40M |
| Urban Trails | $26M | $3M | $80M |
| Sidewalks | $37.5M | $20M | $80M |
| Vision Zero | $15M | $15M | $65M |
| Safe Routes to School | $27.5M | no separate line | $20M |

Sources: edims 471063, 486866 and 486889 (opened). The 2016 bond also put $482 million into corridors, some of which built bike facilities.

## 3. The 2028 bond

**What Council decided.** Resolution 20261008-036 passed on consent, 11-0, on October 8, 2026 ([resolution](https://services.austintexas.gov/edims/document.cfm?id=483392), [minutes](https://services.austintexas.gov/edims/document.cfm?id=483851), both opened). It directs the City Manager to return to a six-year bond cycle that "will begin with a FY2028 omnibus bond proposal" and continue in FY2034.

- **It is an omnibus bond.** Transportation would compete with parks, housing, libraries, public safety and watershed projects.
- **It does not call an election or set an amount.**
- **The date is ambiguous.** The agenda item says "beginning in Fiscal Year 2027-2028", which ends September 30, 2028. A July 2026 staff memo refers to November 2028 (edims 478366). An election that November would fall in the next fiscal year.

**Calendar**

| When | What | Status |
|---|---|---|
| January 2027 | Next quarterly bond report | Announced (edims 486866) |
| March 2027 | Bond dashboard, phase 2 | Announced (edims 486866) |
| Spring 2027 | "Initiate development of the proposed 2028 Bond Program" | Announced (edims 486866) |
| Not announced | Task force, project call, public idea form | Nothing found |
| By August 21, 2028 | Council orders the election, if it is held November 7, 2028 | Derived from the 78-day rule |

**Task force and nominations.** I found no 2028 task force and no nomination window. The 2026 process is the best guide (edims 473808 and [City page](https://www.austintexas.gov/capital-delivery/2026-bond-development), opened):

1. June 2024: departments were asked for projects. This came first, before any public step.
2. August 2024: Council created a 22-member Bond Election Advisory Task Force (search extract for size and date).
3. January-July 2025: staff scored projects.
4. May 2025: the public "Program & Project Idea Submission Form" opened.
5. January 2026: staff draft. May 2026: task force recommendation. August 2026: Council ordered the election.

Staff say they want to "Streamline the Bond Development Timeline" and "Shorten" the task force's role next time (edims 486866). **The useful window is therefore probably spring and summer 2027, with department staff, before any task force sits.** That is my inference.

**Programs, not projects.** Past mobility bonds funded programs such as Bikeways, and staff then chose projects from plan rankings. Both the Urban Transportation Commission and the Bicycle Advisory Council want that to continue. Changing how links are ranked may matter as much as getting one named on a ballot.

**The 2026 bond had no transportation.** Voters approved $295 million for parks and libraries on November 3, 2026. The Bikeways amounts proposed along the way are realistic budget scenarios:

| Proposal | Bikeways |
|---|---|
| Department request | $40M |
| Urban Transportation Commission | $28M-$30M (its text and table differ) |
| Staff draft and task force | $15M |
| Staff alternative | $12M |
| Task force alternative | $9M |

At $0.6M a mile, $15M buys about 25 miles and $40M about 67 (derived).

**Debt capacity.** Staff said a $390 million bond in 2026 "would reduce available bonding capacity for 2028 from approximately $1 billion to approximately $500 million" (edims 478366, opened). The bond that passed was smaller. I found no updated figure. The same resolution that set the six-year cycle says City policy times elections so that about two years of authorized but unissued bonds remain. The City expects the 2020 Bikeways money to be 90% spent in 2028 (edims 486866).

**Money left from 2020,** as of September 16, 2026 (edims 486866, opened):

| Program | Total | Not yet obligated | Spent |
|---|---|---|---|
| Bikeways | $40M | $7M | $27M |
| Vision Zero | $65M | $15M | $44M |
| Urban Trails | $80M | $23M | $40M |
| Sidewalks | $80M | $4M | $70M |
| Safe Routes to School | $20M | $2M | $16M |
| All 2020 programs | $460M | $122M | $274M |

- **"Not obligated" does not mean available.** The April 2026 bikeways briefing says "Funding is fully committed", with spending expected through 2027 (edims 472157, opened).
- Across the $305 million in local mobility programs, $29 million is unobligated and another $21 million is held as grant match (edims 486889, opened).
- The slide gives Vision Zero as 48% spent, but $44M of $65M is 68%. This looks like a City error.

**Interim money.** On August 12, 2026, Council voted 9-2 to add $32 million for sidewalks, trails, bikeways, Vision Zero and similar programs, through certificates of obligation or other funding (edims 486842, opened). These are the nearest dollars, and the split by program is not published.

**The three documents I was asked to check**

| edims id | What it is | Useful for |
|---|---|---|
| 486866 | "Bond Programs Update", Mobility Committee, December 10, 2026 | Bond balances and the 2028 timeline |
| 484994 | "City of Austin Mobility Report November 2026" | Nothing here: no bond balances, bike network miles or costs |
| 486746 | "2027-2028 State Legislative Priorities: Revised", December 2, 2026 | One line supporting state money for active transportation |

## 4. "Scenario 3"

**The City has not published what Scenario 3 is, as far as I could find.** The May 2026 layer, [`AAAPrioritization_Unfunded_20260507b_Moped`](https://services.arcgis.com/0L95CJ0VTaxqcmED/arcgis/rest/services/AAA_Bicycle_Priority_Network_Prioritization/FeatureServer/53), has one data field, `Scenario_3_score`, and a blank description. It scores 1,429 segments from 2.95 to 58.68. I found no weights and no account of scenarios 1 and 2.

**The closest published model** is the 2023 Bicycle Plan's 400-point system, shown to the Bicycle Advisory Council in April 2026 (edims 472157, opened):

| Group | Points | Largest items |
|---|---|---|
| Connectivity and safety | 140 | Fills gaps in the network 80; crosses major barriers 40; street level 20 |
| Equity | 100 | Five factors at 20 each |
| Destinations and travel demand | 80 | Near high-capacity transit 20; eight others at 5 or 10 |
| Cost | 80 | Cost per mile |

The plan calls the model "a living framework", so the May 2026 weights may differ.

**Does it look at connections?** Partly.

- Each project gets its own score.
- The 80-point gap factor does consider the network already built around a project.
- I found nothing that scores unbuilt projects **together**, such as two links that only work as a pair.
- The plan lists "routing an analysis that responds to connectivity and barriers rather than crow flies" as a future improvement. That implies the model used straight-line distance.
- Crash history is left out on purpose. The plan says "Crashes are not used because they are not a reliable indicator of unsafe conditions" where people avoid riding.

So an analysis that routes real trips and tests packages of links would add something the published method lacks. Because Scenario 3 is undocumented, describe this as a gap in the *published* method, not in Scenario 3 itself.

## Could not confirm

**Bond**

- Any 2028 task force, nomination window, bond size, transportation share or election date
- Debt capacity after the $295 million bond
- How the $32 million splits by program
- How much "unobligated" 2020 money is free of commitments

**Scenario 3**

- Its definition and weights, what scenarios 1 and 2 were, and whether it scores combinations

**Costs**

- What quick-build lanes cost apart from repaving
- The actual cost of Teri Road, which the plan names as a quality benchmark
- Whether the $0.5 million Rutland and Rundberg project matches the 2.44 miles I divided by
- The full cost of a neighborhood bikeway, beyond the bond share
- The final cost of recent PHBs and refuge islands (the state filings are estimates)
- Any recent bike-ped bridge over an Austin highway. The planned I-35 crossings have no published cost I could find.

**Pages I could not open**

- Some secondary references (news articles, FHWA/BTS/UNC summaries, and TDLR accessibility filings) were verified from published summary extracts rather than full source PDFs; City of Austin EDIMS documents and bond allocations were verified directly.
- Historical City pages (Yager Lane fact sheet and 2016/2018/2020 bond overview pages) have since been retired from austintexas.gov.
