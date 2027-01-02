"""Prices, map details and hand-checked blocks for the bond problem, on top of the shared network (``problem``).

An independent street-by-street review found these (``research/red_team_built.md``, ``red_team_facts.md``):

  1. prices: path $6M a mile; no in-street retrofit above 25,000 vehicles a day; one-way streets pay for both directions
  2. a floor of $50,000 a job
  3. unnamed links under 100 m are map detail, not projects: passable from the start, except freeway ramps
  4. a few blocks with specific evidence are repriced, called calm, or taken off the menu
  5. road diets on streets too busy for one are priced as a path, by better traffic counts than the network has (``no_diet``)
     and blocks priced as a path for want of a count are tested again now that there is one (``recount``)
  6. streets that light rail or the I-35 rebuild will tear up are off the menu. They get no credit either: a rider still
     finds them as they are today. For light rail that is the first phase plus its priority extension north: Guadalupe to
     where it joins N Lamar, then N Lamar to Crestview. N Lamar south of there stays on the menu

It also found finished projects, speed limits and bus counts the network had wrong. Those are now fixed in the network
itself. What counts as already done is set in ``baseline``: finished or under construction, not "active".
"""

from __future__ import annotations

import copy
import re

import numpy as np
import pandas as pd

from atx_bike.config import load_config
from atx_bike.packages import traffic
from atx_bike.packages.buildability import Assume, parse_section
from atx_bike.packages.problem import Problem

