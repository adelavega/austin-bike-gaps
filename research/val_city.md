# Does calm-network connectivity predict riding in Austin? Citywide tests

*Updated December 2026. MetroBike kiosk ridership is analyzed separately in [`val_metrobike.md`](val_metrobike.md).*

## Short answer

I tried to break the premise with four datasets. It did not break, and it is not proven either.

| Test | Result | Verdict on the premise |
|---|---|---|
| Bike commuting, block groups | 12% more bike commuters per 10 points more calm connectivity (0.4% to 25%), after controls | Weak support. Fragile |
| Bike commuting, change from 2015-19 to 2020-24 | 16% per 10 points gained. ACS sampling error alone gives -4% to +42% | Right direction, not established |
| 6.8 million scooter and dockless-bike trips between tracts, 2018-22 | Fully calm pairs carry 0.90 times the trips of pairs with no calm route (0.65 to 1.23) | No support |
| Injury crashes on 56 finished corridors | 13% fewer than matched unbuilt streets (30% fewer to 8% more, corrected) | Cannot rule out no change. The drop is only in "possible injury" crashes; without them it is 3% more (15% fewer to 22% more). See `red_team_facts.md` |
| Delivery pace | 28 new miles a year inside Austin, 768 left: about 2054 | The plan needs a build order |

**Use "unlocked" as a measure of access: who could make this trip calmly. Do not turn it into a forecast of riders.** These data cannot say how many
people would ride, and one of the two riding datasets shows no response at all.

## Findings

### 1. Bike commuting: a real signal that barely clears the bar
- 572 block groups, 4,319 bike commuters (margin of error 771), 1.1% of workers who travel. 80% of block groups report zero, and ACS sampling error is
  about three quarters of what the model leaves unexplained.
- Main result: 1.12 times the bike commuters per 10 points of calm share (95% interval 1.004 to 1.25). It also improved prediction of areas left out, in 13 of
  20, by about 1%. So it passes the rule I set in advance.
- **Does it add anything beyond distance to downtown? Yes, but campus takes much of it.** Downtown distance alone explains 13% of deviance in
  left-out areas; connectivity alone 15%; both together 15%. With downtown distance in the model the slope is 1.17 (1.06 to 1.30). Add distance to the UT campus and it is 1.08 (0.97 to 1.21).
- Reasons to doubt it:
  - A simulation with no real effect but the same noise gives a slope this large 8% of the time, so the honest p-value is nearer 0.08 than 0.04.
  - The test could only reliably detect 17% or more per 10 points, so an estimate that just clears the line is likely to be too large.
  - Drop one of 20 areas at a time and the slope stays between 1.08 and 1.16, but it is clearly above zero in only 10 of 20.
  - With the network as it stood in July 2022, the middle of the survey years, it falls to 1.06 (0.94 to 1.19).
  - Links finished after mid-2022 "predict" commuting at least as well (1.18, 0.97 to 1.45) as links open by then (1.09, 0.98 to 1.22). They cannot have caused it. Part of the slope is where the City chose to build.
- Other versions run from 1.11 to 1.26 (all jobs in reach 1.13, spatial smooth 1.12, all workers 1.11, tracts 1.25, negative binomial 1.26). The planned check on future plan links was too noisy to read (1.15, 0.91 to 1.46).
- A reason to believe it: the same model finds little or nothing for walking (1.05, 0.99 to 1.11), transit (0.99) or driving alone (1.00). It is not only a marker of dense places.
- **Austin built where people already biked.** Tracts in the top third for connectivity gains from 2017 to 2022 had a 2.6% bike share in 2015-19, mostly before those gains; the bottom third
  had 0.3%. Any map that lines up bikeways with cyclists partly shows this.
- Calm commutes rose from 18% to 30% between mid-2017 and mid-2022 (modeled). Bike share among travelling workers went from 1.36% (plus or minus 0.13) to 1.14% (plus or minus
  0.20). Better connectivity did not produce a visible citywide rise, though the pandemic and remote work sit in the middle of that window.
- If the slope were causal, which this does not show, the full plan would take bike commuting from 1.1% to about 1.9% (1.2% to 3.4%).

### 2. Scooters and dockless bikes: no sign that calm routes attract trips
- 100 tracts, 5,194 pairs. Comparing pairs with the same start, same end and similar distance, a fully calm pair carries 0.90 times the trips (0.65 to 1.23).
  Dockless bikes alone: 1.09 (0.83 to 1.45). Today's network: 0.83 (0.54 to 1.27).
