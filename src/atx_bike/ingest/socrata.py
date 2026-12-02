"""City of Austin Socrata Open Data downloader saving Parquet / GeoParquet."""

from __future__ import annotations

import json
import time
from pathlib import Path

import geopandas as gpd
import httpx
import pandas as pd


def download_socrata_table(
    dataset_id: str,
    out_path: Path,
    *,
    base_url: str = "https://data.austintexas.gov/resource",
    where: str | None = None,
    page_size: int = 50_000,
    lon_col: str | None = None,
    lat_col: str | None = None,
    force: bool = False,
) -> Path:
    """Download a Socrata dataset via SODA pagination and save as Parquet or GeoParquet."""
    if out_path.exists() and not force:
        print(f"  [skip] {out_path.name} already exists")
        return out_path

    out_path.parent.mkdir(parents=True, exist_ok=True)
    url = f"{base_url}/{dataset_id}.json"

    rows: list[dict] = []
    offset = 0
    with httpx.Client(timeout=90.0) as client:
        while True:
            params: dict[str, str | int] = {
                "$limit": page_size,
                "$offset": offset,
                "$order": ":id",
            }
            if where:
                params["$where"] = where

            for attempt in range(4):
                try:
                    resp = client.get(url, params=params)
                    resp.raise_for_status()
                    batch = resp.json()
                    break
                except Exception:
                    if attempt == 3:
                        raise
                    time.sleep(2.0 * (attempt + 1))

            if not batch:
                break
            rows.extend(batch)
            print(f"  [socrata] {dataset_id}: fetched {len(rows):,} rows...")
            if len(batch) < page_size:
                break
            offset += page_size

    df = pd.DataFrame(rows)
    # Serialize nested JSON objects (like Socrata location/point dicts) cleanly
    for col in df.columns:
        if df[col].dtype == "object":
            if df[col].map(lambda v: isinstance(v, (dict, list))).any():
                df[col] = df[col].map(lambda v: json.dumps(v) if isinstance(v, (dict, list)) else v)

    if lon_col and lat_col and lon_col in df.columns and lat_col in df.columns:
        lon = pd.to_numeric(df[lon_col], errors="coerce")
        lat = pd.to_numeric(df[lat_col], errors="coerce")
        df[lon_col] = lon
        df[lat_col] = lat
        geom = gpd.points_from_xy(lon, lat, crs="EPSG:4326")
        gdf = gpd.GeoDataFrame(df, geometry=geom, crs="EPSG:4326")
        gdf.to_parquet(out_path, index=False)
        print(f"  [saved] {out_path} ({len(gdf):,} rows, GeoParquet)")
    else:
        df.to_parquet(out_path, index=False)
        print(f"  [saved] {out_path} ({len(df):,} rows, Parquet)")

    return out_path
