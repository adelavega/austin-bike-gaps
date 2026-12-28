"""The combined list must hold every project from both reports once, with totals that add up.

Run with: PYTHONPATH=src python -m unittest discover tests
"""

import csv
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
        want = [u for f in ("first_40M_list.csv", "one_list_added.csv") for r in read(f) if r["street"] not in PRIVATE for u in r["units"].split()]
        have = [u for r in self.lanes for u in r["units"].split()]
        self.assertEqual(sorted(want), sorted(have))

    def test_all_thirteen_quiet_routes_are_there(self):
        self.assertEqual(sorted(int(r["place_in_own_list"]) for r in self.rows if r["kind"] == "quiet street"), list(range(1, 14)))

    def test_ranks_and_running_cost(self):
        self.assertEqual([int(r["rank"]) for r in self.rows], list(range(1, len(self.rows) + 1)))
        total = 0.0
        for r in self.rows:
            total += float(r["cost_musd"])
            self.assertLessEqual(float(r["running_cost_musd"]), total + 0.1)      # pieces two projects share are paid for once
        self.assertGreater(float(self.rows[-1]["running_cost_musd"]), 0.97 * total)

    def test_private_streets_are_left_out(self):
        self.assertFalse(PRIVATE & {r["name"] for r in self.rows})


if __name__ == "__main__":
    unittest.main()