- Pairs that became better connected between 2018 and 2022 did not gain trips: 1.00 (0.86 to 1.17).
- The measure is stable (two random draws of points correlate at 0.91) but the second draw gives 1.12 (0.78 to 1.60). Weighting toward short routes gives 0.68 (0.51 to 0.90). No version is clearly positive.
- The design can see other things: pairs across MoPac have half the trips, touching tracts twice. River crossing does not show the expected drop once street distance is counted (1.27).
- Dates matter. Using today's network would credit 2018-22 riders with links that did not exist: 53% of sampled routes are calm today, 24% in mid-2020.
- Limits: these are rental scooters (95% of trips), 82% start in ten tracts, and 54% of all trips stay inside one tract and drop out. Scooter riders downtown are
  not the cautious adult the calm rating is meant for. This is evidence against "calm routes pull trips of every kind", not a direct test of resident biking.

### 3. Crashes: fewer on finished corridors, serious crashes unknown
56 corridors (54 mi, protected or raised lanes finished July 2022 to June 2025) against 229 similar unbuilt plan streets, about 2.5 years on each side. Five of 61 had too few matches, including Trinity/San Jacinto.

| Crashes within 25 m | Before | After | Change against matched streets (primary) | Empirical Bayes, matched-street rate | Empirical Bayes, fitted crash curve |
|---|---|---|---|---|---|
| Injury | 865 | 757 | -13% (-26% to +2%) | -10% (-22% to +1%) | -16% (-28% to -6%) |
| All reported | 1,724 | 1,422 | -19% (-27% to -9%) | -19% (-26% to -12%) | -22% (-29% to -15%) |
| Serious or fatal | 70 | 66 | +52% (-10% to +176%) | +45% (+1% to +91%) | -10% (-32% to +15%) |

- Before and after windows differ in length by corridor, so compare the change columns, not the raw counts.
- Regression to the mean is a live worry, because these streets started with about a third more injury crashes than their matches (865 against 646 at the matched rate), and injury
  crashes were drifting up 9% (-10% to +33%) against controls inside the before period. It does not explain the whole drop: matching on earlier crash rates gives -12%, dropping
  safety-program projects gives -12%, and the two Empirical Bayes versions give -10% and -16%. All but one of those intervals reach zero for injuries. For all reported crashes none do.
- **Serious and fatal crashes: no conclusion.** The methods disagree in sign, the counts are 70 and 66, and only a drop of about 60% or more would have been detectable. This should not be
  presented as good news or as bad news, but it does mean nobody can yet say these projects cut severe injuries.
- **Bike and scooter crashes: 38 before, 59 after. No effect claimed either way.** Without rider counts, more crashes may only mean more riders. (The 229 comparison streets were flat,
  at 25 to 36 a year.)
- The change belongs to the whole project (fewer lanes, new crossings, slower traffic), not to the bike lane alone, and traffic may have moved to other streets.

### 4. Pace: about 28 miles a year, so the plan finishes around 2054
- Inside Austin, counting each street once: 13.7 net new high-comfort miles a year in 2016-2020, 28.5 in 2021-2025, 26.6 so far in 2026 (to December 8).
- The ten-year trend is up 2.1 miles a year each year (0.2 to 4.0), but most of that is a step up in 2020-21. It was 39.5 in 2021, 30.1 in 2022 and about 24 in each of 2023, 2024 and 2025.
- Remaining: 768 mi (534 unfunded, 234 active or in construction). At the 2021-25 pace that is **about 2054**. At the 2016-20 pace, about 2083. 2021-25 is the fastest five years on record, so 2054 leans optimistic. Corrected after review: say 2054 to 2059. It would be 2042 if growth continued and 2046 at the City's own 40 miles a year.
- Three quarters of 2021-25 miles were City-led. The rest came from developers, the toll authority and the state.
- Dates are nearly complete in the tracker: 659 of 664 components, 99% of post-2016 miles with a real day. Weak spots: 63 are dated January 1 (34 of them January 1, 2000), and the tracker is not every
  facility. About 32% of the street miles that are calm only because of a bikeway have no dated record. Early years are probably undercounted, which would exaggerate growth.
- Miles here are after removing overlaps, so they are lower than the 399, 322 and 773 on the site. Projects on hold and components with no facility type are left out. Changing the overlap distance from 15 to 45 m moves the finish year by less than a year.

