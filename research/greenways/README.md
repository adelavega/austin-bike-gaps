# Austin's best quiet-street bikeways

December 28, 2026. This is the current answer on greenways. Everything is modeled access, not observed riding.

## The answer

**Eleven routes look worth building: 24.8 miles, $16.1M. Start with South 5th, from Barton Springs to Banister.** It is already a City project, and both big streets on it have signals. What it lacks is car blocks.

**Austin needs more routes built the way Vancouver builds them.** Vancouver's bikeways have 1.7 places a mile where bikes can go on and cars cannot, and a signal at 95% of big-street crossings. Every route here is planned that way: about two car blocks a mile, and a signal or beacon at every big street.

**They add to protected lanes on big streets. They do not replace them.** The same money spent on the first [$40M lane list](../README.md) gives about twice as many commuters an easy ride, and 2.7 times the total benefit.

| | Route | From and to | Miles (to build) | Car blocks | Cost | More easy commuters | Benefit | Bikeway today |
|---|---|---|---|---|---|---|---|---|
| 1 | South 5th | Barton Springs Rd to Banister Ln | 2.7 (2.7) | 5 | $1.95M | 680 | 1,415 | 0% |
| 2 | Avenue F | E Koenig Ln to E 31st St by the UT campus | 2.2 (2.1) | 4 | $3.05M | 540 | 802 | 8% |
| 3 | Northwest Hills to Jefferson | N Hills Dr at E Hill Dr to Gaston Ave at Wooldridge Dr | 4.9 (2.4) | 5 | $2.70M | 470 | 898 | 50% |
| 4 | Monroe | S Lamar Blvd at Evergreen Ave to E Riverside Dr at Kenwood Ave | 2.3 (2.0) | 4 | $1.45M | 320 | 372 | 11% |
| 5 | Kinney and Clawson | Collier St at Kinney Ave to Saint Elmo Cir | 2.7 (1.7) | 3 | $1.58M | 280 | 683 | 33% |
| 6 | East 2nd | Waller St to Pleasant Valley Rd | 1.3 (1.3) | 3 | $0.92M | 270 | 391 | 0% |
| 7 | Wilson | S Lamar Blvd at Evergreen Ave to S Congress Ave at Coleman St | 2.0 (1.5) | 3 | $1.66M | 260 | 401 | 37% |
| 8 | Medical Parkway to Woodrow | Wabash Ave at W 31st St to Morrow St | 3.9 (1.0) | 2 | $0.68M | 170 | 251 | 80% |
| 9 | Merriwood and Lunar | S Congress Ave at Ainsworth St to W Dittmar Rd | 1.8 (1.8) | 4 | $1.30M | 140 | 320 | 0% |
| 10 | Woodhue | Speer Ln to Matthews Ln | 0.7 (0.7) | 1 | $0.53M | 130 | 297 | 0% |
| 11 | Comal | Cotton St to Manor Rd | 0.8 (0.7) | 1 | $0.52M | 100 | 114 | 10% |

- **Easy** means the ride feels no more than 30% longer than the most direct way, counting hills, turns, crossings and traffic.
- **Benefit** is kilometers of easier riding per 100,000 commutes and 100,000 everyday trips. Each route is scored alone.
- South 5th, Monroe and Wilson share short stretches, so the total cost is a little under the sum.
- None of the eleven needs a cut-through or private land. Council Districts 6 and 8 have no good route, District 1 has one weak one, and District 4 only touches one.
- What each route needs, and what could stop it, is in [`routes.geojson`](routes.geojson) (`to_build`, `catch`).

## Why South 5th was missing before

It was a modeling error. The City lists South 5th, Bouldin, Cumberland, Ray Wood and Garden Villa as an active neighborhood bikeway project, 2.7 miles long, with no date or funding shown. The first version counted it as already built, so the search could never propose it.

Three projects were hidden this way, 7.7 miles in all. The other two are Circle S Road, and the Southwest Austin bikeway on Cannonleague, Berkeley, Buffalo Pass and Matthews. All three now count as unbuilt. We then ran the search again.

**One more route to check.** Buffalo Pass to Whispering Oaks (3.3 miles, about $3.3M) scored 845 on a sample of trips. It needs paths across private lots and beacons on Stassney and William Cannon. Nobody has checked it street by street, so it is not on the list.

## What car blocks and signals add

| | Benefit, with signs and speed humps only | Benefit, with car blocks too |
|---|---|---|
| The eleven routes | 3,762 | 5,451 |
| South 5th alone | 399 | 1,415 |

- The 34 blocks cost about $2M of the $16.1M.
- **We assume blocks cut traffic in half.** Portland's Clinton Street [lost 34-75% of its cars](https://www.portland.gov/transportation/news/2016/11/30/news-release-traffic-volumes-significantly-reduced-se-clinton-street).
- **South 5th needs them most.** It carried 3,800 to 6,100 cars a day in 2015. We estimate 2,300 to 3,700 now. If the 2015 traffic is still there, halving it gives a benefit of 886, and cutting it by two-thirds gives 1,473.
- **Signals.** The routes cross 28 big streets (four or more lanes, or over 9,000 cars a day). 19 have a signal today (68%), the City is adding two, and the plan covers the other seven. Across Austin, 24% of quiet-street crossings have one, by a slightly different count.
- **What stands in the way.** The bike plan allows car blocks, but we found no City standard for approving one. The City's program for slowing streets has been on hold since September 2026.

