"""OpenStreetMap download (Geofabrik TX PBF), Austin bbox clip, and tag-rich GeoParquet extraction."""

from __future__ import annotations

import subprocess
from pathlib import Path

import geopandas as gpd
import httpx
import osmium
from shapely.geometry import LineString, Point

# Tags essential for high-accuracy Level of Traffic Stress (LTS), routing, and barrier detection
WAY_TAGS = (
    "highway",
    "name",
    "ref",
    "maxspeed",
    "lanes",
    "lanes:forward",
    "lanes:backward",
    "oneway",
    "oneway:bicycle",
    "cycleway",
    "cycleway:left",
    "cycleway:right",
    "cycleway:both",
    "cycleway:buffer",
    "cycleway:separation",
    "bicycle",
    "foot",
    "motor_vehicle",
    "access",
    "service",
    "surface",
    "smoothness",
    "width",
    "sidewalk",
    "bridge",
    "tunnel",
    "layer",
    "crossing",
    "lit",
    "incline",
    "parking:both",
    "parking:left",
    "parking:right",
    "segregated",
)

POI_TAG_FILTERS = {
    "grocery": lambda t: t.get("shop") in {"supermarket", "grocery", "greengrocer", "convenience"},
    "school": lambda t: t.get("amenity") in {"school", "college", "university", "kindergarten"},
    "healthcare": lambda t: t.get("amenity") in {"hospital", "clinic", "doctors", "pharmacy"},
    "civic": lambda t: t.get("amenity") in {"library", "community_centre", "townhall", "post_office"},
    "park_rec": lambda t: t.get("leisure") in {"park", "playground", "sports_centre", "swimming_pool", "fitness_centre"},
    "food_retail": lambda t: t.get("amenity") in {"restaurant", "cafe", "fast_food", "bar"} or t.get("shop") in {"mall", "department_store", "bakery", "bicycle"},
}


class _AustinOsmExtractor(osmium.SimpleHandler):
    """Extract all highway/path ways and everyday destination POIs from a clipped PBF."""

    def __init__(self) -> None:
        super().__init__()
        self.ways: list[dict] = []
        self.pois: list[dict] = []
        self.signals_crossings: list[dict] = []

    def node(self, n: osmium.osm.Node) -> None:
        if not n.tags or not n.location.valid():
            return
        hw = n.tags.get("highway")
        crossing = n.tags.get("crossing")
        if hw in {"traffic_signals", "crossing", "stop", "give_way", "mini_roundabout"} or crossing:
            self.signals_crossings.append(
                {
                    "osm_id": n.id,
                    "highway": hw,
                    "crossing": crossing,
                    "crossing_signals": n.tags.get("crossing:signals"),
                    "button_operated": n.tags.get("button_operated"),
                    "bicycle": n.tags.get("bicycle"),
                    "geometry": Point(n.location.lon, n.location.lat),
                }
            )

        if not (n.tags.get("shop") or n.tags.get("amenity") or n.tags.get("leisure")):
            return
        tags = {t.k: t.v for t in n.tags}
        for cat, pred in POI_TAG_FILTERS.items():
            if pred(tags):
                self.pois.append(
                    {
                        "osm_id": n.id,
                        "osm_type": "node",
                        "category": cat,
                        "name": tags.get("name"),
                        "amenity": tags.get("amenity"),
                        "shop": tags.get("shop"),
                        "leisure": tags.get("leisure"),
                        "geometry": Point(n.location.lon, n.location.lat),
                    }
                )
                break

    def way(self, w: osmium.osm.Way) -> None:
        if not w.tags:
            return
        hw = w.tags.get("highway")
        if hw is not None:
            coords = [(nd.lon, nd.lat) for nd in w.nodes if nd.location.valid()]
            if len(coords) < 2:
                return
            row = {
                "osm_id": w.id,
                "u_osm": w.nodes[0].ref,
                "v_osm": w.nodes[-1].ref,
                "n_nodes": len(w.nodes),
            }
            for k in WAY_TAGS:
                row[k.replace(":", "_")] = w.tags.get(k)
            row["geometry"] = LineString(coords)
            self.ways.append(row)
            return

        if not (w.tags.get("shop") or w.tags.get("amenity") or w.tags.get("leisure")):
            return
        tags = {t.k: t.v for t in w.tags}
        for cat, pred in POI_TAG_FILTERS.items():
            if pred(tags):
                coords = [(nd.lon, nd.lat) for nd in w.nodes if nd.location.valid()]
                if len(coords) < 2:
                    return
                pt = LineString(coords).centroid
                self.pois.append(
                    {
                        "osm_id": w.id,
                        "osm_type": "way",
                        "category": cat,
                        "name": tags.get("name"),
                        "amenity": tags.get("amenity"),
                        "shop": tags.get("shop"),
                        "leisure": tags.get("leisure"),
                        "geometry": pt,
                    }
                )
                break


