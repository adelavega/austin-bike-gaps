"""The South 5th closures must stop through driving, and must not cut anyone off."""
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

    def test_half_closures_block_one_way_only(self):
        """Every turn into a half closure is shut, cars can still leave that way, and no block becomes one-way."""
        from atx_bike.greenways.diverter_options import HALF, MARY

        s, E, F = self.m.s, self.P.E, self.P.F
        self.assertEqual(len(HALF), 7)
        ft, fs, _ = self.P.build(HALF + MARY)
        self.assertFalse(fs.any())
        for _, block, heading in HALF + MARY:
            corner = self.P.upstream(block, heading)
            into = [2 * i + (s.a[i] != corner) for i in np.flatnonzero(s.block == block) if corner in (s.a[i], s.b[i])]
            self.assertEqual(len(into), 1)
            self.assertTrue(ft[F == into[0]].all(), f"cars can still enter block {block} heading {heading}")
            self.assertTrue((~ft[E == (into[0] ^ 1)]).any(), f"cars cannot leave block {block}")

    def test_smallest_plans_are_on_south_5th_only(self):
        """The three-diverter plan stays on South 5th and is part of the seven, so it can be built first."""
        from atx_bike.greenways.diverter_options import HALF, THREE, TWO

        s = self.m.s
        self.assertEqual((len(TWO), len(THREE)), (2, 3))
        self.assertTrue(set(TWO) < set(THREE) < set(HALF))
        self.assertEqual({n for _, b, _ in THREE for n in s.name[s.block == b]}, {"South 5th Street"})

    def test_route_runs_to_banister(self):
        s = self.m.s
        ends = {n for i in self.P.route for n in (s.a[i], s.b[i])}
        for a, b in (("Dawson Road", "Barton Springs Road"), ("Garden Villa Lane", "Banister Lane")):
            self.assertTrue(ends & set(self.P.node(a, b)))
        self.assertAlmostEqual(sum(s.m[i] for i in self.P.route) / 1609.344, 2.7, delta=0.15)

    def test_everyone_can_still_drive(self):
        from atx_bike.greenways.diverter_options import OPTIONS

        lost = {k: self.cut_off(OPTIONS[k]) for k in ("today", "three", "two", "half", "half_mary", "filters", "comox")}
        self.assertAlmostEqual(lost["three"], lost["today"], delta=1)
        self.assertAlmostEqual(lost["two"], lost["today"], delta=1)
        self.assertAlmostEqual(lost["half"], lost["today"], delta=1)
        self.assertAlmostEqual(lost["half_mary"], lost["today"], delta=1)
        self.assertAlmostEqual(lost["filters"], lost["today"], delta=1)
        self.assertAlmostEqual(lost["comox"], lost["today"], delta=1)


if __name__ == "__main__":
    unittest.main()
