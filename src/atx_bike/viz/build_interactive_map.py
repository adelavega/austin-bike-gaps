"""Build street-level vector map payload (for self-contained Canvas artifact) and public web layers.

Includes:
  - Full 5-tier City of Austin ASMP street basemap (Freeways L5, Major Arterials L4, Minor Arterials L3,
    Collectors L2, and Local Residential Streets L1) + Parks + Railroads + Lakes + Named Creeks +
    progressive zoom-tiered street & neighborhood labels.
  - All Unbuilt All Ages & Abilities (AAA) Bicycle Priority Network projects — INCLUDING
    Unfunded (Potential), In Design / Theoretically Funded (Active), Under Construction, and On Hold —
    with both All-Unbuilt and Unfunded-Only rankings under Main Model & Area Demand Variant.
  - 1.5-mile Area Cycling Propensity hex surface, Completely Omitted Arterials, Physical Barriers,
    and Surgical Short Island Gaps.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Point, Polygon
from shapely.ops import linemerge

from atx_bike.config import StudyConfig
from atx_bike.spatial import load_austin_boundary

# 64-char URL/JSON-safe alphabet: 5 data bits + 1 continuation bit per char (zero escaping needed)
_ALPHA = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def _encode_signed(v: int) -> str:
    u = (v << 1) ^ (v >> 31)
    if u < 0:
        u = (-v << 1) - 1
    out = []
    while True:
        chunk = u & 0x1F
        u >>= 5
        if u:
            out.append(_ALPHA[chunk | 0x20])
        else:
            out.append(_ALPHA[chunk])
            break
    return "".join(out)


def encode_coords(coords: list[tuple[int, int]]) -> str:
    """Delta-encode integer (gx, gy) pairs into an unescaped ASCII string."""
    if not coords:
        return ""
    parts: list[str] = []
    px, py = 0, 0
    for x, y in coords:
        parts.append(_encode_signed(x - px))
        parts.append(_encode_signed(y - py))
        px, py = x, y
    return "".join(parts)


def _geom_to_lines(
    geom,
    x0: float,
    y0: float,
    unit_m: float,
    tol_m: float,
    min_len_m: float | None = None,
) -> list[str]:
    """Simplify LineString/MultiLineString and return list of encoded polyline strings."""
    if geom is None or geom.is_empty:
        return []
    g = geom.simplify(tol_m, preserve_topology=False) if tol_m > 0 else geom
    lines: list[LineString] = []
    if isinstance(g, LineString):
        lines = [g]
    elif isinstance(g, MultiLineString):
        merged = linemerge(g)
        if isinstance(merged, LineString):
            lines = [merged]
        elif isinstance(merged, MultiLineString):
            lines = list(merged.geoms)
        else:
            lines = [p for p in getattr(merged, "geoms", []) if isinstance(p, LineString)]
    else:
        for p in getattr(g, "geoms", []):
            if isinstance(p, LineString):
                lines.append(p)
            elif isinstance(p, MultiLineString):
                lines.extend(p.geoms)

    min_l = min_len_m if min_len_m is not None else tol_m * 0.4
    encoded: list[str] = []
    for ln in lines:
        if ln.length < min_l:
            continue
        pts = [(int(round((x - x0) / unit_m)), int(round((y - y0) / unit_m))) for x, y in ln.coords]
        dedup = [pts[0]]
        for p in pts[1:]:
            if p != dedup[-1]:
                dedup.append(p)
        if len(dedup) >= 2:
            encoded.append(encode_coords(dedup))
    return encoded


def _geom_to_polys(
    geom,
    x0: float,
    y0: float,
    unit_m: float,
    tol_m: float,
    min_area_m2: float = 150000.0,
) -> list[str]:
    """Simplify Polygon/MultiPolygon exteriors and return list of encoded ring strings."""
    if geom is None or geom.is_empty:
        return []
    g = geom.simplify(tol_m, preserve_topology=True) if tol_m > 0 else geom
    polys: list[Polygon] = []
    if isinstance(g, Polygon):
        polys = [g]
    elif isinstance(g, MultiPolygon):
        polys = list(g.geoms)
    else:
        polys = [p for p in getattr(g, "geoms", []) if isinstance(p, Polygon)]

    encoded: list[str] = []
    for poly in polys:
        if poly.area < min_area_m2:
            continue
        pts = [(int(round((x - x0) / unit_m)), int(round((y - y0) / unit_m))) for x, y in poly.exterior.coords]
        dedup = [pts[0]]
        for p in pts[1:]:
            if p != dedup[-1]:
                dedup.append(p)
        if len(dedup) >= 3:
            encoded.append(encode_coords(dedup))
    return encoded


def _build_hex_grid(
    bg_prop: gpd.GeoDataFrame,
    austin_geom,
    x0: float,
    y0: float,
    unit_m: float,
    hex_radius_m: float = 750.0,
) -> list[list]:
    """Sample neighborhood cycling propensity onto a crisp pointy-top hexagonal grid across Austin."""
    minx, miny, maxx, maxy = austin_geom.bounds
    dx = math.sqrt(3.0) * hex_radius_m
    dy = 1.5 * hex_radius_m

    pts = []
    row = 0
    y = miny
    while y <= maxy + dy:
        x_off = (dx / 2.0) if (row % 2 == 1) else 0.0
        x = minx + x_off
        while x <= maxx + dx:
            pts.append(Point(x, y))
            x += dx
        y += dy
        row += 1

    grid = gpd.GeoDataFrame(geometry=pts, crs=bg_prop.crs)
    shapely.prepare(austin_geom)
    grid = grid[shapely.within(grid.geometry.to_numpy(), austin_geom)].copy().reset_index(drop=True)

    cols = [
        "area_cycling_propensity",
        "council_district",
        "p_short_trips",
        "active_transit_share_15mi",
        "zero_veh_share_15mi",
        "mean_slope_15mi",
        "geometry",
    ]
    joined = gpd.sjoin(grid, bg_prop[cols], how="inner", predicate="within")
    joined = joined[~joined.index.duplicated(keep="first")]

    hex_rows: list[list] = []
    for _, r in joined.iterrows():
        gx = int(round((r.geometry.x - x0) / unit_m))
        gy = int(round((r.geometry.y - y0) / unit_m))
        prop = round(float(r["area_cycling_propensity"]), 1)
        dist = int(r["council_district"]) if pd.notna(r["council_district"]) else 0
        st = int(round(float(r["p_short_trips"]))) if pd.notna(r["p_short_trips"]) else 0
        act = round(float(r["active_transit_share_15mi"]) * 100.0, 1) if pd.notna(r["active_transit_share_15mi"]) else 0.0
        zcar = round(float(r["zero_veh_share_15mi"]) * 100.0, 1) if pd.notna(r["zero_veh_share_15mi"]) else 0.0
        slp = round(float(r["mean_slope_15mi"]), 2) if pd.notna(r["mean_slope_15mi"]) else 1.3
        hex_rows.append([gx, gy, prop, dist, st, act, zcar, slp])
    return hex_rows


def _extract_arterial_labels(
    asmp: gpd.GeoDataFrame,
    x0: float,
    y0: float,
    unit_m: float,
    max_labels: int = 85,
) -> list[list]:
    """Auto-extract real Austin arterial street-name labels at clean midpoints."""
    art = asmp[asmp["STREET_LEVEL"].isin([3, 4])].copy()
    art["clean_name"] = art["NAME"].fillna("").astype(str).str.strip()
    art = art[art["clean_name"].str.len() >= 4].copy()
    bad = art["clean_name"].str.upper().str.contains("RAMP|SVRD|FRONTAGE|TURNAROUND|UNNAMED|ACCESS", regex=True)
    art = art[~bad].copy()
    art["seg_len"] = art.geometry.length

    # Pick longest distinct named arterials across Austin
    totals = art.groupby("clean_name")["seg_len"].sum().sort_values(ascending=False)
    labels: list[list] = []
    seen_xy: list[tuple[int, int]] = []

    for nm in totals.index[:160]:
        if len(labels) >= max_labels:
            break
        sub = art[art["clean_name"] == nm]
        # Place 1 label (or 2 for very long corridors > 12km) at representative midpoints
        g_all = sub.geometry.union_all()
        merged = g_all if isinstance(g_all, LineString) else linemerge(g_all)
        parts = [merged] if isinstance(merged, LineString) else [p for p in getattr(merged, "geoms", []) if isinstance(p, LineString)]
        if not parts:
            continue
        parts.sort(key=lambda p: p.length, reverse=True)
        pick_fracs = [0.5] if totals[nm] < 14000 else [0.3, 0.72]
        for idx_p, frac in enumerate(pick_fracs):
            ln = parts[min(idx_p, len(parts) - 1)]
            pt = ln.interpolate(frac, normalized=True)
            gx = int(round((pt.x - x0) / unit_m))
            gy = int(round((pt.y - y0) / unit_m))
            # Avoid packing labels closer than 1.2km in world space
            if any(math.hypot(gx - ox, gy - oy) < 55 for ox, oy in seen_xy):
                continue
            seen_xy.append((gx, gy))
            # Pretty Title Case
            pretty = nm.title()
            for tok_u, tok_r in [("Ml ", "ML "), ("Mlk", "MLK"), ("Fm ", "FM "), ("Rm ", "RM "), ("Us ", "US "), ("Sh ", "SH "), ("Ih ", "I-"), ("St ", "St "), ("Dr ", "Dr "), ("Blvd", "Blvd"), ("Pkwy", "Pkwy"), ("Expy", "Expy"), ("N ", "N "), ("S ", "S "), ("E ", "E "), ("W ", "W "), ("1St", "1st"), ("2Nd", "2nd"), ("3Rd", "3rd"), ("4Th", "4th"), ("5Th", "5th"), ("6Th", "6th"), ("7Th", "7th"), ("8Th", "8th"), ("9Th", "9th"), ("11Th", "11th"), ("12Th", "12th"), ("15Th", "15th"), ("24Th", "24th"), ("38Th", "38th"), ("45Th", "45th"), ("51St", "51st")]:
                pretty = pretty.replace(tok_u, tok_r)
            lvl_min = 0.42 if (sub["STREET_LEVEL"].max() >= 4 and totals[nm] >= 5500) else 0.75
            labels.append([pretty[:28], gx, gy, 4, lvl_min])
            if len(labels) >= max_labels:
                break
    return labels


def build_interactive_map_assets(cfg: StudyConfig) -> dict[str, Path]:
    """Generate street-level Canvas map payload + public GeoJSON buildout layers."""
    pub_dir = cfg.outputs_dir / "public_map"
    pub_dir.mkdir(parents=True, exist_ok=True)

    austin = load_austin_boundary(cfg, include_limited_purpose=False)
    austin_geom = austin.geometry.iloc[0]
    shapely.prepare(austin_geom)
    minx, miny, maxx, maxy = austin_geom.bounds
    pad = 1200.0
    x0 = math.floor((minx - pad) / 100.0) * 100.0
    y0 = math.floor((miny - pad) / 100.0) * 100.0
    unit_m = 20.0  # 20-meter precision: sharp at both citywide & block-level zoom
    gw = int(math.ceil((maxx + pad - x0) / unit_m))
    gh = int(math.ceil((maxy + pad - y0) / unit_m))
    clip_box = shapely.box(minx - 600, miny - 600, maxx + 600, maxy + 600)

    # 1. Council Districts (boundaries + label anchor points)
    districts_gdf = gpd.read_parquet(cfg.raw_dir / "coa" / "council_districts.parquet").to_crs(cfg.metric_crs)
    districts_out = []
    for _, r in districts_gdf.sort_values("COUNCIL_DISTRICT").iterrows():
        d_num = int(r["COUNCIL_DISTRICT"])
        rp = r.geometry.representative_point()
        polys = _geom_to_polys(r.geometry, x0, y0, unit_m, tol_m=180.0, min_area_m2=500000.0)
        districts_out.append({
            "d": d_num,
            "cx": int(round((rp.x - x0) / unit_m)),
            "cy": int(round((rp.y - y0) / unit_m)),
            "p": polys,
        })

    # 2. Parks & Greenbelts (instant visual landmarks)
    parks_gdf = gpd.read_parquet(cfg.raw_dir / "coa" / "parks.parquet").to_crs(cfg.metric_crs)
    parks_gdf = parks_gdf[parks_gdf.geometry.intersects(austin_geom)].copy()
    park_polys: list[str] = []
    for g in parks_gdf.geometry:
        park_polys.extend(_geom_to_polys(g.intersection(clip_box), x0, y0, unit_m, tol_m=55.0, min_area_m2=45000.0))

    # 3. Waterways: Lakes & Major Named Creeks
    lakes = gpd.read_parquet(cfg.raw_dir / "coa" / "lakes.parquet").to_crs(cfg.metric_crs)
    lakes = lakes[lakes["NAME"].isin(["Lady Bird Lake", "Lake Austin", "Colorado River", "Walter E. Long Lake"])].copy()
    lake_polys: list[str] = []
    for g in lakes.geometry:
        lake_polys.extend(_geom_to_polys(g.intersection(clip_box), x0, y0, unit_m, tol_m=55.0, min_area_m2=55000.0))

    creeks = gpd.read_parquet(cfg.raw_dir / "coa" / "creeks.parquet").to_crs(cfg.metric_crs)
    key_creeks = {
        "SHOAL CREEK", "WALLER CREEK", "BOGGY CREEK", "BARTON CREEK",
        "WILLIAMSON CREEK", "WALNUT CREEK", "ONION CREEK", "SLAUGHTER CREEK", "BULL CREEK",
    }
    crk = creeks[creeks["STREAM_NAME"].isin(key_creeks)].copy()
    crk = crk[crk.geometry.intersects(austin_geom)]
    creek_lines: list[str] = []
    for _, grp in crk.groupby("STREAM_NAME"):
        merged = linemerge(grp.geometry.union_all().intersection(clip_box))
        creek_lines.extend(_geom_to_lines(merged, x0, y0, unit_m, tol_m=100.0))

    # 4. Railroads (CapMetro Red Line & freight barriers)
    rails = gpd.read_parquet(cfg.raw_dir / "coa" / "railroads.parquet").to_crs(cfg.metric_crs)
    rails = rails[rails.geometry.intersects(austin_geom)]
    rail_lines = _geom_to_lines(linemerge(rails.geometry.union_all().intersection(clip_box)), x0, y0, unit_m, tol_m=75.0)

    # 5. Full 5-Tier Street-Level Basemap (ASMP Street Levels 5 -> 1!)
    asmp = gpd.read_parquet(cfg.raw_dir / "coa" / "asmp_street_network.parquet").to_crs(cfg.metric_crs)
    asmp = asmp[asmp.geometry.intersects(austin_geom)].copy()
    name_u = asmp["NAME"].fillna("").astype(str).str.upper()

    def _street_tier(lvl: int, tol: float, min_len: float, drop_ramps: bool = False) -> list[str]:
        sub = asmp[asmp["STREET_LEVEL"] == lvl]
        if drop_ramps:
            sub = sub[~name_u.loc[sub.index].str.contains("RAMP|TURNAROUND|FRONTAGE|SVRD", regex=True)]
        merged = linemerge(sub.geometry.union_all().intersection(clip_box))
        return _geom_to_lines(merged, x0, y0, unit_m, tol_m=tol, min_len_m=min_len)

    s5_lines = _street_tier(5, tol=110.0, min_len=120.0, drop_ramps=True)
    s4_lines = _street_tier(4, tol=75.0, min_len=90.0)
    s3_lines = _street_tier(3, tol=70.0, min_len=85.0)
    s2_lines = _street_tier(2, tol=65.0, min_len=80.0)
    s1_lines = _street_tier(1, tol=70.0, min_len=75.0)  # Local residential street grid!

    # Orientation & Neighborhood + Highway + Park + Auto-Extracted Arterial Labels
    # [name, gx, gy, kind (1=neighborhood, 2=hwy badge, 3=water/park, 4=arterial street), minScale]
    raw_landmarks = [
        ("Downtown", -97.7431, 30.2672, 1, 0.0),
        ("UT Austin", -97.7394, 30.2861, 1, 0.0),
        ("Mueller", -97.7056, 30.2981, 1, 0.0),
        ("The Domain", -97.7253, 30.4021, 1, 0.0),
        ("East Austin", -97.7160, 30.2640, 1, 0.0),
        ("Zilker", -97.7729, 30.2670, 1, 0.0),
        ("South Congress", -97.7525, 30.2360, 1, 0.0),
        ("ABIA Airport", -97.6664, 30.1975, 1, 0.0),
        ("Hyde Park", -97.7295, 30.3055, 1, 0.45),
        ("Clarksville", -97.7615, 30.2810, 1, 0.55),
        ("Crestview", -97.7280, 30.3435, 1, 0.45),
        ("Allandale", -97.7485, 30.3420, 1, 0.45),
        ("North Loop", -97.7195, 30.3160, 1, 0.55),
        ("Cherrywood", -97.7155, 30.2905, 1, 0.55),
        ("Holly", -97.7190, 30.2525, 1, 0.55),
        ("Govalle", -97.6945, 30.2625, 1, 0.50),
        ("Montopolis", -97.6990, 30.2320, 1, 0.40),
        ("Riverside", -97.7255, 30.2385, 1, 0.40),
        ("Barton Hills", -97.7815, 30.2495, 1, 0.45),
        ("South Lamar", -97.7720, 30.2410, 1, 0.45),
        ("St. Johns", -97.7010, 30.3335, 1, 0.45),
        ("Tarrytown", -97.7735, 30.2960, 1, 0.45),
        ("Circle C", -97.8680, 30.1960, 1, 0.30),
        ("Oak Hill", -97.8600, 30.2360, 1, 0.30),
        ("Tech Ridge", -97.6670, 30.4080, 1, 0.35),
        ("I-35", -97.7180, 30.3260, 2, 0.0),
        ("I-35", -97.7520, 30.2140, 2, 0.0),
        ("MoPac", -97.7600, 30.3380, 2, 0.0),
        ("MoPac", -97.8120, 30.2320, 2, 0.0),
        ("US 183", -97.7790, 30.4320, 2, 0.0),
        ("US 183", -97.6850, 30.2880, 2, 0.0),
        ("SH 71", -97.7680, 30.2230, 2, 0.0),
        ("Loop 360", -97.8010, 30.3400, 2, 0.0),
        ("US 290", -97.6620, 30.3320, 2, 0.0),
        ("Lady Bird Lake", -97.7410, 30.2595, 3, 0.0),
        ("Zilker Park", -97.7725, 30.2665, 3, 0.50),
        ("Walnut Creek Park", -97.6860, 30.4005, 3, 0.40),
        ("Roy G. Guerrero", -97.7055, 30.2445, 3, 0.50),
    ]
    lm_gdf = gpd.GeoDataFrame(
        {"name": [x[0] for x in raw_landmarks], "kind": [x[3] for x in raw_landmarks], "ms": [x[4] for x in raw_landmarks]},
        geometry=[Point(x[1], x[2]) for x in raw_landmarks],
        crs="EPSG:4326",
    ).to_crs(cfg.metric_crs)
    landmarks = [
        [r["name"], int(round((r.geometry.x - x0) / unit_m)), int(round((r.geometry.y - y0) / unit_m)), int(r["kind"]), float(r["ms"])]
        for _, r in lm_gdf.iterrows()
    ]
    landmarks.extend(_extract_arterial_labels(asmp, x0, y0, unit_m, max_labels=85))

    # Quick-zoom regional presets in grid coordinates [name, cx, cy, span_units]
    raw_presets = [
        ("Citywide", -97.745, 30.295, 38000),
        ("Central / UT", -97.740, 30.282, 8500),
        ("East Austin", -97.705, 30.268, 10500),
        ("North Central", -97.722, 30.355, 12000),
        ("South Austin", -97.775, 30.215, 12500),
        ("West / NW", -97.805, 30.375, 17500),
    ]
    pr_gdf = gpd.GeoDataFrame(
        {"name": [p[0] for p in raw_presets], "span": [p[3] for p in raw_presets]},
        geometry=[Point(p[1], p[2]) for p in raw_presets],
        crs="EPSG:4326",
    ).to_crs(cfg.metric_crs)
    presets = [
        [r["name"], int(round((r.geometry.x - x0) / unit_m)), int(round((r.geometry.y - y0) / unit_m)), int(round(r["span"] / unit_m))]
        for _, r in pr_gdf.iterrows()
    ]

    # 6. Hexagonal Area Cycling Propensity Surface (~750m hex radius)
    bg_prop = gpd.read_parquet(cfg.outputs_dir / "propensity_variant" / "neighborhood_cycling_propensity.parquet").to_crs(cfg.metric_crs)
    hex_radius_m = 750.0
    hexes = _build_hex_grid(bg_prop, austin_geom, x0, y0, unit_m, hex_radius_m=hex_radius_m)

    # 7. Built Today (Complete) & Funded/Construction AAA Bicycle Priority Network
    aaa = gpd.read_parquet(cfg.raw_dir / "coa" / "aaa_moped_lines.parquet").to_crs(cfg.metric_crs)
    aaa["phase"] = aaa["current_phase_name_simple"].fillna("Potential").astype(str)
    aaa_in = aaa[aaa.geometry.intersects(austin_geom)].copy()

    built_gdf = aaa_in[aaa_in["phase"] == "Complete"].copy()
    funded_gdf = aaa_in[aaa_in["phase"].isin(["Construction", "Active"])].copy()

    built_gj = pub_dir / "aaa_built_today.geojson"
    funded_gj = pub_dir / "aaa_funded_pipeline.geojson"
    for gdf_part, out_p in [(built_gdf, built_gj), (funded_gdf, funded_gj)]:
        ex = gdf_part[["project_name", "component_name_full", "phase", "geometry"]].to_crs("EPSG:4326").copy()
        ex["geometry"] = ex.geometry.simplify(0.00015, preserve_topology=False)
        ex.to_file(out_p, driver="GeoJSON")

    built_lines = _geom_to_lines(linemerge(built_gdf.geometry.union_all().intersection(clip_box)), x0, y0, unit_m, tol_m=65.0)
    funded_lines = _geom_to_lines(linemerge(funded_gdf.geometry.union_all().intersection(clip_box)), x0, y0, unit_m, tol_m=65.0)

    # 8. ALL Unbuilt AAA Bicycle Priority Network Projects (Potential + Active + Construction + On Hold!)
    pv_all = gpd.read_parquet(cfg.outputs_dir / "propensity_variant" / "all_unbuilt_aaa_propensity_variant.parquet").to_crs(cfg.metric_crs)
    pot_only = pv_all[pv_all["phase"] == "Potential"].copy()
    act_con = pv_all[pv_all["phase"].isin(["Active", "Construction", "On hold"])].copy()

    keep_ids = set(
        pd.concat([
            pv_all.sort_values("all_unbuilt_propensity_rank").head(45),
            pv_all.sort_values("all_unbuilt_main_rank").head(45),
            pot_only.sort_values("unfunded_propensity_rank").head(35),
            pot_only.sort_values("unfunded_main_rank").head(35),
            act_con.sort_values("all_unbuilt_propensity_rank").head(28),
            act_con.sort_values("all_unbuilt_main_rank").head(20),
            pv_all[pv_all["is_quick_win"]].sort_values("roi_per_mile_score", ascending=False).head(18),
            pv_all[pv_all["alignment_vs_city"].astype(str).str.contains("Hidden Gem", na=False)].sort_values("data_priority_score", ascending=False).head(15),
            pv_all[pv_all["all_unbuilt_propensity_rank"] <= 55].sort_values("all_unbuilt_rank_shift", ascending=False).head(15),
            pv_all[pv_all["all_unbuilt_main_rank"] <= 55].sort_values("all_unbuilt_rank_shift", ascending=True).head(15),
        ])["project_id"].astype(str).tolist()
    )
    proj_sel = pv_all[pv_all["project_id"].astype(str).isin(keep_ids)].sort_values("all_unbuilt_propensity_rank").copy()

    projects_out = []
    for _, r in proj_sel.iterrows():
        lines = _geom_to_lines(r.geometry, x0, y0, unit_m, tol_m=40.0)
        if not lines:
            continue
        c = r.geometry.centroid
        projects_out.append({
            "id": str(r["project_id"]),
            "n": str(r["project_name"])[:76],
            "ph": str(r["phase"]),
            "d": int(r["council_district"]) if pd.notna(r["council_district"]) else 0,
            "mi": round(float(r["length_miles"]), 2),
            "mr": int(r["all_unbuilt_main_rank"]),
            "pr": int(r["all_unbuilt_propensity_rank"]),
            "sh": int(r["all_unbuilt_rank_shift"]),
            "umr": int(r["unfunded_main_rank"]) if pd.notna(r["unfunded_main_rank"]) else 0,
            "upr": int(r["unfunded_propensity_rank"]) if pd.notna(r["unfunded_propensity_rank"]) else 0,
            "ms": round(float(r["data_priority_score"]), 1),
            "ps": round(float(r["propensity_weighted_score"]), 1),
            "s3": round(float(r["city_scenario3_score"]), 1) if pd.notna(r["city_scenario3_score"]) else 0.0,
            "ap": round(float(r["area_cycling_propensity"]), 1),
            "isl": int(r["islands_bridged_today"]) if pd.notna(r["islands_bridged_today"]) else 0,
            "u": int(round(float(r["unlocked_pop_jobs_today"]))) if pd.notna(r["unlocked_pop_jobs_today"]) else 0,
            "blk": int(round(float(r["max_blocked_commute_today"]))) if pd.notna(r["max_blocked_commute_today"]) else 0,
            "ksi": int(r["corridor_vz_ksi"]) if pd.notna(r["corridor_vz_ksi"]) else 0,
            "tag": str(r["alignment_vs_city"]),
            "qw": 1 if bool(r["is_quick_win"]) else 0,
            "cx": int(round((c.x - x0) / unit_m)),
            "cy": int(round((c.y - y0) / unit_m)),
            "g": lines,
        })

    # 9. Top Completely Omitted High-Stress Arterials
    missed_e = gpd.read_parquet(cfg.outputs_dir / "missing_links" / "missed_offlimits_arterial_edges.parquet").to_crs(cfg.metric_crs)
    missed_pv = pd.read_csv(cfg.outputs_dir / "propensity_variant" / "missed_arterials_propensity_variant.csv")
    missed_sel_df = pd.concat([
        missed_pv.sort_values("propensity_rank").head(35),
        missed_pv.sort_values("main_rank").head(35),
    ]).drop_duplicates(subset=["corridor_name", "council_district"]).sort_values("propensity_rank")

    missed_e["corridor_name"] = (
        missed_e["name"]
        .fillna(missed_e["ctn_full_street_name"])
        .fillna(missed_e["coa_full_street_name"])
        .fillna(missed_e["ref"])
        .fillna("(unnamed)")
    )
    missed_out = []
    for _, r in missed_sel_df.iterrows():
        sub = missed_e[(missed_e["corridor_name"] == r["corridor_name"]) & (missed_e["council_district"] == r["council_district"])]
        if len(sub) == 0:
            continue
        geom = linemerge(sub.geometry.union_all())
        lines = _geom_to_lines(geom, x0, y0, unit_m, tol_m=45.0)
        if not lines:
            continue
        c = geom.centroid
        missed_out.append({
            "n": str(r["corridor_name"])[:48],
            "d": int(r["council_district"]) if pd.notna(r["council_district"]) else 0,
            "mi": round(float(r["unplanned_miles"]), 2),
            "mr": int(r["main_rank"]),
            "pr": int(r["propensity_rank"]),
            "sh": int(r["rank_shift"]),
            "ap": round(float(r["area_propensity"]), 1),
            "lat": round(float(r["mean_latent_score"]), 1),
            "mph": int(round(float(r["median_speed_mph"]))) if pd.notna(r["median_speed_mph"]) else 40,
            "hin": 1 if bool(r["any_hin"]) else 0,
            "cx": int(round((c.x - x0) / unit_m)),
            "cy": int(round((c.y - y0) / unit_m)),
            "g": lines,
        })

    # 10. Top Physical Barrier Crossing Hotspots (Type 1 — Creeks, Highways, Rail)
    bar_gdf = gpd.read_parquet(cfg.outputs_dir / "missing_links" / "barrier_crossing_hotspots.parquet").to_crs(cfg.metric_crs)
    bar_pv = pd.read_csv(cfg.outputs_dir / "propensity_variant" / "barriers_propensity_variant.csv")
    bar_m = bar_gdf[["cluster_id", "geometry"]].merge(bar_pv, on="cluster_id", how="inner")
    bar_sel = pd.concat([
        bar_m.sort_values("propensity_rank").head(75),
        bar_m.sort_values("main_rank").head(75),
    ]).drop_duplicates(subset=["cluster_id"]).sort_values("propensity_rank")

    barriers_out = []
    for _, r in bar_sel.iterrows():
        pt = r.geometry.centroid
        detail = ""
        for col in ["creek_name", "highway_name", "lake_name", "watershed_name"]:
            val = r.get(col)
            if pd.notna(val) and str(val).strip() and str(val).lower() != "none":
                detail = str(val).strip()
                break
        if not detail:
            detail = str(r.get("primary_barrier", "Barrier"))
        barriers_out.append({
            "id": int(r["cluster_id"]),
            "x": int(round((pt.x - x0) / unit_m)),
            "y": int(round((pt.y - y0) / unit_m)),
            "mr": int(r["main_rank"]),
            "pr": int(r["propensity_rank"]),
            "sh": int(r["rank_shift"]),
            "t": str(r["primary_barrier"])[:32],
            "nm": detail[:42],
            "d": int(r["council_district"]) if pd.notna(r["council_district"]) else 0,
            "pairs": int(r["n_severed_pairs"]),
            "rat": round(float(r["median_ratio_b"]), 1) if pd.notna(r["median_ratio_b"]) else 0.0,
            "bs": 1 if bool(r["is_planning_blind_spot"]) else 0,
            "ap": round(float(r["area_cycling_propensity"]), 1),
        })

    # 11. Surgical Existing Island Gaps split into Intersection Crossings (<50m) vs Short Block Gaps (50-600m) + Area Propensity
    ig = gpd.read_parquet(cfg.outputs_dir / "missing_links" / "island_gaps_existing_priority.parquet").to_crs(cfg.metric_crs).reset_index(drop=True)
    ig_pts = gpd.GeoDataFrame(geometry=ig.geometry.centroid, crs=cfg.metric_crs)
    ig_j = gpd.sjoin_nearest(
        ig_pts,
        bg_prop[["area_cycling_propensity", "propensity_multiplier", "geometry"]],
        how="left",
        max_distance=1500.0,
    )
    ig_j = ig_j[~ig_j.index.duplicated(keep="first")]
    ig["area_cycling_propensity"] = ig_j["area_cycling_propensity"].fillna(50.0).round(1).to_numpy()
    ig["propensity_multiplier"] = ig_j["propensity_multiplier"].fillna(0.85).round(3).to_numpy()
    ig["gap_category"] = np.where(ig["length_m"] < 50.0, "Intersection Crossing (<50m)", "Short Block Gap (50-600m)")
    ig["propensity_unlock_per_100m"] = (ig["unlock_score_per_100m"] * ig["propensity_multiplier"]).round(1)

    # Rank within each category under both Main Model and Area Demand Variant
    ig["cat_main_rank"] = ig.groupby("gap_category")["unlock_score_per_100m"].rank(ascending=False, method="min").astype(int)
    ig["cat_prop_rank"] = ig.groupby("gap_category")["propensity_unlock_per_100m"].rank(ascending=False, method="min").astype(int)

    pv_ig_csv = cfg.outputs_dir / "propensity_variant" / "island_gaps_propensity_variant.csv"
    ig.sort_values(["gap_category", "cat_prop_rank"]).drop(columns=["geometry"]).to_csv(pv_ig_csv, index=False)

    # Keep top 55 of each category (union of Main + Area Demand Variant)
    ig_sel = pd.concat([
        ig[ig["gap_category"] == "Intersection Crossing (<50m)"].nsmallest(45, "cat_prop_rank"),
        ig[ig["gap_category"] == "Intersection Crossing (<50m)"].nsmallest(35, "cat_main_rank"),
        ig[ig["gap_category"] == "Short Block Gap (50-600m)"].nsmallest(45, "cat_prop_rank"),
        ig[ig["gap_category"] == "Short Block Gap (50-600m)"].nsmallest(35, "cat_main_rank"),
    ]).drop_duplicates(subset=["edge_id"]).sort_values("cat_prop_rank")

    gaps_out = []
    for _, r in ig_sel.iterrows():
        is_block = 1 if float(r["length_m"]) >= 50.0 else 0
        lines = _geom_to_lines(r.geometry, x0, y0, unit_m, tol_m=15.0, min_len_m=1.0) if is_block else []
        c = r.geometry.centroid
        gaps_out.append({
            "n": str(r["street_name"])[:42] if pd.notna(r["street_name"]) else "(unnamed connector)",
            "d": int(r["council_district"]) if pd.notna(r["council_district"]) else 0,
            "sub": is_block,  # 0 = Intersection Crossing (<50m), 1 = Short Block Gap (50-600m)
            "m": int(round(float(r["length_m"]))),
            "mph": int(round(float(r["effective_speed_mph"]))) if pd.notna(r["effective_speed_mph"]) else 35,
            "act": int(round(float(r["smaller_island_activity"]))) if pd.notna(r["smaller_island_activity"]) else 0,
            "aaa": 1 if bool(r["is_planned_aaa"]) else 0,
            "hin": 1 if bool(r["is_hin_combined"]) else 0,
            "mr": int(r["cat_main_rank"]),
            "pr": int(r["cat_prop_rank"]),
            "ap": round(float(r["area_cycling_propensity"]), 1),
            "cx": int(round((c.x - x0) / unit_m)),
            "cy": int(round((c.y - y0) / unit_m)),
            "g": lines,
        })

    # 12. ALL Plan-Blind ~3-4 Block High-Stress Street Segments (1,500+ uniform segments across ALL of Austin!)
    seg_pq = cfg.outputs_dir / "segment_grid" / "austin_street_segments_scored.parquet"
    segs_out = []
    if seg_pq.exists():
        seg_gdf = gpd.read_parquet(seg_pq).to_crs(cfg.metric_crs)
        st_code_map = {
            "Not in Bike Plan": 0,
            "In Bike Plan (Not on AAA List)": 1,
            "Unfunded AAA Priority": 2,
            "Active / In Design": 3,
            "Under Construction": 4,
        }
        for _, r in seg_gdf.iterrows():
            lines = _geom_to_lines(r.geometry, x0, y0, unit_m, tol_m=30.0, min_len_m=20.0)
            if not lines:
                continue
            c = r.geometry.centroid
            segs_out.append([
                str(r["segment_id"]),                                               # 0
                str(r["segment_label"])[:58],                                       # 1
                int(r["council_district"]) if pd.notna(r["council_district"]) else 0, # 2
                round(float(r["corridor_miles"]), 2),                               # 3
                st_code_map.get(str(r["plan_status"]), 0),                          # 4
                int(r["main_rank"]),                                                # 5 (original main rank)
                int(r["propensity_rank"]),                                          # 6 (original prop rank)
                int(r["bike_first_prop_rank"]),                                     # 7 (bike-first prop rank)
                round(float(r["score_no_alternative"]), 1),                         # 8  Pillar: No Parallel Alt
                round(float(r["score_connectivity"]), 1),                           # 9  Pillar: Island Connectivity
                round(float(r["score_demand"]), 1),                                 # 10 Pillar: Blocked Demand
                round(float(r["score_safety_bikeped"]), 1),                         # 11 Pillar: Bike/Ped Safety Only
                round(float(r["score_safety_all"]), 1),                             # 12 Pillar: All Crash & Speed
                round(float(r["score_equity"]), 1),                                 # 13 Pillar: Zero-Car Equity
                round(float(r["area_cycling_propensity"]), 1),                      # 14 Area Propensity (0-100)
                round(float(r["propensity_multiplier"]), 3),                        # 15 Propensity Multiplier (0.35-1.35)
                round(float(r["alt_detour_ratio"]), 2),                             # 16 Parallel Bypass Ratio
                int(r["alt_extra_m"]),                                              # 17 Parallel Bypass Extra Meters
                int(r["islands_bridged_today"]),                                    # 18
                int(round(float(r["unlocked_pop_jobs_today"]))),                    # 19
                int(round(float(r["blocked_commute_3mi"]))),                        # 20
                int(r["vz_ksi"]),                                                   # 21
                int(r["ped_bike_ksi"]),                                             # 22
                int(round(float(r["posted_mph"]))) if pd.notna(r["posted_mph"]) else 35, # 23
                1 if bool(r["any_hin"]) else 0,                                     # 24
                1 if bool(r["is_txdot"]) else 0,                                    # 25
                int(round((c.x - x0) / unit_m)),                                    # 26 cx
                int(round((c.y - y0) / unit_m)),                                    # 27 cy
                lines,                                                              # 28 encoded polylines
                str(r["project_name"])[:48] if pd.notna(r["project_name"]) else "", # 29
                str(r["rec_facility"])[:32] if pd.notna(r["rec_facility"]) else "", # 30
                round(float(r["score_no_alternative_ride"]), 1) if "score_no_alternative_ride" in r else round(float(r["score_no_alternative"]), 1),  # 31
                int(r["ride_extra_m"]) if "ride_extra_m" in r else int(r["alt_extra_m"]),  # 32
            ])

    payload = {
        "meta": {
            "w": gw,
            "h": gh,
            "unit_m": unit_m,
            "hex_r": round(hex_radius_m / unit_m, 2),
        },
        "districts": districts_out,
        "parks": park_polys,
        "lakes": lake_polys,
        "creeks": creek_lines,
        "rails": rail_lines,
        "s5": s5_lines,
        "s4": s4_lines,
        "s3": s3_lines,
        "s2": s2_lines,
        "s1": s1_lines,
        "lm": landmarks,
        "presets": presets,
        "hex": hexes,
        "built": built_lines,
        "funded": funded_lines,
        "segs": segs_out,
        "projects": projects_out,
        "missed": missed_out,
        "barriers": barriers_out,
        "gaps": gaps_out,
    }

    js_path = pub_dir / "canvas_map_payload.js"
    raw_json = json.dumps(payload, separators=(",", ":"))
    js_path.write_text(f"const MAP_DATA = {raw_json};\n", encoding="utf-8")

    print(f"[MapBuilder] Wrote {js_path} ({len(raw_json)/1024:.1f} KB)")
    for k, v in payload.items():
        if k == "meta":
            continue
        sz = len(json.dumps(v, separators=(",", ":"))) / 1024.0
        print(f"  - {k:10s}: {len(v):5d} items | {sz:6.1f} KB")

    # Summary of project phases included
    ph_counts = pd.Series([p["ph"] for p in projects_out]).value_counts().to_dict()
    print(f"  [Projects included by phase]: {ph_counts}")

    return {
        "canvas_payload": js_path,
        "built_geojson": built_gj,
        "funded_geojson": funded_gj,
    }
