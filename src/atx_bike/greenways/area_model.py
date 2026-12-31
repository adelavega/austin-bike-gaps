"""The South 5th car model, for any area prepared by area_net: fit to counts, then test plans.

    python -m atx_bike.greenways.area_model fit grover 2015      # or recent: the State's 2023 estimates

A plan is a dictionary, in the same terms the web page uses. A state is a half block and a direction: 2i with the way
block i is drawn, 2i+1 against it.
    cut    blocks with a filter in the middle: bikes pass, cars turn back
    enter  states no car may turn into: half closures. Cars can still come out, and bikes go both ways
    one    states cars may use on one-way blocks
    ban    pairs of states: single turns that are banned
    hump   blocks that get speed cushions, about one every 300 feet
"""
import sys

import numba as nb
import numpy as np
import pandas as pd

from atx_bike.greenways.area_net import HOME, carried, load
from atx_bike.greenways.diverter_fast import _flow, _one, base_run
from atx_bike.greenways.diverter_model import Model

DRAWS = 10
CUSHION_FT, CUSHION_S = 300.0, 0.7  # one speed cushion every 300 feet, as Seattle does. At 0.7 seconds each, the five routes lose a fifth of their cars on average, as real streets did
CASES = ("2015", "recent")


def model(area, draws=DRAWS, seed=5, **par):
    m = Model(draws=draws, seed=seed, net=load(area))
    m.par.update(par)
    m.area = area
    d = HOME / area
    lv = pd.read_parquet(d / "level.parquet")
    m.level = lv.level.reindex(m.s.block).fillna(1).values
    m.width = lv.width.reindex(m.s.block).values
    m.lane = lv.lane.reindex(m.s.block).fillna("").values
    m.humps0 = m.T["ncush"]
    return m


# ---- fitting ---------------------------------------------------------------------------------------------------------
def by_row(m):
    d = HOME / m.area
    c, a = pd.read_parquet(d / "counts.parquet"), pd.read_parquet(d / "est.parquet")
    on = m.s.reset_index().groupby("block")["index"].first()
    c["seg"], a["seg"] = c.block.map(on), a.block.map(on)
    return c, a.set_index("seg")


def gate_trips(m, case):
    """Cars a day through each street that leaves the area: counts where there are any, else the State's estimate."""
    c, a = by_row(m)
    s = m.s
    g = s.loc[m.gates]
    v = a.aadt23.reindex(m.gates).values / np.maximum(a.nl.reindex(m.gates).fillna(1).values, 1)
    small = {"residential": 700, "unclassified": 700, "living_street": 200, "tertiary": 3000}
    link = g.hw.str.contains("link").values
    v = np.where(np.isnan(v), np.where(link, 2500, g.cls.map(small).fillna(20000)), v)
    cap = np.where(link, 5000, g.cls.map({"residential": 1200, "unclassified": 1200, "living_street": 400, "tertiary": 6000}).fillna(60000))
    v = np.minimum(v, cap)
    big = c[(c.year == 2015) & c.cls.isin(["primary", "secondary", "tertiary"])]
    mid = s.geometry.interpolate(0.5, normalized=True)
    for i, k in enumerate(m.gates):
        if case == "2015" and not link[i]:
            q = c[(c.year == 2015) & (c.seg == k)]
            if len(q):
                v[i] = q.v.mean()
                continue
            q = big[big["name"] == g["name"].iloc[i]]  # the same street, counted nearby
            if len(q):
                d = mid[q.seg].distance(mid[k]).values
                if d.min() < 8000 and g.cls.iloc[i] != "residential":
                    both = s.ow[k] != 0 and s.ow[q.seg.iloc[d.argmin()]] == 0
                    v[i] = q.v.iloc[d.argmin()] / (2 if both else 1)
    return v


