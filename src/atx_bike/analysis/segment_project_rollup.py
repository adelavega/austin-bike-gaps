"""City AAA projects summarized by the ~3-block street segments they cover.

The project table used to score each city project as a whole (corridor-wide maxima and sums, islands
touched anywhere along it), which favoured long projects. Here a project is described only through its
high-stress street segments, which are scored one by one in ``segment_grid_scorer``:

  * ``avg_segment_score``: the mean score of its segments. A long project does not score higher for being
    long, and a project that is half easy streets scores lower than one that is all gaps.
  * ``n_top_15pct`` / ``n_top_100``: how many of its segments are among the city's highest ranked.
  * ``best_segment``: the segment to start with.

Projects with no high-stress street segment (trails, calm-street routes, crossings) are not in the table.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from atx_bike.config import StudyConfig

TOP_SHARE = 0.15


def build_project_rollup(cfg: StudyConfig) -> Path:
    """Write ``segment_grid/aaa_projects_by_segment.csv``: one row per city project that has scored segments."""
    seg_dir = cfg.outputs_dir / "segment_grid"
    seg = pd.read_parquet(seg_dir / "austin_street_segments_scored.parquet")
    seg = pd.DataFrame(seg.drop(columns=["geometry"]))
    n_top = int(round(TOP_SHARE * len(seg)))
    seg["project_name"] = seg["project_name"].fillna("").astype(str)
    has = seg[seg["project_name"] != ""].copy()
    has["in_top_100"] = has["bike_first_prop_rank"] <= 100
    has["in_top_15pct"] = has["bike_first_prop_rank"] <= n_top
    has["no_bypass"] = has["score_no_alternative"] >= 99.95
    has["no_bypass_ride"] = has["score_no_alternative_ride"] >= 99.95

    def _mode(s: pd.Series):
        m = s.dropna().mode()
        return m.iloc[0] if len(m) else np.nan

    # Best segment per project; ties on rank go to the higher unweighted rank, then the lower segment id
    best = (
        has.sort_values(["bike_first_prop_rank", "bike_first_main_rank", "segment_id"])
        .groupby("project_name").head(1).set_index("project_name")
    )
    out = has.groupby("project_name").agg(
        council_district=("council_district", _mode),
        plan_status=("plan_status", _mode),
        n_segments=("segment_id", "count"),
        segment_miles=("corridor_miles", "sum"),
        avg_segment_score=("bike_first_prop_score", "mean"),
        avg_segment_score_unweighted=("bike_first_main_score", "mean"),
        n_top_100=("in_top_100", "sum"),
        n_top_15pct=("in_top_15pct", "sum"),
        n_no_bypass=("no_bypass", "sum"),
        n_no_bypass_longer_ride=("no_bypass_ride", "sum"),
        avg_area_multiplier=("propensity_multiplier", "mean"),
    )
    out["best_segment"] = best["segment_label"]
    out["best_segment_id"] = best["segment_id"]
    out["best_segment_rank"] = best["bike_first_prop_rank"].astype(int)
    out["best_segment_score"] = best["bike_first_prop_score"]

    # City project attributes (phase, length, May 2026 Scenario 3 score), where the tracker has them
    proj_pq = cfg.outputs_dir / "prioritization" / "unbuilt_aaa_projects_prioritized.parquet"
    if proj_pq.exists():
        proj = pd.read_parquet(proj_pq, columns=["project_name", "phase", "length_miles", "city_scenario3_score"])
        meta = proj.groupby("project_name").agg(
            city_phase=("phase", lambda s: " / ".join(sorted(set(s.astype(str))))),
            city_project_miles=("length_miles", "sum"),
            city_scenario3_score=("city_scenario3_score", "max"),
        )
        out = out.join(meta)
    else:
        out["city_phase"] = ""
        out["city_project_miles"] = np.nan
        out["city_scenario3_score"] = np.nan

    out = out.reset_index().sort_values(
        ["avg_segment_score", "best_segment_rank"], ascending=[False, True]
    ).reset_index(drop=True)
    out.insert(0, "project_rank", np.arange(1, len(out) + 1))
    for col, nd in (
        ("segment_miles", 2), ("avg_segment_score", 1), ("avg_segment_score_unweighted", 1),
        ("avg_area_multiplier", 2), ("best_segment_score", 1), ("city_project_miles", 2), ("city_scenario3_score", 1),
    ):
        out[col] = out[col].astype(float).round(nd)
    cols = [
        "project_rank", "project_name", "council_district", "plan_status", "city_phase",
        "n_segments", "segment_miles", "city_project_miles",
        "avg_segment_score", "avg_segment_score_unweighted", "avg_area_multiplier",
        "n_top_15pct", "n_top_100", "n_no_bypass", "n_no_bypass_longer_ride",
        "best_segment", "best_segment_id", "best_segment_rank", "best_segment_score",
        "city_scenario3_score",
    ]
    out = out[cols]
    out_csv = seg_dir / "aaa_projects_by_segment.csv"
    out.to_csv(out_csv, index=False)

    print(f"\n=== CITY AAA PROJECTS BY THEIR ~3-BLOCK SEGMENTS ({len(out)} projects with scored segments; top 15% = rank <= {n_top}) ===")
    show = ["project_rank", "project_name", "plan_status", "n_segments", "avg_segment_score", "n_top_15pct", "best_segment", "best_segment_rank", "city_scenario3_score"]
    print(out[show].head(20).to_string(index=False))
    print(f"  [saved] {out_csv}")
    return out_csv
