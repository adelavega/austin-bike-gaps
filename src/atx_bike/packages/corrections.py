"""The bond problem after an independent review found errors in it (``research/red_team_built.md``, ``red_team_facts.md``).

Nothing in the published pipeline changes. This module takes the shared problem and returns a corrected copy:

  1. everyday trips use bus stops with correct weekday departures
  2. work the City already lists as active, under construction or complete counts as funded even where the published
     matching missed it (long or curved projects, and a sort that drops the project phase)
  3. where the network had no speed limit and assumed one, the City's own limit is used; streets that are calm at that
     limit are not bought again, and streets that are stressful at it are closed (a street name match is required, so an
     alley does not inherit the arterial next to it)
  4. prices: path $6M a mile; no in-street retrofit above 25,000 vehicles a day; one-way streets pay for both directions
  5. a floor of $50,000 a job
  6. unnamed links under 100 m are map detail, not projects: passable from the start, except freeway ramps
  7. nine blocks with specific evidence are repriced or taken off the menu
"""

from __future__ import annotations

import copy
import pickle

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from atx_bike.config import load_config
from atx_bike.network.lts import score_segment_lts
from atx_bike.packages.problem import Problem

PATH_PER_MILE = 6.0            # $M; was 4.7. Recent City projects run about $5.4M to $8.5M
MIN_JOB = 0.05                 # $M; a 200-foot link still needs a crew, signs and traffic control
INSTREET_MAX_AADT = 25_000     # above this, lanes and diets are priced as a path instead
FUNDED = ("Active", "Construction", "Complete")
FACILITY = "Protected|Trail - Shared|Trail - Bridge|Trail - Tunnel|Trail - Grade|Neighborhood Bikeway"
NOT_FUNDED = (2278, 2294, 1724, 2107, 2264)   # tracker says Active, but only a study, a held or a cancelled project: Loop 360, Brodie, YBC, Menchaca, W William Cannon
BUILT_SERVICE = "Moped_Project_Components_Complete_and_Construction_(Public_view)"
CALM_BY_LANES = (5617, 5030)       # Exposition at W 8th and Croftwood at Eskew: two lanes in City records, three in OpenStreetMap
SHORT_LINK_MI = 0.0625             # 100 m
FREEWAY = r"INTERSTATE|I-?H? ?35|MOPAC|FRNTG|SVRD|RESEARCH BLVD|US HWY|STATE HWY|BEN WHITE|ED BLUESTEIN|TOLL"
OFF_MENU = {61: "light rail will rebuild E Riverside", 376: "light rail will rebuild E Riverside", 2303: "light rail will rebuild E Riverside",
            586: "S Lamar south of the river is funded", 1811: "S Lamar bridge, next to the Pfluger bike bridge", 4507: "S Lamar bridge approach"}
REPRICE = {1780: 0.6, 1832: 0.6}   # E Dean Keeton, $M a mile: parking has to move before posts can go in
AS_PATH = (241,)                   # Old Manchaca has two lanes, so there is none to remove
SPEED_SERVICE = "Comprehensive_Transportation_Network_Maint_Speed_Limitview"


def _pieces(geoms):
    """Lines cut into short straight pieces, so direction is local (whole-line direction misses curved projects)."""
    a, b, k = [], [], []
    for i, g in enumerate(geoms):
        if g is None or g.is_empty:
            continue
        for ln in getattr(g, "geoms", [g]):
            c = shapely.get_coordinates(shapely.segmentize(ln, 15.0))
            a.append(c[:-1]); b.append(c[1:]); k.append(np.full(len(c) - 1, i))
    return np.vstack(a), np.vstack(b), np.concatenate(k)


def _match(edges: np.ndarray, lines, *, buffer_m: float = 20.0, angle: float = 25.0, n: int = 5):
    """(edge, sample, line, distance) for every line running along an edge near each of ``n`` sample points."""
    a, b, k = _pieces(lines)
    ls = shapely.linestrings(np.stack([a, b], 1))
    bear = np.degrees(np.arctan2(b[:, 1] - a[:, 1], b[:, 0] - a[:, 0])) % 180
    tree, out = shapely.STRtree(ls), []
    for j, f in enumerate(np.linspace(0.1, 0.9, n)):
        p, q, o = (shapely.line_interpolate_point(edges, x, normalized=True) for x in (f, f + 0.05, f - 0.05))
        eb = np.degrees(np.arctan2(shapely.get_y(q) - shapely.get_y(o), shapely.get_x(q) - shapely.get_x(o))) % 180
        i, t = tree.query(p, predicate="dwithin", distance=buffer_m)
        d = np.abs(eb[i] - bear[t]); d = np.minimum(d, 180 - d)
        ok = d <= angle
        out.append(pd.DataFrame({"edge": i[ok], "s": j, "line": k[t[ok]], "d": shapely.distance(p[i[ok]], ls[t[ok]])}))
    return pd.concat(out, ignore_index=True)


