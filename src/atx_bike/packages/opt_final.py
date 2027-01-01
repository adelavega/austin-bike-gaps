"""Choose the $40M list: which streets first, when only finished work and work under construction counts as done.

    for p in main high no_diets rail; do PYTHONPATH=src python -m atx_bike.packages.opt_final $p & done; wait   # ~8 min
    PYTHONPATH=src python -m atx_bike.packages.opt_final half                                                   # needs main
    PYTHONPATH=src python -m atx_bike.packages.opt_final report

Same search and trip counter as ``opt_dollars``, on the network and prices from ``corrections``. Chosen on half of the
trips, reported on the other half. Writes to ``data/outputs/packages/opt_final/``.

  main      the list
  high      every price at its high end
  no_diets  streets that would lose a traffic lane get a path instead
  rail      streets that light rail and the I-35 rebuild will tear up are back on the menu
  half      no project shorter than half a mile
"""

from __future__ import annotations

import json
import pickle
import sys

import numpy as np
import pandas as pd

from atx_bike.packages import corrections as cr
from atx_bike.packages import opt_dollars as od
from atx_bike.packages.referee import city_scenario3, eligible, objective, score

OUT = od.ROOT / "opt_final"
PARTS = ("main", "high", "no_diets", "rail", "half")


def _prices(part: str, P, c) -> np.ndarray:
    cost = c["cost"].to_numpy()
    if part == "high":
        return c["high"].to_numpy()
    if part == "no_diets":
        return np.where(c["treatment_class"] == 4, np.maximum(cost, cr.PATH_PER_MILE * P.units["miles"].to_numpy()), cost)
    return cost


def search(part: str) -> None:
    P, c = cr.load(keep_rail=part == "rail")
    can, cost = eligible(P, "plan"), _prices(part, P, c)
    if part == "half":
        m = pickle.loads((OUT / "main.pkl").read_bytes())
        st, lead = od.Streets(P), od.strict(m["order"], cost, 40.0)
        r = max((od.practical(m["pool"], st, cost, lead, 40.0, gap_rule=None, seed=s) for s in (0,)),
                key=lambda x: objective(score(P, x, trips=["commute", "everyday"]), fold=0))
        out = {"40": r}
    else:
        r = od.solve(P, can, cost)
        if part == "main":
            (OUT / "main.pkl").write_bytes(pickle.dumps(r, protocol=5))
        out = {"order": r["order"]} | {str(b): od.strict(r["order"], cost, b) for b in od.BUDGETS}
    (OUT / f"{part}.json").write_text(json.dumps({k: [int(i) for i in v] for k, v in out.items()}))


def rivals(P, c, budget: float = 40.0) -> dict[str, list[np.ndarray]]:
    """Other ways to order the same menu, each given the same money. Random orders are drawn five times."""
    can, cost, mi = eligible(P, "plan"), c["cost"].to_numpy(), P.units["miles"].to_numpy()
    u = P.units.loc[can]
    seg = u[u["bike_first_prop_rank"].notna()]
    by = lambda s: s.sort_values(ascending=False, kind="stable").index
    s3 = pd.Series(city_scenario3(P)[can], index=can).dropna()
    plan = can[(u["plan_share"] >= 0.5).to_numpy()]
    rnd = [np.random.default_rng(s).permutation(plan) for s in range(5)]
    o = {"Site ranking, top down": [seg.sort_values("bike_first_prop_rank").index], "City Scenario 3 ranking, top down": [by(s3)],
         "Site score divided by cost": [by(seg["bike_first_prop_score"] / cost[seg.index])],
         "Site score divided by cost per mile": [by(seg["bike_first_prop_score"] / (cost[seg.index] / mi[seg.index]))],
         "City Scenario 3 score divided by cost": [by(s3 / cost[s3.index])],
         "Cheapest first": [r[np.argsort((cost[r] / mi[r]).round(3), kind="stable")] for r in rnd], "Random plan streets": rnd}
    return {k: [od.spend(x, cost, budget) for x in v] for k, v in o.items()}


def report() -> None:
    P, c = cr.load()
    cost, high = c["cost"].to_numpy(), c["high"].to_numpy()
    J = lambda x: objective(score(P, np.asarray(x, np.int64), trips=["commute", "everyday"]), fold=1)
    saved = {p: json.loads((OUT / f"{p}.json").read_text()) for p in PARTS if (OUT / f"{p}.json").exists()}
    start, full = J([]), J(eligible(P, "plan"))
    main = saved["main"]["40"]
    kept = json.loads((od.ROOT / "final_package.json").read_text())["units"]   # what is left after the street checks
    print(f"start {start:.2f}, whole unbuilt plan {full:.2f} for ${cost[eligible(P, 'plan')].sum():,.0f}M")
    rows = [("As chosen", J(main), cost[main].sum()), ("This list, after street checks", J(kept), cost[kept].sum())]
    rows += [(k, np.mean([J(x) for x in v]), np.mean([cost[x].sum() for x in v])) for k, v in rivals(P, c).items()]
    for p, name in (("half", "Only projects of half a mile or more"), ("high", "Every price at the high end"), ("no_diets", "No road diets, paths built instead")):
        if p in saved:
            rows.append((name, J(saved[p]["40"]), _prices(p, P, c)[saved[p]["40"]].sum()))
    if "rail" in saved:
        Q, _ = cr.load(keep_rail=True)
        x = saved["rail"]["40"]
        rows.append(("Rail and I-35 streets allowed", objective(score(Q, np.asarray(x), trips=["commute", "everyday"]), fold=1), cost[x].sum()))
    r = pd.DataFrame(rows, columns=["list", "score", "spent"])
    r["points"] = r["score"] - start
    r["share_of_gain"] = r["points"] / r["points"].iloc[0]
    r.to_csv(OUT / "report.csv", index=False)
    print(r.round(3).to_string(), f"\nthis list at high prices: ${high[kept].sum():.0f}M")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    part = sys.argv[1] if len(sys.argv) > 1 else "report"
    report() if part == "report" else search(part)
