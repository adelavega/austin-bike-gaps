"""Streets where a protected lane or path likely has money already, so the spending plan can leave them out.

The point of the plan is to show what new money should buy. A street the City is already paying for is not a good thing to
propose, so those streets are taken as built before anything is ranked, and the site hides them behind a switch.

A City project counts when all of these hold:

  1. it builds protected lanes or a path along the street, not just paint, signs, speed humps, one corner or a study
  2. it is on the City's 2026 mobility plan, or has construction money from a bond or a grant
  3. it is not on hold or cancelled

Projects that fail are in ``NOT_COUNTED`` with the reason, and stay on our list (research/not_funded_projects.csv). Being funded is not the same as being built:
nothing here counts as finished anywhere else on the site. What "funded" means for each street was read off three City sources
by hand in December 2026: the 2026 mobility plan, the map of bond projects, and the project tracker.

    python -m atx_bike.greenways.funded            # match City projects to streets: research/funded_projects.{csv,geojson} and not_funded_projects.csv
    python -m atx_bike.greenways.funded measure    # adds how many commuters each would help

The City's bond map names staff. Only the project number, name, status, money and dates are read.
"""

from __future__ import annotations

import csv
import sys
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT, LINES = ROOT / "research" / "funded_projects.csv", ROOT / "research" / "funded_projects.geojson"
LEFT = ROOT / "research" / "not_funded_projects.csv"
SERVER = "https://services.arcgis.com/0L95CJ0VTaxqcmED/arcgis/rest/services"
BONDS = ("InfrastructureProjectsBond", 0)
COVER = 0.6          # a block counts when the City project covers this much of what is left to do on it
PLAN = "https://services.austintexas.gov/edims/document.cfm?id=465499"
PAGES = "https://speakupaustin.org/"           # the City's pages for its big street projects
BOND = "Mobility bonds, amount not listed"


def record(number: str) -> str:
    """The City's public record of one bond project, for projects without a page of their own. Asks for no staff names."""
    return (f"{SERVER}/{BONDS[0]}/FeatureServer/{BONDS[1]}/query?where=projid%3D%27{number}%27&returnGeometry=false&f=html"
            "&outFields=projid,projname,projdesc,projphase,CONSTRUCTION_START_DATE,CONSTRUCTION_END_DATE,TOTAL_APPROP")


