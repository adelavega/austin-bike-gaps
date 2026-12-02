"""Strava Metro loader & OSM conflation helper (ready for when Strava Metro exports are staged)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import duckdb
import geopandas as gpd
import pandas as pd


def discover_strava_metro_files(strava_dir: Path) -> dict[str, list[Path]]:
    """Scan data/raw/strava_metro/ for Strava Metro zip archives, shapefiles/GeoJSONs, and CSV rollups."""
    if not strava_dir.exists():
        return {"zips": [], "geometries": [], "csvs": []}
    return {
        "zips": sorted(strava_dir.rglob("*.zip")),
        "geometries": sorted(
            [p for p in strava_dir.rglob("*") if p.suffix.lower() in {".shp", ".geojson", ".gpkg", ".parquet"}]
        ),
        "csvs": sorted(strava_dir.rglob("*.csv")),
    }


def load_strava_edge_rollup(
    edge_geom_path: Path,
    rollup_csv_paths: list[Path],
    *,
    out_path: Path | None = None,
) -> gpd.GeoDataFrame:
    """Aggregate one or more Strava Metro edge activity CSVs and join to edge geometries.

    Standard Strava Metro edge rollups contain ``edge_uid`` (CSV) and ``edgeUID`` / ``osmId``
    (shapefile/GeoJSON). Column names are normalized flexibly across Metro export versions.
    """
    con = duckdb.connect()
    csv_glob = [p.as_posix() for p in rollup_csv_paths]
    cols = [
        row[0]
        for row in con.execute(
            f"DESCRIBE SELECT * FROM read_csv({csv_glob}, union_by_name=true, auto_detect=true)"
        ).fetchall()
    ]
    lower_map = {c.lower(): c for c in cols}

    uid_col = lower_map.get("edge_uid") or lower_map.get("edgeuid")
    if not uid_col:
        raise ValueError(f"Could not find edge_uid column in Strava CSVs. Found: {cols}")

    metric_candidates = [
        "total_trip_count",
        "forward_trip_count",
        "reverse_trip_count",
        "commute_trip_count",
        "leisure_trip_count",
        "forward_people_count",
        "reverse_people_count",
        "ride_count",
    ]
    agg_exprs = [
        f'SUM(COALESCE(TRY_CAST("{lower_map[m]}" AS BIGINT), 0)) AS {m}'
        for m in metric_candidates
        if m in lower_map
    ]
    if not agg_exprs:
        raise ValueError(f"No recognized Strava trip count columns found. Columns: {cols}")

    agg_df = con.execute(
        f"""
        SELECT
            CAST("{uid_col}" AS BIGINT) AS edge_uid,
            COUNT(*) AS n_periods,
            {", ".join(agg_exprs)}
        FROM read_csv({csv_glob}, union_by_name=true, auto_detect=true)
        GROUP BY 1
        """
    ).df()
    con.close()

    gdf = gpd.read_file(edge_geom_path)
    geom_uid = next((c for c in gdf.columns if c.lower() in {"edgeuid", "edge_uid"}), None)
    if geom_uid is None:
        raise ValueError(f"Could not find edgeUID in {edge_geom_path.name}. Columns: {list(gdf.columns)}")

    gdf = gdf.rename(columns={geom_uid: "edge_uid"})
    gdf["edge_uid"] = pd.to_numeric(gdf["edge_uid"], errors="coerce").astype("Int64")

    osm_col = next((c for c in gdf.columns if c.lower() in {"osmid", "osm_id", "osm_reference_id"}), None)
    if osm_col and osm_col != "osm_id":
        gdf = gdf.rename(columns={osm_col: "osm_id"})

    merged = gdf.merge(agg_df, on="edge_uid", how="left")
    if merged.crs is None:
        merged = merged.set_crs("EPSG:4326")
    else:
        merged = merged.to_crs("EPSG:4326")

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        merged.to_parquet(out_path, index=False)

    return merged
