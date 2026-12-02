"""Transparent, configurable Level of Traffic Stress (LTS 1–4) scoring engine.

Follows the Mineta Transportation Institute (Mekuria, Furth & Nixon) / PeopleForBikes BNA
framework adapted for Austin's All Ages & Abilities (AAA) network:
- LTS 1: Physically separated trails/protected bike lanes or very low-speed/low-volume residential streets.
- LTS 2: Comfortable for most interested-but-concerned adults (neighborhood bikeways, buffered/protected lanes, quiet collectors).
- LTS 3: High stress (unprotected painted bike lanes on 35+ mph / 4-lane roads, or mixed traffic on collectors).
- LTS 4: Extreme stress ("off-limits" multi-lane high-speed arterials, frontage roads, 40+ mph mixed traffic).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class LTSConfig:
    """Editable thresholds so BAC / advocacy sensitivity tests can be run transparently."""

    low_stress_max_lts: int = 2
    residential_default_mph: float = 25.0
    unclassified_default_mph: float = 30.0
    tertiary_default_mph: float = 35.0
    secondary_default_mph: float = 40.0
    primary_default_mph: float = 45.0


DEFAULT_SPEED_BY_HIGHWAY = {
    "living_street": 15.0,
    "residential": 25.0,
    "service": 20.0,
    "unclassified": 30.0,
    "tertiary": 35.0,
    "tertiary_link": 35.0,
    "secondary": 40.0,
    "secondary_link": 40.0,
    "primary": 45.0,
    "primary_link": 45.0,
    "trunk": 55.0,
    "trunk_link": 45.0,
    "motorway": 65.0,
    "motorway_link": 50.0,
}

DEFAULT_LANES_BY_HIGHWAY = {
    "living_street": 1,
    "residential": 2,
    "service": 1,
    "unclassified": 2,
    "tertiary": 2,
    "secondary": 4,
    "primary": 4,
    "trunk": 6,
    "motorway": 6,
}


def parse_maxspeed_mph(val: object) -> float:
    """Parse OSM/TxDOT maxspeed strings like '35 mph', '40', '50 km/h' into mph."""
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return np.nan
    s = str(val).strip().lower()
    if not s or s in {"none", "nan", "signals", "variable"}:
        return np.nan
    m = re.search(r"(\d+(?:\.\d+)?)", s)
    if not m:
        return np.nan
    num = float(m.group(1))
    if "km" in s or "kph" in s:
        return num * 0.621371
    return num


def parse_lanes(val: object) -> float:
    """Parse OSM/TxDOT lane counts (handling semicolon multi-values by taking max)."""
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return np.nan
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", str(val))]
    return max(nums) if nums else np.nan


def score_segment_lts(
    *,
    highway: str | None,
    speed_mph: float,
    lanes: float,
    aadt: float | None = None,
    facility_class: str = "none",
) -> int:
    """Compute LTS (1-4) for a single segment.

    ``facility_class`` is a normalized facility tier:
    - ``separated``: off-street urban trail, shared-use path, physically protected/curb-separated bike lane
    - ``buffered_lane``: painted bike lane with painted buffer
    - ``bike_lane``: standard painted bike lane or wide paved shoulder
    - ``neighborhood_bikeway``: designated calm neighborhood bikeway / bicycle boulevard
    - ``none``: mixed traffic / sharrows / no dedicated facility
    """
    hw = (highway or "").lower()

    # Non-motorized / dedicated paths
    if hw in {"cycleway", "path", "footway", "pedestrian", "track", "bridleway"}:
        return 1

    # Freeways / expressways without separated facilities are strictly LTS 4 (impassable)
    if hw in {"motorway", "motorway_link"} and facility_class != "separated":
        return 4

    if facility_class == "separated":
        return 1

    if facility_class == "neighborhood_bikeway":
        return 1 if speed_mph <= 25 and (aadt is None or np.isnan(aadt) or aadt <= 2500) else 2

    # Buffered painted bike lane
    if facility_class == "buffered_lane":
        if speed_mph <= 30 and lanes <= 2:
            return 1
        if speed_mph <= 35 and lanes <= 4:
            return 2
        if speed_mph <= 40:
            return 3
        return 4

    # Standard painted bike lane (no physical protection)
    if facility_class == "bike_lane":
        if speed_mph <= 25 and lanes <= 2:
            return 1
        if speed_mph <= 30 and lanes <= 2:
            return 2
        if speed_mph <= 35 and lanes <= 4:
            return 3
        return 4

    # Mixed traffic (no bike facility)
    if hw in {"residential", "living_street", "service"} and speed_mph <= 25 and lanes <= 2:
        if aadt is not None and not np.isnan(aadt) and aadt > 3000:
            return 2
        return 1
    if speed_mph <= 25 and lanes <= 2:
        return 2
    if speed_mph <= 30 and lanes <= 2 and (aadt is None or np.isnan(aadt) or aadt <= 3000):
        return 2
    if speed_mph <= 35 and lanes <= 2:
        return 3
    return 4


def score_dataframe_lts(df: pd.DataFrame, facility_col: str = "facility_class") -> pd.Series:
    """Vectorized wrapper scoring LTS 1-4 across a GeoDataFrame of network edges."""
    hw_col = df["highway"].fillna("").astype(str)
    spd = df["effective_speed_mph"].to_numpy()
    lns = df["effective_lanes"].to_numpy()
    aadt = df["aadt"].to_numpy() if "aadt" in df.columns else np.full(len(df), np.nan)
    fac = df[facility_col].fillna("none").astype(str).to_numpy()

    return pd.Series(
        [
            score_segment_lts(highway=h, speed_mph=s, lanes=l, aadt=a, facility_class=f)
            for h, s, l, a, f in zip(hw_col, spd, lns, aadt, fac)
        ],
        index=df.index,
        dtype="int8",
    )
