"""The bond version of the question: which streets first when the limit is dollars, not miles?

Same network, trips, rules and search as ``opt_search``; each unit is charged its estimated cost instead of its
length. Uses the corrected everyday trips. Searches on fold 0, reports fold 1.

  1. best nested order at $15M, $40M, $75M and $150M, against rivals that spend the same money
  2. the same with streets SB 441 would block taken off the menu
  3. wrong costs: low, high, and 20 draws of independent errors up to x2; the units that survive are the robust core
  4. projects a city could let: contiguous stretches of one street, none shorter than half a mile
  5. how much rests on one-way streets, who controls the roads, and which districts get the money
"""

from __future__ import annotations

import dataclasses
import json
import pickle
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import atx_bike.packages.problem as pp
from atx_bike.config import load_config
from atx_bike.packages.opt_search import (
    Engine, RoutePool, _bootstrap, _improve, _nested_order, greedy_units, prefix, reverse_delete, shrink, upper_bound,
)
from atx_bike.packages.problem import Problem, load_problem
from atx_bike.packages.referee import city_scenario3, eligible

pp.N_THREADS = 2
BUDGETS = (15, 40, 75, 150)          # $ million
ROOT = load_config().outputs_dir / "packages"
OUT = ROOT / "opt_dollars"
MIN_PROJECT_MI = 0.5
DRAWS = 20
PATH_PER_MILE = 4.7                  # $M; corrections.py uses 6.0
TREAT = {1: "speed limit or calming", 2: "posts or curb on existing lane", 3: "narrower travel lanes", 4: "road diet",
         5: "use a parking lane", 6: "path behind curb or rebuild", 7: "cannot tell"}


def _saved(name: str, fn):
    f = OUT / "work" / f"{name}.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    t0 = time.time()
    x = fn()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(pickle.dumps(x, protocol=5))
    print(f"[{time.strftime('%H:%M:%S')}] {name}: {time.time() - t0:.0f} s", flush=True)
    return x


def load() -> tuple[Problem, pd.DataFrame]:
    """The shared problem with corrected everyday trips, and one row per unit of cost, control and SB 441 fields ($M)."""
    prob = load_problem()
    prob.trips["everyday"] = pickle.loads((ROOT / "everyday_fixed.pkl").read_bytes())
    c = pd.read_csv(ROOT / "buildability" / "unit_costs_by_unit.csv", index_col="unit").reindex(range(len(prob.units)))
    c["cost"] = c["cost_central_filled"] / 1e6
    # streets with no known section have no low/high price: give them the average spread of the priced ones
    ok = c["in_plan_menu"].fillna(False).astype(bool) & ~c["cost_is_filled"].fillna(True).astype(bool)
    for k in ("low", "high"):
        r = c.loc[ok, f"cost_{k}"].sum() / c.loc[ok, "cost_central"].sum()
        c[k] = (c[f"cost_{k}"] / 1e6).where(c[f"cost_{k}"] > 0, c["cost"] * r)
    return prob, c


# ---------------------------------------------------------------- scoring


class Judge:
    """Exact J for packages from the plan menu, by routing on contracted graphs (same answers as the shared referee)."""

    def __init__(self, prob: Problem):
        can = eligible(prob, "plan")
        self.g = {(nm, f): shrink(prob, can, fold=f, sets=(nm,)) for nm, f in
                  (("commute", 0), ("everyday", 0), ("commute", 1), ("everyday", 1), ("commute_2022", None))}
        self.pool = {k: RoutePool(g) for k, g in self.g.items()}
        self.can = can

    @property
    def memo(self) -> dict:
        """Scores already worked out, kept on disk (keyed by the units themselves)."""
        if self.__dict__.get("_memo") is None:
            f = OUT / "work" / "scored.pkl"
            self._memo = pickle.loads(f.read_bytes()) if f.exists() else {}
        return self._memo

    def __call__(self, units) -> dict:
        key = np.sort(np.asarray(units, np.int64)).tobytes()
        if key not in self.memo:
            m = np.isin(self.can, units)
            v = {k: self.g[k].base + p.true_gain(m) for k, p in self.pool.items()}
            self.memo[key] = {"J0": (v["commute", 0] + v["everyday", 0]) / 2, "J": (v["commute", 1] + v["everyday", 1]) / 2,
                              "commute": v["commute", 1], "everyday": v["everyday", 1], "commute_2022": v["commute_2022", None]}
            if len(self.memo) % 10 == 0:
                (OUT / "work" / "scored.pkl").write_bytes(pickle.dumps(self.memo))
        return self.memo[key]