def _name_key(s: pd.Series) -> pd.Series:
    """The distinctive word of a street name, for a loose match between two City naming styles."""
    drop = r"\b(?:N|S|E|W|NORTH|SOUTH|EAST|WEST|ST|STREET|RD|ROAD|DR|DRIVE|LN|LANE|AVE|AVENUE|BLVD|BOULEVARD|PKWY|PARKWAY|CIR|CIRCLE|CT|COURT|CV|COVE|TRL|TRAIL|WAY|PL|PLACE|LOOP|PASS|BND|BEND|RUN|HWY|EXPY|TRACE|TRCE|SKYWAY|SKWY|HOLLOW|HOLW|TER|TERRACE|SQ|SQUARE|XING|CROSSING|PT|POINT|PATH|SVRD|FRNTG|NB|SB|EB|WB)\b"
    return s.fillna("").astype(str).str.upper().str.replace(drop, " ", regex=True).str.replace(r"[^A-Z0-9]+", "", regex=True)


def edge_corrections(prob: Problem, *, force: bool = False) -> pd.DataFrame:
    """Per edge of ``prob``: funded work the matching missed, and calm or stressful at the City's limit. Cached."""
    from atx_bike.ingest.arcgis import download_arcgis_layer

    cfg = load_config()
    f = cfg.outputs_dir / "packages" / "edge_corrections.parquet"
    if f.exists() and not force:
        return pd.read_parquet(f)
    E = gpd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet").to_crs(cfg.metric_crs)
    E = E.drop_duplicates("edge_id").set_index("edge_id").loc[prob.edge_id]
    geom, inside = E.geometry.to_numpy(), E["in_austin_fp"].to_numpy(bool)
    out = pd.DataFrame({"missed_funded": False, "calm_at_city_limit": False, "stress_at_city_limit": False, "city_mph": np.nan}, index=range(len(E)))

    m = gpd.read_parquet(cfg.raw_dir / "coa" / "aaa_moped_lines.parquet").to_crs(cfg.metric_crs)
    m = m[~m["project_id"].isin(NOT_FUNDED)]
    b = download_arcgis_layer(cfg.datasets["coa_arcgis_base"], BUILT_SERVICE, 1, cfg.raw_dir / "coa" / "moped_built_lines.parquet")
    m = pd.concat([m, gpd.read_parquet(b).to_crs(cfg.metric_crs)], ignore_index=True)
    m = m[m["current_phase_name_simple"].isin(FUNDED) & m["component_name_full"].fillna("").str.contains(FACILITY) & m.geometry.notna()]
    hs = np.flatnonzero(~prob.edge_calm & ~prob.edge_pipeline & inside)
    h = _match(geom[hs], m.geometry).drop_duplicates(["edge", "s"]).groupby("edge").size()
    out.loc[hs[h.index[h >= 3]], "missed_funded"] = True

    p = download_arcgis_layer(cfg.datasets["coa_arcgis_base"], SPEED_SERVICE, 0, cfg.raw_dir / "coa" / "ctn_speed_limits.parquet")
    g = gpd.read_parquet(p).to_crs(cfg.metric_crs)
    g = g[(g["LINE_TYPE"] == "On-Street") & (g["SPEED_LIMIT"] >= 15) & g.geometry.notna()].reset_index(drop=True)
    path = E["highway"].astype(str).isin(["cycleway", "footway", "path", "pedestrian", "steps", "track"])
    assumed = E["ctn_speed_limit"].isna() & E["txdot_spd_max"].isna() & E["maxspeed"].isna()
    c = np.flatnonzero((assumed & ~path & ~E["facility_built_today"].isin(["separated", "trail"])).to_numpy())
    x = _match(geom[c], g.geometry)
    nm = _name_key(E["name"]).to_numpy()[c]
    gk = _name_key(g["FULL_STREET_NAME"]).to_numpy()
    x = x[(nm[x["edge"]] == gk[x["line"]]) & (nm[x["edge"]] != "")]
    x = x.sort_values("d").drop_duplicates(["edge", "s"])
    v = g["SPEED_LIMIT"].to_numpy(float)[x["line"]]
    med = pd.Series(v).groupby(x["edge"].to_numpy()).median()
    q = E.iloc[c[med.index]]
    lts = np.array([score_segment_lts(highway=r.highway, speed_mph=s, lanes=r.effective_lanes, aadt=r.aadt, facility_class=r.facility_built_today)
                    for r, s in zip(q.itertuples(), med)])
    e = c[med.index]
    out.loc[e, "city_mph"] = med.to_numpy()
    out.loc[e, "calm_at_city_limit"] = (lts <= 2) & ~prob.edge_calm[e]
    out.loc[e, "stress_at_city_limit"] = (lts > 2) & prob.edge_calm[e]
    out.to_parquet(f)
    return out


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