def targets(m, case):
    """Blocks, cars a day to match, and weights: 1 for a 2015 count, 0.5 for 2010, and little for an estimate."""
    c, a = by_row(m)
    s = m.s
    rows = {}
    link = s.hw.str.contains("link")
    if case == "2015":
        for y, w in ((2010, 0.5), (2015, 1.0)):
            for k, v in c[c.year == y].groupby("seg").v.mean().items():
                rows[int(k)] = (v, w)
        q = a[(a.nl == 1) & s.cls.reindex(a.index).isin(["residential", "tertiary", "unclassified"]) & (s.gate.reindex(a.index) == "")]
        for k in q.index:  # recent estimates only steer streets that were never counted
            if k not in rows and q.aadt23[k] > 20:
                rows[int(k)] = (max(q.aadt23[k] * 1.3, 80), 0.12)
    else:
        q = a[(a.nl == 1) & ~link.reindex(a.index)]
        for k in q.index:
            if q.aadt23[k] > 20:
                rows[int(k)] = (max(q.aadt23[k], 60), {"primary": 0.5, "secondary": 0.5, "tertiary": 0.5}.get(s.cls[k], 0.15))
    seg = np.array(sorted(rows))
    return seg, np.array([rows[k][0] for k in seg]), np.array([rows[k][1] for k in seg])


def fit(area, case):
    m = model(area)
    s = m.s
    R = Route(m)
    od0 = m.prior(gate_trips(m, case))
    seg, tgt, w = targets(m, case)
    hard = w >= 0.5
    on = np.isin(s.block.values[seg], R.blocks)
    near = (s.geometry.iloc[seg].distance(R.line) < 2000).values & (m.rank[seg] < 4)
    W = np.where(on & (hard | (case != "2015")), w * 15, np.where(near & hard, w * 3, w))
    r = m.route()
    od = m.fit(r, od0, seg, tgt, W, iters=200, step=0.4, pull=0.004)
    np.fill_diagonal(od, 0)
    k = np.where(od >= 0.05, od, 0)  # the page carries the whole table, so drop pairs under one car every 20 days
    k = np.round(k * od.sum() / k.sum(), 2)
    np.save(HOME / area / f"od_{case}.npy", k.astype(np.float32))
    v = m.two_way(m.flows(r, k))
    e = np.abs(np.maximum(v[seg], 1) / tgt - 1)
    small = m.rank[seg] < 4
    say = lambda q: f"{q.sum()} places, typically {np.median(e[q]):.0%} off, {(e[q] < 0.25).mean():.0%} within 25%"
    print(f"{area} {case}: {k.sum():,.0f} trips | all {say(hard)} | local and collector {say(hard & small)} | on the route {say(on & hard)}")
    t = pd.DataFrame({"name": s["name"].values[seg], "block": s.block.values[seg], "count": tgt.round(), "model": v[seg].round(), "w": w})[(on | near) & hard]
    print(t.sort_values(["name", "block"]).to_string(index=False))


