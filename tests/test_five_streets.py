"""The bikeway plans modeled block by block: closures work as drawn, nobody is cut off, and quick re-routing matches a full run."""
import json
import unittest
from pathlib import Path

import numpy as np

from atx_bike.greenways.area_net import AREAS, HOME

READY = all((HOME / a / f).exists() for a in AREAS for f in ("net.pkl", "od_2015.npy", "options.json"))


@unittest.skipUnless(READY, "needs the area files in data/raw/areas")
class FiveStreets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from atx_bike.greenways.area_model import Tester, model
        from atx_bike.greenways.area_options import OPTIONS, setup

        cls.options, cls.setup_ = OPTIONS, staticmethod(setup)
        cls.m = {a: model(a, draws=1) for a in ("woodhue", "lunar", "wilson", "east2nd", "monroe")}
        cls.od = {a: np.load(HOME / a / "od_2015.npy").astype(float) for a in cls.m}
        cls.T = {a: Tester(m, cls.od[a]) for a, m in cls.m.items()}

    def test_one_pick_each(self):
        for a, o in self.options.items():
            self.assertEqual([x.get("pick", False) for x in o.values()].count(True), 1, a)
            self.assertIn("calm", o, "every street is tested with cushions alone")

    def test_quick_answer_matches_a_full_run(self):
        """Only trips that touch a change are routed again. That must give the same cars as routing everyone again."""
        for a, m in self.m.items():
            o = next(x for x in self.options[a].values() if x.get("pick"))
            plan = self.setup_(m, o)[4]
            T = self.T[a]
            quick, lost = T.flow(plan)
            ban, shut = T.closures(plan)
            turns, states = np.zeros(len(ban), bool), np.zeros(m.n, bool)
            turns[T.o], states[shut] = ban, True
            keep = m.T["t"]
            m.T["t"] = keep + np.repeat(T.slower(plan), 2)
            full = m.two_way(m.flows(m.route(turns, states), self.od[a]))
            m.T["t"] = keep
            self.assertLess(np.abs(quick - full).max(), 1.0, a)
            self.assertLess(lost, 1, f"{a}: trips with no way through")

    def test_half_closures_stop_entry_only(self):
        for a, m in self.m.items():
            for o in self.options[a].values():
                plan = self.setup_(m, o)[4]
                ban, shut = self.T[a].closures(plan)
                self.assertEqual(len(shut), 0, "no block becomes one-way")
                for e in plan["enter"]:
                    corner = (self.T[a].to == e) & (m.s.block.values[self.T[a].frm >> 1] != m.s.block.values[e >> 1])
                    self.assertTrue(ban[corner].all(), f"{a}: cars can still drive in")
                    self.assertTrue((~ban[self.T[a].frm == (e ^ 1)]).any(), f"{a}: cars cannot drive out")

    def test_picks_meet_the_daily_limit(self):
        """By 2023 estimates every shared block is at or under 2,000 cars a day. By 2015 counts, all but Clawson's 0.1 mile."""
        for a in AREAS:
            o = json.loads((HOME / a / "options.json").read_text())
            p = next(x for x in o.values() if x.get("pick"))
            self.assertEqual(p["recent"]["grade"]["over_mi"], 0, a)
            self.assertLessEqual(p["2015"]["grade"]["over_mi"], 0.12 if a == "clawson" else 0, a)
            self.assertLessEqual(p["2015"]["longest"], 60, a)

    def test_no_closures_where_drivers_have_no_other_street(self):
        for a, o in self.options.items():
            for k, x in o.items():
                for c in x.get("close", ()):
                    self.assertNotIn(c[1], ("West Mary Street", "Hancock Drive", "Jefferson Street", "Medical Parkway", "Woodrow Avenue"), f"{a} {k}")

    def test_words_match_the_options(self):
        """Every report describes each option once and marks the same pick."""
        words = json.loads((Path(__file__).parents[1] / "research/greenways/reports.json").read_text())
        for a in AREAS:
            o = json.loads((HOME / a / "options.json").read_text())
            self.assertEqual(sorted(x["key"] for x in words[a]["options"]), sorted(k for k in o if k != "today"), a)
            self.assertEqual([x["key"] for x in words[a]["options"] if x.get("pick")], [k for k, x in o.items() if x.get("pick")], a)


if __name__ == "__main__":
    unittest.main()