def spend(order, cost: np.ndarray, budget: float) -> np.ndarray:
    """Go down the list and fund everything that still fits the money left."""
    left, keep = float(budget), []
    for i in order:
        if cost[i] <= left + 1e-12:
            keep.append(int(i)); left -= cost[i]
    return np.array(keep, np.int64)


def strict(order, cost: np.ndarray, budget: float) -> np.ndarray:
    return np.asarray(order)[np.cumsum(cost[order]) <= budget + 1e-9]


# ---------------------------------------------------------------- search in dollars


def priced(g, cost: np.ndarray):
    """The contracted graph with dollars in place of miles (units compete on $; routes are priced by $ per metre)."""
    c = cost[g.can]
    rate = c / np.maximum(g.miles, 1e-9)
    rate = rate / np.average(rate, weights=g.miles)
    has = g.aunit >= 0
    am = np.zeros(len(g.aunit))
    am[has] = g.amiles[has] * rate[g.aunit[has]]
    return dataclasses.replace(g, miles=c, amiles=am)


def solve(prob: Problem, can: np.ndarray, cost: np.ndarray, *, singles: bool = False) -> dict:
    """Best nested packages for ``BUDGETS`` from the units in ``can``."""
    g = priced(shrink(prob, can), cost)
    pool = RoutePool(g)
    pool.seed_routes(24)
    B = np.array(BUDGETS, float)
    for _ in range(2):
        o = [greedy_units(pool), reverse_delete(pool)]
        pool.refresh([prefix(g, x, b) for x in o for b in BUDGETS])
    st = [(B, np.array([prefix(g, x, b) for b in BUDGETS])) for x in o]
    fin = _improve(pool, st, rounds=((30000, 0.10), (30000, 0.05), (30000, 0.02), (30000, 0.005)))
    val = [np.array([g.base + pool.true_gain(m) for m in f]) for f in fin]
    print("   nested J fold 0:", [v.round(2).tolist() for v in val], flush=True)
    lev = fin[int(np.argmax([v.mean() for v in val]))]
    out = {"pool": pool, "levels": lev, "J0": max(val, key=np.mean), "order": can[_nested_order(pool, lev)]}
    if singles:
        s = _improve(pool, [([b], m) for b, m in zip(BUDGETS, lev)], rounds=((40000, 0.05), (40000, 0.01)))
        out["single"] = {b: can[np.flatnonzero(m[0])] for b, m in zip(BUDGETS, s)}
        out["pool"] = pool
    return out


# ---------------------------------------------------------------- projects: contiguous stretches of one street


