"""The street-by-street cost estimates: that they cover every project, add up, and do what the write-up says they do."""
import unittest

import numpy as np
import pandas as pd

from atx_bike.packages import costs as k

COSTS = pd.read_csv("research/project_costs.csv")
CHECK = pd.read_csv("research/project_costs_check.csv")
PRICES = pd.read_csv("research/unit_prices.csv")


def block(**x):
    t = dict(length_ft=5280.0, sides=2, kind="posts", cls=3, lanes=4.0, side_street_legs=8.0, driveways=10, driveway_ft=300.0, bus_stops=2, signals=2.0, steep=0.0, rise_ft=0.0, sidewalk_ft=8000.0,
             inlets=10, creeks=0, bridge_ft=0.0, canopy=0.2, short_ft=0.0) | x
    return pd.DataFrame([t])


def usd(**x):
    return k.cost(block(**x)).sum(axis=1).iloc[0]


class ProjectCosts(unittest.TestCase):
    def test_every_project_has_a_price(self):
        for which, f in (("ranked", "one_list.csv"), ("high cost", "high_cost_projects.csv")):
            assert (COSTS["list"] == which).sum() == len(pd.read_csv(k.RESEARCH / f))
        assert (COSTS["low_musd"] <= COSTS["likely_musd"]).all() and (COSTS["likely_musd"] <= COSTS["high_musd"]).all()
        assert COSTS["likely_musd"].min() >= 0.05

    def test_prices_are_in_order(self):
        assert (PRICES["low"] <= PRICES["likely"]).all() and (PRICES["likely"] <= PRICES["high"]).all()
        assert PRICES["assumed"].sum() == PRICES["source"].str.startswith("our assumption").sum()

    def test_busier_streets_cost_more(self):
        assert usd(kind="path") > usd(kind="curb") > usd(kind="posts") > usd(kind="posts", cls=2)
        for x in (dict(signals=4.0), dict(bus_stops=5)):
            assert usd(**x) > usd() and usd(kind="path", **x) > usd(kind="path")
        for x in (dict(steep=0.3, rise_ft=4.0), dict(short_ft=4.0), dict(driveway_ft=1500.0), dict(creeks=2), dict(bridge_ft=100.0)):
            assert usd(kind="path", **x) > usd(kind="path")
        assert abs(usd(kind="path", sides=1) / usd(kind="path") - 0.5) < 0.1

    def test_detail_beats_a_flat_price_for_lanes_and_not_for_paths(self):
        miss = lambda t, c: np.log(t[c]).abs().median()
        lane, path = CHECK[CHECK["kind"] != "path"], CHECK[CHECK["kind"] == "path"]
        assert miss(lane, "ours_over_recorded") < 0.6 * miss(lane, "flat_over_recorded")
        assert miss(path, "ours_over_recorded") > 0.9 * miss(path, "flat_over_recorded")      # why paths keep the flat price in a ranking


if __name__ == "__main__":
    unittest.main()
