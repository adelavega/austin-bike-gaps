# Austin's best quiet-street bikeways

December 28, 2026. This is the current answer on greenways. Everything is modeled access, not observed riding.

## The answer

**Ten routes look worth building: 22.3 miles, $11.3M. Start with Avenue F, from North Loop to the UT campus.**

**They add to protected lanes on big streets. They do not replace them.** The same money spent on the first [$40M lane list](../README.md) gives about three times as many commuters an easy ride, and about four times the total benefit.

| | Route | From and to | Miles (to build) | Cost | More easy commuters | Benefit | Bikeway today |
|---|---|---|---|---|---|---|---|
| 1 | Avenue F | E Koenig Ln to E 31st St by the UT campus | 2.2 (2.1) | $1.95M | 510 | 737 | 8% |
| 2 | Northwest Hills to Jefferson | N Hills Dr at E Hill Dr to Gaston Ave at Wooldridge Dr | 4.9 (2.4) | $2.37M | 460 | 851 | 50% |
| 3 | Wilson | S Lamar Blvd at Evergreen Ave to S Congress Ave at Coleman St | 2.0 (1.4) | $1.41M | 210 | 287 | 37% |
| 4 | Monroe | S Lamar Blvd at Evergreen Ave to E Riverside Dr at Kenwood Ave | 2.3 (1.8) | $1.07M | 190 | 263 | 11% |
| 5 | Kinney and Clawson | Collier St at Kinney Ave to Saint Elmo Cir | 2.7 (1.6) | $1.33M | 180 | 416 | 33% |
| 6 | Medical Parkway to Woodrow | Wabash Ave at W 31st St to Morrow St | 3.9 (1.0) | $0.59M | 170 | 246 | 80% |
| 7 | Merriwood and Lunar | S Congress Ave at Ainsworth St to W Dittmar Rd | 1.8 (1.8) | $1.08M | 110 | 240 | 0% |
| 8 | East 2nd | Waller St to Pleasant Valley Rd | 1.3 (1.3) | $0.77M | 100 | 181 | 0% |
| 9 | Woodhue | Speer Ln to Matthews Ln | 0.7 (0.6) | $0.34M | 60 | 139 | 0% |
| 10 | Comal | Cotton St to Manor Rd | 0.8 (0.7) | $0.43M | 60 | 63 | 10% |

- **Easy** means the ride feels no more than 30% longer than the most direct way, counting hills, turns, crossings and traffic.
- **Benefit** is kilometers of easier riding per 100,000 commutes and 100,000 everyday trips. Each route is scored alone.
- Monroe and Wilson share 0.4 miles, so the total cost is a little under the sum.
- None of the ten needs a cut-through or private land. Council Districts 6 and 8 have no good route, District 1 has one weak one, and District 4 only touches one.
- What each route needs, and what could stop it, is in [`routes.geojson`](routes.geojson) (`to_build`, `catch`).

**One line across town.** Medical Parkway and Woodrow, the Shoal Creek Trail, the Pfluger Bridge, Kinney and Clawson, and Merriwood and Lunar make one 15-mile line from Crestview to Dittmar. Two-thirds of it exists or is in a City project. After the ten routes, it takes about $1.2M more. It depends on the trail gap from 24th to 29th Street, which the City is designing. It also uses Vinson and Emerald Forest, at about 5,000 cars a day.

## Against protected lanes

| What gets built | Cost | Easy commutes | Easy everyday trips | Benefit gained |
|---|---|---|---|---|
| Funded work only | | 41.9% | 35.2% | |
| The ten routes | $11.3M | 43.5% | 35.5% | 3,326 |
| Lane list, same money | $11.4M | 46.8% | 38.1% | 12,978 |
| Whole lane list | $38.3M | 51.1% | 40.6% | 22,962 |
| Lane list and the ten routes | $49.6M | 52.3% | 40.9% | 25,581 |
| Lanes left if SB 441 passes (clear cases) | $16.0M | 44.1% | 37.6% | 6,316 |
| Those lanes, the ten routes and the line across town | $28.4M | 45.7% | 37.9% | 9,630 |

