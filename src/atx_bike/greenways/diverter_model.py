"""Car routing before and after diverters, matched to counted traffic.

Drivers pick from many slightly different "quickest" routes, so traffic spreads over parallel
streets. The table of trips is adjusted until modelled volumes match the counts, then held fixed:
no trip is assumed to disappear or change to a bike, which is the cautious case for side streets.
"""
import numba as nb
import numpy as np
import pandas as pd

from atx_bike.greenways.diverter_net import FT, RANK, S5, segments, trip_ends, turns


@nb.njit(cache=True)
def _tree(ptr, to, cost, t, src, w0, n, dist, pred, order):
    """Shortest paths over directed blocks with turn delays, from the middle of a block."""
    dist[:] = 1e18
    pred[:] = -1
    done = np.zeros(n, nb.boolean)
    heap_d = np.empty(4 * n + 8)
    heap_i = np.empty(4 * n + 8, np.int32)
    size = 0
    for s in src:
        if s >= 0:
            dist[s] = w0 * t[s]
            i = size
            size += 1
            heap_d[i], heap_i[i] = dist[s], s
            while i > 0:
                p = (i - 1) // 2
                if heap_d[p] <= heap_d[i]:
                    break
                heap_d[p], heap_d[i] = heap_d[i], heap_d[p]
                heap_i[p], heap_i[i] = heap_i[i], heap_i[p]
                i = p
    m = 0
    while size > 0:
        d, u = heap_d[0], heap_i[0]
        size -= 1
        heap_d[0], heap_i[0] = heap_d[size], heap_i[size]
        i = 0
        while True:
            l = 2 * i + 1
            if l >= size:
                break
            if l + 1 < size and heap_d[l + 1] < heap_d[l]:
                l += 1
            if heap_d[i] <= heap_d[l]:
                break
            heap_d[i], heap_d[l] = heap_d[l], heap_d[i]
            heap_i[i], heap_i[l] = heap_i[l], heap_i[i]
            i = l
        if done[u]:
            continue
        done[u] = True
        order[m] = u
        m += 1
        for k in range(ptr[u], ptr[u + 1]):
            v = to[k]
            nd = d + cost[k] + t[v]
            if nd < dist[v] - 1e-9:
                dist[v] = nd
                pred[v] = u
                i = size
                size += 1
                heap_d[i], heap_i[i] = nd, v
                while i > 0:
                    p = (i - 1) // 2
                    if heap_d[p] <= heap_d[i]:
                        break
                    heap_d[p], heap_d[i] = heap_d[i], heap_d[p]
                    heap_i[p], heap_i[i] = heap_i[i], heap_i[p]
                    i = p
    return m


@nb.njit(parallel=True, cache=True)
def trees(ptr, to, costs, ts, srcs, w0, dst, w1):
    """For every origin and every draw: route tree, visiting order, arrival state and time for each zone."""
    nz, nd, n = srcs.shape[0], ts.shape[0], ts.shape[1]
    pred = np.empty((nz, nd, n), np.int16)
    order = np.empty((nz, nd, n), np.int16)
    cnt = np.zeros((nz, nd), np.int32)
    arr = np.full((nz, nd, nz), -1, np.int16)
    tim = np.full((nz, nd, nz), np.nan, np.float32)
    for z in nb.prange(nz):
        dist = np.empty(n)
        pr = np.empty(n, np.int32)
        od = np.empty(n, np.int32)
        for k in range(nd):
            m = _tree(ptr, to, costs[k], ts[k], srcs[z], w0[z], n, dist, pr, od)
            cnt[z, k] = m
            for i in range(n):
                pred[z, k, i] = pr[i]
            for i in range(m):
                order[z, k, i] = od[i]
            for q in range(nz):
                if q == z:
                    continue
                best, b = 1e17, -1
                for j in range(2):
                    e = dst[q, j]
                    if e < 0:
                        continue
                    c = dist[e] - (1 - w1[q]) * ts[k, e]
                    if c < best:
                        best, b = c, e
                if b >= 0:
                    arr[z, k, q] = b
                    tim[z, k, q] = best
    return pred, order, cnt, arr, tim


