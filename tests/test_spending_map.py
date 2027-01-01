"""The spending map, the gap map's labels and the words around them must match the ranked list.

Run with: PYTHONPATH=src python -m unittest discover tests
"""

import csv
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESEARCH, DOCS = ROOT / "research", ROOT / "docs"


def read(name):
    with open(RESEARCH / name) as f:
        return list(csv.DictReader(f))


class LightRail(unittest.TestCase):
    """Held back: Guadalupe to where it joins N Lamar, then N Lamar to Crestview. Not N Lamar south of there."""

    def setUp(self):
        self.gaps = {r["segment_id"]: r for r in read("gap_status.csv")}
        self.by_street = {r["street"]: r["status"] for r in self.gaps.values()}

    def test_guadalupe_and_lamar_to_crestview_are_held_back(self):
        for s in ("Guadalupe St (W 25th St to Hemphill Park)", "Guadalupe St (W 28th St to W 30th St)", "Guadalupe St (W 37th St to W 40th St)", "Guadalupe St (W 41st St to W Guadalupe St)",
                  "W Guadalupe St (Guadalupe St to N Lamar Blvd)", "N Lamar Blvd (W 47th St to W 51st St)", "N Lamar Blvd (Zennia St to Nelray Blvd)", "N Lamar Blvd (Houston St to W Koenig Ln)",
                  "N Lamar Blvd (Old Koenig Ln to Denson Dr)", "N Lamar Blvd (Lamar Pl to Brentwood St)", "N Lamar Blvd (Raymond St to Airport Blvd)"):
            self.assertEqual(self.by_street[s], "rail", s)

    def test_lamar_south_of_the_triangle_and_north_of_crestview_is_judged_on_cost(self):
        for s in ("N Lamar Blvd (W 32nd St to W 37th St)", "N Lamar Blvd (W 38th St to W 40th St)", "N Lamar Blvd (W 41st St to W 44th St)", "N Lamar Blvd (W 45th St to W 46th St)", "N Lamar Blvd (W Saint John's Ave to Banyon St)"):
            self.assertNotEqual(self.by_street[s], "rail", s)

    def test_nothing_on_the_list_is_held_back(self):
        names = [(r["name"], r["from"]) for r in read("one_list.csv")]
        self.assertFalse([n for n in names if n[0].startswith("Guadalupe")])


class GapLabels(unittest.TestCase):
    def setUp(self):
        self.gaps = read("gap_status.csv")
        self.one = {int(r["rank"]): r for r in read("one_list.csv")}

    def test_every_gap_has_a_label(self):
        self.assertEqual(len(self.gaps), 1219)
        self.assertLessEqual({r["status"] for r in self.gaps}, {"first", "second", "later", "building", "rail", "bridge", "noplan", "cost", "little", "missed"})

    def test_places_match_the_list(self):
        for r in self.gaps:
            on = r["status"] in ("first", "second", "later")
            self.assertEqual(on, bool(r["list_place"]), r["segment_id"])
            if on:
                p = self.one[int(r["list_place"])]
                self.assertTrue(set(r["units"].split()) & set(p["units"].split()), r["segment_id"])
                run = float(p["running_cost_musd"])
                self.assertEqual(r["status"], "first" if run <= 15 else "second" if run <= 40 else "later", r["segment_id"])

    def test_gaps_left_off_for_cost_need_a_path(self):
        for r in self.gaps:
            if r["status"] == "cost":
                self.assertEqual(r["treatment_class"], "6", r["segment_id"])

    def test_gap_map_shows_the_same_labels(self):
        page = (DOCS / "map.html").read_text()
        shown = json.loads(re.search(r"const SPEND_STATUS = (\{.*?\});", page)[1])
        want = {r["segment_id"]: [r["status"]] + ([int(r["list_place"])] if r["list_place"] else []) for r in self.gaps}
        self.assertEqual(shown, want)


class Pages(unittest.TestCase):
    def test_landing_map_has_every_project(self):
        js = (DOCS / "spending-map" / "data.js").read_text()
        d = json.loads(js[js.index("{"):js.rindex("}") + 1])
        one = read("one_list.csv")
        self.assertEqual(len(d["list"]), len(one))
        self.assertEqual(sum(d["worst"].values()), 300)

    def test_landing_words_match_the_list(self):
        page = (DOCS / "index.html").read_text()
        first = [r for r in read("one_list.csv") if float(r["running_cost_musd"]) <= 15]
        self.assertIn(f"{round(sum(int(r['more_easy_commuters']) for r in first), -3):,} more Austin commuters for $15M", page)

    def test_every_bikeway_has_a_page(self):
        for r in read("one_list.csv"):
            if r["kind"] == "quiet street" and r["name"] != "South 5th":
                slug = re.sub(r"[^a-z0-9]+", "-", r["name"].lower())
                self.assertTrue((DOCS / "bikeways" / f"{slug}.html").exists(), slug)


if __name__ == "__main__":
    unittest.main()