**One line across town.** Medical Parkway and Woodrow, the Shoal Creek Trail, the Pfluger Bridge, Kinney and Clawson, and Merriwood and Lunar make one 15-mile line from Crestview to Dittmar. Two-thirds of it exists or is in a City project. After the eleven routes, it takes about $1.3M more. It depends on the trail gap from 24th to 29th Street, which the City is designing. It also uses Vinson and Emerald Forest, at about 5,000 cars a day.

## Against protected lanes

| What gets built | Cost | Easy commutes | Easy everyday trips | Benefit gained |
|---|---|---|---|---|
| Funded work only | | 41.5% | 35.0% | |
| The eleven routes | $16.1M | 44.0% | 35.8% | 5,451 |
| Same routes, only signs and speed humps | $14.0M | 43.4% | 35.4% | 3,762 |
| Lane list, same money | $16.0M | 47.0% | 38.8% | 14,496 |
| Whole lane list | $38.3M | 50.8% | 40.4% | 23,080 |
| Lane list and the eleven routes | $54.4M | 52.7% | 41.1% | 27,600 |

**South 5th comes closest to matching the lanes.** A protected lane on South 1st beside it would help about 1,000 commuters instead of 680, but we price it at $10.4M instead of $1.95M.

These shares do not match the $40M write-up. This study counts commutes up to 5 miles (127,703 of them, both ends in Austin), charges for hills and turns, and uses a stricter crossing rule.

**The ceiling.** If everything of one kind were built, on a 25% sample of trips:

| | Easy commutes | Easy everyday trips |
|---|---|---|
| Every quiet street slowed, with car blocks | 57% | 52% |
| And every plausible link | 67% | 60% |
| A protected lane on every big street | 95% | 75% |
| All of it | 99% | 91% |

## What the answer rests on

Benefit gained, on a 20% sample of trips:

| If we assume | Eleven routes | Lanes, same money |
|---|---|---|
| Main case: blocks halve the cars | 5,152 | 15,029 |
| Blocks remove a third of the cars | 4,842 | 15,026 |
| Blocks remove two-thirds | 5,374 | 15,031 |
| Signs and speed humps, no blocks | 3,526 | 15,010 |
| Signs only, cars not slowed | 917 | 14,974 |
| Greenways feel better (0.75) and new lanes worse (1.10) | 8,259 | 13,261 |
| New lanes feel 30% longer | 5,133 | 10,471 |
| A big street with no lane feels 4 times as long, not 7 | 4,999 | 13,359 |

- **Slowing and blocking cars is most of the gain.** Without either, 82% is lost.
- **Lanes win in every test**, by 1.6 to 3.1 times wherever cars are blocked.

## How the routes were found

1. We built a map of quiet streets, paths, lanes, possible links and every big-street crossing. Turns, hills and unsignaled crossings cost the rider. Prices are $600,000 a mile of street, $60,000 a car block (a guess), $575,000 a beacon, $150,000 a small crossing and $1,000 a foot of path.
2. We found 144 candidate routes, beside big streets and between busy places. We added 87 corridors from the repository's earlier greenway study (pull request #3).
3. We scored each one alone, then picked them one after another, counting only what each adds.
4. Three separate reviews went through the picks street by street. We trimmed, joined or dropped routes by hand after each.
5. We fixed the error above, added car blocks to the model, found 184 more candidates and scored all 415 again. South 5th came out on top. It has not had the three reviews; we checked its traffic counts, signals and hills.

**What the reviews changed.** The first list was wrong, with gains about three times too high. It counted streets that already have lanes as new greenways, missed hard crossings, and used private drives. The next round removed crossings that no rider would need. The last dropped two dead-end streets in Montopolis (Maxwell). It also moved Northwest Hills off apartment land and a fire station driveway.

**Prices set by hand:** a $575,000 beacon on E 51st at Avenue F; a beacon, or paths to the signal 300 feet away, on E 38th at Avenue F ($425,000 more than the small crossing in the model); a 126 m path to the signal at RM 2222 in place of a beacon and a lane ($457,000 less); and a lane on 404 m of Vinson for the line across town ($251,000).

**Dropped, and why:** Cherrywood (already built), Grover (300 m from Woodrow, 3,700 cars a day in 2015), Avenue A (half of it is Guadalupe), Justin and Greenlawn, and Wooten (both need a link through a business lot), Belfast (needs the City's bridge to Mueller).

## Limits

- It counts who could ride easily, not who would.
- No one has visited these streets or looked at air photos.
- Traffic is mostly estimated, with a typical miss of 27%. Real counts are from 2010 and 2015.
- South 5th, Woodhue, Lunar, Del Curto, Comal and part of E 2nd carry more than 1,500 cars a day. They depend on the car blocks.
- The cars that blocks turn away will go somewhere. We did not model where.
- The City turned down a full signal at Oltorf and Wilson, and may refuse a beacon on E 38th at Avenue F, so close to another signal.
- Trips over five miles are not scored, so the value of long lines is not measured.
- Two near-equal routes can swap places if prices or traffic change. The order is a guide.

## Files

- [`routes.geojson`](routes.geojson): the eleven routes, with prices, traffic, needs and the exact network pieces.
- [`vancouver_comparison.md`](vancouver_comparison.md): how Austin's grid compares.
- [`how_quiet.md`](how_quiet.md): traffic and speed on local streets.
- [`links.md`](links.md): short links that could join quiet streets.
- [`evidence.md`](evidence.md) and [`greenway_costs.csv`](greenway_costs.csv): what works elsewhere, and prices.

Code: `src/atx_bike/greenways/`. `python -m atx_bike.greenways.choose score` reads `routes.geojson` and gives the rows for funded work, the eleven routes, the whole lane list, both together, and the routes without car blocks. Its docstring lists the steps before that.
