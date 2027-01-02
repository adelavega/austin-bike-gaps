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
        self.assertLessEqual({r["status"] for r in self.gaps}, {"first", "second", "later", "building", "funded", "rail", "bridge", "frontage", "noplan", "cost", "little", "missed"})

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


class Funded(unittest.TestCase):
    """City projects that likely have money already: never on our lists, labeled on the gap map, and hidden on the map until someone asks."""

    def setUp(self):
        self.paid, self.left, self.gaps = read("funded_projects.csv"), read("not_funded_projects.csv"), read("gap_status.csv")
        self.units = {u for r in self.paid for u in r["units"].split()}

    def test_none_is_on_a_list(self):
        for f in ("one_list.csv", "high_cost_projects.csv"):
            for r in read(f):
                self.assertFalse(self.units & set(r["units"].split()), (f, r.get("name") or r.get("street")))

    def test_their_gaps_say_so(self):
        for g in self.gaps:
            on = bool(self.units & set(g["units"].split()))
            self.assertEqual(g["status"] == "funded", on and g["status"] != "rail", g["street"])
        by = {g["street"]: g["status"] for g in self.gaps}
        for s in ("S Lamar Blvd (Menchaca Rd to Bluebonnet Ln)", "E 51st St (Mueller Blvd to Aldrich St)", "E Highland Mall Blvd (Highland Campus Dr to Middle Fiskville Rd)"):
            self.assertEqual(by[s], "funded", s)

    def test_projects_on_hold_or_only_studied_do_not_count(self):
        by = {g["street"]: g["status"] for g in self.gaps}
        for r in self.left:
            self.assertFalse(self.units & set(r["units"].split()), r["street"])
        self.assertNotEqual(by["Quicksilver Blvd (Bluff Springs Rd to Jenibeth Ln)"], "funded")
        self.assertIn("South 5th", {r["name"] for r in read("one_list.csv")})            # on the City's plan, but for signs and markings only

    def test_the_map_has_them_behind_a_switch_that_starts_off(self):
        js = (DOCS / "spending-map" / "data.js").read_text()
        d = json.loads(js[js.index("{"):js.rindex("}") + 1])
        self.assertEqual([r["street"] for r in self.paid], [f["s"] for f in d["paid"]])
        for f in d["paid"]:
            self.assertTrue(f["p"] and f["h"] and f["w"] and f["u"].startswith("https://"), f["s"])
        self.assertIn("paid = false", (DOCS / "spending-map" / "map.js").read_text())
        for page in ("index.html", "spending-plan.html"):
            self.assertRegex((DOCS / page).read_text(), r'id="paid"[^>]*aria-checked="false"')
        self.assertEqual((DOCS / "spending-plan.html").read_text().count("data-paid="), len(self.paid))