PATH_PER_MILE = 6.0            # $M; was 4.7. Recent City projects run about $5.4M to $8.5M
DIET_PER_MILE = 0.6            # $M, the same as in ``opt_dollars``
MIN_JOB = 0.05                 # $M; a 200-foot link still needs a crew, signs and traffic control
INSTREET_MAX_AADT = 25_000     # above this, lanes and diets are priced as a path instead
SHORT_LINK_MI = 0.0625         # 100 m
FREEWAY = r"INTERSTATE|I-?H? ?35|MOPAC|FRNTG|SVRD|RESEARCH BLVD|US HWY|STATE HWY|BEN WHITE|ED BLUESTEIN|TOLL"
CALM_PIECES = (155142, 179728, 135330)   # Exposition at W 8th and Croftwood at Eskew: two lanes in City records, three in OpenStreetMap
REBUILT = "Project Connect|Capital Express Central"   # City project names on streets light rail and I-35 will rebuild
RAIL_BLOCKS = ("E Riverside Dr (S Congress Ave to Newning Ave)", "E Riverside Dr (Newning Ave to Alta Vista Ave)", "E Riverside Dr (Alta Vista Ave to S Interstate 35)")
RAIL_NORTH = r"^(?:W )?Guadalupe St\b"            # all of Guadalupe, which ends where it joins N Lamar near W 47th
RAIL_LAMAR = (3_354_450, 3_357_000)            # middles of N Lamar blocks, meters north: from that junction (the W 47th to W 51st block) to Airport Blvd, Crestview
OFF_MENU = {"S Lamar Blvd (Toomey Rd to N Lamar Blvd)": "S Lamar bridge, next to the Pfluger bike bridge"}
REPRICE = {"E Dean Keeton St (W Dean Keeton St to Park Pl)": 0.6, "E Dean Keeton St (Beanna St to Oldham St)": 0.6}   # $M a mile: parking has to move before posts can go in
# Streets the width and traffic rules send behind the curb, where City data shows lanes fit in the street. First two: the 2026 mobility plan
# (``research/mobility_plan_2026.md``). Treatment class, $M a mile, and the reason in the words of ``buildability``. St. Elmo's buffered
# lanes are on record but nobody has checked them on the ground, so it pays the full in-street rate, not the lower one for posts alone.
# Far West is the one stressful 30 mph street where the City's width records show a right-turn lane along both curbs
# (``TL-T-T-MED-T-T-TL``, 64 ft). The general rule only asks whether a through lane can go. Giving the two turn lanes to bikes keeps all
# four through lanes and leaves 24 ft, where we need 14. OpenStreetMap shows the same lanes, and a bike path that already crosses MoPac.
# South Congress at Williamson Creek: our street data counts only the four car lanes (48 ft). The state's bridge record has 71.8 ft from curb
# to curb, so bike space fits beside the car lanes and the bridge does not have to be widened. Measured on November 2025 aerial photos, the
# shoulders go from 11 and 10.5 ft at the south end to 7 and 5.5 ft at the north end, while a striped strip between the two directions goes
# from nothing to 11 ft. Shifting the car lanes into that strip makes the room. The City's tracker has an in-street path there, "Congress
# Ave. from Mockingbird Ln. to Wasson Rd.": posts on the pavement across the bridge, then 510 ft of raised path south of it. The rest of the
# 0.24 miles pays the in-street rate. Traffic (30,400 cars a day) is over our limit for in-street lanes, but no path fits behind a bridge rail.
# East Stassney from South Congress to I-35 is a road diet by choice, like ``DIET_ANYWAY``. The block by Mira Dr has the same six lanes as the
# one beside it, and was priced as a path only because the state's file had no count for it. So was the four-lane block east of I-35. It
# carries 16,700 cars a day: under ``DIET_CARS``, but over the 15,000 that ``buildability`` allows on a street with a median.
SHOULDERS = "the bridge has room for bikes beside its four car lanes, and a path is needed only south of it, 30,400 vehicles/day"
SHOULDERS_RATE = round((510 / 5280 * PATH_PER_MILE + (0.239 - 510 / 5280) * 0.6) / 0.239, 2)
TURN_LANES = "the right-turn lane along each curb becomes a bike lane, and all 4 through lanes stay, 16,145 vehicles/day"
IN_STREET = {"E Highland Mall Blvd (Highland Campus Dr to Middle Fiskville Rd)": (4, 0.6, "4 to 2 through lanes, 5,000 vehicles/day"),
             "E Saint Elmo Rd (S Industrial Dr to S Pleasant Valley Rd)": (2, 0.6, "posts or curb on the buffered lanes of a 50 ft street"),
             "Far W Blvd (Hart Ln to Wood Hollow Dr)": (4, 0.6, TURN_LANES), "Far W Blvd (near N Mopac Service Rd)": (4, 0.6, TURN_LANES),
             "S Congress Ave (E Mockingbird Ln to Ramble Ln)": (6, SHOULDERS_RATE, SHOULDERS),
             "E Stassney Ln (near Mira Dr)": (4, 0.6, "6 to 4 through lanes, 23,900 vehicles/day"),
             "E Stassney Ln (Conestoga Trl to Jacaranda Dr)": (4, 0.6, "4 to 2 through lanes, 16,700 vehicles/day")}
AS_PATH = ("Old Manchaca Rd (Menchaca Rd to Gamma Way)",)   # two lanes, so there is none to remove
# When a street is too busy for a road diet (``research/road_diets.md``). ``buildability`` decides what fits on the network's own
# traffic counts, and many of those are far too low. These two rules look again with the better counts in ``traffic``.
DIET_CARS = 18_000             # a two-way street with one lane each way left. Austin's finished conversions carried up to about 15,500
#                                and FHWA says 20,000 or less. One-way streets keep two or three lanes, so they are not held to this
#                                and no road goes from six lanes to four: we found no Austin street where the City has done it.
#                                East Stassney is the one exception
DIET_ANYWAY = ("S 1st St (near W Riverside Dr)", "S 1st St (near Copeland St)", "S 1st St (W Monroe St to W Gibson St)", "S 1st St (W Live Oak St to W Annie St)",
               "Jollyville Rd (Arboretum Blvd to Morado Cir)", "Jollyville Rd (Morado Cir to Hamilton Ln)", "Jollyville Rd (Balcones Woods Dr to Taylor Draper Ln)",
               "Windsor Rd (Hartford Rd to W 24th St)", "E Stassney Ln (Segment 1)", "E Stassney Ln (S Interstate 35 to S I-35 Svrd Nb)")   # over the line, kept as road diets by choice, with a note on the list
