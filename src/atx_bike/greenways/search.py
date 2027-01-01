"""Choose what to build: quiet-street greenways, short new links, crossings and big-street lanes, for a given budget.

Each trip takes its easiest route. A piece that must be paid for is shared by the trips that use it, so routes bundle
onto common lines (slope scaling for fixed-charge network design). A trip with no route worth taking stays out.
"""

from __future__ import annotations

from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from numba import njit, prange
from scipy.spatial import cKDTree

from atx_bike.config import load_config
from atx_bike.greenways import network as gn
from atx_bike.packages.routing import _pop, _push

WORTH = 1.5        # a trip is worth making if the route feels at most this much longer than the shortest street distance
CELL = 300.0
THREADS = 3


@dataclass
class Trips:
    a: np.ndarray
    b: np.ndarray
    w: np.ndarray
    kind: np.ndarray           # 0 commute, 1 everyday
    direct: np.ndarray
    src: np.ndarray
    ptr: np.ndarray


def thin(t: Trips, share: float, seed=0) -> Trips:
    """A sample of start points, for screening many routes quickly. Final numbers use every trip.

    Big starts (a large employer) are always in, at their true weight. Others are drawn in proportion to size and
    weighted up to match, so no single start can swing a result."""
    W = np.add.reduceat(t.w, t.ptr[:-1])
    p, want = np.minimum(1.0, share * len(W) * W / W.sum()), share * len(W)
    for _ in range(20):                                       # raise the rest until the expected number is right
        free = p < 1
        p[free] = np.minimum(1.0, p[free] * (want - (~free).sum()) / p[free].sum())
    keep = np.flatnonzero(np.random.default_rng(seed).random(len(W)) < p)
    i = np.concatenate([np.arange(t.ptr[k], t.ptr[k + 1]) for k in keep])
    w = t.w[i] / np.repeat(p[keep], np.diff(t.ptr)[keep])
    for k in (0, 1):
        w[t.kind[i] == k] *= t.w[t.kind == k].sum() / w[t.kind[i] == k].sum()
    src, first = np.unique(t.a[i], return_index=True)
    return Trips(t.a[i], t.b[i], w, t.kind[i], t.direct[i], src, np.append(first, len(i)).astype(np.int64))


@njit(cache=True, parallel=True)
def route(indptr, arc_to, arc_add, arc_cross, state_cost, state_head, out_ptr, out_state, src, ptr, dst, w, dmax, n_piece, n_cross, copy_piece, want_flow, threads):
    """Cheapest route per trip; optionally how many trips use each piece and each crossing."""
    S = len(state_cost)
    cost = np.full(len(dst), np.inf)
    fp, fc = np.zeros((threads, n_piece)), np.zeros((threads, n_cross + 1))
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
            n0 = src[i]
            for q in range(out_ptr[n0], out_ptr[n0 + 1]):
                s = out_state[q]
                c = state_cost[s]
                if c <= lim and c < dist[s]:
                    if dist[s] == np.inf:
                        touched[nt] = s; nt += 1
                    dist[s] = c; prev[s] = -1; via[s] = -1
                    size = _push(hd, hn, size, c, s)
            while size > 0:
                d, s, size = _pop(hd, hn, size)
                if d > dist[s]:
                    continue
                h = state_head[s]
                if d < best[h]:
                    best[h] = d; bestst[h] = s
                for q in range(indptr[s], indptr[s + 1]):
                    v = arc_to[q]
                    nd = d + arc_add[q] + state_cost[v]
                    if nd <= lim and nd < dist[v]:
                        if dist[v] == np.inf:
                            touched[nt] = v; nt += 1
                        dist[v] = nd; prev[v] = s; via[v] = arc_cross[q]
                        size = _push(hd, hn, size, nd, v)
            for k in range(lo, hi):
                if best[dst[k]] <= dmax[k]:
                    cost[k] = best[dst[k]]
                    if want_flow:
                        s = bestst[dst[k]]
                        while s >= 0:
                            fp[t, copy_piece[s >> 1]] += w[k]
                            fc[t, via[s]] += w[k]
                            s = prev[s]
            for j in range(nt):
                s = touched[j]
                dist[s] = np.inf
                best[state_head[s]] = np.inf
    return cost, fp.sum(0), fc.sum(0)[:n_cross]


