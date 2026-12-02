#!/usr/bin/env python3
"""Audit all downloaded open datasets: row counts, schemas, CRS, bounds, and key value distributions."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyarrow.parquet as pq

from atx_bike.config import load_config


def is_geoparquet(path: Path) -> bool:
    schema = pq.read_schema(path)
    return schema.metadata is not None and b"geo" in schema.metadata


def summarize_file(path: Path, root: Path) -> dict:
    rel = path.relative_to(root).as_posix()
    size_mb = path.stat().st_size / (1024 * 1024)
    if is_geoparquet(path):
        gdf = gpd.read_parquet(path)
        geom_types = gdf.geometry.geom_type.value_counts(dropna=True).to_dict() if len(gdf) else {}
        crs_str = str(gdf.crs) if gdf.crs else "None"
        bounds = tuple(round(float(x), 4) for x in gdf.total_bounds) if len(gdf) and not gdf.geometry.isna().all() else None
        return {
            "file": rel,
            "kind": "GeoParquet",
            "rows": len(gdf),
            "cols": len(gdf.columns),
            "size_mb": round(size_mb, 2),
            "crs": crs_str,
            "geom_types": geom_types,
            "bounds": bounds,
        }
    df = pd.read_parquet(path)
    return {
        "file": rel,
        "kind": "Parquet",
        "rows": len(df),
        "cols": len(df.columns),
        "size_mb": round(size_mb, 2),
        "crs": "-",
        "geom_types": {},
        "bounds": None,
    }


def main() -> None:
    cfg = load_config()
    files = sorted(cfg.raw_dir.rglob("*.parquet"))
    if not files:
        print("No parquet files found in data/raw. Run scripts/01_download_open_data.py first.")
        return

    lines: list[str] = ["# Austin Bicycle Network — Open Data Audit\n"]
    lines.append(f"Study Area BBox (EPSG:4326): `{cfg.bbox}` | Metric CRS: `{cfg.metric_crs}`\n")
    lines.append("## 1. Dataset Inventory\n")
    lines.append("| Dataset | Type | Rows | Cols | Size (MB) | Geometry Types |")
    lines.append("|---|---|---:|---:|---:|---|")

    for path in files:
        info = summarize_file(path, cfg.raw_dir)
        gt = ", ".join(f"{k}:{v:,}" for k, v in info["geom_types"].items()) if info["geom_types"] else "-"
        lines.append(
            f"| `{info['file']}` | {info['kind']} | {info['rows']:,} | {info['cols']} | {info['size_mb']:.2f} | {gt} |"
        )

    # Deep-dive highlights on key bike/street/safety layers
    lines.append("\n## 2. Key Categorical Distributions & Sanity Checks\n")

    bf_path = cfg.raw_dir / "coa" / "bicycle_facilities.parquet"
    if bf_path.exists():
        bf = gpd.read_parquet(bf_path).to_crs(cfg.metric_crs)
        bf["len_miles"] = bf.geometry.length / 1609.344
        lines.append("### City of Austin `bicycle_facilities` (miles by status/type)")
        for col in ["BICYCLE_FACILITY", "REC_BICYCLE_FACILITY", "REC_BICYCLE_AAANETWORK", "BIKE_LEVEL_OF_COMFORT"]:
            if col in bf.columns:
                grp = bf.groupby(bf[col].fillna("(null)"), dropna=False)["len_miles"].agg(["count", "sum"]).sort_values("sum", ascending=False)
                lines.append(f"\n**`{col}`** (total {bf['len_miles'].sum():.1f} mi):")
                for idx, row in grp.head(15).iterrows():
                    lines.append(f"- `{idx}`: {int(row['count']):,} segs / {row['sum']:.1f} mi")

    ut_path = cfg.raw_dir / "coa" / "urban_trails.parquet"
    if ut_path.exists():
        ut = gpd.read_parquet(ut_path).to_crs(cfg.metric_crs)
        ut["len_miles"] = ut.geometry.length / 1609.344
        if "BUILD_STATUS" in ut.columns:
            lines.append("\n### City of Austin `urban_trails` (miles by `BUILD_STATUS`)")
            grp = ut.groupby(ut["BUILD_STATUS"].fillna("(null)"))["len_miles"].agg(["count", "sum"]).sort_values("sum", ascending=False)
            for idx, row in grp.iterrows():
                lines.append(f"- `{idx}`: {int(row['count']):,} segs / {row['sum']:.1f} mi")

    vz_path = cfg.raw_dir / "coa" / "vision_zero_crashes.parquet"
    if vz_path.exists():
        vz = gpd.read_parquet(vz_path)
        if "is_deleted" in vz.columns:
            vz = vz[vz["is_deleted"].astype(str).str.lower() != "true"]
        lines.append(f"\n### Austin Vision Zero Crashes (`vision_zero_crashes`, non-deleted: {len(vz):,})")
        for col in [
            "bicycle_death_count",
            "bicycle_serious_injury_count",
            "pedestrian_death_count",
            "pedestrian_serious_injury_count",
            "micromobility_death_count",
            "micromobility_serious_injury_count",
            "motor_vehicle_death_count",
            "motor_vehicle_serious_injury_count",
        ]:
            if col in vz.columns:
                val = pd.to_numeric(vz[col], errors="coerce").fillna(0).sum()
                lines.append(f"- `{col}`: {int(val):,}")

    osm_path = cfg.raw_dir / "osm" / "osm_ways_austin.parquet"
    if osm_path.exists():
        osm = gpd.read_parquet(osm_path)
        lines.append(f"\n### OpenStreetMap Ways (`osm_ways_austin`: {len(osm):,} ways)")
        top_hw = osm["highway"].value_counts().head(15)
        for k, v in top_hw.items():
            lines.append(f"- `highway={k}`: {v:,}")
        for tag in ["maxspeed", "lanes", "cycleway", "surface", "bridge"]:
            if tag in osm.columns:
                pct = 100.0 * osm[tag].notna().mean()
                lines.append(f"- tag coverage `{tag}`: {pct:.1f}%")

    tx_spd_path = cfg.raw_dir / "txdot" / "observed_speeds_2024.parquet"
    if tx_spd_path.exists():
        ts = gpd.read_parquet(tx_spd_path)
        lines.append(f"\n### TxDOT Observed Speeds 2024 (`observed_speeds_2024`: {len(ts):,} segments)")
        for col in ["ALLSPEED", "AMALLSPEED", "PMALLSPEED", "ALLREFSPEED"]:
            if col in ts.columns:
                s = pd.to_numeric(ts[col], errors="coerce").dropna()
                if len(s):
                    lines.append(f"- `{col}`: median {s.median():.1f} mph, p90 {s.quantile(0.9):.1f} mph (n={len(s):,})")

    lodes_od_path = cfg.raw_dir / "census" / f"lodes_od_{cfg.datasets['census']['lodes_year']}_austin.parquet"
    if lodes_od_path.exists():
        od = pd.read_parquet(lodes_od_path, columns=["total_jobs"])
        lines.append(
            f"\n### Census LEHD LODES8 ({cfg.datasets['census']['lodes_year']}): "
            f"{len(od):,} intra-metro block-to-block OD pairs representing {int(od['total_jobs'].sum()):,} commute jobs"
        )

    report_path = cfg.processed_dir / "data_audit.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report = "\n".join(lines) + "\n"
    report_path.write_text(report, encoding="utf-8")
    print(report)
    print(f"Saved audit report to {report_path}")


if __name__ == "__main__":
    main()