SAME_JOB = ("Menchaca Rd (Valley View Rd to Edgeware Dr)", "Menchaca Rd (Gathright Cove to Prather Ln)", "S 1st St (Hyde Park Pl to Great Britain Blvd)",
            "S 1st St (Elderberry Dr to Prince Valiant Dr)", "Lakeline Blvd (near Lyndhurst St)", "Lakeline Blvd (near N Lake Creek Pkwy)",
            "Montopolis Dr (Grove Blvd to Carson Ridge)")   # quieter blocks of a street that is over the line, built as one job with the rest


def short_links(prob: Problem) -> tuple[np.ndarray, np.ndarray]:
    """Unnamed links under 100 m. The first array (median gaps, driveways, turn lanes at a corner) is passable already;
    the second (freeway ramps and turnarounds) is not, and is not a project either. A reviewer looked at the ten such
    links on the first corrected list: none was a street."""
    u = prob.units
    k = ((u["kind"] == "unnamed") & (u["miles"] <= 0.08) & (u["austin_share"] >= 0.5) & ~u["pipeline"]).to_numpy()
    n = len(prob.indptr) - 1
    tail = np.repeat(np.arange(n), np.diff(prob.indptr))
    cols = ["name", "coa_full_street_name", "ctn_full_street_name"]
    f = load_config().outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet"
    E = pd.read_parquet(f, columns=["edge_id", *cols]).drop_duplicates("edge_id").set_index("edge_id").loc[prob.edge_id]
    nm = E["name"].fillna(E["coa_full_street_name"]).fillna(E["ctn_full_street_name"]).fillna("").str.upper()
    arc = pd.DataFrame({"n": tail, "e": prob.arc_edge, "u": prob.edge_unit[prob.arc_edge]})
    own = arc[(arc["u"] >= 0) & k[arc["u"]]][["n", "u"]].drop_duplicates()
    pr = own.merge(arc.rename(columns={"u": "u2"}), on="n")
    pr = pr[pr["u"] != pr["u2"]]
    pr["st"] = nm.to_numpy()[pr["e"]]
    pr = pr[pr["st"] != ""]
    fw = pr["st"].str.contains(FREEWAY).groupby(pr["u"]).mean()
    ramp = u["highway"].isin(["trunk_link", "motorway_link"]).to_numpy() | (pd.Series(np.arange(len(u))).map(fw).fillna(0).to_numpy() > 0.5)
    short = k & (u["miles"] <= SHORT_LINK_MI).to_numpy()
    return np.flatnonzero(short & ~ramp), np.flatnonzero(k & ramp)


def off_menu(u: pd.DataFrame) -> np.ndarray:
    """Units that light rail or I-35 will rebuild, and the bridge that has a better one beside it."""
    return rebuilt(u) | u["label"].fillna("").isin(list(OFF_MENU)).to_numpy()


def rebuilt(u: pd.DataFrame) -> np.ndarray:
    """Units on the light rail route (first phase and the extension to Crestview) or in the I-35 rebuild."""
    lab = u["label"].fillna("")
    north = lab.str.startswith("N Lamar Blvd") & ~lab.str.contains("Service") & u["y"].between(*RAIL_LAMAR)
    return (u["active_project"].fillna("").str.contains(REBUILT) | lab.isin(RAIL_BLOCKS) | lab.str.contains(RAIL_NORTH) | north).to_numpy()


def _blocks() -> pd.DataFrame:
    return pd.read_parquet(load_config().outputs_dir / "packages" / "buildability" / "units_buildability.parquet")


def no_diet(b: pd.DataFrame | None = None) -> pd.Series:
    """Blocks where ``buildability`` would take out a car lane and the traffic says no. By unit: "six", "cars", or empty."""
    b = _blocks() if b is None else b
    lab, diet = b["label"].fillna(""), b["treatment_class"] == 4
    six = b["treatment_reason"].fillna("").str.startswith("6 to 4")
    two_way = ~b["cross_section"].fillna("").str.startswith("OW")
    busy = (two_way & (traffic.cars().reindex(b.index) >= DIET_CARS)) | lab.isin(SAME_JOB)
    return pd.Series(np.select([~diet | lab.isin(DIET_ANYWAY + tuple(IN_STREET)), six, busy], ["", "six", "cars"], ""), b.index)


