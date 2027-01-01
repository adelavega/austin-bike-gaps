"""Does a package still win when the rule for "unlocked" changes?

The 1.30x detour limit is a planning standard, not something ridership data confirmed (see
research/val_metrobike.md). So every package and baseline is re-scored under other rules, with nothing
re-optimized:

  * detour limits of 1.10x, 1.20x, 1.50x and 2.00x;
  * a gradual rule with no cut-off: a trip counts (direct / calm distance) squared, or ^0.4 (the bikeshare curve);
  * only the most stressful streets (LTS 4) block a rider, so LTS 3 streets are already usable;
  * commutes from 2019 and 2022, which no method ever saw.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

import atx_bike.packages.problem as pp
from atx_bike.config import load_config
from atx_bike.packages.referee import baseline_orders, take

TRIPS = ("commute", "everyday")
MAX_RATIO = 2.0


def _ratios(prob, name, edge_open):
    """Calm distance over direct distance, out to ``MAX_RATIO`` (``inf`` beyond)."""
    keep, pp.DETOUR_MAX = pp.DETOUR_MAX, MAX_RATIO
    try:
        return prob.distances(name, edge_open) / prob.trips[name].direct
    finally:
        pp.DETOUR_MAX = keep


def rule_scores(prob, built, *, free_edges=None) -> dict:
    """Score one package under every rule. Shares are percent of trips on the held-out half (fold 1)."""
    op = prob.open_edges(built)
    out: dict[str, float] = {}

    def add(tag, f, r, t, m):
        out[tag] = out.get(tag, 0.0) + 0.5 * 100.0 * float((f(r) * t.w)[m].sum()) / float(t.w[m].sum())

    for nm in TRIPS:
        t = prob.trips[nm]
        m = t.fold == 1
        r = _ratios(prob, nm, op)
        for lim in (1.10, 1.20, 1.30, 1.50, 2.00):
            add(f"limit {lim:.2f}x", lambda x, k=lim: x < k, r, t, m)
        add("gradual, squared", lambda x: np.where(np.isfinite(x), np.maximum(x, 1.0) ** -2.0, 0.0), r, t, m)
        add("gradual, bikeshare ^0.4", lambda x: np.where(np.isfinite(x), np.maximum(x, 1.0) ** -0.4, 0.0), r, t, m)
        if free_edges is not None:
            add("only LTS 4 blocks", lambda x: x < 1.30, _ratios(prob, nm, op | free_edges), t, m)
    for y in ("commute_2022", "commute_2019"):
        t = prob.trips[y]
        out[y] = 100.0 * float(t.w[_ratios(prob, y, op) < 1.30].sum()) / t.total
    return out


def run(budgets=(25, 50, 100), packages: dict | None = None) -> pd.DataFrame:
    cfg = load_config()
    prob = pp.load_problem(cfg)
    lts = pd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet",
                          columns=["edge_id", "lts_built_today"]).drop_duplicates("edge_id").set_index("edge_id")["lts_built_today"]
    lts3 = (lts.reindex(prob.edge_id) == 3).to_numpy()
    sets = {("start", 0): np.array([], dtype=np.int64)}
    base = baseline_orders(prob)
    for b in budgets:
        for k in ("random", "city_scenario3", "site_ranking"):
            sets[(k, b)] = take(prob, base[k], b)
        for who, pk in (packages or {}).items():
            if str(b) in pk:
                sets[(who, b)] = np.asarray(pk[str(b)], dtype=np.int64)
    rows = [{"who": w, "budget_mi": b, "miles": float(prob.units["miles"].to_numpy()[s].sum()), **rule_scores(prob, s, free_edges=lts3)}
            for (w, b), s in sets.items()]
    return pd.DataFrame(rows)


if __name__ == "__main__":
    out_dir = load_config().outputs_dir / "packages"
    pk = {}
    for team in ("opt_mincut", "opt_search"):
        f = out_dir / team / "packages.json"
        if f.exists():
            pk[team] = json.loads(f.read_text())["plan"]
    d = run(packages=pk)
    d.to_csv(out_dir / "robustness.csv", index=False)
    print(d.set_index(["budget_mi", "who"]).sort_index().round(1).T.to_string())
