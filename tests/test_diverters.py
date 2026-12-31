"""The South 5th filters must close whole lines, and must not cut anyone off."""
import unittest

import numpy as np

from atx_bike.greenways.diverter_net import S5

READY = (S5 / "od_page_2015.npy").exists() and (S5 / "seg0.parquet").exists()


@unittest.skipUnless(READY, "needs the South 5th street and trip files in data/raw/s5")
class Diverters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from atx_bike.greenways.diverter_model import Model
        from atx_bike.greenways.diverter_plans import Plans

        cls.m = Model(draws=1)
        cls.P = Plans(cls.m)
        cls.od = np.load(S5 / "od_page_2015.npy")

    def cut_off(self, items):
        """Daily car trips with no way through."""
        ft, fs, _ = self.P.build(items)
        return float((self.od * (self.m.route(ft, fs)["arr"] < 0).mean(1)).sum())

    def test_no_local_way_around_a_filter(self):
        """With all nine closed, the two halves of a filtered block meet only by way of a main street."""
        import networkx as nx
        from atx_bike.greenways.diverter_options import MIDDLE, NORTH, SOUTH

        s, shut = self.m.s, {i[1] for i in NORTH + MIDDLE + SOUTH}
        self.assertEqual(len(shut), 9)
        g = nx.Graph()
        for i, r in enumerate(s.itertuples()):
            if self.m.rank[i] >= 4 or r.gate or r.name in ("West Oltorf Street", "South 1st Street"):
                continue
            mid = f"mid{r.block}"
            a, b = ((n, r.half) if r.block in shut and n == mid else n for n in (r.a, r.b))
            g.add_edge(a, b)
        main = {n for i, r in enumerate(s.itertuples()) if self.m.rank[i] >= 4 for n in (r.a, r.b)}
        g.remove_nodes_from([n for n in main if n in g])
        for b in shut:
            u, v = [k for k in g if isinstance(k, tuple) and k[0] == f"mid{b}"]
            self.assertFalse(nx.has_path(g, u, v), f"block {b} has a way around on local streets")

    def test_everyone_can_still_drive(self):
        from atx_bike.greenways.diverter_options import OPTIONS

        lost = {k: self.cut_off(OPTIONS[k]) for k in ("today", "filters", "comox")}
        self.assertAlmostEqual(lost["filters"], lost["today"], delta=1)
        self.assertAlmostEqual(lost["comox"], lost["today"], delta=1)


if __name__ == "__main__":
    unittest.main()
