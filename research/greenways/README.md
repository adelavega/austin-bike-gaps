# Austin's best quiet-street bikeways

December 31, 2026. This is the current answer on greenways. Everything is modeled access, not observed riding.

## The answer

**Eleven routes make the list: 26 miles, $15.6M. Start with South 5th, from Barton Springs to Banister.** It would help about 1,260 commuters, far more than any other route, and both big streets on it have signals. What it lacks is car blocks.

**Austin needs more routes built the way Vancouver builds them.** Vancouver's bikeways have 1.7 places a mile where bikes can go on and cars cannot, and a signal at 95% of big-street crossings. Every route here is planned that way: about two car blocks a mile, and a signal or beacon at every big street.

**South 5th now has a detailed plan.** [`south_5th.md`](south_5th.md) shows it carries more cars than NACTO allows on a shared street, and that seven half closures would bring all 2.7 miles within the daily limit without closing a street. Three of them, all on South 5th, would get most of the way for about $0.1M. It tests twelve plans, including nine full filters and a Comox-style one-way. The table below still uses the earlier five car blocks, which cost about the same as the seven.

**Five more have detailed plans.** [`five_streets.md`](five_streets.md) covers Tisdale to Grover, Bluebonnet and Clawson, Wilson, Woodhue, and Merriwood and Lunar. Speed cushions do most of the work there. Six half closures and two short lanes do the rest, and no street is closed.

**Two routes came off on December 31.** Avenue F already works as a shared street and has other bike routes close by. Comal is reported to belong to UT now. We found no public record for either point, so check them before relying on this.

**They add to protected lanes on big streets. They do not replace them.** The same money spent on the first [$40M lane list](../README.md) gives 1.8 times the total benefit.

**Where they rank against lanes.** [`one_list.md`](../one_list.md) puts these routes and the lanes in one list. East 5th, South 5th, and Bluebonnet and Clawson make the first $15M.

**What counts as built.** Only finished bikeways and ones under construction. The City's tracker also calls projects "active", from a first study to a finished design. Those count as unbuilt here, and no route leans on one.

| | Route | From and to | Miles (to build) | Car blocks | Cost | More easy commuters | Benefit | Bikeway today |
|---|---|---|---|---|---|---|---|---|
| 1 | South 5th | Barton Springs Rd to Banister Ln | 2.7 (2.7) | 5 | $1.95M | 1,260 | 2,535 | 0% |
| 2 | Northwest Hills to Jefferson | N Hills Dr at E Hill Dr to Gaston Ave at Wooldridge Dr | 4.9 (2.4) | 5 | $2.70M | 790 | 1,396 | 50% |
| 3 | Tisdale to Grover | US 183 at Fairfield Dr to N Lamar Blvd at Houston St | 3.2 (2.8) | 6 | $2.59M | 430 | 667 | 13% |
| 4 | Bluebonnet and Clawson | Collier St at Kinney Ave to Saint Elmo Cir | 3.0 (1.6) | 3 | $1.14M | 400 | 987 | 47% |
| 5 | East 2nd | Waller St to Pleasant Valley Rd | 1.3 (1.3) | 3 | $0.92M | 340 | 612 | 0% |
| 6 | East 5th | Chicon St to Pleasant Valley Rd | 0.8 (0.6) | 1 | $0.40M | 300 | 638 | 34% |
| 7 | Wilson | S Lamar Blvd at Evergreen Ave to S Congress Ave at Coleman St | 2.0 (1.6) | 3 | $2.23M | 230 | 440 | 37% |
| 8 | Monroe | S Lamar Blvd at Evergreen Ave to E Riverside Dr at Kenwood Ave | 2.3 (2.0) | 4 | $2.03M | 190 | 452 | 11% |
| 9 | Medical Parkway to Woodrow | Wabash Ave at W 31st St to Morrow St | 3.9 (1.0) | 2 | $0.68M | 160 | 243 | 80% |
| 10 | Woodhue | Speer Ln to Matthews Ln | 0.7 (0.7) | 1 | $0.53M | 130 | 255 | 0% |
| 11 | Merriwood and Lunar | S Congress Ave at Ainsworth St to W Dittmar Rd | 1.8 (1.8) | 4 | $1.30M | 60 | 164 | 0% |

- **Easy** means the ride feels no more than 30% longer than the most direct way, counting hills, turns, crossings and traffic.
- **Benefit** is kilometers of easier riding per 100,000 commutes and 100,000 everyday trips. Each route is scored alone.
- South 5th, Monroe and Wilson share short stretches and a beacon, so the total cost is a little under the sum.
- None of the eleven needs a cut-through or private land. Council Districts 1, 6 and 8 have none of them.
- What each route needs, and what could stop it, is in [`routes.geojson`](routes.geojson) (`to_build`, `catch`).