class Model:
    def __init__(self, net: gn.Net, trips: Trips | None = None):
        self.n = net
        p = net.piece
        self.cp = net.cache["copy_piece"]
        a, b = p["a"].to_numpy(), p["b"].to_numpy()
        self.head = np.empty(2 * len(self.cp), np.int64)
        self.head[0::2], self.head[1::2] = b[self.cp], a[self.cp]
        self.now, self.then, self.price = p["now"].to_numpy(float), p["then"].to_numpy(float), p["price"].to_numpy(float)
        self.cprice = net.cross["price"].to_numpy(float)
        self.cnow = net.cross["now"].to_numpy(float)               # what an unbuilt crossing feels like
        self.kind = p["kind"].to_numpy()
        self.t = trips if trips is not None else self.trips()

    def _run(self, piece_cost, cross_cost, t=None, flow=False, dmax=None, turn=True):
        t = t or self.t
        n = self.n
        add = (n.arc_turn if turn else np.zeros(len(n.arc_turn))) + np.append(cross_cost, 0.0)[n.arc_cross]
        return route(n.indptr, n.arc_to, add, n.arc_cross, np.repeat(piece_cost[self.cp], 2), self.head, n.out_ptr, n.out_state, t.src, t.ptr, t.b, t.w,
                     t.direct * WORTH if dmax is None else dmax, len(piece_cost), len(cross_cost), self.cp, flow, THREADS)

    def trips(self, beyond=False) -> Trips:
        """Commutes up to 5 miles and everyday trips up to 3, each weighted to the same total, on ~300 m cells.

        ``beyond`` adds the commutes with an end outside the city, at the same weight per commuter."""
        cfg = load_config()
        n, p = self.n, self.n.piece
        good = np.isin(p["kind"], [gn.QUIET, gn.PATH, gn.LANE]) & (p["austin"].to_numpy() | beyond)
        # the connected calm map, ignoring crossings, so nobody starts on a stranded scrap
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        N = len(n.node_xy)
        _, comp = connected_components(coo_matrix((np.ones(len(p)), (p["a"], p["b"])), shape=(N, N)), directed=False)
        ends = np.unique(np.concatenate([p["a"].to_numpy()[good], p["b"].to_numpy()[good]]))
        ends = ends[comp[ends] == np.bincount(comp[ends]).argmax()]
        tree = cKDTree(n.node_xy[ends])
        L = pd.read_parquet(cfg.processed_dir / "lodes_short_od_austin.parquet")
        from atx_bike.spatial import load_austin_boundary
        city = load_austin_boundary(cfg, include_limited_purpose=False).geometry.iloc[0]
        shapely.prepare(city)
        inside = shapely.contains_xy(city, L["h_x"], L["h_y"]) & shapely.contains_xy(city, L["w_x"], L["w_y"])
        in_city = L["total_jobs"].to_numpy(float)[inside].sum()
        L = L[inside | beyond]
        from atx_bike.packages import corrections as cr
        P, _ = cr.load()
        ev = P.trips["everyday"]
        A = np.vstack([L[["h_x", "h_y"]].to_numpy(), P.node_xy[ev.src]])
        B = np.vstack([L[["w_x", "w_y"]].to_numpy(), P.node_xy[ev.dst]])
        w = np.concatenate([L["total_jobs"].to_numpy(float), ev.w])
        k = np.repeat([0, 1], [len(L), len(ev.w)])
        w[k == 0] *= 1e5 / in_city; w[k == 1] *= 1e5 / w[k == 1].sum()

        def snap(xy):
            """Nearest calm corner, then the busiest such corner in the same cell."""
            d, i = tree.query(xy)
            return ends[i], d
        a, da = snap(A); b, db = snap(B)
        ok = (da < 500) & (db < 500)
        cell = lambda x: (n.node_xy[x] // CELL).astype(int) @ np.array([1, 100000])
        use = pd.concat([pd.DataFrame({"n": a[ok], "w": w[ok]}), pd.DataFrame({"n": b[ok], "w": w[ok]})]).groupby("n")["w"].sum().reset_index()
        use["c"] = cell(use["n"].to_numpy())
        rep = use.sort_values("w").drop_duplicates("c", keep="last").set_index("c")["n"]
        d = pd.DataFrame({"a": rep.reindex(cell(a[ok])).to_numpy(), "b": rep.reindex(cell(b[ok])).to_numpy(), "k": k[ok], "w": w[ok]})
        d = d[d["a"] != d["b"]]
        # few starts, many ends: route from the side with fewer distinct corners
        d = d.groupby(["b", "a", "k"], as_index=False)["w"].sum().rename(columns={"a": "b", "b": "a"}).sort_values("a")
        src, first = np.unique(d["a"], return_index=True)
        t = Trips(d["a"].to_numpy(), d["b"].to_numpy(), d["w"].to_numpy(), d["k"].to_numpy(), np.zeros(len(d)), src, np.append(first, len(d)).astype(np.int64))
        length = np.where(self.kind == gn.LINK, np.inf, (p["len"] * p["hill"]).to_numpy())     # hills count here too: a climb nobody can avoid is not a detour
        dist = self._run(length, np.zeros(len(self.cprice)), t, dmax=np.full(len(d), 16000.0), turn=False)[0]
        keep = np.isfinite(dist) & (dist > 400)
        src, first = np.unique(t.a[keep], return_index=True)
        return Trips(t.a[keep], t.b[keep], t.w[keep], t.kind[keep], dist[keep], src, np.append(first, keep.sum()).astype(np.int64))

    # --- scoring an actual set of things built -----------------------------------------------------------------
    def score(self, pieces=None, crosses=None, *, easy=1.3, detail=False):
        pc = self.now.copy()
        if pieces is not None:
            pc[pieces] = self.then[pieces]
        cc = self.cnow.copy()
        if crosses is not None:
            cc[crosses] = 0.0
        c, fp, fc = self._run(pc, cc, flow=detail)
        t = self.t
        gain = np.where(np.isfinite(c), WORTH * t.direct - c, 0.0)
        out = {"surplus_km": float((t.w * gain).sum() / 1000)}
        for k, nm in ((0, "commute"), (1, "everyday")):
            m = t.kind == k
            for lim in (easy, WORTH):
                out[f"{nm}_{lim}"] = 100 * float(t.w[m & (c <= lim * t.direct)].sum() / t.w[m].sum())
        return (out, c, fp, fc) if detail else out

    # --- choosing ------------------------------------------------------------------------------------------------
    def design(self, lam: float, *, allow=None, iters=14, start=None, log=None):
        """``lam``: rider-metres (per 200,000 modelled trips) that one dollar must save. ``allow``: pieces that may be built."""
        n = self.n
        can = (np.isfinite(self.then) & (self.price > 0)) if allow is None else allow & np.isfinite(self.then) & (self.price > 0)
        cannot_cross = ~np.isfinite(self.cprice)
        fp, fc = start if start is not None else (None, None)
        best = None
        for it in range(iters):
            eps = 1.0
            sp = lam * self.price / np.maximum(fp, eps) if fp is not None else np.zeros(len(self.price))
            sc = lam * self.cprice / np.maximum(fc, eps) if fc is not None else np.zeros(len(self.cprice))
            sc[cannot_cross] = np.inf
            build_x = sc < self.cnow
            sc = np.minimum(sc, self.cnow)
            built_cost = np.where(can, self.then + sp, np.inf)
            pc = np.minimum(self.now, built_cost)
            c, f, g = self._run(pc, sc, flow=True)
            use = (f > 0) & can & (built_cost < self.now)
            f = np.where(use, f, np.where(can, f * 0.5, 0))
            if fp is None:
                fp, fc = f, g
            else:                                  # damp, so two parallel streets do not swap back and forth
                fp, fc = 0.5 * fp + 0.5 * f, 0.5 * fc + 0.5 * g
            P, C = np.flatnonzero(use), np.flatnonzero((g > 0) & build_x)
            cost = self.price[P].sum() + self.cprice[C].sum()
            if log and (it % log == log - 1 or it == iters - 1):
                print(f"   iter {it + 1:2d}  ${cost / 1e6:7.1f}M  pieces {len(P):6d}  crossings {len(C):5d}", flush=True)
            best = (P, C, cost, f, g, (fp, fc))
        return best