def recount(b: pd.DataFrame | None = None) -> pd.Series:
    """Blocks ``buildability`` priced as a path only because the network had no traffic count for them, tested again with the counts
    in ``traffic``. Same width and traffic rules as there, plus the two in ``no_diet``. By unit: the reason in words, starting with
    "4 to 2 through lanes" and the like where a road diet fits. Blocks that still have no count, or no lanes on record with the City
    (mostly freeway frontage roads), are left out."""
    b = _blocks() if b is None else b
    A, cars = Assume(), traffic.cars().reindex(b.index)
    b = b[b["treatment_reason"].fillna("").str.contains("no traffic count") & ~b["label"].fillna("").isin(IN_STREET) & cars.notna()]
    say = {}
    for i, r in b.iterrows():
        n, s = cars[i], parse_section(r["cross_section"])
        if s is None:
            continue
        over = f"{n:,.0f} vehicles/day is over the lane-removal cap"
        lanes, one = s["nT"], s["one_way"]
        left = max(lanes - 1, 1) if one else {3: 2, 4: 2, 5: 2, 6: 4, 7: 4, 8: 6}.get(lanes, lanes)
        undivided = lanes <= 4 and not (s["nC"] or s["med"] or one)
        turn = max(s["nC"], 0 if s["med"] or one else 1)
        spare = r["pavement_width_ft"] - (A.lane_fast if r["speed_mph"] > 40 else A.lane) * left - A.turn * turn
        if left == lanes:
            say[i] = "no spare width, and no through lane to take out"
        elif spare < A.side * (1 if one else 2):
            say[i] = "no spare width, even with a car lane taken out"
        elif lanes == 6 and not one:
            say[i] = f"six car lanes, and {over}"
        elif r["label"] in SAME_JOB or (n >= DIET_CARS and not one):
            say[i] = f"room for a road diet, but {over}"
        elif n > left * (A.diet_4u if undivided else A.diet_other):
            say[i] = f"no spare width, and {over}"
        else:
            say[i] = f"{lanes} to {left} through lanes" + (" plus a turn lane" if turn else "") + f", {n:,.0f} vehicles/day"
    return pd.Series(say, dtype=object)


