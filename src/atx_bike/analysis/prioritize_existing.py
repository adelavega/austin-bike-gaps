"""Existing-Network (Built Today) Gap Analysis & Unbuilt AAA Project Prioritization.

Uses City of Austin's live All Ages and Abilities (AAA) Bicycle Priority Network project tracker (updated daily) + CTN + Urban Trails
to establish what is ACTUALLY BUILT today (Graph A), what is funded/in-construction (Graph A+),
and what remains unfunded (Graph B), then scores every unbuilt AAA project on:
  1. Island-bridging & barrier-crossing connectivity unlocked TODAY (Graph A)
  2. Mode-agnostic short-trip demand currently blocked/detoured TODAY (LODES8 + everyday trips)
  3. Vision Zero KSI / HIN safety & TxDOT observed speed urgency
  4. Zero-car household equity
and compares our data-driven ranking against Austin's own May 2026 Scenario_3_score!
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse.csgraph import dijkstra

from atx_bike.config import StudyConfig
from atx_bike.network.builder import normalize_coa_facility_tier
from atx_bike.network.graphs import NetworkBundle, calm_edges, load_network_bundle
from atx_bike.network.lts import score_dataframe_lts
from atx_bike.spatial import load_austin_boundary, match_lines_locally


def _pct_rank(series: pd.Series) -> pd.Series:
    """0-100 percentile rank (0 where value == 0 or NaN)."""
    s = pd.to_numeric(series, errors="coerce").fillna(0.0)
    pos = s > 0
    out = pd.Series(0.0, index=s.index)
    if pos.any():
        out.loc[pos] = s.loc[pos].rank(pct=True) * 100.0
    return out


TIER_RANK = {"none": 0, "bike_lane": 1, "buffered_lane": 2, "neighborhood_bikeway": 3, "separated": 4}
# When City projects overlap: Complete > Construction > Active > Potential > On hold
PHASE_RANK = {"Complete": 4, "Construction": 3, "Active": 2, "Potential": 1, "On hold": 0}
MOPED_COLS = ["project_id", "project_name", "phase", "component_name_full", "project_sponsor"]


def load_moped_projects(cfg: StudyConfig) -> gpd.GeoDataFrame:
    """City bikeway project components with a ``phase`` and a normalized facility ``tier``.

    The AAA project layer plus the finished and under-construction bikeways it leaves out. Projects listed in
    ``moped_active_but_not_funded`` keep their finished parts, and their Active parts count as Potential.
    """
    aaa = gpd.read_parquet(cfg.raw_dir / "coa" / "aaa_moped_lines.parquet").to_crs(cfg.metric_crs)
    built = gpd.read_parquet(cfg.raw_dir / "coa" / "moped_built_lines.parquet").to_crs(cfg.metric_crs)
    built = built[~built["project_component_id"].isin(aaa["project_component_id"])]
    built = built[built["component_name_full"].map(normalize_coa_facility_tier).map(TIER_RANK) >= TIER_RANK["neighborhood_bikeway"]]
    m = gpd.GeoDataFrame(pd.concat([aaa.assign(in_aaa_layer=True), built.assign(in_aaa_layer=False)], ignore_index=True), crs=cfg.metric_crs)
    m = m[m.geometry.notna() & ~m.geometry.is_empty].reset_index(drop=True)
    m["phase"] = m["current_phase_name_simple"].fillna("Potential").astype(str)
    held = m["project_id"].isin([int(k) for k in cfg.raw.get("moped_active_but_not_funded", {})]) & m["phase"].eq("Active")
    m.loc[held, "phase"] = "Potential"
    m["phase_rank"] = m["phase"].map(PHASE_RANK).fillna(0).astype(int)
    m["tier"] = m["component_name_full"].map(normalize_coa_facility_tier)
    return m


def match_moped_projects(edges: gpd.GeoDataFrame, moped: gpd.GeoDataFrame) -> pd.DataFrame:
    """Put City projects on network edges. Returns, indexed like ``edges``:

    ``tier_complete``, ``tier_funded``, ``tier_potential``: the best facility each group of projects builds there.
    They are kept apart so that a finished painted lane cannot hide a funded protected one on the same block.
    ``MOPED_COLS``: the one project that describes the edge. Low-stress bikeways come first, then the furthest-along phase.
    """
    hit = match_lines_locally(edges.geometry.to_numpy(), moped.geometry)
    m = hit.groupby(["edge", "line"]).agg(samples=("s", "nunique"), d=("d", "mean")).reset_index()
    m = m[m["samples"] >= 3]
    m["tier"] = moped["tier"].map(TIER_RANK).to_numpy()[m["line"]]
    m["phase_rank"] = moped["phase_rank"].to_numpy()[m["line"]]
    out = pd.DataFrame(index=edges.index)
    name = {v: k for k, v in TIER_RANK.items()}
    for col, ranks in (("tier_complete", (4,)), ("tier_funded", (2, 3)), ("tier_potential", (1,))):
        best = m[m["phase_rank"].isin(ranks)].groupby("edge")["tier"].max()
        out[col] = pd.Series(np.arange(len(edges)), index=edges.index).map(best).fillna(0).astype(int).map(name)
    m["calm"] = m["tier"] >= TIER_RANK["neighborhood_bikeway"]
    one = m.sort_values(["calm", "phase_rank", "tier", "samples", "d"], ascending=[False, False, False, False, True]).drop_duplicates("edge")
    rows = moped[MOPED_COLS].iloc[one["line"]].set_axis(edges.index[one["edge"]])
    return out.join(rows)


def _compute_commute_stage_stats(
    cfg: StudyConfig,
    bundle: NetworkBundle,
    austin_geom,
    mat_a,
    mat_aplus,
    mat_b,
    mat_c,
    pair_to_eid_c: dict[tuple[int, int], int],
) -> tuple[pd.DataFrame, np.ndarray]:
    """Evaluate <=3mi LODES8 commute disconnection & detour penalties across Built Today, Funded Pipeline, and Full Plan.

    Also routes commutes that are disconnected or detoured >=25% TODAY (Graph A) onto Graph C
    so every street edge gets ``today_blocked_commute_3mi``.
    """
    lodes = pd.read_parquet(cfg.processed_dir / "lodes_short_od_austin.parquet")
    lodes = lodes[lodes["euclid_m"] <= 4828.03].copy()
    h_in = shapely.within(shapely.points(lodes["h_x"].to_numpy(), lodes["h_y"].to_numpy()), austin_geom)
    w_in = shapely.within(shapely.points(lodes["w_x"].to_numpy(), lodes["w_y"].to_numpy()), austin_geom)
    lodes = lodes[h_in | w_in].copy()

    _, h_idx = bundle.kdtree.query(lodes[["h_x", "h_y"]].to_numpy(), workers=-1)
    _, w_idx = bundle.kdtree.query(lodes[["w_x", "w_y"]].to_numpy(), workers=-1)
    lodes["h_node"] = h_idx
    lodes["w_node"] = w_idx
    lodes = lodes[lodes["h_node"] != lodes["w_node"]].copy()

    od = lodes.groupby(["h_node", "w_node"], as_index=False)["total_jobs"].sum()
    h_arr = od["h_node"].to_numpy()
    w_arr = od["w_node"].to_numpy()
    jobs_arr = od["total_jobs"].to_numpy(dtype=np.float64)

    # Group by smaller endpoint set (w_node) for 2x faster exact undirected Dijkstra
    by_src: dict[int, list[int]] = defaultdict(list)
    for i, s in enumerate(w_arr):
        by_src[int(s)].append(i)
    srcs = list(by_src.keys())

    def _eval_dists(mat, limit_m: float = 12000.0) -> np.ndarray:
        dists = np.full(len(od), np.inf, dtype=np.float64)
        for start in range(0, len(srcs), 128):
            chunk = srcs[start : start + 128]
            dm = dijkstra(mat, directed=False, indices=chunk, limit=limit_m)
            for row_i, s in enumerate(chunk):
                r_idxs = by_src[s]
                dists[r_idxs] = dm[row_i, h_arr[r_idxs]]
        return dists

    print("  [stages] Evaluating <=3mi LODES commute distances across Built Today, Funded Pipeline, Full Plan, Ideal...")
    d_c = _eval_dists(mat_c, limit_m=10000.0)
    d_a = _eval_dists(mat_a, limit_m=12000.0)
    d_aplus = _eval_dists(mat_aplus, limit_m=12000.0)
    d_b = _eval_dists(mat_b, limit_m=12000.0)

    valid_c = np.isfinite(d_c) & (d_c > 0)
    tot_jobs = float(jobs_arr[valid_c].sum())

    stage_rows = []
    for label, d_stage in [
        ("1. Built Today (Graph A)", d_a),
        ("2. After Funded / In-Construction Pipeline (Graph A+)", d_aplus),
        ("3. After Full Plan Buildout (Graph B)", d_b),
    ]:
        ratio = np.where(valid_c & np.isfinite(d_stage), d_stage / np.where(valid_c, d_c, 1.0), np.inf)
        disc_jobs = float(jobs_arr[valid_c & np.isinf(d_stage)].sum())
        det30_jobs = float(jobs_arr[valid_c & (ratio >= 1.30)].sum())
        ok_jobs = float(jobs_arr[valid_c & (ratio < 1.30)].sum())
        med_ratio = float(np.median(ratio[valid_c & np.isfinite(d_stage)])) if (valid_c & np.isfinite(d_stage)).any() else np.nan
        stage_rows.append(
            {
                "stage": label,
                "total_short_commute_jobs": int(tot_jobs),
                "direct_low_stress_pct": round(100.0 * ok_jobs / max(tot_jobs, 1.0), 1),
                "detour_ge_30pct_or_cutoff_pct": round(100.0 * det30_jobs / max(tot_jobs, 1.0), 1),
                "completely_cutoff_pct": round(100.0 * disc_jobs / max(tot_jobs, 1.0), 1),
                "median_detour_ratio_connected": round(med_ratio, 2),
            }
        )

    # Route commutes currently blocked or facing >=25% detour TODAY (Graph A) on Graph C
    ratio_a = np.where(valid_c & np.isfinite(d_a), d_a / np.where(valid_c, d_c, 1.0), np.inf)
    blocked_today = valid_c & (ratio_a >= 1.25)
    print(f"  [stages] Routing {int(blocked_today.sum()):,} LODES pairs ({int(jobs_arr[blocked_today].sum()):,} jobs) blocked/detoured TODAY on Graph C...")

    b_by_src: dict[int, list[int]] = defaultdict(list)
    for i in np.where(blocked_today)[0]:
        b_by_src[int(w_arr[i])].append(int(i))
    b_srcs = list(b_by_src.keys())

    blocked_flow = np.zeros(len(bundle.edges), dtype=np.float64)
    for start in range(0, len(b_srcs), 128):
        chunk = b_srcs[start : start + 128]
        dm, pm = dijkstra(mat_c, directed=False, indices=chunk, limit=10000.0, return_predecessors=True)
        for row_i, s in enumerate(chunk):
            preds = pm[row_i]
            d_row = dm[row_i]
            for r_idx in b_by_src[s]:
                tgt = int(h_arr[r_idx])
                if not np.isfinite(d_row[tgt]):
                    continue
                w = float(jobs_arr[r_idx])
                cur = tgt
                while cur != s and cur >= 0:
                    prev = int(preds[cur])
                    if prev < 0:
                        break
                    eid = pair_to_eid_c.get((prev, cur) if prev < cur else (cur, prev))
                    if eid is not None:
                        blocked_flow[eid] += w
                    cur = prev

    return pd.DataFrame(stage_rows), blocked_flow


def run_existing_network_prioritization(cfg: StudyConfig) -> dict[str, Path]:
    """Run full Built-Today baseline, 4-stage connectivity benchmark, plain-English bias v2, and Moped AAA project prioritization."""
    print("\n=== Existing-Network (Built Today) Baseline & AAA Project Prioritization ===")
    ml_dir = cfg.outputs_dir / "missing_links"
    pr_dir = cfg.outputs_dir / "prioritization"
    pr_dir.mkdir(parents=True, exist_ok=True)

    bundle = load_network_bundle(cfg)
    master = gpd.read_parquet(ml_dir / "austin_master_scored_edges.parquet")
    austin = load_austin_boundary(cfg, include_limited_purpose=False)
    austin_geom = austin.geometry.iloc[0]
    shapely.prepare(austin_geom)

    # --- 1. Conflate Live Moped AAA Project Status onto Master Edges ---
    print("  [moped] Conflating live Nov 2026 Moped AAA implementation phases onto Austin edges...")
    moped = load_moped_projects(cfg)
    matched_m = match_moped_projects(master, moped)
    for c in MOPED_COLS:
        master[f"moped_{c}"] = matched_m[c]

    # Build refined Built-Today (Graph A) vs Funded-Pipeline (Graph A+) vs Full-Plan (Graph B) LTS
    tier_rank = TIER_RANK

    # Built Today: existing facility upgraded if Moped says Complete with AAA-grade facility
    fac_today = [
        max(ex, mt, key=lambda t: tier_rank[t]) for ex, mt in zip(master["facility_existing"], matched_m["tier_complete"])
    ]
    master["facility_built_today"] = fac_today
    master["lts_built_today"] = score_dataframe_lts(master, facility_col="facility_built_today")

    # Funded / In-Construction Pipeline (Graph A+): Built Today + Moped Construction/Active + Urban Trail Construction/Design/PER
    trail_funded = master["trail_build_status"].fillna("").astype(str).str.upper().isin(
        {"CONSTRUCTION", "DESIGN", "PRELIMINARY_ENGINEERING"}
    )
    fac_funded = [
        "separated" if tf else max(ft, mt, key=lambda t: tier_rank[t])
        for ft, mt, tf in zip(fac_today, matched_m["tier_funded"], trail_funded)
    ]
    master["facility_funded_pipeline"] = fac_funded
    master["lts_funded_pipeline"] = score_dataframe_lts(master, facility_col="facility_funded_pipeline")

    # Full Plan (Graph B): the funded pipeline, the adopted plan and Moped Potential AAA, whichever is best on each edge.
    # Starting from the pipeline matters: some finished or funded work is not in the plan layers.
    fac_full = [
        max(ff, fp, mt, key=lambda t: tier_rank[t])
        for ff, fp, mt in zip(fac_funded, master["facility_planned"], matched_m["tier_potential"])
    ]
    master["facility_full_plan"] = fac_full
    master["lts_full_plan"] = score_dataframe_lts(master, facility_col="facility_full_plan")

    # Plain-English Plan Treatment Category for every high-stress road today (lts_built_today >= 3)
    def _plan_bucket(r) -> str:
        if r["lts_built_today"] <= 2:
            return "Already Low-Stress Today"
        if r["lts_funded_pipeline"] <= 2:
            return "Funded / In-Construction AAA"
        if r["lts_full_plan"] <= 2:
            return "Planned AAA (Unfunded Backlog)"
        if r["facility_full_plan"] in {"bike_lane", "buffered_lane"}:
            return "Under-Designed (Paint-Only on Fast Road)"
        return "Completely Omitted from Plan"

    master["plan_status_bucket"] = master.apply(_plan_bucket, axis=1)

    # Clean Prior Bike Facility split (separating true painted bike lanes from highway shoulders!)
    raw_ex_fac = master["ctn_bicycle_facility"].fillna(master["coa_bicycle_facility"]).fillna("").astype(str).str.lower()
    is_true_bike_lane = raw_ex_fac.str.contains("bike lane|protected|neighborhood bikeway|trail", regex=True) | master["cycleway"].fillna("").str.contains("lane|track", regex=True)
    is_shoulder_only = (~is_true_bike_lane) & raw_ex_fac.str.contains("shoulder|wide curb", regex=True)
    master["prior_facility_clean"] = np.where(
        is_true_bike_lane,
        "True Bike Lane / Trail",
        np.where(is_shoulder_only, "Highway Shoulder / Wide Curb Only", "No Bike Paint or Shoulder"),
    )

    # Sync bundle.edges with updated LTS columns for exact stage graph construction
    bundle.edges = master.copy()

    mat_a, _ = bundle.build_csr_matrix(calm_edges(master, "lts_built_today"))
    mat_aplus, _ = bundle.build_csr_matrix(calm_edges(master, "lts_funded_pipeline"))
    mat_b, _ = bundle.build_csr_matrix(calm_edges(master, "lts_full_plan"))
    mat_c, pair_to_eid_c = bundle.build_csr_matrix(master["is_traversable_ideal"])

    # --- 2. Four-Stage Island & Commute Detour Benchmarks ---
    blocks = gpd.read_parquet(cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(cfg.metric_crs)
    blocks = blocks[shapely.within(blocks.geometry.centroid.to_numpy(), austin_geom)].copy()
    blocks["geoid20"] = blocks["GEOID20"].astype(str)
    wac = pd.read_parquet(cfg.raw_dir / "census" / f"lodes_wac_{cfg.datasets['census']['lodes_year']}_austin.parquet", columns=["geoid20", "workplace_jobs"])
    blocks = blocks.merge(wac, on="geoid20", how="left")
    blocks["workplace_jobs"] = blocks["workplace_jobs"].fillna(0.0)

    b_nidx, _ = bundle.snap_points(blocks, max_dist_m=400.0)
    blocks["node_idx"] = b_nidx
    b_valid = blocks[blocks["node_idx"] >= 0]
    total_pop = float(b_valid["POP20"].sum())

    pop_node = np.zeros(len(bundle.nodes), dtype=np.float64)
    jobs_node = np.zeros(len(bundle.nodes), dtype=np.float64)
    np.add.at(pop_node, b_valid["node_idx"].to_numpy(), b_valid["POP20"].fillna(0.0).to_numpy())
    np.add.at(jobs_node, b_valid["node_idx"].to_numpy(), b_valid["workplace_jobs"].to_numpy())

    stage_island_rows = []
    comp_id_today = None
    comp_pop_today: dict[int, float] = {}
    comp_jobs_today: dict[int, float] = {}
    comp_act_today: dict[int, float] = {}

    for label, col, strict in [
        ("1. Built Today (Graph A — Relaxed Crossings)", "lts_built_today", False),
        ("1b. Built Today (Graph A — Strict Signalized Crossings)", "lts_built_today", True),
        ("2. After Funded / In-Construction (Graph A+ — Relaxed)", "lts_funded_pipeline", False),
        ("2b. After Funded / In-Construction (Graph A+ — Strict)", "lts_funded_pipeline", True),
        ("3. After Full Plan Buildout (Graph B — Relaxed)", "lts_full_plan", False),
        ("3b. After Full Plan Buildout (Graph B — Strict)", "lts_full_plan", True),
        ("4. Ideal Direct Street Network (Graph C)", "is_traversable_ideal", False),
    ]:
        mask = master[col] if col == "is_traversable_ideal" else calm_edges(master, col)
        g = bundle.build_igraph(mask, enforce_signalized_arterial_crossings=strict, crossing_lts_col=col if col != "is_traversable_ideal" else "lts_built_today")
        comps = g.connected_components()
        mem = np.asarray(comps.membership)[: len(bundle.nodes)]
        p_by_c = pd.Series(pop_node).groupby(mem).sum().sort_values(ascending=False)
        j_by_c = pd.Series(jobs_node).groupby(mem).sum()
        if label.startswith("1. Built Today"):
            comp_id_today = mem
            comp_pop_today = p_by_c.to_dict()
            comp_jobs_today = j_by_c.to_dict()
            comp_act_today = {k: comp_pop_today.get(k, 0.0) + comp_jobs_today.get(k, 0.0) for k in comp_pop_today}
        largest_pop = float(p_by_c.iloc[0]) if len(p_by_c) else 0.0
        stage_island_rows.append(
            {
                "stage": label,
                "islands_pop_ge_500": int((p_by_c >= 500).sum()),
                "largest_island_pop": int(largest_pop),
                "largest_island_pop_pct": round(100.0 * largest_pop / max(total_pop, 1.0), 1),
            }
        )
    islands_df = pd.DataFrame(stage_island_rows)

    commute_stages_df, today_blocked_flow = _compute_commute_stage_stats(
        cfg, bundle, austin_geom, mat_a, mat_aplus, mat_b, mat_c, pair_to_eid_c
    )
    master["today_blocked_commute_3mi"] = today_blocked_flow

    # --- 3. Plain-English Planning-Bias Audit v2 (Clean 4-way split, True Bike Lane vs Shoulder, & Deduplicated Centerline Miles) ---
    from atx_bike.spatial import compute_corridor_centerline_miles

    is_dual, corr_mi = compute_corridor_centerline_miles(master)
    master["is_dual_carriageway"] = is_dual
    master["corridor_miles"] = corr_mi

    fp_hs = master[master["in_austin_fp"] & master["is_traversable_ideal"] & (master["lts_built_today"] >= 3)].copy()
    fp_hs["len_miles"] = fp_hs["corridor_miles"]
    fp_hs["is_txdot"] = fp_hs["ctn_maintenance_agency"].fillna("").astype(str).str.contains("TXDOT", case=False) | fp_hs["txdot_hwy"].notna()
    fp_hs["had_true_bike_lane"] = (fp_hs["prior_facility_clean"] == "True Bike Lane / Trail").astype(float)
    fp_hs["had_shoulder_only"] = (fp_hs["prior_facility_clean"] == "Highway Shoulder / Wide Curb Only").astype(float)

    def _wmean(df, col):
        s = df[[col, "len_miles"]].dropna()
        return float(np.average(s[col], weights=s["len_miles"])) if len(s) and s["len_miles"].sum() > 0 else np.nan

    bias_v2_rows = []
    for bucket in [
        "Funded / In-Construction AAA",
        "Planned AAA (Unfunded Backlog)",
        "Under-Designed (Paint-Only on Fast Road)",
        "Completely Omitted from Plan",
    ]:
        g = fp_hs[fp_hs["plan_status_bucket"] == bucket]
        mi = float(g["len_miles"].sum())
        bias_v2_rows.append(
            {
                "status_of_scary_road_today": bucket,
                "centerline_miles": round(mi, 1),
                "share_of_scary_mi_pct": round(100.0 * mi / max(float(fp_hs["len_miles"].sum()), 0.1), 1),
                "had_true_bike_lane_pct": round(100.0 * _wmean(g, "had_true_bike_lane"), 1),
                "had_shoulder_only_pct": round(100.0 * _wmean(g, "had_shoulder_only"), 1),
                "txdot_owned_pct": round(100.0 * _wmean(g, "is_txdot"), 1),
                "mean_latent_demand": round(_wmean(g, "latent_demand_score"), 1),
                "mean_blocked_commutes_today": round(_wmean(g, "today_blocked_commute_3mi"), 1),
                "mean_posted_mph": round(_wmean(g, "effective_speed_mph"), 1),
                "mean_obs_speed_mph": round(_wmean(g, "obs_allspeed"), 1),
                "total_ksi": int(g["vz_total_ksi"].sum()),
                "ped_bike_ksi": int((g["vz_ped_ksi"] + g["vz_bike_micro_ksi"]).sum()),
                "ksi_per_centerline_mi": round(float(g["vz_total_ksi"].sum()) / max(mi, 0.1), 2),
                "on_hin_pct": round(100.0 * _wmean(g, "is_hin_combined"), 1),
                "zero_car_hh_pct": round(100.0 * _wmean(g, "zero_veh_share"), 1),
            }
        )
    bias_v2_df = pd.DataFrame(bias_v2_rows)

    # --- 4. Project-Level Prioritization of ALL Unbuilt Moped AAA Projects ---
    print("  [prioritize] Scoring all unbuilt Moped AAA projects against TODAY's built network (Graph A)...")
    unbuilt = moped[moped["in_aaa_layer"] & moped["phase"].isin({"Potential", "Active", "Construction", "On hold"})].copy()
    # Keep projects intersecting Austin Full Purpose
    unbuilt = unbuilt[shapely.intersects(unbuilt.geometry.to_numpy(), austin_geom)].copy()

    # Dissolve components by project_id + phase
    proj_meta = (
        unbuilt.groupby(["project_id", "phase"], as_index=False)
        .agg(
            project_name=("project_name", "first"),
            location_desc=("component_location_description", "first"),
            facility_type=("component_name_full", lambda s: s.mode().iloc[0] if len(s.mode()) else ""),
            sponsor=("project_sponsor", "first"),
            lead=("project_lead", "first"),
            n_components=("project_component_id", "count"),
        )
    )
    proj_geoms = unbuilt.groupby(["project_id", "phase"])["geometry"].apply(lambda s: s.union_all()).reset_index()
    proj_gdf = gpd.GeoDataFrame(proj_meta.merge(proj_geoms, on=["project_id", "phase"]), crs=cfg.metric_crs)
    proj_gdf["length_m"] = proj_gdf.geometry.length
    proj_gdf["length_miles"] = proj_gdf["length_m"] / 1609.344
    proj_gdf = proj_gdf[proj_gdf["length_m"] >= 30.0].reset_index(drop=True)

    # Attach City of Austin May 2026 Scenario_3_score (unfunded prioritization score)
    unf26 = gpd.read_parquet(cfg.raw_dir / "coa" / "aaa_unfunded_priority_2026.parquet").to_crs(cfg.metric_crs)
    p_buf = gpd.GeoDataFrame({"p_idx": proj_gdf.index}, geometry=proj_gdf.geometry.buffer(30.0), crs=cfg.metric_crs)
    j_unf = gpd.sjoin(p_buf, unf26[["Scenario_3_score", "geometry"]], how="left", predicate="intersects")
    city_score = j_unf.groupby("p_idx")["Scenario_3_score"].max()
    proj_gdf["city_scenario3_score"] = pd.Series(proj_gdf.index).map(city_score)

    # Attach Council District
    cd = gpd.read_parquet(cfg.raw_dir / "coa" / "council_districts.parquet").to_crs(cfg.metric_crs)
    p_mid = gpd.GeoDataFrame({"p_idx": proj_gdf.index}, geometry=proj_gdf.geometry.centroid, crs=cfg.metric_crs)
    j_cd = gpd.sjoin(p_mid, cd[["COUNCIL_DISTRICT", "geometry"]], how="left", predicate="intersects")
    proj_gdf["council_district"] = pd.Series(proj_gdf.index).map(j_cd.groupby("p_idx")["COUNCIL_DISTRICT"].first())

    # Attach Network Latent Demand, Today's Blocked Commutes, Safety, Speed, and Equity via 45m corridor buffer
    # (45m catches both on-street arterials and parallel off-street paths)
    p_buf45 = gpd.GeoDataFrame({"p_idx": proj_gdf.index}, geometry=proj_gdf.geometry.buffer(45.0), crs=cfg.metric_crs)
    edge_metrics = master[
        master["is_traversable_ideal"]
    ][
        [
            "edge_id",
            "lts_built_today",
            "latent_demand_score",
            "today_blocked_commute_3mi",
            "latent_commute_3mi",
            "vz_total_ksi",
            "vz_ped_ksi",
            "vz_bike_micro_ksi",
            "is_hin_combined",
            "effective_speed_mph",
            "obs_allspeed",
            "zero_veh_share",
            "median_hh_income",
            "ctn_maintenance_agency",
            "txdot_hwy",
            "geometry",
        ]
    ].copy()
    j_em = gpd.sjoin(p_buf45, edge_metrics, how="left", predicate="intersects")
    # Deduplicate edge_id per project
    j_em = j_em.drop_duplicates(subset=["p_idx", "edge_id"])
    em_agg = j_em.groupby("p_idx").agg(
        max_latent_score=("latent_demand_score", "max"),
        mean_latent_score=("latent_demand_score", "mean"),
        max_blocked_commute_today=("today_blocked_commute_3mi", "max"),
        max_commute_3mi=("latent_commute_3mi", "max"),
        corridor_vz_ksi=("vz_total_ksi", "sum"),
        corridor_ped_bike_ksi=("vz_ped_ksi", lambda s: s.fillna(0).sum()),
        corridor_bike_ksi=("vz_bike_micro_ksi", "sum"),
        any_hin=("is_hin_combined", "any"),
        max_posted_mph=("effective_speed_mph", "max"),
        max_obs_mph=("obs_allspeed", "max"),
        mean_zero_veh_share=("zero_veh_share", "mean"),
        median_hh_income=("median_hh_income", "median"),
        touches_txdot=("txdot_hwy", lambda s: s.notna().any()),
        pct_hs_today=("lts_built_today", lambda s: (s >= 3).mean()),
    )
    em_agg["corridor_ped_bike_ksi"] = em_agg["corridor_ped_bike_ksi"].fillna(0) + em_agg["corridor_bike_ksi"].fillna(0)
    proj_gdf = proj_gdf.join(em_agg)

    # Also measure Barrier Circuity Relief (for off-street creek bridges, tunnels, highway crossings!)
    # Count how many severe Graph A block-pair barrier lines pass within 200m of the project
    bar_pairs = gpd.read_parquet(ml_dir / "barrier_circuity_pairs.parquet")
    bar_mids = gpd.GeoDataFrame(
        {"impact_score": bar_pairs["impact_score"]},
        geometry=bar_pairs.geometry.interpolate(0.5, normalized=True),
        crs=cfg.metric_crs,
    )
    p_buf200 = gpd.GeoDataFrame({"p_idx": proj_gdf.index}, geometry=proj_gdf.geometry.buffer(200.0), crs=cfg.metric_crs)
    j_bar = gpd.sjoin(p_buf200, bar_mids, how="left", predicate="intersects")
    bar_agg = j_bar.groupby("p_idx").agg(
        barrier_pairs_relieved=("impact_score", "count"),
        barrier_impact_relieved=("impact_score", "sum"),
    )
    proj_gdf["barrier_pairs_relieved"] = pd.Series(proj_gdf.index).map(bar_agg["barrier_pairs_relieved"]).fillna(0).astype(int)
    proj_gdf["barrier_impact_relieved"] = pd.Series(proj_gdf.index).map(bar_agg["barrier_impact_relieved"]).fillna(0.0)

    # Direct Graph A Island-Bridging Simulation!
    # Sample points along each project (every ~120m + endpoints) and find which Graph A low-stress islands it connects!
    assert comp_id_today is not None
    # Restrict snapping to nodes that actually belong to a low-stress edge TODAY
    low_today_nodes = set(master.loc[master["lts_built_today"] <= 2, "u"]).union(
        set(master.loc[master["lts_built_today"] <= 2, "v"])
    )
    low_idx = np.array([bundle.node_id_to_idx[n] for n in low_today_nodes if n in bundle.node_id_to_idx], dtype=np.int64)
    from scipy.spatial import cKDTree

    low_tree = cKDTree(bundle.node_xy[low_idx])

    islands_touched_list = []
    unlocked_act_list = []
    merged_total_list = []
    for geom in proj_gdf.geometry:
        # Collect sample points every 100m along all line parts
        parts = list(geom.geoms) if geom.geom_type == "MultiLineString" else ([geom] if geom.geom_type == "LineString" else [])
        pts = []
        for ln in parts:
            L = ln.length
            n_pts = max(2, int(L // 100.0) + 2)
            for frac in np.linspace(0.0, 1.0, n_pts):
                p = ln.interpolate(frac, normalized=True)
                pts.append((p.x, p.y))
        if not pts:
            islands_touched_list.append(0)
            unlocked_act_list.append(0.0)
            merged_total_list.append(0.0)
            continue
        dists, nearest_pos = low_tree.query(np.asarray(pts), distance_upper_bound=120.0)
        valid = np.isfinite(dists) & (nearest_pos < len(low_idx))
        if not valid.any():
            islands_touched_list.append(0)
            unlocked_act_list.append(0.0)
            merged_total_list.append(0.0)
            continue
        touched_nodes = low_idx[nearest_pos[valid]]
        touched_comps = sorted({int(comp_id_today[nid]) for nid in touched_nodes})
        # Filter to populated/active islands (activity >= 100)
        acts = sorted([comp_act_today.get(c, 0.0) for c in touched_comps if comp_act_today.get(c, 0.0) >= 100.0], reverse=True)
        islands_touched_list.append(len(acts))
        if len(acts) >= 2:
            # Newly unlocked isolated activity = sum of all smaller islands connected into the largest touched island
            unlocked_act_list.append(float(sum(acts[1:])))
            merged_total_list.append(float(sum(acts)))
        else:
            unlocked_act_list.append(0.0)
            merged_total_list.append(float(acts[0]) if acts else 0.0)

    proj_gdf["islands_bridged_today"] = islands_touched_list
    proj_gdf["unlocked_pop_jobs_today"] = unlocked_act_list
    proj_gdf["merged_network_pop_jobs"] = merged_total_list
    proj_gdf["unlocked_per_mile"] = proj_gdf["unlocked_pop_jobs_today"] / proj_gdf["length_miles"].clip(lower=0.1)

    # Transparent 4-Pillar Composite Priority Score (0-100):
    #   35% Connectivity (bridges today's islands + relieves physical barrier detours)
    #   30% Today's Blocked Short-Trip Demand (LODES commutes blocked today + everyday latent demand)
    #   20% Safety & Speed Urgency (Vision Zero KSI + Ped/Bike KSI + HIN + high speed)
    #   15% Equity (Zero-car household share)
    s_island = _pct_rank(proj_gdf["unlocked_pop_jobs_today"])
    s_barrier = _pct_rank(proj_gdf["barrier_impact_relieved"])
    proj_gdf["score_connectivity"] = 0.65 * s_island + 0.35 * s_barrier

    s_blocked = _pct_rank(proj_gdf["max_blocked_commute_today"])
    s_latent = _pct_rank(proj_gdf["max_latent_score"])
    proj_gdf["score_demand"] = 0.60 * s_blocked + 0.40 * s_latent

    safety_raw = (
        proj_gdf["corridor_vz_ksi"].fillna(0) * 2.0
        + proj_gdf["corridor_ped_bike_ksi"].fillna(0) * 4.0
        + proj_gdf["any_hin"].fillna(False).astype(float) * 10.0
        + (proj_gdf["max_posted_mph"].fillna(30) >= 40).astype(float) * 5.0
    )
    proj_gdf["score_safety"] = _pct_rank(safety_raw)
    proj_gdf["score_equity"] = _pct_rank(proj_gdf["mean_zero_veh_share"])

    proj_gdf["data_priority_score"] = (
        0.35 * proj_gdf["score_connectivity"]
        + 0.30 * proj_gdf["score_demand"]
        + 0.20 * proj_gdf["score_safety"]
        + 0.15 * proj_gdf["score_equity"]
    ).round(1)

    # ROI per mile (rewards compact high-impact connectors & short gaps!)
    proj_gdf["roi_per_mile_score"] = (
        proj_gdf["data_priority_score"] / np.sqrt(proj_gdf["length_miles"].clip(lower=0.15))
    ).round(1)

    # Compare vs City's May 2026 Scenario_3_score (for Potential/Unfunded projects)
    pot_mask = proj_gdf["phase"] == "Potential"
    our_p75 = float(proj_gdf.loc[pot_mask, "data_priority_score"].quantile(0.75))
    city_s3 = proj_gdf.loc[pot_mask, "city_scenario3_score"].dropna()
    city_p75 = float(city_s3.quantile(0.75)) if len(city_s3) else 40.0
    city_p50 = float(city_s3.quantile(0.50)) if len(city_s3) else 30.0

    def _alignment_tag(r) -> str:
        if r["phase"] != "Potential":
            return f"Already {r['phase']}"
        ours_hi = r["data_priority_score"] >= our_p75
        cs = r["city_scenario3_score"]
        if pd.isna(cs):
            return "High-Impact (Not in City S3 Layer)" if ours_hi else "Unscored in City S3"
        if ours_hi and cs >= city_p75:
            return "Consensus Top Priority"
        if ours_hi and cs < city_p50:
            return "Hidden Gem (Under-Ranked by City)"
        if (not ours_hi) and cs >= city_p75:
            return "City High / Lower Network Impact"
        return "Standard Backlog"

    proj_gdf["alignment_vs_city"] = proj_gdf.apply(_alignment_tag, axis=1)
    proj_gdf["is_quick_win"] = (proj_gdf["phase"] == "Potential") & (proj_gdf["length_miles"] <= 0.50) & (proj_gdf["data_priority_score"] >= our_p75)

    proj_gdf = proj_gdf.sort_values("data_priority_score", ascending=False).reset_index(drop=True)
    proj_gdf["overall_rank"] = np.arange(1, len(proj_gdf) + 1)

    # Save all outputs
    master_v2_out = pr_dir / "austin_master_edges_with_moped.parquet"
    islands_csv = pr_dir / "four_stage_islands.csv"
    commutes_csv = pr_dir / "four_stage_commute_detours.csv"
    bias_v2_csv = pr_dir / "planning_bias_audit_v2_plain_english.csv"
    proj_pq = pr_dir / "unbuilt_aaa_projects_prioritized.parquet"
    proj_csv = pr_dir / "unbuilt_aaa_projects_prioritized.csv"
    proj_gj = cfg.outputs_dir / "public_map" / "unbuilt_aaa_projects_prioritized.geojson"

    master.to_parquet(master_v2_out, index=False)
    islands_df.to_csv(islands_csv, index=False)
    commute_stages_df.to_csv(commutes_csv, index=False)
    bias_v2_df.to_csv(bias_v2_csv, index=False)
    proj_gdf.to_parquet(proj_pq, index=False)
    proj_gdf.drop(columns=["geometry"]).to_csv(proj_csv, index=False)

    # Also export top 250 prioritized unbuilt projects as web GeoJSON
    gj_cols = [
        "overall_rank",
        "project_id",
        "project_name",
        "phase",
        "facility_type",
        "council_district",
        "length_miles",
        "data_priority_score",
        "roi_per_mile_score",
        "city_scenario3_score",
        "alignment_vs_city",
        "is_quick_win",
        "islands_bridged_today",
        "unlocked_pop_jobs_today",
        "barrier_pairs_relieved",
        "max_blocked_commute_today",
        "corridor_vz_ksi",
        "corridor_ped_bike_ksi",
        "any_hin",
        "mean_zero_veh_share",
        "geometry",
    ]
    proj_wgs = proj_gdf.head(250)[gj_cols].to_crs("EPSG:4326")
    proj_wgs.to_file(proj_gj, driver="GeoJSON")

    # Print crisp summaries
    print("\n=== 1. Four-Stage Low-Stress Island Benchmarks (Austin Full Purpose) ===")
    print(islands_df.to_string(index=False))

    print("\n=== 2. Four-Stage Short Commute (<=3 mi) Detour Benchmarks ===")
    print(commute_stages_df.to_string(index=False))

    print("\n=== 3. Plain-English Audit of Today's Scary Roads (LTS 3-4 Built Today) ===")
    print(bias_v2_df.to_string(index=False))

    pot = proj_gdf[proj_gdf["phase"] == "Potential"]
    print(f"\n=== 4. Top 15 UNFUNDED ('Potential') AAA Projects to Prioritize FIRST (out of {len(pot):,}) ===")
    p_cols = [
        "project_name",
        "council_district",
        "length_miles",
        "data_priority_score",
        "city_scenario3_score",
        "alignment_vs_city",
        "islands_bridged_today",
        "unlocked_pop_jobs_today",
        "max_blocked_commute_today",
        "corridor_vz_ksi",
    ]
    print(pot[p_cols].head(15).round(1).to_string(index=False))

    print("\n=== 5. Top 12 HIDDEN GEMS (High Network/Demand Impact Today, Under-Ranked by City's Scenario 3) ===")
    gems = pot[pot["alignment_vs_city"].str.contains("Hidden Gem|Not in City", na=False)]
    print(gems[p_cols].head(12).round(1).to_string(index=False))

    print("\n=== 6. Top 12 QUICK-WIN SHORT CONNECTORS (<= 0.5 mi Unfunded Projects Ranked by ROI/Mile) ===")
    qw = pot[pot["length_miles"] <= 0.50].sort_values("roi_per_mile_score", ascending=False)
    print(qw[["project_name", "council_district", "length_miles", "roi_per_mile_score", "data_priority_score", "city_scenario3_score", "islands_bridged_today", "unlocked_pop_jobs_today", "barrier_pairs_relieved"]].head(12).round(2).to_string(index=False))

    return {
        "master_v2": master_v2_out,
        "islands_csv": islands_csv,
        "commutes_csv": commutes_csv,
        "bias_v2_csv": bias_v2_csv,
        "projects_pq": proj_pq,
        "projects_csv": proj_csv,
        "projects_gj": proj_gj,
    }