## What this means for "what to build first"
- Keep ranking packages by access. The evidence does not support ranking them by predicted ridership.
- Say plainly that Austin has built where people already bike, so simple before-and-after stories will flatter the network.
- A safety benefit is a sounder claim than a ridership one: "roughly 10 to 15% fewer injury crashes than similar streets, though the data
  cannot rule out no change". Leave out serious injuries and bike crashes.

## Limits that apply throughout
- Calm share is modeled. It lets a rider cross a big street at any corner, and it uses today's speeds, lanes and traffic for past years.
- Rolling back is partial: facilities with no dated record are treated as always there.
- The commuting and trip tests are observational. Neither has random or near-random variation in where links were built.
- ACS counts only the usual way to work. It says nothing about errands, school or riding for fun.

## What would change my mind
- For the premise: permanent counters or Strava on newly closed gaps against gaps still open, showing more riding within two years; or a repeat of the change test with ACS 2025-2029.
- Against it: the kiosk data also showing no response where links were closed.

## Changes from the plan
- Empirical Bayes was corrected after its first run. The crash curve is fitted on 0.3 mi pieces and was wrongly stretched to corridors several miles long, which
  predicted a third of the crashes seen (injury ratio 0.96). Pricing a corridor as several pieces gives 0.84, but that counts shared end intersections twice and so probably overstates the
  expected crashes. A third version using the matched streets' own rate gives 0.90. Treat the check as 0.84 to 0.96. The matched result, the primary one, was not touched.
- For the change test (1b) the planned area-based interval (1.04 to 1.31) was narrower than ACS sampling error allows, so the table uses the published margins of error instead.
- The follow-ups listed under "Additions" were chosen after seeing earlier results, and count for less.

## Reproduce
```bash
uv pip install --python .venv/bin/python statsmodels==0.15.0 pyfixest==0.70.1   # not in pyproject.toml
OMP_NUM_THREADS=2 .venv/bin/python -m atx_bike.packages.val_city acs acs_change od safety pace   # about 8 minutes
```
Extra downloads, cached in `data/outputs/packages/val_city/cache/`: ACS B08301 (2020-24 with margins of error, 2015-19) and B14007, and 2010 tract boundaries, from www2.census.gov.
Tables: `acs_*.csv`, `od_models.csv`, `safety_results.csv`, `safety_corridors.csv`, `pace_by_year.csv`, and `*_info.json`.

---

## Pre-specified tests (written 2026-12-25, before any outcome was compared with connectivity)

Seen before writing this: file layouts, two example ACS rows, citywide scooter/bike trip totals by year, citywide
crash totals by year, and the list of completed projects with dates. Not seen: any relation between connectivity and
bike commuting, any tract-pair trip count next to calm share, any crash count for a treated or control street.

Shared definitions. A route is "calm" when it uses only edges rated LTS 1 or 2 and is under 1.30 times the direct street
route. "Rolled back to date D" means every edge whose earliest matching Complete city component (protected, buffered,
neighborhood bikeway, or path; 20 m, 30 degrees, 25% overlap) finished after D goes back to its no-facility rating; paths
finished after D are closed. Facilities with no dated city record stay open, so the rollback is partial.

### Test 1. Bike commuting (ACS 2020-2024, block groups)
- Units: block groups whose centroid is in Austin full purpose, with at least 50 workers who travel to work and at
  least 20 short LODES jobs (300 m to 3 mi) at the home end.
- Outcome: estimated bike commuters (B08301_018). Exposure: workers who do not work at home (B08301_001 minus _021).
- Predictor: share of those short jobs with a calm route today.
- Model: Poisson pseudo-likelihood with log exposure as offset. ACS sampling error sits in the outcome, so it widens the
  interval but does not bias the slope. Errors: Conley, Bartlett kernel, 5 km. Precision weights from published margins
  of error are not used in the main model because they depend on the realized count and would bias it.
- Controls (full model): log density, zero-car share, log median income (with a missing flag), student share (B14007
  undergraduate plus graduate), log jobs within 3 mi, share of residents' jobs within 3 mi, mean direct distance of the
  short jobs, natural splines (3 df) of distance to downtown and to the UT campus.
- **Primary coefficient: connectivity in the full model.** Decision: "adds something" only if the 95% interval is above
  zero AND leave-one-area-out prediction (20 spatial clusters, Poisson deviance) improves over the same model without it.
