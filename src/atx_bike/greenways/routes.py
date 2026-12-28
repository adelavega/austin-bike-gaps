"""Whole candidate greenways: continuous routes with every link and crossing they need.

Two sources. Twins: the best quiet route beside each stretch of big street. Hubs: the best quiet route between busy
places 1.5 to 5 miles apart. Each is found with money turned into distance (``GAMMA`` metres per dollar), then scored
as a whole.
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from numba import njit
from scipy.spatial import cKDTree

from atx_bike.greenways import network as gn
from atx_bike.packages.routing import _pop, _push

GAMMA = 6e-4       # a $575,000 beacon is worth a 345 m detour; a treated mile of street costs 360 m


@njit(cache=True)
def _tree(indptr, arc_to, arc_add, arc_cross, state_cost, state_head, out_ptr, out_state, n0, targets, lim):
    """Best way from one corner to each target. Returns, per target, its cost, and the states and crossings used, end to end."""
    S = len(state_cost)
    dist, prev, via = np.full(S, np.inf), np.full(S, -1), np.full(S, -1)
    hd, hn = np.empty(6 * S), np.empty(6 * S, np.int64)
    best, bestst = np.full(len(out_ptr) - 1, np.inf), np.full(len(out_ptr) - 1, -1)
    size = 0
    for q in range(out_ptr[n0], out_ptr[n0 + 1]):
        s = out_state[q]
        if state_cost[s] <= lim:
            dist[s] = state_cost[s]
            size = _push(hd, hn, size, dist[s], s)
    left = len(targets)
    want = np.zeros(len(out_ptr) - 1, np.bool_)
    for x in targets:
        want[x] = True
    while size > 0 and left > 0:
        d, s, size = _pop(hd, hn, size)
        if d > dist[s]:
            continue
        h = state_head[s]
        if d < best[h]:
            best[h] = d; bestst[h] = s
            if want[h]:
                want[h] = False; left -= 1
        for q in range(indptr[s], indptr[s + 1]):
            v = arc_to[q]
            nd = d + arc_add[q] + state_cost[v]
            if nd <= lim and nd < dist[v]:
                dist[v] = nd; prev[v] = s; via[v] = arc_cross[q]
                size = _push(hd, hn, size, nd, v)
    st, cr, ptr = [0][:0], [0][:0], [0]
    for x in targets:
        s = bestst[x]
        while s >= 0:
            st.append(s); cr.append(via[s]); s = prev[s]
        ptr.append(len(st))
    return best[targets], np.array(st), np.array(cr), np.array(ptr)


class Finder:
    def __init__(self, m, gamma=GAMMA, busy_ok=True):
        self.m, self.n, self.gamma = m, m.n, gamma
        pc = np.minimum(m.now, np.where(np.isfinite(m.then), m.then + gamma * m.price, np.inf))
        if busy_ok:       # along a big street only for short jogs, on a two-way side path at $4.7M a mile
            b = m.kind == gn.BUSY
            self.jog = 4.7e6 / gn.MILE * m.n.piece["len"].to_numpy()
            pc[b] = np.minimum(m.now, 1.6 * (m.n.piece["len"] * m.n.piece["hill"]).to_numpy() + gamma * self.jog)[b]
        else:
            pc[m.kind == gn.BUSY] = np.inf
        pc[(m.kind == gn.LANE) & m.n.piece["big"].to_numpy()] *= 1.25        # a greenway should be on quiet streets where it can
        # nobody can promise a campus street, and links over a railway, a house lot or a cliff are left out of the main case
        pc[((m.n.piece["own"] == 2) & (m.kind == gn.QUIET)).to_numpy() | (m.n.piece["cls"] == "D").to_numpy()] = np.inf
        self.pc = pc
        self.sc = np.repeat(pc[m.cp], 2)
        self.add = self.n.arc_turn + np.append(gamma * m.cprice, 0.0)[self.n.arc_cross]

    def paths(self, a, targets, lim=20000.0):
        c, st, cr, ptr = _tree(self.n.indptr, self.n.arc_to, self.add, self.n.arc_cross, self.sc, self.m.head, self.n.out_ptr, self.n.out_state, a, np.asarray(targets, np.int64), lim)
        out = []
        for i in range(len(targets)):
            s, x = st[ptr[i]:ptr[i + 1]][::-1], cr[ptr[i]:ptr[i + 1]][::-1]
            out.append(None if not len(s) else {"cost": c[i], "states": s, "crosses": x[x >= 0]})
        return out


def side_lane(m) -> np.ndarray:
    """Pieces of small street that already have a bike lane."""
    if "side_lane" not in m.n.cache:
        p = m.n.piece
        m.n.cache["side_lane"] = (m.kind == gn.LANE) & ~p["big"].to_numpy(bool) & ~np.isin(p["highway"], ["secondary", "secondary_link", "primary", "primary_link", "trunk", "trunk_link"])
    return m.n.cache["side_lane"]


def both_ways(f: Finder, r: dict) -> dict:
    """Add the crossings the ride back needs. Lanes on a big street run with traffic, so the way back can need another one."""
    m, full = f.m, f.sc
    on = np.zeros(len(m.price), bool)
    on[r["pieces"]] = True
    f.sc = np.where(np.repeat(on[m.cp], 2), full, np.inf)
    a, b = m_ends(f, r["states"])
    back = f.paths(b, [a], lim=1e9)[0]
    f.sc = full
    out = r | {"back": back is not None}
    if back is not None:
        more = np.setdiff1d(back["crosses"], r["crosses"])
        out["crosses"] = np.union1d(r["crosses"], more).astype(int)
        usd = m.cprice[more].sum() / 1e6
        out |= {"musd": r["musd"] + usd, "cross_musd": r["cross_musd"] + usd, "crossings": len(out["crosses"])}
    return out


def big_streets(m, min_m=1600.0):
    """Unfixed stretches of big street, as ordered points about every 400 m."""
    p = m.n.piece
    b = p[(p["kind"] == gn.BUSY) & p["big"] & p["austin"] & (p["name"] != "")]
    rows = []
    for nm, g in b.groupby("name"):
        mid = np.array([[q.x, q.y] for q in g.geometry.interpolate(0.5, normalized=True)])
        if g["len"].sum() < min_m:
            continue
        t = cKDTree(mid)
        pairs = t.query_pairs(500, output_type="ndarray")
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        _, lab = connected_components(coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(mid), len(mid))), directed=False)
        for k in np.unique(lab):
            x = mid[lab == k]
            c = x - x.mean(0)
            ax = np.linalg.svd(c, full_matrices=False)[2][0]
            s = c @ ax
            if np.ptp(s) < min_m:
                continue
            q = np.arange(s.min(), s.max() + 1, 400.0)
            pt = np.array([x[np.abs(s - v).argmin()] for v in q])
            rows.append((nm, pt))
    return rows


def main_corners(f: Finder) -> np.ndarray:
    """Corners on quiet streets and paths that a rider can reach from the middle of town once links and crossings exist."""
    m, p = f.m, f.n.piece
    q = np.isin(m.kind, [gn.QUIET, gn.PATH]) & p["austin"].to_numpy()
    ends = np.unique(np.concatenate([p["a"].to_numpy()[q], p["b"].to_numpy()[q]]))
    mid = np.array([621300.0, 3350700.0])           # near the Capitol, EPSG:32614
    for c in ends[np.argsort(((f.n.node_xy[ends] - mid) ** 2).sum(1))[:20]]:
        ok = np.isfinite(_tree(f.n.indptr, f.n.arc_to, f.add, f.n.arc_cross, f.sc, m.head, f.n.out_ptr, f.n.out_state, c, ends, 1e6)[0])
        if ok.mean() > 0.5:
            return ends[ok]
    raise RuntimeError("no connected start corner")


def describe(f: Finder, r: dict) -> dict:
    """Length, cost, turns, crossings, hills and streets of one route."""
    m, n = f.m, f.n
    s = r["states"]
    pc = m.cp[s >> 1]
    p = n.piece
    L, kind = p["len"].to_numpy()[pc], m.kind[pc]
    heads = np.array([_edge_dir(n, m, x) for x in s])
    turn = np.abs((heads[1:, 0] - heads[:-1, 1] + np.pi) % (2 * np.pi) - np.pi) if len(s) > 1 else np.zeros(0)
    own = side_lane(m)[pc]
    upgrade = m.then[pc] + f.gamma * m.price[pc] < m.now[pc]        # a street with lanes is rebuilt only where that is worth its price
    build = np.unique(pc[(m.price[pc] > 0) & (kind != gn.BUSY) & (~own | upgrade)])
    jog = L[kind == gn.BUSY].sum()
    x = np.unique(r["crosses"])
    rise = p["rise"].to_numpy()[pc] * np.where(s % 2 == 0, 1, -1)
    street, run = p["name"].to_numpy()[pc], []
    for nm, l in zip(street, L):
        if run and run[-1][0] == nm:
            run[-1][1] += l
        else:
            run.append([nm, l])
    return {"mi": L.sum() / gn.MILE, "musd": (m.price[build].sum() + m.cprice[x].sum() + 4.7e6 / gn.MILE * jog) / 1e6,
            "street_musd": m.price[build][np.isin(m.kind[build], [gn.QUIET, gn.LANE])].sum() / 1e6, "link_musd": m.price[build][m.kind[build] == gn.LINK].sum() / 1e6,
            "cross_musd": m.cprice[x].sum() / 1e6, "links": int((kind == gn.LINK).sum()), "crossings": len(x), "turns": int((turn > 0.87).sum()),
            "states": s, "path_share": float(L[kind == gn.PATH].sum() / L.sum()), "quiet_share": float(L[np.isin(kind, [gn.QUIET, gn.LINK])].sum() / L.sum()), "lane_share": float(L[(kind == gn.LANE) & ~own].sum() / L.sum()), "striped_share": float(L[own].sum() / L.sum()), "jog_m": float(jog),
            "climb_m": float(rise[rise > 0].sum()), "steep_share": float(L[p["hill"].to_numpy()[pc] >= 1.9].sum() / L.sum()),
            "streets": [(a, round(b)) for a, b in run if a and b > 120], "pieces": pc, "build": build, "crosses": x}


def _edge_dir(n, m, s):
    i = m.cp[s >> 1]
    c = n.cache.setdefault("hd", None)
    if c is None:
        g = n.piece.geometry.to_numpy()
        a, b = gn._heading(g, False), gn._heading(g, True)
        c = n.cache["hd"] = (a, b)
    a, b = c
    # leaving direction at the start, travel direction at the finish
    return (a[i], (b[i] + np.pi) % (2 * np.pi)) if s % 2 == 0 else (b[i], (a[i] + np.pi) % (2 * np.pi))


def twins(f: Finder, corners, width=800.0, min_m=1600.0):
    """For each unfixed stretch of big street, the best quiet way from one end to the other within half a mile of it."""
    m, n = f.m, f.n
    mid = np.array([[q.x, q.y] for q in shapely.line_interpolate_point(n.piece.geometry.to_numpy(), 0.5, normalized=True)])
    tree = cKDTree(n.node_xy[corners])
    out = []
    full = f.sc
    for name, pt in big_streets(m, min_m):
        line = shapely.LineString(pt)
        near = shapely.dwithin(line, shapely.points(mid), width)
        f.sc = np.where(np.repeat(near[m.cp], 2), full, np.inf)
        A, B = (corners[[i for i in tree.query_ball_point(e, 500.0)]] for e in (pt[0], pt[-1]))
        A = A[np.argsort(((n.node_xy[A] - pt[0]) ** 2).sum(1))[:6]] if len(A) else A
        B = B[np.argsort(((n.node_xy[B] - pt[-1]) ** 2).sum(1))[:25]] if len(B) else B
        best = None
        for a in A:
            for b, r in zip(B, f.paths(a, B, lim=6 * line.length + 4000)):
                if r is None:
                    continue
                miss = np.hypot(*(n.node_xy[a] - pt[0])) + np.hypot(*(n.node_xy[b] - pt[-1]))
                if best is None or r["cost"] + 1.5 * miss < best[0]:
                    best = (r["cost"] + 1.5 * miss, r)
        row = {"big_street": name, "big_mi": line.length / gn.MILE, "line": line}
        if best is not None:
            d = describe(f, best[1])
            path = shapely.union_all(n.piece.geometry.to_numpy()[d["pieces"]])
            row |= d | {"cost": best[1]["cost"], "ratio": d["mi"] / row["big_mi"], "off_m": float(np.median(shapely.distance(path, shapely.points(pt))))}
        out.append(row)
    f.sc = full
    return pd.DataFrame(out)


def hubs(m, k=70, apart=700.0) -> pd.DataFrame:
    """The busiest trip ends (jobs, homes, shops, schools), at least ``apart`` metres from one another."""
    t = m.t
    w = np.bincount(t.a, t.w, len(m.n.node_xy)) + np.bincount(t.b, t.w, len(m.n.node_xy))
    q = np.flatnonzero(w)
    tree = cKDTree(m.n.node_xy[q])
    near = np.array([w[q[i]].sum() for i in tree.query_ball_point(m.n.node_xy[q], 450.0)])
    pick = []
    for i in np.argsort(-near):
        if all(np.hypot(*(m.n.node_xy[q[i]] - m.n.node_xy[j])) >= apart for j in pick):
            pick.append(q[i])
        if len(pick) == k:
            break
    return np.array(pick)


def m_ends(f: Finder, s) -> tuple[int, int]:
    """First and last corner of a route."""
    first = s[0] ^ 1                                  # the same piece ridden the other way ends where this one starts
    return int(f.m.head[first]), int(f.m.head[s[-1]])


def between_hubs(f: Finder, H, lo=1.5, hi=5.0, max_ratio=1.5) -> list[dict]:
    """The best quiet route for every pair of hubs ``lo`` to ``hi`` miles apart, without near-copies."""
    xy, out = f.n.node_xy, []
    for i, a in enumerate(H[:-1]):
        B = H[i + 1:]
        d = np.hypot(*(xy[B] - xy[a]).T) / gn.MILE
        B, d = B[(d >= lo) & (d <= hi)], d[(d >= lo) & (d <= hi)]
        for b, dd, r in zip(B, d, f.paths(a, B, lim=20000.0)):
            if r is None:
                continue
            whole = describe(f, r)
            if whole["mi"] > max_ratio * dd:
                continue
            for part in sections(f, r):
                x = describe(f, part)
                q = m_ends(f, part["states"])
                x["direct_mi"] = float(np.hypot(*(xy[q[0]] - xy[q[1]]))) / gn.MILE
                x["ratio"] = x["mi"] / max(x["direct_mi"], 0.1)
                if is_greenway(x) and x["ratio"] <= max_ratio:
                    out.append(x | {"a": int(q[0]), "b": int(q[1])})
    return out


class Judge:
    """What one route adds for the trips it could serve, starting from a given set of things already built."""

    def __init__(self, m, pieces=None, crosses=None):
        self.m = m
        self.pc, self.cc = m.now.copy(), m.cnow.copy()
        self.add(pieces, crosses)

    def add(self, pieces=None, crosses=None):
        if pieces is not None and len(pieces):
            self.pc[pieces] = np.minimum(self.pc[pieces], self.m.then[pieces])
        if crosses is not None and len(crosses):
            self.cc[crosses] = 0.0
        self.base = self.m._run(self.pc, self.cc)[0]

    def gain(self, pieces, crosses, xy=None):
        from atx_bike.greenways.search import WORTH, Trips
        m, t = self.m, self.m.t
        if xy is None:
            xy = m.n.node_xy[np.unique(m.n.piece["a"].to_numpy()[pieces])]
        xy = xy[np.unique((xy // 400).astype(int), axis=0, return_index=True)[1]]
        cells = np.unique(np.concatenate([t.a, t.b]))
        D = np.sqrt(((m.n.node_xy[cells][:, None] - xy[None]) ** 2).sum(2)).astype(np.float32)      # distance from each trip end to each part of the route
        ia, ib = np.searchsorted(cells, t.a), np.searchsorted(cells, t.b)
        near = np.zeros(len(t.a), bool)
        for q in range(len(xy)):
            near |= D[ia, q] + D[ib, q] <= WORTH * t.direct
        i = np.flatnonzero(near)
        if not len(i):
            return {"km": 0.0, "easy_commute": 0.0, "easy_everyday": 0.0}
        src, first = np.unique(t.a[i], return_index=True)
        s = Trips(t.a[i], t.b[i], t.w[i], t.kind[i], t.direct[i], src, np.append(first, len(i)).astype(np.int64))
        pc, cc = self.pc.copy(), self.cc.copy()
        pc[pieces] = np.minimum(pc[pieces], m.then[pieces])
        cc[crosses] = 0.0
        c, old = m._run(pc, cc, s)[0], self.base[i]
        f = lambda x: np.where(np.isfinite(x), np.maximum(WORTH * s.direct - x, 0), 0.0)
        new = (c <= 1.3 * s.direct) & ~(old <= 1.3 * s.direct)
        return {"km": float((s.w * (f(c) - f(old))).sum() / 1000), "easy_commute": float(s.w[new & (s.kind == 0)].sum() / 1000),
                "easy_everyday": float(s.w[new & (s.kind == 1)].sum() / 1000)}


def rivals(m, pieces, width=700.0) -> list[dict]:
    """Big streets without a safe lane that run beside a route: name, stretch, and how much of the route each covers."""
    p = m.n.piece
    g = p.geometry.to_numpy()
    if "axis" not in m.n.cache:
        e = np.array([[*q.coords[0], *q.coords[-1]] for q in g])
        m.n.cache["axis"] = np.arctan2(e[:, 3] - e[:, 1], e[:, 2] - e[:, 0]) % np.pi
        m.n.cache["mid"] = shapely.get_coordinates(shapely.line_interpolate_point(g, 0.5, normalized=True))
    ax, mid = m.n.cache["axis"], m.n.cache["mid"]
    L = p["len"].to_numpy()
    r = np.asarray(pieces)
    r = r[L[r] > 40]
    b = np.flatnonzero((m.kind == gn.BUSY) & p["big"].to_numpy() & (p["name"] != "").to_numpy())
    b = b[shapely.dwithin(shapely.multipoints(mid[r]), shapely.points(mid[b]), width)]
    if not len(b):
        return []
    t = cKDTree(mid[r])
    # a stretch of big street counts when a part of the route beside it runs the same way
    keep = np.zeros(len(b), bool)
    cover = {}
    for k, near in enumerate(t.query_ball_point(mid[b], width)):
        d = np.abs(ax[r[near]] - ax[b[k]])
        same = np.minimum(d, np.pi - d) < 0.5
        if same.any():
            keep[k] = True
            cover.setdefault(p["name"].iat[b[k]], set()).update(np.asarray(near)[same].tolist())
    b, names = b[keep], p["name"].to_numpy()[b[keep]]
    out = [{"name": k, "cover": float(L[r[list(v)]].sum() / L[r].sum()), "pieces": b[names == k], "mi": float(L[b[names == k]].sum() / gn.MILE)} for k, v in cover.items()]
    return sorted(out, key=lambda q: -q["cover"])


def lane_instead(m, J: Judge, pieces) -> dict:
    """Put a protected lane on a stretch of big street instead: its gain and price, with the crossings riders would use most."""
    p = m.n.piece
    pc, cc = J.pc.copy(), J.cc.copy()
    pc[pieces] = np.minimum(pc[pieces], m.then[pieces])
    ends = set(p["a"].to_numpy()[pieces]) | set(p["b"].to_numpy()[pieces])
    arcs_from = np.repeat(np.arange(len(m.n.indptr) - 1), np.diff(m.n.indptr))
    q = (m.n.arc_cross >= 0) & np.isin(m.head[arcs_from], list(ends))
    near = np.unique(m.n.arc_cross[q])
    try_c = cc.copy()
    try_c[near] = np.minimum(try_c[near], 150.0)                 # used only where it saves riders real distance
    _, fp, fc = m._run(pc, try_c, flow=True)
    use = near[(fc[near] >= 0.10 * max(fp[pieces].max(), 1e-9)) & (J.cc[near] > 0)]
    g = J.gain(pieces, use)
    return g | {"musd": (m.price[pieces].sum() + m.cprice[use].sum()) / 1e6, "crossings": len(use), "crosses": use}


def sections(f: Finder, r: dict, gap_m=800.0) -> list[dict]:
    """The parts of a route to build: cut wherever it rides ``gap_m`` or more on lanes and paths that already exist."""
    m = f.m
    s = r["states"]
    pc = m.cp[s >> 1]
    L = m.n.piece["len"].to_numpy()[pc]
    new = np.isin(m.kind[pc], [gn.QUIET, gn.LINK]) & (m.price[pc] > 0)
    L = np.where(side_lane(m)[pc], 0.3 * L, L)               # a small street with lanes can stay part of the route for longer
    out, start, last, old = [], None, None, 0.0
    for k in range(len(s) + 1):
        if k < len(s) and new[k]:
            if start is not None and old >= gap_m:
                out.append((start, last)); start = None
            start = k if start is None else start
            last, old = k, 0.0
        elif k < len(s):
            old += L[k]
    if start is not None:
        out.append((start, last))
    res = []
    for a, b in out:
        met = []
        for x, y in zip(s[a:b], s[a + 1:b + 1]):
            q = np.arange(f.n.indptr[x], f.n.indptr[x + 1])
            met += [k for k in f.n.arc_cross[q[f.n.arc_to[q] == y]][:1] if k >= 0]
        res.append({"cost": r["cost"], "states": s[a:b + 1], "crosses": np.array(met, int)})
    return res


def is_greenway(d: dict, min_mi=1.2) -> bool:
    """Mostly on quiet streets, links and paths; long enough to be a route; no long stretch beside a big street."""
    return d["mi"] >= min_mi and d["lane_share"] <= 0.2 and d["path_share"] <= 0.4 and d["jog_m"] <= 0.08 * d["mi"] * gn.MILE


def candidates(m, *, gammas=(3e-4, 9e-4), n_hubs=90, hi=7.0, keep=260, log=print):
    """Whole routes worth scoring: twins of big streets and routes between hubs, cheap and direct versions, near-copies dropped."""
    H, pool = hubs(m, n_hubs), []
    for g in gammas:
        f = Finder(m, g)
        c = main_corners(f)
        tw = twins(f, c)
        for _, r in tw[tw["mi"].notna()].iterrows():
            for part in sections(f, {"states": r["states"], "cost": r["cost"]}):
                x = describe(f, part)
                a, b = m_ends(f, part["states"])
                d = float(np.hypot(*(m.n.node_xy[a] - m.n.node_xy[b]))) / gn.MILE
                x |= {"a": a, "b": b, "direct_mi": d, "ratio": x["mi"] / max(d, 0.1), "kind": "twin", "gamma": g, "beside": r["big_street"]}
                if is_greenway(x) and x["ratio"] <= 1.5:
                    pool.append(x)
        pool += [r | {"kind": "hub", "gamma": g} for r in between_hubs(f, H, 1.5, hi, 1.45)]
        log(f"gamma {g}: {len(pool)} routes in the pool")
    # rank by the traffic each would carry if every greenway existed, then drop near-copies
    pc = np.where(np.isfinite(m.then) & (m.kind != gn.BUSY), np.minimum(m.now, m.then), m.now)
    _, fp, _ = m._run(pc, np.zeros(len(m.cprice)), flow=True)
    L = m.n.piece["len"].to_numpy()
    save = (np.where(np.isfinite(m.now), m.now - np.minimum(m.now, m.then), 2 * L) + 0.05 * L) * fp / 1000
    for r in pool:
        r["proxy"] = float(save[r["build"]].sum()) - 0.10 * r["musd"] * 1000
    pool.sort(key=lambda r: -r["proxy"])
    out, sets = [], []
    for r in pool:
        s = set(r["build"].tolist())
        w = L[r["build"]].sum() + 1
        if any(L[list(s & o)].sum() > 0.8 * max(w, ow) for o, ow in sets if s & o):
            continue
        r = both_ways(f, r)
        if not r["back"]:
            continue
        out.append(r); sets.append((s, w))
        if len(out) == keep:
            break
    return out


def from_lines(m, lines: gpd.GeoSeries, gamma=3e-4, width=18.0) -> list[dict | None]:
    """Routes that follow lines drawn by someone else, such as the corridors of an earlier plan. None where the map has no way along the line."""
    f, g = Finder(m, gamma), m.n.piece.geometry.to_numpy()
    full, pts = f.sc, [shapely.line_interpolate_point(g, x, normalized=True) for x in (0.15, 0.5, 0.85)]
    tree = shapely.STRtree(pts[1])
    a, b = m.n.piece["a"].to_numpy(), m.n.piece["b"].to_numpy()
    out = []
    for line in lines:
        z = line.buffer(width)
        i = tree.query(z, predicate="contains")
        i = i[shapely.contains(z, pts[0][i]) & shapely.contains(z, pts[2][i])]
        nd = np.unique(np.concatenate([a[i], b[i]]))
        out.append(None)
        if not len(i):
            continue
        on = np.zeros(len(m.price), bool)
        on[i] = True
        f.sc = np.where(np.repeat(on[m.cp], 2), full, np.inf)
        c = np.asarray(line.coords)[[0, -1], :2]
        A, B = (nd[np.argsort(np.hypot(*(m.n.node_xy[nd] - e).T))[:3]] for e in c)
        best = [r for x in A for r in f.paths(x, B, lim=1e9) if r is not None and len(r["states"]) > 1]
        f.sc = full
        if best:
            d = describe(f, max(best, key=lambda r: m.n.piece["len"].to_numpy()[m.cp[r["states"] >> 1]].sum()))
            q = m_ends(f, d["states"])
            d["direct_mi"] = float(np.hypot(*(m.n.node_xy[q[0]] - m.n.node_xy[q[1]]))) / gn.MILE
            d = both_ways(f, d | {"ratio": d["mi"] / max(d["direct_mi"], 0.1), "a": q[0], "b": q[1], "kind": "drawn", "gamma": gamma})
            if d["back"] and d["mi"] > 0.6 * line.length / gn.MILE:
                out[-1] = d
    return out


def screen(m, pool, keep=90, lam=0.25) -> list[dict]:
    """Score every candidate alone (on a sample of trips) and keep the best, by benefit after cost."""
    J = Judge(m)
    for r in pool:
        r["first"] = J.gain(r["build"], r["crosses"])["km"] - lam * r["musd"] * 1e3
    return sorted(pool, key=lambda r: -r["first"])[:keep]


def select(m, pool, lam=0.25, picks=15, start=None, log=print, min_new_mi=0.4):
    """Best next route, again and again: benefit (km of easier riding) minus ``lam`` km per $1,000, given what is already chosen."""
    import heapq

    J = start or Judge(m)
    done_p, done_c = np.zeros(len(m.price), bool), np.zeros(len(m.cprice), bool)
    L = m.n.piece["len"].to_numpy()

    def value(r):
        P, C = r["build"][~done_p[r["build"]]], r["crosses"][~done_c[r["crosses"]]]
        usd = (m.price[P].sum() + m.cprice[C].sum()) / 1e3 + 4.7e3 / gn.MILE * r["jog_m"]
        g = J.gain(P, C)
        return g["km"] - lam * usd, g, usd, L[P].sum() / gn.MILE
    heap = []
    for i, r in enumerate(pool):
        v, g, usd, mi = value(r)
        r["alone"] = g | {"musd": usd / 1e3, "new_mi": mi}
        heapq.heappush(heap, (-v, i, 0))
        if i % 50 == 49:
            log(f"  scored {i + 1} of {len(pool)}")
    chosen = []
    while heap and len(chosen) < picks:
        nv, i, stamp = heapq.heappop(heap)
        r = pool[i]
        if stamp < len(chosen):
            v, g, usd, mi = value(r)
            if mi >= min_new_mi and v > 0:
                heapq.heappush(heap, (-v, i, len(chosen)))
                r["added"] = g | {"musd": usd / 1e3, "new_mi": mi}
            continue
        r.setdefault("added", r["alone"])
        if -nv <= 0:
            break
        chosen.append(r)
        done_p[r["build"]] = True; done_c[r["crosses"]] = True
        J.add(r["build"], r["crosses"])
        a = r["added"]
        log(f"{len(chosen):2d}. {r['mi']:.1f} mi ${a['musd']:.1f}M +{a['km']:.0f} km, easy {a['easy_commute']:.2f}/{a['easy_everyday']:.2f}% | " + ", ".join(x for x, _ in r["streets"][:9]))
    return chosen, J