@nb.njit(parallel=True, cache=True)
def load(pred, order, cnt, arr, od, src, n, w1, half):
    """Daily cars on every directed block. The first and last half block of a trip count as half."""
    nz, nd = arr.shape[0], arr.shape[1]
    out = np.zeros((nz, n))
    for z in nb.prange(nz):
        x = np.empty(n)
        for k in range(nd):
            x[:] = 0
            for q in range(nz):
                e = arr[z, k, q]
                if e >= 0:
                    x[e] += od[z, q]
            for i in range(cnt[z, k] - 1, -1, -1):
                u = order[z, k, i]
                p = pred[z, k, u]
                if p >= 0:
                    x[p] += x[u]
            for q in range(nz):
                e = arr[z, k, q]
                if e >= 0 and w1[q] < 1:
                    x[e] -= half * od[z, q]
            for j in range(2):
                e = src[z, j]
                if e >= 0 and w1[z] < 1:
                    x[e] *= 1 - half
            for i in range(n):
                out[z, i] += x[i] / nd
    tot = np.zeros(n)
    for z in range(nz):
        tot += out[z]
    return tot


@nb.njit(parallel=True, cache=True)
def back(pred, order, cnt, arr, g):
    """Average over routes of the sum of g along each origin-destination route."""
    nz, nd, n = arr.shape[0], arr.shape[1], pred.shape[2]
    out = np.zeros((nz, nz))
    for z in nb.prange(nz):
        a = np.empty(n)
        for k in range(nd):
            for i in range(cnt[z, k]):
                u = order[z, k, i]
                p = pred[z, k, u]
                a[u] = g[u] + (a[p] if p >= 0 else 0.0)
            for q in range(nz):
                e = arr[z, k, q]
                if e >= 0:
                    out[z, q] += a[e] / nd
    return out


@nb.njit(parallel=True, cache=True)
def uses(pred, order, cnt, arr, od, mark, n):
    """Trips by origin and destination that touch any marked state (share of routes times trips)."""
    nz, nd = arr.shape[0], arr.shape[1]
    out = np.zeros((nz, nz))
    for z in nb.prange(nz):
        a = np.zeros(n, nb.boolean)
        for k in range(nd):
            for i in range(cnt[z, k]):
                u = order[z, k, i]
                p = pred[z, k, u]
                a[u] = mark[u] or (p >= 0 and a[p])
            for q in range(nz):
                e = arr[z, k, q]
                if e >= 0 and a[e]:
                    out[z, q] += od[z, q] / nd
    return out


