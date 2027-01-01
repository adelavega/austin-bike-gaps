# Combined Spending Plan: Protected Bike Lanes and Neighborhood Bikeways

*Updated December 2026. This analysis ranks the [$40M protected-lane priority list](README.md) and the [11 Neighborhood Bikeways](greenways/README.md) on a single cost-effectiveness scale. All figures measure modeled riding comfort and access rather than observed ridership.*

## Core Recommendation

**Prioritize the first $15M of [`one_list.csv`](one_list.csv)**—a mix of **46 targeted protected-lane gap closures** and **3 high-impact Neighborhood Bikeways** (East 5th, South 5th, and Bluebonnet/Clawson).

For $15M, this combined package gives roughly **13,000 additional Austin commuters** a comfortable, direct bike route—outperforming spending **$38.6M on protected lanes alone** (roughly 9,900 commuters on the same metric).

| Cumulative Budget | Total Projects | Protected Lanes | Neighborhood Bikeways | Miles | Comfort Gain Index | New Easy Commuters | Share of ≤ 5 mi Commutes |
|---|---:|---:|---:|---:|---:|---:|---:|
| Completed + under construction only | — | — | — | — | — | — | 25.1% |
| **$5M** | 22 | 21 | 1 | 9 | 14,842 | 8,082 | 31% |
| **$10M** | 32 | 29 | 3 | 17 | 19,953 | 10,468 | 33% |
| **$15M (Recommended Phase 1)** | 49 | 46 | 3 | 25 | 24,553 | 12,755 | 35% |
| **$25M** | 74 | 69 | 5 | 35 | 30,209 | 15,624 | 37% |
| **$40M** | 97 | 89 | 8 | 58 | 36,224 | 18,143 | 39% |
| **Full List ($67.6M)** | 154 | 143 | 11 | 92 | 40,754 | 20,183 | 41% |

### How This Metric Differs from the Bike Plan Evaluation

- **Trip scope:** This combined ranking evaluates all **127,703 Austin commutes under 5 miles** plus everyday neighborhood trips. By contrast, the main Bike Plan evaluation and the protected-lane-only $40M list score the **76,913 commutes under 3 miles** on a pass/fail calm-route test (LTS ≤ 2).
- **Comfortable ("easy") route definition:** A trip counts as easy when the perceived riding effort—accounting for hills, turns, unsignalized crossings, and traffic volume—is no more than **30% higher** than the shortest direct path.
- **Comfort Gain Index ("Benefit"):** Total kilometers of lower-stress riding gained per 100,000 commutes and 100,000 everyday trips. Projects are ordered by comfort gain per dollar spent.
- **Baseline:** Only completed bikeways and projects currently under construction count as built; projects listed only as "Active" in design or study are treated as open gaps.

---

## Comparison Against Single-Mode Lists

| Strategy | New Easy Commuters ($15M) | New Easy Commuters ($40M) | Comfort Index ($15M) | Comfort Index ($40M) |
|---|---:|---:|---:|---:|
| **Combined Priority Plan (`one_list.csv`)** | **12,800** | **18,100** | **24,553** | **36,224** |
| Protected lanes + Neighborhood Bikeways merged without new gaps | 10,800 | 14,400 | 21,799 | 30,040 |
| Protected-lane $40M list in its own order | 6,000 | 9,900 | 14,352 | 22,982 |
| Neighborhood Bikeways alone | 4,500 | 4,600 *(all 11 = $15.6M)* | 8,251 | 8,442 |

Two factors drive the improvement:
1. **Each tool works where it fits best:** Protected lanes close irreplaceable arterial bottlenecks (bridges, highway crossings, short commercial gaps), while Neighborhood Bikeways open long parallel residential corridors at a fraction of arterial construction cost.
2. **24 newly identified short gaps:** Re-running the search under the comfort-weighted model uncovered 24 additional high-return street gaps (7.6 miles, $13.8M), cataloged in [`one_list_added.csv`](one_list_added.csv).

*(Note: The comparison slightly favors this combined list because the earlier protected-lane-only $40M list was optimized for the pass/fail ≤ 3 mi metric rather than this comfort-weighted ≤ 5 mi metric.)*

---

## Where the 11 Neighborhood Bikeways Land

| Combined Rank | Neighborhood Bikeway | Cumulative Spend | Appears in First $20M Across 6 Sensitivity Tests |
|---:|---|---:|---:|
| 19 | East 5th | $4.7M | 6 of 6 |
| 25 | South 5th | $7.0M | 5 of 6 |
| 26 | Bluebonnet & Clawson | $8.2M | 6 of 6 |
| 68 | East 2nd | $22.5M | 3 of 6 |
| 73 | Woodhue | $24.3M | 3 of 6 |
| 90 | Medical Parkway to Woodrow | $31.6M | 2 of 6 |
| 91 | Northwest Hills to Jefferson | $34.3M | 1 of 6 |
| 94 | Wilson | $38.4M | 0 of 6 |
| 107 | Tisdale to Grover | $50.1M | 0 of 6 |
| 115 | Merriwood & Lunar | $52.9M | 0 of 6 |
| 117 | Monroe | $54.2M | 0 of 6 |

South 5th misses the top $20M in only one sensitivity test: if traffic diverters are omitted, it drops to roughly $22M down the list.

Across six sensitivity tests—the baseline model plus variants removing traffic diverters, favoring Neighborhood Bikeways, reducing protected-lane comfort, doubling protected-lane costs, and doubling Neighborhood Bikeway costs—the overall ordering stays highly consistent (Spearman rank correlation 0.91 to 0.97), and **44 projects totaling $10.1M appear in the first $20M under every single scenario**.

---

## Five Complementary Strategies Worth Considering

