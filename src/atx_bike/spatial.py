"""Shared spatial helpers: Austin study-area boundaries, metric projections, and line-conflation utilities."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import LineString

from atx_bike.config import StudyConfig


def load_austin_boundary(
    cfg: StudyConfig,
    *,
    include_limited_purpose: bool = False,
    buffer_m: float = 0.0,
) -> gpd.GeoDataFrame:
    """Load the dissolved City of Austin boundary in the project metric CRS."""
    jur_path = cfg.raw_dir / "coa" / "jurisdictions.parquet"
    jur = gpd.read_parquet(jur_path).to_crs(cfg.metric_crs)

    if "JURISDICTION_LABEL" in jur.columns:
        labels = jur["JURISDICTION_LABEL"].astype(str)
        mask = labels.str.contains("AUSTIN FULL PURPOSE", case=False, na=False)
        if include_limited_purpose:
            mask = mask | labels.str.contains("AUSTIN LTD", case=False, na=False)
        sub = jur[mask].copy()
    else:
        sub = jur.copy()

    # Simplify survey-grade polygons by 2m before dissolving so point-in-polygon queries run in milliseconds
    geom = sub.geometry.simplify(2.0, preserve_topology=True).union_all()
    if buffer_m > 0:
        geom = geom.buffer(buffer_m)
    return gpd.GeoDataFrame({"name": ["Austin"]}, geometry=[geom], crs=cfg.metric_crs)


def line_bearing_deg(geom: LineString) -> float:
    """Compute undirected bearing in [0, 180) degrees from start to end of a line."""
    if geom is None or geom.is_empty:
        return np.nan
    if geom.geom_type == "MultiLineString":
        geom = max(geom.geoms, key=lambda g: g.length)
    coords = list(geom.coords)
    if len(coords) < 2:
        return np.nan
    dx = coords[-1][0] - coords[0][0]
    dy = coords[-1][1] - coords[0][1]
    if dx == 0 and dy == 0:
        return np.nan
    ang = np.degrees(np.arctan2(dy, dx)) % 180.0
    return float(ang)


def bearing_diff_deg(a: float, b: float) -> float:
    """Smallest undirected angular difference in [0, 90] degrees."""
    if np.isnan(a) or np.isnan(b):
        return 0.0
    diff = abs(a - b) % 180.0
    return float(min(diff, 180.0 - diff))


def conflate_lines_by_buffer_and_bearing(
    target_lines: gpd.GeoDataFrame,
    source_lines: gpd.GeoDataFrame,
    source_cols: list[str],
    *,
    buffer_m: float = 18.0,
    max_bearing_diff_deg: float = 30.0,
    min_overlap_ratio: float = 0.25,
) -> pd.DataFrame:
    """Spatially transfer attributes from source_lines onto target_lines using parallel overlap.

    Prevents cross-street contamination by requiring both geometric overlap within ``buffer_m``
    AND alignment within ``max_bearing_diff_deg``.
    Returns a DataFrame indexed identically to ``target_lines`` with the best-matching source row.
    """
    t = target_lines[["geometry"]].copy()
    t["_t_idx"] = t.index
    t["_t_len"] = t.geometry.length.clip(lower=1e-3)
    t["_t_bearing"] = t.geometry.map(line_bearing_deg)

    s = source_lines[["geometry", *source_cols]].copy()
    s["_s_bearing"] = s.geometry.map(line_bearing_deg)
    s_buf = s.copy()
    s_buf["geometry"] = s_buf.geometry.buffer(buffer_m)

    joined = gpd.sjoin(t, s_buf, how="inner", predicate="intersects")
    if joined.empty:
        return pd.DataFrame(index=target_lines.index, columns=source_cols)

    # Filter out perpendicular cross-streets
    ang_diff = [
        bearing_diff_deg(a, b)
        for a, b in zip(joined["_t_bearing"].to_numpy(), joined["_s_bearing"].to_numpy())
    ]
    joined["_ang_diff"] = ang_diff
    joined = joined[joined["_ang_diff"] <= max_bearing_diff_deg].copy()
    if joined.empty:
        return pd.DataFrame(index=target_lines.index, columns=source_cols)

    # Compute actual intersection length with buffered source geometry (vectorized Shapely 2 C ufuncs)
    import shapely

    buf_geoms = s_buf.geometry.loc[joined["index_right"]].to_numpy()
    t_geoms = joined.geometry.to_numpy()
    overlap_lens = shapely.length(shapely.intersection(t_geoms, buf_geoms))
    joined["_overlap_ratio"] = overlap_lens / joined["_t_len"].to_numpy()
    joined = joined[joined["_overlap_ratio"] >= min_overlap_ratio].copy()
    if joined.empty:
        return pd.DataFrame(index=target_lines.index, columns=source_cols)

    best = (
        joined.sort_values(["_overlap_ratio", "_ang_diff"], ascending=[False, True])
        .drop_duplicates(subset=["_t_idx"], keep="first")
        .set_index("_t_idx")
    )
    return best[source_cols].reindex(target_lines.index)


def _straight_pieces(geoms) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Lines cut into straight pieces of 15 m or less: start points, end points, and which line each came from."""
    import shapely

    a, b, k = [], [], []
    for i, g in enumerate(geoms):
        if g is None or g.is_empty:
            continue
        for ln in getattr(g, "geoms", [g]):
            c = shapely.get_coordinates(shapely.segmentize(ln, 15.0))
            a.append(c[:-1])
            b.append(c[1:])
            k.append(np.full(len(c) - 1, i))
    return np.vstack(a), np.vstack(b), np.concatenate(k)


