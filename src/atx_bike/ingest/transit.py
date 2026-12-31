"""CapMetro GTFS downloader and transit stop service-frequency extractor."""

from __future__ import annotations

import zipfile
from pathlib import Path

import geopandas as gpd
import httpx
import pandas as pd


def typical_wednesday_services(calendar: pd.DataFrame | None, calendar_dates: pd.DataFrame | None) -> set[str]:
    """Service ids that run on an ordinary Wednesday.

    A schedule feed covers several months, with a separate set of trips for each season and for holidays. Adding up every
    weekday service counts the same bus many times. This lists what runs on each Wednesday in the feed and returns the
    set of services that comes up most often (the latest one if there is a tie).
    """
    runs: dict[str, set[str]] = {}
    if calendar is not None and not calendar.empty:
        for r in calendar.itertuples():
            if str(r.wednesday) == "1":
                for d in pd.date_range(str(r.start_date), str(r.end_date), freq="W-WED"):
                    runs.setdefault(d.strftime("%Y%m%d"), set()).add(r.service_id)
    if calendar_dates is not None and not calendar_dates.empty:
        cd = calendar_dates[pd.to_datetime(calendar_dates["date"], format="%Y%m%d").dt.day_name() == "Wednesday"]
        for r in cd.itertuples():
            day = runs.setdefault(str(r.date), set())
            day.add(r.service_id) if str(r.exception_type) == "1" else day.discard(r.service_id)
    sets = pd.Series({d: tuple(sorted(s)) for d, s in runs.items() if s}).sort_index()
    if sets.empty:
        return set()
    n = sets.map(sets.value_counts())
    return set(sets[n == n.max()].iloc[-1])


def download_capmetro_gtfs(
    out_dir: Path,
    *,
    gtfs_url: str,
    force: bool = False,
) -> dict[str, Path]:
    """Download CapMetro GTFS zip and build a GeoParquet of stops with daily trip frequencies."""
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / "capmetro_gtfs.zip"
    stops_out = out_dir / "capmetro_stops_freq.parquet"

    if not force and zip_path.exists() and stops_out.exists():
        print(f"  [skip] {stops_out.name} already exists")
        return {"gtfs_zip": zip_path, "stops": stops_out}

    if force or not zip_path.exists():
        print(f"  [transit] downloading CapMetro GTFS from {gtfs_url}...")
        with httpx.stream("GET", gtfs_url, follow_redirects=True, timeout=120.0) as resp:
            resp.raise_for_status()
            with zip_path.open("wb") as fh:
                for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                    fh.write(chunk)

    with zipfile.ZipFile(zip_path) as zf:
        stops = pd.read_csv(zf.open("stops.txt"), dtype={"stop_id": str})
        stop_times = pd.read_csv(zf.open("stop_times.txt"), usecols=["trip_id", "stop_id"], dtype=str)
        trips = pd.read_csv(zf.open("trips.txt"), usecols=["trip_id", "route_id", "service_id"], dtype=str)
        routes = pd.read_csv(zf.open("routes.txt"), usecols=["route_id", "route_short_name", "route_type"], dtype=str)
        names = zf.namelist()
        calendar = pd.read_csv(zf.open("calendar.txt"), dtype=str) if "calendar.txt" in names else None
        calendar_dates = pd.read_csv(zf.open("calendar_dates.txt"), dtype=str) if "calendar_dates.txt" in names else None

    services = typical_wednesday_services(calendar, calendar_dates)
    if not services:
        raise ValueError("The CapMetro feed lists no Wednesday service, so weekday departures cannot be counted")
    trips_filtered = trips[trips["service_id"].isin(services)]

    st = stop_times.merge(trips_filtered, on="trip_id", how="inner").merge(routes, on="route_id", how="left")
    freq = (
        st.groupby("stop_id", as_index=False)
        .agg(
            weekday_departures=("trip_id", "nunique"),
            n_routes=("route_id", "nunique"),
            has_rail=("route_type", lambda s: int(s.astype(str).isin({"0", "1", "2"}).any())),
        )
    )
    merged = stops.merge(freq, on="stop_id", how="left")
    merged["weekday_departures"] = merged["weekday_departures"].fillna(0).astype(int)
    merged["n_routes"] = merged["n_routes"].fillna(0).astype(int)
    merged["has_rail"] = merged["has_rail"].fillna(0).astype(int)

    gdf = gpd.GeoDataFrame(
        merged,
        geometry=gpd.points_from_xy(merged["stop_lon"], merged["stop_lat"], crs="EPSG:4326"),
        crs="EPSG:4326",
    )
    gdf.to_parquet(stops_out, index=False)
    print(f"  [saved] {stops_out.name} ({len(gdf):,} stops, max {gdf['weekday_departures'].max()} weekday trips/stop)")
    return {"gtfs_zip": zip_path, "stops": stops_out}
