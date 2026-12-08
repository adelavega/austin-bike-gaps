"""City AAA projects summarized by the ~3-block street segments they cover.

The project table used to score each city project as a whole (corridor-wide maxima and sums, islands
touched anywhere along it), which favored long projects. Here each corridor-specific city project is
described only through its high-stress street segments, which are scored one by one in ``segment_grid_scorer``:

  * ``avg_segment_score``: the corridor-mile-weighted mean score of its segments. A long project does not
    score higher for being long, a tiny tail stub does not carry the same weight as a full ~0.3-mile segment,
    and a project that is half easy streets scores lower than one that is all gaps.
  * ``n_top_15pct`` / ``n_top_100``: how many of its segments are among the city's highest ranked.
  * ``best_segment``: the segment to start with.

Citywide administrative catch-all buckets (e.g. ``ATXWBR ...`` network-wide batch entries, ``AAA Potential
Projects - 2014 Bike Plan``, ``Buffered to Protected Group ...``) and tiny ``< 0.10 mi`` cross-street overlap
stubs are excluded so only genuine corridor projects are compared on equal footing. Projects with no
high-stress street segment (off-street trails, calm-street routes, point crossings) are also not in the table.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from atx_bike.config import StudyConfig

TOP_SHARE = 0.15
MIN_PROJECT_SEGMENT_MILES = 0.10

# Administrative batch / umbrella buckets in the city tracker that bundle dozens of unrelated streets across Austin
UMBRELLA_PROJECT_RE = re.compile(
    r"(\bATXWBR\b|AAA Potential Projects\s*-\s*2014|Buffered to Protected Group)",
    flags=re.IGNORECASE,
)


def is_umbrella_project(name: str) -> bool:
    return bool(UMBRELLA_PROJECT_RE.search(str(name)))


def build_project_rollup(cfg: StudyConfig) -> Path:
    """Write ``segment_grid/aaa_projects_by_segment.csv``: one row per corridor-specific city project."""
    seg_dir = cfg.outputs_dir / "segment_grid"
    seg = pd.read_parquet(seg_dir / "austin_street_segments_scored.parquet")
    seg = pd.DataFrame(seg.drop(columns=["geometry"]))
    n_top = int(round(TOP_SHARE * len(seg)))
    seg["project_name"] = seg["project_name"].fillna("").astype(str)

    has = seg[(seg["project_name"] != "") & (~seg["project_name"].map(is_umbrella_project))].copy()
    has["in_top_100"] = has["bike_first_prop_rank"] <= 100
    has["in_top_15pct"] = has["bike_first_prop_rank"] <= n_top
    has["no_bypass"] = has["score_no_alternative"] >= 99.95
    has["no_bypass_ride"] = has["score_no_alternative_ride"] >= 99.95

    def _wmode(df: pd.DataFrame, col: str):
        s = df[[col, "corridor_miles"]].dropna(subset=[col])
        if len(s) == 0:
            return np.nan
        return s.groupby(col)["corridor_miles"].sum().sort_values(ascending=False).index[0]

    def _wavg(df: pd.DataFrame, col: str) -> float:
        w = df["corridor_miles"].to_numpy(dtype=np.float64)
        v = df[col].to_numpy(dtype=np.float64)
        return float(np.average(v, weights=w)) if w.sum() > 0 else float(v.mean())

    # Best segment per project; ties on rank go to the higher unweighted rank, then the lower segment id
    best = (
        has.sort_values(["bike_first_prop_rank", "bike_first_main_rank", "segment_id"])
        .groupby("project_name").head(1).set_index("project_name")
    )

    records = []
    for pname, grp in has.groupby("project_name", sort=False):
        seg_mi = float(grp["corridor_miles"].sum())
        if seg_mi < MIN_PROJECT_SEGMENT_MILES:
            continue
        b = best.loc[pname]
        records.append({
            "project_name": pname,
            "council_district": _wmode(grp, "council_district"),
            "plan_status": _wmode(grp, "plan_status"),
            "n_segments": int(len(grp)),
            "segment_miles": seg_mi,
            "avg_segment_score": _wavg(grp, "bike_first_prop_score"),
            "avg_segment_score_unweighted": _wavg(grp, "bike_first_main_score"),
            "n_top_100": int(grp["in_top_100"].sum()),
            "n_top_15pct": int(grp["in_top_15pct"].sum()),
            "n_no_bypass": int(grp["no_bypass"].sum()),
            "n_no_bypass_longer_ride": int(grp["no_bypass_ride"].sum()),
            "avg_area_multiplier": _wavg(grp, "propensity_multiplier"),
            "best_segment": b["segment_label"],
            "best_segment_id": b["segment_id"],
            "best_segment_rank": int(b["bike_first_prop_rank"]),
            "best_segment_score": float(b["bike_first_prop_score"]),
        })

    out = pd.DataFrame(records).set_index("project_name")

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

    print(
        f"\n=== CITY AAA CORRIDOR PROJECTS BY THEIR ~3-BLOCK SEGMENTS "
        f"({len(out)} projects >= {MIN_PROJECT_SEGMENT_MILES:.2f} mi, umbrella buckets excluded; top 15% = rank <= {n_top}) ==="
    )
    show = [
        "project_rank", "project_name", "plan_status", "n_segments", "segment_miles",
        "avg_segment_score", "n_top_15pct", "best_segment", "best_segment_rank", "city_scenario3_score",
    ]
    print(out[show].head(20).to_string(index=False))
    print(f"  [saved] {out_csv}")
    return out_csv
