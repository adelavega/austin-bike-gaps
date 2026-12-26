"""Mode-agnostic latent cycling demand builders (Census LODES8 short commutes + everyday destinations).

Designed to counter survivorship bias in bike planning by modeling where short trips
(< 3 mi for standard bikes, < 5 mi for e-bikes) want to go regardless of whether cyclists
currently dare to ride those corridors.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd

from atx_bike.config import StudyConfig, is_current


def build_short_trip_lodes_od(
    cfg: StudyConfig,
    *,
    max_euclidean_m: float = 8046.72,  # 5 miles (filter down to 3 mi or 5 mi flexibly)
    min_euclidean_m: float = 300.0,
    force: bool = False,
) -> Path:
    """Attach 2020 Census block centroids (metric CRS) to 2024 LODES8 OD pairs and filter to bikeable distances."""
    out_path = cfg.processed_dir / "lodes_short_od_austin.parquet"
    if out_path.exists() and not force:
        print(f"  [skip] {out_path.name} already exists")
        return out_path

    year = int(cfg.datasets["census"]["lodes_year"])
    od_path = cfg.raw_dir / "census" / f"lodes_od_{year}_austin.parquet"
    blk_path = cfg.raw_dir / "census" / "census_blocks_2020_austin.parquet"

    blocks = gpd.read_parquet(blk_path).to_crs(cfg.metric_crs)
    cent = blocks.geometry.centroid
    bxy = pd.DataFrame(
        {
            "geoid20": blocks["GEOID20"].astype(str),
            "x": cent.x.to_numpy(),
            "y": cent.y.to_numpy(),
        }
    )

    con = duckdb.connect()
    con.register("bxy", bxy)
    con.execute(
        f"""
        COPY (
            SELECT
                od.h_geocode,
                od.w_geocode,
                od.total_jobs,
                od.earn_le1250,
                od.earn_1251_3333,
                od.earn_gt3333,
                hb.x AS h_x,
                hb.y AS h_y,
                wb.x AS w_x,
                wb.y AS w_y,
                SQRT(POWER(wb.x - hb.x, 2) + POWER(wb.y - hb.y, 2)) AS euclid_m
            FROM '{od_path.as_posix()}' od
            JOIN bxy hb ON od.h_geocode = hb.geoid20
            JOIN bxy wb ON od.w_geocode = wb.geoid20
            WHERE SQRT(POWER(wb.x - hb.x, 2) + POWER(wb.y - hb.y, 2)) BETWEEN {min_euclidean_m} AND {max_euclidean_m}
        ) TO '{out_path.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD);
        """
    )
    stats = con.execute(
        f"""
        SELECT
            COUNT(*) AS pairs_5mi,
            SUM(total_jobs) AS jobs_5mi,
            SUM(CASE WHEN euclid_m <= 4828.03 THEN total_jobs ELSE 0 END) AS jobs_3mi
        FROM '{out_path.as_posix()}'
        """
    ).fetchone()
    con.close()
    print(f"  [saved] {out_path.name} ({stats[0]:,} OD pairs <=5 mi; {stats[1]:,} jobs <=5 mi, {stats[2]:,} jobs <=3 mi)")
    return out_path


def build_everyday_destinations(cfg: StudyConfig, *, force: bool = False) -> Path:
    """Combine CoA Schools, CoA Parks, CapMetro Transit Hubs, and OSM Everyday POIs into one metric GeoParquet."""
    out_path = cfg.processed_dir / "austin_destinations.parquet"
    sources = ("coa/schools", "coa/parks", "transit/capmetro_stops_freq", "osm/osm_pois_austin")
    if not force and is_current(out_path, *(cfg.raw_dir / f"{s}.parquet" for s in sources)):
        print(f"  [skip] {out_path.name} already exists")
        return out_path

    frames: list[gpd.GeoDataFrame] = []

    # 1. Schools (CoA authoritative points)
    sch = gpd.read_parquet(cfg.raw_dir / "coa" / "schools.parquet").to_crs(cfg.metric_crs)
    frames.append(
        gpd.GeoDataFrame(
            {
                "dest_category": "school",
                "name": sch.get("SCHOOL_NAME", sch.get("FULL_SCHOOL_NAME", "School")),
                "weight": 10.0,
                "source": "coa_schools",
                "geometry": sch.geometry,
            },
            crs=cfg.metric_crs,
        )
    )

    # 2. Parks (CoA polygons -> centroids; weighted by log area)
    prk = gpd.read_parquet(cfg.raw_dir / "coa" / "parks.parquet").to_crs(cfg.metric_crs)
    prk_area_acres = prk.geometry.area / 4046.86
    frames.append(
        gpd.GeoDataFrame(
            {
                "dest_category": "park",
                "name": prk.get("LOCATION_NAME", "Park"),
                "weight": np.clip(np.log1p(prk_area_acres) * 2.0, 1.0, 15.0),
                "source": "coa_parks",
                "geometry": prk.geometry.centroid,
            },
            crs=cfg.metric_crs,
        )
    )

    # 3. CapMetro Transit Stops (weighted by weekday departure frequency)
    trn = gpd.read_parquet(cfg.raw_dir / "transit" / "capmetro_stops_freq.parquet").to_crs(cfg.metric_crs)
    trn = trn[trn["weekday_departures"] > 0].copy()
    frames.append(
        gpd.GeoDataFrame(
            {
                "dest_category": np.where(trn["has_rail"] == 1, "rail_station", "transit_stop"),
                "name": trn["stop_name"],
                "weight": np.clip(np.log1p(trn["weekday_departures"]) * 1.5 + trn["has_rail"] * 10.0, 1.0, 20.0),
                "source": "capmetro_gtfs",
                "geometry": trn.geometry,
            },
            crs=cfg.metric_crs,
        )
    )

    # 4. OSM Everyday POIs (grocery, healthcare, civic, food_retail)
    pois = gpd.read_parquet(cfg.raw_dir / "osm" / "osm_pois_austin.parquet").to_crs(cfg.metric_crs)
    pois = pois[pois["category"].isin({"grocery", "healthcare", "civic", "food_retail"})].copy()
    cat_weights = {"grocery": 8.0, "healthcare": 6.0, "civic": 5.0, "food_retail": 2.0}
    frames.append(
        gpd.GeoDataFrame(
            {
                "dest_category": pois["category"],
                "name": pois["name"],
                "weight": pois["category"].map(cat_weights).fillna(1.0),
                "source": "osm_pois",
                "geometry": pois.geometry,
            },
            crs=cfg.metric_crs,
        )
    )

    all_dests = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=cfg.metric_crs)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    all_dests.to_parquet(out_path, index=False)
    print(f"  [saved] {out_path.name} ({len(all_dests):,} everyday destinations across {all_dests['dest_category'].nunique()} categories)")
    return out_path
