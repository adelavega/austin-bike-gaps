"""Paginated ArcGIS REST FeatureServer downloader saving directly to GeoParquet."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Iterable

import geopandas as gpd
import httpx
import pandas as pd


def _request_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    params: dict | None = None,
    data: dict | None = None,
    retries: int = 4,
) -> httpx.Response:
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            resp = client.request(method, url, params=params, data=data)
            resp.raise_for_status()
            return resp
        except Exception as err:
            last_err = err
            if attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"ArcGIS request failed after {retries} attempts: {url}") from last_err


def _chunks(items: list[int], size: int) -> Iterable[list[int]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def download_arcgis_layer(
    base_url: str,
    service: str,
    layer_id: int,
    out_path: Path,
    *,
    bbox: tuple[float, float, float, float] | None = None,
    out_fields: str = "*",
    where: str = "1=1",
    batch_size: int = 800,
    force: bool = False,
) -> Path:
    """Download an ArcGIS FeatureServer layer to GeoParquet using OBJECTID batching."""
    if out_path.exists() and not force:
        print(f"  [skip] {out_path.name} already exists")
        return out_path

    out_path.parent.mkdir(parents=True, exist_ok=True)
    query_url = f"{base_url}/{service}/FeatureServer/{layer_id}/query"

    id_params: dict[str, str] = {
        "where": where,
        "returnIdsOnly": "true",
        "f": "json",
    }
    if bbox is not None:
        west, south, east, north = bbox
        id_params.update(
            {
                "geometry": f"{west},{south},{east},{north}",
                "geometryType": "esriGeometryEnvelope",
                "inSR": "4326",
                "spatialRel": "esriSpatialRelIntersects",
            }
        )

    with httpx.Client(timeout=60.0) as client:
        id_resp = _request_with_retry(client, "POST", query_url, data=id_params).json()
        if "error" in id_resp:
            raise RuntimeError(f"ArcGIS error for {service}/{layer_id}: {id_resp['error']}")

        object_ids: list[int] = sorted(id_resp.get("objectIds") or [])
        print(f"  [arcgis] {service}/{layer_id}: {len(object_ids):,} features")

        if not object_ids:
            empty_gdf = gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")
            empty_gdf.to_parquet(out_path)
            return out_path

        frames: list[gpd.GeoDataFrame] = []
        total_batches = (len(object_ids) + batch_size - 1) // batch_size
        for batch_idx, batch in enumerate(_chunks(object_ids, batch_size), start=1):
            payload = {
                "objectIds": ",".join(str(oid) for oid in batch),
                "outFields": out_fields,
                "outSR": "4326",
                "f": "geojson",
            }
            resp = _request_with_retry(client, "POST", query_url, data=payload)
            gj = resp.json()
            if "error" in gj:
                raise RuntimeError(
                    f"ArcGIS batch {batch_idx}/{total_batches} error on {service}: {gj['error']}"
                )
            feats = gj.get("features", [])
            if feats:
                gdf_chunk = gpd.GeoDataFrame.from_features(feats, crs="EPSG:4326")
                frames.append(gdf_chunk)
            if total_batches > 5 and (batch_idx % 10 == 0 or batch_idx == total_batches):
                print(f"    batch {batch_idx}/{total_batches} ({sum(len(f) for f in frames):,} rows)")

    if not frames:
        gdf = gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")
    else:
        gdf = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs="EPSG:4326")

    # Normalize mixed-type object columns that can break parquet serialization
    for col in gdf.columns:
        if col == gdf.geometry.name:
            continue
        if gdf[col].dtype == "object":
            has_dict_or_list = gdf[col].map(lambda v: isinstance(v, (dict, list))).any()
            if has_dict_or_list:
                gdf[col] = gdf[col].map(lambda v: json.dumps(v) if isinstance(v, (dict, list)) else v)

    gdf.to_parquet(out_path, index=False)
    print(f"  [saved] {out_path} ({len(gdf):,} rows)")
    return out_path
