"""One ranking for protected lanes and quiet-street routes, by what each adds per dollar.

The $40M list was scored on whether a trip has a calm route, so it could not see any gain from calming a street it
already called calm. Here both kinds of project are scored the way the greenways were: how much easier each trip feels.

The order comes from working backwards. Start with everything built, drop the project whose loss per dollar is smallest,
and repeat. Projects that only work together stay together that way. Losses are exact: only trips that ride a project
can lose from dropping it, so only those are routed again.

Streets that likely have City money already (``funded``) are taken as built before anything is ranked, and are not ranked.
Freeway frontage roads (``city_maps``) are TxDOT's to plan, so they are not ranked either, and get no credit.
Road diets on streets too busy for one (``corrections.no_diet``) need a path at ten times the price. They are judged with the
other gaps that price keeps off the list (``gaps``).

Lanes and quiet routes are priced street by street (``packages/costs``). Paths behind the curb keep one flat price a mile.

    python -m atx_bike.greenways.together order main           # the order itself, on every trip
    python -m atx_bike.greenways.together order CASE 0.25      # once for each of CASES, on a quarter of the trips, to test the order
    python -m atx_bike.greenways.together order unfunded 0.25  # the same, if none of the City's funded projects got built
    python -m atx_bike.greenways.together order posts 0.25     # the same, if every lane got flex posts and none got concrete curb
    python -m atx_bike.greenways.together write                # tidies the order, scores it and writes research/one_list.csv
    python -m atx_bike.greenways.together compare              # other ways to spend $15M and $40M, for the comparison on the page
"""

from __future__ import annotations

import csv
import sys

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from numba import njit, prange
from scipy.spatial import cKDTree

from atx_bike.greenways import choose as ch
from atx_bike.greenways import city_maps as cm
from atx_bike.greenways import funded as fu
from atx_bike.greenways import network as gn
from atx_bike.greenways import search as se
from atx_bike.packages import corrections as cr
from atx_bike.packages import costs as co
from atx_bike.packages.routing import _pop, _push

LANES, ADDED, OUT = "research/first_40M_list.csv", "research/one_list_added.csv", "research/one_list.csv"
# The City's own street file marks both as private, inside the Domain, so the shared network leaves them out.
PRIVATE = ["Kramer Ln", "Esperanza Crossing"]
COMMUTERS = 127_703                              # commutes up to 5 miles with both ends in Austin
# where a joined project starts and ends, read off the map
ENDS = {"Red River St 5": ("E Dean Keeton St", "E 45th St"), "S 1st St 8": ("W Riverside Dr", "W Live Oak St"), "W 5th St 12": ("Baylor St", "Congress Ave"),
        "W 24th St 15": ("Windsor Rd", "Guadalupe St"), "Menchaca Rd 25": ("Redd St", "S Lamar Blvd"), "Montopolis Dr 28": ("Kasper St", "Bastrop Hwy"),
        "Pond Springs Rd 29": ("Research Blvd, south end", "Research Blvd, north end"), "Jollyville Rd 35": ("Arboretum Blvd", "Taylor Draper Ln"), "W 6th St 55": ("Campbell St", "Congress Ave"),
        "S 1st St 72": ("W Dittmar Rd", "FM 1626"), "Lakeline Blvd 75": ("Staked Plains Dr", "Research Blvd"), "Rutherford Ln 83": ("N Interstate 35", "E Anderson Ln"),
        "Jollyville Rd 94": ("Secrest Dr", "Barrington Way"), "Rockwood Ln 113": ("W Anderson Ln", "Crosscreek Dr"), "E Cesar Chavez St 114": ("Comal St", "Robert T Martinez Jr St"),
        "E William Cannon Dr 21": ("Rockridge Dr", "S Pleasant Valley Rd"), "W Gate Blvd 32": ("Cornish Cir", "Ranch Rd"), "Wheless Ln 51": ("Gaston Pl Dr", "Manor Rd"),
        "Pleasant Valley Rd 120": ("E Cesar Chavez St", "Prado St"), "Park Bend Dr 44": ("Waters Park Rd", "past Renfert Way"),
        "E Slaughter Ln 60": ("Old Lockhart Hwy", "Comanche Moon Trl")}
