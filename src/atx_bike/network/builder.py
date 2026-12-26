"""Unified Austin routing graph builder (OSM backbone + CoA + TxDOT + Vision Zero conflation).

Key design principles for accuracy:
1. Uses OpenStreetMap ways clipped to Austin as the topological backbone, preserving
   off-street paths, park cut-throughs, bridges, and exact ``osm_id`` linkage for Strava Metro.
2. Splits OSM ways at every shared node (interior intersection) so connectivity is exact.
3. Conflates City of Austin Bicycle Facilities, Urban Trails, ASMP, TxDOT Roadway Inventory,
   TxDOT Observed Speeds, and Vision Zero High Injury Network using bearing-aware parallel
   overlap so cross-streets never contaminate attributes.
4. Produces one unified edge GeoParquet + node GeoParquet supporting three routing views:
   - Graph A: Existing low-stress network (lts_existing <= 2)
   - Graph B: Planned low-stress network (lts_planned <= 2)
   - Graph C: Unconstrained traversable street/trail network (excluding freeways)
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import geopandas as gpd
import numpy as np
import osmium
import pandas as pd
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from shapely.geometry import LineString, Point

from atx_bike.config import StudyConfig
from atx_bike.network.lts import (
    DEFAULT_LANES_BY_HIGHWAY,
    DEFAULT_SPEED_BY_HIGHWAY,
    parse_lanes,
    parse_maxspeed_mph,
    score_dataframe_lts,
)
from atx_bike.spatial import conflate_lines_by_buffer_and_bearing, match_lines_locally, street_name_key

# Highway classes considered part of the navigable street + trail graph (motorways kept for barrier/crossing context)
ROUTABLE_HIGHWAYS = {
    "motorway",
    "motorway_link",
    "trunk",
    "trunk_link",
    "primary",
    "primary_link",
    "secondary",
    "secondary_link",
    "tertiary",
    "tertiary_link",
    "unclassified",
    "residential",
    "living_street",
    "service",
    "cycleway",
    "path",
    "footway",
    "pedestrian",
    "track",
    "bridleway",
}

CORNER_GAP_M = 15.0  # two mapped corners this close together are treated as one

KEEP_WAY_TAGS = (
    "highway",
    "name",
    "ref",
    "maxspeed",
    "lanes",
    "oneway",
    "oneway:bicycle",
    "cycleway",
    "cycleway:left",
    "cycleway:right",
    "cycleway:both",
    "cycleway:separation",
    "bicycle",
    "foot",
    "footway",
    "access",
    "service",
    "surface",
    "bridge",
    "tunnel",
    "layer",
    "width",
)


def _is_bike_graph_way(tags) -> bool:
    """Filter OSM ways to navigable streets and true bikeable paths/trails (excluding narrow sidewalks/driveways)."""
    hw = tags.get("highway")
    if hw not in ROUTABLE_HIGHWAYS:
        return False
    if tags.get("service") in {"parking_aisle", "driveway", "emergency_access", "drive-through"}:
        return False
    if tags.get("access") == "private" and tags.get("bicycle") not in {"yes", "designated", "permissive"}:
        return False
    if tags.get("bicycle") == "no" and hw not in {"motorway", "motorway_link", "trunk", "primary", "secondary"}:
        return False
    if hw == "footway":
        # Exclude standard sidewalks and crosswalk stubs unless explicitly designated for bikes
        if tags.get("bicycle") not in {"yes", "designated", "permissive"}:
            return False
    if hw == "path" and tags.get("footway") == "sidewalk" and tags.get("bicycle") not in {"yes", "designated"}:
        return False
    return True


class _NodeCountHandler(osmium.SimpleHandler):
    def __init__(self) -> None:
        super().__init__()
        self.node_counts: Counter[int] = Counter()

    def way(self, w: osmium.osm.Way) -> None:
        if not w.tags or not _is_bike_graph_way(w.tags):
            return
        nrefs = [nd.ref for nd in w.nodes]
        if len(nrefs) < 2:
            return
        # Mark endpoints with >=2 so they are always preserved as graph nodes
        self.node_counts[nrefs[0]] += 2
        self.node_counts[nrefs[-1]] += 2
        for ref in nrefs[1:-1]:
            self.node_counts[ref] += 1


class _SplitEdgeHandler(osmium.SimpleHandler):
    def __init__(self, split_nodes: set[int]) -> None:
        super().__init__()
        self.split_nodes = split_nodes
        self.edges: list[dict] = []
        self.nodes: dict[int, tuple[float, float]] = {}

    def way(self, w: osmium.osm.Way) -> None:
        if not w.tags or not _is_bike_graph_way(w.tags):
            return

        pts: list[tuple[int, float, float]] = [
            (nd.ref, nd.lon, nd.lat) for nd in w.nodes if nd.location.valid()
        ]
        if len(pts) < 2:
            return

        base_tags = {k.replace(":", "_"): w.tags.get(k) for k in KEEP_WAY_TAGS}

        seg_start = 0
        for i in range(1, len(pts)):
            is_end = i == len(pts) - 1
            if is_end or pts[i][0] in self.split_nodes:
                sub = pts[seg_start : i + 1]
                if len(sub) >= 2:
                    u_id, u_lon, u_lat = sub[0]
                    v_id, v_lon, v_lat = sub[-1]
                    self.nodes[u_id] = (u_lon, u_lat)
                    self.nodes[v_id] = (v_lon, v_lat)
                    rec = {
                        "osm_id": w.id,
                        "u": u_id,
                        "v": v_id,
                        "sub_idx": seg_start,
                        **base_tags,
                        "geometry": LineString([(lon, lat) for _, lon, lat in sub]),
                    }
                    self.edges.append(rec)
                seg_start = i


def extract_topological_osm_graph(pbf_path: Path) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """Build intersection-split edge and node GeoDataFrames directly from clipped austin.osm.pbf."""
    counter = _NodeCountHandler()
    counter.apply_file(str(pbf_path), locations=False)
    split_nodes = {nid for nid, cnt in counter.node_counts.items() if cnt >= 2}

    splitter = _SplitEdgeHandler(split_nodes)
    splitter.apply_file(str(pbf_path), locations=True, idx="flex_mem")

    edges = gpd.GeoDataFrame(splitter.edges, crs="EPSG:4326")
    edges["edge_id"] = np.arange(len(edges), dtype=np.int64)

    nodes = gpd.GeoDataFrame(
        {
            "node_id": list(splitter.nodes.keys()),
            "geometry": [Point(lon, lat) for lon, lat in splitter.nodes.values()],
        },
        crs="EPSG:4326",
    )
    return nodes, edges


def normalize_coa_facility_tier(raw_val: object) -> str:
    """Map City of Austin BICYCLE_FACILITY / REC_BICYCLE_FACILITY strings into standardized LTS tiers."""
    if raw_val is None or (isinstance(raw_val, float) and np.isnan(raw_val)):
        return "none"
    s = str(raw_val).strip().lower()
    if not s or s in {"none", "null", "n/a", "no facility"}:
        return "none"
    if any(k in s for k in ("protected", "separated", "urban trail", "shared use", "trail", "path", "two-way", "cycle track", "off-street", "all ages")):
        return "separated"
    if "neighborhood bikeway" in s or "quiet street" in s or "bicycle boulevard" in s:
        return "neighborhood_bikeway"
    if "buffered" in s:
        return "buffered_lane"
    if any(k in s for k in ("bike lane", "bicycle lane", "shoulder", "climbing lane")):
        return "bike_lane"
    return "none"


def infer_osm_facility_tier(df: pd.DataFrame) -> pd.Series:
    """Fallback facility tier from OSM cycleway/highway tags when CoA GIS has no match."""
    hw = df["highway"].fillna("").astype(str).str.lower()
    cw_cols = [c for c in ("cycleway", "cycleway_left", "cycleway_right", "cycleway_both") if c in df.columns]
    cw_combined = df[cw_cols].fillna("").astype(str).agg(" ".join, axis=1).str.lower() if cw_cols else pd.Series("", index=df.index)
    sep = df["cycleway_separation"].fillna("").astype(str).str.lower() if "cycleway_separation" in df.columns else pd.Series("", index=df.index)

    out = pd.Series("none", index=df.index)
    out[cw_combined.str.contains("lane|shoulder", regex=True)] = "bike_lane"
    out[cw_combined.str.contains("track", regex=True) | sep.str.contains("curb|bollard|barrier|planter|flex_post", regex=True)] = "separated"
    out[hw.isin({"cycleway", "path", "footway", "pedestrian", "track", "bridleway"})] = "separated"
    return out


def corner_gaps(edges_m: gpd.GeoDataFrame) -> pd.Series:
    """Very short pieces of street between two corners that are really one crossing.

    The two sides of a cross street are often mapped a few meters apart (W 6th at Blanco). Without this, a rider would have
    to travel along the busy street for those few meters, so the model said nobody could cross. Freeways and ramps are left out.
    """
    first = shapely.get_point(edges_m.geometry.to_numpy(), 0)
    last = shapely.get_point(edges_m.geometry.to_numpy(), -1)
    short = (shapely.distance(first, last) <= CORNER_GAP_M) & (edges_m["length_m"].to_numpy() <= 2 * CORNER_GAP_M)
    big = edges_m["highway"].isin({"motorway", "motorway_link", "trunk", "trunk_link"}).to_numpy()
    out = pd.Series(short & ~big, index=edges_m.index)

    # Several short pieces in a row can add up to a stretch of busy street. Those are not one corner.
    busy = edges_m[out & (edges_m["lts_existing"] >= 3)]
    ends, code = np.unique(busy[["u", "v"]].to_numpy(), return_inverse=True)
    code = code.reshape(-1, 2)
    links = csr_matrix((np.ones(len(busy)), (code[:, 0], code[:, 1])), shape=(len(ends), len(ends)))
    chain = connected_components(links, directed=False)[1][code[:, 0]]
    box = busy.geometry.bounds.groupby(chain).agg({"minx": "min", "miny": "min", "maxx": "max", "maxy": "max"})
    too_long = np.hypot(box["maxx"] - box["minx"], box["maxy"] - box["miny"]) > 2 * CORNER_GAP_M
    out.loc[busy.index[too_long.to_numpy()[chain]]] = False
    return out


def city_posted_speed(edges_m: gpd.GeoDataFrame, limits: gpd.GeoDataFrame) -> pd.Series:
    """City posted speed limit (mph) on each edge, or NaN.

    The street name must match, so that an alley does not take the limit of the arterial beside it.
    """
    lim = limits[(limits["LINE_TYPE"] == "On-Street") & (limits["SPEED_LIMIT"] >= 15) & limits.geometry.notna()].reset_index(drop=True)
    m = match_lines_locally(edges_m.geometry.to_numpy(), lim.geometry)
    name = street_name_key(edges_m["name"]).to_numpy()[m["edge"]]
    m = m[(name != "") & (name == street_name_key(lim["FULL_STREET_NAME"]).to_numpy()[m["line"]])]
    m = m.sort_values("d").drop_duplicates(["edge", "s"])
    mph = pd.Series(lim["SPEED_LIMIT"].to_numpy(float)[m["line"]]).groupby(m["edge"].to_numpy()).median()
    return pd.Series(np.arange(len(edges_m)), index=edges_m.index).map(mph).astype(float)


def build_unified_network(cfg: StudyConfig, *, force: bool = False) -> dict[str, Path]:
    """Build and save the unified Austin network (edges & nodes in metric CRS) ready for Graphs A/B/C."""
    out_edges = cfg.processed_dir / "austin_network_edges.parquet"
    out_nodes = cfg.processed_dir / "austin_network_nodes.parquet"
    if not force and out_edges.exists() and out_nodes.exists():
        print("  [skip] unified Austin network already built")
        return {"edges": out_edges, "nodes": out_nodes}

    filtered_pbf = cfg.raw_dir / "osm" / "austin_filtered.osm.pbf"
    pbf_path = filtered_pbf if filtered_pbf.exists() else cfg.raw_dir / "osm" / "austin.osm.pbf"
    print(f"[network] Extracting intersection-split topological OSM graph from {pbf_path.name}...")
    nodes, edges = extract_topological_osm_graph(pbf_path)
    nodes_m = nodes.to_crs(cfg.metric_crs)
    edges_m = edges.to_crs(cfg.metric_crs)
    edges_m["length_m"] = edges_m.geometry.length

    # 1a. Conflate City of Austin Comprehensive Transportation Network (Bike_Level_of_Comfort_CTN — most up-to-date existing facilities, slope, speed, agency)
    ctn_path = cfg.raw_dir / "coa" / "bike_loc_ctn.parquet"
    if ctn_path.exists():
        print("[network] Conflating CoA Bike_Level_of_Comfort_CTN (comfort, slope, speed, maintenance agency)...")
        ctn = gpd.read_parquet(ctn_path).to_crs(cfg.metric_crs)
        ctn_cols = [
            c
            for c in (
                "BICYCLE_FACILITY",
                "BIKE_LEVEL_OF_COMFORT",
                "REC_BICYCLE_FACILITY",
                "REC_BICYCLE_AAANETWORK",
                "SPEED_LIMIT",
                "THRU_LANE_COUNT",
                "TOTAL_LANE_COUNT",
                "PAVEMENT_WIDTH",
                "SLOPE",
                "MAINTENANCE_AGENCY",
                "HIN",
                "BRIDGE",
                "FULL_STREET_NAME",
            )
            if c in ctn.columns
        ]
        matched = conflate_lines_by_buffer_and_bearing(edges_m, ctn, ctn_cols, buffer_m=18.0)
        for c in ctn_cols:
            edges_m[f"ctn_{c.lower()}"] = matched[c]

    # 1b. Conflate City of Austin Bicycle Facilities (full recommended/planned AAA network)
    bf_path = cfg.raw_dir / "coa" / "bicycle_facilities.parquet"
    if bf_path.exists():
        print("[network] Conflating CoA Bicycle Facilities (existing & planned AAA)...")
        bf = gpd.read_parquet(bf_path).to_crs(cfg.metric_crs)
        bf_cols = [
            c
            for c in (
                "BICYCLE_FACILITY",
                "BIKE_LEVEL_OF_COMFORT",
                "REC_BICYCLE_FACILITY",
                "REC_BICYCLE_AAANETWORK",
                "FULL_STREET_NAME",
            )
            if c in bf.columns
        ]
        matched = conflate_lines_by_buffer_and_bearing(edges_m, bf, bf_cols, buffer_m=18.0)
        for c in bf_cols:
            edges_m[f"coa_{c.lower()}"] = matched[c]

    # 2. Conflate City of Austin Urban Trails
    ut_path = cfg.raw_dir / "coa" / "urban_trails.parquet"
    if ut_path.exists():
        print("[network] Conflating CoA Urban Trails...")
        ut = gpd.read_parquet(ut_path).to_crs(cfg.metric_crs)
        ut_cols = [c for c in ("URBAN_TRAIL_NAME", "BUILD_STATUS", "MANAGING_AGENCY_NAME", "WIDTH") if c in ut.columns]
        matched = conflate_lines_by_buffer_and_bearing(edges_m, ut, ut_cols, buffer_m=20.0)
        for c in ut_cols:
            edges_m[f"trail_{c.lower()}"] = matched[c]

    # 3. Conflate CoA ASMP Street Network
    asmp_path = cfg.raw_dir / "coa" / "asmp_street_network.parquet"
    if asmp_path.exists():
        print("[network] Conflating CoA ASMP Street Network...")
        asmp = gpd.read_parquet(asmp_path).to_crs(cfg.metric_crs)
        asmp_cols = [c for c in ("STREET_LEVEL", "PRIORITY_NETWORK", "EXIST_LANES", "ASSUM_LANES_FUT", "IMPROVEMENT") if c in asmp.columns]
        matched = conflate_lines_by_buffer_and_bearing(edges_m, asmp, asmp_cols, buffer_m=20.0)
        for c in asmp_cols:
            edges_m[f"asmp_{c.lower()}"] = matched[c]

    # 4. Conflate TxDOT Roadway Inventory (speed, lanes, AADT, ownership/admin)
    ri_path = cfg.raw_dir / "txdot" / "roadway_inventory.parquet"
    if ri_path.exists():
        print("[network] Conflating TxDOT 2024 Roadway Inventory...")
        ri = gpd.read_parquet(ri_path).to_crs(cfg.metric_crs)
        ri_cols = [c for c in ("SPD_MAX", "NUM_LANES", "ADT_CUR", "TRK_AADT_PCT", "ADMIN", "RDWAY_MAINT_AGCY", "F_SYSTEM", "S_WID_O", "ROW_MIN", "HWY") if c in ri.columns]
        matched = conflate_lines_by_buffer_and_bearing(edges_m, ri, ri_cols, buffer_m=22.0)
        for c in ri_cols:
            edges_m[f"txdot_{c.lower()}"] = matched[c]

    # 5. Conflate TxDOT Observed Speeds 2024
    spd_path = cfg.raw_dir / "txdot" / "observed_speeds_2024.parquet"
    if spd_path.exists():
        print("[network] Conflating TxDOT 2024 Observed Speeds...")
        spd = gpd.read_parquet(spd_path).to_crs(cfg.metric_crs)
        spd_cols = [c for c in ("ALLSPEED", "AMALLSPEED", "PMALLSPEED", "ALLREFSPEED") if c in spd.columns]
        matched = conflate_lines_by_buffer_and_bearing(edges_m, spd, spd_cols, buffer_m=22.0)
        for c in spd_cols:
            edges_m[f"obs_{c.lower()}"] = matched[c]

    # 6. Flag Vision Zero High Injury Network overlaps
    for hin_key in ("hin_combined", "hin_bicycle", "hin_pedestrian", "hin_motor_vehicle"):
        hin_path = cfg.raw_dir / "coa" / f"{hin_key}.parquet"
        if hin_path.exists():
            hin = gpd.read_parquet(hin_path).to_crs(cfg.metric_crs)
            hin["_flag"] = True
            matched = conflate_lines_by_buffer_and_bearing(edges_m, hin, ["_flag"], buffer_m=20.0)
            edges_m[f"is_{hin_key}"] = matched["_flag"].fillna(False).astype(bool)

    # 7. Flag signalized / PHB intersection nodes from CoA signals + OSM crossings
    sig_points = []
    coa_sig_path = cfg.raw_dir / "coa" / "signals.parquet"
    if coa_sig_path.exists():
        sig = gpd.read_parquet(coa_sig_path).to_crs(cfg.metric_crs)
        if "SIGNAL_STATUS" in sig.columns:
            sig = sig[sig["SIGNAL_STATUS"].astype(str).str.contains("TURNED_ON|ACTIVE", case=False, na=True)]
        sig_points.append(sig[["geometry"]])
    osm_x_path = cfg.raw_dir / "osm" / "osm_crossings_signals_austin.parquet"
    if osm_x_path.exists():
        ox = gpd.read_parquet(osm_x_path).to_crs(cfg.metric_crs)
        # ``crossing:signals=no`` says there is no signal, so the tag has to be read, not just present
        has_ped_signal = ox["crossing_signals"].fillna("no").astype(str).str.lower().ne("no")
        ox_sig = ox[(ox["highway"] == "traffic_signals") | (ox["crossing"] == "traffic_signals") | has_ped_signal]
        sig_points.append(ox_sig[["geometry"]])
    if sig_points:
        print("[network] Tagging signalized/PHB intersection nodes...")
        all_sigs = gpd.GeoDataFrame(pd.concat(sig_points, ignore_index=True), crs=cfg.metric_crs)
        sig_buf = gpd.GeoDataFrame(geometry=all_sigs.geometry.buffer(25.0), crs=cfg.metric_crs)
        joined_nodes = gpd.sjoin(nodes_m[["node_id", "geometry"]], sig_buf, how="inner", predicate="intersects")
        sig_node_ids = set(joined_nodes["node_id"].to_numpy())
        nodes_m["is_signalized"] = nodes_m["node_id"].isin(sig_node_ids)
    else:
        nodes_m["is_signalized"] = False

    # 8. Resolve effective speed, lanes, AADT, and existing vs. planned bike facility tier
    osm_spd = edges_m["maxspeed"].map(parse_maxspeed_mph)
    ctn_spd = pd.to_numeric(edges_m.get("ctn_speed_limit"), errors="coerce")
    ctn_spd = ctn_spd.where((ctn_spd >= 10) & (ctn_spd <= 85))
    tx_spd = pd.to_numeric(edges_m.get("txdot_spd_max"), errors="coerce")
    tx_spd = tx_spd.where((tx_spd >= 10) & (tx_spd <= 85))
    default_spd = edges_m["highway"].map(DEFAULT_SPEED_BY_HIGHWAY).fillna(30.0)
    known_spd = ctn_spd.combine_first(tx_spd).combine_first(osm_spd)
    # Before assuming a limit from the street class, look in the City's own speed limit layer
    lim_path = cfg.raw_dir / "coa" / "ctn_speed_limits.parquet"
    edges_m["city_speed_limit"] = np.nan
    if lim_path.exists():
        print("[network] Filling missing speeds from CoA posted speed limits...")
        todo = known_spd.isna() & ~edges_m["highway"].isin({"cycleway", "footway", "path", "pedestrian", "track", "bridleway"})
        limits = gpd.read_parquet(lim_path).to_crs(cfg.metric_crs)
        edges_m.loc[todo, "city_speed_limit"] = city_posted_speed(edges_m[todo], limits)
    edges_m["effective_speed_mph"] = known_spd.combine_first(edges_m["city_speed_limit"]).combine_first(default_spd)

    osm_lanes = edges_m["lanes"].map(parse_lanes)
    ctn_lanes = pd.to_numeric(edges_m.get("ctn_thru_lane_count"), errors="coerce")
    ctn_lanes = ctn_lanes.where((ctn_lanes >= 1) & (ctn_lanes <= 12))
    tx_lanes = pd.to_numeric(edges_m.get("txdot_num_lanes"), errors="coerce")
    tx_lanes = tx_lanes.where((tx_lanes >= 1) & (tx_lanes <= 12))
    asmp_lanes = pd.to_numeric(edges_m.get("asmp_exist_lanes"), errors="coerce")
    default_lanes = edges_m["highway"].map(DEFAULT_LANES_BY_HIGHWAY).fillna(2.0)
    edges_m["effective_lanes"] = ctn_lanes.combine_first(tx_lanes).combine_first(asmp_lanes).combine_first(osm_lanes).combine_first(default_lanes)

    edges_m["aadt"] = pd.to_numeric(edges_m.get("txdot_adt_cur"), errors="coerce")

    # Existing facility tier (best of CoA CTN, CoA Bike Facilities, built Urban Trail, and OSM fallback)
    tier_rank = {"none": 0, "bike_lane": 1, "buffered_lane": 2, "neighborhood_bikeway": 3, "separated": 4}
    ctn_existing = edges_m.get("ctn_bicycle_facility", pd.Series(index=edges_m.index)).map(normalize_coa_facility_tier)
    coa_existing = edges_m.get("coa_bicycle_facility", pd.Series(index=edges_m.index)).map(normalize_coa_facility_tier)
    osm_existing = infer_osm_facility_tier(edges_m)
    trail_status = edges_m.get("trail_build_status", pd.Series("", index=edges_m.index)).fillna("").astype(str)
    trail_built = trail_status.str.upper().eq("EXISTING")

    existing_tier = [
        "separated" if tb else max((a, b, c), key=lambda t: tier_rank[t])
        for a, b, c, tb in zip(ctn_existing, coa_existing, osm_existing, trail_built)
    ]
    edges_m["facility_existing"] = existing_tier

    # Planned facility tier (upgrade with CoA recommended facility / AAA network / planned Urban Trail)
    ctn_rec = edges_m.get("ctn_rec_bicycle_facility", pd.Series(index=edges_m.index)).map(normalize_coa_facility_tier)
    coa_rec = edges_m.get("coa_rec_bicycle_facility", pd.Series(index=edges_m.index)).map(normalize_coa_facility_tier)
    aaa_values = {"COUNCILADOPTED", "PROPOSED", "COUNCILADOPTEDALTALIGNMENT"}
    aaa_ctn = edges_m.get("ctn_rec_bicycle_aaanetwork", pd.Series("", index=edges_m.index)).fillna("").astype(str).str.strip().str.upper().isin(aaa_values)
    aaa_bf = edges_m.get("coa_rec_bicycle_aaanetwork", pd.Series("", index=edges_m.index)).fillna("").astype(str).str.strip().str.upper().isin(aaa_values)
    is_aaa = aaa_ctn | aaa_bf
    trail_planned = trail_status.str.len() > 0

    planned_tier = []
    for ex, r1, r2, aaa, tp in zip(existing_tier, ctn_rec, coa_rec, is_aaa, trail_planned):
        best = max((ex, r1, r2), key=lambda t: tier_rank[t])
        if tp:
            best = "separated"
        # Austin's AAA network target is LTS 1-2; if flagged AAA without explicit protected type, treat as separated/AAA
        if aaa and tier_rank[best] < tier_rank["neighborhood_bikeway"]:
            best = "separated"
        planned_tier.append(best)
    edges_m["facility_planned"] = planned_tier
    edges_m["is_planned_aaa"] = is_aaa.astype(bool)

    # Score LTS for Graph A (existing) and Graph B (planned)
    edges_m["lts_existing"] = score_dataframe_lts(edges_m, facility_col="facility_existing")
    edges_m["lts_planned"] = score_dataframe_lts(edges_m, facility_col="facility_planned")
    edges_m["is_traversable_ideal"] = ~edges_m["highway"].isin({"motorway", "motorway_link"})
    edges_m["is_corner_gap"] = corner_gaps(edges_m)

    out_edges.parent.mkdir(parents=True, exist_ok=True)
    edges_m.to_parquet(out_edges, index=False)
    nodes_m.to_parquet(out_nodes, index=False)
    print(f"[saved] {out_edges.name} ({len(edges_m):,} edges) & {out_nodes.name} ({len(nodes_m):,} nodes)")
    return {"edges": out_edges, "nodes": out_nodes}
