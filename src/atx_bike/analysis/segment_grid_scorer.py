"""Plan-Blind Uniform Street-Segment (~3-4 Block / ~0.3 mi) Prioritization Engine.

Solves three core limitations of project-level & car-crash-heavy prioritization:
  1. Arbitrary city project lengths (e.g., 11-mile trail packages vs. 0.2-mile gaps).
  2. Plan-centric blind spots — high-stress streets omitted from the Bike Plan OR recommended
     in the 2023 Bike Plan yet missing from Austin's AAA Priority Network delivery tracker.
  3. Parallel-alternative & car-crash bias — computes each ~3-block segment's Built-Today
     closure detour (how much farther a trip along the street has to go on calm streets if this
     segment is closed, routed on the real network) to distinguish true irreplaceable
     chokepoints from big arterials that already have a connected calm way around,
     AND separates Bike/Ped-only crashes from all motor-vehicle crashes.
     The same test is run a second time with about a mile of the street closed around the
     segment (the longer-ride test): a segment that is easy to get around on its own can still
     sit on a street where a rider would have to zigzag block after block to avoid it.

Preserves ALL 6 normalized 0-100 pillar sub-scores so users can switch cleanly between:
  - Original Balanced (preserved exact formula)
  - No-Alternative Gaps (Bike-First)
  - Safety & Stroad Urgency
  - Live Custom Weights + Area Cycling Propensity weighting
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree
from shapely.ops import linemerge

from atx_bike.config import StudyConfig


_ABBREV_RULES = [
    (r"\bBoulevard\b", "Blvd"),
    (r"\bStreet\b", "St"),
    (r"\bAvenue\b", "Ave"),
    (r"\bDrive\b", "Dr"),
    (r"\bRoad\b", "Rd"),
    (r"\bLane\b", "Ln"),
    (r"\bParkway\b", "Pkwy"),
    (r"\bExpressway\b", "Expy"),
    (r"\bHighway\b", "Hwy"),
    (r"\bFrontage\b", "Frntg"),
    (r"\bCircle\b", "Cir"),
    (r"\bCourt\b", "Ct"),
    (r"\bTrail\b", "Trl"),
    (r"\bPlace\b", "Pl"),
    (r"\bTerrace\b", "Ter"),
    (r"\bNorth\b", "N"),
    (r"\bSouth\b", "S"),
    (r"\bEast\b", "E"),
    (r"\bWest\b", "W"),
    (r"\bMartin Luther King Junior\b", "MLK Jr"),
    (r"\bMartin Luther King Jr\.?\b", "MLK Jr"),
]

# TxDOT freeway frontage / service road name patterns to exclude
_FRONTAGE_RE = re.compile(
    r"(\bInterstate\s*35\b|\bIH\s*35\b|\bI-35\b"
    r"|\bMopac\b|\bLoop\s*1\b"
    r"|\bBen\s*White\b"
    r"|\bResearch\s*Blvd\b"
    r"|\bUS\s*(Hwy\s*)?(183|290)\b"
    r"|\bState\s*Hwy\s*(71|45|130)\b|\bHwy\s*71\b|\bBastrop\s*Hwy\b"
    r"|\bService\s*Rd\b|\bSvrd\b|\bFrntg\b|\bFrontage\b|\bRamp\b|\bTurnaround\b)",
    flags=re.IGNORECASE,
)


def _short_street(name: str) -> str:
    s = str(name).strip()
    if not s:
        return ""
    if s.isupper() and len(s) > 3:
        s = s.title()
        for a, b in [
            ("Mlk", "MLK"), ("Fm ", "FM "), ("Rm ", "RM "), ("Us ", "US "),
            ("Sh ", "SH "), ("Ih ", "I-"), ("1St", "1st"), ("2Nd", "2nd"),
            ("3Rd", "3rd"), ("4Th", "4th"), ("5Th", "5th"), ("6Th", "6th"),
            ("7Th", "7th"), ("8Th", "8th"), ("9Th", "9th"), ("0Th", "0th"),
        ]:
            s = s.replace(a, b)
    for pat, rep in _ABBREV_RULES:
        s = re.sub(pat, rep, s, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", s).strip()


def _canonical_corridor_key(name: str) -> str:
    """Normalize street name so 'North Lamar Boulevard' & 'N LAMAR BLVD' group together."""
    s = _short_street(name).lower()
    s = re.sub(r"\b(northbound|southbound|eastbound|westbound|nb|sb|eb|wb|svrd|frntg)\b", "", s)
    s = re.sub(r"[^a-z0-9 ]+", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _pct_rank_pos(series: pd.Series) -> pd.Series:
    s = pd.to_numeric(series, errors="coerce").fillna(0.0)
    pos = s > 0
    out = pd.Series(0.0, index=s.index)
    if pos.any():
        out.loc[pos] = s.loc[pos].rank(pct=True) * 100.0
    return out


def _build_node_cross_streets(all_edges: gpd.GeoDataFrame) -> dict[int, list[tuple[int, str]]]:
    """Map every graph node_id -> sorted list of (road_class_rank, short_street_name)."""
    cls_rank = {
        "primary": 1, "trunk": 1, "secondary": 2, "tertiary": 3,
        "unclassified": 4, "residential": 5, "living_street": 6,
    }
    node_streets: dict[int, dict[str, int]] = defaultdict(dict)
    names = (
        all_edges["name"]
        .fillna(all_edges["ctn_full_street_name"])
        .fillna(all_edges["coa_full_street_name"])
        .fillna("")
        .astype(str)
    )
    hwys = all_edges["highway"].fillna("").astype(str)
    us = all_edges["u"].to_numpy()
    vs = all_edges["v"].to_numpy()

    for u, v, nm, hw in zip(us, vs, names, hwys):
        if not nm or nm == "nan" or hw in {"service", "footway", "path", "cycleway", "track", "motorway", "motorway_link"}:
            continue
        sn = _short_street(nm)
        if not sn:
            continue
        rk = cls_rank.get(hw, 7)
        if rk < node_streets[int(u)].get(sn, 99):
            node_streets[int(u)][sn] = rk
        if rk < node_streets[int(v)].get(sn, 99):
            node_streets[int(v)][sn] = rk

    return {
        nid: sorted([(rk, nm) for nm, rk in d.items()], key=lambda x: (x[0], x[1]))
        for nid, d in node_streets.items()
    }


# --- Tunable scoring constants (kept in one place so they are easy to audit and change) ---
MIN_ISLAND_ACTIVITY = 100.0     # residents + jobs; smaller low-stress fragments are not counted as islands
SIGNAL_HOP_MAX_M = 65.0         # short high-stress hop allowed at a signalized node
SIGNAL_HOP_PENALTY_M = 55.0
DETOUR_GRACE_M = 0.25 * 1609.344   # 402 m: detours up to here score 0
DETOUR_SPAN_M = 1650.0             # score reaches 100 at grace + span (~2,052 m of extra distance)
DETOUR_CAP_M = DETOUR_GRACE_M + DETOUR_SPAN_M
DETOUR_RUNUP_M = 400.0             # the trip starts and ends this far along the street beyond the segment
RIDE_EXTEND_M = 500.0               # longer-ride test: close about this much more of the street on each side
STRAIGHT_ON_MAX_TURN_DEG = 40.0    # a bigger turn than this is a different street, not the same one carrying on
DETOUR_ACCESS_M = 150.0            # how far a rider may go on any street to get between this street and calm streets
_NOT_A_STREET = {"service", "footway", "path", "cycleway", "track", "steps", "pedestrian", "bridleway", "corridor"}
# True cuts each street into equal pieces instead of 500 m pieces plus a short leftover. It trims the
# small remaining tendency of longer segments to score higher, but renumbers every segment.
EQUAL_LENGTH_BINS = False
_BIG = 1.0e12

# Default "No-alt gaps (bike-first)" lens. Bike/ped crash counts on ~0.3 mi segments are too sparse to
# rank on (most segments have zero, and one crash moves a segment from the bottom to the upper half),
# so safety carries a small weight and demand carries the difference. The bypass weight is split between
# the segment on its own (a single missing link) and the longer ride along the street through it.
BIKE_FIRST_WEIGHTS = {
    "no_alternative": 0.20,
    "no_alternative_ride": 0.15,
    "connectivity": 0.20,
    "demand": 0.35,
    "safety_bikeped": 0.05,
    "equity": 0.05,
}


def _build_low_stress_islands(
    all_edges: gpd.GeoDataFrame,
    nodes_gdf: gpd.GeoDataFrame,
    cfg: StudyConfig,
):
    """Label Built-Today low-stress islands (connected LTS <= 2 components) and their residents + jobs.

    Uses the whole study-area network rather than only Austin Full Purpose edges, so that a calm street
    passing through an enclave (Sunset Valley, Rollingwood, West Lake Hills) is not cut into separate islands.
    """
    ls = all_edges[all_edges["lts_built_today"] <= 2]
    u_raw = ls["u"].to_numpy(dtype=np.int64)
    v_raw = ls["v"].to_numpy(dtype=np.int64)
    ls_nodes = np.unique(np.concatenate([u_raw, v_raw]))
    u_idx = np.searchsorted(ls_nodes, u_raw)
    v_idx = np.searchsorted(ls_nodes, v_raw)
    n_ls = len(ls_nodes)
    adj_isl = csr_matrix((np.ones(len(u_idx), dtype=np.int8), (u_idx, v_idx)), shape=(n_ls, n_ls))
    adj_isl = adj_isl + adj_isl.T
    _, labels = connected_components(adj_isl, directed=False)
    node_to_island = {int(nid): int(lbl) for nid, lbl in zip(ls_nodes, labels)}

    # KDTree for island activity & segment-to-island proximity
    nd = nodes_gdf.set_index("node_id")
    valid_mask = np.isin(ls_nodes, nd.index.to_numpy())
    ls_valid_ids = ls_nodes[valid_mask]
    ls_valid_dense = np.where(valid_mask)[0].astype(np.int32)
    ls_nd = nd.loc[ls_valid_ids]
    ls_xy = np.column_stack([ls_nd.geometry.x.to_numpy(), ls_nd.geometry.y.to_numpy()])
    ls_isl = labels[ls_valid_dense].astype(np.int64)
    ls_tree = cKDTree(ls_xy)

    # Attribute Census block pop + LODES jobs to nearest low-stress node (within 250 m)
    island_activity: dict[int, float] = defaultdict(float)
    blocks = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    b_pos = blocks[blocks["POP20"] > 0]
    bc = b_pos.geometry.centroid
    b_xy = np.column_stack([bc.x.to_numpy(), bc.y.to_numpy()])
    dist_b, idx_b = ls_tree.query(b_xy, distance_upper_bound=250.0)
    ok_b = np.isfinite(dist_b)
    for isl, pop in zip(ls_isl[idx_b[ok_b]], b_pos["POP20"].to_numpy()[ok_b]):
        island_activity[int(isl)] += float(pop)

    lodes_year = int(cfg.datasets["census"]["lodes_year"])
    wac = pd.read_parquet(cfg.raw_dir / "census" / f"lodes_wac_{lodes_year}_austin.parquet")
    blk_jobs = blocks[["GEOID20", "geometry"]].merge(
        wac[["geoid20", "workplace_jobs"]], left_on="GEOID20", right_on="geoid20", how="inner"
    )
    if len(blk_jobs) > 0:
        jc = blk_jobs.geometry.centroid
        j_xy = np.column_stack([jc.x.to_numpy(), jc.y.to_numpy()])
        dist_j, idx_j = ls_tree.query(j_xy, distance_upper_bound=250.0)
        ok_j = np.isfinite(dist_j)
        for isl, jobs in zip(ls_isl[idx_j[ok_j]], blk_jobs["workplace_jobs"].to_numpy()[ok_j]):
            island_activity[int(isl)] += float(jobs)

    return node_to_island, dict(island_activity), ls_tree, ls_isl


def _bridged_islands(touched: set[int], island_activity: dict[int, float]) -> tuple[int, float]:
    """Count the populated islands a segment joins and the residents + jobs it would newly connect.

    Only islands holding at least ``MIN_ISLAND_ACTIVITY`` residents + jobs count. A stub of calm street or a
    stretch of path with nobody living or working on it is not an island worth bridging, and counting those
    made the old tally grow with the number of driveways and side paths a segment happened to touch.
    """
    acts = sorted(
        (island_activity.get(i, 0.0) for i in touched if island_activity.get(i, 0.0) >= MIN_ISLAND_ACTIVITY),
        reverse=True,
    )
    if len(acts) < 2:
        return 0, 0.0
    return len(acts) - 1, float(sum(acts[1:]))


def _segment_end_nodes(seg_edges: pd.DataFrame, rest_of_street: pd.DataFrame, node_t: list[tuple]) -> tuple[tuple, tuple]:
    """The two ends of a segment: where the street carries on into a neighbouring segment, or where it stops.

    ``node_t`` holds the segment's nodes sorted along the street's main axis. On a straight street its first
    and last entries are the ends. On a street that curves back on itself (a circle, a crescent) the nodes
    furthest along the axis can sit in the middle of the segment, which would start the detour trip inside
    the closed stretch. So the ends are picked among the nodes that touch the rest of the street or that have
    only one of the segment's edges, taking the pair furthest apart.
    """
    first, last = node_t[0], node_t[-1]
    seg_u = seg_edges["u"].to_numpy(dtype=np.int64)
    seg_v = seg_edges["v"].to_numpy(dtype=np.int64)
    nodes, counts = np.unique(np.concatenate([seg_u, seg_v]), return_counts=True)
    single = set(nodes[counts == 1].tolist())
    joins = set(rest_of_street["u"].astype(np.int64).tolist()) | set(rest_of_street["v"].astype(np.int64).tolist())
    cand = [x for x in node_t if x[1] in single or x[1] in joins]
    if len(cand) < 2:
        # One end closes on itself (a small loop): fall back on the junctions with cross streets
        cand = [x for x in node_t if x[1] in single or x[1] in joins or x[2]]
    if len(cand) < 2:
        return first, last
    xy = np.array([[x[3], x[4]] for x in cand], dtype=np.float64)
    gap = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1])
    i, j = np.unravel_index(int(np.argmax(gap)), gap.shape)
    # Keep the axis ends when the candidates are bunched at one end (two carriageways that merge where the street stops)
    if gap[i, j] < 0.5 * math.hypot(last[3] - first[3], last[4] - first[4]):
        return first, last
    return (cand[i], cand[j]) if cand[i][0] <= cand[j][0] else (cand[j], cand[i])


def _longer_ride_stretches(
    seg_edge_ids: list[np.ndarray],
    seg_corridor: list[int],
    seg_end_nodes: list[tuple[int, int]],
    seg_direct_m: list[float],
    node_xy: dict[int, tuple[float, float]],
) -> tuple[list[np.ndarray], list[tuple[int, int]], list[float]]:
    """For each segment, the longer stretch of the same street used by the longer-ride test.

    The stretch is the segment plus its neighbours on the street, added on each side until about
    ``RIDE_EXTEND_M`` more is covered or the high-stress part of the street runs out. Segments of one
    street are stored in order along it, so neighbours are the adjacent entries with the same street id.
    """
    n_seg = len(seg_edge_ids)
    edge_ids: list[np.ndarray] = []
    end_nodes: list[tuple[int, int]] = []
    direct: list[float] = []
    for s in range(n_seg):
        lo = hi = s
        added = 0.0
        while lo > 0 and seg_corridor[lo - 1] == seg_corridor[s] and added < RIDE_EXTEND_M:
            lo -= 1
            added += seg_direct_m[lo]
        added = 0.0
        while hi < n_seg - 1 and seg_corridor[hi + 1] == seg_corridor[s] and added < RIDE_EXTEND_M:
            hi += 1
            added += seg_direct_m[hi]
        ends = seg_end_nodes[s]
        if hi > lo:
            # Outer ends of the stretch: the pair of segment ends, one from each outer segment, furthest apart
            best = -1.0
            for a in seg_end_nodes[lo]:
                for b in seg_end_nodes[hi]:
                    if a < 0 or b < 0 or a == b or a not in node_xy or b not in node_xy:
                        continue
                    gap = math.hypot(node_xy[a][0] - node_xy[b][0], node_xy[a][1] - node_xy[b][1])
                    if gap > best:
                        best, ends = gap, (a, b)
            if best < 0:
                lo = hi = s
        edge_ids.append(np.concatenate([seg_edge_ids[i] for i in range(lo, hi + 1)]))
        end_nodes.append(ends)
        direct.append(float(sum(seg_direct_m[lo:hi + 1])))
    return edge_ids, end_nodes, direct


def _compute_closure_detours(
    all_edges: gpd.GeoDataFrame,
    nodes_gdf: gpd.GeoDataFrame,
    seg_edge_ids: list[np.ndarray],
    seg_corridor: list[int],
    corridor_edge_ids: dict[int, np.ndarray],
    seg_end_nodes: list[tuple[int, int]],
    seg_direct_m: list[float],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Closure detour: if this segment were closed, how much farther is the best calm way around it?

    The trip runs along the street, from up to ``DETOUR_RUNUP_M`` before the segment to the same distance
    past it. "Along the street" follows the road straight on through each intersection, so it carries on
    where the name changes (South Lamar into North Lamar, W MLK into E MLK). The route may use
      * every Built-Today low-stress edge (LTS <= 2),
      * short high-stress hops at signalized nodes (as before),
      * the run-up and run-out stretches themselves and the rest of the same named street, so a rider can
        leave the street at an earlier cross-street and rejoin at a later one, and
      * any street within ``DETOUR_ACCESS_M`` (network distance) of the run-up, and likewise of the
        run-out, so a short hop on a busy side street to reach the calm network is allowed.
    The segment's own edges are removed. The two access areas are kept from touching (each is at most
    45% of the any-street distance around the segment), so a route cannot go around on busy streets alone.
    The detour is the route's length minus the length of the same trip straight down the street.

    Every metre is on a real edge: nothing is snapped across blocks, fences or creeks, and the access
    hops cannot run along the closed segment itself. Neighbouring segments on one street therefore get
    consistent answers, and the answer does not depend on how long the segment is.

    Returns ``(alt_route_m, alt_extra_m, is_cutoff)``; a detour longer than ``DETOUR_CAP_M`` extra metres
    (the point at which the score reaches 100) is reported as cut off.
    """
    n_seg = len(seg_edge_ids)
    direct = np.asarray(seg_direct_m, dtype=np.float64)
    alt_extra = np.full(n_seg, DETOUR_CAP_M, dtype=np.float64)
    is_cutoff = np.ones(n_seg, dtype=bool)

    e = all_edges[~all_edges["highway"].isin({"motorway", "motorway_link"})]
    eid = e["edge_id"].to_numpy(dtype=np.int64)
    u = e["u"].to_numpy(dtype=np.int64)
    v = e["v"].to_numpy(dtype=np.int64)
    length = e["length_m"].to_numpy(dtype=np.float64).clip(min=1.0)
    is_ls = (e["lts_built_today"] <= 2).to_numpy()
    # Edges a trip "along the street" may continue on: streets, not driveways, paths or trails
    is_street = (~e["highway"].isin(_NOT_A_STREET)).to_numpy()

    sig_ids = nodes_gdf.loc[nodes_gdf["is_signalized"].fillna(False), "node_id"].to_numpy(dtype=np.int64)
    touches_sig = np.isin(u, sig_ids) | np.isin(v, sig_ids)
    is_hop = (~is_ls) & touches_sig & (length <= SIGNAL_HOP_MAX_M)

    n_eid = int(all_edges["edge_id"].max()) + 1
    corr_of_edge = np.full(n_eid, -1, dtype=np.int64)
    for c, ids in corridor_edge_ids.items():
        corr_of_edge[ids] = c
    e_corr = corr_of_edge[eid]
    is_corr = e_corr >= 0

    # Compass direction of each edge as it leaves its u end and as it leaves its v end
    geoms = e.geometry.to_numpy()
    n_pts = shapely.get_num_points(geoms)
    has_line = n_pts >= 2
    safe = np.where(has_line, geoms, shapely.LineString([(0.0, 0.0), (1.0, 0.0)]))
    last = np.maximum(shapely.get_num_points(safe) - 1, 1)
    p0 = shapely.get_coordinates(shapely.get_point(safe, 0))
    p1 = shapely.get_coordinates(shapely.get_point(safe, 1))
    q0 = shapely.get_coordinates(shapely.get_point(safe, last))
    q1 = shapely.get_coordinates(shapely.get_point(safe, last - 1))
    nd_xy = nodes_gdf.set_index("node_id").geometry
    ux = nd_xy.x.reindex(u).to_numpy()
    uy = nd_xy.y.reindex(u).to_numpy()
    starts_at_u = np.hypot(p0[:, 0] - ux, p0[:, 1] - uy) <= np.hypot(q0[:, 0] - ux, q0[:, 1] - uy)
    head_first = np.degrees(np.arctan2(p1[:, 1] - p0[:, 1], p1[:, 0] - p0[:, 0]))
    head_last = np.degrees(np.arctan2(q1[:, 1] - q0[:, 1], q1[:, 0] - q0[:, 0]))
    head_u = np.where(starts_at_u, head_first, head_last)
    head_v = np.where(starts_at_u, head_last, head_first)
    is_street = is_street & has_line & np.isfinite(ux)

    node_ids = np.unique(np.concatenate([u, v]))
    n = len(node_ids)
    ui = np.searchsorted(node_ids, u)
    vi = np.searchsorted(node_ids, v)
    not_loop = ui != vi
    ui, vi, length = ui[not_loop], vi[not_loop], length[not_loop]
    is_ls, is_hop, is_corr, is_street = is_ls[not_loop], is_hop[not_loop], is_corr[not_loop], is_street[not_loop]
    e_corr = e_corr[not_loop]
    # Row of each edge in the arrays above, so a stretch can be given as a list of edge ids
    row_of_edge = np.full(n_eid, -1, dtype=np.int64)
    row_of_edge[eid[not_loop]] = np.arange(int(not_loop.sum()))
    in_s = np.zeros(int(not_loop.sum()), dtype=bool)  # marks the edges of the stretch being tested
    head_u, head_v = head_u[not_loop], head_v[not_loop]

    a = np.minimum(ui, vi).astype(np.int64)
    b = np.maximum(ui, vi).astype(np.int64)
    uniq_key, pair = np.unique(a * n + b, return_inverse=True)
    n_pair = len(uniq_key)

    # Cheapest way to use each node pair, by kind of edge
    ls_w = np.full(n_pair, np.inf)
    np.minimum.at(ls_w, pair[is_ls], length[is_ls])
    hop_w = np.full(n_pair, np.inf)
    np.minimum.at(hop_w, pair[is_hop], length[is_hop] + SIGNAL_HOP_PENALTY_M)
    corr_w = np.full(n_pair, np.inf)
    np.minimum.at(corr_w, pair[is_corr], length[is_corr])
    street_w = np.full(n_pair, np.inf)
    np.minimum.at(street_w, pair[is_street], length[is_street])
    base_w = np.minimum(ls_w, hop_w)
    base_w[~np.isfinite(base_w)] = _BIG
    any_w = np.minimum(ls_w, street_w)
    any_w[~np.isfinite(any_w)] = _BIG

    pairs_of_corr = pd.Series(pair[is_corr]).groupby(e_corr[is_corr]).unique().to_dict()

    # Street edges touching each node, for walking straight on along the street
    st_idx = np.flatnonzero(is_street)
    inc_node = np.concatenate([ui[st_idx], vi[st_idx]])
    inc_edge = np.concatenate([st_idx, st_idx])
    order = np.argsort(inc_node, kind="stable")
    inc_node, inc_edge = inc_node[order], inc_edge[order]
    inc_ptr = np.searchsorted(inc_node, np.arange(n + 1))

    def _leaving(k: int, node: int) -> float:
        return float(head_u[k] if ui[k] == node else head_v[k])

    def _run_along_street(node: int, s: int) -> tuple[int, float, list[int], list[int]]:
        """Walk away from segment ``s`` starting at its end ``node``, going straight on at each junction."""
        here = inc_edge[inc_ptr[node]:inc_ptr[node + 1]]
        own = [int(k) for k in here if in_s[k]]
        if not own:
            return node, 0.0, [], [node]
        k0 = max(own, key=lambda k: length[k])
        heading = (_leaving(k0, node) + 180.0) % 360.0
        total, used, cur, passed = 0.0, [], node, [node]
        while total < DETOUR_RUNUP_M:
            best_k, best_turn = -1, STRAIGHT_ON_MAX_TURN_DEG
            for k in inc_edge[inc_ptr[cur]:inc_ptr[cur + 1]]:
                k = int(k)
                if in_s[k] or k in used:
                    continue
                turn = abs((_leaving(k, cur) - heading + 180.0) % 360.0 - 180.0)
                if turn <= best_turn:
                    best_k, best_turn = k, turn
            if best_k < 0:
                break
            used.append(best_k)
            total += float(length[best_k])
            nxt = int(vi[best_k] if ui[best_k] == cur else ui[best_k])
            heading = (_leaving(best_k, nxt) + 180.0) % 360.0
            cur = nxt
            passed.append(cur)
        return cur, total, used, passed

    # One symmetric CSR whose stored values are rewritten per segment
    pa = (uniq_key // n).astype(np.int64)
    pb = (uniq_key % n).astype(np.int64)
    tag = np.arange(1, n_pair + 1, dtype=np.float64)
    mat = csr_matrix((np.concatenate([tag, tag]), (np.concatenate([pa, pb]), np.concatenate([pb, pa]))), shape=(n, n))
    pos_pair = mat.data.astype(np.int64) - 1

    for s in range(n_seg):
        a_id, b_id = seg_end_nodes[s]
        if a_id < 0 or b_id < 0:
            continue
        if a_id == b_id:
            alt_extra[s], is_cutoff[s] = 0.0, False
            continue
        ia = int(np.searchsorted(node_ids, a_id))
        ib = int(np.searchsorted(node_ids, b_id))
        if ia >= n or ib >= n or node_ids[ia] != a_id or node_ids[ib] != b_id:
            continue

        rows = row_of_edge[seg_edge_ids[s]]
        rows = rows[rows >= 0]
        ps = np.unique(pair[rows]) if len(rows) else None
        seg_w = None if ps is None else np.where(np.isfinite(ls_w[ps]), ls_w[ps], _BIG)
        in_s[rows] = True

        # Where the trip starts and ends: up to DETOUR_RUNUP_M straight on along the street beyond each end
        run_a = run_b = 0.0
        used_a: list[int] = []
        used_b: list[int] = []
        src_a, src_b = [ia], [ib]
        if DETOUR_RUNUP_M > 0:
            ia, run_a, used_a, src_a = _run_along_street(ia, s)
            ib, run_b, used_b, src_b = _run_along_street(ib, s)

        w = base_w.copy()
        pc = pairs_of_corr.get(seg_corridor[s])
        if pc is not None:
            w[pc] = np.minimum(w[pc], corr_w[pc])
        if used_a or used_b:
            pr = pair[np.asarray(used_a + used_b, dtype=np.int64)]
            w[pr] = np.minimum(w[pr], street_w[pr])

        # Access areas: any street within DETOUR_ACCESS_M of the run-up, and of the run-out
        if DETOUR_ACCESS_M > 0:
            wa = any_w.copy()
            if ps is not None:
                wa[ps] = seg_w
            mat.data[:] = wa[pos_pair]
            from_a = dijkstra(mat, directed=True, indices=src_a, limit=2.3 * DETOUR_ACCESS_M, min_only=True)
            around = float(np.min(from_a[src_b]))  # any-street distance around the closed segment
            reach = min(DETOUR_ACCESS_M, 0.45 * around) if np.isfinite(around) else DETOUR_ACCESS_M
            from_b = dijkstra(mat, directed=True, indices=src_b, limit=reach, min_only=True)
            near_a = from_a <= reach
            near_b = from_b <= reach
            in_area = (near_a[pa] & near_a[pb]) | (near_b[pa] & near_b[pb])
            w[in_area] = np.minimum(w[in_area], any_w[in_area])

        if ps is not None:
            w[ps] = seg_w  # the segment itself is closed; only a truly separate calm edge on the same nodes stays
        mat.data[:] = w[pos_pair]

        straight = float(run_a + direct[s] + run_b)
        limit = straight + DETOUR_CAP_M
        d = float(dijkstra(mat, directed=True, indices=ia, limit=limit)[ib])
        in_s[rows] = False
        if np.isfinite(d) and d <= limit:
            alt_extra[s] = max(0.0, d - straight)
            is_cutoff[s] = False

    alt_route = direct + alt_extra
    return alt_route, alt_extra, is_cutoff


def run_segment_grid_scoring(
    cfg: StudyConfig,
    *,
    target_bin_m: float = 500.0,
    min_tail_m: float = 140.0,
    comp_break_m: float = 400.0,
) -> dict[str, Path]:
    """Build and score uniform ~3-4 block high-stress city street segments across ALL of Austin."""
    out_dir = cfg.outputs_dir / "segment_grid"
    out_dir.mkdir(parents=True, exist_ok=True)
    pub_dir = cfg.outputs_dir / "public_map"
    pub_dir.mkdir(parents=True, exist_ok=True)

    print("\n[SegmentGrid] Loading master Austin network & Built-Today status...")
    all_edges = gpd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet").to_crs(cfg.metric_crs)
    nodes_gdf = gpd.read_parquet(cfg.processed_dir / "austin_network_nodes.parquet").to_crs(cfg.metric_crs)

    print("  [1/6] Indexing cross-streets & Built-Today low-stress Graph A (islands + detour graph)...")
    node_cross = _build_node_cross_streets(all_edges)
    node_to_island, island_activity, ls_tree, ls_isl = _build_low_stress_islands(all_edges, nodes_gdf, cfg)
    node_xy_map = {
        int(nid): (float(x), float(y))
        for nid, x, y in zip(nodes_gdf["node_id"], nodes_gdf.geometry.x, nodes_gdf.geometry.y)
    }

    # Filter to ALL Austin Full Purpose HIGH-STRESS TODAY city streets (EXCLUDING freeways & highway frontage roads!)
    exclude_hwy = {
        "motorway", "motorway_link", "trunk", "trunk_link",
        "service", "footway", "path", "cycleway", "track", "steps", "pedestrian",
    }
    hs = all_edges[
        (all_edges["in_austin_fp"])
        & (all_edges["lts_built_today"] >= 3)
        & (~all_edges["highway"].isin(exclude_hwy))
    ].copy()

    hs["raw_name"] = (
        hs["name"]
        .fillna(hs["ctn_full_street_name"])
        .fillna(hs["coa_full_street_name"])
        .fillna(hs["ref"])
        .fillna("")
        .astype(str)
    )
    hs["short_name"] = hs["raw_name"].map(_short_street)
    hs["corridor_key"] = hs["raw_name"].map(_canonical_corridor_key)
    hs = hs[hs["corridor_key"].str.len() >= 2].copy()

    # Remove ALL TxDOT freeway frontage / service roads cleanly!
    is_frontage = hs["short_name"].map(lambda s: bool(_FRONTAGE_RE.search(s)))
    n_dropped_frontage = int(is_frontage.sum())
    hs = hs[~is_frontage].copy().reset_index(drop=True)
    print(f"  [2/6] Excluded {n_dropped_frontage:,} highway frontage/service road edges -> slicing {len(hs):,} city street edges into ~{target_bin_m:.0f}m segments...")

    cent = hs.geometry.centroid
    hs["mx"] = cent.x.to_numpy()
    hs["my"] = cent.y.to_numpy()

    barriers = gpd.read_parquet(cfg.outputs_dir / "missing_links" / "barrier_crossing_hotspots.parquet").to_crs(cfg.metric_crs)
    bar_xy = np.column_stack([barriers.geometry.centroid.x.to_numpy(), barriers.geometry.centroid.y.to_numpy()])
    bar_pairs = barriers["n_severed_pairs"].to_numpy(dtype=np.float64)
    bar_tree = cKDTree(bar_xy)

    bg_prop = gpd.read_parquet(cfg.outputs_dir / "propensity_variant" / "neighborhood_cycling_propensity.parquet").to_crs(cfg.metric_crs)

    segment_records = []
    seg_geoms = []
    seg_edge_ids: list[np.ndarray] = []
    seg_corridor: list[int] = []
    seg_end_nodes: list[tuple[int, int]] = []
    seg_direct_m: list[float] = []
    corridor_edge_ids: dict[int, np.ndarray] = {}
    seg_counter = 0

    for ckey, grp in hs.groupby("corridor_key", sort=False):
        if grp["corridor_miles"].sum() < 0.04:
            continue
        display_name = grp["short_name"].mode().iloc[0]
        pts = grp[["mx", "my"]].to_numpy()
        n_g = len(grp)

        if n_g == 1:
            comp_labels = np.array([0])
        else:
            tree = cKDTree(pts)
            pairs = tree.query_pairs(r=comp_break_m, output_type="ndarray")
            if len(pairs) == 0:
                comp_labels = np.arange(n_g)
            else:
                adj = csr_matrix(
                    (np.ones(len(pairs), dtype=np.int8), (pairs[:, 0], pairs[:, 1])),
                    shape=(n_g, n_g),
                )
                adj = adj + adj.T
                _, comp_labels = connected_components(adj, directed=False)

        for comp_id in np.unique(comp_labels):
            sub = grp.iloc[np.where(comp_labels == comp_id)[0]].copy()
            if sub["corridor_miles"].sum() < 0.04:
                continue
            corridor_uid = len(corridor_edge_ids)
            corridor_edge_ids[corridor_uid] = sub["edge_id"].to_numpy(dtype=np.int64)

            sub_pts = sub[["mx", "my"]].to_numpy()
            if len(sub) == 1:
                proj_t = np.array([0.0])
                axis_vec = np.array([1.0, 0.0])
            else:
                centered = sub_pts - sub_pts.mean(axis=0)
                _, _, vt = np.linalg.svd(centered, full_matrices=False)
                axis_vec = vt[0]
                if abs(axis_vec[1]) >= abs(axis_vec[0]):
                    if axis_vec[1] < 0:
                        axis_vec = -axis_vec
                else:
                    if axis_vec[0] < 0:
                        axis_vec = -axis_vec
                proj_t = centered @ axis_vec

            t_min = float(proj_t.min())
            t_rel = proj_t - t_min
            span_m = float(t_rel.max())

            if EQUAL_LENGTH_BINS:
                # Cut the street into equal pieces as close to target_bin_m as possible, so no short
                # leftover piece is scored against full-length neighbours
                n_bins = max(1, int(round((span_m + 1.0) / target_bin_m)))
                bin_w = (span_m + 1.0) / n_bins
            else:
                n_bins = max(1, int(math.ceil((span_m + 1.0) / target_bin_m)))
                bin_w = target_bin_m
            bins = np.floor(t_rel / bin_w).astype(int)
            bins = np.clip(bins, 0, n_bins - 1)
            if n_bins >= 2 and not EQUAL_LENGTH_BINS:
                last_mask = bins == (n_bins - 1)
                if last_mask.any():
                    tail_span = float(t_rel[last_mask].max() - t_rel[last_mask].min())
                    if tail_span < min_tail_m and sub.iloc[np.where(last_mask)[0]]["corridor_miles"].sum() < 0.12:
                        bins[last_mask] = n_bins - 2

            sub["bin_id"] = bins
            sub["t_rel"] = t_rel

            for b_id, bgrp in sub.groupby("bin_id", sort=True):
                c_miles = float(bgrp["corridor_miles"].sum())
                if c_miles < 0.04:
                    continue

                seg_counter += 1
                b_nodes = np.unique(np.concatenate([bgrp["u"].to_numpy(dtype=np.int64), bgrp["v"].to_numpy(dtype=np.int64)]))
                node_t = []
                for nid in b_nodes:
                    xy = node_xy_map.get(int(nid))
                    if xy is None:
                        continue
                    t_val = float((np.array(xy) - sub_pts.mean(axis=0)) @ axis_vec)
                    cands = [nm for _, nm in node_cross.get(int(nid), []) if _canonical_corridor_key(nm) != ckey]
                    best_x = cands[0] if cands else ""
                    node_t.append((t_val, int(nid), best_x, xy[0], xy[1]))
                node_t.sort(key=lambda x: x[0])

                start_cross = next((x[2] for x in node_t if x[2]), "")
                end_cross = next((x[2] for x in reversed(node_t) if x[2] and x[2] != start_cross), "")

                if start_cross and end_cross:
                    seg_label = f"{display_name} ({start_cross} to {end_cross})"
                elif start_cross:
                    seg_label = f"{display_name} (near {start_cross})"
                else:
                    seg_label = f"{display_name} (Segment {int(b_id)+1})"

                # End nodes and along-street length for the closure-detour test
                if len(node_t) >= 2:
                    end_a, end_b = _segment_end_nodes(bgrp, sub[sub["bin_id"] != b_id], node_t)
                    direct_span = max(math.hypot(end_b[3] - end_a[3], end_b[4] - end_a[4]), c_miles * 1609.344)
                    seg_end_nodes.append((end_a[1], end_b[1]))
                else:
                    direct_span = c_miles * 1609.344
                    seg_end_nodes.append((-1, -1))
                seg_edge_ids.append(bgrp["edge_id"].to_numpy(dtype=np.int64))
                seg_corridor.append(corridor_uid)
                seg_direct_m.append(direct_span)

                # 5 Mutually Exclusive Plan/Delivery Categories
                w_len = bgrp["length_m"].to_numpy(dtype=np.float64)
                w_tot = max(1.0, float(w_len.sum()))
                ph_s = bgrp["moped_phase"].fillna("").astype(str)
                frac_const = float(w_len[ph_s == "Construction"].sum()) / w_tot
                frac_active = float(w_len[ph_s == "Active"].sum()) / w_tot
                frac_pot = float(w_len[(ph_s == "Potential") | (bgrp["is_planned_aaa"].fillna(False))].sum()) / w_tot
                frac_plan_ls = float(w_len[bgrp["lts_planned"] <= 2].sum()) / w_tot

                if frac_const >= 0.35:
                    plan_status = "Under Construction"
                elif frac_active >= 0.35:
                    plan_status = "Active / In Design"
                elif frac_pot >= 0.35:
                    plan_status = "Unfunded AAA Priority"
                elif frac_plan_ls >= 0.35:
                    plan_status = "In Bike Plan (Not on AAA List)"
                else:
                    plan_status = "Not in Bike Plan"

                pnames = bgrp["moped_project_name"].dropna().astype(str)
                pnames = pnames[pnames.str.len() > 0]
                proj_nm = pnames.mode().iloc[0] if len(pnames) else ""
                rec_f = bgrp["ctn_rec_bicycle_facility"].dropna().astype(str)
                rec_f = rec_f[rec_f.str.len() > 0]
                rec_fac = rec_f.mode().iloc[0] if len(rec_f) else ""
                fac_today = bgrp["prior_facility_clean"].mode().iloc[0] if len(bgrp["prior_facility_clean"].dropna()) else "No Bike Facility"
                agency_s = bgrp["ctn_maintenance_agency"].fillna("City of Austin").astype(str)
                is_txdot = bool(agency_s.str.contains("TXDOT", case=False).any())
                dist_s = bgrp["council_district"].dropna()
                dist_num = int(dist_s.mode().iloc[0]) if len(dist_s) else 0

                # Built-Today Island Bridging
                touched_islands = set()
                for nid in b_nodes:
                    if int(nid) in node_to_island:
                        touched_islands.add(node_to_island[int(nid)])
                seg_pts = np.array([node_xy_map[int(nid)] for nid in b_nodes if int(nid) in node_xy_map])
                if len(seg_pts) > 0:
                    for idxs in ls_tree.query_ball_point(seg_pts, r=35.0):
                        for idx in idxs:
                            touched_islands.add(int(ls_isl[idx]))

                islands_bridged, unlocked_act = _bridged_islands(touched_islands, island_activity)

                geom_u = bgrp.geometry.union_all()
                if isinstance(geom_u, shapely.MultiLineString):
                    geom_u = linemerge(geom_u)
                gc = geom_u.centroid
                b_hits = bar_tree.query_ball_point([gc.x, gc.y], r=250.0)
                bar_relieved = float(bar_pairs[b_hits].sum()) if b_hits else 0.0

                # Demand, Safety (Bike/Ped-Only vs. All-Crash), Speed & Equity
                blk_commute = float(bgrp["today_blocked_commute_3mi"].quantile(0.85))
                all_commute = float(bgrp["latent_commute_3mi"].quantile(0.85))
                everyday_3mi = float(bgrp["latent_everyday_3mi"].quantile(0.85))
                latent_sc = float(bgrp["latent_demand_score"].quantile(0.85))

                vz_ksi = float(bgrp["vz_total_ksi"].sum())
                ped_bike_ksi = float(bgrp["vz_bike_micro_ksi"].sum() + bgrp["vz_ped_ksi"].sum())
                ksi_per_mi = vz_ksi / max(0.15, c_miles)
                pb_ksi_per_mi = ped_bike_ksi / max(0.15, c_miles)
                any_hin = bool(bgrp["is_hin_combined"].fillna(False).any())
                any_hin_bp = bool((bgrp["is_hin_bicycle"].fillna(False) | bgrp["is_hin_pedestrian"].fillna(False)).any())
                max_mph = float(bgrp["effective_speed_mph"].max()) if bgrp["effective_speed_mph"].notna().any() else 35.0
                obs_mph = float(bgrp["obs_allspeed"].max()) if bgrp["obs_allspeed"].notna().any() else np.nan
                zveh = float(bgrp["zero_veh_share"].mean()) if bgrp["zero_veh_share"].notna().any() else 0.0
                med_inc = float(bgrp["median_hh_income"].median()) if bgrp["median_hh_income"].notna().any() else np.nan
                lts_med = int(round(float(bgrp["lts_built_today"].median())))

                seg_geoms.append(geom_u)
                segment_records.append({
                    "segment_id": f"SEG-{seg_counter:04d}",
                    "segment_label": seg_label,
                    "street_name": display_name,
                    "start_cross": start_cross,
                    "end_cross": end_cross,
                    "council_district": dist_num,
                    "corridor_miles": round(c_miles, 2),
                    "n_edges": int(len(bgrp)),
                    "plan_status": plan_status,
                    "project_name": proj_nm,
                    "rec_facility": rec_fac,
                    "facility_today": str(fac_today),
                    "lts_today": lts_med,
                    "is_txdot": is_txdot,
                    "islands_bridged_today": int(islands_bridged),
                    "unlocked_pop_jobs_today": round(unlocked_act, 0),
                    "barrier_pairs_relieved": round(bar_relieved, 0),
                    "blocked_commute_3mi": round(blk_commute, 1),
                    "latent_commute_3mi": round(all_commute, 1),
                    "everyday_3mi": round(everyday_3mi, 1),
                    "latent_demand_score": round(latent_sc, 1),
                    "vz_ksi": int(round(vz_ksi)),
                    "ped_bike_ksi": int(round(ped_bike_ksi)),
                    "ksi_per_mile": round(ksi_per_mi, 1),
                    "ped_bike_ksi_per_mile": round(pb_ksi_per_mi, 1),
                    "any_hin": any_hin,
                    "any_hin_bikeped": any_hin_bp,
                    "posted_mph": round(max_mph, 0),
                    "obs_mph": round(obs_mph, 1) if pd.notna(obs_mph) else np.nan,
                    "zero_veh_share": round(zveh, 4),
                    "median_hh_income": round(med_inc, 0) if pd.notna(med_inc) else np.nan,
                })

    seg_gdf = gpd.GeoDataFrame(segment_records, geometry=seg_geoms, crs=cfg.metric_crs)
    # Which network edges make up each segment (used by later analyses, e.g. ride roles)
    seg_edge_map = pd.DataFrame({
        "segment_id": np.repeat(seg_gdf["segment_id"].to_numpy(), [len(ids) for ids in seg_edge_ids]),
        "edge_id": np.concatenate(seg_edge_ids),
    })
    print(f"  [3/6] Computing Built-Today closure detours for {len(seg_gdf):,} city street segments...")
    alt_route_m, alt_extra_m, is_cutoff = _compute_closure_detours(
        all_edges, nodes_gdf, seg_edge_ids, seg_corridor, corridor_edge_ids, seg_end_nodes, seg_direct_m
    )
    # Longer ride: the same test with the segment and its neighbours on the street closed together
    ride_edge_ids, ride_end_nodes, ride_direct = _longer_ride_stretches(
        seg_edge_ids, seg_corridor, seg_end_nodes, seg_direct_m, node_xy_map
    )
    _, ride_extra_m, ride_cutoff = _compute_closure_detours(
        all_edges, nodes_gdf, ride_edge_ids, seg_corridor, corridor_edge_ids, ride_end_nodes, ride_direct
    )
    seg_gdf["ride_closed_m"] = np.round(ride_direct, 0).astype(int)
    seg_gdf["ride_extra_m"] = np.round(ride_extra_m, 0).astype(int)
    seg_gdf["ride_cutoff"] = ride_cutoff
    t_ride = np.clip((ride_extra_m - DETOUR_GRACE_M) / DETOUR_SPAN_M, 0.0, 1.0)
    seg_gdf["score_no_alternative_ride"] = np.where(ride_cutoff, 100.0, (t_ride ** 1.8) * 100.0).round(1)
    direct_arr = np.asarray(seg_direct_m, dtype=np.float64)
    seg_gdf["alt_route_m"] = np.round(alt_route_m, 0).astype(int)
    seg_gdf["alt_extra_m"] = np.round(alt_extra_m, 0).astype(int)
    seg_gdf["alt_detour_ratio"] = np.round(np.clip(alt_route_m / np.maximum(direct_arr, 180.0), 1.0, 8.0), 2)
    seg_gdf["alt_cutoff"] = is_cutoff

    # Human-readable parallel-alternative label (absolute extra distance, so short segments are not penalised by ratios)
    seg_gdf["parallel_alt_class"] = np.select(
        [
            is_cutoff | (alt_extra_m >= DETOUR_CAP_M - 2.0),
            alt_extra_m >= 1100,
            alt_extra_m >= DETOUR_GRACE_M,
        ],
        [
            "No Low-Stress Bypass (Cut Off / 1.3+ mi)",
            "Large Bypass Detour (0.7-1.3 mi)",
            "Moderate Bypass Detour (0.25-0.7 mi)",
        ],
        default="Easy Parallel Alternative (<=0.25 mi)",
    )

    # --- 4/6 Six Transparent Normalized Sub-Scores (0-100) ---
    print("  [4/6] Scoring 6 transparent pillars & precomputing Original vs. Bike-First No-Alternative lenses...")

    # Pillar 1: No Parallel Low-Stress Alternative
    # 0 pts for detours <= 0.25 mi (402 m), convex (^1.8) ramp so moderate detours stay low and only
    # large detours (about 1.0-1.28+ mi, or no calm way around at all) score heavily.
    t_alt = np.clip((alt_extra_m - DETOUR_GRACE_M) / DETOUR_SPAN_M, 0.0, 1.0)
    seg_gdf["score_no_alternative"] = np.where(is_cutoff, 100.0, (t_alt ** 1.8) * 100.0).round(1)

    # Pillar 2: Connectivity & Island Bridging Today
    p_isl = _pct_rank_pos(seg_gdf["islands_bridged_today"])
    p_unl = _pct_rank_pos(seg_gdf["unlocked_pop_jobs_today"])
    p_bar = _pct_rank_pos(seg_gdf["barrier_pairs_relieved"])
    seg_gdf["score_connectivity"] = (0.35 * p_isl + 0.45 * p_unl + 0.20 * p_bar).round(1)

    # Pillar 3: Blocked Short-Trip & Everyday Latent Demand
    p_blk = _pct_rank_pos(seg_gdf["blocked_commute_3mi"])
    p_evd = _pct_rank_pos(seg_gdf["everyday_3mi"])
    p_lat = _pct_rank_pos(seg_gdf["latent_demand_score"])
    seg_gdf["score_demand"] = (0.45 * p_blk + 0.30 * p_evd + 0.25 * p_lat).round(1)

    # Pillar 4: Bike/Ped-Only Safety (ZERO car-on-car crash inflation!)
    p_pb = _pct_rank_pos(seg_gdf["ped_bike_ksi_per_mile"])
    p_hin_bp = seg_gdf["any_hin_bikeped"].astype(float) * 100.0
    seg_gdf["score_safety_bikeped"] = (0.65 * p_pb + 0.35 * p_hin_bp).round(1)

    # Pillar 5: All Vision Zero Crashes + High Speed (preserved for original & stroad-urgency lenses)
    p_ksi = _pct_rank_pos(seg_gdf["ksi_per_mile"])
    p_hin = seg_gdf["any_hin"].astype(float) * 100.0
    p_spd = ((seg_gdf["posted_mph"].clip(25, 55) - 25.0) / 30.0) * 100.0
    seg_gdf["score_safety_all"] = (0.35 * p_ksi + 0.30 * p_pb + 0.20 * p_hin + 0.15 * p_spd).round(1)
    seg_gdf["score_safety"] = seg_gdf["score_safety_all"]  # backward compatibility

    # Pillar 6: Zero-Car Equity
    seg_gdf["score_equity"] = _pct_rank_pos(seg_gdf["zero_veh_share"]).round(1)

    # --- 5/6 Attach 1.5-Mile Area Cycling Propensity ---
    print("  [5/6] Attaching 1.5-mile Area Cycling Propensity surface...")
    pts = gpd.GeoDataFrame(geometry=seg_gdf.geometry.centroid, crs=cfg.metric_crs)
    j = gpd.sjoin_nearest(
        pts,
        bg_prop[["area_cycling_propensity", "propensity_multiplier", "propensity_tier", "geometry"]],
        how="left",
        max_distance=1500.0,
    )
    j = j[~j.index.duplicated(keep="first")]
    seg_gdf["area_cycling_propensity"] = j["area_cycling_propensity"].fillna(50.0).round(1).to_numpy()
    seg_gdf["propensity_multiplier"] = j["propensity_multiplier"].fillna(0.85).round(3).to_numpy()
    seg_gdf["propensity_tier"] = j["propensity_tier"].fillna("Moderate Propensity").to_numpy()

    # Lens A: Original Balanced (PRESERVED!)
    seg_gdf["main_segment_score"] = (
        0.30 * seg_gdf["score_connectivity"]
        + 0.35 * seg_gdf["score_demand"]
        + 0.25 * seg_gdf["score_safety_all"]
        + 0.10 * seg_gdf["score_equity"]
    ).round(1)
    seg_gdf["propensity_segment_score"] = (
        (seg_gdf["main_segment_score"] * seg_gdf["propensity_multiplier"]) / 1.35
    ).clip(0.0, 100.0).round(1)
    seg_gdf["main_rank"] = seg_gdf["main_segment_score"].rank(ascending=False, method="min").astype(int)
    seg_gdf["propensity_rank"] = seg_gdf["propensity_segment_score"].rank(ascending=False, method="min").astype(int)
    seg_gdf["rank_shift"] = seg_gdf["main_rank"] - seg_gdf["propensity_rank"]

    # Lens B: No-Alternative Gaps (Bike-First — rewards irreplaceable chokepoints, drops car-on-car crash bias!)
    seg_gdf["bike_first_main_score"] = (
        BIKE_FIRST_WEIGHTS["no_alternative"] * seg_gdf["score_no_alternative"]
        + BIKE_FIRST_WEIGHTS["no_alternative_ride"] * seg_gdf["score_no_alternative_ride"]
        + BIKE_FIRST_WEIGHTS["connectivity"] * seg_gdf["score_connectivity"]
        + BIKE_FIRST_WEIGHTS["demand"] * seg_gdf["score_demand"]
        + BIKE_FIRST_WEIGHTS["safety_bikeped"] * seg_gdf["score_safety_bikeped"]
        + BIKE_FIRST_WEIGHTS["equity"] * seg_gdf["score_equity"]
    ).round(1)
    seg_gdf["bike_first_prop_score"] = (
        (seg_gdf["bike_first_main_score"] * seg_gdf["propensity_multiplier"]) / 1.35
    ).clip(0.0, 100.0).round(1)
    seg_gdf["bike_first_main_rank"] = seg_gdf["bike_first_main_score"].rank(ascending=False, method="min").astype(int)
    seg_gdf["bike_first_prop_rank"] = seg_gdf["bike_first_prop_score"].rank(ascending=False, method="min").astype(int)

    # Rows (and the top-300 public layer) follow the site's default ranking: bike-first, area-weighted
    seg_gdf = seg_gdf.sort_values(
        ["bike_first_prop_score", "bike_first_main_score", "segment_id"], ascending=[False, False, True]
    ).reset_index(drop=True)

    # --- 6/6 Save Parquet, CSV, and Public GeoJSON ---
    pq_out = out_dir / "austin_street_segments_scored.parquet"
    csv_out = out_dir / "austin_street_segments_scored.csv"
    gj_out = pub_dir / "austin_street_segments_top300.geojson"

    seg_gdf.to_parquet(pq_out, index=False)
    seg_edge_map.to_parquet(out_dir / "segment_edge_map.parquet", index=False)
    seg_gdf.drop(columns=["geometry"]).to_csv(csv_out, index=False)

    top_gj = seg_gdf.head(300).to_crs("EPSG:4326").copy()
    top_gj["geometry"] = top_gj.geometry.simplify(0.00012, preserve_topology=False)
    top_gj.to_file(gj_out, driver="GeoJSON")

    # Summary Diagnostics
    print("\n=== PARALLEL LOW-STRESS ALTERNATIVE DISTRIBUTION (ALL CITY STREET SEGMENTS, NO FRONTAGE ROADS) ===")
    print(seg_gdf["parallel_alt_class"].value_counts().to_string())

    cols_cmp = [
        "bike_first_prop_rank", "propensity_rank", "segment_label", "council_district",
        "corridor_miles", "plan_status", "alt_extra_m", "ride_extra_m",
        "score_no_alternative", "score_no_alternative_ride", "bike_first_prop_score", "propensity_segment_score",
    ]
    print("\n=== TOP 20 SEGMENTS UNDER NEW 'NO-ALTERNATIVE GAPS (BIKE-FIRST)' LENS (AREA DEMAND VARIANT) ===")
    print(seg_gdf.sort_values("bike_first_prop_rank")[cols_cmp].head(20).round(1).to_string(index=False))

    print("\n=== NORTH LAMAR SPOT-CHECK: 38TH-45TH VS. NORTH OF 51ST (EMPIRICAL PARALLEL-BYPASS TEST!) ===")
    nl = seg_gdf[seg_gdf["street_name"].str.contains("N Lamar", case=False, na=False)].sort_values("bike_first_prop_rank")
    print(nl[cols_cmp].head(15).round(1).to_string(index=False))

    return {"parquet": pq_out, "csv": csv_out, "geojson": gj_out}
