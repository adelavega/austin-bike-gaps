"""Export helpers for interactive public maps (GeoJSON for MapLibre/Kepler/Felt + standalone Folium HTML)."""

from __future__ import annotations

from pathlib import Path

import folium
import geopandas as gpd
import pandas as pd

LTS_COLORS = {
    1: "#1a9850",  # Low stress (protected / calm residential)
    2: "#91cf60",  # Low-moderate stress (interested-but-concerned)
    3: "#fc8d59",  # High stress
    4: "#d73027",  # Extreme stress / "off-limits"
}


def export_web_geojson(
    gdf: gpd.GeoDataFrame,
    out_path: Path,
    *,
    columns: list[str] | None = None,
    simplify_m: float | None = None,
    precision: int = 5,
) -> Path:
    """Export a metric or geographic GeoDataFrame as lightweight WGS84 GeoJSON for web maps."""
    sub = gdf.copy()
    if simplify_m is not None and sub.crs and sub.crs.is_projected:
        sub["geometry"] = sub.geometry.simplify(simplify_m, preserve_topology=True)
    if columns is not None:
        keep = [c for c in columns if c in sub.columns]
        sub = sub[[*keep, sub.geometry.name]]
    sub = sub.to_crs("EPSG:4326")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sub.to_file(out_path, driver="GeoJSON")
    return out_path


def make_austin_base_map(center: tuple[float, float] = (30.2672, -97.7431), zoom: int = 12) -> folium.Map:
    """Create a clean, light-basemap Folium map centered on Austin."""
    m = folium.Map(location=center, zoom_start=zoom, tiles=None, prefer_canvas=True)
    folium.TileLayer("CartoDB positron", name="Light Basemap", control=True).add_to(m)
    folium.TileLayer("CartoDB dark_matter", name="Dark Basemap", control=True, show=False).add_to(m)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri",
        name="Satellite",
        control=True,
        show=False,
    ).add_to(m)
    return m