class HighCost(unittest.TestCase):
    """Left off for their price alone, and worth a lot. Numbered by people helped. The landing map's switch adds only the top 10."""

    def setUp(self):
        self.high, self.gaps = read("high_cost_projects.csv"), {r["segment_id"]: r for r in read("gap_status.csv")}

    def test_they_help_many_people_and_only_the_price_is_wrong(self):
        self.assertGreater(len(self.high), 3)
        for r in self.high:
            self.assertGreaterEqual(float(r["commuters"]), 100, r["street"])
            self.assertLess(float(r["adds_per_musd"]), float(r["adds_per_musd_quick"]), r["street"])

    def test_north_lamar_stays_for_safety(self):
        r, = [r for r in self.high if r["street"] == "N Lamar Blvd" and "Parmer" in r["from"]]
        self.assertEqual(int(r["killed_or_seriously_hurt"]), max(int(x["killed_or_seriously_hurt"]) for x in self.high))
        self.assertEqual({self.gaps[s]["treatment_class"] for s in r["segments"].split()}, {"6"})                       # a path behind the curb
        self.assertEqual({x["street"] for x in self.high if x["kept_for"]} - {"N Lamar Blvd"}, set())

    def test_they_are_numbered_by_people_helped(self):
        js = (DOCS / "spending-map" / "data.js").read_text()
        shown = [(h["s"], h["n"]) for h in json.loads(js[js.index("{"):js.rindex("}") + 1])["high"]]
        self.assertEqual(shown, [(r["street"], round(float(r["commuters"]))) for r in self.high])
        self.assertEqual([n for _, n in shown], sorted((n for _, n in shown), reverse=True))
        page = (DOCS / "spending-plan.html").read_text()
        rows = json.JSONDecoder().raw_decode(page, page.index("const SPEND_DATA = ") + 19)[0]["high"]                  # the orange rows of the one table
        self.assertEqual([(r["n"], r["name"], r["comm"]) for r in rows], [(i, *x) for i, x in enumerate(shown, 1)])
        self.assertTrue(all(r["dist"] for r in rows))

    def test_the_landing_map_shows_only_the_top_ones(self):
        js, page = (DOCS / "spending-map" / "map.js").read_text(), (DOCS / "index.html").read_text()
        self.assertIn("const TOP = 10, known = i => DETAIL || i < TOP", js)
        self.assertIn("Show top high-cost, high-impact projects", page)
        self.assertIn("N Lamar Blvd", [r["street"] for r in self.high[:10]])

    def test_none_is_on_the_list_or_held_back(self):
        taken = {u for r in read("one_list.csv") for u in r["units"].split()}
        for r in self.high:
            self.assertFalse(taken & set(r["units"].split()), r["street"])
            for g in r["segments"].split():
                self.assertNotIn(self.gaps[g]["status"], ("rail", "building", "bridge", "frontage", "noplan", "funded", "first", "second", "later"), g)


class Frontage(unittest.TestCase):
    """Freeway frontage roads are TxDOT's to plan, so none is on the list or among the high-cost projects, whatever its name."""

    def test_none_is_on_a_list(self):
        on = [(r.get("name") or r["street"], r["from"]) for f in ("one_list.csv", "high_cost_projects.csv") for r in read(f)]
        for name, start in on:
            self.assertNotRegex(name, r"Service Rd|Svrd|Frontage|Frntg|^E Anderson Ln|US Hwy 290", (name, start))
        self.assertNotIn(("E Koenig Ln", "Airport Blvd"), on)

    def test_txdot_highways_are_not_high_cost_projects(self):
        self.assertNotIn("E Parmer Ln", {h["street"] for h in read("high_cost_projects.csv")})            # 65 mph

    def test_their_gaps_say_so(self):
        gaps = read("gap_status.csv")
        east = {g["status"] for g in gaps if g["street"].startswith("E Anderson Ln")}
        self.assertEqual(east, {"frontage"})
        by = {g["street"]: g["status"] for g in gaps}
        self.assertEqual(by["E Koenig Ln (Airport Blvd to Clayton Ln)"], "frontage")
        for s in ("W Koenig Ln", "N Lamar Blvd", "Burnet Rd (Allandale", "E MLK Jr Blvd"):                    # state or busy roads, but not beside a freeway
            self.assertFalse([k for k, v in by.items() if k.startswith(s) and v == "frontage"], s)

    def test_the_bike_plan_page_does_not_name_them_as_gaps(self):
        page, gaps = (DOCS / "evaluation.html").read_text(), read("gap_status.csv")
        named = re.findall(r'\{ rk: \d+, name: "([^"]+)"', page[page.index("const BLIND"):page.index("let activeGrad")])
        self.assertEqual(len(named), 16)
        for n in named:
            self.assertNotRegex(n, r"^[EW] Anderson Ln|^N Ranch Rd 620")
        top = [g for g in gaps if int(g["gap_rank"]) <= 100 and g["status"] == "frontage"]
        self.assertTrue(top)
        self.assertNotIn("frontage-free", page)


