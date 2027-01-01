"""The combined list must hold every project from both reports once, with totals that add up.

Run with: PYTHONPATH=src python -m unittest discover tests
"""

import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "research"
PRIVATE = {"Kramer Ln", "Esperanza Crossing"}


def read(name):
    with open(ROOT / name) as f:
        return list(csv.DictReader(f))


class OneList(unittest.TestCase):
    def setUp(self):
        self.rows = read("one_list.csv")
        self.lanes = [r for r in self.rows if r["kind"] == "protected lane"]

    def test_every_lane_stretch_is_there_once(self):
        """Streets where the City likely has money already are the only ones left out."""
        funded = {u for r in read("funded_projects.csv") for u in r["units"].split()}
        want = [u for f in ("first_40M_list.csv", "one_list_added.csv") for r in read(f) if r["street"] not in PRIVATE for u in r["units"].split() if u not in funded]
        have = [u for r in self.lanes for u in r["units"].split()]
        self.assertEqual(sorted(want), sorted(have))

    def test_every_kept_bikeway_is_there_and_no_dropped_one(self):
        names = lambda f: {x["properties"]["name"] for x in json.loads((ROOT / "greenways" / f).read_text())["features"]}
        have = {r["name"] for r in self.rows if r["kind"] == "quiet street"}
        self.assertEqual(have, names("routes.geojson"))
        self.assertFalse(have & names("dropped_routes.geojson"))

    def test_kept_bikeways_pass_the_redundancy_check(self):
        """A route beside a protected lane, like Grover beside Woodrow, must keep most of its benefit without the calm-street bonus."""
        for r in read("greenways/route_checks.csv"):
            self.assertEqual(r["listed"], r["passes"], r["name"])

    def test_ranks_and_running_cost(self):
        self.assertEqual([int(r["rank"]) for r in self.rows], list(range(1, len(self.rows) + 1)))
        total = 0.0
        for r in self.rows:
            total += float(r["cost_musd"])
            self.assertLessEqual(float(r["running_cost_musd"]), total + 0.1)      # pieces two projects share are paid for once
        self.assertGreater(float(self.rows[-1]["running_cost_musd"]), 0.97 * total)

    def test_far_west_is_priced_in_the_street(self):
        """Its right-turn lanes become the bike lanes, so it costs about $0.6M a mile, not the $6M of a path behind the curb."""
        r = next(r for r in self.lanes if r["name"] == "Far W Blvd")
        self.assertEqual(r["work"], "right-turn lanes become bike lanes")
        self.assertLess(float(r["cost_musd"]) / float(r["miles"]), 1)

    def test_private_streets_are_left_out(self):
        self.assertFalse(PRIVATE & {r["name"] for r in self.rows})


if __name__ == "__main__":
    unittest.main()
