# One list for protected lanes and quiet streets

December 31, 2026. This ranks the [$40M lane list](README.md) and the [eleven quiet-street routes](greenways/README.md) against each other. Everything is modeled access, not observed riding.

## The answer

**Fund the first $15M of [`one_list.csv`](one_list.csv).** It would give about 13,000 more commuters an easy ride. The whole $39M lane list would give about 10,200.

| Spend | Projects | Lanes | Quiet routes | Miles | Benefit | More easy commuters | Easy commutes |
|---|---|---|---|---|---|---|---|
| Work under construction only | | | | | | | 25.1% |
| $5M | 22 | 21 | 1 | 9 | 14,842 | 8,082 | 31% |
| $10M | 32 | 29 | 3 | 17 | 19,953 | 10,468 | 33% |
| $15M | 49 | 46 | 3 | 25 | 24,671 | 13,010 | 35% |
| $25M | 75 | 70 | 5 | 35 | 30,442 | 15,919 | 38% |
| $40M | 98 | 90 | 8 | 58 | 36,457 | 18,440 | 40% |
| All, $67.8M | 155 | 144 | 11 | 93 | 40,991 | 20,478 | 41% |

- **Easy** means the ride feels no more than 30% longer than the most direct way, counting hills, turns, crossings and traffic.
- **Commuters** are the 127,703 whose trip is under five miles and starts and ends in Austin.
- **Benefit** is kilometers of easier riding per 100,000 commutes and 100,000 everyday trips. The list is ranked by benefit per dollar.
- Only finished bikeways and ones under construction count as built.
- Avenue F and Comal came off the quiet-street list on December 31, so they are gone here too. The first $29M did not change.

## Against the older lists

| | More easy commuters at $15M | At $40M | Benefit at $15M | At $40M |
|---|---|---|---|---|
| This list | 13,000 | 18,400 | 24,671 | 36,457 |
| Both reports, simply merged | 10,800 | 14,400 | 21,799 | 30,040 |
| The $40M lane list in its own order | 6,000 | 10,200 | 14,352 | 23,237 |
| Quiet routes alone | 4,500 | 4,600 (all, $15.6M) | 8,251 | 8,442 |

Two things explain the gain. Lanes and quiet routes each go where they do the most. And a fresh search added 24 stretches (7.6 miles, $13.8M) that neither report had, listed in [`one_list_added.csv`](one_list_added.csv).

**The comparison favors this list a little.** The $40M list was ranked by a stricter test, whether a trip has any calm route at all, so it was not built to win on this one.

## Where the quiet routes land

| Rank | Route | Money spent by then | Rankings with it in the first $20M (of 6) |
|---|---|---|---|
| 19 | East 5th | $4.7M | 6 |
| 25 | South 5th | $7.0M | 5 |
| 26 | Bluebonnet and Clawson | $8.2M | 6 |
| 69 | East 2nd | $22.7M | 3 |
| 74 | Woodhue | $24.5M | 3 |
| 90 | Northwest Hills to Jefferson | $33.6M | 1 |
| 92 | Medical Parkway to Woodrow | $34.5M | 2 |
| 95 | Wilson | $38.7M | 0 |
| 108 | Tisdale to Grover | $50.4M | 0 |
| 116 | Merriwood and Lunar | $53.2M | 0 |
| 118 | Monroe | $54.5M | 0 |

South 5th misses one: without car blocks it falls to about $22M in.

The six rankings are the main one and five that change one thing: no car blocks; quiet routes worth more and lanes less; lanes worth less; lanes at double the price; quiet routes at double the price. The order barely moves (rank correlation 0.91 to 0.97), and 44 projects costing $10.1M are in the first $20M every time.

## Bigger ideas

These are rough drafts from the same model. They pick street pieces freely and nobody has checked them street by street, so a real plan would cost more or do less. The test scripts are not in the repository.

**1. After the first $15M, finish one area.** Each row spends the amount shown inside one circle, 1.5 miles in radius, or on the next projects down the list. "Inside" is the share of commutes staying inside the circle that are easy.

