# Do Austin bikeshare riders choose calm, direct routes? (val_metrobike)

## Pre-specified plan (written 25 Dec 2026, before any pair-level trip count was tabulated)

What had been looked at before writing this: kiosk totals, monthly totals, member and bike types, trip-length
quantiles, and the calm-route measures for kiosk pairs. Not looked at: trips between any two kiosks.

**Question.** Holding constant how busy both kiosks are and how far apart they are, do fewer people ride between two
kiosks when there is no calm, direct route between them?

**Data rules.**
- Kiosks are matched to coordinates by name, not id (the two City tables disagree on ids 2498 and 3794, and id 10049
  moved in March 2026). Unmapped, test, event-valet and 13-day kiosks are dropped.
- Trips that start and end at the same kiosk are dropped. Trips over 24 hours are dropped.
- A kiosk is "open" from its first to last use, minus any gap longer than 14 days with no use. A pair-month counts only
  if both kiosks were open together for 10 or more days; the number of days is an offset. July 2024 (system swap) is
  dropped. June and July 2026 are missing from the City file.
- Pairs with a direct street distance from 300 m to 3 miles, the same range the site uses.
- Zero-trip pairs stay in.

**Calm measures.** From today's network (`edge_calm`). A kiosk can reach any network node within 75 m on foot.
- P1 (primary): no calm route under 1.30 times the direct distance (yes/no).
- P2: log of the calm detour ratio, capped at 3.
- P3: miles of high-stress street on the most direct route.

**Model.** Poisson pseudo-maximum-likelihood on trips per ordered pair per month, with origin-by-month and
destination-by-month fixed effects.
- M1: plus a natural spline (6 df) in log direct distance.
- M2 (primary): M1 plus log(direct / straight-line distance), river crossing, I-35 crossing, feet of climb on the
  direct route.
- M3: M2 plus fixed effects for each pair of areas (UT and West Campus, Downtown, East, South and Zilker, Lakeshore,
  West).
- Uncertainty: leave-one-kiosk-out jackknife (drops each kiosk as origin and destination), which allows pairs that
  share a kiosk to be correlated. Two-way clustered errors are reported next to it. The jackknife decides.

**Placebo.** 200 fake networks: calm status is shuffled among street pieces (about 300 m) of the same road class inside
the kiosk area, routes are recomputed, and P1, P2 and P3 are re-estimated. Trails stay calm because the class has no
variation. Second placebo: kiosk labels of the residualized calm matrix are permuted (500 draws).

**Decision rule.**
- *Supported*: P1 in M2 is negative with a 95% interval below zero; still negative in M3 and with UT and West Campus
  internal pairs dropped; and more negative than 95% of placebo networks.
- *Weakly supported*: the first condition holds but one of the others fails.
- *Not supported*: the interval includes zero. *Contradicted*: the interval is above zero.

**Predictions for subgroups, made in advance.**
- Electric bikes (vs classic, January to June 2024 only): a detour costs less effort, so the P1 effect should be
  smaller on electric bikes. Only about 8,000 classic trips exist, so expect low power.
- Members who are mostly students (Annual, Student, UT) should be less sensitive than casual riders (1-Day, Explorer,
  Pay-as-you-ride, 3-Day, Single). The file does not flag students after July 2024; Annual is a stand-in.
- Longer trips (1 to 3 miles) should be more sensitive than short ones (under 1 mile), where sidewalks and walking the
  bike are easy.
- Transport-like trips (direct distance / duration of 5 mph or more) should show the effect too. If it exists only in
  slower trips, it is people riding the lake trail for fun, not people choosing calm streets.

**Openings.** City projects marked Complete with a completion date from January 2024 to July 2026 that change calm
status inside the kiosk area. For each, the network is rebuilt as it was before completion. Treated pairs: the detour
ratio falls by 0.10 or more, or drops below 1.30. Model: PPML with pair-by-system, origin-by-month and
destination-by-month effects. Report treated pairs, treated kiosks, the smallest effect the design could detect
(2.8 standard errors), and a pre-trend check. Expectation: badly underpowered.

**Is 1.30 the right cut-off?**
- Trips by bins of the detour ratio (reference under 1.05), same M2 controls.
- Best single cut-off by profile likelihood over 1.05 to 2.0, with a kiosk bootstrap for how well it is pinned down.
- Horse race on held-out pairs (10 folds of unordered pairs, held-out Poisson deviance): cut-off at 1.30, best cut-off, log
  ratio, extra calm miles with exponential decay, high-stress miles, high-stress share, and a blended cost in which a
  high-stress mile counts as (1 + k) calm miles and riders take the cheapest mix. The k that fits best says how far
  people go out of their way: k = 0 means stress is ignored, very large k means calm-only.

**Extra checks that could break it.**
- Negative control: the same model on all-mode commutes (Census LODES 2024) between the areas around kiosks. Those are
  mostly car trips. If "no calm route" predicts fewer of those too, the measure is picking up barriers or land use, not
  bike stress.
- Trip times: if people take the calm route when it is longer, trips on those pairs should take longer than the direct
  distance implies. Slope of log fast-quartile duration on log detour ratio: 1 means everyone takes the calm route, 0
  means nobody does.
- Kiosk snapping the way the site does it (nearest node); all distances; each system separately; drop the lakefront.

**Reach.** Share of the site's short trips whose two ends are both near a kiosk, and how the streets differ.
