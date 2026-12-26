"""Per-Council-District (Austin 10-1) scorecard summarizing missing links, safety, and TxDOT share for BAC advocacy."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from atx_bike.config import StudyConfig


def build_council_district_scorecard(cfg: StudyConfig) -> Path:
    """Aggregate network stress, planned upgrades, missing links, and Vision Zero KSI by Council District 1-10."""
    ml_dir = cfg.outputs_dir / "missing_links"
    # The full plan here is the same one the stage benchmarks use: funded, planned and City-tracked projects together
    master = gpd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet")
    hot = pd.read_csv(ml_dir / "barrier_crossing_hotspots.csv")
    gaps_b = pd.read_csv(ml_dir / "island_gaps_remaining_after_plan.csv")

    fp = master[master["in_austin_fp"] & master["is_traversable_ideal"]].copy()
    fp["len_miles"] = fp["length_m"] / 1609.344
    fp["is_txdot"] = (
        fp["ctn_maintenance_agency"].fillna("").astype(str).str.contains("TXDOT", case=False)
        | fp["txdot_hwy"].notna()
    )
    fp["is_hs_existing"] = fp["lts_built_today"] >= 3
    fp["is_hs_planned"] = fp["lts_full_plan"] >= 3
    fp["is_unplanned_missed_arterial"] = fp["is_hs_existing"] & fp["is_hs_planned"] & (fp["latent_demand_score"] >= 15.0)

    rows = []
    districts = sorted([d for d in fp["council_district"].dropna().unique()], key=lambda x: int(float(x)))
    for d in districts:
        sub = fp[fp["council_district"] == d]
        hs_ex = sub[sub["is_hs_existing"]]
        hs_unpl = sub[sub["is_hs_existing"] & sub["is_hs_planned"]]
        missed = sub[sub["is_unplanned_missed_arterial"]]

        hot_d = hot[hot["council_district"] == d]
        hot_blind = hot_d[hot_d["is_planning_blind_spot"] == True]
        gaps_d = gaps_b[gaps_b["council_district"] == d]

        hs_ex_mi = float(hs_ex["len_miles"].sum())
        hs_unpl_mi = float(hs_unpl["len_miles"].sum())
        rows.append(
            {
                "district": int(float(d)),
                "total_street_trail_mi": round(float(sub["len_miles"].sum()), 1),
                "existing_hs_mi": round(hs_ex_mi, 1),
                "planned_aaa_upgrade_mi": round(hs_ex_mi - hs_unpl_mi, 1),
                "pct_hs_fixed_by_plan": round(100.0 * (hs_ex_mi - hs_unpl_mi) / max(hs_ex_mi, 0.1), 1),
                "unplanned_hs_mi": round(hs_unpl_mi, 1),
                "unplanned_hs_pct_txdot": round(
                    100.0 * float(hs_unpl.loc[hs_unpl["is_txdot"], "len_miles"].sum()) / max(hs_unpl_mi, 0.1), 1
                ),
                "missed_high_demand_arterial_mi": round(float(missed["len_miles"].sum()), 1),
                "unplanned_hs_vz_ksi": int(hs_unpl["vz_total_ksi"].sum()),
                "unplanned_hs_ped_bike_ksi": int((hs_unpl["vz_ped_ksi"] + hs_unpl["vz_bike_micro_ksi"]).sum()),
                "barrier_hotspots_total": int(len(hot_d)),
                "barrier_blind_spots": int(len(hot_blind)),
                "remaining_small_island_gaps": int(len(gaps_d)),
                "mean_zero_veh_pct": round(100.0 * float(sub["zero_veh_share"].mean()), 1) if sub["zero_veh_share"].notna().any() else np.nan,
            }
        )

    out_df = pd.DataFrame(rows)
    out_csv = ml_dir / "council_district_scorecard.csv"
    out_df.to_csv(out_csv, index=False)
    print("\n=== Austin 10-1 Council District Missing-Link Scorecard ===")
    print(out_df.to_string(index=False))
    print(f"  [saved] {out_csv}")
    return out_csv
