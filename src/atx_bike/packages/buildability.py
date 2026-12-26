"""How could each high-stress unit be made calm, and would Texas SB 441 (90R) block it?

Every high-stress street edge gets the cheapest treatment that would bring it to LTS 1-2 under the repo's own
scoring (``network/lts.py``) AND physically fits the street the City has on file:

  1 calm       speed limit / traffic calming only
  2 retrofit   posts or curb on an existing striped lane or shoulder
  3 narrow     narrow the travel lanes, same number of lanes, inside the existing pavement
  4 diet       remove a through or turn lane, where daily traffic allows
  5 parking    use a parking lane
  6 build      a path behind the curb, or reconstruction
  7 unknown    the records do not say how wide the street is

Street shape comes from the City's CTN layer: ``CROSS_SECTION_DETAIL`` (for example ``P-T-CL-T-P`` = parking,
travel, center line, travel, parking) and ``PAVEMENT_WIDTH`` (feet, both directions, medians excluded). The master
edge file does not carry the cross-section, so it is conflated here with the same function the pipeline uses.

All fit tests are arithmetic on recorded widths, not designs. The SB 441 verdicts apply the rules table in
``research/sb441_rules.md``; they are a reading of a filed bill, not legal advice.

Run: ``.venv/bin/python -m atx_bike.packages.buildability`` (about an hour on two threads; scores are
cached, so a repeat takes a minute), then again with ``--money`` for the price list and dollar budgets.
``--fresh`` rebuilds the street records; ``--no-score`` stops after the unit table.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import sys
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import pandas as pd

import atx_bike.packages.problem as pp
from atx_bike.config import load_config
from atx_bike.network.lts import parse_lanes, parse_maxspeed_mph, score_segment_lts
from atx_bike.packages.referee import baseline_orders, eligible, take
from atx_bike.spatial import conflate_lines_by_buffer_and_bearing

pp.N_THREADS = 2

CLASS_NAMES = {
    1: "1 speed limit / calming", 2: "2 posts or curb on striped lane", 3: "3 narrow travel lanes", 4: "4 road diet",
    5: "5 use parking lane", 6: "6 path behind curb / rebuild", 7: "7 cannot tell",
}
# TxDOT fills in one number for local streets it has not counted (195 on 16,020 records, 204 on 4,844, ...)
AADT_PLACEHOLDERS = {195, 204, 32, 185, 248, 101, 114, 187, 499, 99}
BIKE, BUFFERED = {"BL", "BBL", "PBL", "CTT"}, {"BBL", "PBL", "CTT"}


@dataclass(frozen=True)
class Assume:
    """Widths in feet. ``base`` is the headline; ``tight`` and ``loose`` bracket it."""

    lane: float = 10.0            # travel lane, posted <= 40 mph
    lane_fast: float = 11.0       # travel lane, posted > 40 mph
    turn: float = 10.0
    park: float = 8.0
    side: float = 7.0             # one-way protected lane plus buffer (5 + 2)
    two_way: float = 11.0         # two-way protected lane plus buffer, on one side (8 + 3)
    two_way_anywhere: bool = False
    lane_now: float = 11.0        # assumed width of today's lanes when judging a striped lane as it stands
    max_mph_in_street: float = 45.0
    max_speed_cut: float = 10.0
    mixed_aadt: float = 3000.0    # the repo's own cap for mixed traffic at 30 mph, applied at 25 mph too
    paint_aadt: float = 6000.0
    new_paint: bool = True
    unknown_aadt_ok: bool = True
    diet_4u: float = 10000.0      # daily vehicles per remaining through lane (20,000 on a 4-to-3 conversion)
    diet_no_turn: float = 5000.0  # same, when no center turn lane fits
    diet_other: float = 7500.0    # from 5, 6 or divided 4 lanes: our extension, not an FHWA threshold
    aadt_2020_factor: float = 1.0


SETS = {
    "tight": Assume(lane=11, lane_fast=12, turn=11, side=8, two_way=13, lane_now=12, max_mph_in_street=40, max_speed_cut=5,
                    new_paint=False, unknown_aadt_ok=False, diet_4u=7500, diet_no_turn=0, diet_other=0, aadt_2020_factor=1.2),
    "base": Assume(),
    "loose": Assume(lane_fast=10, park=7, side=6, two_way=10, two_way_anywhere=True, lane_now=10, max_mph_in_street=99,
                    mixed_aadt=1e9, paint_aadt=1e9, diet_4u=12500, diet_no_turn=7500, diet_other=10000),
}
# one assumption changed at a time, everything else at base
ONE_AT_A_TIME = {
    "travel lanes 11 ft, not 10": dict(lane=11, lane_fast=12, turn=11), "protected lane 8 ft per side": dict(side=8, two_way=13),
    "protected lane 6 ft per side": dict(side=6, two_way=10), "two-way lane on one side allowed anywhere": dict(two_way_anywhere=True),
    "in-street lanes only up to 40 mph": dict(max_mph_in_street=40), "in-street lanes at any speed": dict(max_mph_in_street=99),
    "calming at any traffic volume (repo rule as written)": dict(mixed_aadt=1e9), "speed cut of 5 mph at most": dict(max_speed_cut=5),
    "no new painted lanes": dict(new_paint=False), "missing traffic counts fail": dict(unknown_aadt_ok=False),
    "diets only from 4 undivided lanes, <= 15,000/day": dict(diet_4u=7500, diet_no_turn=0, diet_other=0),
    "diets up to 25,000/day": dict(diet_4u=12500, diet_no_turn=7500, diet_other=10000),
    "2020 traffic counts raised 20%": dict(aadt_2020_factor=1.2),
}


# --------------------------------------------------------------------------------------------- street records

def parse_section(xs: str) -> dict | None:
    """Count lanes, parking and bike space in a CTN ``CROSS_SECTION_DETAIL`` string."""
    if not isinstance(xs, str) or not xs.strip() or xs.strip() == "AD":
        return None
    t = [k.strip() for k in xs.split("-") if k.strip()]
    one_way = t[0] == "OW"
    t = t[1:] if one_way else t
    mid = next((i for i, k in enumerate(t) if k in {"CL", "CTL", "MED", "UNMARKED"}), None)
    travel = [k for k in t if k in {"T", "TO"} or k.isdigit()]
    unmarked = "UNMARKED" in t
    left, right = (t, t) if one_way or mid is None else (t[:mid], t[mid + 1:])
    two_way_lane = "CTT" in t

    def both(kinds):
        return two_way_lane if (two_way_lane and "CTT" in kinds) else (any(k in kinds for k in left) and any(k in kinds for k in right))

    return dict(
        nT=2 if unmarked else len(travel), nC=sum(k in {"CTL", "TL"} for k in t),
        nP=2 if (unmarked and t == ["UNMARKED"]) else sum(k in {"P", "OP", "BL/P"} for k in t), nB=sum(k in BIKE for k in t),
        nS=t.count("S"), med="MED" in t, one_way=one_way, unmarked=unmarked,
        has_lane=both(BIKE), has_buffer=both(BUFFERED), has_shoulder=both(BIKE | {"S"}) and not both(BIKE),
        marked=(not unmarked) and len(travel) + sum(k in {"CTL", "TL"} for k in t) >= 2,
    )


def _source(d: pd.DataFrame, cands) -> pd.Series:
    out = pd.Series("assumed", index=d.index)
    for name, vals, lo, hi in reversed(cands):
        out[pd.to_numeric(vals, errors="coerce").between(lo, hi)] = name
    return out


def build_records(prob: pp.Problem, cfg) -> pd.DataFrame:
    """One row per high-stress edge: the City and TxDOT records that decide what fits."""
    from atx_bike.analysis.segment_grid_scorer import _canonical_corridor_key

    m = gpd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet")
    m = m.set_index("edge_id").loc[prob.edge_id].reset_index()
    m["unit"], m["mi"], m["row"] = prob.edge_unit, prob.edge_miles, np.arange(len(m))
    h = m[m["unit"] >= 0].reset_index(drop=True)

    ctn = gpd.read_parquet(cfg.raw_dir / "coa" / "bike_loc_ctn.parquet").to_crs(h.crs)
    on = ctn[ctn["LINE_TYPE"] == "On-Street"].reset_index(drop=True)
    xs = on[on["CROSS_SECTION_DETAIL"].notna() | on["PAVEMENT_WIDTH"].notna()]
    xcols = ["CROSS_SECTION_DETAIL", "PAVEMENT_WIDTH", "THRU_LANE_COUNT", "TOTAL_LANE_COUNT", "BICYCLE_FACILITY"]
    x = conflate_lines_by_buffer_and_bearing(h, xs, xcols, buffer_m=18.0)
    agency = conflate_lines_by_buffer_and_bearing(h, on, ["MAINTENANCE_AGENCY"], buffer_m=18.0)["MAINTENANCE_AGENCY"]
    ri = gpd.read_parquet(cfg.raw_dir / "txdot" / "roadway_inventory.parquet").to_crs(h.crs)
    t = conflate_lines_by_buffer_and_bearing(h, ri, ["SUR_W", "RB_WID", "NUM_LANES", "S_WID_I", "S_WID_O", "RDBD_ID", "ADT_YEAR"], buffer_m=22.0)
    asmp = gpd.read_parquet(cfg.raw_dir / "coa" / "asmp_street_network.parquet").to_crs(h.crs)
    a = conflate_lines_by_buffer_and_bearing(h, asmp, ["EX_XS_GENERAL", "MEDIAN_ROW"], buffer_m=20.0)
    moped = gpd.read_parquet(cfg.raw_dir / "coa" / "aaa_moped_lines.parquet").to_crs(h.crs)
    rank = {"Complete": 4, "Construction": 3, "Active": 2, "Potential": 1, "On hold": 0}
    moped["r"] = moped["current_phase_name_simple"].map(rank).fillna(0)
    sub = conflate_lines_by_buffer_and_bearing(
        h, moped.sort_values("r", ascending=False).reset_index(drop=True), ["component_subcomponents"], buffer_m=20.0)

    name = h["name"].fillna(h["ctn_full_street_name"]).fillna(h["coa_full_street_name"]).fillna("").astype(str)
    out = pd.DataFrame({
        "row": h["row"], "unit": h["unit"], "mi": h["mi"], "length_m": h["length_m"], "name": name, "key": name.map(_canonical_corridor_key),
        "highway": h["highway"], "mph": h["effective_speed_mph"], "lanes_lts": h["effective_lanes"], "obs_mph": h["obs_allspeed"],
        "fac_today": h["facility_built_today"], "dual": h["is_dual_carriageway"], "aadt_raw": h["aadt"], "aadt_year": t["ADT_YEAR"],
        "xs": x["CROSS_SECTION_DETAIL"], "width": x["PAVEMENT_WIDTH"], "thru": x["THRU_LANE_COUNT"], "total": x["TOTAL_LANE_COUNT"],
        "ctn_fac": x["BICYCLE_FACILITY"].fillna(h["ctn_bicycle_facility"]).fillna(h["coa_bicycle_facility"]),
        "agency": agency.fillna(h["ctn_maintenance_agency"]), "txdot_hwy": h["txdot_hwy"], "roadbed": t["RDBD_ID"],
        "tx_surface": t["SUR_W"], "tx_roadbed_w": t["RB_WID"], "tx_lanes": t["NUM_LANES"], "tx_sh_in": t["S_WID_I"], "tx_sh_out": t["S_WID_O"],
        "asmp_xs": a["EX_XS_GENERAL"], "row_ft": a["MEDIAN_ROW"], "phase": h["moped_phase"], "listed": h["moped_component_name_full"],
        "listed_detail": sub["component_subcomponents"], "project": h["moped_project_name"], "trail": h["trail_build_status"],
        "rec": h["ctn_rec_bicycle_facility"].fillna(h["coa_rec_bicycle_facility"]),
    })
    out["mph_source"] = _source(h, [("City", h["ctn_speed_limit"], 10, 85), ("TxDOT", h["txdot_spd_max"], 10, 85),
                                    ("OSM", h["maxspeed"].map(parse_maxspeed_mph), 1, 99)])
    out["lanes_source"] = _source(h, [("City", h["ctn_thru_lane_count"], 1, 12), ("TxDOT", h["txdot_num_lanes"], 1, 12),
                                      ("ASMP", h["asmp_exist_lanes"], 1, 12), ("OSM", h["lanes"].map(parse_lanes), 1, 12)])
    out["aadt"] = out["aadt_raw"].where(~out["aadt_raw"].round().isin(AADT_PLACEHOLDERS))
    out["on_state"] = out["txdot_hwy"].notna()

    # A width that leaves under 8.5 ft per lane is a one-side width or an error: treat it as missing.
    sec = out["xs"].map(parse_section)
    n = sec.map(lambda s: s["nT"] + s["nC"] if s else np.nan).fillna(out["total"])
    out["bad_width"] = out["width"].notna() & (out["width"] < 8.5 * n)
    out.loc[out["bad_width"], "width"] = np.nan
    out["shape_source"] = np.where(sec.notna() & out["width"].notna(), "City record", "none")

    # Fill gaps on City streets from the nearest recorded piece of the same street within 300 m.
    geo = h.geometry
    xs_ok = xs[xs["CROSS_SECTION_DETAIL"].map(parse_section).notna() & xs["PAVEMENT_WIDTH"].notna()].copy()
    ns = xs_ok["CROSS_SECTION_DETAIL"].map(lambda s: (lambda p: p["nT"] + p["nC"])(parse_section(s)))
    xs_ok = xs_ok[xs_ok["PAVEMENT_WIDTH"] >= 8.5 * ns]
    xs_ok["key"] = xs_ok["FULL_STREET_NAME"].fillna("").map(_canonical_corridor_key)
    groups = {k: g for k, g in xs_ok.groupby("key") if len(k) >= 2}
    need = out.index[(out["shape_source"] == "none") & ~out["on_state"] & out["key"].isin(groups)]
    for k, idx in pd.Series(need).groupby(out.loc[need, "key"].to_numpy()).groups.items():
        g = groups[k]
        i, d = g.sindex.nearest(geo.loc[need[idx]], return_all=False, return_distance=True)
        tgt, src = need[idx][i[0]], g.iloc[i[1]]
        near = d <= 300.0
        for col, c in (("xs", "CROSS_SECTION_DETAIL"), ("width", "PAVEMENT_WIDTH"), ("thru", "THRU_LANE_COUNT")):
            out.loc[tgt[near], col] = src[c].to_numpy()[near]
        out.loc[tgt[near], "shape_source"] = "same street nearby"
    # State roads: TxDOT's roadbed record (both directions for undivided roads, one direction otherwise).
    tx = (out["shape_source"] == "none") & out["on_state"] & (out["tx_roadbed_w"] > 0) & (out["tx_lanes"] > 0)
    out.loc[tx, "shape_source"] = "TxDOT record"
    # Best guess only: the typical width of the ASMP cross-section type. Never used for the headline class.
    gen = on.loc[on["PAVEMENT_WIDTH"].notna(), ["CROSS_SECTION_GENERAL", "CROSS_SECTION_DETAIL", "PAVEMENT_WIDTH"]].dropna()
    typ = gen.groupby("CROSS_SECTION_GENERAL").agg(w=("PAVEMENT_WIDTH", "median"), d=("CROSS_SECTION_DETAIL", lambda s: s.mode().iloc[0]))
    g = out["asmp_xs"].map(typ["w"])
    guess = (out["shape_source"] == "none") & g.notna()
    out.loc[guess, "width"], out.loc[guess, "xs"] = g[guess], out.loc[guess, "asmp_xs"].map(typ["d"])
    out.loc[guess, "shape_source"] = "typical for type"
    return out


def shape(r) -> dict | None:
    """Lanes, parking, bike space and width of an edge as one dict, whatever the source."""
    if r.shape_source in {"City record", "same street nearby", "typical for type"}:
        s = parse_section(r.xs)
        if s is None:
            return None
        s["W"] = float(r.width)
        fac = str(r.ctn_fac or "").lower()
        if fac in {"bike lane", "bike lane - buffered"} and not s["has_lane"]:
            s["has_lane"], s["nB"], s["stale"] = True, (1 if s["one_way"] else 2), True
        if fac == "bike lane - buffered":
            s["has_buffer"] = True
        return s
    if r.shape_source == "TxDOT record":
        two_way = r.roadbed == "KG"
        nC = int(two_way and r.tx_surface - 12 * r.tx_lanes >= 10)
        sh_in, sh_out = np.nan_to_num(r.tx_sh_in), np.nan_to_num(r.tx_sh_out)
        ok = min(sh_in, sh_out) >= 4 if two_way else sh_out >= 4
        return dict(W=float(r.tx_roadbed_w), nT=int(r.tx_lanes), nC=nC, nP=0, nB=0, nS=2 if two_way else 1, med=not two_way,
                    one_way=not two_way, unmarked=False, has_lane=False, has_buffer=False, has_shoulder=bool(ok), marked=True,
                    sh=float(min(sh_in, sh_out) if two_way else sh_out), half=r.roadbed in {"LG", "RG"})
    return None


# --------------------------------------------------------------------------------------------- treatment classes

def classify(r, s: dict | None, A: Assume, *, allow_guess: bool = False) -> dict:
    """First treatment that passes, in cost order, with every alternative that also fits."""
    aadt = r.aadt * (A.aadt_2020_factor if r.aadt_year == 2020 else 1.0) if np.isfinite(r.aadt) else np.nan
    known = np.isfinite(aadt)
    out = dict(cls=7, why="no recorded street width", street_cls=7, fits="", lanes_after=np.nan, lanes_now=np.nan)
    lanes = float(s["nT"]) * (2 if s.get("half") else 1) if s else r.lanes_lts * (2 if (r.dual and r.lanes_source == "OSM") else 1)
    if not (s and r.shape_source == "City record"):
        lanes = max(lanes, r.lanes_lts)
    fits = {}

    # 1. speed limit / calming: at most two through lanes, target no lower than 25 mph
    if lanes <= 2 and r.highway not in {"motorway", "trunk"}:
        for target in (30.0, 25.0):
            if target >= r.mph or r.mph - target > A.max_speed_cut:
                if target < r.mph:
                    continue
                target = r.mph
            if score_segment_lts(highway=r.highway, speed_mph=target, lanes=lanes, aadt=aadt, facility_class=r.fac_today) > 2:
                continue
            striped = r.fac_today in {"bike_lane", "buffered_lane"}
            cap = A.paint_aadt if striped else A.mixed_aadt
            if (known and aadt <= cap) or (not known and A.unknown_aadt_ok) or cap >= 1e9:
                fits[1] = ("already calm if the City's lane count is right; check the record" if target == r.mph else
                           f"{r.mph:.0f} to {target:.0f} mph" + (" with its striped lanes" if striped else " in mixed traffic"))
                break

    usable = s is not None and (allow_guess or r.shape_source != "typical for type")
    if usable:
        W, nT, nC, nP = s["W"], s["nT"], s["nC"], s["nP"]
        lane = A.lane_fast if r.mph > 40 else A.lane
        n_sides = 1 if s["one_way"] else 2
        two_way_listed = "two-way" in str(r.listed).lower()
        need = A.side * n_sides
        if n_sides == 2 and (A.two_way_anywhere or two_way_listed):
            need = min(need, A.two_way)
        slow = r.mph <= A.max_mph_in_street
        out["lanes_now"] = (W - 8 * nP - 5 * s["nB"] - 10 * nC) / max(nT, 1)

        def spare(t, c, p):
            return W - lane * t - A.turn * c - A.park * p

        if slow:
            # 2. space already striped for bikes, or a paved shoulder, wide enough without moving a lane line
            if s["has_buffer"]:
                fits[2] = "striped buffer already there"
            elif s["has_lane"] or s["has_shoulder"]:
                have = s.get("sh") if "sh" in s else (W - A.lane_now * (nT + nC) - 8 * nP) / n_sides
                if have >= A.side:
                    fits[2] = ("striped lane" if s["has_lane"] else "shoulder") + f" about {have:.0f} ft wide beside {A.lane_now:.0f} ft lanes"
            # 3. same lanes, narrower
            if spare(nT, nC, nP) >= need:
                fits[3] = f"{W:.0f} ft = {nT}x{lane:.0f} travel + {nC}x{A.turn:.0f} turn + {nP}x{A.park:.0f} parking + {need:.0f} bike"
            elif A.new_paint and lanes <= 2 and r.mph - 30 <= A.max_speed_cut and spare(nT, nC, nP) >= 5 * n_sides and (
                    (known and aadt <= A.paint_aadt) or (not known and A.unknown_aadt_ok) or A.paint_aadt >= 1e9):
                fits[3] = f"{W:.0f} ft fits 5 ft painted lanes, with a 30 mph limit"
            # 4. fewer lanes
            if known and nT + nC >= 3:
                left = {3: 2, 4: 2, 5: 2, 6: 4, 7: 4, 8: 6}.get(nT, nT) if not s["one_way"] else max(nT - 1, 1)
                street = left if not s["one_way"] or not s.get("half") else 2 * left
                per = aadt / street
                was_4u = nT <= 4 and nC == 0 and not s["med"] and not s["one_way"]
                for keep in range(nP, -1, -1):  # keep as much parking as fits
                    also = f", and {nP - keep} of {nP} parking lanes" if keep < nP else ""
                    if left < nT:
                        cap = A.diet_4u if was_4u else A.diet_other
                        keep_turn = max(nC, 0 if (s["med"] or s["one_way"]) else 1)
                        if per <= cap and spare(left, keep_turn, keep) >= need:
                            fits[4] = f"{nT} to {left} through lanes" + (" plus a turn lane" if keep_turn else "") + also + f", {aadt:,.0f} vehicles/day"
                        elif per <= min(cap, A.diet_no_turn) and spare(left, 0, keep) >= need:
                            fits[4] = f"{nT} to {left} through lanes, no continuous turn lane{also}, {aadt:,.0f} vehicles/day"
                    # a turn lane may go only from a street with one through lane each way
                    if 4 not in fits and nC and nT <= 2 and aadt / max(nT, 1) <= A.diet_no_turn and spare(nT, 0, keep) >= need:
                        fits[4] = f"remove the center turn lane{also}, {aadt:,.0f} vehicles/day"
                    if 4 in fits:
                        break
            # 5. parking, one side if that is enough
            for keep in range(nP - 1, -1, -1):
                if spare(nT, nC, keep) >= need:
                    fits[5] = f"remove {nP - keep} of {nP} parking lanes"
                    out["lanes_after"] = (W - 8 * keep - need - 10 * nC) / max(nT, 1)
                    break
    street = {k: v for k, v in fits.items() if k >= 2}
    if street:
        k = min(street); out["street_cls"] = k
    elif usable:
        out["street_cls"] = 6
    if fits:
        k = min(fits)
        out.update(cls=k, why=fits[k])
    elif usable:
        why = (f"{r.mph:.0f} mph is too fast for in-street lanes" if r.mph > A.max_mph_in_street else
               f"{s['W']:.0f} ft is too narrow for {need:.0f} ft of bike space" if s["nT"] + s["nC"] < 3 else
               f"no spare width, and {aadt:,.0f} vehicles/day is over the lane-removal cap" if known else "no spare width, and no traffic count")
        out.update(cls=6, why=why)
    elif r.mph > A.max_mph_in_street:  # width does not matter: too fast for posts either way
        out.update(cls=6, street_cls=6, why=f"{r.mph:.0f} mph is too fast for in-street lanes")
    out["fits"] = ",".join(str(k) for k in sorted(fits))
    return out


def _weight(rec: pd.DataFrame) -> pd.Series:
    """Miles, except that turn lanes and slip links count for almost nothing beside the street they serve."""
    return rec["mi"].clip(lower=1e-5).where(~rec["highway"].str.endswith("_link"), 1e-6)


def to_units(prob, rec: pd.DataFrame, cls: np.ndarray, *, tail: float = 0.10) -> pd.Series:
    """Unit class = hardest class holding more than ``tail`` of its recorded miles; 7 when most miles are unknown."""
    d = pd.DataFrame({"unit": rec["unit"], "mi": _weight(rec), "c": cls})
    p = d.pivot_table(index="unit", columns="c", values="mi", aggfunc="sum", fill_value=0.0).reindex(columns=range(1, 8), fill_value=0.0)
    known = p[[1, 2, 3, 4, 5, 6]]
    tot = p.sum(axis=1)
    share_harder = known.iloc[:, ::-1].cumsum(axis=1).iloc[:, ::-1].div(known.sum(axis=1).replace(0, np.nan), axis=0)
    hardest = (share_harder > tail).apply(lambda r: max([c for c in r.index if r[c]] or [7]), axis=1)
    out = hardest.where(p[7] <= 0.5 * tot, 7)
    return out.reindex(range(len(prob.units))).fillna(7).astype(int)


def link_neighbors(prob) -> dict[int, list[int]]:
    """For each short unnamed link, the named units it touches (up to three links away)."""
    is_link = (prob.units["kind"] == "unnamed").to_numpy()
    m = len(prob.edge_id)
    e_of = np.repeat(np.arange(len(prob.indptr) - 1), np.diff(prob.indptr))
    node_units: dict[int, set] = {}
    for n, e in zip(e_of, prob.arc_edge):
        u = prob.edge_unit[e]
        if u >= 0:
            node_units.setdefault(int(n), set()).add(int(u))
    adj: dict[int, set] = {}
    for us in node_units.values():
        for u in us:
            adj.setdefault(u, set()).update(us)
    out = {}
    for u in np.flatnonzero(is_link):
        seen, front, hit = {u}, {u}, set()
        for _ in range(3):
            nxt = set().union(*[adj.get(x, set()) for x in front]) - seen
            hit |= {x for x in nxt if not is_link[x]}
            if hit:
                break
            seen |= nxt; front = nxt
        out[int(u)] = sorted(hit)
    assert m == len(prob.edge_unit)
    return out


def inherit(values: pd.Series, nb: dict[int, list[int]], how=min) -> pd.Series:
    v = values.copy()
    for u, near in nb.items():
        if near:
            v.iloc[u] = how(values.iloc[near])
    return v


# --------------------------------------------------------------------------------------------- SB 441

def control(r) -> str:
    ag = str(r.agency) if isinstance(r.agency, str) else ""
    if ag == "TxDOT" or (not ag and r.on_state):
        return "TxDOT"
    if ag == "Private":
        return "private"
    if ag and ag != "Austin":
        return "other government"
    return "City, on a state route" if r.on_state else "City"


def sb441(r, s, c: dict, design: str) -> tuple[int, int, str]:
    """(blocked on the lenient count, blocked on the strict count, reason). ``design`` 'cheapest' or 'listed'."""
    who = control(r)
    if who == "TxDOT":
        return 0, 0, "TxDOT road, outside the bill (rule 9)"
    if who == "private":
        return 0, 0, "not a publicly maintained road"
    marked = s["marked"] if s and r.shape_source != "none" else (None if r.highway in {"residential", "unclassified", "service"} else True)

    def street(k: int) -> tuple[int, int, str]:
        if k >= 3 and k <= 5 and marked is False:
            return 0, 0, "no marked lanes, so not a covered roadway (rule 12)"
        if k == 2:
            if s and s["has_buffer"]:
                return 0, 0, "posts go in the existing buffer (rule 3)"
            if s and s["has_shoulder"]:
                return 0, 1, "uses a paved shoulder (rule 13b)"
            return 0, 1, "posts on a striped lane; blocked if the lane line must move (rules 2, 3)"
        if k == 3:
            return (1, 1, "narrows marked lanes (rules 2, 11)") if marked else (0, 1, "narrows lanes; lane markings not on record")
        if k == 4:
            return 1, 1, "removes a through or turn lane (rule 1)"
        if k == 5:
            tight = np.isfinite(c["lanes_after"]) and c["lanes_after"] < min(c["lanes_now"], 12) - 0.5
            return (1, 1, "uses parking and also narrows lanes (rules 2, 4)") if tight and marked else (0, 1, "converts parking (rule 4)")
        return (0, 1, "street record missing, design unknown")

    def path() -> tuple[int, int, str]:
        room = np.nan
        if s and np.isfinite(r.row_ft) and r.row_ft > 0:
            room = r.row_ft - s["W"] * (2 if s.get("half") else 1) - (16 if s["med"] else 0)
        if np.isfinite(room) and room < 20:
            return 0, 1, "path behind the curb, but little right-of-way; blocked if the curb moves into a lane (rule 5)"
        return 0, 0, "path behind the curb (rules 5, 7)"

    def calm() -> tuple[int, int, str]:
        fast = np.isfinite(r.obs_mph) and r.obs_mph > 30
        if fast and marked is not False:
            return 0, 1, "signs and humps are fine; curb bulb-outs or chicanes unclear (rules 8a, 8b)"
        return 0, 0, "signs, markings and humps take no space (rule 8a)"

    if design == "cheapest":
        lo, hi, why = calm() if c["cls"] == 1 else path() if c["cls"] == 6 else street(c["cls"])
    else:
        f = r.listed if isinstance(r.listed, str) else (r.rec if isinstance(r.rec, str) else "")
        fl, dl = f.lower(), str(r.listed_detail).lower()
        if "neighborhood bikeway" in fl or "shared lane" in fl:
            lo, hi, why = (0, 0, "neighborhood bikeway, no marked lanes (rule 12)") if marked is False else (0, 1, "neighborhood bikeway: humps fine, curb features unclear (rules 8a, 8b)")
        elif "in-street" in fl or "shared street" in fl or "car free" in dl:
            lo, hi, why = 0, 1, "in-street shared space (rules 1, 8c)"
        elif any(k in fl for k in ("trail", "path", "ramp to sidewalk", "curb ramps", "bridge", "sidewalk")):
            lo, hi, why = path()
        elif "raised & behind curb" in dl:
            lo, hi, why = path() if "concrete" not in dl else (0, 1, "design mixes in-street and raised lanes (rules 2, 5)")
        elif any(k in fl for k in ("bike lane", "shoulder")):
            k = c["street_cls"]
            lo, hi, why = (0, 1, "listed as a bike lane but no in-street design fits; path is fine, taking a lane is not") if k == 6 else street(k)
            if r.phase == "Active" and lo:  # a design is under way and may be raised, rebuilt, or another body's project
                if str(r.project).startswith("Project Connect"):
                    lo, why = 0, why + "; another body builds it (rule 14)"
                elif not any(w in dl for w in ("flex", "zicla", "concrete")):
                    lo, why = 0, why + "; protection type not on record, may be raised (rule 5)"
        else:
            return sb441(r, s, c, "cheapest")
    if who in {"City, on a state route", "other government"} and hi:
        return 0, hi, why + "; road maintenance is split or not the City's (rules 9, 14)"
    return lo, hi, why


def sb_units(rec: pd.DataFrame, lo, hi, n_units: int) -> tuple[pd.Series, pd.Series]:
    """Lenient: at least half the unit is definitely blocked. Strict: more than a tenth is blocked or unclear."""
    mi = _weight(rec)
    g = pd.DataFrame({"unit": rec["unit"], "mi": mi, "lo": mi * lo, "hi": mi * hi}).groupby("unit").sum()
    a = (g["lo"] >= 0.5 * g["mi"]).reindex(range(n_units), fill_value=False)
    b = (g["hi"] > 0.10 * g["mi"]).reindex(range(n_units), fill_value=False)
    return a, a | b


# --------------------------------------------------------------------------------------------- costs

def unit_costs(cfg, u: pd.DataFrame) -> pd.DataFrame | None:
    p = cfg.repo_root / "research" / "unit_costs.csv" if hasattr(cfg, "repo_root") else None
    if p is None or not p.exists():
        p = cfg.outputs_dir.parent.parent / "research" / "unit_costs.csv"
    if not p.exists():
        return None
    k = pd.read_csv(p).set_index("intervention")[["low", "central", "high"]].astype(float)
    both = 2 * 5280.0
    post, curb = k.loc["retrofit_flex_posts_only"] * both, k.loc["retrofit_concrete_curb_only"] * both
    quick, calm = k.loc["quick_build_protected_lane"], k.loc["neighborhood_bikeway"]
    path, rebuild = k.loc["arterial_shared_use_path"], k.loc["arterial_full_reconstruction_with_paths"]
    out = pd.DataFrame(np.nan, index=u.index, columns=["cost_low", "cost_central", "cost_high"])
    for c in range(1, 7):
        for i in u.index[u["treatment_class"] == c]:
            if c == 1:
                v = calm.to_numpy()
            elif c == 2:  # posts on slower streets, concrete above 35 mph
                v = np.array([post["low"], post["central"] if u.at[i, "speed_mph"] <= 35 else curb["central"], curb["high"]])
            elif c <= 5:
                v = quick.to_numpy()
            else:
                v = np.array([path["low"], path["central"], path["high"] if u.at[i, "row_ok"] else rebuild["central"]])
            out.loc[i] = v * u.at[i, "miles"]
    return out


# --------------------------------------------------------------------------------------------- scoring

class Scorer:
    """The referee's score with an optional set of funded edges held back. Commute and everyday trips only."""

    def __init__(self, prob, path=None):
        self.prob, self.n, self.path = prob, len(prob.units), path
        self.saved = json.loads(path.read_text()) if path is not None and path.exists() else {}

    def __call__(self, built, *, drop_edges: np.ndarray | None = None, start: str = "pipeline") -> dict:
        p = self.prob
        op = p.open_edges(built, start=start)
        if drop_edges is not None:
            op = op & ~drop_edges
        mask = np.zeros(self.n, bool); mask[np.asarray(built, dtype=np.int64)] = True
        key = hashlib.sha1(np.packbits(op).tobytes() + np.packbits(mask).tobytes()).hexdigest()
        if key not in self.saved:
            self.saved[key] = self._score(p, op, built)
            if self.path is not None:
                self.path.write_text(json.dumps(self.saved))
        return dict(self.saved[key])

    @staticmethod
    def _score(p, op, built) -> dict:
        out = {"miles": float(p.units["miles"].to_numpy()[np.asarray(built)].sum()) if built is not None and len(built) else 0.0}
        for nm in ("commute", "everyday"):
            t = p.trips[nm]
            ok = p.unlocked(nm, op)
            for f in (0, 1):
                m = t.fold == f
                out[f"{nm}{f}"] = 100.0 * float(t.w[ok & m].sum()) / float(t.w[m].sum())
        out["J0"], out["J"] = 0.5 * (out["commute0"] + out["everyday0"]), 0.5 * (out["commute1"] + out["everyday1"])
        return out