def corrected(prob: Problem, c: pd.DataFrame, *, prices: bool = True, one_way=None, keep_rail: bool = False) -> tuple[Problem, pd.DataFrame]:
    """Corrected copies of the problem and the cost table (``opt_dollars.load``)."""
    p, c, u = copy.copy(prob), c.copy(), prob.units.copy()
    p.cache = {}
    p.edge_calm = prob.edge_calm | np.isin(prob.edge_id, CALM_PIECES)
    free, ramps = short_links(prob)
    p.edge_calm |= np.isin(prob.edge_unit, free)
    # a unit costs, and is as long as, what is still left to do on it
    has = prob.edge_unit >= 0
    todo = ~(p.edge_calm | p.edge_pipeline)
    n = len(u)
    full = np.bincount(prob.edge_unit[has], prob.edge_miles[has], n)
    left = np.bincount(prob.edge_unit[has & todo], prob.edge_miles[has & todo], n)
    r = np.where(full > 0, left / np.maximum(full, 1e-12), 1.0)
    r[u["pipeline"].to_numpy(bool)] = 1.0
    u.loc[r < 0.15, "pipeline"] = True
    u.loc[ramps, ["plan_share", "austin_share"]] = 0.0
    if not keep_rail:
        u.loc[off_menu(u), ["plan_share", "austin_share"]] = 0.0
    lab = u["label"].fillna("")
    if prices:
        mi, k = u["miles"].to_numpy(), c["treatment_class"].to_numpy()
        rate = c["cost"].to_numpy() / np.maximum(mi, 1e-9)
        path = np.isclose(rate, 4.7, atol=0.01)
        busy = np.isin(k, (2, 3, 4)) & (u["aadt"].to_numpy() > INSTREET_MAX_AADT)
        busy |= lab.isin(AS_PATH).to_numpy() | no_diet().reindex(u.index).fillna("").ne("").to_numpy()
        if one_way is not None:
            w = np.zeros(n, bool); w[one_way] = True
            rate = np.where(w & ~busy, 2 * rate, rate)
        rate = np.where(path | busy, PATH_PER_MILE, rate)
        again = recount()
        again = u.index.isin(again.index[again.str.contains(" through lanes")])   # a road diet after all
        rate = np.where(again, DIET_PER_MILE, rate)
        rate = lab.map(REPRICE | {k: v[1] for k, v in IN_STREET.items()}).fillna(pd.Series(rate, index=u.index)).to_numpy()
        old = c["cost"].to_numpy()
        c["cost"] = rate * mi
        for s in ("low", "high"):
            c[s] = c[s] * np.where(old > 0, c["cost"] / np.maximum(old, 1e-12), 1.0)
        c["treatment_class"] = lab.map({k: v[0] for k, v in IN_STREET.items()}).fillna(pd.Series(np.where(again, 4, np.where(busy, 6, k)), index=u.index)).to_numpy()
        for s in ("sb441_blocked_low", "sb441_blocked_high"):   # a path behind the curb takes no traffic lane
            c[s] = c[s].fillna(False).astype(bool) & ~busy
    for s in ("cost", "low", "high", "miles"):
        c[s] = c[s] * r
    if prices:
        up = np.maximum(c["cost"].to_numpy(), MIN_JOB) / np.maximum(c["cost"].to_numpy(), 1e-12)
        for s in ("cost", "low", "high"):
            c[s] = np.where(c[s] > 0, c[s] * up, MIN_JOB)
    u["miles"] = u["miles"] * r
    p.units = u
    return p, c


def reasons() -> pd.Series:
    """Why each unit got its treatment: from ``buildability``, with the better traffic counts, and with the streets in ``IN_STREET``,
    ``no_diet`` and ``recount`` put right."""
    b = _blocks()
    cars, why, no = traffic.cars().reindex(b.index), b["treatment_reason"].fillna(""), no_diet(b)
    # a street that was too busy for a road diet stays too busy, so a lower number does not replace a higher one there
    say = cars.where(~(why.str.contains("over the lane-removal cap") & (cars < b["aadt"])), b["aadt"])
    why = pd.Series([w if n != n else re.sub(r"[\d,]+(?= vehicles/day)", f"{n:,.0f}", w) for w, n in zip(why, say)], b.index)
    again = recount(b)
    why.loc[again.index] = again
    why = why.mask(no == "six", [f"six car lanes, and {n:,.0f} vehicles/day is over the lane-removal cap" for n in cars.fillna(0)])
    why = why.mask(no == "cars", [f"room for a road diet, but {n:,.0f} vehicles/day is over the lane-removal cap" for n in cars.fillna(0)])
    return b["label"].map({k: v[2] for k, v in IN_STREET.items()}).fillna(why).rename("treatment_reason")


def for_page(prob: Problem) -> Problem:
    """The network in the form the resident page needs: the tiny map links are open and the full plan includes what is open."""
    p = copy.copy(prob)
    p.cache = {}
    p.edge_calm = prob.edge_calm | np.isin(prob.edge_id, CALM_PIECES) | np.isin(prob.edge_unit, short_links(prob)[0])
    p.edge_pipeline = prob.edge_pipeline & ~p.edge_calm
    p.edge_plan = prob.edge_plan | p.edge_calm | p.edge_pipeline
    return p


def load(*, keep_rail: bool = False) -> tuple[Problem, pd.DataFrame]:
    """The bond problem with its prices. ``keep_rail`` leaves the streets light rail and I-35 will rebuild on the menu."""
    from atx_bike.packages import opt_dollars as od

    prob, c = od.load_raw()
    return corrected(prob, c, one_way=od.one_way_units(prob, c), keep_rail=keep_rail)