# ---- the route -------------------------------------------------------------------------------------------------------
class Route:
    """Blocks of the bikeway in riding order, with how far along the route each one starts and ends (feet)."""

    def __init__(self, m):
        import networkx as nx
        from atx_bike.greenways.area_net import line_of

        self.m = m
        s = m.s
        self.line = carried(m.area, s)
        d = np.max([s.geometry.interpolate(f, normalized=True).distance(self.line).values for f in (0.15, 0.5, 0.85)], axis=0)
        near = np.flatnonzero((d < 45) & (s.gate == "").values & ~s.hw.str.contains("motorway|link").values)
        # the way through: from the block at the start of the drawn line to the farthest one, over blocks on the line
        g = nx.Graph()
        for i in range(len(s)):
            if s.gate[i] == "" and not s.hw[i].startswith("motorway"):
                w = s.m[i] * (1 if i in set(near) else 25)
                if not g.has_edge(s.a[i], s.b[i]) or g[s.a[i]][s.b[i]]["w"] > w:
                    g.add_edge(s.a[i], s.b[i], w=w, i=i)
        c = line_of(m.area).coords
        node = lambda p: min(g, key=lambda n: np.hypot(m.pts[n][0] - p[0], m.pts[n][1] - p[1]))
        a, b = node(c[0]), node(c[-1])
        if m.pts[a][1] < m.pts[b][1]:
            a, b = b, a  # north end first
        if hasattr(self.line, "geoms") or m.area == "clawson":
            low = [n for i in near if s.name[i] == "Emerald Forest Drive" for n in (s.a[i], s.b[i])]
            b = min(low, key=lambda n: m.pts[n][1]) if low else b
        self.lay(nx.shortest_path(g, a, b, weight="w"), g)

    def lay(self, p, g):
        """Set the route from a list of corners."""
        s = self.m.s
        self.graph, self.path = g, p
        self.seg = np.array([g[x][y]["i"] for x, y in zip(p, p[1:])])
        self.fwd = np.array([s.a[i] == x for i, x in zip(self.seg, p)])  # ridden the way it is drawn?
        self.at = np.r_[0, np.cumsum(s.m.values[self.seg] / 0.3048)]
        self.blocks = pd.unique(s.block.values[self.seg])

    def through(self, first, last, names, end=False):
        """The same route, but carried along other streets: from the first corner it has with ``first`` to the last one with ``last``,
        using only the named streets. end: stop there."""
        import copy

        import networkx as nx

        s = self.m.s
        on = lambda n, street: any(s.name[i] == street for i in self.m.T["inc"].get(n, []))
        k = next(k for k, n in enumerate(self.path) if on(n, first))
        h = nx.Graph()
        for i in np.flatnonzero(s.name.isin(names) & (s.gate == "")):
            if not h.has_edge(s.a[i], s.b[i]) or s.m[h[s.a[i]][s.b[i]]["i"]] > s.m[i]:
                h.add_edge(s.a[i], s.b[i], w=s.m[i], i=int(i))
        if end:
            goal = min((n for n in h if on(n, last)), key=lambda n: nx.shortest_path_length(h, self.path[k], n, weight="w"))
            tail = []
        else:
            j = min((j for j, n in enumerate(self.path) if n in h and on(n, last)), key=lambda j: nx.shortest_path_length(h, self.path[k], self.path[j], weight="w"))
            goal, tail = self.path[j], self.path[j + 1:]
        mid = nx.shortest_path(h, self.path[k], goal, weight="w")
        g = nx.compose(self.graph, h)
        for x, y in zip(mid, mid[1:]):
            g.add_edge(x, y, **h[x][y])
        new = copy.copy(self)
        new.lay(self.path[:k] + mid + tail, g)
        return new


# ---- quick re-routing, with speed cushions ---------------------------------------------------------------------------
@nb.njit(parallel=True, cache=True)
def change(ptr, to, costs, ts, srcs, w, dst, od, pred, x, lost, ban, shut, slower, fe, ff, least=0.0):
    """New minus old cars on every state. shut: closed states. slower: states that take longer. Other trips keep their route."""
    nz, nd, n = srcs.shape[0], ts.shape[0], ts.shape[1]
    out = np.zeros((nz, n))
    dl = np.zeros(nz)
    for z in nb.prange(nz):
        dist, pr, order = np.empty(n), np.empty(n, np.int32), np.empty(n, np.int32)
        hd, hi, done, fl = np.empty(4 * n + 8), np.empty(4 * n + 8, np.int32), np.empty(n, nb.boolean), np.empty(n)
        src = np.empty(2, np.int32)
        for k in range(nd):
            hit = False
            for i in range(len(fe)):
                if pred[z, k, ff[i]] == fe[i] and x[z, k, ff[i]] > least:
                    hit = True
                    break
            if not hit:
                for q in (shut, slower):
                    for i in range(len(q)):
                        if x[z, k, q[i]] > least:
                            hit = True
                            break
            if not hit:
                continue
            for j in range(2):
                src[j] = srcs[z, j]
                for i in range(len(shut)):
                    if src[j] == shut[i]:
                        src[j] = -1
            m = _one(ptr, to, costs[k], ts[k], ban, src, w[z], n, dist, pr, order, hd, hi, done)
            l = _flow(ts[k], dist, pr, order, m, dst, w, od[z], src, w[z], fl, nz, z)
            dl[z] += (l - lost[z, k]) / nd
            for i in range(n):
                out[z, i] += (fl[i] - x[z, k, i]) / nd
    tot = np.zeros(n)
    for z in range(nz):
        tot += out[z]
    return tot, dl.sum()


