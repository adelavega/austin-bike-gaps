# How Much Each City Bikeway Adds for Its Cost

The City Projects page (`docs/city-projects/`) is a separate page: nothing else on the site links to it. It scores the bikeways Austin has finished since 2015, is building, has paid for, or lists in its 2026 mobility plan. Most are good buys. The page goes looking for the exceptions, so it makes the plan look worse than it is.

Rebuild with `python -m atx_bike.greenways.city_projects build`, then `everything 4`, then `write`. That writes [`docs/data/city_projects.csv`](../docs/data/city_projects.csv), [`docs/data/city_projects_not_ranked.csv`](../docs/data/city_projects_not_ranked.csv) and the page's map data. Plain names, duplicates and City costs are kept by hand in [`city_project_facts.csv`](city_project_facts.csv).

## Results

| 179 projects, 220 miles, about $217M | Easier riding | Connections |
|---|---:|---:|
| Beat our bar | 132 | 148 |
| At least half of it | 25 | 16 |
| Under half | 22 | 15 |

- **148 projects beat the bar on at least one score. 15 fall under half on both.** Nine of the 15 are finished and six are on the way. They cost about $39M for what about $7M buys on our list.
- **Airport Boulevard is about half of that money.** Its three weak pieces cost $20.2M. The first piece, North Lamar to 55th, beats the bar. Taken as one five-mile route, Airport reaches 18% to 28% of the bar at what the City pays, and 35% to 54% at the price of a plain path.
- **Seven projects look weak on the first score and better on the second:** Great Northern, Jain, Buffalo Pass, Clarkson, Pershing, the Neils Thompson path and the south end of Zach Scott.

## The two scores

We take each project off the map, one at a time. The trips that used it find their next-best route, and what they lose is what the project is worth.

1. **Easier riding.** The street goes back to how it felt with no bikeway at all. A busy street is 7 times as hard to ride as a protected lane. A quiet street is only 1 to 1.5 times as hard, so a bikeway there can't gain much.
2. **Connections.** The street goes back to a busy street with no bikeway, even if it was quiet. Only its place in the network counts. This is kinder to quiet streets that many trips depend on. Busy streets score the same either way.

Each project is measured in three settings, because one can look useless only because its neighbors are missing or already there: with everything built, funded or planned; with the whole Bike Plan; and with random halves of the other projects. It keeps its best. Projects near the city limits are also measured with commutes that start or end outside Austin, and keep the better result.

**The bar** is benefit per dollar of the last $5M of projects into our first $40M, as the list stood after the re-rank of January 2, 2027 ([`one_list.md`](one_list.md)). It moves a little whenever the list changes. In the first days of January it ranged from 14% below this to where it is now. At the low end, Furness, Zach Scott, Eberhart and Justin would be just over half. "Weak" means under half of it on both scores.

## Costs

We use a City bond record where one clearly matches the project. Otherwise we use $0.6M a mile for lanes, $0.25M for neighborhood bikeways and $2.5M for paths. A path painted inside the street costs what a lane does. When a bikeway is part of a full road rebuild we count only the bike part, and keep the whole price in `whole_road_musd`.

## What isn't ranked

| Left out | Projects | Why |
|---|---:|---|
| City pieces under a quarter mile | 80 | Too short to score per mile |
| Built by private developers | 39 | Not the City's call |
| State, toll road, county and other agencies | 27 | Not the City's call |
| Off-street trails | 24 | Mostly recreation and long rides, which we don't count |
| Walking paths to schools | 17 | Wide sidewalks for kids, not commuter routes |
| Upgrades to lanes that already existed | 2 | Our model sees no new route |

Plain and buffered painted lanes, projects finished before 2015, and Bike Plan streets without money or a date are not measured at all.

## Limits

- **Safety isn't in either score.** The table lists people walking, biking or scootering who were killed or seriously hurt within 30 meters since 2021. Seven were on Airport from MLK to the MoKan Trail bridge, and four on North Lamar from Parmer to Howard.
- **The "busy street" in the connections score is a what-if.** At 3 times a protected lane instead of 7, 42 quiet streets kept almost the same order (rank correlation 0.99) and scored 14% lower on average. Great Northern moved most: it lost about half its score.
- **Errands stop at the city limits.** That hurts Ross Road and William Cannon most.
- **The repaved lanes could be better buys than they look.** The City's tracker ties Furness and Zach Scott to street repaving, when new paint and posts can cost far less than our rate.
- **South 5th's score assumes the street is truly calmed.** The 2026 plan only lists signs and markings there.
- Latta is scored as if it had no lanes before. It had painted ones.
