"""Fast re-routing: only trips whose usual route uses a blocked turn or block are routed again.

Taking options away never changes the best route of a trip that did not use them, so everything
else keeps its flow. The web page uses the same method in the browser.
"""
import numba as nb
import numpy as np


@nb.njit(cache=True)
def _one(ptr, to, cost, t, ban, src, w0, n, dist, pred, order, hd, hi, done):
    dist[:] = 1e18
    pred[:] = -1
    done[:] = False
    size = 0
    for s in src:
        if s >= 0:
            dist[s] = w0 * t[s]
            i = size
            size += 1
            hd[i], hi[i] = dist[s], s
            while i > 0 and hd[(i - 1) // 2] > hd[i]:
                p = (i - 1) // 2
                hd[p], hd[i], hi[p], hi[i] = hd[i], hd[p], hi[i], hi[p]
                i = p
    m = 0
    while size > 0:
        d, u = hd[0], hi[0]
        size -= 1
        hd[0], hi[0] = hd[size], hi[size]
        i = 0
        while True:
            c = 2 * i + 1
            if c >= size:
                break
            if c + 1 < size and hd[c + 1] < hd[c]:
                c += 1
            if hd[i] <= hd[c]:
                break
            hd[i], hd[c], hi[i], hi[c] = hd[c], hd[i], hi[c], hi[i]
            i = c
        if done[u]:
            continue
        done[u] = True
        order[m] = u
        m += 1
        for k in range(ptr[u], ptr[u + 1]):
            if ban[k]:
                continue
            v = to[k]
            nd = d + cost[k] + t[v]
            if nd < dist[v] - 1e-9:
                dist[v] = nd
                pred[v] = u
                i = size
                size += 1
                hd[i], hi[i] = nd, v
                while i > 0 and hd[(i - 1) // 2] > hd[i]:
                    p = (i - 1) // 2
                    hd[p], hd[i], hi[p], hi[i] = hd[i], hd[p], hi[i], hi[p]
                    i = p
    return m


@nb.njit(cache=True)
def _flow(t, dist, pred, order, m, dst, w1, row, src, wz, x, nz, z):
    """Load one origin's trips on its tree. Returns trips that cannot be made."""
    x[:] = 0.0
    lost = 0.0
    end = np.full(nz, -1, np.int32)
    for q in range(nz):
        if row[q] <= 0 or q == z:
            continue
        best, b = 1e17, -1
        for j in range(2):
            e = dst[q, j]
            if e >= 0:
                c = dist[e] - (1 - w1[q]) * t[e]
                if c < best:
                    best, b = c, e
        if b < 0:
            lost += row[q]
        else:
            x[b] += row[q]
            end[q] = b
    for i in range(m - 1, -1, -1):
        u = order[i]
        if pred[u] >= 0:
            x[pred[u]] += x[u]
    # a trip that starts or ends on a block counts as half on that block
    for q in range(nz):
        if end[q] >= 0 and w1[q] < 1:
            x[end[q]] -= 0.5 * row[q]
    if wz < 1:
        for s in src:
            if s >= 0:
                x[s] *= 0.5
    return lost


@nb.njit(parallel=True, cache=True)
def base_run(ptr, to, costs, ts, srcs, w, dst, od):
    nz, nd, n = srcs.shape[0], ts.shape[0], ts.shape[1]
    pred = np.empty((nz, nd, n), np.int16)
    x = np.zeros((nz, nd, n), np.float32)
    lost = np.zeros((nz, nd))
    ban = np.zeros(len(to), nb.boolean)
    for z in nb.prange(nz):
        dist, pr, order = np.empty(n), np.empty(n, np.int32), np.empty(n, np.int32)
        hd, hi, done, fl = np.empty(4 * n + 8), np.empty(4 * n + 8, np.int32), np.empty(n, nb.boolean), np.empty(n)
        for k in range(nd):
            m = _one(ptr, to, costs[k], ts[k], ban, srcs[z], w[z], n, dist, pr, order, hd, hi, done)
            lost[z, k] = _flow(ts[k], dist, pr, order, m, dst, w, od[z], srcs[z], w[z], fl, nz, z)
            for i in range(n):
                pred[z, k, i] = pr[i]
                x[z, k, i] = fl[i]
    return pred, x, lost


@nb.njit(parallel=True, cache=True)
def change(ptr, to, costs, ts, srcs, w, dst, od, pred, x, lost, ban, bad_state, fe, ff):
    """New minus old flow on every directed block after banning turns (ban) and blocks (bad_state)."""
    nz, nd, n = srcs.shape[0], ts.shape[0], ts.shape[1]
    out = np.zeros((nz, n))
    dl = np.zeros(nz)
    cnt = np.zeros(nz, np.int64)
    for z in nb.prange(nz):
        dist, pr, order = np.empty(n), np.empty(n, np.int32), np.empty(n, np.int32)
        hd, hi, done, fl = np.empty(4 * n + 8), np.empty(4 * n + 8, np.int32), np.empty(n, nb.boolean), np.empty(n)
        src = np.empty(2, np.int32)
        ds = dst
        for k in range(nd):
            hit = False
            for i in range(len(fe)):
                if pred[z, k, ff[i]] == fe[i] and x[z, k, ff[i]] > 0:
                    hit = True
                    break
            if not hit:
                for i in range(len(bad_state)):
                    if x[z, k, bad_state[i]] > 0:
                        hit = True
                        break
            if not hit:
                continue
            cnt[z] += 1
            for j in range(2):
                src[j] = srcs[z, j]
                for i in range(len(bad_state)):
                    if src[j] == bad_state[i]:
                        src[j] = -1
            m = _one(ptr, to, costs[k], ts[k], ban, src, w[z], n, dist, pr, order, hd, hi, done)
            l = _flow(ts[k], dist, pr, order, m, ds, w, od[z], src, w[z], fl, nz, z)
            dl[z] += (l - lost[z, k]) / nd
            for i in range(n):
                out[z, i] += (fl[i] - x[z, k, i]) / nd
    tot = np.zeros(n)
    for z in range(nz):
        tot += out[z]
    return tot, dl.sum(), cnt.sum()


class Fast:
    """Holds today's routes so a plan can be scored in a fraction of a second."""

    def __init__(self, model, od):
        self.m = m = model
        E, F = m.T["E"], m.T["F"]
        self.o = np.lexsort((F, E))
        ptr = np.zeros(m.n + 1, np.int32)
        np.add.at(ptr, E + 1, 1)
        self.ptr = np.cumsum(ptr).astype(np.int32)
        self.to = F[self.o].astype(np.int32)
        self.frm = E[self.o].astype(np.int32)
        self.t, c = m.costs()
        self.c = c[:, self.o]
        self.od = od
        self.w = m.w
        self.pred, self.x, self.lost = base_run(self.ptr, self.to, self.c, self.t, m.src, self.w, m.dst, od)
        self.base = self.x.sum(axis=(0, 1), dtype=np.float64) / m.draws
        self.L = np.repeat(m.s.m.values, 2)

    def flow(self, ft=None, fs=None):
        m = self.m
        ft = np.zeros(len(m.T["E"]), bool) if ft is None else ft
        fs = np.zeros(m.n, bool) if fs is None else fs
        ban = ft[self.o] | fs[self.frm] | fs[self.to]
        i = np.flatnonzero(ban)
        dst = m.dst.copy()
        dst[(dst >= 0) & fs[np.maximum(dst, 0)]] = -1
        d, dl, n = change(self.ptr, self.to, self.c, self.t, m.src, self.w, dst, self.od, self.pred, self.x, self.lost, ban, np.flatnonzero(fs).astype(np.int32), self.frm[i], self.to[i])
        return self.base + d, dl, n