## Do hills rule out Northwest Hills?

**No, but they weaken it.** The route climbs about 200 feet over 4.9 miles. The steepest block is about 9%, on Hart Lane, and only 2% of the length is steeper than 5%.

| | Northwest Hills to Jefferson | All eleven routes |
|---|---|---|
| As scored in this report | 1,396 | 8,442 |
| With newer federal elevation data | 1,279 | 6,958 |
| Same, if riders mind hills far more than we assume | 318 | 2,507 |

- It is still second of the eleven with the newer elevations. If riders avoid hills far more than we assume, it drops to fourth, behind South 5th, Tisdale to Grover and East 5th.
- Cutting the hilly north end does not help. That part brings most of the benefit, 1,193 of 1,396.
- **The other routes lose from hills too.** With the newer elevations, Bluebonnet and Clawson falls from 987 to 643, and South 5th from 2,535 to 1,838. The tables in this report keep the older elevations, so read all the gains as perhaps a fifth too high.

## What changed when active projects stopped counting

The first versions counted some active projects as built. That hid good routes, because the search does not propose what already exists.

- **South 5th** was the first one found that way. The City's project there covers 2.7 miles, with no date or funding shown.
- **East 5th** is new. The City wants a path on part of it, but has not started one.
- **Tisdale to Grover** is new. An earlier review dropped it, partly because it runs 300 m from Woodrow. It earns its place now that lanes on North Lamar are not assumed.
- **Bluebonnet and Clawson** replaces Kinney and Clawson. The old line needed a path on South Lamar and a signal at Del Curto that the City has not started. The new one uses lanes and signals that exist today.
- **Monroe and Wilson** now include $575,000 for a beacon on South Lamar at Collier. The City has designed a signal there but not started it.

**Two more to check.** Buffalo Pass to Dittmar (3.9 miles, about $3.2M) scored 653 on a sample of trips. It needs a path across private lots, and nobody has checked it street by street. Streets through the UT campus (San Jacinto to Hemphill Park, 1.7 miles, $0.3M) scored 439, but they mostly belong to the university.

## What car blocks and signals add

| | Benefit, with signs and speed humps only | Benefit, with car blocks too |
|---|---|---|
| The eleven routes | 5,647 | 8,442 |
| South 5th alone | 1,108 | 2,535 |

- The 37 blocks cost about $2.1M of the $15.6M.
- **We assume blocks cut traffic in half.** Portland's Clinton Street [lost 34-75% of its cars](https://www.portland.gov/transportation/news/2016/11/30/news-release-traffic-volumes-significantly-reduced-se-clinton-street). In our detailed plans for five of these routes, cushions and closures cut the average by 40-54% by 2015 counts, but by only 24-40% if the State's 2023 estimates are right.
- **South 5th needs them most.** It carried 3,800 to 6,100 cars a day in 2015. We estimate 2,300 to 3,700 now. If the 2015 traffic is still there, halving it gives a benefit of 2,037, and cutting it by two-thirds gives 2,786.
- **Signals.** The routes cross big streets (four or more lanes, or over 9,000 cars a day) in 29 places. 22 have a signal today (76%), one is under construction, and the plan pays for the other six. Across Austin, 24% of quiet-street crossings have one, by a slightly different count.
- **What stands in the way.** The bike plan allows car blocks, but we found no City standard for approving one. The City's program for slowing streets has been on hold since September 2026.

**One line across town.** Medical Parkway and Woodrow, the Shoal Creek Trail, the Pfluger Bridge, Bluebonnet and Clawson, and Merriwood and Lunar make one 16-mile line from Crestview to Dittmar. About two-thirds of it needs no work. After the eleven routes, it takes about $1.3M more. From 24th to 29th it uses the older, narrower path beside Shoal Creek. It also uses Vinson and Emerald Forest, at about 5,000 cars a day.

## Against protected lanes

| What gets built | Cost | Easy commutes | Easy everyday trips | Benefit gained |
|---|---|---|---|---|
| Once current construction is finished | | 25.1% | 28.9% | |
| The eleven routes | $15.6M | 28.7% | 29.4% | 8,442 |
| Same routes, only signs and speed humps | $13.5M | 27.6% | 29.2% | 5,647 |
| Lane list, same money | $15.6M | 30.1% | 31.9% | 15,273 |
| Whole lane list | $38.8M | 33.1% | 34.3% | 23,237 |
| Lane list and the eleven routes | $54.4M | 36.6% | 34.8% | 30,632 |