class Streets:
    """Which units touch, on which street, and what they meet at their ends."""

    def __init__(self, prob: Problem):
        cfg = load_config()
        u = prob.units
        self.prob, self.mi = prob, u["miles"].to_numpy()
        self.link = ((u["kind"] == "unnamed") | (u["street"].fillna("") == "")).to_numpy()
        self.street = u["street"].fillna("").to_numpy()
        n = len(prob.indptr) - 1
        tail = np.repeat(np.arange(n), np.diff(prob.indptr))
        eu = prob.edge_unit[prob.arc_edge]
        k = eu >= 0
        nu = pd.DataFrame({"n": tail[k], "u": eu[k]}).drop_duplicates()
        self.nodes = {a: b.to_numpy() for a, b in nu.groupby("u")["n"]}
        pr = nu.merge(nu, on="n")
        pr = pr[pr["u_x"] != pr["u_y"]][["u_x", "u_y"]].drop_duplicates()
        self.touch = {a: b.to_numpy() for a, b in pr.groupby("u_x")["u_y"]}
        e = pd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet",
                             columns=["edge_id", "name", "facility_built_today", "facility_funded_pipeline"]).set_index("edge_id").loc[prob.edge_id]
        self.name = e["name"].fillna("").astype(str).to_numpy()
        self.op = prob.open_edges(None)
        # calm bike facility at a node, not just a quiet street
        fac = e["facility_funded_pipeline"].fillna("").astype(str).str.lower()
        bikeway = self.op & ~fac.isin(["", "none", "nan", "no facility"]).to_numpy()
        self.fac_values = fac[self.op].value_counts().head(12)
        self.calm_node = np.bincount(tail, self.op[prob.arc_edge], n) > 0
        self.bike_node = np.bincount(tail, bikeway[prob.arc_edge], n) > 0

    def same(self, a: int) -> list[int]:
        """Units on the same street that touch unit ``a``."""
        return [int(b) for b in self.touch.get(a, ()) if not self.link[b] and self.street[b] == self.street[a]]

    def projects(self, units) -> list[list[int]]:
        """Contiguous same-street stretches; short unnamed links join a stretch they touch, else stand alone."""
        S, seen, out, home = set(int(i) for i in units), set(), [], {}
        for a in sorted(S):
            if a in seen or self.link[a]:
                continue
            comp, stack = [], [a]
            seen.add(a)
            while stack:
                x = stack.pop(); comp.append(x); home[x] = len(out)
                for b in self.same(x):
                    if b in S and b not in seen:
                        seen.add(b); stack.append(b)
            out.append(comp)
        todo = [a for a in sorted(S) if self.link[a]]
        while todo:
            rest = []
            for a in todo:
                h = [home[int(b)] for b in self.touch.get(a, ()) if int(b) in home]
                if h:
                    home[a] = h[0]; out[h[0]].append(a)
                else:
                    rest.append(a)
            if len(rest) == len(todo):
                break
            todo = rest
        S2 = set(todo)
        while S2:
            stack, comp = [S2.pop()], []
            while stack:
                x = stack.pop(); comp.append(x)
                for b in self.touch.get(x, ()):
                    if int(b) in S2:
                        S2.remove(int(b)); stack.append(int(b))
            out.append(comp)
        return out

    def ends(self, comp) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Nodes of a project sorted along its long axis, their positions in metres, and the project's own nodes."""
        nd = np.unique(np.concatenate([self.nodes[i] for i in comp]))
        p = self.prob.node_xy[nd] - self.prob.node_xy[nd].mean(axis=0)
        t = p @ np.linalg.svd(p, full_matrices=False)[2][0] if len(nd) > 1 else np.zeros(1)
        o = np.argsort(t)
        return nd[o], t[o], nd

    def meets(self, comp, what: str) -> bool:
        """Both ends (within 30 m along the axis) touch a calm street, or a calm bikeway, outside the project."""
        nd, t, _ = self.ends(comp)
        f = self.calm_node if what == "calm" else self.bike_node
        return bool(f[nd[t <= t[0] + 30]].any() and f[nd[t >= t[-1] - 30]].any())

    def cross(self, comp) -> tuple[str, str]:
        """Names of the first other street met from each end."""
        from atx_bike.analysis.segment_grid_scorer import _short_street

        nd, _, _ = self.ends(comp)
        own, p, out = {self.street[i] for i in comp}, self.prob, []

        def near(x: int) -> str:
            """First differently named street reached from node ``x`` within 80 m (turn lanes and medians have no name)."""
            heap, seen = [(0.0, x)], {x}
            while heap:
                d, v = heap.pop(0)
                for q in range(p.indptr[v], p.indptr[v + 1]):
                    e, y = p.arc_edge[q], int(p.nbr[q])
                    nm = _short_street(self.name[e]) if self.name[e] else ""
                    if nm and nm not in own:
                        return nm
                    if y not in seen and d + p.edge_len[e] <= 80.0:
                        seen.add(y); heap.append((d + p.edge_len[e], y))
                heap.sort()
            return ""

        for seq in (nd, nd[::-1]):
            out.append(next((h for h in map(near, seq[:6].tolist()) if h), "end"))
        return out[0], out[1]


def project_stats(st: Streets, units, what: str = "") -> dict:
    pj = st.projects(units)
    L = np.array([st.mi[p].sum() for p in pj])
    short = [p for p, x in zip(pj, L) if x < MIN_PROJECT_MI]
    return {"projects": len(pj), "median_mi": float(np.median(L)), "under_quarter_mi": int((L < 0.25).sum()), "under_half_mi": len(short),
            "short_calm_both_ends": sum(st.meets(p, "calm") for p in short), "short_bikeway_both_ends": sum(st.meets(p, "bike") for p in short),
            "miles_in_half_mile_plus": float(L[L >= MIN_PROJECT_MI].sum() / L.sum())}