class Model:
    def __init__(self, draws=24, seed=5, home_rate=7.0, local=1.3, collector=1.22, art=0.93, sig=0.7, net=None):
        """net: another area's streets, outline, corners, turns, trip ends and parcels. Without it, South 5th."""
        self.par = dict(local=local, collector=collector, art=art, sig=sig)
        if net is None:
            s, core, pts = segments()
            net = (s, core, pts, turns(s, pts), *trip_ends(s, core))
        self.s, self.core, self.pts, self.T, self.z, self.parcels = net
        s = self.s
        self.n = 2 * len(s)
        self.rank = s.cls.map(RANK).values
        gate = s.gate.values
        internal = ((self.z.units + self.z["shop"]) > 0).values & (gate == "")
        self.gates = np.flatnonzero(gate != "")
        self.homes = np.flatnonzero(internal)
        self.zone_seg = np.concatenate([self.gates, self.homes])
        self.ng = len(self.gates)
        nz = len(self.zone_seg)
        src = np.full((nz, 2), -1, np.int32)
        dst = np.full((nz, 2), -1, np.int32)
        ok = self.T["ok"]
        for i, k in enumerate(self.zone_seg):
            if i < self.ng:
                inward, outward = (2 * k + 1, 2 * k) if gate[k] == "b" else (2 * k, 2 * k + 1)
                src[i, 0] = inward if ok[inward] else -1
                dst[i, 0] = outward if ok[outward] else -1
            else:
                for j in range(2):
                    if ok[2 * k + j]:
                        src[i, j] = dst[i, j] = 2 * k + j
        self.src, self.dst = src, dst
        self.w = np.where(np.arange(nz) < self.ng, 1.0, 0.5)
        self.home_trips = self.z.units.values[self.homes] * home_rate
        self.shop_trips = self.z["shop"].values[self.homes] * 0.6
        rng = np.random.default_rng(seed)
        self.draws = draws
        big = np.repeat(self.rank >= 4, 2)
        self.seg_noise = np.exp(rng.normal(0, 0.22, (draws, len(s))))
        lv = np.linspace(0.05, 0.95, draws)
        rng.shuffle(lv)
        self.slow = 0.95 + 0.75 * lv**1.6  # arterial congestion: from free flowing to rush hour
        self.big = big

    def costs(self, slow=1.0):
        """slow: extra travel time on big streets, one number or one per directed block."""
        t = np.repeat(self.seg_noise, 2, axis=1) * self.T["t"]
        p = self.par
        rk = np.repeat(self.rank, 2)
        # drivers put up with a local street less readily than its clock time suggests
        t = np.where(self.big, t * self.slow[:, None] * slow * p["art"], t * np.where(rk >= 2, p["collector"], p["local"]))
        c = np.repeat(self.T["C"][None], self.draws, 0) * (0.7 + 0.45 * self.slow[:, None])
        c = np.where(self.T["sigturn"], c * p["sig"], c)
        return t, c

    def route(self, forbid_turn=None, forbid_state=None, slow=1.0):
        """forbid_turn: boolean per turn. forbid_state: boolean per directed block."""
        T = self.T
        keep = np.ones(len(T["E"]), bool)
        if forbid_turn is not None:
            keep &= ~forbid_turn
        src, dst = self.src.copy(), self.dst.copy()
        if forbid_state is not None:
            keep &= ~forbid_state[T["E"]] & ~forbid_state[T["F"]]
            src[(src >= 0) & forbid_state[np.maximum(src, 0)]] = -1
            dst[(dst >= 0) & forbid_state[np.maximum(dst, 0)]] = -1
        E, F = T["E"][keep], T["F"][keep]
        o = np.lexsort((F, E))
        ptr = np.zeros(self.n + 1, np.int32)
        np.add.at(ptr, E + 1, 1)
        ptr = np.cumsum(ptr).astype(np.int32)
        t, c = self.costs(slow)
        r = trees(ptr, F[o].astype(np.int32), c[:, keep][:, o], t, src, self.w, dst, self.w)
        return dict(pred=r[0], order=r[1], cnt=r[2], arr=r[3], time=r[4], src=src)

    def flows(self, r, od):
        return load(r["pred"], r["order"], r["cnt"], r["arr"], od, r["src"], self.n, self.w, 0.5)

    def two_way(self, x):
        return x[0::2] + x[1::2]

    def prior(self, gate_trips):
        s = self.s
        ng = self.ng
        mid = s.geometry.interpolate(0.5, normalized=True)
        xy = np.c_[mid.x, mid.y][self.zone_seg] * 0.3048
        T = np.concatenate([gate_trips, self.home_trips + self.shop_trips])
        O = T / 2 * (self.src.max(1) >= 0)
        D = T / 2 * (self.dst.max(1) >= 0)
        d = np.hypot(*(xy[:, None] - xy[None]).transpose(2, 0, 1))
        k = 1 - np.exp(-((d / 900.0) ** 2))
        k[:ng, :ng] = 1 - np.exp(-((d[:ng, :ng] / 1500.0) ** 2))
        k[ng:, ng:] *= 0.6  # most car trips leave the study area
        np.fill_diagonal(k, 0)
        od = k * O[:, None] * D[None] / D.sum()
        for _ in range(60):
            od *= (O / np.maximum(od.sum(1), 1e-9))[:, None]
            od *= (D * O.sum() / D.sum()) / np.maximum(od.sum(0), 1e-9)
        return od

    def fit(self, r, od0, seg, target, weight, iters=120, step=0.35, pull=0.01, hold=True, verbose=False):
        """Scale trips so modelled two-way volumes match counts, staying close to the starting table."""
        od = od0.copy()
        w = np.zeros(self.n)
        w[2 * seg] = w[2 * seg + 1] = weight
        O0, D0 = od0.sum(1), od0.sum(0)
        ng = self.ng
        for it in range(iters):
            v = self.two_way(self.flows(r, od))
            g = np.zeros(self.n)
            lr = np.clip(np.log(target / np.maximum(v[seg], 1)), -1.5, 1.5)
            np.add.at(g, 2 * seg, lr * weight)
            np.add.at(g, 2 * seg + 1, lr * weight)
            num = back(r["pred"], r["order"], r["cnt"], r["arr"], g)
            if it == 0:
                den = np.maximum(back(r["pred"], r["order"], r["cnt"], r["arr"], w), 1.0)
            od *= np.exp(step * num / den)
            od *= (np.maximum(od0, 1e-12) / np.maximum(od, 1e-12)) ** pull
            if hold:  # homes keep making about the same number of trips
                f = np.clip(O0 / np.maximum(od.sum(1), 1e-9), 0.2, 5) ** 0.5
                od[ng:] *= f[ng:, None]
                f = np.clip(D0 / np.maximum(od.sum(0), 1e-9), 0.2, 5) ** 0.5
                od[:, ng:] *= f[ng:]
            if verbose and it % 20 == 19:
                v = self.two_way(self.flows(r, od))
                print(it + 1, "median error", np.median(np.abs(v[seg] / target - 1)).round(3), "trips", od.sum().round())
        return od
