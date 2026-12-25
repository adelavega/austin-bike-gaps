# SB 441 (90R) and HB 4348 (89R): what they would block, as codable rules

Compiled 2026-12-25. Not legal advice.

**How each statement is sourced**

- **[P]** read directly on the primary page (Texas Legislature Online, City of Austin).
- **[S]** seen only through a web search tool's excerpt or summary. The page itself was not opened.
- **[R]** a reading or calculation made here, not a source.

The bill quotes in sections 1 and 2 are **[P]**. The FHWA road-diet guide is **[S]**: highways.dot.gov refused automated access.

## 1. Bill text

### SB 441 (90R), Sen. Bob Hall, introduced version, filed 2026-11-19 [P]

New Subchapter E, "Certain Roadway Projects Prohibited", Chapter 472, Transportation Code:

> Sec. 472.051. DEFINITION. In this subchapter, "roadway" means a road that has at least two clearly marked lanes for vehicular travel.

> Sec. 472.052. APPLICABILITY. This subchapter applies only to a roadway project that:
> (1) reallocates existing vehicular roadway space, including a turn lane, to another use, including a bike lane, restricted lane as defined by Section 224.151, bus or transit lane, sidewalk, pedestrian refuge island, transit stop, or parking space; or
> (2) narrows existing marked lanes on a roadway to reallocate roadway space for a use other than the creation of an additional general purpose lane.

> Sec. 472.053. CERTAIN ROADWAY PROJECTS PROHIBITED. A local governmental entity may not implement a roadway project described by Section 472.052 on a roadway maintained by the entity.

Enforcement (Sec. 472.055(a)):

> If the department receives a complaint or otherwise is informed that a local governmental entity has implemented or plans to implement a roadway project described by Section 472.052, the department shall investigate whether the roadway project violates Section 472.053.

The Transportation Commission decides and notifies the Texas Department of Housing and Community Affairs (TDHCA). The local government has 30 days to appeal (472.056-.057).

Penalty (Government Code 2306.111(k)):

> The department may not provide financial assistance to a local government if the Texas Transportation Commission notifies the department under Section 472.056(2), Transportation Code, that a roadway project of the local government violates Section 472.053, Transportation Code.

It lasts until the end of the local government's fiscal year after the one in which TDHCA got the notice, or until a successful appeal, whichever is earlier. The bill contains no fine and no other penalty.

Street closures (Sec. 311.007(a), a separate rule not tied to the housing penalty): a home-rule city may "vacate, abandon, or close a street or alley only if" it holds a hearing; petitions the Commission, showing the closure "would not increase vehicular congestion"; receives Commission approval; and receives "approval of two-thirds of the municipality's voters".

Effective date (Section 6):

> This Act takes effect immediately if it receives a vote of two-thirds of all the members elected to each house [...] If this Act does not receive the vote necessary for immediate effect, this Act takes effect September 1, 2027.

**Not in the bill:** any grandfather or savings clause, any population threshold, any exception for safety, accessibility, federal funding or voter-approved bonds, and any definition of "vehicular roadway space", "implement" or "local governmental entity".

### HB 4348 (89R), Rep. Giovanni Capriglione, 2025 [P]

The introduced and committee-report versions have the same operative text; the committee reported it without amendment. SB 441 is nearly word for word the same. The differences:

| | HB 4348 (2025) | SB 441 (2027) |
|---|---|---|
| Narrowing exception, 472.052(2) | "an additional vehicular, general purpose traffic lane" | "an additional general purpose lane" |
| Penalty falls on | "a local governmental entity" | "a local government" |
| Fallback effective date | September 1, 2025 | September 1, 2027 |

## 2. Decision rules

Quoted clauses are [P]. Every verdict is [R].

