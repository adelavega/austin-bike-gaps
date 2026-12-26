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

---

# Results

Everything above this line is the plan as frozen on 25 Dec 2026 at 21:43 UTC (its fingerprint is in
`data/outputs/packages/val_metrobike/prespec.sha256`; the text has not been edited). Results labeled **exploratory**
were added after seeing the main result. Trip counts and trip times are observed. Calm status and routes are modeled.
Ranges in parentheses are 95% intervals from the leave-one-kiosk-out jackknife unless stated.

## 1. Primary test: not supported

**Kiosk pairs with no calm route under 1.30 times the direct distance have 24% more trips than similar pairs that have
one, with a range from 32% fewer to 127% more.** The interval includes zero, so by the rule set in advance the
assumption is *not supported*. It is not contradicted either.

Based on 716,590 trips over 7,090 ordered pairs of 94 kiosks and 29 months. 1,186 pairs (17%) have no calm route, and
they carry 92,520 trips (13%).

| No calm route under 1.30x (P1) | M1 distance only | M2 primary | M3 with area pairs |
|---|---|---|---|
| All pairs | +29% (-29 to +137) | **+24% (-32 to +127)** | +20% (-31 to +108) |
| Without pairs inside UT and West Campus | -7% (-23 to +13) | -8% (-26 to +14) | -11% (-30 to +12) |

The other two pre-specified measures, in M2:

| | Log detour ratio (P2), shown as effect of a 2x detour | Each high-stress mile on the direct route (P3) |
|---|---|---|
| All pairs | +8% (-51 to +136) | +13% (-19 to +59) |
| Without UT internal pairs | -16% (-37 to +11) | -18% (-34 to +2) |

**Why the range is so wide.** Half of all trips are inside UT and West Campus. The busiest pair in the system, 26th/Nueces
and Dean Keeton/Speedway (18,503 trips), counts as having no calm route: the calm way is 1.49 times as long because of
0.16 miles of moderately stressful street (West 26th and gaps on Dean Keeton). Dropping that one kiosk moves the main
estimate from +24% to -2% (-28 to +33).

**What can be ruled out.** The site counts a trip with no calm route as not rideable. Away from campus, the data are
inconsistent with a drop of more than about one quarter. A drop of about 10% fits well; so does no drop at all.

**Exploratory: every pair weighted about equally.** Because a handful of campus pairs decided the primary result, the
models were re-run with weights that stop busy pairs from dominating (variance = mean + 0.70 x mean squared). P1 becomes
-11% (-28 to +9) for all pairs and -10% (-26 to +9) off campus, still not distinguishable from zero. The graded measure
P2 does show up: a 2x detour goes with 24% fewer trips off campus (-40 to -5) and 30% fewer for all pairs (-47 to -7).

## 2. Placebo: the 1.30 rule does no better than fake networks

Off campus, 15% of the 200 fake networks gave a P1 effect at least as negative as the real one (the plan asked for under
5%). With all pairs, 99.5% did, since the real estimate is positive. With equal weights it was 50% (all pairs) and 16%
(off campus). **The placebo does as well, so P1 fails this test too.**

- *High-stress miles fail worse.* 94 to 100% of fake networks gave a more negative P3 effect than the real one in the
  main models. Miles on big roads may put people off, but knowing which big roads are calm adds nothing here.
- *The graded detour ratio is mixed.* 11% of fakes match it off campus with trip weights. With equal weights (exploratory)
  only 0.5 to 4.5% do, so it probably carries some real information.
- *Shuffled kiosk labels (500 draws, off campus).* P1 is beaten by 10%, P3 by none. This is a weaker test because it
  breaks the geography as well as the stress ratings.

Fake networks have more pairs with no calm route (35% vs 17%) because shuffling breaks up continuous routes, so the two
are not perfectly matched. Comparing model fit instead of effect size gives the same reading for P1 (23% of fakes fit
better off campus).

## 3. Subgroups: none of the predictions held

All differences are the first group minus the second, P1 in M2, off campus, trip-weighted. None is distinguishable from
zero in any weighting (largest z = 1.7 out of 32 comparisons).

| Prediction | Result |
|---|---|
| Electric less affected than classic | Electric -5% (-22 to +16), classic -18% (-40 to +12). Right direction, z = 1.2, only 6,759 classic trips |
| Casual riders more affected than members | Casual -5% (-20 to +13), annual and student members -14% (-40 to +24). Wrong direction, z = 0.5 |
| Long trips more affected than short | Long -10% (-37 to +29), short -10% (-33 to +21). No difference |
| Effect holds for transport-like trips | Transport-like -16% (-38 to +13), slow trips +7% (-12 to +30). Right direction, z = -1.5 |