| Area | Spend | Inside: after $15M, then with the area plan | More commuters citywide: area plan | Same money down the list |
|---|---|---|---|---|
| Downtown and UT | $9.8M | 33% to 69% | 7,800 | 2,600 |
| Central East | $12.8M | 43% to 80% | 6,500 | 3,400 |
| Inner South | $12.3M | 33% to 59% | 4,600 | 3,400 |
| Hyde Park to Mueller | $10.2M | 43% to 64% | 3,500 | 2,700 |
| Crestview | $11.1M | 51% to 82% | 2,000 | 2,800 |
| Riverside and Montopolis | $17.4M | 28% to 75% | 1,400 | 3,800 |
| South Austin | $12.1M | 15% to 51% | 1,300 | 3,300 |
| Rundberg | $14.0M | 47% to 72% | 800 | 3,400 |
| Govalle | $14.2M | 63% to 87% | 800 | 3,600 |
| Northwest | $12.1M | 27% to 80% | 700 | 3,400 |

Hyde Park to Mueller helps more commuters than the list would, but has less total benefit, because everyday trips gain less. Citywide figures use a 15% sample of trips.

**2. Try car blocks on South 5th first.** Five blocks, about $0.3M, give about 40% of the route's benefit and roughly 590 commuters. Blocks alone do much less on most other routes: 23% on East 5th, none on Wilson. Woodhue gets 49%. [`south_5th.md`](greenways/south_5th.md) now says where they go: seven half closures, or three to start. On [five other routes](greenways/five_streets.md), speed cushions should come first.

**3. Add lanes when the City repaves.** Paving plans for fiscal 2025 to 2027 cover about 30 miles of busy bike-plan streets that have no calm lane. The fiscal 2027 plan (October 2026 to September 2027, subject to change) includes most of the listed stretch of East Oltorf, West 12th from Colorado to North Lamar, Meadow Lake, half of Ridgeline and 0.3 miles of Tisdale to Grover. A [federal case study](https://www.fhwa.dot.gov/environment/bicycle_pedestrian/resources/atfft/case-study-zach.cfm) puts a bikeway built with resurfacing at about a tenth of the cost of one built alone. We read that only as a search extract.

**4. Plan around schools.** About 612,000 people live within 1.5 miles of one of 99 public elementary schools. We left out the ones Austin ISD closed.

| | Cost | Residents with an easy route to their nearest school | Schools where most neighbors have one |
|---|---|---|---|
| Today | | 38% | 34 |
| Both older reports, before two quiet routes came off | $58M | 44% | |
| School plan | $5.0M | 48% | |
| School plan | $15.7M | 55% | 53 |
| School plan | $41.6M | 65% | |

The $15.7M plan gives about a third as much total benefit as this list's first $15M, so it is a different goal, not a better version of this one.

**5. Two quiet routes across UT.** San Jacinto to Hemphill Park, and 21st Street, Clyde Littlefield and Manor: 3.6 miles, about $0.8M. They would help about 555 commuters today, or 290 once the first $15M is built. The university would have to agree.

**What did not pan out.** E-bikes left the share of easy commutes about the same in a cautious test (24.0% against 25.4%). Blocking through cars on every quiet street would cost about $527M.

## How the ranking works

1. Start with every project built. Drop the one that loses the least benefit per dollar. Repeat. The last ones left rank first. This keeps projects together that only work as a pair.
2. Put partners next to each other and tidy the order on a quarter of the trips.
3. Score each project at its turn, on every trip.

Touching stretches of one street became one project, so 142 stretches from the $40M list and 24 new ones make 144 lane projects. Streets or crossings that two projects share are paid for once.

## What is weak

- **Nobody has checked the new stretches on the ground.** We compared them and the top 18 projects with City records only. None shows a finished protected lane.
- **Many top projects are gaps of a few hundred feet.** If the map is wrong about one, its rank is wrong.
- **Car blocks are assumed to halve traffic.** The quiet routes depend on that.
- **Prices are typical costs per mile**, not estimates for each street.
- **Kramer Ln and Esperanza Crossing are left out.** They are on the $40M list, but the City's street file marks both as private inside the Domain.
- **About 15 miles are off the menu** because light rail or the I-35 project will rebuild them.

To rebuild: the steps are at the top of `src/atx_bike/greenways/together.py`.