| # | Case | Verdict | Clause and conditions |
|---|---|---|---|
| 1 | Road diet: removing a through or turn lane for a bike lane | **Blocked** | 472.052(1): "reallocates existing vehicular roadway space, including a turn lane, to [...] a bike lane" |
| 2 | Narrowing lanes from 12 ft to 10-10.5 ft to fit a protected lane | **Blocked** | 472.052(2): "narrows existing marked lanes" for anything but another general purpose lane |
| 3 | Posts or curbs on an existing striped bike lane | **Not blocked**, if no vehicle lane line moves | Takes no vehicle space. If the buffer needs lane width, rule 2 applies. Residual risk: "existing marked lanes" is not limited to vehicle lanes. |
| 4 | Converting on-street parking to a bike lane | **Unclear**, leaning not blocked | "Vehicular roadway space" is undefined. 472.052(1) lists "parking space" as "another use", so parking looks distinct from vehicular space. But parked cars are vehicles. |
| 5 | Shared-use path behind the curb | **Not blocked**, if the curb stays put | Not existing roadway space. Moving the curb into a lane triggers rule 1 or 2. |
| 6a | Refuge island in a turn lane, including a center two-way turn lane | **Blocked** | 472.052(1) names both "turn lane" and "pedestrian refuge island" |
| 6b | Refuge island in a hatched, painted median | **Unclear** | Not a travel or turn lane, but may be "vehicular roadway space" |
| 7 | Off-street trail | **Not blocked** | Not on a "roadway". Street crossings follow 6a/6b. |
| 8a | Neighborhood bikeway: signs, markings, speed humps | **Not blocked** | Takes no space. A street without two marked lanes is also outside 472.051. |
| 8b | Neighborhood bikeway with traffic circles, bulb-outs or chicanes, on a street with marked lanes | **Unclear** | May reallocate roadway space |
| 8c | Neighborhood bikeway with a full street closure | **Blocked unless approved** by the Commission and two-thirds of city voters | 311.007(a). Applies to any street or alley, marked or not. Whether a partial diverter is a closure is **unclear**. |
| 9 | Any project on a TxDOT-maintained road | **Not blocked by this bill** | 472.053 covers only "a roadway maintained by the entity". TxDOT's own approval still controls. State roads the city maintains by agreement are unclear. |
| 10 | Contracted or under construction on the effective date | **Unclear**; no protection in the text | No grandfather clause. The ban is on "implement", and TxDOT must investigate projects an entity "has implemented or plans to implement". Work finished before the effective date looks safest. |
| 11 | Wide two-lane street with a centerline; bike lanes would use spare width | **Blocked** on a literal reading | Two marked lanes exist and each gets narrower: 472.052(2). Spare width is not an exemption. |
| 12 | Same street with no lane markings | **Not blocked** | Fails "at least two clearly marked lanes", 472.051 |
| 13a | Bike lane on newly added pavement | **Not blocked** | No existing space is reallocated |
| 13b | Bike lane on an existing shoulder | **Unclear**, leaning not blocked | A shoulder is not a marked travel lane, but may be "vehicular roadway space" |
| 14 | Project built by another body (e.g. CapMetro) on a city street | **Unclear** | The ban covers a roadway maintained by the entity that implements the project |

### As code

```
if closes_street_fully:                         CLOSURE_RULE  # rule 8c
elif maintained_by == TxDOT:                    NOT_BLOCKED   # rule 9
elif facility in {trail, path_behind_curb} and curb_unchanged:
                                                NOT_BLOCKED   # rules 5, 7
elif marked_vehicle_lanes < 2:                  NOT_BLOCKED   # rules 8a, 12
elif removes_through_or_turn_lane:              BLOCKED       # rules 1, 6a
elif narrows_any_marked_vehicle_lane:           BLOCKED       # rules 2, 11
elif facility == neighborhood_bikeway:
    UNCLEAR if takes_roadway_space else NOT_BLOCKED           # rules 8a, 8b
elif uses_parking or uses_shoulder or uses_painted_median:
                                                UNCLEAR       # rules 4, 6b, 13b
elif has_striped_bike_lane or adds_pavement:    NOT_BLOCKED   # rules 3, 13a
else:                                           UNCLEAR
```

Notes for the modeler [R]:

- Report a range: UNCLEAR counted as not blocked, then as blocked.
- `removes_...` and `narrows_...` depend on the design, which the segment attributes do not contain. Inferring them from lane count and pavement width is a modeling assumption and should be stated as one.
- Whether a street has lane markings decides rules 8a, 11 and 12. If the data lacks it, assuming residential streets are unmarked lowers the blocked total.
- Pavement width alone never makes a project "not blocked".
- Report segments under construction or contract separately. Do not assume they are exempt.

### Why rule 2 matters most in Austin [P]