Casual riders give one of the tighter estimates (87,332 trips, little campus influence) and it is close to zero. Since
July 2024 the fleet is essentially all electric, so results are mostly about e-bikes.

## 4. Openings: inconclusive, as expected

Rebuilding the network before each project gives 910 treated pairs touching 86 kiosks, more than expected, but they come
from only a few openings and timing is uncertain.

| Treated pairs after opening vs others | Change in trips | Smallest effect it could detect |
|---|---|---|
| All openings, all pairs (planned) | -13% (-32 to +11) | 42% |
| All openings, off campus (planned) | -5% (-23 to +17) | 35% |
| Barton Springs Rd path, early 2024, 208 pairs (exploratory) | +22% (-6 to +59) | 45% |
| Trinity, San Jacinto, Red River lanes, early 2025, 462 pairs (exploratory) | -23% (-46 to +10) | 66% |
| All except Waller Creek trail (exploratory) | -16% (-38 to +13) | 53% |

No opening shows a clear gain and the two largest point in opposite directions. The pre-trend check is flat (-6%, standard
error 7%), but the Barton Springs case has only two months of "before" data. The 140 pairs tied to the Waller Creek trail
have a single "after" month and probably a wrong "before" network, because part of that path likely existed already. Intervals
here use analytic errors that allow for shared kiosks, not the jackknife, and they do not account for the small number of
projects. A design that would miss anything under about 40% cannot say whether bike lanes raise bikeshare use. It also
cannot see growth that lifts a whole kiosk, which the kiosk-by-month effects absorb.

## 5. Is 1.30 the right cut-off?

**The bikeshare data do not support 1.30, or any sharp cut-off.** Trips by detour ratio, compared with pairs under 1.05:

| Calm route is | Pairs off campus | Trip-weighted, off campus | Equal weights, off campus (exploratory) |
|---|---|---|---|
| 1.05 to 1.10x | 978 | +10% (-9 to +33) | +3% (-13 to +23) |
| 1.10 to 1.20x | 1,156 | -8% (-22 to +7) | -10% (-24 to +6) |
| 1.20 to 1.30x | 542 | -2% (-24 to +26) | -10% (-32 to +19) |
| 1.30 to 1.50x | 456 | -6% (-30 to +26) | -10% (-31 to +17) |
| 1.50 to 2.00x | 470 | -14% (-34 to +11) | -21% (-36 to -3) |
| over 2.00x | 230 | -14% (-41 to +26) | -27% (-44 to -3) |

- Nothing changes at 1.30. The slide is gradual and small, and even past 2x most of the expected trips still happen.
- The best single cut-off is 1.10 off campus, but resampling kiosks puts it anywhere from 1.05 to 1.80.
- If a curve is needed, trips scale with (calm distance / direct distance) to the power -0.4, plausible range 0 to -0.7. That
  is 10% fewer at 1.3x and 24% fewer at 2x. It comes from the exploratory weights; trip weights give -0.26 and cannot
  exclude zero.

**Do high-stress miles predict better than the calm-detour rule?** On held-out pairs neither is useful. Share of
unexplained variation removed beyond distance:

| | Off campus, trip-weighted | Off campus, equal weights | All pairs, trip-weighted |
|---|---|---|---|
| Cut-off at 1.30 | 0.03% | 0.08% | 0.91% (wrong sign: more trips) |
| Log detour ratio | 0.06% | 0.40% | -0.35% |
| High-stress miles | 0.59% | 0.06% | 0.04% |
| Calm distance replaces direct distance | **-3.2%** | **-2.9%** | **-1.6%** |

High-stress miles win once, by a sliver, and fail the placebo. The clearest result is the last row: **how far apart
two places are by the direct street predicts trips better than how far apart they are by calm streets**, in every sample.
Blending the two, off-campus riders act as if a high-stress mile costs about 1.25 calm miles (trip-weighted, range 1.1 to 3
from resampling kiosks). With all pairs it ranges from 1 to 11, so it is not pinned down.

## 6. Trip times: riders mostly take the direct street

This was a pre-specified extra check, and it gives the most precise answer of all. On the 3,317 pairs with 20 or more trips on
the electric fleet, the fast-quartile trip takes 6.1 minutes per direct mile. Each extra mile the calm route would add
goes with only 0.4 more minutes. **That is what you would see if about 7% of riders took the calm way around (standard error 8
points, so no more than about 23%).** The median trip gives 0% (standard error 12). On pairs where the calm route is at least
10% longer it is 1% (standard error 9). The slope of log time on log detour is 0.03 (standard error 0.08), where 1 would mean
everyone detours.

