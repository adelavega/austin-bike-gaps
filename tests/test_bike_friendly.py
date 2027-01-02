"""The bike-friendly map: its hexagons, its score, and the routing code it borrows from docs/front-door.html."""

import importlib.util
import json
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bike_friendly", ROOT / "scripts" / "21_build_bike_friendly.py")
bf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bf)


class BikeFriendly(unittest.TestCase):
    def test_every_point_is_in_its_nearest_hexagon(self):
        x, y = np.random.default_rng(1).uniform(-50, 50, (2, 2000))
        q, r = bf.hexes(x, y, 3.0)
        d = lambda a, b: np.hypot(x - 3 * np.sqrt(3) * (a + b / 2), y - 4.5 * b)  # noqa: E731
        for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, -1), (-1, 1)):
            self.assertTrue((d(q, r) <= d(q + i, r + j) + 1e-9).all())

    def test_share_skips_kinds_with_nothing_nearby(self):
        near, calm = np.array([[100, 4, 0], [0, 0, 0]]), np.array([[50, 4, 0], [0, 0, 0]])
        np.testing.assert_allclose(bf.share(calm, near), [75, 0])

    def test_places_score_is_a_percentile_of_residents_today(self):
        today, pop = np.array([[0, 0], [5, 1], [9, 2]]), np.array([1.0, 1, 2])
        np.testing.assert_allclose(bf.places_score(today, today, pop), [12.5, 37.5, 75])
        np.testing.assert_allclose(bf.places_score(np.array([[99, 9]]), today, pop), [100])

    def test_page_routing_still_runs_and_construction_never_hurts(self):
        near, now, soon = bf.score_blocks(np.array([[-97.7394, 30.2861], [-97.7446, 30.2479]])).transpose(1, 0, 2)
        self.assertTrue((now <= soon).all() and (soon <= near).all())
        self.assertGreater(bf.share(now, near)[0], 50)

    def test_published_map_data(self):
        text = (ROOT / "docs" / "bike-friendly" / "data.js").read_text()
        b = json.loads(text.removeprefix("const B=").rstrip().rstrip(";"))
        for h in b["hex"]:
            self.assertEqual(len(h), 30)
            self.assertTrue(h[2] == h[3] == -1 or 0 <= h[2] <= h[3] <= 100, h)
            self.assertTrue(0 <= h[28] <= h[29] <= 100, h)
        ranked = [h["v"][1] for h in b["hoods"] if "v" in h]
        self.assertEqual(ranked, sorted(ranked, reverse=True))


if __name__ == "__main__":
    unittest.main()
