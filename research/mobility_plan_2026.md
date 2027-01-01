# How Our List Lines Up With the City's 2026 Mobility Plan

The City's **2026 Local Mobility Annual Plan (LMAP)** lists the projects its 2016, 2018 and 2020 mobility bonds are meant to build. We matched its bikeway and major-safety layers to our 159 projects and nine Neighborhood Bikeways. Rebuild with `python -m atx_bike.greenways.city_plan`; the lines are in [`mobility_plan_2026.geojson`](mobility_plan_2026.geojson) and the table in [`mobility_plan_2026.csv`](mobility_plan_2026.csv).

**A listing is a sign of priority, not a promise.** It labels projects on the site. It does not count as built and does not change the ranking.

## Is the plan a better test of "active" than the tracker?

Yes. The City's project tracker calls 258 miles of bikeway "active". Only 29 of those miles, about 11%, are on the 2026 plan. The rest includes corridor studies, state highways and light rail work, which the plan does not cover. So a project missing from the plan is not always stalled.

But projects do linger. As of December 2026:

| The plan's 48 bikeway projects | Projects | Miles |
|---|---:|---:|
| Finished | 13 | 19.5 |
| Under construction | 1 | 2.8 |
| In planning or design ("active") | 29 | 27.7 |
| Not started | 4 | 4.5 |
| On hold | 1 | 1.2 |

36 of the 48 were already on the 2024 plan. Two of the 13 finished ones have older painted lanes that the City wants to upgrade. Of the 167 miles on the 2024 plan, about a third are now built or under construction.

At the January 2026 council briefing, $10M of the 2020 bond's $40M for bikeways was still planned, not yet committed.

## What we had missed

- **Woodrow, Koenig to Mullen:** on the plan, and finished in September 2026. Our model already counts it.
- **East Oltorf, I-35 to Pleasant Valley:** the City plans protected lanes. We priced a path behind the curb, which keeps East Oltorf off our list.
- **East Highland Mall Boulevard:** we had no traffic count, so we priced a path. The City's notes say about 5,000 cars a day, low enough to give up a car lane.
- **East St. Elmo, South Industrial to Pleasant Valley:** our width rule used 25 feet. The City's record shows a 50-foot street with buffered lanes already. Protecting them should be cheap.

The last two are priced too high in our list. They are marked as close calls on the site, and the ranking has not been run again with lower prices. At the in-street price, the St. Elmo block would score high enough for the first $15M (about 940 of benefit per $1M, where the cutoff is about 820) and Highland Mall for the first $40M. Each helps about 70 to 100 commuters. Someone should confirm St. Elmo's lanes on the ground first.

## The nine Neighborhood Bikeways

| Route | On the 2026 plan? | What the City has |
|---|---|---|
| **South 5th** | **All of it** | A bicycle boulevard from Barton Springs Road to Banister Lane, on the plan since at least 2024. Signs and markings only. Outreach still needed. |
| Bluebonnet and Clawson | One piece | Buffered lanes on Banister across Ben White. Concept approved by TxDOT. |
| Medical Parkway to Woodrow | One piece, finished | Protected lanes on Woodrow north of Koenig. South to 49th, a two-way protected lane is in the tracker but not started. |
| Woodhue | Touches it | A neighborhood bikeway on Matthews, Aldea, Mimosa and Twisted Oak starts at Woodhue. |
| East 2nd | No | Holly Street, a third of a mile south, joined the plan in 2026. Our model already counts Holly as comfortable. |
| Live Oak and Wilson | No | About half is in the tracker, unfunded, for Travis Heights Elementary. |
| Merriwood and Lunar | No | About two thirds is in the tracker, unfunded, for Pleasant Hill Elementary. |
| Northwest Hills to Jefferson | No | Parts of Bull Creek Road and The Grove are built. |
| Monroe | No | Nothing in the tracker. |

## Limits

- The plan's map was last edited in November 2025. Project status comes from the City's tracker, downloaded December 25, 2026.
- Lines were matched by location. A project counts as on the plan when the plan covers at least a quarter of it, and the site says "partly" below 80%.
- The City's working notes name residents and staff. We read them but did not copy them into this repository.

Sources: [council briefing, January 15, 2026](https://services.austintexas.gov/edims/document.cfm?id=465499); [plan map data](https://services.arcgis.com/0L95CJ0VTaxqcmED/arcgis/rest/services/MAP_2026_Projects/FeatureServer); City project tracker (All Ages and Abilities network).