These shares do not match the $40M write-up. This study counts commutes up to 5 miles (127,703 of them, both ends in Austin), charges for hills and turns, and uses a stricter crossing rule.

**The ceiling.** If everything of one kind were built, on a 25% sample of trips:

| | Easy commutes | Easy everyday trips |
|---|---|---|
| Every quiet street slowed | 55% | 49% |
| And every plausible link | 65% | 58% |
| A protected lane on every big street | 95% | 75% |
| All of it | 98% | 89% |

## What the answer rests on

Benefit gained, on a 20% sample of trips:

| If we assume | Ten routes | Lanes, same money |
|---|---|---|
| Main case | 3,112 | 13,580 |
| Signs only, cars not slowed | 870 | 13,553 |
| Greenways feel better (0.75) and new lanes worse (1.10) | 5,374 | 12,024 |
| New lanes feel 30% longer | 3,093 | 9,559 |
| A big street with no lane feels 4 times as long, not 7 | 3,002 | 11,868 |

- **Slowing cars is most of the gain.** Without it, 72% is lost.
- **Lanes win two to four times over** wherever cars are really slowed.

## How the routes were found

1. We built a map of quiet streets, paths, lanes, possible links and every big-street crossing. Turns, hills and unsignaled crossings cost the rider. Prices are $600,000 a mile of street, $575,000 a beacon, $150,000 a small crossing and $1,000 a foot of path.
2. We found 144 candidate routes, beside big streets and between busy places. We added 87 corridors from the repository's earlier greenway study (pull request #3).
3. We scored each one alone, then picked them one after another, counting only what each adds.
4. Three separate reviews went through the picks street by street. We trimmed, joined or dropped routes by hand after each.

**What the reviews changed.** The first list was wrong, with gains about three times too high. It counted streets that already have lanes as new greenways, missed hard crossings, and used private drives. The next round removed crossings that no rider would need. The last dropped two dead-end streets in Montopolis (Maxwell). It also moved Northwest Hills off apartment land and a fire station driveway.

**Prices set by hand:** a $150,000 crossing on E 51st at Avenue F; a 126 m path to the signal at RM 2222 in place of a beacon and a lane ($457,000 less); and a lane on 404 m of Vinson for the line across town ($251,000).

**Dropped, and why:** Cannonleague (already a City project), Cherrywood (already built), Grover (300 m from Woodrow, 3,700 cars a day in 2015), Avenue A (half of it is Guadalupe), Justin and Greenlawn, and Wooten (both need a link through a business lot), Belfast (needs the City's bridge to Mueller).

## Limits

- It counts who could ride easily, not who would.
- No one has visited these streets or looked at air photos.
- Traffic is mostly estimated, with a typical miss of 27%. Real counts are from 2010 and 2015.
- Woodhue, Lunar, Del Curto, Comal and part of E 2nd carry more than 1,500 cars a day. They need traffic cut, not only slowed.
- The City turned down a full signal at Oltorf and Wilson, and may want more than a small crossing at E 38th and Avenue F.
- Trips over five miles are not scored, so the value of long lines is not measured.
- Two near-equal routes can swap places if prices or traffic change. The order is a guide.

## Files

- [`routes.geojson`](routes.geojson): the ten routes, with prices, traffic, needs and the exact network pieces.
- [`vancouver_comparison.md`](vancouver_comparison.md): how Austin's grid compares.
- [`how_quiet.md`](how_quiet.md): traffic and speed on local streets.
- [`links.md`](links.md): short links that could join quiet streets.
- [`evidence.md`](evidence.md) and [`greenway_costs.csv`](greenway_costs.csv): what works elsewhere, and prices.

Code: `src/atx_bike/greenways/`. `python -m atx_bike.greenways.choose score` reads `routes.geojson` and gives the rows for funded work, the ten routes, the whole lane list, and both together. Its docstring lists the steps before that.
