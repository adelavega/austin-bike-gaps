# From your door: a page that names your missing link

Task `front_door`, updated 2026-12-28. Page: `docs/front-door.html`. Builder: `scripts/17_build_front_door.py`.

## Short answer

You tap where you live. The page shows what is a calm ride away within 3 miles, today and under three build-outs, and which one unbuilt street would open up the
most for you. Everything runs on the phone. The page is blocked from making any network request, so your location cannot leave it unless you share the link.

I also ran the page for 500 random Austin residents, to ask how often one link is enough:

- **One link usually helps.** The best single link adds at least 5 points of calm access for 67% of residents (63% to 71%) and at least 10 points for 41%. The median gain is 8.3 points.
- **For 33% of residents, no single link adds 5 points** (29% to 37%). For about half of them, 16% of all residents (13% to 20%), a specific pair adds 5 points or more where
  neither link does much alone.
- **Many of those pairs are two stretches of one street.** That is partly a result of how streets were cut into pieces of about 0.3 miles. Pairs on two
  different streets account for 10% of residents (7% to 13%).
- **One link is rarely the whole answer.** For the 93% of residents with 10 or more points to gain, the best single link closes a median of 22% of the distance between today and the full Bike Plan.
- **The first $40M of our build order raises the average from 48% to 62%**, counted after work now under construction is finished. Projects the City only lists as active do not count.

"Points" means percentage points of calm access: the average, over seven kinds of place, of the share within 3 miles that has a calm route less than 30% longer than the direct one.

All of this is modeled access. It is not observed riding, and not a forecast of riders.

## What 500 residents would see

Homes were drawn at random in proportion to block population, inside the city limits. Ranges are 95% intervals from resampling homes. They cover sampling only, not errors in the street data.

| | Today | Construction done | Plus our first $40M (59.0 miles) | Full Bike Plan |
|---|---|---|---|---|
| Mean share of nearby places that is a calm ride away | 45% | 48% | 62% | 95% |
| Median | 45% | 50% | 71% | 99% |
| Residents with almost nothing (under 5%) | 18% | 15% | 11% | 1% |

How often a single link falls short:

| Best single link adds less than | Starting from today | ...and a needed-together pair adds at least that much | Starting after construction | ...and a needed-together pair adds at least that much |
|---|---|---|---|---|
| 1 point | 4.4% | 3.8% | 5.4% | 4.2% |
| 2 points | 12.0% | 8.0% | 12.2% | 7.8% |
| 5 points | 32.8% | 15.8% | 31.2% | 13.4% |

- "Needed together" is the page's own rule, fixed before this scan: more than 35% of the pair's gain appears only when both are built, and the pair beats the best single link by a
  quarter or more. The page shows such a pair to 42% of residents today (37% to 46%), often next to a single link that also helps.
- I looked at three cutoffs (1, 2 and 5 points) and show all three. The 5-point figure is the one I would quote, with the cutoff stated.
- For 17% of residents, neither one link nor a needed-together pair adds 5 points. Most of them (12% of all residents) still have 10 or more points to gain, so they need three or more links.
- **One resident in six is boxed in today.** For these 89 homes the best single link adds a median of 20 points, and for 51% it adds 20 or more.
- **The top link is usually only a plan.** It is being built 7% of the time and not in the Bike Plan 5% of the time. For 25%, the City lists a project there but has not started building.

## Checks

| Check | Result |
|---|---|
| Counts on the page against Python on the full street network, 24 random homes, 4 build-outs | 819 of 840 equal |
| Gain from one link, page against Python | 700 of 707 equal |
| Best needed-together pair, page against a search of every pair, 26 homes | 26 of 26 agree. All 10 pair cards correct. Done on the earlier network and not repeated |
| Clicks, touch, pin drag, pinch, search, location, links, themes, at 390x844 and 1280x800, light and dark | 120 of 120 pass. No console errors, no network requests, no sideways scroll |
| Speed at 4x CPU slowdown, median of 7 | Ready in 1.0 s, answer 0.17 s after a tap, single links by 0.4 s, pairs by 0.9 s |
| File size | 2.54 MB, about 1.35 MB compressed |

- All 21 count mismatches are in jobs. The worst is 3.8%, at one home (Morado Cir), where a large job block sits right at the 3-mile edge and rounding tips it in or out.
- Python and the page share the same choice of places and the same stress ratings. This check covers routing and packing. It does not test whether the stress ratings are right.
- The page only tries pairs that touch each other. It can miss two good but unrelated links, which would add up as you would expect. On the earlier network it found the best pair of any kind in 15 of 26 homes.
- An early version missed some pairs and some single links that join the calm area through a short turn lane. Comparing against the full search exposed that, and it is fixed.
- Speed was measured on an idle server with a slowed processor, loading from disk. I have not tried a real Android phone. Download adds about 1 s at 10 Mbps.

## Limits

- **Probably too generous.** The model lets people cross a busy street at any corner and treats almost all driveways and parking lots as calm. Hills, heat and pavement are ignored.
- **Sometimes too harsh.** Apartment complexes with an exit the map does not know look boxed in. The page says so and suggests moving the pin. I do not know how many of the 17% are really boxed in.
- **"Full Bike Plan" does not make every planned street calm.** 30 planned links (11.4 miles), such as Crossing Pl and Faro Dr, would stay high-stress as planned. The page flags them.
- Groceries, clinics and libraries come from OpenStreetMap and will miss some.
- **This page is stricter than the rest of the site.** It counts a project only once it is finished or under construction (`src/atx_bike/packages/baseline.py`), while the site
  also counts active ones, and it opens a few very short links (`src/atx_bike/packages/corrections.py`). So its figures will not match the live map everywhere.
- The first package is our $40M list in `first_40M_list.csv`. Nineteen of its 144 stretches carry a question only the City can answer.

## How to reproduce

- Build: `.venv/bin/python scripts/17_build_front_door.py`. It reads `data/outputs/packages/final_package.json` if that file exists and takes the label from it. That file comes from `python -m atx_bike.packages.finalize`.
- After the package changes: add `--expect 24`, then run `node data/outputs/packages/front_door/check_parity.mjs`. The package column above also needs a new scan.
- Page checks: `check_page.mjs` and `measure.mjs 4 7`, in the same folder. The 500-home scan and the pair search are in `scan500/`.
- That folder is git-ignored, so the check scripts are not in the repository.
