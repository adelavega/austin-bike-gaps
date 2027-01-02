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
        assert COSTS["likely_musd"].min() >= 0.05 and COSTS["cost_musd"].min() >= 0.05

    def test_the_lists_use_these_prices(self):
        """Lanes and quiet streets at the built-up price, paths at $6M a mile. A block two projects share is charged to the first one built."""
        one = pd.read_csv(k.RESEARCH / "one_list.csv").set_index(["name", "from"])
        c = COSTS[COSTS["list"] == "ranked"].set_index(["name", "from"]).reindex(one.index)
        off = (one["cost_musd"] - c["cost_musd"]).abs() > 0.002
        assert set(one.index[off].get_level_values(0)) <= {"Banister Ln", "Bluebonnet and Clawson"}, one.index[off]
        assert abs(one["cost_musd"].sum() - c["cost_musd"].sum()) < 0.25
        path = COSTS["what"].str.fullmatch(r"path behind the curb [\d.]+ mi")
        assert (COSTS.loc[path, "cost_musd"] / COSTS.loc[path, "miles"] - 6).abs().max() < 0.35
        lane = one[(one["kind"] == "protected lane") & ~one["work"].str.contains("behind")]
        assert abs(lane["cost_musd"].sum() / lane["miles"].sum() - 1.3) < 0.1                 # what the pages say

    def test_bikeway_pages_use_these_prices(self):
        """The geojson, the block-by-block plans and the list agree."""
        import json

        from atx_bike.greenways import area_options as ao
        assert (ao.COST["calm"], ao.COST["lane"], ao.COST["beacon"], ao.COST["half"]) == tuple(k.WHOLE[w][1] for w in ("slow street, a mile", "protected lane, a mile", "beacon", "half closure"))
        ranked = COSTS[COSTS["list"] == "ranked"].set_index("name")["cost_musd"]
        for f in json.loads((k.RESEARCH / "greenways" / "routes.geojson").read_text())["features"]:
            p = f["properties"]
            assert abs(p["cost_musd"] - ranked[p["name"]]) < 0.006, p["name"]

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
