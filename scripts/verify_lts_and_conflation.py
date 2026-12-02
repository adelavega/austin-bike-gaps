#!/usr/bin/env python3
"""Unit verification for LTS scoring rules and bearing-aware line conflation."""

from __future__ import annotations

import geopandas as gpd
from shapely.geometry import LineString

from atx_bike.network.builder import normalize_coa_facility_tier
from atx_bike.network.lts import score_segment_lts
from atx_bike.spatial import bearing_diff_deg, conflate_lines_by_buffer_and_bearing, line_bearing_deg


def main() -> None:
    # 1. Verify LTS rules on representative Austin street archetypes
    assert score_segment_lts(highway="residential", speed_mph=25, lanes=2, facility_class="none") == 1
    assert score_segment_lts(highway="tertiary", speed_mph=30, lanes=2, aadt=2000, facility_class="none") == 2
    assert score_segment_lts(highway="secondary", speed_mph=40, lanes=4, facility_class="none") == 4
    assert score_segment_lts(highway="secondary", speed_mph=40, lanes=4, facility_class="bike_lane") == 4
    assert score_segment_lts(highway="secondary", speed_mph=40, lanes=4, facility_class="buffered_lane") == 3
    assert score_segment_lts(highway="secondary", speed_mph=40, lanes=4, facility_class="separated") == 1
    assert score_segment_lts(highway="primary", speed_mph=45, lanes=6, facility_class="separated") == 1
    assert score_segment_lts(highway="motorway", speed_mph=65, lanes=6, facility_class="none") == 4

    # 2. Verify CoA facility normalization on exact Austin strings
    assert normalize_coa_facility_tier("Bike Lane - Protected One-Way") == "separated"
    assert normalize_coa_facility_tier("Bike Lane - Protected Two-Way") == "separated"
    assert normalize_coa_facility_tier("Trail - Paved") == "separated"
    assert normalize_coa_facility_tier("Neighborhood Bikeway") == "neighborhood_bikeway"
    assert normalize_coa_facility_tier("Bike Lane - Buffered") == "buffered_lane"
    assert normalize_coa_facility_tier("Bike Lane") == "bike_lane"
    assert normalize_coa_facility_tier("Wide Curb Lane") == "none"
    assert normalize_coa_facility_tier("Sharrows") == "none"

    # 3. Verify bearing-aware conflation rejects perpendicular cross-streets
    target = gpd.GeoDataFrame(
        {"name": ["parallel_match", "cross_street"]},
        geometry=[
            LineString([(0, 0), (100, 0)]),     # E-W street (matches source)
            LineString([(50, -50), (50, 50)]),  # N-S cross-street (must NOT inherit source!)
        ],
        crs="EPSG:32614",
    )
    source = gpd.GeoDataFrame(
        {"facility": ["Bike Lane - Protected One-Way"]},
        geometry=[LineString([(0, 5), (100, 5)])],  # E-W protected lane 5m offset
        crs="EPSG:32614",
    )
    matched = conflate_lines_by_buffer_and_bearing(target, source, ["facility"], buffer_m=18.0)
    assert matched.loc[0, "facility"] == "Bike Lane - Protected One-Way"
    assert matched.loc[1, "facility"] != "Bike Lane - Protected One-Way"

    assert round(bearing_diff_deg(line_bearing_deg(LineString([(0, 0), (10, 0)])), 179.0), 1) == 1.0
    print("All LTS, CoA normalization, and bearing-aware conflation assertions PASSED!")


if __name__ == "__main__":
    main()
