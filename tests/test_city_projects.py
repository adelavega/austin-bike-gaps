"""The City Projects page: the rules it states, and that its words match its data."""

import csv
import json
import re
import unittest
from pathlib import Path

import shapely

from atx_bike.greenways import city_projects as cp

ROOT = Path(__file__).resolve().parents[1]
WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


def read(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Rules(unittest.TestCase):
    def test_a_divided_road_counts_once(self):
        one = shapely.LineString([(0, 0), (1609.344, 0)])
        two = shapely.MultiLineString([one.coords, [(0, 20), (1609.344, 20)]])
        self.assertAlmostEqual(cp.center_miles(one), 1, 3)
        self.assertAlmostEqual(cp.center_miles(two), 1, 1)

    def test_cost_estimate(self):
        r = {"miles": 1.0, "mi_lane": 2.0, "mi_nb": 0.0, "mi_path": 0.0}
        self.assertAlmostEqual(cp.estimate(r, 0), 0.6)                                                 # both sides of one street
        self.assertAlmostEqual(cp.estimate(r | {"mi_lane": 0.0, "mi_path": 1.0}, 0), 2.5)
        self.assertAlmostEqual(cp.estimate(r | {"mi_lane": 0.0, "mi_path": 1.0}, 1), 0.6)              # painted inside the street

    def test_status(self):
        r = {"src": "built", "phase": "Complete", "year": 2024.0}
        self.assertEqual(cp.status(r), "Finished 2024")
        self.assertEqual(cp.status(r | {"phase": "Complete/Construction"}), "Partly finished")
        self.assertEqual(cp.status(r | {"src": "plan", "phase": "Potential"}), "2026 plan, possible")
        self.assertEqual(cp.status(r | {"src": "funded", "phase": "Design"}), "Funded")
        self.assertEqual(cp.status(r, "Funded"), "Funded")


class Page(unittest.TestCase):
    def setUp(self):
        self.rows, self.left = read(cp.OUT), read(cp.LEFT)
        for r in self.rows:
            r["p"], r["q"] = float(r["easier_pct"]), float(r["connections_pct"])
        self.weak = [r for r in self.rows if max(r["p"], r["q"]) < 50]
        self.turned = [r for r in self.rows if r["p"] < 50 <= r["q"]]
        self.page = (ROOT / "docs/city-projects/index.html").read_text(encoding="utf-8")
        self.notes = (ROOT / "research/city_projects.md").read_text(encoding="utf-8")
        js = (ROOT / "docs/city-projects/data.js").read_text(encoding="utf-8")
        self.data = json.loads(js[js.index("{"):js.rindex("}") + 1])

    def one(self, name, extent=""):
        r, = [r for r in self.rows if r["name"] == name and extent in r["extent"]]
        return r

    def test_only_what_the_rules_allow(self):
        self.assertTrue(all(float(r["miles"]) >= cp.SHORTEST for r in self.rows))
        self.assertEqual(len({r["city_numbers"] for r in self.rows}), len(self.rows))
        self.assertEqual({r["kind"] for r in self.left}, {"short", "private", "agency", "trail", "school", "upgrade"})
        self.assertFalse([r["name"] for r in self.weak + self.turned if not r["note"]])                 # each one on the page's lists says why

    def test_counts_in_the_words(self):
        n, over, some = len(self.rows), lambda k: sum(r[k] >= 100 for r in self.rows), sum(max(r["p"], r["q"]) >= 100 for r in self.rows)
        self.assertIn(f"We scored {n} City bike projects", self.page)
        self.assertIn(f"{some} beat the bar", self.page)
        self.assertIn(f"Only {len(self.weak)} fall below half", self.page)
        self.assertIn(f"These {len(self.weak)} projects", self.page)
        self.assertIn(f"All {n} projects", self.page)
        self.assertIn(f"{WORDS[len(self.turned)].capitalize()} projects that looked weak", self.page)
        self.assertIn(f"{over('q') - over('p')} more projects now beat our bar", self.page)
        for box, k in (("easier", "p"), ("connections", "q")):
            strip = re.search(rf'id="{box}">(.*?)</div>', self.page)[1]
            parts = [over(k), sum(50 <= r[k] < 100 for r in self.rows), sum(r[k] < 50 for r in self.rows)]
            self.assertEqual([int(x) for x in re.findall(r">(\d+)<", strip)], parts)
            self.assertEqual([int(x) for x in re.findall(r"flex:(\d+)", strip)], parts)
        for label, kind in (("Off-street trails", "trail"), ("Walking paths to schools", "school"), ("State, toll road, county and other agency projects", "agency"),
                            ("Built by private developers", "private"), ("City pieces under a quarter mile", "short"), ("Upgrades to lanes that already existed", "upgrade")):
            self.assertIn(f"<dt>{label}<span>{sum(r['kind'] == kind for r in self.left)} projects</span>", self.page)

    def test_named_examples(self):
        for words, r in (("East 5th from Chicon to Pedernales", self.one("E 5th St")), ("Southridge Drive", self.one("Southridge Dr")), ("Pack Saddle Pass", self.one("Pack Saddle Pass"))):
            self.assertIn(f"{words} ({r['p']:.0f}% to {r['q']:.0f}%)", self.page)
        jumps = sorted((r for r in self.rows if r["p"] < 100 <= r["q"]), key=lambda r: r["p"] - r["q"])[:3]
        self.assertEqual([r["name"] for r in jumps], ["E 5th St", "Southridge Dr", "Pack Saddle Pass"])
        for name, extent in (("Buffalo Pass", ""), ("Buffalo Pass, Berkley Ave and Aldford Dr", ""), ("Berkley Ave and Cannonleague Dr", ""), ("Pack Saddle Pass", "")):
            self.assertGreaterEqual(self.one(name, extent)["q"], 100)
        self.assertEqual(self.one("Airport Blvd", "MLK")["killed_or_seriously_hurt"], "7")
        self.assertEqual(self.one("North Lamar Blvd", "Parmer")["killed_or_seriously_hurt"], "4")
        least = min(self.rows, key=lambda r: int(r["commuters_using"]))
        self.assertIn("Fewer commuters", least["note"])
        self.assertIn("More commuters use it than any other weak project", max(self.weak, key=lambda r: int(r["commuters_using"]))["note"])
        self.assertIn("most easy rides of any weak project", max(self.weak, key=lambda r: int(r["commuters_gaining"]))["note"])

    def test_numbers_in_the_notes_column(self):
        for r in self.rows:
            if m := re.search(r"([\d,]+) commuters", r["note"]):
                self.assertAlmostEqual(int(m[1].replace(",", "")), int(r["commuters_using"]), delta=10, msg=r["name"])
            if m := re.search(r"([\d,]+) cars a day", r["note"]):
                self.assertAlmostEqual(int(m[1].replace(",", "")), int(r["cars_a_day"]), delta=max(50, 0.03 * int(r["cars_a_day"])), msg=r["name"])

    def test_write_up(self):
        cost, worth = (sum(f(r) for r in self.weak) for f in (lambda r: float(r["cost_musd"]), lambda r: float(r["cost_musd"]) * max(r["p"], r["q"]) / 100))
        self.assertIn(f"They cost about ${cost:.0f}M for what about ${worth:.0f}M buys", self.notes)
        self.assertIn(f"{len(self.rows)} projects, {sum(float(r['miles']) for r in self.rows):.0f} miles, about ${sum(float(r['cost_musd']) for r in self.rows):.0f}M", self.notes)
        done = sum(r["status"].startswith("Finished") for r in self.weak)
        self.assertIn(f"{WORDS[done].capitalize()} of the {len(self.weak)} are finished and {WORDS[len(self.weak) - done]} are on the way", self.notes)
        for text, f in (("Beat our bar", lambda v: v >= 100), ("At least half of it", lambda v: 50 <= v < 100), ("Under half", lambda v: v < 50)):
            self.assertIn(f"| {text} | {sum(f(r['p']) for r in self.rows)} | {sum(f(r['q']) for r in self.rows)} |", self.notes)
        airport = sum(float(r["cost_musd"]) for r in self.weak if r["name"] == "Airport Blvd")
        self.assertIn(f"Its three weak pieces cost ${airport:.1f}M", self.notes)

    def test_map_data_matches_the_table(self):
        self.assertEqual([(r["n"], r["c"], r["p"], r["q"]) for r in self.data["rows"]], [(r["name"], float(r["cost_musd"]), r["p"], r["q"]) for r in self.rows])
        self.assertEqual([r["id"] for r in self.data["rows"]], list(range(len(self.rows))))
        self.assertTrue(all(r["g"] and min(map(len, r["g"])) >= 4 for r in self.data["rows"]))

    def test_no_personal_details(self):
        for f in (cp.FACTS, cp.OUT, cp.LEFT, ROOT / "docs/city-projects/data.js"):
            self.assertNotIn("@", f.read_text(encoding="utf-8"))

    def test_it_stands_alone(self):
        """Only people who know the address should find it: no page links to it, and search engines are asked to skip it."""
        for p in (ROOT / "docs").rglob("*.html"):
            if p.parent.name != "city-projects":
                self.assertNotIn("city-projects", p.read_text(encoding="utf-8"), p)
        self.assertIn('<meta name="robots" content="noindex" />', self.page)
        self.assertNotIn("<nav", self.page)


if __name__ == "__main__":
    unittest.main()
