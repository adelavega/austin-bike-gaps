"""The City's 2026 mobility plan: how it is worded on the site, and what we keep of it."""

import csv
import json
import re
import unittest
from pathlib import Path

from atx_bike.greenways.city_plan import LINES, TABLE, sentence

ROOT = Path(__file__).resolve().parents[1]


def plan(**k):
    return dict(name="x", program="bikeways", share=1.0, since=2024, phase="Active", design="Bike Lane - Protected One-Way", done="") | k


class CityPlan(unittest.TestCase):
    def test_wording(self):
        self.assertEqual(sentence(None), "")
        self.assertEqual(sentence(plan()), "On the City's 2026 mobility plan, as protected lanes. It is in planning or design.")
        self.assertTrue(sentence(plan(share=0.5)).startswith("Partly on"))
        self.assertIn("That part is finished", sentence(plan(share=0.5, phase="Complete")))
        self.assertIn("a tenth as much", sentence(plan(), off_street=True))
        self.assertIn("safety project", sentence(plan(program="safety", design="")))

    def test_no_personal_details(self):
        for f in (LINES, TABLE):
            self.assertNotRegex(f.read_text(encoding="utf-8"), r"[\w.]+@[\w.]+\.\w+")
        keys = {k for x in json.loads(LINES.read_text(encoding="utf-8"))["features"] for k in x["properties"]}
        self.assertEqual(keys, {"name", "program", "miles", "on_plan_since", "phase", "design", "finished"})

    def test_site_matches_the_plan(self):
        s = (ROOT / "docs/spending-map/data.js").read_text(encoding="utf-8")
        rows = {x["s"]: x for x in json.loads(s[s.index("{"):s.rindex("}") + 1])["list"]}
        self.assertTrue(rows["South 5th"]["cp"].startswith("On the City's 2026 mobility plan, but for signs and markings only"))     # a City project without building money says so
        self.assertNotIn("cp", rows["Monroe"])
        with TABLE.open(encoding="utf-8") as fh:
            old = sum(r["program"] == "bikeways" for r in csv.DictReader(fh))
        page = (ROOT / "docs/spending-plan.html").read_text(encoding="utf-8")
        self.assertEqual(int(re.search(r"including (\d+) bikeway projects", page)[1]), old)


if __name__ == "__main__":
    unittest.main()