Austin's 2023 Bicycle Plan names lane narrowing as a standard method:

> Most retrofit projects use 10' wide vehicle lanes (and in some cases narrower) to make space for protected bicycle lanes, sidewalks that need street space, pedestrian crossing islands and transit stations.

The plan also cites over 70 lane-conversion projects on 50 miles of streets, and 115+ parking modifications covering 80+ miles of bicycle lanes. (Another passage says "more than 10" lane-conversion projects for the same 50 miles.) The unclear parking case could therefore move the total a lot.

## 3. Status and history

- **SB 441:** filed Nov 19 2026; no other action; no companion listed [P]. The session convenes Jan 12 2027 [S].
- **HB 4348 (2025):** heard in House Transportation Apr 29; reported favorably 8-4 without amendment May 6; sent to Calendars May 10; no floor action recorded [P]. Its identical Senate companion, SB 1993 (Hall), was referred to committee and got no hearing [P].
- **2023:** SB 1293 (Hall) and HB 3281 (Leo-Wilson), with the same caption, were referred to committee and went no further [P].
- **Prospects:** no news coverage of SB 441 and no published estimate of its chances were found. The record shows three sessions of filings, with one committee approval and no floor vote.

HB 4348 witness list, Apr 29 2025 [P]:

| Position | Organizations |
|---|---|
| For | Texas TURF, Texans for Toll-free Highways, Grassroots America, Liberty in Action, Texas Eagle Forum, True Texas Project |
| Against | **City of Austin**, Houston, Dallas, Fort Worth, Garland, Texas Municipal League, Vision Zero Texas, Farm&City, Texas Housers, Dallas Housing Coalition, Disability Rights Texas |
| On the bill | TxDOT |

The committee analysis gives the author's reason: cities have "reduced the number of lanes open to vehicles on many heavily trafficked roads" while population growth requires more road capacity [P]. TURF called the 2025 bill a priority and said it was a Republican Party of Texas legislative priority [S]. The party's 2026 platform lists road diets among policies it opposes [S].

SB 2238 (Bettencourt, 2025) was described in some coverage as a lane-narrowing ban [S]. Its introduced text instead bars cities from prohibiting or fining a mode of transportation on a roadway [P]. It is not a precedent for these rules.

## 4. Road-diet volume thresholds

These cover **four-lane undivided to three-lane** conversions (one lane each way plus a center turn lane). Do not carry them over to five-to-three or six-to-four conversions without separate analysis.

| Threshold | Source | Label |
|---|---|---|
| "roadways with ADT of 20,000 vpd or less may be good candidates for a Road Diet and should be evaluated for feasibility" | FHWA Road Diet Informational Guide, 2014 (FHWA-SA-14-028), section 3.3.5 | [S] |
| Peak hour, per direction: probably feasible at or below 750; caution 750-875; less likely above 875 | Same guide, citing Iowa guidelines; assumes a 50/50 split and peak hour = 10% of ADT | [S] |
| Those peak-hour figures equal 15,000 and 17,500 vehicles/day | 750 x 2 / 0.10 and 875 x 2 / 0.10 | [R] |
| Local maximums: Pasadena 15,000; Lansing 18,000; Seattle 25,000 | Same guide, chart | [S] |
| Worked up to 23,000 | Kentucky study, 2011, cited in the guide | [S] |
| Upper comfort range "between 20 and 25,000 ADT" | Burden and Lagerwey, quoted in Venegas et al. 2024 | [S] |
| About 20,000 upper limit | MnDOT | [S] |

The 20,000 figure is a point for further study, not a promise of no delay. The 25,000 figure is one city's maximum, not an FHWA threshold.

**Suggested bands [R], a modeling choice and not a standard:** up to 15,000 feasible; 15,000-20,000 likely feasible, check the peak hour; 20,000-25,000 needs a corridor study; above 25,000 outside usual practice.

### Austin evidence