# key, street, from, to, what it builds, stage, money, dates, street names to match, mobility plan projects, bond project numbers, page
PROJECTS = [
    ("south-lamar", "S Lamar Blvd", "US 290", "Barton Springs Rd", "Protected bike lanes and wider sidewalks", "In design, with a public open house expected in early 2027", "$61M, mostly from the 2016 mobility bond, for the whole street",
     "Construction 2027 to 2030 south of Montclaire St, and 2029 to 2032 north of it", "^S Lamar Blvd", [], ["11887.003", "11887.009"], PAGES + "southlamar"),
    ("northcrest", "Northcrest Blvd", "W St Johns Ave", "US 183", "A two-way protected lane", "In planning or design", BOND, "", "^Northcrest", ["Northcrest Blvd. from St. Johns to US 183"], [], PLAN),
    ("cesar-chavez-east", "E Cesar Chavez St", "Pleasant Valley Rd", "US 183", "Protected lanes", "In design", "Includes a $4.1M federal grant", "Construction 2027 to 2028", "^E Cesar Chavez",
     ["Longhorn Dam Phase 2 / North Shore Trail between Pleasant Valley and 183"], ["10796.040"], PLAN),
    ("pleasant-valley-south", "S Pleasant Valley Rd", "Lakeshore Blvd", "E Oltorf St", "Protected lanes", "In planning or design", BOND, "", "^S Pleasant Valley", ["Pleasant Valley from Lakeshore to Oltorf"], [], PLAN),
    ("red-river", "Red River St", "Cesar Chavez St", "E 15th St", "Protected lanes", "On the plan, but work has not started north of 7th St", BOND, "", "^Red River",
     ["Red River St. from Cesar Chavez St. to 7th St.", "Red River St. from 7th St. to 10th St.", "Red River St. from 10th St. to 15th St."], [], PLAN),
    ("victory", "Victory Dr", "Panther Trl", "Redd St", "Protected lanes", "In planning or design", BOND, "", "^Victory", ["Victory Dr. / Pack Saddle Pass from Panther Tr. To Redd St."], [], PLAN),
    ("montopolis", "Montopolis Dr", "E Riverside Dr", "US 183", "Protected lanes", "In planning or design. Signals and crossings come first", BOND, "", "^Montopolis", ["Montopolis Dr - US183 to Riverside Drive"], [], PLAN),
    ("st-elmo", "E St Elmo Rd", "I-35", "S Pleasant Valley Rd", "Posts or curb along the painted lanes", "Under construction, as one of several streets", "2020 bond", "Done by fall 2027", "^E Saint Elmo", ["St. Elmo from IH-35 to Todd PV"],
     ["13229.004"], PLAN),
    ("highland-mall", "Highland Mall Blvd", "Airport Blvd", "Middle Fiskville Rd", "Protected lanes", "Under construction", "2020 bond", "2026 to 2027", "^[EW] Highland Mall Blvd",
     ["Highland Mall Blvd. from Airport Blvd. to Middle Fiskville Rd."], ["13229.014"], PLAN),
    ("oltorf-east", "E Oltorf St", "I-35", "Montopolis Dr", "Protected lanes", "In planning or design", "Partly from the 2020 bond", "", "^E Oltorf",
     ["Oltorf from I35 to Burleson Rd", "Oltorf from Burleson to Pleasant Valley", "Oltorf St. from Willow Creek Dr. to Montopolis Dr."], [], PLAN),
    ("south-first", "S 1st St", "W Slaughter Ln", "FM 1626", "Posts or curb along the painted lanes", "In planning or design", BOND, "Done by fall 2027", "^S 1st St", ["S 1st from Slaughter to 1626"], ["13229.004"], PLAN),
    ("mearns-meadow", "Mearns Meadow Blvd", "Parkfield Dr", "Rutland Dr", "A two-way protected lane", "In planning or design", BOND, "", "^Mearns Meadow|^Boyer", ["Mearns Meadow Blvd. from Parkfield Dr. to Rutland Dr."], [], PLAN),
    ("latta", "Latta Dr", "Muskdeer Dr", "Brush Country Rd", "Posts or curb along the painted lanes", "Under construction, as one of several streets", "2020 bond", "Done by fall 2027", "^Latta", [], ["13229.004"], record("13229.004")),
    ("burnet", "Burnet Rd", "W Koenig Ln", "MoPac", "Protected lanes or wide paths", "Under construction", "$83M from mobility bonds, for the whole street", "Done by 2028", "^Burnet Rd", [], ["11884.008", "11884.011", "11884.009"], PAGES + "burnet"),
    ("east-51st", "E 51st St", "I-35", "Berkman Dr", "Protected lanes", "Design is nearly done", "$17M, mostly from the 2012 bond", "Construction 2027 to 2029", "^E 51st", ["E 51st Street Revitalization"], ["5401.004"], PLAN),
    ("slaughter-i35", "Slaughter Ln", "S Congress Ave", "Bluff Springs Rd", "Protected lanes", "City sources disagree on whether it is finished", "2016 mobility bond", "", "Slaughter Ln", [], ["11890.011"], PAGES + "slaughterlane"),
    ("slaughter-west", "W Slaughter Ln", "Barstow Ave", "MoPac", "A path on each side", "Under construction or just finished", "2016 mobility bond", "", "Slaughter Ln", [], ["11890.013"], PAGES + "slaughterlane"),
    ("north-lamar-parmer", "N Lamar Blvd", "W Parmer Ln", "W Howard Ln", "Wide paths", "The City lists it as finished in December 2024", "2016 mobility bond", "", "^N Lamar Blvd", [], ["11883.010"], record("11883.010")),
    ("fm-969", "FM 969", "US 183", "Decker Ln", "Bike and walking facilities. The City's summary does not say which kind", "In design, to be built by the State", "$20M from the 2016 mobility bond", "Construction 2028 to 2032", "^FM 969", [], ["11891.003"], record("11891.003")),
    ("airport", "Airport Blvd", "E MLK Jr Blvd", "US 183", "Wide paths", "Under construction west of the MoKan Trail bridge", "$15M, mostly from the 2016 mobility bond", "East end starts in 2027 or 2028", "^Airport Blvd", [], ["11886.005", "11886.013", "11886.014"], PAGES + "airportblvd"),
    ("burleson", "Burleson Rd", "E Ben White Blvd", "McKinney Falls Pkwy", "Posts or curb along the painted lanes", "On the plan, but work has not started", BOND, "", "^Burleson", ["Buffered to Protected Group 2"], [], PLAN),
    ("riverside-east", "E Riverside Dr", "SH 71", "US 183", "Protected lanes", "In planning or design", BOND, "", "^E Riverside", ["Riverside Dr. from US 71 to US 183"], [], PLAN),
    ("frate-barker", "Frate Barker Rd", "Brodie Ln", "Menchaca Rd", "Protected lanes", "In planning or design", BOND, "", "^Frate Barker", ["Frate Barker Rd. from Brodie Ln. to Menchaca Rd."], [], PLAN),
]
# Streets with a City project that does not count. They stay on our list, and their cards say why.
# street, where, what stands in the way, what to tell a reader, street names to match, mobility plan projects, bond project numbers
NOT_COUNTED = [
    ("William Cannon Dr", "US 290 to Running Water Dr", "On hold", "The City set aside bond money here, then put the project on hold. It has no construction date.", "^[EW] William Cannon", [], ["11889.004", "11889.005", "11889.006"]),
    ("Quicksilver Blvd", "Bluff Springs Rd to S Pleasant Valley Rd", "On hold", "On the City's 2026 mobility plan, but on hold.", "^Quicksilver", ["Quicksilver from Bluff Springs to S. Pleasant Valley"], []),
    ("Airport Blvd", "E 45th St to E MLK Jr Blvd", "On hold", "The City set aside bond money here, then put the project on hold.", "^Airport Blvd", [], ["11886.004"]),
    ("N Lamar Blvd", "US 183 to W Rundberg Ln", "On hold", "The City set aside bond money here, then put the project on hold.", "^N Lamar Blvd", [], ["11883.003"]),
    ("South 5th", "Barton Springs Rd to Banister Ln", "Signs and paint only", "On the City's 2026 mobility plan, but for signs and markings only. Nothing in it slows or turns away cars.", "", [], []),
    ("Banister Ln", "Morgan Ln to Casey St", "Signs and paint only", "On the City's 2026 mobility plan, but for painted lanes only.", "^Banister", ["Banister Ln. from Morgan Ln. to Casey St."], []),
    ("Lakeline Blvd", "Lyndhurst St to W Parmer Ln", "Signs and paint only", "The City is widening this street with bike lanes, but does not say they will be protected.", "^Lakeline", [], ["12680.001"]),
    ("Pleasant Valley Rd", "E Cesar Chavez St to Webberville Rd", "Study only", "The City is paying for a study here, not for construction.", "^Pleasant Valley", [], ["13246.010"]),
    ("Dean Keeton St", "Guadalupe St to I-35", "Study only", "The City is redesigning this street for buses, with construction planned for 2028. Its study backs protected lanes, but no design is final, so this is a good time to ask for them.", "^[EW] Dean Keeton", [], ["13246.012"]),
    ("Menchaca Rd", "S Lamar Blvd to FM 1626", "Study only", "The City finished a plan for this street in 2020, but we found no construction money for it.", "^Menchaca", [], ["11897.001"]),
    ("S 1st St bridge", "W Cesar Chavez St to Barton Springs Rd", "Study only", "The City is paying for early engineering of a path here, not for construction.", "^S 1st St", ["South 1st Street Bridge (Between Barton Springs and Cesar Chavez)"], []),
    # the study's scope and its closed status are in the City's list of bond subprojects (data.austintexas.gov, x454-x7cu), the lack of money on its project page (ibb5-8dys there, September 2026)
    ("Nuckols Crossing Rd and E St Elmo Rd", "Todd Ln to S Pleasant Valley Rd, and Bluff Springs Rd to Salt Springs Dr", "Study only", "The City finished an early engineering study in 2023 for rebuilding this street. Its scope covered bike lanes and paths, but the City says no construction money has been set aside.", "^(?:Nuckols Crossing|E Saint Elmo)", [], ["13232.005"]),
    ("W 24th St", "Guadalupe St to N Lamar Blvd", "Cancelled", "The City had a bond project here and cancelled it.", "^W 24th", [], ["11888.003"]),
    ("Johnny Morris Rd", "FM 969 to Loyola Ln", "No word on bikes", "The City is rebuilding this street, but its summary does not mention bikes.", "^Johnny Morris", [], ["13232.003"]),
]
FIELDS = ["key", "street", "from", "to", "builds", "stage", "money", "dates", "source", "city_numbers", "on_2026_plan", "miles", "commuters", "units"]