APART = {"Duval Rd"}                              # one block each side of MoPac. The east one does far more for its price, so they stay two projects
# a road diet kept by choice on a street over our traffic line (``corrections.DIET_ANYWAY``)
ASK = {("S 1st St", "W Riverside Dr"): "Borderline: is traffic low enough to take out a car lane? Estimates run from about 13,000 to 30,000 cars a day. If it is too high, a path behind the curb would cost about $6.6M, and there is little room for one. The right of way is only about 55 to 70 feet wide on most of it, and the City wants 80. South 5th, a few blocks west, may then be the better through route.",
       ("Jollyville Rd", "Arboretum Blvd"): "Borderline: is traffic low enough to take out a car lane? Estimates run from about 23,000 to 34,000 cars a day. If it is too high, it needs a path behind the curb, at about $7M.",
       ("Windsor Rd", "Hartford Rd"): "Borderline: is traffic low enough to take out a car lane? It had about 20,000 cars a day in 2015, and a 2023 estimate says 18,000. If it is too high, a path behind the curb would cost about $1.3M. It leads straight into West 24th, and the two help about twice as many people together as West 24th does alone."}
CASES = ["main", "signs", "green", "lane", "lanes2x", "green2x"]


def model(share=1.0, seed=0, funded=True):
    """Trips and streets, with what the City is already paying for taken as built."""
    m = ch.model(share, seed)
    if funded:
        net, _ = cr.load()
        p = np.unique(m.n.edge_piece[net.edge_id[np.isin(net.edge_unit, list(fu.units()))]])
        p = p[p >= 0]
        m.now = m.now.copy()
        m.now[p] = np.minimum(m.now, m.then)[p]
    return m


def stretches(m, added: bool = True) -> list[dict]:
    """Lane stretches from the $40M list, and the ones a free search on this yardstick added. Touching stretches of one street become one project.

    What counts as one project is settled on the older flat prices, so that it does not shift when a price does. Its cost is then built up block by block."""
    net, _ = cr.load()
    taken, no = fu.units(), cr.no_diet()
    no = set(no.index[no != ""])
    g = m.n.piece.geometry.to_numpy()
    rows = []
    for f, new in ((LANES, False), (ADDED, True))[: 1 + added]:
        for i, r in enumerate(csv.DictReader(open(f)), 1):
            units = {int(u) for u in r["units"].split()}
            if r["street"] in PRIVATE or taken & units or cm.is_frontage(units) or units & no and "behind curb" not in r["treatment"]:
                continue
            e = net.edge_id[np.isin(net.edge_unit, [int(u) for u in r["units"].split()])]
            pc = np.unique(m.n.edge_piece[e])
            rows.append({"kind": "lane", "name": r["street"], "from": r["from"], "to": r["to"], "miles": float(r["miles"]), "cost": float(r["cost_musd"]) * 1e6,
                         "units": sorted(units), "pieces": pc[pc >= 0], "crosses": np.zeros(0, int), "old": [] if new else [i], "new": [i] if new else []})
    shape = [shapely.union_all(g[r["pieces"]]) for r in rows]
    group = np.arange(len(rows))
    for a in range(len(rows)):
        for b in range(a):
            x, y = rows[a], rows[b]
            rate = (x["cost"] / x["miles"]) / (y["cost"] / y["miles"])
            if x["name"] == y["name"] and x["name"] not in APART and 1 / 3 < rate < 3 and shape[a].distance(shape[b]) < 60:       # one street, touching, about the same price a mile
                group[group == group[a]] = group[b]
    out = []
    for k in dict.fromkeys(group):
        q = [rows[i] for i in np.flatnonzero(group == k)]
        r = dict(q[0])
        for x in q[1:]:
            r |= {"miles": r["miles"] + x["miles"], "units": r["units"] + x["units"], "pieces": np.union1d(r["pieces"], x["pieces"]), "old": r["old"] + x["old"], "new": r["new"] + x["new"]}
        r["cost"] = co.ranked(r["units"])
        r["parts"] = [(x["from"], x["to"]) for x in q]
        if len(q) > 1:
            r["from"], r["to"] = ENDS[f"{r['name']} {r['old'][0]}"]
        out.append(r)
    return out


