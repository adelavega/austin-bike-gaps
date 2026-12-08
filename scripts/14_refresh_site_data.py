#!/usr/bin/env python3
"""Refresh the data embedded in the public site from the latest segment and ride-role outputs.

Run after ``12_run_segment_grid_scoring.py`` (and ``15_run_ride_roles.py`` when refreshing ``ride-roles.html``).
Rewrites, in place:
  - docs/map.html        per-segment statistics and project metadata inside ``MAP_DATA`` (adopting rebuilt
                         geometry from ``data/outputs/public_map/canvas_map_payload.js`` when segment IDs change)
  - docs/dashboard.html  ``SEG_DATA``: every scored segment plus corridor-specific city projects summarized by segment
  - docs/evaluation.html ``SCATTER_DATA``: unfunded corridor projects, mile-weighted average segment score vs. city score
  - docs/ride-roles.html ``ROLE_DATA``: long-ride and local scores per segment, completed projects, base map layers
  - docs/data/           refreshed segment, project-by-segment, top-300 GeoJSON, and ride-role CSVs

Verifies inline JavaScript syntax with ``node --check`` on every modified HTML page.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SEG_DIR = ROOT / "data" / "outputs" / "segment_grid"
PUB_MAP_DIR = ROOT / "data" / "outputs" / "public_map"
ROLE_DIR = ROOT / "data" / "outputs" / "ride_roles"
STATUS_CODE = {
    "Not in Bike Plan": 0,
    "In Bike Plan (Not on AAA List)": 1,
    "Unfunded AAA Priority": 2,
    "Active / In Design": 3,
    "Under Construction": 4,
}


def verify_inline_js(path: Path) -> None:
    """Syntax-check all inline ``<script>`` blocks in an HTML file using ``node --check``."""
    html = path.read_text(encoding="utf-8")
    scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.S)
    if not scripts:
        return
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
        tf.write("\n;\n".join(scripts))
        tmp_js = Path(tf.name)
    try:
        res = subprocess.run(["node", "--check", str(tmp_js)], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"JS syntax check failed for {path.name}: {res.stderr}")
    finally:
        tmp_js.unlink(missing_ok=True)


def _replace_const_line(path: Path, name: str, payload: dict) -> None:
    """Replace the single line ``const <name> = {...};`` in an HTML file and verify JS syntax."""
    lines = path.read_text(encoding="utf-8").split("\n")
    hits = [i for i, ln in enumerate(lines) if ln.lstrip().startswith(f"const {name} = ")]
    if len(hits) != 1:
        raise SystemExit(f"{path.name}: expected exactly one 'const {name} = ' line, found {len(hits)}")
    i = hits[0]
    indent = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
    lines[i] = f"{indent}const {name} = " + json.dumps(payload, separators=(",", ":")) + ";"
    path.write_text("\n".join(lines), encoding="utf-8")
    verify_inline_js(path)


def refresh_map(seg: pd.DataFrame) -> int:
    path = DOCS / "map.html"
    lines = path.read_text(encoding="utf-8").split("\n")
    idx = next(i for i, ln in enumerate(lines) if ln.lstrip().startswith("const MAP_DATA = "))
    raw_line = lines[idx].lstrip()
    data = json.loads(raw_line[len("const MAP_DATA = "):].rstrip().rstrip(";"))
    d = seg.set_index("segment_id")

    existing_ids = [row[0] for row in data["segs"]]
    if len(existing_ids) != len(d) or set(existing_ids) != set(d.index):
        payload_js = PUB_MAP_DIR / "canvas_map_payload.js"
        if payload_js.exists():
            fresh_txt = payload_js.read_text(encoding="utf-8").strip()
            fresh_data = json.loads(fresh_txt[len("const MAP_DATA = "):].rstrip().rstrip(";"))
            if {row[0] for row in fresh_data["segs"]} == set(d.index):
                data = fresh_data
            else:
                raise SystemExit(
                    "docs/map.html and canvas_map_payload.js hold a different set of segments; "
                    "run scripts/11_build_interactive_map.py first"
                )
        else:
            raise SystemExit(
                "docs/map.html holds a different set of segments; "
                "run scripts/11_build_interactive_map.py first to rebuild geometry"
            )

    changed = 0
    for row in data["segs"]:
        r = d.loc[row[0]]
        new_stats = [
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
        meta_tail = [
            str(r["project_name"])[:48] if pd.notna(r["project_name"]) else "",
            str(r["rec_facility"])[:32] if pd.notna(r["rec_facility"]) else "",
            round(float(r["score_no_alternative_ride"]), 1),
            int(r["ride_extra_m"]),
        ]
        if row[4:26] != new_stats or row[29:33] != meta_tail:
            changed += 1
        row[4:26] = new_stats
        del row[29:]
        row.extend(meta_tail)

    indent = lines[idx][: len(lines[idx]) - len(lines[idx].lstrip())]
    lines[idx] = f"{indent}const MAP_DATA = " + json.dumps(data, separators=(",", ":")) + ";"
    path.write_text("\n".join(lines), encoding="utf-8")
    verify_inline_js(path)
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
    """Scatter of unfunded AAA corridor projects: city Scenario 3 score against mile-weighted average segment score."""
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


def refresh_ride_roles() -> tuple[int, int] | None:
    """Embed the ride-role analysis in docs/ride-roles.html, drawn on the street map's own base layers."""
    payload_path = ROLE_DIR / "site_payload.json"
    if not payload_path.exists():
        return None
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    lines = (DOCS / "map.html").read_text(encoding="utf-8").split("\n")
    idx = next(i for i, ln in enumerate(lines) if ln.lstrip().startswith("const MAP_DATA = "))
    base = json.loads(lines[idx].lstrip()[len("const MAP_DATA = "):].rstrip().rstrip(";"))
    geom = {row[0]: row for row in base["segs"]}
    missing = [r[0] for r in payload["segs"] if r[0] not in geom]
    if missing:
        raise SystemExit(f"docs/map.html has no geometry for {len(missing)} segments; rebuild the map first")
    # id, label, district, miles, status, center x, center y, lines, then the ride-role columns
    segs = [geom[r[0]][:5] + [geom[r[0]][26], geom[r[0]][27], geom[r[0]][28]] + r[1:] for r in payload["segs"]]
    data = {k: base[k] for k in ["meta", "districts", "parks", "lakes", "creeks", "s5", "s4", "s3", "s2", "s1", "lm"]}
    data.update({"cuts": payload["cuts"], "trips": payload["trips"], "segs": segs, "done": payload["done"]})
    _replace_const_line(DOCS / "ride-roles.html", "ROLE_DATA", data)
    (DOCS / "data").mkdir(parents=True, exist_ok=True)
    for name in ["segment_ride_roles.csv", "completed_project_ride_roles.csv"]:
        shutil.copy2(ROLE_DIR / name, DOCS / "data" / name)
    return len(segs), len(payload["done"])