@cache
def rows() -> tuple[dict, ...]:
    return tuple(csv.DictReader(open(OUT)))


@cache
def units() -> frozenset[int]:
    """Blocks of the shared network that City money will likely fix."""
    return frozenset(int(u) for r in rows() for u in r["units"].split())


@cache
def left() -> tuple[dict, ...]:
    return tuple(csv.DictReader(open(LEFT)))


def why_not(name: str, miles) -> str:
    """What to tell a reader about a City project on this street that does not count. ``miles``: block -> miles. Empty if there is none."""
    for r in left():
        mine = {int(u) for u in r["units"].split()}
        if r["street"] == name and not mine or mine and sum(m for u, m in miles.items() if u in mine) > 0.5 * sum(m for _, m in miles.items()):
            return r["say"]
    return ""


def bonds(numbers, fresh: bool = False):
    """Shapes of these bond projects, from the City's map."""
    import geopandas as gpd

    from atx_bike.config import load_config
    from atx_bike.ingest.arcgis import download_arcgis_layer

    cfg = load_config()
    f = cfg.raw_dir / "coa" / "bond_projects.parquet"
    if fresh or not f.exists():
        download_arcgis_layer(SERVER, *BONDS, f, out_fields="projid", force=fresh)
    g = gpd.read_parquet(f)
    g = g[g["projid"].isin(numbers) & g.geometry.notna()].to_crs(cfg.metric_crs)
    return g.assign(geometry=g.geometry.make_valid()).dissolve("projid").geometry