def run(menu_any: bool = True) -> None:
    cfg = load_config()
    out_dir = cfg.outputs_dir / "packages" / "buildability"
    out_dir.mkdir(parents=True, exist_ok=True)
    prob = pp.load_problem(cfg)
    U = prob.units
    rec_path = out_dir / "edge_records.parquet"
    if rec_path.exists() and "--fresh" not in sys.argv:
        rec = pd.read_parquet(rec_path)
    else:
        rec = build_records(prob, cfg)
        rec.to_parquet(rec_path)
    keep = U["austin_share"] >= 0.5
    rec = rec[rec["unit"].map(keep)].reset_index(drop=True)
    shapes = [shape(r) for r in rec.itertuples()]
    nb = link_neighbors(prob)
    plan, anym = eligible(prob, "plan"), eligible(prob, "any")
    print(f"[records] {len(rec):,} edges; plan menu {U.miles[plan].sum():.1f} mi; any menu {U.miles[anym].sum():.1f} mi", flush=True)

    # --- classes ---
    def classes(A: Assume, *, guess=False, tail=0.10, links="easiest", raw=False):
        rows = [classify(r, s, A, allow_guess=guess) for r, s in zip(rec.itertuples(), shapes)]
        e = pd.DataFrame(rows)
        c = to_units(prob, rec, e["cls"].to_numpy(), tail=tail)
        c = inherit(c, nb) if links == "easiest" else inherit(c, nb, max) if links == "hardest" else c
        return (c, e) if raw else c

    c_base, e_base = classes(SETS["base"], raw=True)
    c_tight = classes(SETS["tight"])
    c_loose = classes(SETS["loose"], guess=True)
    c_guess = classes(SETS["base"], guess=True)

    # --- SB 441, both readings ---
    verd = {}
    for d in ("cheapest", "listed"):
        v = [sb441(r, s, c, d) for r, s, c in zip(rec.itertuples(), shapes, e_base.to_dict("records"))]
        lo, hi = np.array([x[0] for x in v]), np.array([x[1] for x in v])
        a, b = sb_units(rec, lo, hi, len(U))
        verd[d] = dict(lo=lo, hi=hi, why=[x[2] for x in v], ulo=inherit(a.astype(int), nb).astype(bool), uhi=inherit(b.astype(int), nb).astype(bool))

    # --- one row per unit ---
    e = pd.concat([rec, e_base], axis=1)
    e["sb_why"], e["sb_why_listed"] = verd["cheapest"]["why"], verd["listed"]["why"]
    e["sb_low"], e["sb_high"], e["sb_low_listed"], e["sb_high_listed"] = (verd["cheapest"]["lo"], verd["cheapest"]["hi"], verd["listed"]["lo"], verd["listed"]["hi"])
    e["control"] = [control(r) for r in rec.itertuples()]
    e["room"] = [np.nan if s is None or not (np.isfinite(r.row_ft) and r.row_ft > 0) else r.row_ft - s["W"] * (2 if s.get("half") else 1) - (16 if s["med"] else 0)
                 for r, s in zip(rec.itertuples(), shapes)]

    def top(col, d=e):
        g = d.dropna(subset=[col]).groupby(["unit", col])["mi"].sum().reset_index().sort_values("mi", ascending=False)
        return g.drop_duplicates("unit").set_index("unit")[col]

    def share(mask):
        return (e["mi"].clip(lower=1e-5) * mask).groupby(e["unit"]).sum() / e["mi"].clip(lower=1e-5).groupby(e["unit"]).sum()

    e["ucls"] = e["unit"].map(c_base)
    match = e[e["cls"] == e["ucls"]]
    u = U[["label", "street", "kind", "miles", "highway", "speed_mph", "lanes", "aadt", "obs_mph", "council_district", "plan_share", "project_name", "segment_id"]].copy()
    u["in_plan_menu"], u["in_any_menu"], u["funded_pipeline"] = False, False, U["pipeline"]
    u.loc[plan, "in_plan_menu"], u.loc[anym, "in_any_menu"] = True, True
    u["treatment_class"] = c_base
    u["treatment"] = c_base.map(CLASS_NAMES)
    u["class_tight"], u["class_loose"], u["class_with_typical_width"] = c_tight, c_loose, c_guess
    why = top("why", match)
    u["treatment_reason"] = why.reindex(u.index)
    is_link = u["kind"] == "unnamed"
    u.loc[is_link, "treatment_reason"] = "short unnamed link: takes the class of the easiest street it touches"
    u["other_treatments_that_fit"] = top("fits").reindex(u.index)
    u["cross_section"], u["pavement_width_ft"] = top("xs").reindex(u.index), e.groupby("unit")["width"].median().reindex(u.index)
    u.loc[top("shape_source").reindex(u.index) == "typical for type", ["pavement_width_ft", "cross_section"]] = None
    u["shape_source"] = top("shape_source").reindex(u.index)
    u["speed_limit_recorded"] = 1 - share(e["mph_source"] == "assumed").reindex(u.index)
    u["traffic_count_recorded"] = share(e["aadt"].notna()).reindex(u.index)
    u["control"] = top("control").reindex(u.index)
    u["listed_facility"] = top("listed").reindex(u.index)
    u["recommended_facility"] = top("rec").reindex(u.index)
    room = e.groupby("unit")["room"].median().reindex(u.index)
    u["row_spare_ft"], u["row_ok"] = room, room >= 20
    direct = share(e["shape_source"].isin(["City record", "TxDOT record"])).reindex(u.index).fillna(0) >= 0.8
    recorded = (u["speed_limit_recorded"] >= 0.8) & ((u["traffic_count_recorded"] >= 0.8) | ~c_base.isin([1, 4]))
    good = np.where(c_base == 1, recorded, direct & recorded)
    stable = (c_tight == c_base) & (c_loose == c_base)
    u["confidence"] = np.select([c_base == 7, good & stable, good | stable], ["none", "high", "medium"], "low")
    u.loc[is_link & (c_base != 7), "confidence"] = "low"
    for d, tag in (("cheapest", ""), ("listed", "_listed")):
        u[f"sb441{tag}_blocked_low"], u[f"sb441{tag}_blocked_high"] = verd[d]["ulo"], verd[d]["uhi"]
        u[f"sb441{tag}"] = np.where(verd[d]["ulo"], "blocked", np.where(verd[d]["uhi"], "unclear", "not blocked"))
        col = "sb_why" if d == "cheapest" else "sb_why_listed"
        bad = pd.Series(verd[d]["hi"], index=e.index).astype(bool)
        flag = e["unit"].map(verd[d]["uhi"]).astype(bool)
        lead = top(col, e[(bad & flag) | ~flag])
        u[f"sb441{tag}_reason"] = lead.reindex(u.index)
        u.loc[is_link, f"sb441{tag}_reason"] = "short unnamed link: follows the streets it touches"
    u["in_scope"] = keep | is_link & u["in_any_menu"]
    outside = ~u["in_scope"]
    u.loc[outside, ["treatment", "sb441", "sb441_listed", "confidence"]] = "not assessed (outside Austin)"
    u.loc[outside, "treatment_class"] = 0
    costs = unit_costs(cfg, u)
    if costs is not None:
        u[["cost_low", "cost_central", "cost_high"]] = costs
    u.index.name = "unit"
    u.to_parquet(out_dir / "units_buildability.parquet")
    e.drop(columns=["ucls"]).to_parquet(out_dir / "edges_classified.parquet")
    tab = u.loc[plan].groupby("treatment").agg(units=("miles", "size"), miles=("miles", "sum"))
    print(tab.round(1).to_string(), flush=True)
    if "--no-score" in sys.argv:
        return

    # --- packages ---
    S = Scorer(prob, out_dir / "score_cache.json")
    S0, SP = S(np.array([], dtype=int)), S(plan)
    gain = lambda r: 100.0 * (r["J"] - S0["J"]) / (SP["J"] - S0["J"])
    rows = [dict(package="start (funded work done)", **S0, gain_share=0.0), dict(package="whole unfunded plan", **SP, gain_share=100.0)]

    def add(name, built, **kw):
        r = S(np.asarray(built, dtype=np.int64), **kw)
        rows.append(dict(package=name, **r, gain_share=gain(r)))
        print(f"  {name:58s} {r['miles']:6.1f} mi  J {r['J']:.1f}  gain {rows[-1]['gain_share']:.0f}%", flush=True)
        pd.DataFrame(rows).to_csv(out_dir / "packages.csv", index=False)
        return r

    pick = lambda c, ks, pool=plan: pool[np.isin(c.to_numpy()[pool], ks)]
    base13, base14 = pick(c_base, [1, 2, 3]), pick(c_base, [1, 2, 3, 4])
    for k in range(1, 8):
        add(f"class {k} alone", pick(c_base, [k]))
    add("classes 1-2", pick(c_base, [1, 2]))
    add("classes 1-3", base13); add("classes 1-4", base14)
    add("classes 1-5 (no curb moved)", pick(c_base, [1, 2, 3, 4, 5])); add("classes 1-3 and 5", pick(c_base, [1, 2, 3, 5]))
    add("classes 1-6 (all but unknown)", pick(c_base, [1, 2, 3, 4, 5, 6]))
    add("all but class 6", pick(c_base, [1, 2, 3, 4, 5, 7]))
    city = (u["control"] != "TxDOT").to_numpy()
    add("classes 1-3, not TxDOT roads", base13[city[base13]]); add("classes 1-4, not TxDOT roads", base14[city[base14]])
    add("classes 1-5, not TxDOT roads", (lambda q: q[city[q]])(pick(c_base, [1, 2, 3, 4, 5])))
    add("everything in the plan, not TxDOT roads", plan[city[plan]]); add("everything in the plan, TxDOT roads only", plan[~city[plan]])
    soft = (u["speed_limit_recorded"] < 0.5).to_numpy()
    one = pick(c_base, [1])
    add("class 1, no speed limit on record", one[soft[one]]); add("class 1, speed limit on record", one[~soft[one]])
    for nm, c in (("tight", c_tight), ("loose", c_loose), ("base + typical widths", c_guess)):
        for ks, lab in (([1, 2, 3], "classes 1-3"), ([1, 2, 3, 4], "classes 1-4"), ([1, 2, 3, 4, 5], "classes 1-5")):
            add(f"{lab}, {nm}", pick(c, ks))
    order = baseline_orders(prob)
    for lab, q in (("classes 1-3", base13), ("classes 1-4", base14)):
        mi = U["miles"].to_numpy()[q].sum()
        add(f"site ranking, same miles as {lab}", take(prob, order["site_ranking"], mi))
        add(f"City Scenario 3, same miles as {lab}", take(prob, order["city_scenario3"], mi))
        r = []
        for sd in range(20):
            r.append(S(take(prob, baseline_orders(prob, seed=sd)["random"], mi)))
        j = np.array([x["J"] for x in r])
        avg = {k: float(np.mean([x[k] for x in r])) for k in r[0]}
        rows.append(dict(package=f"random plan units, same miles as {lab} (20 draws)", **avg, gain_share=gain(avg), J_sd=j.std(ddof=1), J_max=j.max()))
        print(rows[-1], flush=True)
    if menu_any:
        a = add("any menu: everything", anym)
        for ks, lab in (([1, 2, 3], "classes 1-3"), ([1, 2, 3, 4], "classes 1-4"), ([1, 2, 3, 4, 5], "classes 1-5")):
            add(f"any menu: {lab}", pick(c_base, ks, anym))

    # --- SB 441 on the plan ---
    sb = []
    for d in ("listed", "cheapest"):
        for lab, bl in (("definite only", verd[d]["ulo"]), ("definite + unclear", verd[d]["uhi"])):
            b = bl.to_numpy()
            for pool_name, pool in (("whole plan", plan), ("classes 1-3", base13), ("classes 1-4", base14)):
                full = S(pool)
                r = S(pool[~b[pool]])
                sb.append(dict(design=d, count=lab, pool=pool_name, miles=full["miles"], miles_blocked=full["miles"] - r["miles"],
                               miles_share=100 * (1 - r["miles"] / full["miles"]), J_full=full["J"], J_left=r["J"],
                               unlocked_lost_share=100 * (full["J"] - r["J"]) / (full["J"] - S0["J"]),
                               commute_lost=full["commute1"] - r["commute1"], everyday_lost=full["everyday1"] - r["everyday1"]))
                print(sb[-1], flush=True)
    # funded, not yet under construction: counted by edge, because units there mix projects
    ed = rec.copy()
    is_active = (ed["unit"].map(U["pipeline"]) & (ed["phase"] == "Active")).to_numpy()
    n_e = len(prob.edge_id)
    mi_active = ed["mi"].to_numpy()[is_active].sum()
    act = np.zeros(n_e, bool); act[ed["row"].to_numpy()[is_active]] = True
    r_none = S(np.array([], dtype=int), drop_edges=act)
    why = pd.Series(verd["listed"]["why"])
    retro = (verd["listed"]["lo"] == 1) | why.str.contains("not on record, may be raised|another body builds it", regex=True).to_numpy()
    for lab, hit in (("definite only", verd["listed"]["lo"] == 1), ("definite if built as in-street retrofits", retro), ("definite + unclear", verd["listed"]["hi"] == 1)):
        bad = is_active & hit
        x = np.zeros(n_e, bool); x[ed["row"].to_numpy()[bad]] = True
        r = S(np.array([], dtype=int), drop_edges=x)
        sb.append(dict(design="listed", count=lab, pool="funded, not under construction", miles=mi_active, miles_blocked=ed["mi"].to_numpy()[bad].sum(),
                       miles_share=100 * ed["mi"].to_numpy()[bad].sum() / mi_active, J_full=S0["J"], J_left=r["J"],
                       unlocked_lost_share=100 * (S0["J"] - r["J"]) / (S0["J"] - r_none["J"]),
                       commute_lost=S0["commute1"] - r["commute1"], everyday_lost=S0["everyday1"] - r["everyday1"]))
        print(sb[-1], flush=True)
    pd.DataFrame(sb).to_csv(out_dir / "sb441.csv", index=False)
    f = ed.assign(definite=ed["mi"] * verd["listed"]["lo"], if_retrofit=ed["mi"] * retro, unclear_too=ed["mi"] * verd["listed"]["hi"], why=why.to_numpy())[is_active]
    f = f.groupby("project").agg(miles=("mi", "sum"), blocked=("definite", "sum"), blocked_if_retrofit=("if_retrofit", "sum"), blocked_or_unclear=("unclear_too", "sum"),
                                 listed=("listed", lambda v: v.mode().iloc[0]), cross_section=("xs", lambda v: v.mode().iloc[0] if v.notna().any() else None), reason=("why", lambda v: v.mode().iloc[0]))
    f.sort_values("blocked_or_unclear", ascending=False).to_csv(out_dir / "sb441_funded_projects.csv")

    # --- one assumption at a time ---
    sens = []
    variants = {k: classes(dataclasses.replace(SETS["base"], **v)) for k, v in ONE_AT_A_TIME.items()}
    variants["unit = class of most of its miles"] = classes(SETS["base"], tail=0.499)
    variants["unit = hardest class anywhere in it"] = classes(SETS["base"], tail=0.0)
    variants["unnamed links take the hardest neighbor"] = classes(SETS["base"], links="hardest")
    variants["base"] = c_base
    for k, c in variants.items():
        a, b = S(pick(c, [1, 2, 3])), S(pick(c, [1, 2, 3, 4]))
        sens.append(dict(change=k, miles_1_3=a["miles"], J_1_3=a["J"], gain_1_3=gain(a), miles_1_4=b["miles"], J_1_4=b["J"], gain_1_4=gain(b)))
        print(sens[-1], flush=True)
        pd.DataFrame(sens).to_csv(out_dir / "sensitivity.csv", index=False)

    # --- what the quick-build packages still lack: add one street at a time (chosen on fold 0, reported on fold 1) ---
    street = U["street"].fillna("").to_numpy()
    for lab, q in (("1-3", base13), ("1-4", base14)):
        b0 = S(q)
        left = plan[~np.isin(plan, q)]
        res = []
        for st in sorted(set(street[left]) - {""}):
            g = left[street[left] == st]
            if U["miles"].to_numpy()[g].sum() < 0.25:
                continue
            r = S(np.concatenate([q, g]))
            res.append(dict(street=st, miles=U["miles"].to_numpy()[g].sum(), gain_J_fold0=r["J0"] - b0["J0"], gain_J=r["J"] - b0["J"],
                            classes=u.loc[g].groupby("treatment_class")["miles"].sum().round(2).to_dict(), control=u.loc[g].groupby("control")["miles"].sum().idxmax()))
        pd.DataFrame(res).sort_values("gain_J_fold0", ascending=False).to_csv(out_dir / f"missing_after_{lab}.csv", index=False)
    # --- which blocked streets matter: remove one street's blocked units from the full plan ---
    res = []
    b = verd["listed"]["uhi"].to_numpy(); lo = verd["listed"]["ulo"].to_numpy()
    for st in sorted(set(street[plan[b[plan]]]) - {""}):
        g = plan[b[plan] & (street[plan] == st)]
        if U["miles"].to_numpy()[g].sum() < 0.1:
            continue
        r = S(plan[~np.isin(plan, g)])
        res.append(dict(street=st, miles_blocked=U["miles"].to_numpy()[g[lo[g]]].sum(), miles_blocked_or_unclear=U["miles"].to_numpy()[g].sum(),
                        J_lost_fold0=SP["J0"] - r["J0"], J_lost=SP["J"] - r["J"], reason=u.loc[g, "sb441_listed_reason"].mode().iloc[0]))
    pd.DataFrame(res).sort_values("J_lost_fold0", ascending=False).to_csv(out_dir / "sb441_streets.csv", index=False)
    (out_dir / "summary.json").write_text(json.dumps(dict(start=S0, plan=SP), indent=1))
    print("done", flush=True)