def practical(pool: RoutePool, st: Streets, cost: np.ndarray, start: np.ndarray, budget: float, *, gap_rule: str | None, iters: int = 12000,
              seed: int = 0, t0: float = 0.08, t1: float = 0.003) -> np.ndarray:
    """Best package in which every project is at least half a mile long, or (``gap_rule``) meets a calm street or
    bikeway at both ends. Annealing over whole projects, with the same trip counter as the main search."""
    rng = np.random.default_rng(seed)
    g = pool.g
    can, loc = g.can, {int(c): i for i, c in enumerate(g.can)}
    e = Engine(pool, np.isin(can, start))
    S = set(int(i) for i in start)
    okc: dict = {}
    trips = np.cumsum(g.w)
    tp = e.a[0]

    def ok(comp):
        if st.mi[comp].sum() >= MIN_PROJECT_MI - 1e-9:
            return True
        if gap_rule is None:
            return False
        k = frozenset(comp)
        if k not in okc:
            okc[k] = st.meets(comp, gap_rule)
        return okc[k]

    def flip(u, log):
        e.flip(loc[u]); log.append(u)
        S.symmetric_difference_update({u})

    def legal(log):
        """Lengthen or drop every project that breaks the rule."""
        for comp in st.projects(S):
            grow = list(comp)
            while not ok(grow):
                nb = {b for a in grow if not st.link[a] for b in st.same(a) if b in loc and b not in S}
                if not nb or rng.random() < 0.1:
                    for u in comp:
                        if u in S:
                            flip(u, log)
                    for u in grow:
                        if u in S:
                            flip(u, log)
                    break
                nb = list(nb)
                v = np.array([(e.gain[0, loc[b]] + 1e-3 * rng.random()) / cost[b] for b in nb])
                b = nb[int(np.argmax(v))]
                flip(b, log); grow.append(b)

    def trim(log):
        """Over budget: drop the project, or the end of a project, that opens least per dollar."""
        while sum(cost[u] for u in S) > budget + 1e-9:
            best, pick = np.inf, None
            for comp in st.projects(S):
                f0 = e.F[0]
                for u in comp:
                    e.flip(loc[u])
                d = (f0 - e.F[0]) / cost[comp].sum()
                for u in comp:
                    e.flip(loc[u])
                x = d * np.exp(rng.normal(0, 0.3))
                if x < best:
                    best, pick = x, comp
                for u in comp:
                    y = e.loss[0, loc[u]] / cost[u] * np.exp(rng.normal(0, 0.3))
                    if y < best and all(ok(p) for p in st.projects([q for q in comp if q != u])):
                        best, pick = y, [u]
            for u in pick:
                flip(u, log)
            for comp in st.projects(S):
                if not ok(comp):
                    for u in comp:
                        flip(u, log)

    def fill(log):
        """Money left: lengthen projects where one more unit opens most per dollar."""
        while True:
            left = budget - sum(cost[u] for u in S)
            gain = e.gain[0] / g.miles
            c = [i for i in np.argsort(-gain)[:60] if gain[i] > 1e-9 and int(can[i]) not in S and g.miles[i] <= left]
            c = [int(can[i]) for i in c]
            c = [u for u in c if (st.link[u] and any(int(b) in S for b in st.touch.get(u, ()))) or any(b in S for b in st.same(u))]
            if not c:
                return
            flip(c[0], log)

    log: list = []
    legal(log); trim(log); fill(log)
    cur, best, bestS = e.F[0], -np.inf, set(S)
    for it in range(iters):
        T = t0 * (t1 / t0) ** (it / iters)
        log = []
        if rng.random() < 0.75:
            for _ in range(100):
                t = int(np.searchsorted(trips, rng.random() * trips[-1]))
                if e.a[9][0, t] == 0:
                    break
            rs = np.arange(tp[t], tp[t + 1])
            if not len(rs):
                continue
            c = [sum(g.miles[u] for u in pool.units[pool.ptr[r]:pool.ptr[r + 1]] if not e.inS[0, u]) for r in rs]
            r = rs[int(np.argmin(np.array(c) * np.exp(rng.normal(0, 0.5, len(c)))))]
            if min(c) > 0.5 * budget:
                continue
            for u in pool.units[pool.ptr[r]:pool.ptr[r + 1]]:
                if not e.inS[0, u]:
                    flip(int(can[u]), log)
        else:
            pj = st.projects(S)
            for u in pj[rng.integers(len(pj))]:
                flip(u, log)
        legal(log); trim(log); fill(log)
        if e.F[0] >= cur or rng.random() < np.exp((e.F[0] - cur) / T):
            cur = e.F[0]
            if cur > best + 1e-9 and sum(cost[u] for u in S) <= budget + 1e-9 and all(ok(p) for p in st.projects(S)):
                best, bestS = cur, set(S)
        else:
            for u in log[::-1]:
                e.flip(loc[u])
                S.symmetric_difference_update({u})
    return np.array(sorted(bestS), np.int64)


