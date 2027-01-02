"""The combined list must hold every project from both reports once, with totals that add up.

Run with: PYTHONPATH=src python -m unittest discover tests
"""

import csv
import json
import re
import unittest
from pathlib import Path

from atx_bike.greenways.city_projects import BAR
from atx_bike.packages.corrections import no_diet, recount

ROOT = Path(__file__).resolve().parents[1] / "research"
PRIVATE = {"Kramer Ln", "Esperanza Crossing"}
no = no_diet()
TOO_BUSY = {str(u) for u in no.index[no != ""]}
FRONTAGE = {("E US Hwy 290", "Enterprise Ct"), ("E Koenig Ln", "Airport Blvd")}          # with the MoPac service road, the ones ``city_maps.frontage`` finds


def read(name):
    with open(ROOT / name) as f:
        return list(csv.DictReader(f))


class OneList(unittest.TestCase):
    def setUp(self):
        self.rows = read("one_list.csv")
        self.lanes = [r for r in self.rows if r["kind"] == "protected lane"]

    def test_every_lane_stretch_is_there_once(self):
        """Only streets where the City likely has money already, freeway frontage roads, state highways at 60 mph or more, and road diets on streets too busy for one are left out."""
        funded = {u for r in read("funded_projects.csv") for u in r["units"].split()}
        highway = lambda r: (r["street"], r["from"]) == ("W Parmer Ln", "Delcour Dr")
        frontage = lambda r: (r["street"], r["from"]) in FRONTAGE or r["street"] == "S Mopac Service Rd"
        busy = lambda r: "behind curb" not in r["treatment"] and set(r["units"].split()) & TOO_BUSY
        want = [u for f in ("first_40M_list.csv", "one_list_added.csv") for r in read(f) if r["street"] not in PRIVATE and not frontage(r) and not highway(r) and not busy(r) for u in r["units"].split() if u not in funded]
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

    def test_no_road_diet_on_a_street_too_busy_for_one(self):
        """``research/road_diets.md``: these 13 came off the list. South 1st by the river, Jollyville, Windsor and East Stassney
        stay, and say they are borderline."""
        for r in self.lanes:
            if "behind curb" not in r["work"]:
                self.assertFalse(TOO_BUSY & set(r["units"].split()), r["name"])
        have = {r["name"] for r in self.lanes}
        self.assertFalse({"E William Cannon Dr", "W Anderson Ln", "Enfield Rd", "W 38th St", "Lakeline Blvd"} & have)
        self.assertNotIn("road diet", {r["work"] for r in self.lanes if r["name"] == "W William Cannon Dr"})          # by Escarpment the lanes only get narrower
        self.assertEqual([r["from"] for r in self.lanes if r["name"] == "S 1st St"], ["W Riverside Dr"])
        said = {(r["name"], r["from"]) for r in self.rows if r["question_or_catch"].startswith("Borderline: ")}
        self.assertEqual(said, {("S 1st St", "W Riverside Dr"), ("Jollyville Rd", "Arboretum Blvd"), ("Windsor Rd", "Hartford Rd"), ("E Stassney Ln", "S Congress Ave")})

    def test_east_stassney_is_one_road_diet_to_jacaranda(self):
        """All four blocks, across I-35, at $0.6M a mile."""
        r = next(r for r in self.lanes if (r["name"], r["from"]) == ("E Stassney Ln", "S Congress Ave"))
        self.assertEqual((r["to"], set(r["units"].split()), r["work"]), ("Jacaranda Dr", {"1013", "1012", "339", "2902"}, "road diet"))
        self.assertAlmostEqual(float(r["cost_musd"]) / float(r["miles"]), 0.6, places=1)
        self.assertNotIn("E Stassney Ln", {h["street"] for h in read("high_cost_projects.csv")})

    def test_west_braker_and_nuckols_crossing(self):
        """Braker by the Domain is a path that misses the first $40M on price, so it goes with the high-cost projects. Nuckols Crossing and
        E St Elmo are on neither list: the City has a design to rebuild the whole road with bike paths."""
        high = read("high_cost_projects.csv")
        self.assertFalse([r for r in self.lanes if {"425", "1489"} & set(r["units"].split())])
        self.assertTrue([h for h in high if {"425", "1489"} <= set(h["units"].split())])
        self.assertFalse({"Nuckols Crossing Rd", "E Saint Elmo Rd"} & {h["street"] for h in high})

    def test_south_congress_bridge_is_mostly_in_the_street(self):
        """Lanes across the creek bridge, and a path only on the 510 feet south of it."""
        r = next(r for r in self.lanes if r["units"] == "2895")
        self.assertAlmostEqual(float(r["cost_musd"]), 510 / 5280 * 6 + (0.239 - 510 / 5280) * 0.6, places=2)

    def test_blocks_that_had_no_count_are_priced_with_the_better_ones(self):
        again = recount()
        diet = {str(u) for u in again.index[again.str.contains(" through lanes")]}
        for name in ("Morado Cir", "Great Hills Trl", "Monterey Oaks Blvd"):
            r, = [r for r in self.lanes if r["name"] == name]
            self.assertTrue(set(r["units"].split()) & diet, name)
        for r in self.lanes:
            if set(r["units"].split()) & diet:
                self.assertLess(float(r["cost_musd"]) / float(r["miles"]), 1, r["name"])

    def test_pages_built_on_the_list_are_up_to_date(self):
        """From Your Door opens the first $40M, and City Projects measures against the last $5M of it. Rebuild both after a re-rank."""
        cost = lambda r: float(r["running_cost_musd"])
        page = (ROOT.parent / "docs/front-door.html").read_text(encoding="utf-8")
        miles = float(re.search(r'"pkg":\{"label":"The first \$40M of our list","miles":([\d.]+)\}', page)[1])
        self.assertAlmostEqual(miles, sum(float(r["miles"]) for r in self.rows if cost(r) <= 40), delta=0.06)
        last = [r for r in self.rows if 35 <= cost(r) <= 40]
        self.assertAlmostEqual(BAR, sum(float(r["benefit"]) for r in last) / sum(float(r["cost_musd"]) for r in last), places=2)

    def test_private_streets_are_left_out(self):
        self.assertFalse(PRIVATE & {r["name"] for r in self.rows})


if __name__ == "__main__":
    unittest.main()