def projects(m, added: bool = True) -> pd.DataFrame:
    """Every lane stretch and quiet route: its pieces, its crossings and what it costs apart from what it shares."""
    p = m.n.piece.reset_index(drop=True)
    rows = stretches(m, added)
    size = p["len"].to_numpy()
    f = gpd.read_file(ch.FINAL)
    tree = cKDTree(m.n.cross[["x", "y"]].to_numpy())
    for r in f.itertuples():
        edge, link = set((r.streets_built or "").split()), set((r.links_built or "").split())
        pc = np.flatnonzero(p["edge_id"].astype(str).isin(edge) | (p["link_id"].isin(link) & (p["kind"] == gn.LINK)))
        xy = [[float(v) for v in q.split(",")] for q in (r.signals_built or "").split()]
        cx = np.unique(tree.query(xy)[1]) if xy else np.zeros(0, int)
        ends = r.limits.split(" to ")
        rows.append({"kind": "quiet", "name": r.name, "from": ends[0], "to": ends[-1], "miles": float(r.miles), "pieces": pc, "crosses": cx, "old": [int(r.order)], "new": [], "parts": [(ends[0], ends[-1])],
                     "units": co.SHARED.get(r.name, []), "cost": co.quiet(r.name)})
    d = pd.DataFrame(rows)
    # a block that a lane project and a quiet route both need is paid for once, at the lane's price
    d["own"] = d["cost"]
    price = np.zeros(len(p))
    for i in np.flatnonzero((d["kind"] == "quiet") & (d["units"].str.len() > 0)):
        for k in np.flatnonzero((d["kind"] == "lane") & d["units"].map(lambda u: bool(set(u) & set(d["units"].iat[i])))):
            both, mine = np.intersect1d(d["pieces"].iat[i], d["pieces"].iat[k]), d["pieces"].iat[k]
            price[both] = d["cost"].iat[k] * size[both] / size[mine].sum()
            d.loc[k, "own"] -= price[both].sum()
            d.loc[i, "cost"] += price[both].sum()
    n_p = np.zeros(len(p), int)
    for a in d["pieces"]:
        n_p[a] += 1
    assert (price[n_p < 2] == 0).all() and (d["own"] > -1).all()
    d.attrs["shared"] = price
    return d


@njit(cache=True, parallel=True)
def ride(indptr, arc_to, arc_add, arc_cross, state_cost, state_head, out_ptr, out_state, src, ptr, dst, dmax, copy_piece, pbit, cbit, threads):
    """Cheapest route per trip, and which projects it rides (one bit each)."""
    S, W = len(state_cost), pbit.shape[1]
    cost, mask = np.full(len(dst), np.inf), np.zeros((len(dst), W), np.uint64)
    for t in prange(threads):
        dist, prev, via = np.full(S, np.inf), np.full(S, -1), np.full(S, -1)
        touched = np.empty(S, np.int64)
        hd, hn = np.empty(6 * S), np.empty(6 * S, np.int64)
        best, bestst = np.full(len(out_ptr) - 1, np.inf), np.full(len(out_ptr) - 1, -1)
        for i in range(t, len(src), threads):
            lo, hi = ptr[i], ptr[i + 1]
            lim = 0.0
            for k in range(lo, hi):
                lim = max(lim, dmax[k])
            nt, size = 0, 0
            for q in range(out_ptr[src[i]], out_ptr[src[i] + 1]):
                s = out_state[q]
                c = state_cost[s]
                if c <= lim and c < dist[s]:
                    if dist[s] == np.inf:
                        touched[nt] = s
                        nt += 1
                    dist[s], prev[s], via[s] = c, -1, -1
                    size = _push(hd, hn, size, c, s)
            while size > 0:
                d, s, size = _pop(hd, hn, size)
                if d > dist[s]:
                    continue
                h = state_head[s]
                if d < best[h]:
                    best[h], bestst[h] = d, s
                for q in range(indptr[s], indptr[s + 1]):
                    v = arc_to[q]
                    nd = d + arc_add[q] + state_cost[v]
                    if nd <= lim and nd < dist[v]:
                        if dist[v] == np.inf:
                            touched[nt] = v
                            nt += 1
                        dist[v], prev[v], via[v] = nd, s, arc_cross[q]
                        size = _push(hd, hn, size, nd, v)
            for k in range(lo, hi):
                if best[dst[k]] <= dmax[k]:
                    cost[k] = best[dst[k]]
                    s = bestst[dst[k]]
                    while s >= 0:
                        for b in range(W):
                            mask[k, b] |= pbit[copy_piece[s >> 1], b]
                            if via[s] >= 0:
                                mask[k, b] |= cbit[via[s], b]
                        s = prev[s]
            for j in range(nt):
                dist[touched[j]] = np.inf
                best[state_head[touched[j]]] = np.inf
    return cost, mask


