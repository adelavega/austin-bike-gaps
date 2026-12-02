"""Census LEHD LODES8, TIGER 2020 Blocks, and ACS 5-year block-group downloader."""

from __future__ import annotations

import shutil
from pathlib import Path

import duckdb
import geopandas as gpd
import httpx
import pandas as pd


def _stream_download(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.stream("GET", url, follow_redirects=True, timeout=120.0) as resp:
        resp.raise_for_status()
        with dest.open("wb") as fh:
            for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                fh.write(chunk)
    return dest


def download_lodes(
    out_dir: Path,
    *,
    lodes_base_url: str,
    year: int,
    county_geoids: list[str],
    force: bool = False,
) -> dict[str, Path]:
    """Download TX LODES8 OD, RAC, and WAC files and filter to Austin-area counties via DuckDB."""
    out_dir.mkdir(parents=True, exist_ok=True)
    od_out = out_dir / f"lodes_od_{year}_austin.parquet"
    rac_out = out_dir / f"lodes_rac_{year}_austin.parquet"
    wac_out = out_dir / f"lodes_wac_{year}_austin.parquet"

    prefixes = ", ".join(f"'{g}'" for g in county_geoids)
    con = duckdb.connect()

    # 1. Origin-Destination (main: both home and work in TX; filter both ends to Austin 3-county metro)
    if force or not od_out.exists():
        gz = out_dir / f"_tmp_tx_od_main_JT00_{year}.csv.gz"
        url = f"{lodes_base_url}/od/tx_od_main_JT00_{year}.csv.gz"
        print(f"  [census] downloading {url}")
        _stream_download(url, gz)
        con.execute(
            f"""
            COPY (
                SELECT
                    CAST(w_geocode AS VARCHAR) AS w_geocode,
                    CAST(h_geocode AS VARCHAR) AS h_geocode,
                    CAST(S000 AS INTEGER) AS total_jobs,
                    CAST(SA01 AS INTEGER) AS age_le29,
                    CAST(SA02 AS INTEGER) AS age_30_54,
                    CAST(SA03 AS INTEGER) AS age_ge55,
                    CAST(SE01 AS INTEGER) AS earn_le1250,
                    CAST(SE02 AS INTEGER) AS earn_1251_3333,
                    CAST(SE03 AS INTEGER) AS earn_gt3333,
                    CAST(SI01 AS INTEGER) AS sector_goods,
                    CAST(SI02 AS INTEGER) AS sector_trade_trans,
                    CAST(SI03 AS INTEGER) AS sector_other
                FROM read_csv('{gz.as_posix()}', header=true, all_varchar=true)
                WHERE SUBSTR(w_geocode, 1, 5) IN ({prefixes})
                  AND SUBSTR(h_geocode, 1, 5) IN ({prefixes})
            ) TO '{od_out.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD);
            """
        )
        gz.unlink(missing_ok=True)
        n = con.execute(f"SELECT COUNT(*), SUM(total_jobs) FROM '{od_out.as_posix()}'").fetchone()
        print(f"  [saved] {od_out.name} ({n[0]:,} OD pairs, {n[1]:,} jobs)")
    else:
        print(f"  [skip] {od_out.name} already exists")

    # 2. Residence Area Characteristics (RAC) — workers living in each block
    if force or not rac_out.exists():
        gz = out_dir / f"_tmp_tx_rac_S000_JT00_{year}.csv.gz"
        url = f"{lodes_base_url}/rac/tx_rac_S000_JT00_{year}.csv.gz"
        print(f"  [census] downloading {url}")
        _stream_download(url, gz)
        con.execute(
            f"""
            COPY (
                SELECT
                    CAST(h_geocode AS VARCHAR) AS geoid20,
                    CAST(C000 AS INTEGER) AS resident_workers,
                    CAST(CE01 AS INTEGER) AS earn_le1250,
                    CAST(CE02 AS INTEGER) AS earn_1251_3333,
                    CAST(CE03 AS INTEGER) AS earn_gt3333
                FROM read_csv('{gz.as_posix()}', header=true, all_varchar=true)
                WHERE SUBSTR(h_geocode, 1, 5) IN ({prefixes})
            ) TO '{rac_out.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD);
            """
        )
        gz.unlink(missing_ok=True)
        n = con.execute(f"SELECT COUNT(*), SUM(resident_workers) FROM '{rac_out.as_posix()}'").fetchone()
        print(f"  [saved] {rac_out.name} ({n[0]:,} blocks, {n[1]:,} resident workers)")
    else:
        print(f"  [skip] {rac_out.name} already exists")

    # 3. Workplace Area Characteristics (WAC) — jobs located in each block
    if force or not wac_out.exists():
        gz = out_dir / f"_tmp_tx_wac_S000_JT00_{year}.csv.gz"
        url = f"{lodes_base_url}/wac/tx_wac_S000_JT00_{year}.csv.gz"
        print(f"  [census] downloading {url}")
        _stream_download(url, gz)
        con.execute(
            f"""
            COPY (
                SELECT
                    CAST(w_geocode AS VARCHAR) AS geoid20,
                    CAST(C000 AS INTEGER) AS workplace_jobs,
                    CAST(CNS07 AS INTEGER) AS retail_jobs,
                    CAST(CNS15 AS INTEGER) AS education_jobs,
                    CAST(CNS16 AS INTEGER) AS healthcare_jobs,
                    CAST(CNS18 AS INTEGER) AS food_hosp_jobs
                FROM read_csv('{gz.as_posix()}', header=true, all_varchar=true)
                WHERE SUBSTR(w_geocode, 1, 5) IN ({prefixes})
            ) TO '{wac_out.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD);
            """
        )
        gz.unlink(missing_ok=True)
        n = con.execute(f"SELECT COUNT(*), SUM(workplace_jobs) FROM '{wac_out.as_posix()}'").fetchone()
        print(f"  [saved] {wac_out.name} ({n[0]:,} blocks, {n[1]:,} workplace jobs)")
    else:
        print(f"  [skip] {wac_out.name} already exists")

    con.close()
    return {"od": od_out, "rac": rac_out, "wac": wac_out}


def download_tiger_blocks(
    out_dir: Path,
    *,
    tiger_url: str,
    bbox: tuple[float, float, float, float],
    county_fips: list[str],
    force: bool = False,
) -> Path:
    """Download TIGER 2020 TX Census Blocks and clip to Austin study bbox & counties."""
    out_path = out_dir / "census_blocks_2020_austin.parquet"
    if out_path.exists() and not force:
        print(f"  [skip] {out_path.name} already exists")
        return out_path

    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_zip = out_dir / "_tmp_tl_2020_48_tabblock20.zip"
    print(f"  [census] downloading {tiger_url} (this is ~300MB statewide, then clipped)...")
    _stream_download(tiger_url, tmp_zip)

    print("  [census] reading & filtering Austin-area 2020 census blocks...")
    county_list = ", ".join(f"'{c}'" for c in county_fips)
    gdf = gpd.read_file(
        f"zip://{tmp_zip}",
        bbox=bbox,
        where=f"COUNTYFP20 IN ({county_list})",
        columns=["GEOID20", "COUNTYFP20", "TRACTCE20", "BLOCKCE20", "ALAND20", "AWATER20", "POP20", "HOUSING20", "INTPTLAT20", "INTPTLON20"],
    )
    gdf = gdf.to_crs("EPSG:4326")
    gdf.to_parquet(out_path, index=False)
    tmp_zip.unlink(missing_ok=True)
    print(f"  [saved] {out_path.name} ({len(gdf):,} blocks, pop={int(gdf['POP20'].sum()):,})")
    return out_path


def download_acs_block_groups(
    out_dir: Path,
    *,
    year: int,
    state_fips: str,
    county_fips: list[str],
    force: bool = False,
) -> Path:
    """Fetch ACS 5-year block-group demographics from Census table-based Summary Files (no API key needed)."""
    out_path = out_dir / f"acs5_{year}_block_groups_austin.parquet"
    if out_path.exists() and not force:
        print(f"  [skip] {out_path.name} already exists")
        return out_path

    out_dir.mkdir(parents=True, exist_ok=True)
    # Table-based SF column names use B01003_E001 format; block-group GEO_IDs start with 1500000US{state}{county}
    bg_prefixes = tuple(f"1500000US{state_fips}{c}" for c in county_fips)
    table_specs: dict[str, dict[str, str]] = {
        "b01003": {"B01003_E001": "total_pop"},
        "b19013": {"B19013_E001": "median_hh_income"},
        "b25044": {
            "B25044_E001": "total_occ_hu",
            "B25044_E003": "owner_zero_veh",
            "B25044_E010": "renter_zero_veh",
        },
        "b08301": {
            "B08301_E001": "commuters_total",
            "B08301_E003": "commute_drove_alone",
            "B08301_E010": "commute_transit",
            "B08301_E018": "commute_bike",
            "B08301_E019": "commute_walk",
            "B08301_E021": "commute_wfh",
        },
    }

    merged: pd.DataFrame | None = None
    base = f"https://www2.census.gov/programs-surveys/acs/summary_file/{year}/table-based-SF/data/5YRData"

    with httpx.Client(timeout=120.0, follow_redirects=True) as client:
        for table, col_map in table_specs.items():
            url = f"{base}/acsdt5y{year}-{table}.dat"
            print(f"  [census] streaming {url} for Austin block groups...")
            rows: list[dict] = []
            with client.stream("GET", url) as resp:
                resp.raise_for_status()
                line_iter = resp.iter_lines()
                header = next(line_iter).split("|")
                col_idx = {name: i for i, name in enumerate(header)}
                wanted = [(col_idx[raw], clean) for raw, clean in col_map.items() if raw in col_idx]
                for line in line_iter:
                    if not line.startswith(bg_prefixes):
                        continue
                    parts = line.split("|")
                    rec: dict[str, object] = {"bg_geoid": parts[0].split("US", 1)[1]}
                    for idx, clean in wanted:
                        rec[clean] = parts[idx]
                    rows.append(rec)
            tdf = pd.DataFrame(rows)
            merged = tdf if merged is None else merged.merge(tdf, on="bg_geoid", how="outer")

    assert merged is not None
    for col in merged.columns:
        if col == "bg_geoid":
            continue
        merged[col] = pd.to_numeric(merged[col], errors="coerce")
        merged.loc[merged[col] < 0, col] = pd.NA

    merged["zero_veh_hu"] = merged["owner_zero_veh"].fillna(0) + merged["renter_zero_veh"].fillna(0)
    merged["zero_veh_share"] = merged["zero_veh_hu"] / merged["total_occ_hu"].replace(0, pd.NA)
    merged["bike_commute_share"] = merged["commute_bike"] / merged["commuters_total"].replace(0, pd.NA)

    merged.to_parquet(out_path, index=False)
    print(f"  [saved] {out_path.name} ({len(merged):,} block groups)")
    return out_path