# ---------------------------------------------------------------- the run


def one_way_units(prob: Problem, c: pd.DataFrame) -> np.ndarray:
    """City one-way streets where the priced fix is a single bike lane (classes 2-5), so only one direction is built."""
    e = pd.read_parquet(ROOT / "buildability" / "edges_classified.parquet")
    ow = e["xs"].fillna("").astype(str).str.startswith("OW") & e["cls"].between(2, 5)
    s = e["mi"].where(ow, 0.0).groupby(e["unit"]).sum() / e["mi"].groupby(e["unit"]).sum()
    k = s.index[(s >= 0.5)].to_numpy()
    return k[c.loc[k, "control"].fillna("").str.startswith("City").to_numpy() & c.loc[k, "treatment_class"].between(2, 5).to_numpy()]


def project_table(prob: Problem, c: pd.DataFrame, st: Streets, units, order: np.ndarray, freq: pd.Series) -> pd.DataFrame:
    """One row per contiguous stretch of a street, in the order its first piece comes up in the build order."""
    u, rows = prob.units, []
    rank = pd.Series(np.arange(len(order)), index=order)
    for comp in st.projects(units):
        named = [i for i in comp if not st.link[i]] or comp
        a, b = st.cross(comp)
        lab = str(u["label"].iloc[named[0]])
        if len(named) == 1 and "(" in lab and " to " in lab:
            a, b = lab[lab.index("(") + 1:-1].split(" to ", 1)
        x = c.loc[comp]
        w = x["miles"].groupby(x["treatment_class"]).sum().sort_values(ascending=False)
        d = u["council_district"].iloc[comp].dropna().astype(int)
        r = {"first_in_order": int(rank[comp].min()), "street": st.street[named[0]] or "(short unnamed link)", "from": a, "to": b, "miles": x["miles"].sum(), "cost_musd": x["cost"].sum(),
             "treatment": " + ".join(TREAT[int(k)] for k, v in w.items() if v >= 0.2 * w.sum()),
             "council_district": "/".join(map(str, sorted(d.unique()))) or "none",
             "sb441": "blocked" if x["sb441_blocked_low"].any() else "unclear" if x["sb441_blocked_high"].any() else "not blocked",
             "txdot_share": float((x["miles"] * (x["control"] == "TxDOT")).sum() / x["miles"].sum()),
             "cost_is_placeholder": bool(x["cost_is_filled"].any()), "meets_calm_street_both_ends": st.meets(comp, "calm"),
             "chosen_in_draws": float(np.average(freq.reindex(comp).fillna(0), weights=x["miles"] + 1e-9))}
        rows.append(r | {"units": " ".join(map(str, comp))})
    return pd.DataFrame(rows).sort_values("first_in_order").reset_index(drop=True).assign(first_in_order=lambda d: np.arange(1, len(d) + 1))