Limit: this reads route choice from time, not GPS. If calm routes were ridden much faster (fewer lights), some
detouring would be hidden, but at a 1.3x detour they would need to be about 30% faster to hide it fully.

## 7. Other checks

- **All-mode commutes (negative control).** No calm route goes with 3% fewer all-mode commutes (-17 to +14), and 3% more
  off campus (-18 to +30), so P1 is not just picking up barriers. But the bike effect is not distinguishable from the
  all-mode one either (difference -11% off campus, -36 to +22). High-stress miles do differ: 26% fewer bike trips per mile relative to all-mode commutes (-43 to -4).
- **Site-style snapping to the nearest node** makes P1 weaker: +2% off campus (-17 to +26).
- **All distances, no lakefront pairs, each bike system alone**: P1 off campus stays between -10% and -6%, never distinguishable
  from zero.

**Exploratory lead: only the worst streets may matter.** The site treats LTS 3 (painted lanes and two-lane streets at about
30 to 35 mph) and LTS 4 (wider, faster) both as blocked. Splitting them, off campus:

| What blocks the calm route | Pairs | Trip-weighted | Equal weights |
|---|---|---|---|
| LTS 4, even if LTS 3 is allowed | 506 | -13% (-32 to +11) | -22% (-34 to -6) |
| LTS 3 only | 650 | -1% (-29 to +39) | +13% (-20 to +61) |

Counting only LTS 4 as stressful, no more than 5% of 200 fake networks fit as well off campus, and none did with equal
weights. With all pairs and trip weights it does not stand out (46% fit as well).
It is not driven by South Congress. But it was found after looking, the trip-weighted version includes zero, and the
two-weight cost model points the other way (it prefers a penalty on LTS 3 miles). Treat it as something to test on other
data, not a finding.

## What this does and does not say

- **It tests people who already ride.** Someone put off by traffic never rents a bike and is not in this file. Kiosk
  effects also absorb any kiosk where stress holds down all trips; South Congress kiosks have no calm route to most
  places and still get used. So the site's claim about who *would* ride is untested here, not refuted.
- **What it does undercut** is the claim that calm, direct routes shape where current e-bike riders go. Any such effect is
  small, gradual, and not specific to the 1.30 rule.
- **Weak power on the primary test.** A real effect of about 10 to 25% would often be missed. This is not evidence of zero.
- **Reach.** Only 11% of the site's short commutes and 7% of its everyday trips have both ends within 400 m of a kiosk. High-stress
  streets near kiosks are milder: 34% are posted at 40 mph or more, against 59% in the rest of Austin. Riders may tolerate Dean
  Keeton at 30 mph and not Slaughter Lane at 45. Nothing here should be carried to suburban arterials.
- **Remaining confounding.** The network ignores one-way streets. Sidewalk riding, bus service, full docks, bikes moved by truck and
  class schedules are not modeled. Kiosks were placed where biking already looked good. Student use of Annual passes
  is assumed.

## What it means for the package work

- Do not say that the 1.30 rule has been validated by ridership. Say it is a planning standard for people who will not
  ride in traffic.
- Report package rankings with a gradual decay (power -0.4, and 0 to -0.7 as the range) next to the 1.30 rule. If the ranking
  changes, the 1.30 rule is doing the deciding.
- Do not predict bikeshare gains from single projects using this model.

## Changes from the plan

- Pair totals replace pair-months for the jackknife, placebos and bootstrap, with each month's kiosk activity folded into the
  exposure. The two agree to within 0.006 in every coefficient checked (M2 P1: +24.2% monthly, +24.0% totals).
- Equal-weight models, single-event openings, and the LTS 3 / LTS 4 split were added after the primary result.
- Openings use analytic errors, not the jackknife. The kiosk bootstrap used 100 draws.

## Reproduce

`.venv/bin/python -m atx_bike.packages.val_metrobike stations exposure panel main placebo0 placebo1 qap groups race shape
openings events duration lodes sens reach stress4 stress4check placebo4`, from the repo root. About an hour on two cores. `stations` downloads
the City's 10-ft contours; kiosk coordinates come from the City's 2025-26 station layer, which the City labels
temporary, then the older kiosk table. The estimator matches `pyfixest` to 10 digits on the primary model. Outputs are in
`data/outputs/packages/val_metrobike/`.