class Together:
    """Trips, projects, and the exact loss from dropping any one of them."""

    def __init__(self, m, d):
        self.m, self.d, self.t = m, d, m.t
        K, W = len(d), len(d) // 64 + 1
        self.pbit, self.cbit = np.zeros((len(m.price), W), np.uint64), np.zeros((len(m.cprice), W), np.uint64)
        for i, (a, b) in enumerate(zip(d["pieces"], d["crosses"])):
            self.pbit[a, i // 64] |= np.uint64(1 << (i % 64))
            self.cbit[b, i // 64] |= np.uint64(1 << (i % 64))
        self.np_, self.nc_ = np.zeros(len(m.price), int), np.zeros(len(m.cprice), int)
        self.on = np.zeros(K, bool)
        self.own = d["own"].to_numpy().copy()
        self.price, self.cprice = d.attrs["shared"], np.zeros(len(m.cprice))        # of shared pieces. No two projects share a crossing
        self.many_p, self.many_c = np.zeros(len(m.price), int), np.zeros(len(m.cprice), int)
        for a, b in zip(d["pieces"], d["crosses"]):
            self.many_p[a] += 1
            self.many_c[b] += 1
        assert self.many_c.max() < 2

    def has(self, mask, i):
        return (mask[:, i // 64] >> np.uint64(i % 64)) & np.uint64(1) == 1

    def build(self, on):
        self.on = np.asarray(on, bool).copy()
        self.np_[:], self.nc_[:] = 0, 0
        for i in np.flatnonzero(self.on):
            self.np_[self.d["pieces"].iat[i]] += 1
            self.nc_[self.d["crosses"].iat[i]] += 1

    def routes(self, trips, without=None):
        """Cost and projects ridden for these trips, with what is built now, less one project."""
        m, n, t = self.m, self.m.n, self.t
        a, c = self.np_ > 0, self.nc_ > 0
        if without is not None:
            x, y = self.d["pieces"].iat[without], self.d["crosses"].iat[without]
            a[x], c[y] = self.np_[x] > 1, self.nc_[y] > 1
        pc, cc = np.where(a, np.minimum(m.now, m.then), m.now), np.where(c, 0.0, m.cnow)
        src, first = np.unique(t.a[trips], return_index=True)
        # a bit counts only where the project is what makes the piece good
        return ride(n.indptr, n.arc_to, n.arc_turn + np.append(cc, 0.0)[n.arc_cross], n.arc_cross, np.repeat(pc[m.cp], 2), m.head, n.out_ptr, n.out_state, src,
                    np.append(first, len(trips)).astype(np.int64), t.b[trips], t.direct[trips] * se.WORTH, m.cp, self.pbit * a[:, None].astype(np.uint64),
                    self.cbit * c[:, None].astype(np.uint64), se.THREADS)

    def worth(self, trips, cost):
        return np.where(np.isfinite(cost), np.maximum(se.WORTH * self.t.direct[trips] - cost, 0), 0.0) * self.t.w[trips] / 1000

    def saving(self, i):
        x, y = self.d["pieces"].iat[i], self.d["crosses"].iat[i]
        return self.own[i] + self.price[x[(self.many_p[x] > 1) & (self.np_[x] == 1)]].sum() + self.cprice[y[(self.many_c[y] > 1) & (self.nc_[y] == 1)]].sum()

    def spend(self):
        return self.own[self.on].sum() + self.price[(self.many_p > 1) & (self.np_ > 0)].sum() + self.cprice[(self.many_c > 1) & (self.nc_ > 0)].sum()

    def backwards(self, log=print) -> pd.DataFrame:
        """Drop projects one at a time, least loss per dollar first."""
        K, every = len(self.d), np.arange(len(self.t.a))
        self.build(np.ones(K, bool))
        now, mask = self.routes(every)
        alt = {}                                     # project -> trips that ride it, their cost without it, and what they would ride then

        def refresh(i, old=None, gone=None):
            on = np.flatnonzero(self.has(mask, i))
            if old is not None:                      # keep the answers that dropping ``gone`` cannot have changed
                q, qc, qm = old
                same = ~self.has(qm, gone)
                q, qc, qm = q[same], qc[same], qm[same]
                ok = np.isin(q, on)
                q, qc, qm = q[ok], qc[ok], qm[ok]
                todo = np.setdiff1d(on, q)
            else:
                q, qc, qm = np.zeros(0, int), np.zeros(0), np.zeros((0, mask.shape[1]), np.uint64)
                todo = on
            if len(todo):
                c, b = self.routes(todo, without=i)
                q, qc, qm = np.append(q, todo), np.append(qc, c), np.vstack([qm, b])
            alt[i] = (q, qc, qm)

        for i in range(K):
            refresh(i)
        rows = []
        while self.on.any():
            live = np.flatnonzero(self.on)
            loss = np.array([(self.worth(alt[i][0], now[alt[i][0]]) - self.worth(alt[i][0], alt[i][1])).sum() for i in live])
            save = np.array([self.saving(i) for i in live])
            j = int(np.argmin(loss / np.maximum(save, 1)))
            i = live[j]
            rows.append({"project": i, "spend": self.spend(), "adds_usd": save[j], "adds": loss[j]})
            q, qc, qm = alt.pop(i)
            now[q], mask[q] = qc, qm
            on = self.on.copy()
            on[i] = False
            self.build(on)
            for k in np.flatnonzero(self.on):
                refresh(k, alt[k], i)
        r = pd.DataFrame(rows[::-1])
        r["rate"] = r["adds"] / (r["adds_usd"] / 1e6)
        return r


    def replay(self, order) -> pd.DataFrame:
        """What each project adds at its turn, exactly, when they are built in this order."""
        every = np.arange(len(self.t.a))
        self.build(np.ones(len(self.d), bool))
        now, mask = self.routes(every)
        rows = []
        for i in np.asarray(order)[::-1]:
            q = np.flatnonzero(self.has(mask, i))
            spend, save, loss, easy = self.spend(), self.saving(i), 0.0, np.zeros(2)
            if len(q):
                c, b = self.routes(q, without=i)
                loss = (self.worth(q, now[q]) - self.worth(q, c)).sum()
                lost = (now[q] <= 1.3 * self.t.direct[q]) & (c > 1.3 * self.t.direct[q])
                easy = np.array([self.t.w[q][lost & (self.t.kind[q] == k)].sum() / self.t.w[self.t.kind == k].sum() for k in (0, 1)])
                now[q], mask[q] = c, b
            rows.append({"project": i, "spend": spend, "adds_usd": save, "adds": loss, "easy_commute": easy[0], "easy_everyday": easy[1]})
            on = self.on.copy()
            on[i] = False
            self.build(on)
        r = pd.DataFrame(rows[::-1])
        r["rate"] = r["adds"] / (r["adds_usd"] / 1e6)
        self.start = [float(self.t.w[(now <= 1.3 * self.t.direct) & (self.t.kind == k)].sum() / self.t.w[self.t.kind == k].sum()) for k in (0, 1)]
        return r


def bundles(r) -> list[list[int]]:
    """Projects that fell out together: once one goes, its partners are worth less than what was dropped before them."""
    out, top = [], 0.0
    for i, x in zip(r["project"][::-1], r["rate"][::-1]):
        if x > top or not out:
            out.append([])
            top = x
        out[-1].append(int(i))
    return out[::-1]


def quality(r, at=(2.5, 5, 7.5, 10, 15, 20, 25, 30, 40, 50)):
    """Mean benefit over several budgets."""
    x, y = np.append(0, r["spend"] / 1e6), np.append(0, r["adds"].cumsum())
    return float(np.mean(np.interp(at, x, y)))


def polish(T, r, tries=12, log=print):
    """Sort by what each project really adds per dollar at its turn, keeping partners together; keep the best order seen."""
    best = T.replay(r["project"].to_numpy())
    log(f"as dropped {quality(best):,.0f}")
    b = bundles(r)
    cur = T.replay([i for g in b for i in g])
    for k in range(tries):
        a = cur.set_index("project")
        rate = [a.loc[g, "adds"].sum() / a.loc[g, "adds_usd"].sum() for g in b]
        if quality(cur) > quality(best):
            best = cur
        log(f"try {k} {quality(cur):,.0f}")
        # half way towards the sorted order each time, so partners do not jump past each other
        pos = np.argsort(np.argsort(-np.array(rate), kind="stable"))
        b = [b[j] for j in np.argsort(0.5 * pos + 0.5 * np.arange(len(b)), kind="stable")]
        new = T.replay([i for g in b for i in g])
        if (new["project"].to_numpy() == cur["project"].to_numpy()).all():
            break
        cur = new
    if quality(cur) > quality(best):
        best = cur
    return best


def case(m, d, what):
    """Change one assumption, then rank again."""
    m.then = m.then.copy()
    quiet, busy = (m.kind == gn.QUIET) & (m.then < m.now), m.kind == gn.BUSY
    if what == "signs":                              # humps and signs only: cheaper, but as many cars as now
        m.then = np.minimum(m.now, m.n.piece["signs"].to_numpy(float))
        q = d["kind"] == "quiet"
        d.loc[q, "own"] -= d.loc[q, "name"].map(lambda n: co.quiet(n) - co.quiet(n, closures=False))
    elif what == "green":
        m.then[quiet] *= 0.75 / 0.85
        m.then[busy] *= 1.10
    elif what == "lane":
        m.then[busy] *= 1.30
    elif what == "lanes2x":
        d.loc[d["kind"] == "lane", "own"] *= 2
    elif what == "posts":
        t = co.table()
        b = co.cost(t.assign(kind=t["kind"].replace("curb", "posts"))).sum(axis=1).where(t["kind"] != "path", t["miles"] * cr.PATH_PER_MILE * 1e6)
        lane = d["kind"] == "lane"
        new = d.loc[lane, "units"].map(lambda u: max(b.loc[[str(x) for x in u]].sum(), co.LEAST))
        d.loc[lane, "own"] *= new / d.loc[lane, "cost"]
    elif what == "green2x":
        d.loc[d["kind"] == "quiet", "own"] *= 2


def curve(m, d, order, budgets) -> pd.DataFrame:
    """What each budget buys, taking projects in this order until the money runs out."""
    T = Together(m, d)
    on, rows, k, every = np.zeros(len(d), bool), [], 0, np.arange(len(m.t.a))
    share = lambda x, kind: float(m.t.w[x & (m.t.kind == kind)].sum() / m.t.w[m.t.kind == kind].sum())
    for b in [0, *budgets]:
        while k < len(order):
            on[order[k]] = True
            T.build(on)
            if T.spend() > b * 1e6 + 1:
                on[order[k]] = False
                break
            k += 1
        T.build(on)
        c, _ = T.routes(every)
        easy = c <= 1.3 * m.t.direct
        rows.append({"budget": b, "spend": T.spend() / 1e6, "projects": int(on.sum()), "quiet": int((on & (d["kind"] == "quiet")).sum()), "miles": float(d["miles"][on].sum()),
                     "commute": share(easy, 0), "everyday": share(easy, 1), "benefit": float(T.worth(every, c).sum())})
    r = pd.DataFrame(rows)
    r["benefit"] -= r["benefit"][0]
    r["commuters"] = r["commute"] * COMMUTERS
    return r


def positions(d) -> pd.DataFrame:
    """How far down each order a project comes, in $M at the main prices, for every case that has been run."""
    out = {}
    for c in CASES:
        f = ch.OUT / "together" / f"order_{c}{'' if c == 'main' else '_0.25'}.parquet"
        if f.exists():
            o = [i for g in bundles(pd.read_parquet(f)) for i in g]
            out[c] = pd.Series(d["own"].to_numpy()[o].cumsum() / 1e6, index=o)
    return pd.DataFrame(out).sort_index()


def write(m, d, r):
    """The ranked list, best first."""
    old, new = pd.read_csv(LANES, keep_default_na=False), pd.read_csv(ADDED, keep_default_na=False)
    f = gpd.read_file(ch.FINAL).set_index("order")
    at = positions(d)
    assert len(at) == len(r)
    joined = lambda q, c, by: by.join(dict.fromkeys(str(x) for x in q[c] if str(x)))
    rows = []
    for n, x in enumerate(r.itertuples(), 1):
        p = d.loc[x.project]
        row = {"rank": n, "kind": "protected lane" if p["kind"] == "lane" else "quiet street", "name": p["name"], "from": p["from"], "to": p["to"], "miles": round(p["miles"], 2),
               "cost_musd": round(x.adds_usd / 1e6, 3), "running_cost_musd": round(x.spend / 1e6, 2), "benefit": round(x.adds, 1), "benefit_per_musd": round(x.rate),
               "more_easy_commuters": round(x.easy_commute * COMMUTERS), "in_first_20M_tests": int((at.loc[x.project] <= 20).sum()), "tests": at.shape[1]}
        if p["kind"] == "lane":
            q = pd.concat([old.iloc[[i - 1 for i in p["old"]]], new.iloc[[i - 1 for i in p["new"]]]])
            row |= {"work": " + ".join(dict.fromkeys(t for x in q["treatment"] for t in str(x).split(" + "))), "council_district": "/".join(sorted({z for x in q["council_district"] for z in str(x).split("/") if z not in ("", "0")}, key=int)),
                    "question_or_catch": ASK.get((p["name"], p["from"])) or joined(q.fillna(""), "ask_the_city", " "), "active_city_project": joined(q, "active_city_project", "; "), "state_road_share": round(float((q["txdot_share"].astype(float) * q["miles"]).sum() / q["miles"].sum()), 2),
                    "source": "both" if p["old"] and p["new"] else "$40M list" if p["old"] else "new", "place_in_own_list": " ".join(map(str, p["old"])), "units": joined(q, "units", " ")}
        else:
            g = f.loc[p["old"][0]]
            row |= {"work": g["to_build"], "question_or_catch": g["catch"], "source": "greenways list", "place_in_own_list": str(p["old"][0])}
        rows.append(row)
    t = pd.DataFrame(rows)
    t.to_csv(OUT, index=False)
    return t


def compare() -> pd.DataFrame:
    """Three other ways to spend the money: both older lists merged, with none of the gaps added later; the old lane list in its own order; the quiet routes alone."""
    m, small = model(), model(0.25, 11)
    d = projects(m, added=False)
    o = polish(Together(small, d), Together(m, d).backwards(), tries=3)["project"].to_numpy()
    lane = (d["kind"] == "lane").to_numpy()
    rows = []
    for what, order in (("merged", o), ("lanes", np.flatnonzero(lane)), ("bikeways", np.flatnonzero(~lane))):
        c = curve(m, d, order, [15, 40])
        c["commuters"] -= c["commuters"][0]
        rows.append(c.assign(what=what)[1:])
    return pd.concat(rows)


def main(step, *arg):
    out = ch.OUT / "together"
    out.mkdir(parents=True, exist_ok=True)
    if step == "order":
        what = arg[0] if arg else "main"
        share = float(arg[1]) if len(arg) > 1 else 1.0
        m = model(share, 11, funded=what != "unfunded")
        d = projects(m)
        case(m, d, what)
        r = Together(m, d).backwards()
        r["name"], r["kind"] = d["name"].to_numpy()[r["project"]], d["kind"].to_numpy()[r["project"]]
        r.to_parquet(out / f"order_{what}{'' if share == 1 else f'_{share}'}.parquet")
        print(r.head(40).round(2).to_string())
    elif step == "write":
        m = model(0.25, 11)
        d = projects(m)
        o = polish(Together(m, d), pd.read_parquet(out / "order_main.parquet"), tries=3)["project"].to_numpy()       # tidy on a sample
        m = model()
        T = Together(m, d)
        r = T.replay(o)                                                                                            # score on every trip
        r.to_parquet(out / "final.parquet")
        print("easy commutes and everyday trips before the first project, with the City's funded projects built:", T.start)
        print(write(m, d, r).head(40).to_string())
    elif step == "compare":
        print(compare()[["what", "budget", "spend", "projects", "benefit", "commuters"]].round(1).to_string())
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(*sys.argv[1:] or ("",))