def _draws(pool: RoutePool, prob: Problem, c: pd.DataFrame, order: np.ndarray, seed: int = 0) -> dict:
    """Best $40M and $75M packages under other price lists. The routes are the same; only the prices move."""
    rng = np.random.default_rng(seed)
    base = c["cost"].to_numpy()
    lists = {"low": c["low"].to_numpy(), "high": c["high"].to_numpy()}
    for k in range(DRAWS):
        lists[f"draw{k}"] = base * 2.0 ** rng.uniform(-1, 1, len(base))
    g0, can = pool.g, pool.g.can
    names, B = list(lists), (40.0, 75.0)

    def fit(nm, start, seed, iters, t0):
        p = RoutePool(dataclasses.replace(g0, miles=lists[nm][can]))
        p.trip, p.ptr, p.units = pool.trip, pool.ptr, pool.units
        if start is None:
            o = reverse_delete(p)
            start = np.array([prefix(p.g, o, b) for b in B])
        return Engine(p, start).anneal(B, iters, seed=seed, t0=t0)[1]

    cur = {k: None for k in names}
    for rd, (it, t0) in enumerate(((25000, 0.05), (25000, 0.01))):
        with ThreadPoolExecutor(2) as ex:
            res = list(ex.map(lambda i: fit(names[i], cur[names[i]], 50 * rd + i, it, t0), range(len(names))))
        cur = dict(zip(names, res))
        if rd == 0:
            f = [r for i, x in enumerate(res) for r in (pool.route(x[0], np.inf), pool.route(x[1], np.inf), pool.route(x[0], 3.0))]
            print("   draws: new routes", pool.add(f), flush=True)
    return {"prices": lists, "best": {k: {int(b): can[np.flatnonzero(m)] for b, m in zip(B, v)} for k, v in cur.items()}}


