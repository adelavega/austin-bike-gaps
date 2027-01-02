# What would each project really cost?

*January 2027. The ranking and the site use these prices for lanes and Neighborhood Bikeways. Paths behind the curb keep their flat price.*

Every project used to have a flat price: about $0.6M a mile for lanes in the street, $6M a mile for a path behind the curb, and $0.72M a mile for a neighborhood bikeway. Here each one is priced from what is on its street, and the method is tested on City projects with a recorded cost.

## What we found

| | Flat price | New estimate | Did street detail help? |
|---|---|---|---|
| Protected lanes | $0.6M a mile | about $1.3M a mile, from $0.3M to $2.4M | Yes |
| Path behind the curb | $6M a mile | about $5M to $10M a mile | No. We kept $6M |
| Neighborhood bikeway | $0.72M a mile | $0.45M a mile, plus $60,000 for each half closure | Priced from three recent City bikeways, not street by street |
| Crossing beacon | $575,000, a 2026 City estimate | $330,000 | Priced from what the City paid for eight beacons |

The ranked list goes from $60M to $91M with $6M a mile kept for paths, or $101M with the path estimates too.

## The test

We priced 27 City projects the same way, and put their costs in 2026 dollars at 4% a year.

- **Lanes, 18 projects.** The flat price is typically off by a factor of 2. The new estimate is typically off by a third. Sixteen of the 18 land between our low and high.
- **The eight best-documented lane projects** cost $15.5M. The flat price gives $6.0M. The new estimate gives $12.9M, still a bit low.
- **Paths, 9 projects.** The estimates average out about right but miss by as much as the flat price does. Airport Blvd cost nearly three times our estimate. Rundberg and west Slaughter cost less than half.

This is not a clean test. We set the low and high from these same projects. After seeing the first comparison we also changed three things: signals on wide streets cost more, a signal shared by two blocks counts once, and adding posts to a painted lane leaves the signals alone. And we knew whether the City used posts or concrete.

Some City records leave out money from other sources, so real costs can be higher.

## What changed in the ranking

The [combined list](one_list.md) now uses the new lane and bikeway prices, and $6M a mile for paths.

- **Each budget buys less.** $15M builds 27 projects instead of 46, for about 10,600 commuters instead of 12,900. $40M builds 69 instead of 99, for about 16,500 instead of 18,100.
- **Barton Springs Road stays first.** 12 of the top 20 stay in the top 20.
- **Neighborhood Bikeways rise.** South 5th goes from 25 to 8, Bluebonnet and Clawson from 24 to 10, East 2nd from 29 to 11, Woodhue from 67 to 20, and Live Oak and Wilson from 70 to 25.
- **Busy streets with many signals and bus stops fall.** South 1st from Riverside to Live Oak goes from 5 to 18, Pleasant Valley at Cesar Chavez from 30 to 54, and Red River from 33 to 74.

`flat_rank` in [`project_costs.csv`](project_costs.csv) is each project's place at the old flat prices.

## How it works

1. **Measure** each block: length, width, driveways, side streets, signals, bus stops, storm drains, slopes, creeks, bridges, trees, and room to the property line.
2. **Price** each item from [`unit_prices.csv`](unit_prices.csv). Most come from winning TxDOT bids in the Austin district in 2025 and 2026. Posts and concrete curb are the City's own figures.
3. **Add** 18% for set-up and traffic control, 20% for small items and changes, and half again for design, staff and inspection. Together that doubles the building cost.

## What is assumed

- **Signals, bus stops, green paint, speed cushions, utility poles and land** are our own guesses, marked `assumed` in the price file. Signals and bus stops are about a third of the cost of lanes, so those two matter most.
- **Posts or concrete.** Posts on streets of 30 mph or less with under 10,000 cars a day, or where the plan was only to add posts to a painted lane. Concrete curb on the rest. Posts everywhere would bring lanes on the list from $65M to $43M, and $15M would then build about 40 projects. The order would stay much the same. Red River would still land near 75, because most other streets would get cheaper too.
- **Paths** are 10 feet wide on both sides. One side costs about half.
- **Repaving** is left out, because the City usually pays for it from its street budget. It would add about $8M.

## Files

- [`project_costs.csv`](project_costs.csv): every project, with the price the list uses, a low, likely and high estimate, the old flat price, what drives the cost, and its place on the list now and at the flat prices
- [`project_costs_check.csv`](project_costs_check.csv): the test
- [`project_costs_known.csv`](project_costs_known.csv): the City projects, with a link to each record

Rebuild with `python -m atx_bike.packages.costs`, in the order `prices`, `match`, `fetch`, `measure 0/1`, `estimate`, `check`.