def export_costs(out_dir, u: pd.DataFrame) -> pd.DataFrame:
    """Flat price list, one row per unit. Class 7 has no price of its own; ``cost_central_filled`` prices it by the
    facility the City lists there (in-street lane or bikeway at the quick-build rate, anything else as a path)."""
    k = pd.read_csv(out_dir.parents[3] / "research" / "unit_costs.csv").set_index("intervention")["central"].astype(float)
    listed = u["listed_facility"].fillna(u["recommended_facility"]).fillna("").str.lower()
    rate = np.where(listed.str.contains("bike lane|bikeway|shared lane"), k["quick_build_protected_lane"], k["arterial_shared_use_path"])
    d = u[["label", "miles", "in_plan_menu", "in_any_menu", "treatment_class", "confidence", "control", "cost_low", "cost_central", "cost_high"]].copy()
    d["cost_central_filled"] = d["cost_central"].where(d["treatment_class"] != 7, rate * d["miles"])
    d["cost_is_filled"] = d["treatment_class"] == 7
    d["sb441_blocked_low"], d["sb441_blocked_high"] = u["sb441_blocked_low"], u["sb441_blocked_high"]
    d["sb441_listed_blocked_low"], d["sb441_listed_blocked_high"] = u["sb441_listed_blocked_low"], u["sb441_listed_blocked_high"]
    d.to_csv(out_dir / "unit_costs_by_unit.csv")
    return d