**South 5th comes closest to matching the lanes.** A protected lane on South 1st beside it would help about 1,570 commuters instead of 1,260, but we price it at $10.0M instead of $1.95M.

These shares do not match the $40M write-up. This study counts commutes up to 5 miles (127,703 of them, both ends in Austin), charges for hills and turns, and uses a stricter crossing rule.

**The ceiling.** If everything of one kind were built, on a 25% sample of trips:

| | Easy commutes | Easy everyday trips |
|---|---|---|
| Every quiet street slowed, with car blocks | 42% | 46% |
| And every plausible link | 53% | 56% |
| A protected lane on every big street | 95% | 75% |
| All of it | 99% | 92% |

## What the answer rests on

Benefit gained, on a 20% sample of trips:

| If we assume | Eleven routes | Lanes, same money |
|---|---|---|
| Main case: blocks halve the cars | 8,427 | 15,311 |
| Blocks remove a third of the cars | 7,940 | 15,311 |
| Blocks remove two-thirds | 8,766 | 15,311 |
| Signs and speed humps, no blocks | 5,550 | 15,311 |
| Signs only, cars not slowed | 1,723 | 15,311 |
| Greenways feel better (0.75) and new lanes worse (1.10) | 11,969 | 13,712 |
| New lanes feel 30% longer | 8,303 | 11,142 |
| A big street with no lane feels 4 times as long, not 7 | 8,792 | 14,917 |

- **Slowing and blocking cars is most of the gain.** Without either, 80% is lost.
- **Lanes win in every test**, by 1.1 to 1.9 times wherever cars are blocked. It is nearly even if greenways feel better and lanes feel worse than we assume.

## How the routes were found

1. We built a map of quiet streets, paths, lanes, possible links and every big-street crossing. Turns, hills and unsignaled crossings cost the rider. Prices are $600,000 a mile of street, $60,000 a car block (a guess), $575,000 a beacon, $150,000 a small crossing and $1,000 a foot of path.
2. We found 144 candidate routes, beside big streets and between busy places. We added 87 corridors from the repository's earlier greenway study (pull request #3).
3. We scored each one alone, then picked them one after another, counting only what each adds.
4. Three separate reviews went through the picks street by street. We trimmed, joined or dropped routes by hand after each.
5. We added car blocks to the model and stopped counting active projects as built. Then we searched again and scored about 600 candidates. South 5th, East 5th, Tisdale to Grover and the Bluebonnet end of Clawson came from this step. They have not had the three reviews; we checked their traffic counts, signals and City records.

**What the reviews changed.** The first list was wrong, with gains about three times too high. It counted streets that already have lanes as new greenways, missed hard crossings, and used private drives. The next round removed crossings that no rider would need. The last dropped two dead-end streets in Montopolis (Maxwell). It also moved Northwest Hills off apartment land and a fire station driveway.

**Prices set by hand:** a 126 m path to the signal at RM 2222 in place of a beacon and a lane ($457,000 less); and a lane on 404 m of Vinson for the line across town ($251,000).

**Dropped, and why:** Avenue F and Comal (see the top), Cherrywood (already built), Avenue A (half of it is Guadalupe), Justin and Greenlawn, and Wooten (both need a link through a business lot), Belfast (needs the City's bridge to Mueller).

## Limits

- It counts who could ride easily, not who would.
- No one has visited these streets or looked at air photos.
- Traffic is mostly estimated, with a typical miss of 27%. Real counts are from 2010 and 2015.
- South 5th, Grover, Woodhue, Lunar, Del Curto and part of E 2nd carry more than 1,500 cars a day. They depend on the car blocks.
- The cars that blocks turn away will go somewhere. We modeled where only for South 5th and the five streets with detailed plans.
- The City turned down a full signal at Oltorf and Wilson, and may refuse a beacon.
- Trips over five miles are not scored, so the value of long lines is not measured.
- Two near-equal routes can swap places if prices or traffic change. The order is a guide.

## Files

- [`routes.geojson`](routes.geojson): the eleven routes, with prices, traffic, needs and the exact network pieces.
- [`five_streets.md`](five_streets.md): options and picks for five routes, with a page.
- [`vancouver_comparison.md`](vancouver_comparison.md): how Austin's grid compares.
- [`how_quiet.md`](how_quiet.md): traffic and speed on local streets.
- [`links.md`](links.md): short links that could join quiet streets.
- [`evidence.md`](evidence.md) and [`greenway_costs.csv`](greenway_costs.csv): what works elsewhere, and prices.

Code: `src/atx_bike/greenways/`. `python -m atx_bike.greenways.choose score` reads `routes.geojson` and gives the rows for current construction, the eleven routes, the whole lane list, both together, and the routes without car blocks. Its docstring lists the steps before that.
