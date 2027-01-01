"""The shared referee: how many trips does a package of units actually unlock?

Every optimizer and every baseline is scored here, on the full street network with real routing, so no
method grades its own work. Three guards against fooling ourselves:

  * each trip set is split into two fixed random halves; optimize on ``fold == 0``, report ``fold == 1``;
  * commutes from other years (2019, 2022) are never used to optimize, only to score;
  * the everyday-trip model is scored separately from commutes.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from atx_bike.packages.problem import Problem

BUDGETS_MI = (10, 25, 50, 75, 100, 150, 200, 300, 400)


def score(prob: Problem, built, *, start: str = "pipeline", trips=None) -> dict:
    """Percent of trips with a calm, direct route once ``built`` units are added to the ``start`` network."""
    op = prob.open_edges(built, start=start)
    out = {}
    if built is not None:
        b = np.asarray(built)
        out["miles"] = float(prob.units["miles"].to_numpy()[b].sum())
        out["units"] = int(b.sum() if b.dtype == bool else len(b))
    for nm in trips or prob.trips:
        t = prob.trips[nm]
        ok = prob.unlocked(nm, op)
        out[f"{nm}_pct"] = 100.0 * float(t.w[ok].sum()) / t.total
        for f in (0, 1):
            m = t.fold == f
            out[f"{nm}_pct_fold{f}"] = 100.0 * float(t.w[ok & m].sum()) / float(t.w[m].sum())
    return out


def take(prob: Problem, order, budget_mi: float) -> np.ndarray:
    """First units of ``order`` that fit in ``budget_mi``; a unit that would overshoot is skipped, not split."""
    mi = prob.units["miles"].to_numpy()
    left, keep = float(budget_mi), []
    for i in order:
        if mi[i] <= left:
            keep.append(int(i)); left -= mi[i]
        if left < 0.02:
            break
    return np.asarray(keep, dtype=np.int64)


def curve(prob: Problem, order, *, budgets=BUDGETS_MI, start: str = "pipeline", trips=None) -> pd.DataFrame:
    return pd.DataFrame([{"budget_mi": b, **score(prob, take(prob, order, b), start=start, trips=trips)} for b in budgets])


def buildable(prob: Problem) -> np.ndarray:
    """Units that are not already funded."""
    return np.flatnonzero(~prob.units["pipeline"].to_numpy())


def eligible(prob: Problem, menu: str = "plan") -> np.ndarray:
    """What a package may choose from.

    ``plan``: unfunded units inside Austin that the adopted Bike Plan already makes low-stress, plus short
    unnamed links (<= 0.08 mi: turn lanes, slip links) a project would absorb at its ends. This is the main
    menu, because a bond can fund it without amending the plan.
    ``any``: every unfunded high-stress unit inside Austin, in the plan or not.
    """
    u = prob.units
    ok = ~u["pipeline"] & (u["austin_share"] >= 0.5)
    if menu == "plan":
        ok &= (u["plan_share"] >= 0.5) | ((u["kind"] == "unnamed") & (u["miles"] <= 0.08))
    elif menu != "any":
        raise ValueError(menu)
    return np.flatnonzero(ok.to_numpy())


def objective(result: dict, *, fold: int | None = None) -> float:
    """The one number packages compete on: the mean of the commute and everyday unlocked shares."""
    s = "" if fold is None else f"_fold{fold}"
    return 0.5 * (result[f"commute_pct{s}"] + result[f"everyday_pct{s}"])


def city_scenario3(prob: Problem, cfg=None) -> np.ndarray:
    """The City's May 2026 Scenario 3 score per unit (mile-weighted over its edges; NaN where it has none)."""
    if "s3" not in prob.cache:
        import geopandas as gpd

        from atx_bike.config import load_config
        from atx_bike.spatial import conflate_lines_by_buffer_and_bearing

        cfg = cfg or load_config()
        e = gpd.read_parquet(cfg.processed_dir / "austin_network_edges.parquet", columns=["edge_id", "geometry"])
        e = e.set_index("edge_id").loc[prob.edge_id].reset_index()
        hs = e[prob.edge_unit >= 0]
        s3 = gpd.read_parquet(cfg.raw_dir / "coa" / "aaa_unfunded_priority_2026.parquet").to_crs(cfg.metric_crs)
        m = pd.to_numeric(conflate_lines_by_buffer_and_bearing(hs, s3, ["Scenario_3_score"], buffer_m=20.0)["Scenario_3_score"], errors="coerce")
        d = pd.DataFrame({"unit": prob.edge_unit[hs.index], "s": m.to_numpy(float), "mi": prob.edge_miles[hs.index]}).dropna()
        g = d.assign(x=d["s"] * d["mi"]).groupby("unit")[["x", "mi"]].sum()
        out = np.full(len(prob.units), np.nan)
        out[g.index] = (g["x"] / g["mi"]).to_numpy()
        prob.cache["s3"] = out
    return prob.cache["s3"]


def baseline_orders(prob: Problem, *, menu: str = "plan", seed: int = 0) -> dict[str, np.ndarray]:
    """Orders a package has to beat, all restricted to the same ``menu``."""
    can = eligible(prob, menu)
    rk = prob.units.loc[can]
    has = rk["bike_first_prop_rank"].notna()
    s3 = pd.Series(city_scenario3(prob)[can], index=can).dropna()
    return {
        "site_ranking": rk[has].sort_values("bike_first_prop_rank").index.to_numpy(),
        "site_ranking_unweighted": rk[has].sort_values("bike_first_main_rank").index.to_numpy(),
        "city_scenario3": s3.sort_values(ascending=False, kind="stable").index.to_numpy(),
        "random": np.random.default_rng(seed).permutation(can[(rk["plan_share"] >= 0.5).to_numpy()]) if menu == "plan"
        else np.random.default_rng(seed).permutation(can),
    }