def match_lines_locally(
    edges: np.ndarray,
    lines,
    *,
    buffer_m: float = 20.0,
    angle_deg: float = 25.0,
    n_samples: int = 5,
) -> pd.DataFrame:
    """Find source lines that run along each edge, comparing direction where they meet rather than end to end.

    ``conflate_lines_by_buffer_and_bearing`` compares the overall bearing of two lines, so a project that bends, or
    that covers two streets, fails to match the blocks it covers. Here every edge is sampled at ``n_samples`` points
    and each sample looks for a nearby piece of line heading the same way.

    Returns one row per (edge position, sample, line position) with the distance ``d`` in meters.
    """
    import shapely

    a, b, k = _straight_pieces(lines)
    pieces = shapely.linestrings(np.stack([a, b], 1))
    bearing = np.degrees(np.arctan2(b[:, 1] - a[:, 1], b[:, 0] - a[:, 0])) % 180.0
    tree, out = shapely.STRtree(pieces), []
    for j, f in enumerate(np.linspace(0.1, 0.9, n_samples)):
        p, q, o = (shapely.line_interpolate_point(edges, x, normalized=True) for x in (f, f + 0.05, f - 0.05))
        eb = np.degrees(np.arctan2(shapely.get_y(q) - shapely.get_y(o), shapely.get_x(q) - shapely.get_x(o))) % 180.0
        i, t = tree.query(p, predicate="dwithin", distance=buffer_m)
        diff = np.abs(eb[i] - bearing[t])
        ok = np.minimum(diff, 180.0 - diff) <= angle_deg
        out.append(pd.DataFrame({"edge": i[ok], "s": j, "line": k[t[ok]], "d": shapely.distance(p[i[ok]], pieces[t[ok]])}))
    return pd.concat(out, ignore_index=True)


_STREET_WORDS = (
    r"\b(?:N|S|E|W|NORTH|SOUTH|EAST|WEST|ST|STREET|RD|ROAD|DR|DRIVE|LN|LANE|AVE|AVENUE|BLVD|BOULEVARD|PKWY|PARKWAY|CIR|CIRCLE|"
    r"CT|COURT|CV|COVE|TRL|TRAIL|WAY|PL|PLACE|LOOP|PASS|BND|BEND|RUN|HWY|EXPY|TRACE|TRCE|SKYWAY|SKWY|HOLLOW|HOLW|TER|TERRACE|"
    r"SQ|SQUARE|XING|CROSSING|PT|POINT|PATH|SVRD|FRNTG|NB|SB|EB|WB)\b"
)


def street_name_key(names: pd.Series) -> pd.Series:
    """The distinctive part of a street name ("N Lamar Blvd" and "NORTH LAMAR BOULEVARD" both give "LAMAR")."""
    up = names.fillna("").astype(str).str.upper()
    return up.str.replace(_STREET_WORDS, " ", regex=True).str.replace(r"[^A-Z0-9]+", "", regex=True)


def _directed_bearing_deg(geom: LineString) -> float:
    """Compute directed bearing in [0, 360) degrees from start to end of a line."""
    if geom is None or geom.is_empty:
        return np.nan
    if geom.geom_type == "MultiLineString":
        geom = max(geom.geoms, key=lambda g: g.length)
    coords = list(geom.coords)
    if len(coords) < 2:
        return np.nan
    dx = coords[-1][0] - coords[0][0]
    dy = coords[-1][1] - coords[0][1]
    if dx == 0 and dy == 0:
        return np.nan
    return float(np.degrees(np.arctan2(dy, dx)) % 360.0)


def compute_corridor_centerline_miles(
    edges_m: gpd.GeoDataFrame,
    *,
    twin_search_m: float = 65.0,
) -> tuple[pd.Series, pd.Series]:
    """Compute deduplicated corridor centerline miles by detecting dual-carriageway NB/SB twins.

    A ``oneway=yes`` edge is flagged ``is_dual_carriageway=True`` (weighted 0.5x) only when an
    opposite-direction (150-210 deg) one-way carriageway exists within ``twin_search_m``.
    True downtown one-way streets without an adjacent opposite-direction twin remain 1.0x.

    Returns ``(is_dual_carriageway, corridor_miles)`` indexed identically to ``edges_m``.
    """
    is_oneway = edges_m["oneway"].fillna("").astype(str).str.lower().isin({"yes", "1", "true", "-1"})
    ow = edges_m.loc[is_oneway, ["geometry", "highway"]].copy()
    is_dual = pd.Series(False, index=edges_m.index)

    if len(ow):
        ow["_dir"] = ow.geometry.map(_directed_bearing_deg)
        ow_buf = gpd.GeoDataFrame(
            {"_dir_r": ow["_dir"], "_idx_r": ow.index},
            geometry=ow.geometry.buffer(twin_search_m),
            crs=edges_m.crs,
        )
        j = gpd.sjoin(ow[["_dir", "geometry"]], ow_buf, how="inner", predicate="intersects")
        j = j[j.index != j["_idx_r"]].copy()
        if len(j):
            diff = np.abs(j["_dir"].to_numpy() - j["_dir_r"].to_numpy()) % 360.0
            diff = np.minimum(diff, 360.0 - diff)
            # Opposite heading (~180 deg) indicates parallel opposing carriageway
            opp = j.index[(diff >= 150.0) & (diff <= 180.0)]
            is_dual.loc[opp.unique()] = True

    raw_miles = edges_m["length_m"] / 1609.344
    corridor_miles = np.where(is_dual, raw_miles * 0.5, raw_miles)
    return is_dual, pd.Series(corridor_miles, index=edges_m.index, dtype="float64")