- Comparisons: distance to downtown alone; connectivity alone; both; full with and without.
- Falsification: (a) the same model for transit, walking and drive-alone commuting; if connectivity "predicts" those as
  well as biking it is a marker of urban form; (b) add the future gain (full-plan share minus today's share). Places the plan will
  connect later should not already bike more. (c) use the network rolled back to 2022-07-01.
- Sensitivity: access version (share of all jobs within 3 mi reachable calmly, not only the jobs residents hold),
  negative binomial, tract aggregation, all-worker exposure, a 2-D spatial smooth.

### Test 2. Shared scooter and bike trips 2018-2022 (tract pairs)
- Units: ordered pairs of different 2010 tracts, both with at least 1,000 trip ends, centroids at most 8 km apart, zeros kept.
- Outcome: scooter plus dockless-bike trips. Predictor: share of sampled block-to-block routes (12 population-plus-jobs
  weighted points per tract) that are calm.
- Model A (cross-section): Poisson with origin and destination fixed effects, a 6-df spline of log street distance, and
  flags for crossing the river, I-35, MoPac, and for touching tracts. Errors clustered by origin and by destination.
  **Primary coefficient: calm share on the network rolled back to 2020-07-01.** Today's network is secondary.
- Model B (panel): pair, origin-by-year and destination-by-year fixed effects; calm share recomputed for each year. This
  asks whether pairs that became better connected gained trips.
- Falsification: add the later gain (today minus 2020). Links not yet built cannot have caused 2018-2022 trips; if they
  predict them, the city builds where people already ride.
- Decision: supports the premise only if A is positive with the interval above zero and the falsification term is clearly smaller.

### Test 3. Crashes before and after corridor projects
- Treated: street edges whose first high-comfort component is an on-street bikeway (Bike Lane types, one-way raised
  path, in-street path) completed 2022-07-01 to 2025-06-30; grouped by project, split when completion dates differ by over 90 days; at least 0.1 mi.
- Controls: unbuilt, unfunded plan streets (Problem units of at least 0.15 mi), up to 10 per corridor, speed within 5 mph,
  lanes within 1, daily traffic within a factor of 2, then nearest on speed, lanes, traffic and distance to downtown.
- Crashes: within 25 m of the street, dropping those nearest a freeway or ramp. Injury crash = any injury or death.
  Serious/fatal = suspected serious injury or death.
- Windows: up to 30 months before (ending 180 days before the first completion date, to skip construction) and up to
  30 months after the last; data used 2021-01-01 to 2026-09-30; same dates for a corridor's controls.
- **Primary: ratio of (after/before) in treated to (after/before) in controls, injury crashes**, one common ratio across
  corridors, 95% interval by resampling corridors, plus a placebo distribution from pretending controls were treated.
- Regression to the mean: (a) re-match with the before-period crash rate added; (b) Empirical Bayes before-after; (c) drop
  Vision Zero-sponsored projects; (d) placebo "effect" inside the before period.
- Bike and scooter crashes: counts shown only. No effect claimed. No ridership data, so no statement about risk per rider.

### Test 4. Delivery pace
- High-comfort: protected lanes, paved paths, neighborhood bikeways, trail bridges and crossings. Buffered and painted lanes and unpaved
  trails are listed separately. Components are laid down in date order; a stretch within 25 m of an earlier parallel one adds
  nothing, so rebuilds and two-sided drawings count once.
- Pace = net new miles a year, 2016-2025, and the last five years. Remaining plan is measured the same way.
- Finish year = 2026 plus remaining miles over pace, with a range from the slowest and fastest five-year averages.

### Additions made after seeing the Test 1 table, before running them (2026-12-25)
Test 1 came out just above zero with today's network and not with the 2022 network, so three follow-ups were fixed in advance:
- 1b, change over time: 2010 tracts, ACS 2015-2019 against ACS 2020-2024 (they share no survey years). Poisson with tract and period effects and period by
  distance to downtown; predictor = calm share on the network rolled back to 2017-07-01 and 2022-07-01. Same model for walking as a check. Raw totals by
  third of connectivity gain, with margins of error.
- 1c, timing: put the 2022 share and the gain since 2022 in one model. A gain built after the survey cannot have caused the commuting.
- 1d, a fair p-value: simulate bike commuters with no connectivity effect but the same skew and ACS sampling noise, 1,000 times, and see how
  often the main coefficient is as large; and drop each of the 20 areas in turn.
- Test 2 came out null, so three checks of the measure itself were fixed before running them: redraw the 12 points per tract and correlate the two
  calm shares; weight the sampled routes toward short ones (exp of minus distance over 1.5 km) for both calm share and distance; and show the river and freeway
  coefficients as a positive control, since a design that cannot see the river cannot see anything.