def match(fresh: bool = False) -> list[dict]:
    """Which blocks each City project covers."""
    import geopandas as gpd
    import numpy as np
    import pandas as pd
    import shapely

    from atx_bike.config import load_config
    from atx_bike.packages import corrections as cr

    cfg = load_config()
    P, _ = cr.load(keep_rail=True)
    todo = (P.edge_unit >= 0) & ~(P.edge_calm | P.edge_pipeline)
    line = gpd.read_parquet(cfg.processed_dir / "austin_network_edges.parquet", columns=["edge_id", "geometry"]).to_crs(cfg.metric_crs).set_index("edge_id").loc[P.edge_id[todo]].geometry.to_numpy()
    e = pd.DataFrame({"u": P.edge_unit[todo], "mi": P.edge_miles[todo]})
    label = P.units["label"].fillna("").reindex(e["u"]).to_numpy()
    plan = gpd.read_file(ROOT / "research" / "mobility_plan_2026.geojson").to_crs(cfg.metric_crs).set_index("name").geometry
    bond = bonds({n for p in PROJECTS for n in p[10]} | {n for p in NOT_COUNTED for n in p[6]}, fresh)
    all_ = e.groupby("u")["mi"].sum()

    def blocks(names, on_plan, numbers) -> list[int]:
        """Blocks of these streets that the project covers. With no shape to go by, every block of the street."""
        mine = pd.Series(label).str.contains(names).to_numpy()
        if not on_plan and not numbers:
            return sorted(set(e["u"][mine]))
        area = shapely.union_all([shapely.buffer(plan.loc[[n]].union_all(), 18) for n in on_plan] + [bond.loc[n] for n in numbers])
        mine = mine & shapely.intersects(line, area)
        on = shapely.length(shapely.intersection(line[mine], area)) / np.maximum(shapely.length(line[mine]), 1e-9) * e["mi"][mine]
        share = (on.groupby(e["u"][mine]).sum() / all_).dropna()
        return sorted(int(u) for u in share.index[share >= COVER])

    out, shapes, used = [], [], set()
    for key, street, a, b, builds, stage, money, dates, names, on_plan, numbers, page in PROJECTS:
        ids = [u for u in blocks(names, on_plan, numbers) if u not in used]
        assert ids, key
        used |= set(ids)
        out.append(dict(zip(FIELDS, (key, street, a, b, builds, stage, money, dates, page, " ".join(numbers), "yes" if on_plan else "", round(float(all_[ids].sum()), 2), "", " ".join(map(str, ids))))))
        shapes.append(shapely.line_merge(shapely.union_all(line[np.isin(e["u"], ids)])))
    with open(LEFT, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["street", "where", "why_not", "say", "city_numbers", "on_2026_plan", "units"])
        for street, where, why, say, names, on_plan, numbers in NOT_COUNTED:
            ids = [u for u in blocks(names, on_plan, numbers) if u not in used] if names else []
            assert ids or not names, street
            w.writerow([street, where, why, say, " ".join(numbers), "yes" if "2026 mobility plan" in say else "", " ".join(map(str, ids))])
    LINES.unlink(missing_ok=True)
    gpd.GeoDataFrame([{k: r[k] for k in ("key", "street", "from", "to")} for r in out], geometry=shapes, crs=cfg.metric_crs).to_crs(4326).to_file(LINES, driver="GeoJSON", COORDINATE_PRECISION=5)
    return out


def save(out) -> None:
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    rows.cache_clear()
    units.cache_clear()


def measure() -> None:
    """How many more commuters each project would give an easy ride, built alone on today's network."""
    from atx_bike.greenways import gaps

    f = gaps.Adds(0.0, funded=False)
    save([{**r, "commuters": round(f([int(u) for u in r["units"].split()])[1])} for r in rows()])


if __name__ == "__main__":
    if sys.argv[1:2] == ["measure"]:
        measure()
    else:
        save(match("fresh" in sys.argv[1:]))
    for r in rows():
        print(r["key"], r["miles"], r["commuters"], len(r["units"].split()))
