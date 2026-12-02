"""Interactive Folium/Leaflet explorer map of Austin's 4 missing-link categories for BAC review."""

from __future__ import annotations

from pathlib import Path

import folium
import geopandas as gpd
import numpy as np
import pandas as pd

from atx_bike.config import StudyConfig
from atx_bike.viz.quickmap import make_austin_base_map


def build_missing_links_map(
    cfg: StudyConfig,
    *,
    out_html: Path | None = None,
    top_barriers: int = 80,
    top_gaps_b: int = 80,
    top_missed_arterial_edges: int = 1200,
) -> Path:
    """Build a standalone interactive HTML map overlaying all 4 missing-link types + Council Districts."""
    out_dir = cfg.outputs_dir / "missing_links"
    if out_html is None:
        out_html = out_dir / "austin_missing_links_explorer.html"

    m = make_austin_base_map()

    # 1. Council Districts (reference outline)
    cd = gpd.read_parquet(cfg.raw_dir / "coa" / "council_districts.parquet").to_crs("EPSG:4326")
    cd["geometry"] = cd.geometry.simplify(0.0002, preserve_topology=True)
    fg_cd = folium.FeatureGroup(name="Austin Council Districts", show=False)
    folium.GeoJson(
        cd[["COUNCIL_DISTRICT", "geometry"]],
        style_function=lambda _: {"color": "#64748b", "weight": 1.5, "fillOpacity": 0.03, "dashArray": "4 4"},
        tooltip=folium.GeoJsonTooltip(fields=["COUNCIL_DISTRICT"], aliases=["Council District:"]),
    ).add_to(fg_cd)
    fg_cd.add_to(m)

    # 2. Planned AAA Network (reference layer, off by default so missing links pop)
    master = gpd.read_parquet(out_dir / "austin_master_scored_edges.parquet")
    aaa = master[master["in_austin_fp"] & master["is_planned_aaa"]].copy()
    if len(aaa):
        aaa_wgs = aaa[["name", "facility_existing", "facility_planned", "effective_speed_mph", "geometry"]].to_crs("EPSG:4326")
        aaa_wgs["geometry"] = aaa_wgs.geometry.simplify(0.0001, preserve_topology=True)
        fg_aaa = folium.FeatureGroup(name="Planned AAA Network (Reference)", show=False)
        folium.GeoJson(
            aaa_wgs,
            style_function=lambda _: {"color": "#16a34a", "weight": 2.2, "opacity": 0.55},
            tooltip=folium.GeoJsonTooltip(
                fields=["name", "facility_existing", "facility_planned"],
                aliases=["Street:", "Existing:", "Planned:"],
            ),
        ).add_to(fg_aaa)
        fg_aaa.add_to(m)

    # 3. Module 3 & 4: Top Unplanned "Off-Limits" High-Stress Arterials (Latent Demand + Safety)
    missed = master[
        master["in_austin_fp"]
        & master["is_traversable_ideal"]
        & (master["lts_existing"] >= 3)
        & (master["lts_planned"] >= 3)
        & (master["latent_demand_score"] >= 15.0)
    ].copy()
    missed = missed.sort_values("latent_demand_score", ascending=False).head(top_missed_arterial_edges)
    if len(missed):
        missed["street"] = missed["name"].fillna(missed["ctn_full_street_name"]).fillna("(unnamed)")
        missed["agency"] = missed["ctn_maintenance_agency"].fillna(
            pd.Series(np.where(missed["txdot_hwy"].notna(), "TxDOT", "City/Local"), index=missed.index)
        )
        cols = [
            "street",
            "agency",
            "council_district",
            "effective_speed_mph",
            "obs_allspeed",
            "effective_lanes",
            "latent_demand_score",
            "latent_commute_3mi",
            "vz_total_ksi",
            "vz_ped_ksi",
            "is_hin_combined",
            "geometry",
        ]
        m_wgs = missed[[c for c in cols if c in missed.columns]].to_crs("EPSG:4326")
        for c in ("latent_demand_score", "latent_commute_3mi", "obs_allspeed", "effective_speed_mph"):
            if c in m_wgs.columns:
                m_wgs[c] = m_wgs[c].round(1)
        fg_art = folium.FeatureGroup(name="Type 3/4: Missed High-Stress Arterials (High Latent Demand)", show=True)
        folium.GeoJson(
            m_wgs,
            style_function=lambda feat: {
                "color": "#dc2626" if (feat["properties"].get("is_hin_combined") or (feat["properties"].get("vz_total_ksi") or 0) >= 2) else "#f97316",
                "weight": 4.2 if (feat["properties"].get("latent_demand_score") or 0) >= 60 else 2.8,
                "opacity": 0.85,
            },
            tooltip=folium.GeoJsonTooltip(
                fields=["street", "agency", "council_district", "effective_speed_mph", "obs_allspeed", "latent_demand_score", "vz_total_ksi", "is_hin_combined"],
                aliases=["Street:", "Agency:", "District:", "Posted mph:", "Observed mph:", "Latent Demand Score:", "Vision Zero KSI:", "On HIN:"],
            ),
        ).add_to(fg_art)
        fg_art.add_to(m)

    # 4. Module 2: Small High-Leverage Gaps Remaining After Plan (Graph B)
    gaps_b_path = out_dir / "island_gaps_remaining_after_plan.parquet"
    if gaps_b_path.exists():
        gb = gpd.read_parquet(gaps_b_path).head(top_gaps_b).to_crs("EPSG:4326")
        if len(gb):
            for c in ("length_m", "smaller_island_activity", "unlock_score_per_100m"):
                if c in gb.columns:
                    gb[c] = gb[c].round(0)
            fg_gb = folium.FeatureGroup(name="Type 2: Small Island-Bridging Gaps (Still Unplanned)", show=True)
            folium.GeoJson(
                gb[
                    [
                        "rank",
                        "street_name",
                        "maintenance_agency",
                        "council_district",
                        "length_m",
                        "effective_speed_mph",
                        "smaller_island_activity",
                        "unlock_score_per_100m",
                        "geometry",
                    ]
                ],
                style_function=lambda _: {"color": "#9333ea", "weight": 5.0, "opacity": 0.9},
                tooltip=folium.GeoJsonTooltip(
                    fields=["rank", "street_name", "maintenance_agency", "length_m", "effective_speed_mph", "smaller_island_activity"],
                    aliases=["Rank:", "Street:", "Agency:", "Gap Length (m):", "Speed (mph):", "Isolated Pop+Jobs:"],
                ),
            ).add_to(fg_gb)
            fg_gb.add_to(m)

    # 5. Module 1: Physical Barrier Crossing Hotspots (Creeks, Rail, Highways, Dead-Ends)
    hot_path = out_dir / "barrier_crossing_hotspots.parquet"
    if hot_path.exists():
        hot = gpd.read_parquet(hot_path).head(top_barriers).to_crs("EPSG:4326")
        if len(hot):
            for c in ("median_euclid_m", "median_dist_b_m", "median_ratio_b", "total_impact_score"):
                if c in hot.columns:
                    hot[c] = hot[c].round(1)
            fg_hot = folium.FeatureGroup(name="Type 1: Physical Barrier Crossings (Creeks/Rail/Hwy)", show=True)
            folium.GeoJson(
                hot[
                    [
                        "rank",
                        "primary_barrier",
                        "barrier_mechanism",
                        "is_planning_blind_spot",
                        "nearby_planned_trail_name",
                        "council_district",
                        "median_euclid_m",
                        "median_dist_b_m",
                        "median_ratio_b",
                        "n_severed_pairs",
                        "geometry",
                    ]
                ],
                style_function=lambda feat: {
                    "color": "#0284c7" if feat["properties"].get("is_planning_blind_spot") else "#06b6d4",
                    "weight": 4.0,
                    "dashArray": "6 4" if feat["properties"].get("barrier_mechanism") == "physical_no_connection" else None,
                    "opacity": 0.9,
                },
                tooltip=folium.GeoJsonTooltip(
                    fields=["rank", "primary_barrier", "barrier_mechanism", "is_planning_blind_spot", "council_district", "median_euclid_m", "median_dist_b_m", "median_ratio_b"],
                    aliases=["Rank:", "Barrier:", "Mechanism:", "Planning Blind Spot:", "District:", "Straight-line (m):", "Planned Bike Detour (m):", "Detour Ratio:"],
                ),
            ).add_to(fg_hot)
            fg_hot.add_to(m)

    # Legend overlay
    legend_html = """
    <div style="position: fixed; bottom: 24px; left: 24px; z-index: 9999; background: rgba(255,255,255,0.95);
                padding: 12px 14px; border-radius: 8px; box-shadow: 0 2px 10px rgba(0,0,0,0.18);
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; font-size: 12px; max-width: 300px;">
      <div style="font-weight: 700; margin-bottom: 6px; font-size: 13px;">Austin Bike Network — Missing Links (Open Data)</div>
      <div style="margin: 3px 0;"><span style="display:inline-block;width:14px;height:3px;border-top:3px dashed #0284c7;vertical-align:middle;margin-right:6px;"></span><b>Type 1:</b> Physical Barrier Crossings (Creeks/Rail/Hwy)</div>
      <div style="margin: 3px 0;"><span style="display:inline-block;width:14px;height:4px;background:#9333ea;vertical-align:middle;margin-right:6px;"></span><b>Type 2:</b> Small Island-Bridging Gaps (Unplanned)</div>
      <div style="margin: 3px 0;"><span style="display:inline-block;width:14px;height:4px;background:#f97316;vertical-align:middle;margin-right:6px;"></span><b>Type 3:</b> Off-Limits Arterials (High Latent Demand)</div>
      <div style="margin: 3px 0;"><span style="display:inline-block;width:14px;height:4px;background:#dc2626;vertical-align:middle;margin-right:6px;"></span><b>Type 4:</b> High Latent Demand + Vision Zero HIN/KSI</div>
      <div style="margin: 3px 0;"><span style="display:inline-block;width:14px;height:3px;background:#16a34a;vertical-align:middle;margin-right:6px;"></span>Planned AAA Network (toggle in layer control)</div>
    </div>
    """
    m.get_root().html.add_child(folium.Element(legend_html))
    folium.LayerControl(collapsed=False).add_to(m)

    out_html.parent.mkdir(parents=True, exist_ok=True)
    m.save(str(out_html))
    print(f"  [saved] Interactive explorer map: {out_html}")
    return out_html