def download_and_extract_osm(
    out_dir: Path,
    *,
    geofabrik_url: str,
    bbox: tuple[float, float, float, float],
    keep_texas_pbf: bool = False,
    force: bool = False,
) -> dict[str, Path]:
    """Download Geofabrik TX PBF, clip to Austin bbox via osmium-tool, and extract ways/POIs/crossings."""
    out_dir.mkdir(parents=True, exist_ok=True)
    clipped_pbf = out_dir / "austin.osm.pbf"
    ways_out = out_dir / "osm_ways_austin.parquet"
    pois_out = out_dir / "osm_pois_austin.parquet"
    nodes_out = out_dir / "osm_crossings_signals_austin.parquet"

    if not force and clipped_pbf.exists() and ways_out.exists() and pois_out.exists() and nodes_out.exists():
        print("  [skip] OSM Austin PBF & extracted GeoParquets already exist")
        return {"pbf": clipped_pbf, "ways": ways_out, "pois": pois_out, "crossings": nodes_out}

    if force or not clipped_pbf.exists():
        tx_pbf = out_dir / "_tmp_texas-latest.osm.pbf"
        if not tx_pbf.exists():
            print(f"  [osm] downloading {geofabrik_url} (~650MB, one-time)...")
            with httpx.stream("GET", geofabrik_url, follow_redirects=True, timeout=300.0) as resp:
                resp.raise_for_status()
                with tx_pbf.open("wb") as fh:
                    for chunk in resp.iter_bytes(chunk_size=2 * 1024 * 1024):
                        fh.write(chunk)

        west, south, east, north = bbox
        bbox_arg = f"{west},{south},{east},{north}"
        print(f"  [osm] clipping Texas PBF to Austin bbox {bbox_arg} via osmium extract...")
        subprocess.run(
            [
                "osmium",
                "extract",
                "-b",
                bbox_arg,
                "--strategy=complete_ways",
                "--overwrite",
                str(tx_pbf),
                "-o",
                str(clipped_pbf),
            ],
            check=True,
        )
        if not keep_texas_pbf:
            tx_pbf.unlink(missing_ok=True)
        size_mb = clipped_pbf.stat().st_size / (1024 * 1024)
        print(f"  [saved] {clipped_pbf.name} ({size_mb:.1f} MB)")

    filtered_pbf = out_dir / "austin_filtered.osm.pbf"
    if force or not filtered_pbf.exists():
        print("  [osm] pre-filtering austin.osm.pbf to roads, crossings, and POIs via osmium tags-filter...")
        subprocess.run(
            [
                "osmium",
                "tags-filter",
                str(clipped_pbf),
                "w/highway",
                "w/amenity",
                "w/shop",
                "w/leisure",
                "n/highway",
                "n/crossing",
                "n/amenity",
                "n/shop",
                "n/leisure",
                "--overwrite",
                "-o",
                str(filtered_pbf),
            ],
            check=True,
        )

    print("  [osm] parsing ways, crossings/signals, and everyday POIs from austin_filtered.osm.pbf...")
    extractor = _AustinOsmExtractor()
    extractor.apply_file(str(filtered_pbf), locations=True, idx="flex_mem")

    ways_gdf = gpd.GeoDataFrame(extractor.ways, crs="EPSG:4326")
    ways_gdf.to_parquet(ways_out, index=False)
    print(f"  [saved] {ways_out.name} ({len(ways_gdf):,} highway/path ways)")

    pois_gdf = gpd.GeoDataFrame(extractor.pois, crs="EPSG:4326")
    pois_gdf.to_parquet(pois_out, index=False)
    print(f"  [saved] {pois_out.name} ({len(pois_gdf):,} POIs)")

    crossings_gdf = gpd.GeoDataFrame(extractor.signals_crossings, crs="EPSG:4326")
    crossings_gdf.to_parquet(nodes_out, index=False)
    print(f"  [saved] {nodes_out.name} ({len(crossings_gdf):,} crossings/signals)")

    return {"pbf": clipped_pbf, "filtered_pbf": filtered_pbf, "ways": ways_out, "pois": pois_out, "crossings": nodes_out}