class Tester:
    """Holds the routes drivers take today so a plan can be scored quickly. With hump, it starts from streets that have those cushions."""

    def __init__(self, m, od, hump=(), least=0.0):
        self.m = m
        E, F = m.T["E"], m.T["F"]
        self.o = np.lexsort((F, E))
        ptr = np.zeros(m.n + 1, np.int32)
        np.add.at(ptr, E + 1, 1)
        self.ptr = np.cumsum(ptr).astype(np.int32)
        self.to, self.frm = F[self.o].astype(np.int32), E[self.o].astype(np.int32)
        self.t, c = m.costs()
        self.c = c[:, self.o]
        self.hump = list(hump)
        self.least = least  # when searching, leave alone the odd trip: origins that send fewer cars a day than this through a change
        if self.hump:
            self.t = self.t * (1 + np.repeat(self.slower(dict(hump=self.hump)) / m.T["t"][::2], 2))
        self.od, self.w = od.astype(np.float64), m.w
        self.pred, self.x, self.lost = base_run(self.ptr, self.to, self.c, self.t, m.src, self.w, m.dst, self.od)
        self.base = self.x.sum(axis=(0, 1), dtype=np.float64) / m.draws
        self.v0 = m.two_way(self.base)
        self.half = {}
        for i in np.flatnonzero(m.s.half.values > 0):
            self.half.setdefault(int(m.s.block[i]), []).append(int(i))

    def closures(self, plan):
        """Banned turns and shut states for a plan."""
        m = self.m
        b = m.s.block.values
        f, t = self.frm, self.to
        ban = np.zeros(len(t), bool)
        for k in plan.get("cut", ()):
            i, j = self.half[k]
            ban |= ((f >> 1 == i) & (t >> 1 == j)) | ((f >> 1 == j) & (t >> 1 == i))
        for e in plan.get("enter", ()):
            ban |= (t == e) & (b[f >> 1] != b[e >> 1])
        for x, y in plan.get("ban", ()):
            ban |= (f == x) & (t == y)
        shut = np.array(sorted(e ^ 1 for e in plan.get("one", ())), np.int32)
        return ban | np.isin(f, shut) | np.isin(t, shut), shut

    def slower(self, plan):
        """Extra seconds on each half block from new speed cushions, on top of any that are there."""
        m = self.m
        add = np.zeros(len(m.s))
        for k in set(plan.get("hump", ())) - set(self.hump if hasattr(self, "base") else ()):
            q = np.flatnonzero(m.s.block.values == k)
            ft = m.s.m.values[q].sum() / 0.3048
            extra = max(round(ft / CUSHION_FT) - m.humps0[q].sum(), 0)
            add[q] = extra * CUSHION_S * m.s.m.values[q] / m.s.m.values[q].sum()
        return add

    def flow(self, plan):
        """Cars a day on each half block (both ways added), and trips with no way through."""
        m = self.m
        ban, shut = self.closures(plan)
        add = self.slower(plan)
        t = self.t
        if add.any():
            b = np.repeat(m.T["t"][::2], 2)
            t = self.t * (1 + np.repeat(add, 2) / b)
        dst = m.dst.copy()
        dst[np.isin(dst, shut)] = -1
        i = np.flatnonzero(ban)
        d, lost = change(self.ptr, self.to, self.c, t, m.src, self.w, dst, self.od, self.pred, self.x, self.lost, ban, shut, np.flatnonzero(np.repeat(add > 0, 2)).astype(np.int32), self.frm[i], self.to[i], self.least)
        return m.two_way(self.base + d), lost


if __name__ == "__main__":
    fit(sys.argv[2], sys.argv[3])