def money() -> None:
    """Second pass, from the saved unit table: what a dollar budget buys, and what routing around SB 441 would cost."""
    cfg = load_config()
    out_dir = cfg.outputs_dir / "packages" / "buildability"
    prob = pp.load_problem(cfg)
    u = pd.read_parquet(out_dir / "units_buildability.parquet")
    export_costs(out_dir, u)
    S, plan = Scorer(prob, out_dir / "score_cache.json"), eligible(prob, "plan")
    S0, SP = S(np.array([], dtype=int)), S(plan)
    order = [int(i) for i in baseline_orders(prob)["site_ranking"]]
    cls, cost = u["treatment_class"].to_numpy(), u["cost_central"].to_numpy()
    rows = []
    for budget in (15e6, 40e6, 100e6, 200e6):
        for lab, ks in (("classes 1-3", (1, 2, 3)), ("classes 1-4", (1, 2, 3, 4)), ("classes 1-5", (1, 2, 3, 4, 5)), ("all known classes", (1, 2, 3, 4, 5, 6))):
            left, q = budget, []
            for i in order:  # site ranking order; skip what no longer fits
                if cls[i] in ks and cost[i] <= left:
                    q.append(i); left -= cost[i]
            r = S(np.array(q, dtype=int))
            rows.append(dict(budget_musd=budget / 1e6, pool=lab, spent_musd=(budget - left) / 1e6, **r, gain_share=100 * (r["J"] - S0["J"]) / (SP["J"] - S0["J"])))
            print(rows[-1], flush=True)
    pd.DataFrame(rows).to_csv(out_dir / "dollar_budgets.csv", index=False)
    mix, mi = [], prob.units["miles"].to_numpy()
    for lab, o in baseline_orders(prob).items():
        for b in (50, 100):
            q = take(prob, o, b)
            m = pd.Series(mi[q]).groupby(cls[q]).sum()
            mix.append(dict(order=lab, miles=b, **{f"class_{k}": m.get(k, 0.0) for k in range(1, 8)}, cost_low=u["cost_low"].iloc[q].sum() / 1e6,
                            cost_central=np.nansum(cost[q]) / 1e6, cost_high=u["cost_high"].iloc[q].sum() / 1e6))
    pd.DataFrame(mix).to_csv(out_dir / "mix_of_rankings.csv", index=False)
    print(pd.DataFrame(mix).round(1).to_string())
    path = pd.read_csv(cfg.outputs_dir.parent.parent / "research" / "unit_costs.csv").set_index("intervention").loc["arterial_shared_use_path", ["low", "central", "high"]].astype(float)
    p = u.loc[plan]
    swap = []
    for lab, m in (("blocked", p["sb441"] == "blocked"), ("blocked or unclear", p["sb441"] != "not blocked")):
        m = m & p["treatment_class"].between(1, 5)
        d = p[m]
        swap.append(dict(count=lab, miles=d["miles"].sum(), as_designed=d["cost_central"].sum() / 1e6, as_designed_low=d["cost_low"].sum() / 1e6, as_designed_high=d["cost_high"].sum() / 1e6,
                         as_path=d["miles"].sum() * path["central"] / 1e6, as_path_low=d["miles"].sum() * path["low"] / 1e6, as_path_high=d["miles"].sum() * path["high"] / 1e6,
                         row_short_miles=d.loc[d["row_spare_ft"] < 20, "miles"].sum(), row_unknown_miles=d.loc[d["row_spare_ft"].isna(), "miles"].sum()))
    pd.DataFrame(swap).to_csv(out_dir / "sb441_path_swap.csv", index=False)
    print(pd.DataFrame(swap).round(1).to_string())


if __name__ == "__main__":
    money() if "--money" in sys.argv else run()
