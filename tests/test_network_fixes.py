"""Small made-up streets for errors that once changed the published numbers.

Run with: PYTHONPATH=src python -m unittest discover tests
"""

import unittest

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from shapely.geometry import LineString, Point

from atx_bike.analysis.prioritize_existing import MOPED_COLS, PHASE_RANK, match_moped_projects
from atx_bike.ingest.transit import typical_wednesday_services
from atx_bike.network.builder import corner_gaps
from atx_bike.network.graphs import MainNetworkTree, NetworkBundle, on_main_network
from atx_bike.spatial import match_lines_locally, street_name_key


def network(points: dict[int, tuple], streets: list[tuple], signals=()) -> NetworkBundle:
    """Streets are (from, to, lts) or (from, to, lts, is_corner_gap)."""
    nodes = gpd.GeoDataFrame(
        {"node_id": list(points), "is_signalized": [n in signals for n in points]},
        geometry=[Point(p) for p in points.values()], crs="EPSG:32614",
    )
    rows = [
        {"edge_id": i, "u": s[0], "v": s[1], "lts_existing": s[2], "is_corner_gap": len(s) > 3 and s[3], "bridge": None,
         "tunnel": None, "is_traversable_ideal": True, "geometry": LineString([points[s[0]], points[s[1]]])}
        for i, s in enumerate(streets)
    ]
    edges = gpd.GeoDataFrame(rows, crs="EPSG:32614")
    edges["length_m"] = edges.length
    index = {n: i for i, n in enumerate(points)}
    xy = np.array(list(points.values()), float)
    tree = MainNetworkTree(xy, on_main_network(edges, index, len(points)))
    return NetworkBundle(nodes, edges, index, np.array(list(points)), xy, tree)


def connected(b: NetworkBundle, a: int, z: int, strict: bool = True) -> bool:
    part = b.graph_a_existing_low_stress(enforce_crossings=strict).connected_components().membership
    return part[b.node_id_to_idx[a]] == part[b.node_id_to_idx[z]]


class StrictCrossings(unittest.TestCase):
    # A busy street runs west to east through node 0. Quiet streets leave it to the north (1), south (2) and north-east (5).
    points = {0: (0, 0), 1: (0, 100), 2: (0, -100), 3: (-100, 0), 4: (100, 0), 5: (70, 100)}
    streets = [(3, 0, 4), (0, 4, 4), (1, 0, 1), (0, 2, 1), (0, 5, 1)]

    def test_no_crossing_without_a_signal(self):
        self.assertFalse(connected(network(self.points, self.streets), 1, 2))

    def test_signal_allows_crossing(self):
        self.assertTrue(connected(network(self.points, self.streets, signals=(0,)), 1, 2))

    def test_streets_on_the_same_side_stay_connected(self):
        self.assertTrue(connected(network(self.points, self.streets), 1, 5))

    def test_everyday_rule_ignores_signals(self):
        self.assertTrue(connected(network(self.points, self.streets), 1, 2, strict=False))


class OffsetCorners(unittest.TestCase):
    # The north and south halves of a quiet street meet the busy one 10 m apart.
    points = {0: (0, 0), 6: (10, 0), 1: (0, 100), 2: (10, -100), 3: (-100, 0), 4: (110, 0)}
    streets = [(3, 0, 4), (0, 6, 4, True), (6, 4, 4), (1, 0, 1), (6, 2, 1)]

    def test_calm_route_gets_across(self):
        self.assertTrue(connected(network(self.points, self.streets), 1, 2, strict=False))

    def test_strict_rule_still_needs_a_signal(self):
        self.assertFalse(connected(network(self.points, self.streets), 1, 2))
        self.assertTrue(connected(network(self.points, self.streets, signals=(6,)), 1, 2))

    def test_a_row_of_short_pieces_is_not_a_corner(self):
        def flags(n):
            line = [LineString([(10 * i, 0), (10 * i + 10, 0)]) for i in range(n)]
            e = gpd.GeoDataFrame({"u": range(n), "v": range(1, n + 1), "highway": "secondary", "lts_existing": 4}, geometry=line)
            e["length_m"] = e.length
            return corner_gaps(e)
        self.assertTrue(flags(2).all())
        self.assertFalse(flags(6).any())


class Snapping(unittest.TestCase):
    def test_trips_start_on_the_connected_network(self):
        points = {10: (0, 0), 11: (100, 0), 12: (200, 0), 20: (0, 30), 21: (0, 40)}
        b = network(points, [(10, 11, 1), (11, 12, 1), (20, 21, 1)])
        _, i = b.kdtree.query(np.array([[0.0, 29.0]]))
        self.assertEqual(b.idx_to_node_id[i[0]], 10)


class Matching(unittest.TestCase):
    def test_project_that_turns_a_corner_matches_both_streets(self):
        edges = np.array([LineString([(0, 0), (200, 0)]), LineString([(200, 0), (200, 200)]), LineString([(100, -90), (100, 90)])])
        project = LineString([(0, 5), (205, 5), (205, 200)])
        m = match_lines_locally(edges, [project])
        hits = m.groupby("edge")["s"].nunique()
        self.assertGreaterEqual(hits[0], 3)
        self.assertGreaterEqual(hits[1], 3)
        self.assertLess(hits.get(2, 0), 3)

    def test_projects_along_one_block(self):
        def match(*projects):
            m = gpd.GeoDataFrame({c: None for c in MOPED_COLS} | {
                "project_id": range(len(projects)), "phase": [p[0] for p in projects], "tier": [p[1] for p in projects],
                "phase_rank": [PHASE_RANK[p[0]] for p in projects]}, geometry=[LineString([(p[2], 5), (p[3], 5)]) for p in projects])
            edge = gpd.GeoDataFrame({"edge_id": [7]}, geometry=[LineString([(0, 0), (200, 0)])], index=[7])
            return match_moped_projects(edge, m).loc[7]

        # a finished painted lane does not hide a funded protected one
        r = match(("Complete", "bike_lane", 0, 200), ("Active", "separated", 0, 200))
        self.assertEqual((r["tier_complete"], r["tier_funded"], r["project_id"]), ("bike_lane", "separated", 1))
        # a project along less than half the block does not count
        r = match(("Active", "separated", 0, 60))
        self.assertEqual((r["tier_funded"], r["tier_potential"]), ("none", "none"))
        self.assertTrue(pd.isna(r["project_id"]))

    def test_street_names_match_loosely(self):
        k = street_name_key(pd.Series(["West 6th Street", "W 6TH ST", "Alley", None]))
        self.assertEqual(k[0], k[1])
        self.assertNotEqual(k[0], k[2])


class BusSchedule(unittest.TestCase):
    def test_counts_one_ordinary_wednesday(self):
        days = {"summer": ["20260805"], "fall": ["20260902", "20260909", "20260916"], "holiday": ["20261125"]}
        cd = pd.DataFrame([{"service_id": s, "date": d, "exception_type": "1"} for s, ds in days.items() for d in ds])
        self.assertEqual(typical_wednesday_services(None, cd), {"fall"})


if __name__ == "__main__":
    unittest.main()