def corrected(prob: Problem, c: pd.DataFrame, *, speeds: bool = True, funded: bool = True, links: bool = True, prices: bool = True, one_way=None) -> tuple[Problem, pd.DataFrame]:
    """Corrected copies of the problem and the cost table (``opt_dollars.load``)."""
    fix = edge_corrections(prob)
    p, c, u = copy.copy(prob), c.copy(), prob.units.copy()
    p.cache = {}
    p.edge_calm, p.edge_pipeline = prob.edge_calm.copy(), prob.edge_pipeline.copy()
    if speeds:
        p.edge_calm |= fix["calm_at_city_limit"].to_numpy() | np.isin(prob.edge_unit, CALM_BY_LANES)
        p.edge_calm &= ~fix["stress_at_city_limit"].to_numpy()   # no list can buy these back: they are not in the menu
    if funded:
        p.edge_pipeline |= fix["missed_funded"].to_numpy() & ~p.edge_calm
    ramps = np.empty(0, int)
    if links:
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
    if prices:
        mi, k = u["miles"].to_numpy(), c["treatment_class"].to_numpy()
        rate = c["cost"].to_numpy() / np.maximum(mi, 1e-9)
        path = np.isclose(rate, 4.7, atol=0.01)
        busy = np.isin(k, (2, 3, 4)) & (u["aadt"].to_numpy() > INSTREET_MAX_AADT)
        busy[list(AS_PATH)] = True
        if one_way is not None:
            w = np.zeros(n, bool); w[one_way] = True
            rate = np.where(w & ~busy, 2 * rate, rate)
        rate = np.where(path | busy, PATH_PER_MILE, rate)
        for i, x in REPRICE.items():
            rate[i] = x
        old = c["cost"].to_numpy()
        c["cost"] = rate * mi
        for s in ("low", "high"):
            c[s] = c[s] * np.where(old > 0, c["cost"] / np.maximum(old, 1e-12), 1.0)
        c["treatment_class"] = np.where(busy, 6, k)
        for s in ("sb441_blocked_low", "sb441_blocked_high"):   # a path behind the curb takes no traffic lane
            c[s] = c[s].fillna(False).astype(bool) & ~busy
        u.loc[list(OFF_MENU), "plan_share"] = 0.0
    for s in ("cost", "low", "high", "miles"):
        c[s] = c[s] * r
    if prices:
        up = np.maximum(c["cost"].to_numpy(), MIN_JOB) / np.maximum(c["cost"].to_numpy(), 1e-12)
        for s in ("cost", "low", "high"):
            c[s] = np.where(c[s] > 0, c[s] * up, MIN_JOB)
    u["miles"] = u["miles"] * r
    p.units = u
    return p, c


def for_page(prob: Problem) -> Problem:
    """The corrections in the form the resident page needs: every link is either all funded or not funded.

    Streets the City posts higher than the model assumed stay as published here: they have no link to name, and the
    page can only show links.
    """
    fix = edge_corrections(prob)
    p, u = copy.copy(prob), prob.units.copy()
    p.cache = {}
    has = prob.edge_unit >= 0
    p.edge_calm = prob.edge_calm | fix["calm_at_city_limit"].to_numpy() | np.isin(prob.edge_unit, np.r_[short_links(prob)[0], CALM_BY_LANES])
    left = has & ~p.edge_calm
    n = len(u)
    all_mi = np.bincount(prob.edge_unit[left], prob.edge_miles[left], n)
    paid = left & fix["missed_funded"].to_numpy()
    share = np.bincount(prob.edge_unit[paid], prob.edge_miles[paid], n) / np.maximum(all_mi, 1e-12)
    u["pipeline"] = u["pipeline"].to_numpy(bool) | (share >= 0.5)
    p.edge_pipeline = (prob.edge_pipeline | (has & u["pipeline"].to_numpy()[np.maximum(prob.edge_unit, 0)])) & ~p.edge_calm
    p.edge_plan = prob.edge_plan | p.edge_calm | p.edge_pipeline
    p.units = u
    return p


def load() -> tuple[Problem, pd.DataFrame]:
    """Drop-in replacement for ``opt_dollars.load``."""
    from atx_bike.packages import opt_dollars as od

    prob, c = _raw_load(od)
    return corrected(prob, c, one_way=od.one_way_units(prob, c))


def _raw_load(od):
    from atx_bike.packages.problem import load_problem

    fn = od.__dict__.get("_load_published", od.load)
    return fn()