- **No Austin volume threshold for removing a lane was found.** The Bicycle Plan's web text says only that conversions follow "careful data collection and analysis" [P]. The Transportation Criteria Manual was not checked.
- **Barton Springs Road,** one lane each way for a 12-month pilot, city presentation Oct 17 2024 [P]: "Similar total travel times through corridor, on average"; "Longer queues at traffic signals, as expected"; "No apparent operational impacts on parallel corridors"; 17% fewer crashes; 474 fewer drivers per day going 10+ mph over the limit. No daily volume was given. An Urban Transportation Commission resolution says crashes fell 67% [P]; the city's own figure is 17%.
- **Citywide,** Bicycle Plan, citing a city report on lane conversions [P]: crashes down 25-40%, high-risk speeding down 90%.
- **Volumes,** FHWA Safety Compass, Winter 2016 [S]: 32 of 37 Austin conversions since 1999 were on roads under 15,000 vehicles/day. Austin's record is therefore mostly **below** 15,000.

## 5. Could not confirm

1. The meaning of "vehicular roadway space". It decides the parking, shoulder and painted-median cases.
2. How the act would treat projects under way on its effective date.
3. Whether the TDHCA ban reaches only aid to the city itself or also developers and nonprofits in the city, and how much money is at stake.
4. FHWA guide wording and chart values, checked against the document itself.
5. Austin's 2015 report, "Redesigning the Street": the city link tried returned 404, so corridor volumes and travel times are missing.
6. Any lane-removal volume threshold in Austin's Transportation Criteria Manual.
7. Whether road diets are among the Texas GOP's official priorities for the 90th session.

## 6. Sources

Read directly
- SB 441 (90R) text: https://capitol.texas.gov/tlodocs/90R/billtext/html/SB00441I.htm
- SB 441 (90R) history: https://capitol.texas.gov/BillLookup/History.aspx?LegSess=90R&Bill=SB441
- HB 4348 (89R) introduced: https://capitol.texas.gov/tlodocs/89R/billtext/html/HB04348I.htm
- HB 4348 (89R) committee report: https://capitol.texas.gov/tlodocs/89R/billtext/html/HB04348H.htm
- HB 4348 (89R) bill analysis: https://capitol.texas.gov/tlodocs/89R/analysis/html/HB04348H.htm
- HB 4348 (89R) witness list: https://capitol.texas.gov/tlodocs/89R/witlistbill/html/HB04348H.htm
- HB 4348 (89R) history: https://capitol.texas.gov/BillLookup/History.aspx?LegSess=89R&Bill=HB4348
- SB 1993 (89R) history: https://capitol.texas.gov/BillLookup/History.aspx?LegSess=89R&Bill=SB1993
- SB 1293 (88R) history: https://capitol.texas.gov/BillLookup/History.aspx?LegSess=88R&Bill=SB1293
- HB 3281 (88R) history: https://capitol.texas.gov/BillLookup/History.aspx?LegSess=88R&Bill=HB3281
- SB 2238 (89R) text: https://capitol.texas.gov/tlodocs/89R/billtext/html/SB02238I.htm
- Austin 2023 Bicycle Plan, web version: https://www.austintexas.gov/transportation-public-works/austin-bicycle-plan
- Vision Zero presentation, Oct 17 2024: https://services.austintexas.gov/edims/document.cfm?id=439161
- Urban Transportation Commission resolution 20241001-003: https://services.austintexas.gov/edims/document.cfm?id=438111

Seen only through search
- FHWA guide, feasibility chapter: https://highways.dot.gov/safety/other/road-diets/road-diet-informational-guide/3-road-diet-feasibility-determination
- FHWA guide, PDF: https://highways.dot.gov/sites/fhwa.dot.gov/files/2022-06/rdig.pdf
- FHWA Safety Compass, Winter 2016: https://highways.dot.gov/sites/fhwa.dot.gov/files/docs/newsletters/sc_vol10_is1/index.htm
- Venegas et al. 2024: https://journals.sagepub.com/doi/10.1177/03611981231193630
- MnDOT road diet summary: https://www.dot.state.mn.us/trafficeng/safety/road-diet-summary.html
- LegiScan, SB 441: https://legiscan.com/TX/bill/SB441/2027
- Texas TURF, 2025 session: https://www.texasturf.org/grassroots-action-center/2404-2025-89th-legislative-session
- Reform Austin on SB 2238: https://www.reformaustin.org/texas-legislature/republican-transit-bills-die/
- Republican Party of Texas 2026 platform: https://texasgop.org/wp-content/uploads/2026/07/2026-Republican-Party-of-Texas-Platform-As-Approved.pdf