These exploratory scenarios use the same underlying network model to test broader policy ideas. Because they select candidate links automatically without street-by-street engineering review, real-world budgets and coverage would differ.

### 1. After the First $15M, Complete One Concentrated Area Network
Spending an additional ~$10M–$17M to finish a continuous network inside a single 1.5-mile-radius zone can unlock more citywide commuters than continuing down the citywide list in central Austin:

| Focus Area (1.5-mi radius) | Additional Spend | Easy Commutes Inside Area (After $15M → After Area Plan) | New Commuters Citywide (Area Plan) | Same Spend Down Citywide List |
|---|---:|---|---:|---:|
| Downtown & UT | $9.8M | 33% → 69% | 7,800 | 2,600 |
| Central East | $12.8M | 43% → 80% | 6,500 | 3,400 |
| Inner South | $12.3M | 33% → 59% | 4,600 | 3,400 |
| Hyde Park to Mueller | $10.2M | 43% → 64% | 3,500 | 2,700 |
| Crestview | $11.1M | 51% → 82% | 2,000 | 2,800 |
| Riverside & Montopolis | $17.4M | 28% → 75% | 1,400 | 3,800 |
| South Austin | $12.1M | 15% → 51% | 1,300 | 3,300 |
| Rundberg | $14.0M | 47% → 72% | 800 | 3,400 |
| Govalle | $14.2M | 63% → 87% | 800 | 3,600 |
| Northwest | $12.1M | 27% → 80% | 700 | 3,400 |

*(Citywide figures estimated on a 15% trip sample. Hyde Park to Mueller lifts commuter counts strongly, though everyday non-commute trips gain slightly less than continuing down the citywide list.)*

### 2. Pilot Traffic Diverters on South 5th First
Targeted traffic diverters (~$0.1M–$0.3M) deliver roughly 40% of the South 5th corridor's total benefit (~590 commuters) before full corridor reconstruction. Detailed block-by-block plans are available in [`greenways/south_5th.md`](greenways/south_5th.md) (recommending seven half closures, or a three-closure starter trial) and [`greenways/five_streets.md`](greenways/five_streets.md) (where speed cushions should come first on five other corridors).

### 3. Coordinate Bike Lanes with Scheduled Street Repaving
City resurfacing schedules for FY 2025–2027 cover roughly **30 miles** of high-stress Bike Plan streets that currently lack protected lanes. The FY 2027 paving plan (subject to change) overlaps major listed stretches of East Oltorf, West 12th (Colorado to North Lamar), Meadow Lake, Ridgeline, and 0.3 miles of Tisdale to Grover. Federal Highway Administration (FHWA) case studies indicate that installing bike facilities during scheduled resurfacing can cut standalone installation costs dramatically.

### 4. Safe Routes Around Public Elementary Schools
Roughly **612,000 residents** live within 1.5 miles of one of Austin's **99 open public elementary schools** (excluding closed AISD campuses):

| Scenario | Est. Cost | Residents with Easy Route to Nearest School | Schools Where > 50% of Neighbors Have an Easy Route |
|---|---:|---:|---:|
| Today | — | 38% | 34 |
| Combined older protected-lane + bikeway lists | $58M | 44% | — |
| School-focused plan (small) | $5.0M | 48% | — |
| School-focused plan (medium) | $15.7M | 55% | 53 |
| School-focused plan (large) | $41.6M | 65% | — |

A dedicated $15.7M school-access program delivers about one-third the citywide commute benefit of the main $15M list—making it a distinct community priority rather than a substitute for the commuter plan.

### 5. Partner with UT Austin on Two Campus Neighborhood Bikeways
Two university-adjacent corridors—**San Jacinto to Hemphill Park** and **21st Street / Clyde Littlefield / Manor** (3.6 miles, ~$0.8M)—would connect roughly **555 commuters** today (or ~290 after the first $15M is built), pending partnership with UT Austin.

*(Two other ideas tested did not move the needle: modeling e-bikes conservatively left easy-commute share nearly unchanged at 24.0% vs. 25.4%, and installing diverters on every residential street citywide would cost roughly $527M.)*

---

## Ranking Method & Key Limitations

### How the Combined Order Was Built
1. **Backward elimination (preserving linked pairs):** Start with all 154 candidate projects built, then iteratively drop whichever project reduces comfort gain per dollar the least. The last projects remaining rank first—preserving complementary pairs that only unlock trips when built together.
2. **Local sequence refinement:** Re-order adjacent complementary projects on a 25% trip sample so paired links appear consecutively.
3. **Full-sample scoring:** Score every project sequentially across all trips. Contiguous stretches of the same street are combined into single projects (141 segments from the $40M list plus 24 newly added segments form 143 protected-lane projects), and shared crossings or streets are budgeted only once.

### Limitations
- **Field verification needed:** All 24 newly added segments and the top 18 projects were checked against City records (none shows a completed protected lane), but none has been walked or inspected in the field.
- **Short gap sensitivity:** Several top-ranked items are gaps of a few hundred feet; if underlying map tags are inaccurate at one of those spots, its rank will shift.
- **Traffic-diverter assumption:** Citywide scoring assumes Neighborhood Bikeway diverters halve cut-through motor vehicle volume; actual reductions depend on block-level design (modeled in detail for South 5th and five additional corridors).
- **Planning-level costs:** Budgets reflect typical per-mile planning rates rather than project-specific engineering estimates.
- **Exclusions:** Private Domain streets (`Kramer Ln` and `Esperanza Crossing`) are excluded from `one_list.csv`, and ~18 miles slated for Project Connect light rail or I-35 reconstruction are omitted, including Guadalupe up to North Lamar and North Lamar from there to Crestview.

To rebuild the combined ranking from local pipeline data, follow the commands documented at the top of `src/atx_bike/greenways/together.py`.
