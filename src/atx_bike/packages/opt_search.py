"""Search for the best set of streets to build, and the best single order to build them in.

The idea. A trip opens only when every missing link on one of its routes is built, so a link has no fixed value.
We keep, for each still-blocked trip, a pool of ways to open it. A way is the set of units its route needs. With the
pool in hand, judging a change to a package is counting, not routing, so a search can try thousands of changes a
second. The pool is never trusted blindly: after every round we re-route all trips on the real network with the
current packages, add any route the pool had missed, and only true routing (the shared referee) scores results.

  1. ``shrink``      cut the street graph to what a blocked trip can use, without changing any distance
  2. ``RoutePool``   ways to open each trip, grown by routing under many different prices for unbuilt street
  3. ``greedy_units`` / ``greedy_bundles`` / ``reverse_delete``   three constructive orders
  4. ``Search``      ruin-and-recreate annealing on one budget, or on several nested budgets at once
  5. ``run``         everything, with checkpoints in ``data/outputs/packages/opt_search/``

Only fold 0 of the 2024 commutes and everyday trips is used to search or to choose between results.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "2")

import numpy as np
import pandas as pd
from numba import njit

import atx_bike.packages.problem as pp
from atx_bike.config import load_config
from atx_bike.packages.problem import DETOUR_MAX, Problem, load_problem
from atx_bike.packages.referee import baseline_orders, eligible, objective, score, take
from atx_bike.packages.routing import _pop, _push

pp.N_THREADS = 2
BUDGETS = (10, 25, 50, 75, 100, 150, 200)
FLOOR_SHARE = 0.05
OUT = load_config().outputs_dir / "packages" / "opt_search"


# ---------------------------------------------------------------- 1. a smaller graph with the same distances


@dataclass
class Small:
    """Blocked fold-0 trips on a contracted graph. ``unit`` on an arc is a local unit index, -1 = open at start."""

    can: np.ndarray        # local unit index -> unit index in the shared problem
    miles: np.ndarray      # miles per local unit
    indptr: np.ndarray
    nbr: np.ndarray
    alen: np.ndarray       # metres
    aunit: np.ndarray
    amiles: np.ndarray     # metres of that arc that are unbuilt street
    s: np.ndarray          # trips, sorted by start
    t: np.ndarray
    w: np.ndarray          # J points
    lim: np.ndarray
    base: float            # J already open at the start


def shrink(prob: Problem, can: np.ndarray, *, fold: int | None = 0, start: str = "pipeline", sets=("commute", "everyday")) -> Small:
    """Keep only trips that are closed at the start and open with every unit in ``can`` built, then contract."""
    loc = np.full(len(prob.units), -1)
    loc[can] = np.arange(len(can))
    op0, op1 = prob.open_edges(None, start=start), prob.open_edges(can, start=start)
    S, T, W, L, base = [], [], [], [], 0.0
    for nm in sets:
        t = prob.trips[nm]
        f = np.ones(len(t.src), bool) if fold is None else t.fold == fold
        pts = 100.0 / len(sets) / t.w[f].sum()
        u0, u1 = prob.unlocked(nm, op0), prob.unlocked(nm, op1)
        base += float(t.w[f & u0].sum()) * pts
        k = f & ~u0 & u1
        S.append(np.minimum(t.src[k], t.dst[k])); T.append(np.maximum(t.src[k], t.dst[k]))
        W.append(t.w[k] * pts); L.append(t.direct[k] * DETOUR_MAX)
    d = pd.DataFrame({"s": np.concatenate(S), "t": np.concatenate(T), "w": np.concatenate(W), "l": np.concatenate(L)})
    d = d.groupby(["s", "t"], as_index=False).agg(w=("w", "sum"), l=("l", "min"))

    n = len(prob.indptr) - 1
    tail = np.repeat(np.arange(n), np.diff(prob.indptr))
    keep = op1[prob.arc_edge] & (tail < prob.nbr)
    a, b, e = tail[keep], prob.nbr[keep], prob.arc_edge[keep]
    lab = np.where(op0[e], -1, loc[prob.edge_unit[e]])
    ln = prob.edge_len[e]
    adj: list[dict] = [dict() for _ in range(n)]

    def add(x, y, u, length, hs):
        if x == y:
            return False
        free = adj[x].get((y, -1))
        if free is not None and free[0] <= length:
            return False
        old = adj[x].get((y, u))
        if old is not None and old[0] <= length:
            return False
        adj[x][(y, u)] = adj[y][(x, u)] = (length, hs)
        if u == -1:
            for (q, v) in [k for k in adj[x] if k[0] == y and k[1] != -1]:
                if adj[x][(q, v)][0] >= length:
                    del adj[x][(q, v)], adj[y][(x, v)]
        return True

    for x, y, u, length in zip(a.tolist(), b.tolist(), lab.tolist(), ln.tolist()):
        add(x, y, u, length, length if u >= 0 else 0.0)
    fixed = np.zeros(n, bool)
    fixed[d["s"]] = fixed[d["t"]] = True
    todo = [i for i in range(n) if not fixed[i]]
    while todo:
        x = todo.pop()
        k = list(adj[x].items())
        if len(k) == 1:
            (y, u), _ = k[0]
            del adj[y][(x, u)]
            adj[x].clear()
            if not fixed[y]:
                todo.append(y)
        elif len(k) == 2:
            ((y, u), (l1, h1)), ((z, v), (l2, h2)) = k
            if u != v and u != -1 and v != -1:
                continue
            del adj[y][(x, u)], adj[z][(x, v)]
            adj[x].clear()
            add(y, z, max(u, v), l1 + l2, h1 + h2)
            for q in (y, z):
                if not fixed[q]:
                    todo.append(q)
    alive = np.flatnonzero([len(x) > 0 for x in adj] | fixed)
    new = np.full(n, -1)
    new[alive] = np.arange(len(alive))
    ptr, nb, al, au, am = [0], [], [], [], []
    for x in alive.tolist():
        for (y, u), (length, hs) in adj[x].items():
            nb.append(new[y]); al.append(length); au.append(u); am.append(hs)
        ptr.append(len(nb))
    d["s"], d["t"] = new[d["s"]], new[d["t"]]
    d = d.sort_values(["s", "t"])
    return Small(can=can, miles=prob.units["miles"].to_numpy()[can], indptr=np.array(ptr, np.int64), nbr=np.array(nb, np.int64),
                 alen=np.array(al), aunit=np.array(au, np.int64), amiles=np.array(am), s=d["s"].to_numpy(np.int64),
                 t=d["t"].to_numpy(np.int64), w=d["w"].to_numpy(float), lim=d["l"].to_numpy(float), base=base)


@njit(cache=True, nogil=True)
def _routes(indptr, nbr, alen, aunit, acost, s, t, lim, lo, hi, n_units):
    """For trips lo:hi, the cheapest route under ``acost``; returned as unit sets when shorter than ``lim``."""
    n = len(indptr) - 1
    dist, length, pred = np.full(n, np.inf), np.zeros(n), np.full(n, -1)
    touched, want = np.empty(n, np.int64), np.zeros(n, np.int64)
    cap = 8 * n
    hd, hn = np.empty(cap), np.empty(cap, np.int64)
    stamp = np.full(n_units, -1)
    trip, ptr, buf, nr, nb = np.empty(hi - lo, np.int64), np.zeros(hi - lo + 1, np.int64), np.empty(1 << 16, np.int64), 0, 0
    k = lo
    while k < hi:
        e = k
        mx = 0.0
        while e < hi and s[e] == s[k]:
            mx = max(mx, lim[e]); want[t[e]] = 1; e += 1
        left = e - k
        root = s[k]
        dist[root] = 0.0; length[root] = 0.0; pred[root] = -1; touched[0] = root; nt = 1
        size = _push(hd, hn, 0, 0.0, root)
        while size > 0 and left > 0:
            d, u, size = _pop(hd, hn, size)
            if d > dist[u]:
                continue
            if want[u]:
                want[u] = 0; left -= 1
            for q in range(indptr[u], indptr[u + 1]):
                nd = d + acost[q]
                v = nbr[q]
                if nd < dist[v] and length[u] + alen[q] < mx:
                    if dist[v] == np.inf:
                        touched[nt] = v; nt += 1
                    dist[v] = nd; length[v] = length[u] + alen[q]; pred[v] = q
                    if size < cap:
                        size = _push(hd, hn, size, nd, v)
        for j in range(k, e):
            want[t[j]] = 0
            v = t[j]
            if dist[v] == np.inf or length[v] >= lim[j]:
                continue
            while pred[v] >= 0:
                q = pred[v]
                u = aunit[q]
                if u >= 0 and stamp[u] != j:
                    stamp[u] = j
                    if nb == len(buf):
                        b2 = np.empty(2 * nb, np.int64); b2[:nb] = buf; buf = b2
                    buf[nb] = u; nb += 1
                lo_, hi_ = 0, n - 1   # tail node of arc q
                while lo_ < hi_:
                    m = (lo_ + hi_ + 1) >> 1
                    if indptr[m] <= q:
                        lo_ = m
                    else:
                        hi_ = m - 1
                v = lo_
            trip[nr] = j; nr += 1; ptr[nr] = nb
            buf[ptr[nr - 1]:nb].sort()
        for j in range(nt):
            dist[touched[j]] = np.inf
        k = e
    return trip[:nr].copy(), ptr[:nr + 1].copy(), buf[:nb].copy()


# ---------------------------------------------------------------- 2. ways to open each trip


@njit(cache=True)
def _minimal(trip, ptr, units, n_trips, miles, cap):
    """Keep routes that are not supersets of another way for the same trip; at most ``cap`` per trip, fewest miles first.
    Routes arrive sorted by trip, then by set size."""
    keep = np.zeros(len(trip), np.bool_)
    i = 0
    while i < len(trip):
        j = i
        while j < len(trip) and trip[j] == trip[i]:
            j += 1
        c = 0
        for r in range(i, j):
            ok = True
            for q in range(i, r):
                if not keep[q]:
                    continue
                x, y = ptr[q], ptr[r]
                while x < ptr[q + 1] and y < ptr[r + 1]:
                    if units[x] == units[y]:
                        x += 1; y += 1
                    elif units[x] > units[y]:
                        y += 1
                    else:
                        break
                if x == ptr[q + 1]:
                    ok = False
                    break
            if ok and c < cap:
                keep[r] = True; c += 1
        i = j
    return keep


class RoutePool:
    """All known ways to open each blocked trip, as sets of units (local indices)."""

    def __init__(self, g: Small, *, seed: int = 0, cap: int = 60):
        self.g, self.cap, self.rng = g, cap, np.random.default_rng(seed)
        self.trip, self.ptr, self.units = np.empty(0, np.int64), np.zeros(1, np.int64), np.empty(0, np.int64)

    def route(self, built: np.ndarray, price: np.ndarray | float):
        """Cheapest route per trip when unbuilt street costs ``price`` extra metres per metre (inf = may not be used)."""
        g = self.g
        has = g.aunit >= 0
        p = np.zeros(len(g.aunit))
        pu = np.broadcast_to(np.asarray(price, float), len(g.can)).copy()
        pu[built] = 0.0
        p[has] = pu[g.aunit[has]]
        cost = np.where(np.isinf(p) & has, np.inf, g.alen + np.where(np.isinf(p), 0, p) * g.amiles)
        cut = len(g.s) // 2
        while 0 < cut < len(g.s) and g.s[cut] == g.s[cut - 1]:
            cut += 1
        with ThreadPoolExecutor(2) as ex:
            a, b = ex.map(lambda r: _routes(g.indptr, g.nbr, g.alen, g.aunit, cost, g.s, g.t, g.lim, r[0], r[1], len(g.can)),
                          [(0, cut), (cut, len(g.s))])
        return np.concatenate([a[0], b[0]]), np.concatenate([a[1], b[1][1:] + a[1][-1]]), np.concatenate([a[2], b[2]])

    def add(self, found: list) -> int:
        """Merge new routes in; returns how many routes the pool gained."""
        before = len(self.trip)
        trip = np.concatenate([self.trip] + [f[0] for f in found])
        size = np.concatenate([np.diff(self.ptr)] + [np.diff(f[1]) for f in found])
        units = np.concatenate([self.units] + [f[2] for f in found])
        st = np.concatenate([[0], np.cumsum(size)])
        cm = np.concatenate([[0], np.cumsum(self.g.miles[units])])
        mi = cm[st[1:]] - cm[st[:-1]]
        o = np.lexsort((mi, trip))
        trip, size = trip[o], size[o]
        ptr = np.concatenate([[0], np.cumsum(size)])
        units = units[np.repeat(st[o] - ptr[:-1], size) + np.arange(len(units))]
        k = _minimal(trip, ptr, units, len(self.g.s), self.g.miles, self.cap)
        self.trip, self.units = trip[k], units[np.repeat(k, size)]
        self.ptr = np.concatenate([[0], np.cumsum(size[k])])
        return len(self.trip) - before

    def seed_routes(self, rounds: int = 24):
        none = np.zeros(len(self.g.can), bool)
        found = [self.route(none, x) for x in (0.0, 0.1, 0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0)]
        for _ in range(rounds):
            lam = np.exp(self.rng.uniform(np.log(0.2), np.log(12.0)))
            found.append(self.route(none, lam * np.exp(self.rng.normal(0, 0.8, len(self.g.can)))))
        return self.add(found)

    def refresh(self, packages: list[np.ndarray]) -> int:
        """Add the routes that matter near the given packages: open ones, and the cheapest ways to finish the rest."""
        found = []
        for b in packages:
            found.append(self.route(b, np.inf))
            for lam in (1.0, 4.0, 16.0):
                found.append(self.route(b, lam * np.exp(self.rng.normal(0, 0.3, len(self.g.can)))))
        return self.add(found)

    def true_gain(self, built: np.ndarray) -> float:
        """J points opened by real routing on the contracted graph (no pool involved)."""
        return float(self.g.w[self.route(built, np.inf)[0]].sum())


# ---------------------------------------------------------------- 3. counting engine: what a change is worth, without routing


@njit(cache=True, nogil=True)
def _contrib(l, t, sign, tp, rp, ru, miss, live, loss, gain, w, cnt, inS):
    """Add/remove trip ``t``'s share of the per-unit tallies. Open trip: units on every open way (losing one closes it).
    Closed trip: units that would open it alone."""
    if live[l, t] > 0:
        nl = live[l, t]
        first = -1
        for r in range(tp[t], tp[t + 1]):
            if miss[l, r] == 0:
                if first < 0:
                    first = r
                for q in range(rp[r], rp[r + 1]):
                    cnt[ru[q]] += 1
        for q in range(rp[first], rp[first + 1]):
            if cnt[ru[q]] == nl:
                loss[l, ru[q]] += sign * w[t]
        for r in range(tp[t], tp[t + 1]):
            if miss[l, r] == 0:
                for q in range(rp[r], rp[r + 1]):
                    cnt[ru[q]] = 0
    else:
        for r in range(tp[t], tp[t + 1]):
            if miss[l, r] == 1:
                for q in range(rp[r], rp[r + 1]):
                    u = ru[q]
                    if not inS[l, u] and cnt[u] == 0:
                        cnt[u] = 1
                        gain[l, u] += sign * w[t]
        for r in range(tp[t], tp[t + 1]):
            if miss[l, r] == 1:
                for q in range(rp[r], rp[r + 1]):
                    cnt[ru[q]] = 0


@njit(cache=True, nogil=True)
def _flip(l, u, tp, rp, ru, rt, up, ur, w, inS, miss, live, loss, gain, F, cnt, seen, hit):
    """Add unit ``u`` to level ``l`` if absent, else remove it; keep every tally exact."""
    d = 1 if inS[l, u] else -1
    n = 0
    for k in range(up[u], up[u + 1]):
        r = ur[k]
        m = miss[l, r]
        if min(m, m + d) <= 1 and not seen[rt[r]]:
            seen[rt[r]] = True
            hit[n] = rt[r]; n += 1
    for k in range(n):
        _contrib(l, hit[k], -1.0, tp, rp, ru, miss, live, loss, gain, w, cnt, inS)
        if live[l, hit[k]] > 0:
            F[l] -= w[hit[k]]
    for k in range(up[u], up[u + 1]):
        r = ur[k]
        if miss[l, r] == 0:
            live[l, rt[r]] -= 1
        miss[l, r] += d
        if miss[l, r] == 0:
            live[l, rt[r]] += 1
    inS[l, u] = not inS[l, u]
    for k in range(n):
        _contrib(l, hit[k], 1.0, tp, rp, ru, miss, live, loss, gain, w, cnt, inS)
        if live[l, hit[k]] > 0:
            F[l] += w[hit[k]]
        seen[hit[k]] = False


@njit(cache=True, nogil=True)
def _greedy(mi, budget, tp, rp, ru, rt, up, ur, w, inS, miss, live, loss, gain, F, cnt, seen, hit):
    """Best single unit per mile, again and again. Stops when no single unit opens anything."""
    out, used = [0][:0], 0.0
    while True:
        best, bu = 0.0, -1
        for u in range(len(mi)):
            if not inS[0, u] and gain[0, u] > 1e-12 and used + mi[u] <= budget and gain[0, u] / mi[u] > best:
                best, bu = gain[0, u] / mi[u], u
        if bu < 0:
            return np.array(out)
        _flip(0, bu, tp, rp, ru, rt, up, ur, w, inS, miss, live, loss, gain, F, cnt, seen, hit)
        out.append(bu); used += mi[bu]


@njit(cache=True, nogil=True)
def _delete(mi, stop, tp, rp, ru, rt, up, ur, w, inS, miss, live, loss, gain, F, cnt, seen, hit):
    """From the current set, remove the unit whose loss costs least per mile, until ``stop`` units are left protected."""
    out = [0][:0]
    while True:
        best, bu = np.inf, -1
        for u in range(len(mi)):
            if inS[0, u] and not stop[u]:
                # ties (nothing lost) go to the unit on the fewest open ways, so spare parts leave before spare routes
                c = 0
                if loss[0, u] < 1e-12:
                    for k in range(up[u], up[u + 1]):
                        c += miss[0, ur[k]] == 0
                x = (max(loss[0, u], 0.0) + 1e-7 * c) / mi[u]
                if x < best:
                    best, bu = x, u
        if bu < 0:
            return np.array(out)
        _flip(0, bu, tp, rp, ru, rt, up, ur, w, inS, miss, live, loss, gain, F, cnt, seen, hit)
        out.append(bu)


@njit(cache=True, nogil=True)
def _bundle_gain(rs, tp, rp, ru, rt, up, ur, mi, room, w, inS, miss, live, loss, gain, F, cnt, seen, hit):
    """Trips opened by finishing each route in ``rs`` (its missing units built together), and the miles it takes."""
    g, c = np.zeros(len(rs)), np.zeros(len(rs))
    add = np.empty(4096, np.int64)
    for i in range(len(rs)):
        n = 0
        for q in range(rp[rs[i]], rp[rs[i] + 1]):
            if not inS[0, ru[q]]:
                add[n] = ru[q]; n += 1; c[i] += mi[ru[q]]
        if n == 0 or c[i] > room:
            continue
        f0 = F[0]
        for k in range(n):
            _flip(0, add[k], tp, rp, ru, rt, up, ur, w, inS, miss, live, loss, gain, F, cnt, seen, hit)
        g[i] = F[0] - f0
        for k in range(n):
            _flip(0, add[k], tp, rp, ru, rt, up, ur, w, inS, miss, live, loss, gain, F, cnt, seen, hit)
    return g, c


@njit(cache=True, nogil=True)
def _anneal(seed, iters, t0, t1, B, cw, mi, dist, floor, rho, tp, rp, ru, rt, up, ur, w, wcum, inS, miss, live, loss, gain, F,
            cnt, seen, hit):
    """Ruin-and-recreate on L nested budgets at once (L = 1 is an ordinary single package).

    Each step adds one whole way to open a random blocked trip (or a good single unit, or tears out a used way), then
    walks the levels from small to large: over budget -> push out the unit that costs least per mile; room left ->
    pull in the best single unit. Keep the result if it is better, or sometimes if slightly worse.
    """
    np.random.seed(seed)
    L, U = inS.shape
    nd = floor.shape[1]
    used = np.zeros(L)
    dm = np.zeros((L, nd))
    for l in range(L):
        for u in range(U):
            if inS[l, u]:
                used[l] += mi[u]; dm[l, dist[u]] += mi[u]
    log_l, log_u = np.empty(200000, np.int64), np.empty(200000, np.int64)
    n = 0

    def pen():
        p = 0.0
        for l in range(L):
            for d in range(nd):
                p += max(0.0, floor[l, d] - dm[l, d])
        return rho * p

    cur = -pen()
    for l in range(L):
        cur += cw[l] * F[l]
    best, bestS = -np.inf, inS.copy()
    for it in range(iters):
        T = t0 * (t1 / t0) ** (it / max(iters - 1, 1))
        n = 0
        lev = np.random.randint(L)
        mv = np.random.random()
        short = -1
        if rho > 0 and np.random.random() < 0.3:
            k = np.random.randint(nd)
            for d in range(nd):
                if floor[lev, (d + k) % nd] > dm[lev, (d + k) % nd] + 1e-9:
                    short = (d + k) % nd
        if short >= 0 or mv < 0.2:                      # one good unit
            bu, bx = -1, -1.0
            for u in range(U):
                if not inS[lev, u] and (short < 0 or dist[u] == short) and mi[u] < B[lev]:
                    x = (max(gain[lev, u], 0.0) + (1e-4 if short >= 0 else 0.0)) / mi[u] * np.exp(np.random.normal(0.0, 0.7))
                    if x > bx:
                        bu, bx = u, x
            if bu >= 0 and bx > 0:
                for l in range(lev, L):
                    if not inS[l, bu]:
                        _flip(l, bu, tp, rp, ru, rt, up, ur, w, inS, miss, live, loss, gain, F, cnt, seen, hit)
                        used[l] += mi[bu]; dm[l, dist[bu]] += mi[bu]; log_l[n] = l; log_u[n] = bu; n += 1
        elif mv < 0.8:                                  # a whole way for one blocked trip
            t = -1
            for _ in range(200):
                q = min(np.searchsorted(wcum, np.random.random() * wcum[-1]), len(w) - 1)
                if live[lev, q] == 0:
                    t = q
                    break
            if t < 0:
                continue
            br, bx = -1, -1.0
            for r in range(tp[t], tp[t + 1]):
                c = 0.02
                for q in range(rp[r], rp[r + 1]):
                    if not inS[lev, ru[q]]:
                        c += mi[ru[q]]
                x = np.random.random() ** 0.5 / c
                if c < 0.6 * B[lev] and x > bx:
                    br, bx = r, x
            if br < 0:
                continue
            for q in range(rp[br], rp[br + 1]):
                u = ru[q]
                for l in range(lev, L):
                    if not inS[l, u]:
                        _flip(l, u, tp, rp, ru, rt, up, ur, w, inS, miss, live, loss, gain, F, cnt, seen, hit)
                        used[l] += mi[u]; dm[l, dist[u]] += mi[u]; log_l[n] = l; log_u[n] = u; n += 1
        else:                                           # tear out one used way
            t = -1
            for _ in range(200):
                q = min(np.searchsorted(wcum, np.random.random() * wcum[-1]), len(w) - 1)
                if live[lev, q] > 0:
                    t = q
                    break
            if t < 0:
                continue
            k = np.random.randint(live[lev, t])
            top = lev if np.random.random() < 0.5 else L - 1
            for r in range(tp[t], tp[t + 1]):
                if miss[lev, r] == 0:
                    if k == 0:
                        for q in range(rp[r], rp[r + 1]):
                            u = ru[q]
                            for l in range(0, top + 1):
                                if inS[l, u]:
                                    _flip(l, u, tp, rp, ru, rt, up, ur, w, inS, miss, live, loss, gain, F, cnt, seen, hit)
                                    used[l] -= mi[u]; dm[l, dist[u]] -= mi[u]; log_l[n] = l; log_u[n] = u; n += 1
                        break
                    k -= 1
        noise = 0.0 if np.random.random() < 0.5 else 0.6
        for l in range(L):
            while used[l] > B[l] + 1e-9:
                bu, bx = -1, np.inf
                for u in range(U):
                    if inS[l, u]:
                        x = 0.0
                        for k in range(l + 1):
                            if inS[k, u]:
                                x += cw[k] * max(loss[k, u], 0.0)
                                if rho > 0:
                                    sh = floor[k, dist[u]] - dm[k, dist[u]] + mi[u]
                                    if sh > 0:
                                        x += rho * min(sh, mi[u])
                        x /= mi[u]
                        if noise > 0:
                            x *= np.exp(np.random.normal(0.0, noise))
                        if x < bx:
                            bu, bx = u, x
                for k in range(l + 1):
                    if inS[k, bu]:
                        _flip(k, bu, tp, rp, ru, rt, up, ur, w, inS, miss, live, loss, gain, F, cnt, seen, hit)
                        used[k] -= mi[bu]; dm[k, dist[bu]] -= mi[bu]; log_l[n] = k; log_u[n] = bu; n += 1
            while True:
                room = B[l] - used[l]
                bu, bx = -1, 1e-12
                for u in range(U):
                    if not inS[l, u] and mi[u] <= room:
                        x = max(gain[l, u], 0.0)
                        if rho > 0:
                            x += rho * min(mi[u], max(0.0, floor[l, dist[u]] - dm[l, dist[u]]))
                        x /= mi[u]
                        if x > bx:
                            bu, bx = u, x
                if bu < 0:
                    break
                for k in range(l, L):
                    if not inS[k, bu]:
                        _flip(k, bu, tp, rp, ru, rt, up, ur, w, inS, miss, live, loss, gain, F, cnt, seen, hit)
                        used[k] += mi[bu]; dm[k, dist[bu]] += mi[bu]; log_l[n] = k; log_u[n] = bu; n += 1
        new = -pen()
        for l in range(L):
            new += cw[l] * F[l]
        if new >= cur or np.random.random() < np.exp((new - cur) / T):
            cur = new
            if cur > best + 1e-9:
                best = cur
                bestS[:] = inS
        else:
            for k in range(n - 1, -1, -1):
                l, u = log_l[k], log_u[k]
                s = -1.0 if inS[l, u] else 1.0
                _flip(l, u, tp, rp, ru, rt, up, ur, w, inS, miss, live, loss, gain, F, cnt, seen, hit)
                used[l] += s * mi[u]; dm[l, dist[u]] += s * mi[u]
    return best, bestS


class Engine:
    """Tallies for one or more nested packages over a route pool."""

    def __init__(self, pool: RoutePool, start: np.ndarray):
        g = pool.g
        self.g, self.pool = g, pool
        start = np.atleast_2d(np.asarray(start, bool)).copy()
        L, U, R, T = len(start), len(g.can), len(pool.trip), len(g.s)
        o = np.argsort(pool.units, kind="stable")
        rid = np.repeat(np.arange(R), np.diff(pool.ptr))
        up = np.concatenate([[0], np.cumsum(np.bincount(pool.units, minlength=U))])
        tp = np.concatenate([[0], np.cumsum(np.bincount(pool.trip, minlength=T))])
        self.inS = np.zeros((L, U), bool)
        miss = np.tile(np.diff(pool.ptr).astype(np.int32), (L, 1))
        self.F, self.loss, self.gain = np.zeros(L), np.zeros((L, U)), np.zeros((L, U))
        self.a = (tp, pool.ptr, pool.units, pool.trip, up, rid[o], g.w, self.inS, miss, np.zeros((L, T), np.int32), self.loss,
                  self.gain, self.F, np.zeros(U, np.int64), np.zeros(T, bool), np.empty(T, np.int64))
        self.miss = miss
        _init(L, T, *self.a)
        for l in range(L):
            for u in np.flatnonzero(start[l]):
                _flip(l, u, *self.a)

    def flip(self, u: int, l: int = 0):
        _flip(l, int(u), *self.a)

    def anneal(self, budgets, iters, *, seed=0, t0=0.05, t1=0.001, weights=None, district=None, floor=None, rho=0.0):
        L, U = self.inS.shape
        B = np.asarray(budgets, float)
        cw = np.ones(L) if weights is None else np.asarray(weights, float)
        dist = np.zeros(U, np.int64) if district is None else district
        fl = np.zeros((L, 1)) if floor is None else floor
        a = self.a
        return _anneal(seed, iters, t0, t1, B, cw, self.g.miles, dist, fl, rho, *a[:7], np.cumsum(self.g.w), *a[7:])


@njit(cache=True)
def _init(L, T, tp, rp, ru, rt, up, ur, w, inS, miss, live, loss, gain, F, cnt, seen, hit):
    for l in range(L):
        for t in range(T):
            _contrib(l, t, 1.0, tp, rp, ru, miss, live, loss, gain, w, cnt, inS)


def greedy_units(pool: RoutePool, budget: float = 1e9) -> np.ndarray:
    e = Engine(pool, np.zeros(len(pool.g.can), bool))
    return _greedy(pool.g.miles, budget, *e.a)


def reverse_delete(pool: RoutePool, start: np.ndarray | None = None, keep: np.ndarray | None = None) -> np.ndarray:
    """Build order (first to last) made by deleting from ``start`` (default: everything), never touching ``keep``."""
    U = len(pool.g.can)
    e = Engine(pool, np.ones(U, bool) if start is None else start)
    return _delete(pool.g.miles, np.zeros(U, bool) if keep is None else keep, *e.a)[::-1]


def greedy_bundles(pool: RoutePool, budget: float, *, top: int = 1500, rnd: int = 300, seed: int = 0) -> np.ndarray:
    """Each step builds the whole missing part of one route: the one that opens most trips per mile."""
    g, rng = pool.g, np.random.default_rng(seed)
    e = Engine(pool, np.zeros(len(g.can), bool))
    out, used = [], 0.0
    key = rng.integers(1, 2**62, len(g.can), dtype=np.int64)
    rid = np.repeat(np.arange(len(pool.trip)), np.diff(pool.ptr))
    while used < budget - 0.02:
        absent = ~e.inS[0][pool.units]
        h = np.zeros(len(pool.trip), np.int64)
        np.add.at(h, rid[absent], key[pool.units[absent]])
        c = np.bincount(rid[absent], g.miles[pool.units[absent]], minlength=len(pool.trip))
        closed = e.a[9][0][pool.trip] == 0
        ok = np.flatnonzero(closed & (c <= budget - used) & (c > 0))
        if not len(ok):
            break
        # same missing set wanted by many trips -> screen on that sum, then judge the best ones exactly
        _, first, inv = np.unique(h[ok], return_index=True, return_inverse=True)
        s = np.bincount(inv, g.w[pool.trip[ok]]) / c[ok[first]]
        pick = np.argsort(-s)[:top]
        if len(s) > top:
            pick = np.concatenate([pick, rng.choice(len(s), min(rnd, len(s)), replace=False)])
        rs = ok[first[pick]]
        gg, cc = _bundle_gain(rs, *e.a[:6], g.miles, budget - used, *e.a[6:])
        i = int(np.argmax(gg / np.maximum(cc, 1e-9)))
        if gg[i] <= 1e-12:
            break
        q = pool.units[pool.ptr[rs[i]]:pool.ptr[rs[i] + 1]]
        q = q[~e.inS[0][q]]
        for u in q[np.argsort(-e.gain[0][q] / g.miles[q])]:
            e.flip(u); out.append(int(u)); used += g.miles[u]
    return np.array(out)


# ---------------------------------------------------------------- 4. how good could any package be?


def upper_bound(pool: RoutePool, budgets, *, time_limit: float = 900.0) -> dict[float, float]:
    """Ceiling on J (fold 0) for any package of that size: let units be built in fractions (a linear program).

    It is a ceiling over the routes in the pool. The pool is not proven complete, so treat it as very nearly a bound.
    """
    import scipy.sparse as sp
    from scipy.optimize import linprog

    g, U, T = pool.g, len(pool.g.can), len(pool.g.s)
    tp = np.concatenate([[0], np.cumsum(np.bincount(pool.trip, minlength=T))])
    fam: dict = {}
    for t in range(T):  # trips that can be opened in exactly the same ways count as one
        k = tuple(sorted(tuple(pool.units[pool.ptr[r]:pool.ptr[r + 1]].tolist()) for r in range(tp[t], tp[t + 1])))
        fam[k] = fam.get(k, 0.0) + g.w[t]
    obj, rows, cols, vals, rhs, nr, nz = [], [], [], [], [], 0, U
    for k, v in fam.items():
        by: dict = {}
        for i, r in enumerate(k):
            for u in r:
                by.setdefault(u, []).append(nz + i)
        for u, zs in by.items():
            rows += [nr] * (len(zs) + 1); cols += zs + [u]; vals += [1.0] * len(zs) + [-1.0]; rhs.append(0.0); nr += 1
        if len(k) > 1:
            rows += [nr] * len(k); cols += list(range(nz, nz + len(k))); vals += [1.0] * len(k); rhs.append(1.0); nr += 1
        obj += [-v] * len(k); nz += len(k)
    rows += [nr] * U; cols += list(range(U)); vals += g.miles.tolist(); rhs.append(0.0)
    A = sp.csr_matrix((vals, (rows, cols)), shape=(nr + 1, nz))
    c = np.concatenate([np.zeros(U), obj])
    out = {}
    for b in budgets:
        rhs[-1] = float(b)
        r = linprog(c, A_ub=A, b_ub=rhs, bounds=(0, 1), method="highs-ipm", options={"time_limit": time_limit})
        out[b] = g.base - r.fun if r.status == 0 else np.nan
        print(f"   ceiling at {b} mi: {out[b]:.2f}  ({r.message[:60]})", flush=True)
    return out


# ---------------------------------------------------------------- 5. the full run


def _saved(name: str, fn, force: bool = False):
    """Compute once, keep the pickle, so a stopped run picks up where it left off."""
    import pickle

    f = OUT / "work" / f"{name}.pkl"
    if f.exists() and not force:
        return pickle.loads(f.read_bytes())
    t0 = time.time()
    x = fn()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(pickle.dumps(x, protocol=5))
    print(f"[{time.strftime('%H:%M:%S')}] {name}: {time.time() - t0:.0f} s", flush=True)
    return x


def prefix(g: Small, order: np.ndarray, budget: float) -> np.ndarray:
    """Mask of the strict prefix of ``order`` (local indices) that fits: stop at the first unit that does not."""
    m = np.zeros(len(g.can), bool)
    m[order[np.cumsum(g.miles[order]) <= budget + 1e-9]] = True
    return m


def _constructive(pool: RoutePool) -> dict[str, np.ndarray]:
    """The three starting orders, each built on a pool that has already been refreshed around all of them."""
    g = pool.g
    for last in (False, True):
        o = {"greedy, one unit at a time": greedy_units(pool), "greedy, whole routes": greedy_bundles(pool, max(BUDGETS), top=300, rnd=100),
             "reverse deletion": reverse_delete(pool)}
        if not last:
            print("   new routes:", pool.refresh([prefix(g, x, b) for x in o.values() for b in (10, 25, 50, 100, 200)]), flush=True)
    return o


def _improve(pool: RoutePool, starts: list, rounds=((20000, 0.05), (20000, 0.02)), **kw) -> list:
    """Anneal each (budgets, masks) start, two at a time, refreshing the pool with the results between rounds."""
    cur = [np.atleast_2d(m) for _, m in starts]
    for rd, (iters, t0) in enumerate(rounds):
        def one(i):
            e = Engine(pool, cur[i])
            b, s = e.anneal(starts[i][0], iters, seed=100 * rd + i, t0=t0, **kw)
            return s if np.isfinite(b) else cur[i]
        with ThreadPoolExecutor(2) as ex:
            cur = list(ex.map(one, range(len(starts))))
        n = pool.refresh([m for c in cur for m in c])
        print(f"   round {rd}: {n} new routes, pool {len(pool.trip)}", flush=True)
    return cur


def _nested_order(pool: RoutePool, levels: np.ndarray) -> np.ndarray:
    """Turn nested packages into one order: inside each layer, and beyond the last one, by reverse deletion."""
    out, done = [], np.zeros(len(pool.g.can), bool)
    for m in [*levels, np.ones(len(pool.g.can), bool)]:
        out.append(reverse_delete(pool, start=m, keep=done))
        done = m
    return np.concatenate(out)


def search(prob: Problem, *, force: bool = False) -> dict:
    """All searching, on fold 0 only. Returns packages and orders in the shared unit numbering."""
    can = eligible(prob, "plan")
    g = _saved("graph", lambda: shrink(prob, can), force)

    def seed():
        p = RoutePool(g); p.seed_routes(24); return p
    pool = _saved("pool0", seed, force)

    def cons():
        o = _constructive(pool); return o, pool
    orders, pool = _saved("constructive", cons, force)

    def local():
        keys = [(b, k) for b in BUDGETS for k in orders]
        res = _improve(pool, [([b], prefix(g, orders[k], b)) for b, k in keys])
        return {k: r[0] for k, r in zip(keys, res)}, pool
    singles, pool = _saved("single_budgets", local, force)

    def pick():
        val = {k: g.base + pool.true_gain(m) for k, m in singles.items()}
        best = [max((k for k in singles if k[0] == b), key=val.get) for b in BUDGETS]
        fin = _improve(pool, [([b], singles[k]) for b, k in zip(BUDGETS, best)], rounds=((60000, 0.03), (30000, 0.005)))
        out = {}
        for b, k, m in zip(BUDGETS, best, fin):
            v = g.base + pool.true_gain(m[0])
            out[b] = m[0] if v >= val[k] else singles[k]
            print(f"   {b} mi: " + ", ".join(f"{q[1]} {val[q]:.2f}" for q in singles if q[0] == b) + f" -> {max(v, val[k]):.2f}", flush=True)
        return out, val, pool
    best, single_val, pool = _saved("best_single", pick, force)

    B = np.array(BUDGETS, float)

    def nest(**kw):
        st = [(B, np.array([prefix(g, orders[k], b) for b in BUDGETS])) for k in ("reverse deletion", "greedy, whole routes")]
        fin = _improve(pool, st, rounds=((40000, 0.10), (40000, 0.05), (40000, 0.02), (40000, 0.005)), **kw)
        return fin

    def score_nest(m):
        return np.array([g.base + pool.true_gain(x) for x in m])

    def nested():
        fin = nest(); v = [score_nest(m) for m in fin]
        print("   nested mean J:", [round(x.mean(), 3) for x in v], flush=True)
        return fin[int(np.argmax([x.mean() for x in v]))], v, pool
    levels, nest_val, pool = _saved("nested", nested, force)

    dist = pd.to_numeric(prob.units["council_district"]).fillna(0).astype(int).to_numpy()[can]
    floor = np.zeros((len(B), 11)); floor[:, 1:] = FLOOR_SHARE * B[:, None]

    def floored():
        fin = nest(district=dist, floor=floor, rho=1.0)
        ok = []
        for m in fin:
            dm = np.array([np.bincount(dist[x], g.miles[x], 11) for x in m])
            sh = np.maximum(floor - dm, 0).sum()
            ok.append(score_nest(m).mean() - 10 * sh)
            print(f"   floored mean J {score_nest(m).mean():.3f}, miles short of the floor {sh:.3f}", flush=True)
        return fin[int(np.argmax(ok))], pool
    levels_floor, pool = _saved("nested_floor", floored, force)

    def finish():
        return _nested_order(pool, levels), _nested_order(pool, levels_floor)
    order, order_floor = _saved("orders", finish, force)
    ceiling = _saved("ceiling", lambda: upper_bound(pool, BUDGETS), force)
    return {"g": g, "pool": pool, "constructive": {k: can[v] for k, v in orders.items()},
            "local": {k: can[np.flatnonzero(m)] for k, m in singles.items()}, "plan": {b: can[np.flatnonzero(m)] for b, m in best.items()},
            "levels": [can[np.flatnonzero(m)] for m in levels], "levels_floor": [can[np.flatnonzero(m)] for m in levels_floor],
            "order": can[order], "order_floor": can[order_floor], "ceiling": ceiling, "nest_val": nest_val}


# ---------------------------------------------------------------- 6. reporting: true routing on trips never searched on


def _open_table(prob: Problem, packages: dict[str, np.ndarray]) -> dict:
    """Which trips each package opens, straight from the shared router: {name: {trip set: bool array}}.
    Kept on disk by the units themselves, so a changed package is always routed again and an unchanged one never is."""
    import pickle

    f = OUT / "work" / "routed.pkl"
    done = pickle.loads(f.read_bytes()) if f.exists() else {}
    out, key = {}, {k: np.sort(np.asarray(b, np.int64)).tobytes() for k, b in packages.items()}
    for i, (k, b) in enumerate(packages.items()):
        if key[k] not in done:
            op = prob.open_edges(np.asarray(b, np.int64))
            done[key[k]] = {nm: prob.unlocked(nm, op) for nm in prob.trips}
            if i % 5 == 0:
                f.write_bytes(pickle.dumps(done, protocol=5))
                print(f"   routed {i + 1} of {len(packages)}", flush=True)
        out[k] = done[key[k]]
    f.write_bytes(pickle.dumps({key[k]: v for k, v in out.items()}, protocol=5))
    return out


def _pct(prob: Problem, ok: dict, nm: str, fold: int | None = None, where=None) -> float:
    t = prob.trips[nm]
    m = np.ones(len(t.src), bool) if fold is None else t.fold == fold
    if where is not None:
        m &= where[nm]
    return 100.0 * float(t.w[m & ok[nm]].sum()) / float(t.w[m].sum())


def _row(prob: Problem, name: str, b, ok: dict, budget) -> dict:
    j = [0.5 * (_pct(prob, ok, "commute", f) + _pct(prob, ok, "everyday", f)) for f in (0, 1)]
    return {"package": name, "budget_mi": budget, "miles": float(prob.units["miles"].to_numpy()[b].sum()), "units": len(b), "J_fold0": j[0],
            "J_fold1": j[1], "commute_pct_fold1": _pct(prob, ok, "commute", 1), "everyday_pct_fold1": _pct(prob, ok, "everyday", 1),
            "commute_2022_pct": _pct(prob, ok, "commute_2022"), "commute_2019_pct": _pct(prob, ok, "commute_2019")}


def _bootstrap(prob: Problem, table: dict, pairs: list[tuple[str, str]], *, draws: int = 500, seed: int = 0) -> pd.DataFrame:
    """J on fold 1 for A minus B, resampling trip start places (all trips from a place move together)."""
    rng = np.random.default_rng(seed)
    tot = {p: np.zeros(draws) for p in pairs}
    for nm in ("commute", "everyday"):
        t = prob.trips[nm]
        m = t.fold == 1
        _, c = np.unique(_start_node(t, nm)[m], return_inverse=True)
        n = c.max() + 1
        den = np.bincount(c, t.w[m], n)
        draw = rng.multinomial(n, np.full(n, 1 / n), size=draws).astype(float)
        for a, b in pairs:
            d = np.bincount(c, t.w[m] * (table[a][nm][m].astype(float) - table[b][nm][m]), n)
            tot[(a, b)] += 50.0 * (draw @ d) / (draw @ den)
    return pd.DataFrame([{"a": a, "b": b, "diff": v.mean(), "lo": np.percentile(v, 2.5), "hi": np.percentile(v, 97.5)} for (a, b), v in tot.items()])


def _start_node(t, nm: str) -> np.ndarray:
    """Where the trip begins: home. Commutes are stored from the workplace, everyday trips from the home."""
    return t.dst if nm.startswith("commute") else t.src


def _districts(prob: Problem) -> dict[str, np.ndarray]:
    import geopandas as gpd

    cfg = load_config()
    cd = gpd.read_parquet(cfg.raw_dir / "coa" / "council_districts.parquet").to_crs(cfg.metric_crs)
    out = {}
    for nm in ("commute", "everyday", "commute_2022"):
        nodes, inv = np.unique(_start_node(prob.trips[nm], nm), return_inverse=True)
        p = gpd.GeoDataFrame(geometry=gpd.points_from_xy(*prob.node_xy[nodes].T), crs=cfg.metric_crs)
        j = gpd.sjoin(p, cd[["COUNCIL_DISTRICT", "geometry"]], how="left", predicate="within")
        d = pd.to_numeric(j[~j.index.duplicated()]["COUNCIL_DISTRICT"], errors="coerce").reindex(range(len(nodes))).fillna(0).astype(int).to_numpy()
        out[nm] = d[inv]
    return out


def streets_in_order(prob: Problem, order: np.ndarray, budget: float) -> pd.DataFrame:
    """The order as a building list: every unit with its running miles, street and cross streets."""
    u = prob.units.loc[order, ["street", "label", "kind", "miles", "council_district", "txdot_share", "facility_plan", "bike_first_prop_rank"]].copy()
    u.insert(0, "unit", order)
    u.insert(1, "end_mile", u["miles"].cumsum())
    return u[u["end_mile"] <= budget + 1e-9].reset_index(drop=True)


def run(*, force: bool = False) -> dict:
    prob = load_problem()
    r = search(prob, force=force)
    g, mi = r["g"], prob.units["miles"].to_numpy()
    strict = lambda o, b: np.asarray(o)[np.cumsum(mi[o]) <= b + 1e-9]
    (OUT / "packages.json").write_text(json.dumps({"plan": {str(b): [int(i) for i in v] for b, v in r["plan"].items()}, "order": [int(i) for i in r["order"]]}))
    (OUT / "order_district_floor.json").write_text(json.dumps([int(i) for i in r["order_floor"]]))

    base = baseline_orders(prob)
    pk = {"start": np.empty(0, int), "whole plan": eligible(prob, "plan")}
    for b in BUDGETS:
        pk[f"separate|{b}"] = r["plan"][b]
        pk[f"nested|{b}"] = strict(r["order"], b)
        pk[f"floor|{b}"] = strict(r["order_floor"], b)
        for k, o in r["constructive"].items():
            pk[f"{k}|{b}"] = strict(o, b)
        for k in ("site_ranking", "city_scenario3", "random"):
            pk[f"{k}|{b}"] = take(prob, base[k], b)
    for b in range(5, 201, 5):
        if b not in BUDGETS:
            pk[f"nested|{b}"] = strict(r["order"], b)
    table = _open_table(prob, pk)
    res = pd.DataFrame([_row(prob, k.split("|")[0], v, table[k], int(k.split("|")[1]) if "|" in k else np.nan) for k, v in pk.items()])
    res.to_csv(OUT / "scores.csv", index=False)

    pairs = [(f"{a}|{b}", f"{c}|{b}") for b in BUDGETS for a, c in (("separate", "nested"), ("nested", "site_ranking"), ("nested", "city_scenario3"), ("nested", "floor"),
                                                                   ("separate", "reverse deletion"), ("separate", "greedy, one unit at a time"))]
    boot = _bootstrap(prob, table, pairs)
    boot.to_csv(OUT / "bootstrap.csv", index=False)

    cd = _districts(prob)
    rows = []
    for d in range(1, 11):
        row = {"district": d}
        for o in ("nested", "floor"):
            for b in (0, 50, 100):
                ok = table["start"] if b == 0 else table[f"{o}|{b}"]
                w = {nm: cd[nm] == d for nm in cd}
                c, e = _pct(prob, ok, "commute", 1, w), _pct(prob, ok, "everyday", 1, w)
                row |= {f"{o}_J_{b}": (c + e) / 2, f"{o}_commute_{b}": c, f"{o}_everyday_{b}": e}
                if b:
                    k = pk[f"{o}|{b}"]
                    row[f"{o}_miles_{b}"] = float(mi[k][prob.units["council_district"].to_numpy()[k] == d].sum())
        row["commute_trips"] = float(prob.trips["commute"].w[cd["commute"] == d].sum())
        row["everyday_trips"] = float(prob.trips["everyday"].w[cd["everyday"] == d].sum())
        rows.append(row)
    dis = pd.DataFrame(rows)
    dis.to_csv(OUT / "districts.csv", index=False)

    solo = Engine(r["pool"], np.zeros(len(g.can), bool)).gain[0]
    loc = pd.Series(np.arange(len(g.can)), index=g.can)
    syn = pd.DataFrame([{"budget_mi": b, "together": r["pool"].true_gain(np.isin(g.can, pk[f"nested|{b}"])), "alone": float(solo[loc[pk[f"nested|{b}"]].to_numpy()].sum())} for b in BUDGETS])
    syn.to_csv(OUT / "synergy.csv", index=False)
    for nm, o in (("order", r["order"]), ("order_district_floor", r["order_floor"])):
        streets_in_order(prob, o, 200).to_csv(OUT / f"{nm}_streets.csv", index=False)
    pd.Series(r["ceiling"], name="J_fold0_ceiling").rename_axis("budget_mi").to_csv(OUT / "ceiling.csv")
    return {"scores": res, "bootstrap": boot, "districts": dis, "synergy": syn, "ceiling": r["ceiling"]}


if __name__ == "__main__":
    pd.set_option("display.width", 220, "display.max_columns", 40, "display.max_rows", 500)
    for k, v in run().items():
        print(f"\n== {k}\n{v.round(2).to_string() if hasattr(v, 'to_string') else v}")