def run() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    prob, c = load()
    cost, u = c["cost"].to_numpy(), prob.units
    can = eligible(prob, "plan")
    judge = _saved("judge", lambda: Judge(prob))
    st = Streets(prob)
    tot = {k: prob.trips[k].total for k in ("commute", "everyday")}
    trips = lambda a, b: {"commuters": (a["commute"] - b["commute"]) / 100 * tot["commute"], "everyday": (a["everyday"] - b["everyday"]) / 100 * tot["everyday"]}

    # 1. main order and its rivals
    main = _saved("main", lambda: solve(prob, can, cost, singles=True))
    ceiling = _saved("ceiling", lambda: upper_bound(main["pool"], BUDGETS))
    order = main["order"]
    nest = {b: strict(order, cost, b) for b in BUDGETS}
    rk = u.loc[can]
    seg = rk[rk["bike_first_prop_rank"].notna()]
    s3 = pd.Series(city_scenario3(prob)[can], index=can).dropna()
    rival = {"site ranking": [seg.sort_values("bike_first_prop_rank").index], "city scenario 3": [s3.sort_values(ascending=False, kind="stable").index],
             "site score / cost": [(seg["bike_first_prop_score"] / cost[seg.index]).sort_values(ascending=False).index],
             "site score / cost per mile": [(seg["bike_first_prop_score"] / (cost[seg.index] / seg["miles"])).sort_values(ascending=False, kind="stable").index],
             "random plan": [], "cheapest first": []}
    full = can[(rk["plan_share"] >= 0.5).to_numpy()]
    for s in range(5):
        r = np.random.default_rng(s).permutation(full)
        rival["random plan"].append(r)
        rival["cheapest first"].append(r[np.argsort((cost[r] / u["miles"].to_numpy()[r]).round(3), kind="stable")])
    rows = [{"package": "start", "budget": 0} | judge(np.empty(0, int)), {"package": "whole plan", "budget": cost[can].sum(), "miles": u["miles"][can].sum()} | judge(can)]
    for b in BUDGETS:
        rows.append({"package": "separate", "budget": b, "miles": u["miles"][main["single"][b]].sum()} | judge(main["single"][b]))
        rows.append({"package": "nested", "budget": b, "miles": u["miles"][nest[b]].sum(), "ceiling_J0": ceiling[b]} | judge(nest[b]))
        for k, os in rival.items():
            k2 = [spend(o, cost, b) for o in os]
            r = pd.DataFrame([judge(x) for x in k2])
            rows.append({"package": k, "budget": b, "miles": np.mean([u["miles"][x].sum() for x in k2]), "J_sd": r["J"].std()} | r.mean().to_dict())

    # 2. SB 441
    sb = {"low": c["sb441_blocked_low"].fillna(False).astype(bool).to_numpy(), "high": (c["sb441_blocked_low"].fillna(False).astype(bool) | c["sb441_blocked_high"].fillna(False).astype(bool)).to_numpy()}
    surv = {k: _saved(f"sb441_{k}", lambda k=k: {x: y for x, y in solve(prob, can[~sb[k][can]], cost).items() if x != "pool"}) for k in sb}
    sbn = {k: {b: strict(v["order"], cost, b) for b in BUDGETS} for k, v in surv.items()}
    for b in BUDGETS:
        for k in sb:
            a, z = judge(sbn[k][b]), judge(nest[b])
            left = nest[b][~sb[k][nest[b]]]
            rows.append({"package": f"survives SB 441 ({k})", "budget": b, "miles": u["miles"][sbn[k][b]].sum()} | a | {f"lost_{x}": y for x, y in trips(z, a).items()})
            rows.append({"package": f"nested, blocked streets just struck ({k})", "budget": b, "miles": u["miles"][left].sum(), "spent": cost[left].sum()} | judge(left) | {f"lost_{x}": y for x, y in trips(z, judge(left)).items()})

    #    the bill blocks lanes, not links: let a blocked street be built as a path behind the curb at $4.7M a mile instead
    for k in sb:
        p = np.where(sb[k], np.maximum(cost, PATH_PER_MILE * u["miles"].to_numpy()), cost)
        r = _saved(f"swap_{k}", lambda p=p: {x: y for x, y in solve(prob, can, p).items() if x != "pool"})
        for b in BUDGETS:
            x = strict(r["order"], p, b)
            rows.append({"package": f"survives SB 441 ({k}), paths allowed", "budget": b, "miles": u["miles"][x].sum(), "spent": p[x].sum()} | judge(x) | {f"lost_{q}": y for q, y in trips(judge(nest[b]), judge(x)).items()})

    # 3. wrong prices
    dr = _saved("draws", lambda: _draws(main["pool"], prob, c, order))
    prices, best = dr["prices"], dr["best"]
    wrong, freq = [], {}
    for b in (40, 75):
        F = pd.Series(np.mean([np.isin(can, best[f"draw{k}"][b]) for k in range(DRAWS)], axis=0), index=can)
        freq[b] = F
        for k, p in prices.items():
            keep = strict(order, p, b)
            a, z = judge(keep), judge(best[k][b])
            wrong.append({"budget": b, "prices": k, "our_list_costs": p[nest[b]].sum(), "J_our_order_until_money_ends": a["J"], "J_if_prices_known": z["J"],
                          "miles_funded": u["miles"][keep].sum(), "share_of_best_spend_shared": p[np.intersect1d(best[k][b], nest[b])].sum() / p[best[k][b]].sum()})
    wrong = pd.DataFrame(wrong)
    core = np.array([i for i in order if freq[40][i] >= 0.8], np.int64)
    for k, x in (("robust core ($40M, 80% of draws)", core), ("robust core ($75M)", np.array([i for i in order if freq[75][i] >= 0.8]))):
        rows.append({"package": k, "budget": np.nan, "miles": u["miles"][x].sum(), "spent": cost[x].sum()} | judge(x))

    # 4. projects a city could let
    lead = nest[40]
    stats = {f"nested {b}": project_stats(st, nest[b]) for b in BUDGETS} | {"robust core": project_stats(st, core)}
    stats |= {f"{k} 40": project_stats(st, spend(rival[k][0], cost, 40)) for k in ("site ranking", "city scenario 3", "site score / cost")}
    prac = {}
    for nm, rule in (("calm street at both ends", "calm"), ("no exceptions", None)):
        def both(rule=rule):
            with ThreadPoolExecutor(2) as ex:
                r = list(ex.map(lambda s: practical(main["pool"], st, cost, lead, 40.0, gap_rule=rule, seed=s), (0, 1)))
            print("   practical", rule, [round(judge(x)["J0"], 2) for x in r], flush=True)
            return max(r, key=lambda x: judge(x)["J0"])
        prac[nm] = _saved(f"practical_{rule}", both)
        a, z = judge(prac[nm]), judge(lead)
        rows.append({"package": f"practical: half-mile projects, {nm}", "budget": 40, "miles": u["miles"][prac[nm]].sum(), "spent": cost[prac[nm]].sum()} | a | {f"lost_{x}": y for x, y in trips(z, a).items()})
        stats[f"practical, {nm}"] = project_stats(st, prac[nm])

    # 5. one-way streets
    ow = one_way_units(prob, c)
    for b in BUDGETS:
        x = np.setdiff1d(nest[b], ow)
        rows.append({"package": "nested without one-way streets", "budget": b, "miles": u["miles"][x].sum(), "spent": cost[x].sum()} | judge(x) | {f"lost_{p}": y for p, y in trips(judge(nest[b]), judge(x)).items()})

    # 6. who controls it, where the money goes
    who = []
    sets = {f"nested {b}": nest[b] for b in BUDGETS} | {"robust core": core, "practical 40": prac["calm street at both ends"]}
    for k, x in sets.items():
        d = u["council_district"].iloc[x].fillna(0).astype(int)
        who.append({"package": k, "miles": u["miles"][x].sum(), "cost": cost[x].sum(), "txdot_share_miles": u["miles"][x][(c["control"].iloc[x] == "TxDOT").to_numpy()].sum() / u["miles"][x].sum(),
                    "txdot_share_cost": cost[x][(c["control"].iloc[x] == "TxDOT").to_numpy()].sum() / cost[x].sum(), "placeholder_cost_share": cost[x][c["cost_is_filled"].iloc[x].to_numpy(bool)].sum() / cost[x].sum()}
                   | {f"class{k2}_mi": u["miles"][x][(c["treatment_class"].iloc[x] == k2).to_numpy()].sum() for k2 in TREAT}
                   | {f"D{q}": cost[x][(d == q).to_numpy()].sum() for q in range(0, 11)})
    # how much of each gap could be the luck of which trips were held back
    def boot():
        pk, pairs = {}, []
        for b in (15, 40, 75):
            pk |= {f"nested|{b}": nest[b], f"site ranking|{b}": spend(rival["site ranking"][0], cost, b), f"city|{b}": spend(rival["city scenario 3"][0], cost, b),
                   f"site score / cost|{b}": spend(rival["site score / cost"][0], cost, b), f"sb441 low|{b}": sbn["low"][b], f"sb441 high|{b}": sbn["high"][b]}
        pk |= {"practical|40": prac["calm street at both ends"], "practical strict|40": prac["no exceptions"], "no one-way|40": np.setdiff1d(nest[40], ow), "core|40": core}
        pairs = [(f"nested|{k.split('|')[1]}", k) for k in pk if not k.startswith("nested")]
        table = {k: {nm: prob.unlocked(nm, prob.open_edges(x)) for nm in ("commute", "everyday")} for k, x in pk.items()}
        return _bootstrap(prob, table, pairs)
    ci = _saved("bootstrap", boot)
    ci.to_csv(OUT / "bootstrap.csv", index=False)

    res = pd.DataFrame(rows)
    res.to_csv(OUT / "scores.csv", index=False)
    wrong.to_csv(OUT / "wrong_prices.csv", index=False)
    pd.DataFrame(stats).T.to_csv(OUT / "project_shape.csv")
    pd.DataFrame(who).to_csv(OUT / "control_and_districts.csv", index=False)
    project_table(prob, c, st, lead, order, freq[40]).to_csv(OUT / "projects_40M.csv", index=False)
    project_table(prob, c, st, core, order, freq[40]).to_csv(OUT / "robust_core_projects.csv", index=False)
    project_table(prob, c, st, prac["no exceptions"], order, freq[40]).to_csv(OUT / "practical_strict_40M.csv", index=False)
    project_table(prob, c, st, prac["calm street at both ends"], order, freq[40]).to_csv(OUT / "practical_40M.csv", index=False)
    ints = lambda x: [int(i) for i in x]
    (OUT / "packages.json").write_text(json.dumps({"plan": {str(b): ints(nest[b]) for b in BUDGETS}, "order": ints(order), "robust_core": ints(core),
                                                   "practical": {"40": ints(prac["calm street at both ends"])}, "practical_strict": {"40": ints(prac["no exceptions"])},
                                                   "sb441_low": {str(b): ints(v) for b, v in sbn["low"].items()}, "sb441_high": {str(b): ints(v) for b, v in sbn["high"].items()}}))
    return {"scores": res, "bootstrap": ci, "wrong prices": wrong.groupby([wrong["budget"], wrong["prices"].str.replace(r"\d+", "", regex=True)]).mean(numeric_only=True),
            "shape": pd.DataFrame(stats).T, "control": pd.DataFrame(who), "one_way": {b: float(u["miles"][np.intersect1d(nest[b], ow)].sum()) for b in BUDGETS}}


if __name__ == "__main__":
    pd.set_option("display.width", 250, "display.max_columns", 60, "display.max_rows", 200)
    for k, v in run().items():
        print(f"\n== {k}\n{v.round(3).to_string() if hasattr(v, 'to_string') else v}")
