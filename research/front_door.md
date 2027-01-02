# From Your Door: Address-Level Bike Access Explorer

*Updated January 2027. Public page: [`docs/front-door.html`](../docs/front-door.html). Build script: [`scripts/17_build_front_door.py`](../scripts/17_build_front_door.py).*

## Overview

The **From Your Door** tool lets any Austin resident tap their home location (or search an intersection) to see what destinations are reachable via a calm, direct bike route within 3 miles (or 1, 2 or 5 miles, whichever range they pick)—today, after projects currently under construction finish, after the **first $40M of our spending list**, and after the **Full 2023 Bike Plan**. It also computes which single missing street link (or pair of connected links) would unlock the most nearby destinations from that exact address.

All routing runs locally inside the browser with no external requests, so a visitor's location never leaves their device unless they choose to copy and share a link.

---

## Findings Across 500 Randomly Sampled Austin Homes

To see how much difference single gap closures make across the city, we ran the same address-level calculation for 500 homes sampled in proportion to Census block population within Austin city limits (95% bootstrap confidence intervals reflect sampling variation only, not map-data errors):

- **A single link usually makes a meaningful difference:** Fixing the best single missing link adds at least **5 percentage points** of calm nearby access for **67% of residents** (63%–71%) and at least **10 points** for **41%**. The median gain from one link is **8.3 points**.
- **Sometimes two links are needed together:** For **33% of residents** (29%–37%), no single link adds 5 points. For roughly half of that group (**16% of all residents**, 13%–20%), a specific pair of connected links unlocks at least 5 points where neither link does much alone. About 10% of all residents need a pair on two different streets (the rest involve two contiguous stretches of the same arterial).
- **One link is a strong first step, not the whole network:** Among the 93% of residents who still have 10+ points to gain, the single best link closes a median of **22%** of the gap between today's network and the Full Bike Plan.
- **Impact of the first $40M of our list:** Adding its @@MI miles ([`one_list.csv`](one_list.csv), lanes and Neighborhood Bikeways together), plus the City projects that likely have money already, raises average calm access from **48% to @@MEAN%** (after projects currently under construction finish). Before January 2027 this page used an older list of protected lanes only, which reached 62% under this measure. That list also had road diets on streets we now think are too busy for one. Neighborhood Bikeways barely show here, because most of their streets already count as calm.

*"Percentage points of calm access" averages, across seven destination categories (jobs, schools, parks, transit, groceries, clinics, and libraries), the share within 3 miles reachable on a low-stress route no more than 30% longer than the direct street route. All figures reflect modeled access rather than observed ridership.*

| Metric (500-Home Sample) | Built Today | Construction Done | + First $40M of Our List (@@MI mi) | Full Bike Plan |
|---|---:|---:|---:|---:|
| Mean share of nearby places reachable calmly | 45% | 48% | @@MEAN% | 95% |
| Median share reachable calmly | 45% | 50% | @@MED% | 99% |
| Residents nearly boxed in (< 5% reachable) | 18% | 15% | @@U5% | 1% |

### How Often a Single Link Is Not Enough

| Best Single Link Adds Less Than | Starting Today | ...and a Connected Pair Adds at Least That Much | After Construction | ...and a Connected Pair Adds at Least That Much |
|---|---:|---:|---:|---:|
| 1 percentage point | 4.4% | 3.8% | 5.4% | 4.2% |
| 2 percentage points | 12.0% | 8.0% | 12.2% | 7.8% |
| 5 percentage points | 32.8% | 15.8% | 31.2% | 13.4% |

- **Boxed-in neighborhoods see the biggest jump:** Roughly one in six residents (18%) can calmly reach under 5% of nearby destinations today. For those homes, fixing their single most important missing link adds a median of **20 percentage points** of access.
- **Most top local gaps are unfunded:** The top missing link for a resident is currently under construction only **7%** of the time, listed as an Active City design project **25%** of the time, unfunded in the Bike Plan **63%** of the time, and omitted from the Bike Plan entirely **5%** of the time.

---

## Verification & Technical Checks

| Check | Result |
|---|---|
| Browser routing vs. Python full-network model (24 homes × 4 network stages) | 819 of 840 counts identical (21 minor job-count boundary differences, max 3.8%) |
| Single-link gain: browser vs. Python | 700 of 707 identical |
| Connected-pair identification vs. exhaustive search (26 homes) | 26 of 26 agreed |
| Desktop & mobile UI verification (390×844 and 1280×800, light & dark) | 120 of 120 checks passed; zero console errors or network requests |
| Bundle size | 2.54 MB uncompressed (~1.35 MB gzipped) |

---

## Limitations

- **Permissive crossings:** The browser model allows crossing busy streets at intersections and treats parking lots and driveways as calm, and does not penalize hills, summer heat, or pavement condition.
- **Mapped apartment exits:** Multi-family complexes with unmapped rear bike/pedestrian connections may appear boxed in; moving the map pin to the nearest public street resolves this.
- **Partial Bike Plan treatments:** Thirty planned Bike Plan links (11.4 miles) would remain high-stress under currently planned treatments; the page flags these explicitly.
- **Stricter baseline than the Bike Plan evaluation:** Like the Spending Plan, this page counts only completed bikeways and projects already under construction as built—excluding Active projects still in study or design—so its baseline differs slightly from the main Bike Plan evaluation page.
- **OpenStreetMap POI completeness:** Groceries, clinics, and libraries come from OpenStreetMap and may omit some smaller locations.

To rebuild the HTML page from local pipeline outputs, run `.venv/bin/python scripts/17_build_front_door.py`.