class AAAMap(unittest.TestCase):
    """Projects that are mostly missing from the City's All Ages and Abilities map, and the three the landing page names."""

    def setUp(self):
        self.off, self.one, self.high = read("off_aaa_map.csv"), {r["rank"]: r for r in read("one_list.csv")}, read("high_cost_projects.csv")
        js = (DOCS / "spending-map" / "data.js").read_text()
        self.map = json.loads(js[js.index("{"):js.rindex("}") + 1])

    def test_the_table_matches_the_lists(self):
        for r in self.off:
            self.assertLess(float(r["on_aaa_map"]), 0.5, r["street"])
            if r["rank"]:
                p = self.one[r["rank"]]
                self.assertEqual((r["street"], r["from"], r["to"], r["cost_musd"]), (p["name"], p["from"], p["to"], p["cost_musd"]))
                self.assertEqual(r["show"], "p" + r["rank"])
            else:
                self.assertTrue(any(h["street"] == r["street"] and r["show"] in h["segments"] for h in self.high), r["street"])
        names = {r["street"] for r in self.off}
        self.assertLessEqual({"S 1st St", "W 24th St", "N Lamar Blvd"}, names)
        self.assertFalse({"South 5th", "Burnet Rd", "Barton Springs Rd", "Quicksilver Blvd"} & names)        # on the City's map

    def test_the_maps_say_it_on_each_one(self):
        said = [x for x in self.map["list"] + self.map["high"] if "na" in x]
        self.assertEqual(len(said), len(self.off))
        self.assertLessEqual({"S 1st St", "W 24th St", "N Lamar Blvd"}, {x["s"] for x in said})

    def test_only_the_bike_plan_page_talks_about_it(self):
        for name in ("index.html", "spending-plan.html"):
            page = (DOCS / name).read_text()
            self.assertNotIn("missing from the City's AAA map</h2>", page)
            self.assertNotIn('id="not-on-aaa"', page)

    def test_bike_plan_page_has_the_table(self):
        page = (DOCS / "evaluation.html").read_text()
        part = page[page.index('id="not-on-aaa"'):page.index("end of missing from the AAA map")]
        for r in self.off:
            named = r["kind"] != "quiet street" and float(r["more_easy_commuters"]) >= 90 and float(r["state_road_share"]) < 0.5
            self.assertEqual(f'href="spending-plan.html#{r["show"]}"' in part, named, r["street"])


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

    def test_details_page_says_how_each_project_is_built(self):
        js = (DOCS / "spending-map" / "data.js").read_text()
        d = json.loads(js[js.index("{"):js.rindex("}") + 1])
        page = (DOCS / "spending-plan.html").read_text()
        for r, x in zip(read("one_list.csv"), d["list"]):
            self.assertIn(x["y"], ("in", "off", "nb"))
            self.assertEqual(x["y"] == "nb", r["kind"] == "quiet street", r["name"])
            if x["y"] == "off":
                self.assertIn("behind", r["work"], r["name"])
            self.assertTrue(x["h"])
        self.assertIn('id="build-types"', page)

    def test_project_names_open_on_the_same_page_s_map(self):
        """The list on Spending Details sits under its own map, so its links stay there. The City's funded ones do the same by script."""
        page = (ROOT / "docs/spending-plan.html").read_text(encoding="utf-8")
        self.assertIn('<a href="#${at(r)}" data-show="${at(r)}"', page)
        self.assertNotIn('href="index.html#p', page)

    def test_high_prices_name_the_real_limit(self):
        """Burnet has room for a road diet, but too many cars for one. East William Cannon has six car lanes."""
        js = (DOCS / "spending-map" / "data.js").read_text()
        high = {(h["s"], h["a"]): h for h in json.loads(js[js.index("{"):js.rindex("}") + 1])["high"]}
        burnet = next(h for (s, _), h in high.items() if s == "Burnet Rd")
        self.assertIn("too many to take out a lane", burnet["w"])
        cannon = [h for (s, _), h in high.items() if "William Cannon" in s]
        self.assertTrue(cannon)
        self.assertTrue(any("six car lanes" in h["w"] for h in cannon))
        for h in high.values():
            self.assertEqual("borderline" in h["w"], bool(h["near"]), h["s"])
            self.assertIn("separate path behind the curb", h["w"], h["s"])

    def test_every_bikeway_has_a_page(self):
        for r in read("one_list.csv"):
            if r["kind"] == "quiet street" and r["name"] != "South 5th":
                slug = re.sub(r"[^a-z0-9]+", "-", r["name"].lower())
                self.assertTrue((DOCS / "bikeways" / f"{slug}.html").exists(), slug)


if __name__ == "__main__":
    unittest.main()
