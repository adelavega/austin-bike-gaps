#!/usr/bin/env python3
"""Refresh the data embedded in the public site from the latest segment scores.

Run after ``12_run_segment_grid_scoring.py``. It rewrites, in place:
  - docs/map.html        the per-segment statistics inside ``MAP_DATA`` (geometry and base layers untouched)
  - docs/dashboard.html  ``SEG_DATA``: every scored segment plus the city projects summarized by segment
  - docs/evaluation.html ``SCATTER_DATA``: unfunded city projects, average segment score against the city's score
  - docs/data/           the segment CSV, the top-300 GeoJSON and the project-by-segment CSV

Page text that quotes specific numbers (overview, evaluation, README) is not touched.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SEG_DIR = ROOT / "data" / "outputs" / "segment_grid"
STATUS_CODE = {
    "Not in Bike Plan": 0,
    "In Bike Plan (Not on AAA List)": 1,
    "Unfunded AAA Priority": 2,
    "Active / In Design": 3,
    "Under Construction": 4,
}


def _replace_const_line(path: Path, name: str, payload: dict) -> None:
    """Replace the single line ``const <name> = {...};`` in an HTML file."""
    lines = path.read_text(encoding="utf-8").split("\n")
    hits = [i for i, ln in enumerate(lines) if ln.lstrip().startswith(f"const {name} = ")]
    if len(hits) != 1:
        raise SystemExit(f"{path.name}: expected exactly one 'const {name} = ' line, found {len(hits)}")
    i = hits[0]
    indent = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
    lines[i] = f"{indent}const {name} = " + json.dumps(payload, separators=(",", ":")) + ";"
    path.write_text("\n".join(lines), encoding="utf-8")


def refresh_map(seg: pd.DataFrame) -> int:
    path = DOCS / "map.html"
    lines = path.read_text(encoding="utf-8").split("\n")
    idx = next(i for i, ln in enumerate(lines) if ln.startswith("const MAP_DATA = "))
    data = json.loads(lines[idx][len("const MAP_DATA = "):].rstrip().rstrip(";"))
    d = seg.set_index("segment_id")
    if len(data["segs"]) != len(d):
        raise SystemExit("docs/map.html holds a different set of segments; its geometry needs rebuilding first")
    changed = 0
    for row in data["segs"]:
        r = d.loc[row[0]]
        new = [
            STATUS_CODE[str(r["plan_status"])],
            int(r["main_rank"]), int(r["propensity_rank"]), int(r["bike_first_prop_rank"]),
            round(float(r["score_no_alternative"]), 1), round(float(r["score_connectivity"]), 1), round(float(r["score_demand"]), 1),
            round(float(r["score_safety_bikeped"]), 1), round(float(r["score_safety_all"]), 1), round(float(r["score_equity"]), 1),
            round(float(r["area_cycling_propensity"]), 1), round(float(r["propensity_multiplier"]), 3),
            round(float(r["alt_detour_ratio"]), 2), int(r["alt_extra_m"]),
            int(r["islands_bridged_today"]), int(round(float(r["unlocked_pop_jobs_today"]))), int(round(float(r["blocked_commute_3mi"]))),
            int(r["vz_ksi"]), int(r["ped_bike_ksi"]),
            int(round(float(r["posted_mph"]))) if pd.notna(r["posted_mph"]) else 35,
            1 if bool(r["any_hin"]) else 0, 1 if bool(r["is_txdot"]) else 0,
        ]
        ride = [round(float(r["score_no_alternative_ride"]), 1), int(r["ride_extra_m"])]
        if row[4:26] != new or row[31:] != ride:
            changed += 1
        row[4:26] = new
        del row[31:]
        row += ride
    lines[idx] = "const MAP_DATA = " + json.dumps(data, separators=(",", ":")) + ";"
    path.write_text("\n".join(lines), encoding="utf-8")
    return changed


def refresh_dashboard(seg: pd.DataFrame, proj: pd.DataFrame) -> None:
    s = seg.sort_values(["bike_first_prop_rank", "segment_id"])
    segs = [
        [
            r.segment_id, str(r.segment_label), int(r.council_district) if pd.notna(r.council_district) else 0,
            STATUS_CODE[str(r.plan_status)], round(float(r.corridor_miles), 2),
            int(r.bike_first_prop_rank), int(r.bike_first_main_rank),
            round(float(r.bike_first_prop_score), 1), round(float(r.bike_first_main_score), 1),
            round(float(r.area_cycling_propensity), 1), int(r.alt_extra_m), int(r.ride_extra_m),
            int(round(float(r.score_demand))), int(round(float(r.score_connectivity))),
            str(r.project_name) if isinstance(r.project_name, str) else "",
        ]
        for r in s.itertuples()
    ]
    projects = [
        [
            int(r.project_rank), str(r.project_name), int(r.council_district) if pd.notna(r.council_district) else 0,
            STATUS_CODE[str(r.plan_status)], int(r.n_segments), round(float(r.segment_miles), 1),
            round(float(r.avg_segment_score), 1), round(float(r.avg_segment_score_unweighted), 1),
            int(r.n_top_15pct), int(r.n_top_100), str(r.best_segment), int(r.best_segment_rank),
            round(float(r.city_scenario3_score), 1) if pd.notna(r.city_scenario3_score) else None,
        ]
        for r in proj.itertuples()
    ]
    payload = {"n": len(seg), "topN": int(round(0.15 * len(seg))), "segs": segs, "projects": projects}
    _replace_const_line(DOCS / "dashboard.html", "SEG_DATA", payload)


def refresh_evaluation(proj: pd.DataFrame) -> int:
    """Scatter of unfunded AAA projects: the city's Scenario 3 score against the average score of their segments."""
    u = proj[(proj["plan_status"] == "Unfunded AAA Priority") & proj["city_scenario3_score"].notna()].copy()
    our_q75 = u["avg_segment_score"].quantile(0.75)
    city_q75, city_med = u["city_scenario3_score"].quantile(0.75), u["city_scenario3_score"].quantile(0.5)
    top_here = u["avg_segment_score"] >= our_q75
    # 1 = top quarter in both, 2 = top quarter here but bottom half of the city's scores, 0 = the rest
    u["tag"] = 0
    u.loc[top_here & (u["city_scenario3_score"] >= city_q75), "tag"] = 1
    u.loc[top_here & (u["city_scenario3_score"] < city_med), "tag"] = 2
    pts = [
        [
            round(float(r.city_scenario3_score), 1), round(float(r.avg_segment_score), 1),
            round(float(r.avg_segment_score_unweighted), 1), str(r.project_name)[:60],
            int(r.council_district) if pd.notna(r.council_district) else 0, int(r.tag), int(r.n_segments),
        ]
        for r in u.itertuples()
    ]
    payload = {
        "r_prop": round(float(u["avg_segment_score"].corr(u["city_scenario3_score"], method="spearman")), 3),
        "r_main": round(float(u["avg_segment_score_unweighted"].corr(u["city_scenario3_score"], method="spearman")), 3),
        "pts": pts,
    }
    _replace_const_line(DOCS / "evaluation.html", "SCATTER_DATA", payload)
    return len(pts)


def main() -> None:
    seg = pd.DataFrame(pd.read_parquet(SEG_DIR / "austin_street_segments_scored.parquet").drop(columns=["geometry"]))
    proj = pd.read_csv(SEG_DIR / "aaa_projects_by_segment.csv")
    changed = refresh_map(seg)
    print(f"[site] docs/map.html: {len(seg):,} segments refreshed ({changed:,} changed)")
    refresh_dashboard(seg, proj)
    print(f"[site] docs/dashboard.html: {len(seg):,} segments and {len(proj):,} city projects embedded")
    n_scatter = refresh_evaluation(proj)
    print(f"[site] docs/evaluation.html: {n_scatter:,} unfunded city projects in the comparison with the city's scores")
    exports = [
        SEG_DIR / "austin_street_segments_scored.csv",
        SEG_DIR / "aaa_projects_by_segment.csv",
        ROOT / "data" / "outputs" / "public_map" / "austin_street_segments_top300.geojson",
    ]
    for src in exports:
        shutil.copy2(src, DOCS / "data" / src.name)
    print(f"[site] docs/data: copied {', '.join(p.name for p in exports)}")


if __name__ == "__main__":
    main()