def main() -> None:
    (DOCS / "data").mkdir(parents=True, exist_ok=True)
    seg = pd.DataFrame(pd.read_parquet(SEG_DIR / "austin_street_segments_scored.parquet").drop(columns=["geometry"]))
    proj = pd.read_csv(SEG_DIR / "aaa_projects_by_segment.csv")
    changed = refresh_map(seg)
    print(f"[site] docs/map.html: {len(seg):,} segments refreshed ({changed:,} changed)")
    refresh_dashboard(seg, proj)
    print(f"[site] docs/dashboard.html: {len(seg):,} segments and {len(proj):,} corridor projects embedded")
    n_scatter = refresh_evaluation(proj)
    print(f"[site] docs/evaluation.html: {n_scatter:,} unfunded corridor projects in the comparison with the city's scores")
    exports = [
        SEG_DIR / "austin_street_segments_scored.csv",
        SEG_DIR / "aaa_projects_by_segment.csv",
        PUB_MAP_DIR / "austin_street_segments_top300.geojson",
    ]
    for src in exports:
        if src.exists():
            shutil.copy2(src, DOCS / "data" / src.name)
    print(f"[site] docs/data: copied {', '.join(p.name for p in exports if p.exists())}")
    roles = refresh_ride_roles()
    if roles is None:
        print("[site] docs/ride-roles.html: skipped (run scripts/15_run_ride_roles.py first)")
    else:
        print(f"[site] docs/ride-roles.html: {roles[0]:,} segments and {roles[1]:,} completed projects embedded")


if __name__ == "__main__":
    main()
