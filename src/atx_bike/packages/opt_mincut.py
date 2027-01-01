"""Best packages by project selection, with an upper bound that holds over every possible route.

The question: with N miles to build, which set of units unlocks the most trips? A trip counts only when every
unit on one of its short-enough routes is built, so units are worth what they complete, not what they are.

How it works
  1. ``build_unit_graph``  shrink the street network to calm connectors plus "pay to enter" unit arcs.
  2. ``price``             for one trip and any set of unit prices, the cheapest set of unbuilt units that unlocks it
                           (label-setting on price, then length). Exact over every route within the length limit.
  3. ``Relaxation``        if each trip had one fixed route, "trips minus mu x miles" would be a minimum cut. With many
                           routes per trip the same problem is a linear program; it is solved by a restarted
                           primal-dual method, and new routes are priced in until none helps (column generation).
  4. ``ceiling``           the linear program's unit prices, checked against ALL routes, give a number no package of
                           that many miles can beat (weak duality), not only packages made of the routes listed.
  5. ``anneal``, ``improve``  whole packages searched on the route pool, then re-routed and swapped under true routing.

Packages are chosen on fold 0. Fold 1 is used only to report, for a ceiling on fold 1, and for a stability check
(a second package chosen on fold 1 alone). The 2019 and 2022 commutes are never used to choose anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from numba import njit, prange

import atx_bike.packages.problem as pp
from atx_bike.packages import referee as R
from atx_bike.packages.problem import DETOUR_MAX, Problem

THREADS = 2
CAP_UNITS = 200  # longest list of units recorded for one route


# ---------------------------------------------------------------------------------------------- the small graph
@dataclass
class UnitGraph:
    """Calm streets (contracted) plus one copy of each unit's nodes; entering a unit costs that unit's price once."""

    indptr: np.ndarray
    nbr: np.ndarray
    length: np.ndarray
    pay: np.ndarray        # unit paid when the arc is taken, -1 when free
    extra: np.ndarray      # row of ``extra_ptr`` listing other units a shortcut arc really needs, -1 when none
    extra_ptr: np.ndarray
    extra_units: np.ndarray
    node: np.ndarray       # original node -> small-graph node (-1 when contracted away)
    menu: np.ndarray       # units that can be bought
    rev: np.ndarray        # the same arc walked the other way
    owner: np.ndarray      # small-graph node -> unit it belongs to, -1 for calm nodes
    info: dict = field(default_factory=dict)


def _contract(adj: list, keep: np.ndarray) -> None:
    """Drop calm dead ends and merge degree-2 calm nodes, in place. Distances between kept nodes do not change."""
    stack = [i for i in range(len(adj)) if not keep[i] and len(adj[i]) <= 2]
    while stack:
        i = stack.pop()
        a = adj[i]
        if keep[i] or a is None or len(a) > 2:
            continue
        nb = list(a.items())
        for j, _ in nb:
            del adj[j][i]
        adj[i] = {}
        if len(nb) == 2:
            (j, lj), (k, lk) = nb
            d = lj + lk
            if d < adj[j].get(k, np.inf):
                adj[j][k] = d
                adj[k][j] = d
        for j, _ in nb:
            if not keep[j] and 0 < len(adj[j]) <= 2:
                stack.append(j)


def _csr(n: int, a, b, *cols):
    a = np.asarray(a, dtype=np.int64)
    o = np.argsort(a, kind="stable")
    ptr = np.zeros(n + 1, dtype=np.int64)
    np.add.at(ptr, a + 1, 1)
    return np.cumsum(ptr), np.asarray(b, dtype=np.int64)[o], *(np.asarray(c)[o] for c in cols)


def build_unit_graph(prob: Problem, menu: np.ndarray, endpoints: np.ndarray) -> UnitGraph:
    import heapq

    n = len(prob.indptr) - 1
    nu = len(prob.units)
    in_menu = np.zeros(nu, dtype=bool)
    in_menu[menu] = True
    a = np.repeat(np.arange(n), np.diff(prob.indptr))
    b, e = prob.nbr, prob.arc_edge
    base = prob.edge_calm | prob.edge_pipeline
    buy = (prob.edge_unit >= 0) & in_menu[np.maximum(prob.edge_unit, 0)] & ~base

    keep = np.zeros(n, dtype=bool)
    keep[endpoints] = True
    keep[a[buy[e]]] = True
    adj: list = [{} for _ in range(n)]
    for i, j, l in zip(a[base[e]].tolist(), b[base[e]].tolist(), prob.edge_len[e[base[e]]].tolist()):
        if l < adj[i].get(j, np.inf):
            adj[i][j] = l
    _contract(adj, keep)

    # arcs of the units, at original nodes
    m = buy[e]
    umap: dict[int, dict] = {}
    full: list = [dict() for _ in range(n)]  # node -> {(nbr): (len, unit)} over calm + buyable
    for i in range(n):
        for j, l in adj[i].items():
            full[i][j] = l
    nodes_units: dict[int, set] = {}
    for i, j, l, u in zip(a[m].tolist(), b[m].tolist(), prob.edge_len[e[m]].tolist(), prob.edge_unit[e[m]].tolist()):
        umap.setdefault(u, {}).setdefault(i, {})
        if l < umap[u][i].get(j, np.inf):
            umap[u][i][j] = l
        if l < full[i].get(j, np.inf):
            full[i][j] = l
        nodes_units.setdefault(i, set()).add(u)
    is_end = np.zeros(n, dtype=bool)
    is_end[endpoints] = True

    def dij(src, want, nbrs):
        """Distances and parents from ``src`` until every node of ``want`` is settled."""
        dist, par, done = {src: 0.0}, {src: -1}, set()
        h, left = [(0.0, src)], set(want) - {src}
        while h and left:
            d, x = heapq.heappop(h)
            if x in done:
                continue
            done.add(x)
            left.discard(x)
            for y, l in nbrs(x):
                nd = d + l
                if nd < dist.get(y, np.inf) - 1e-9:
                    dist[y] = nd
                    par[y] = x
                    heapq.heappush(h, (nd, y))
        return dist, par

    kept = np.flatnonzero(np.array([len(x) > 0 for x in full]))
    node = np.full(n, -1, dtype=np.int64)
    node[kept] = np.arange(len(kept))
    N = len(kept)
    A, B, L, P, X = [], [], [], [], []
    for i in kept.tolist():
        for j, l in adj[i].items():
            A.append(node[i]); B.append(node[j]); L.append(l); P.append(-1); X.append(-1)
    eptr, eunits, n_short, own_of = [0], [], 0, [-1] * N
    for u in sorted(umap):
        g = umap[u]
        portal = [i for i in g if len(adj[i]) or len(nodes_units[i]) > 1 or is_end[i]]
        k = len(portal)
        if k < 2:
            continue
        D, O, par = np.zeros((k, k)), np.full((k, k), np.inf), []
        for r, i in enumerate(portal):
            d, pr = dij(i, portal, lambda x: full[x].items())
            par.append(pr)
            D[r] = [d.get(j, np.inf) for j in portal]
            d2, _ = dij(i, portal, lambda x: list(adj[x].items()) + list(g.get(x, {}).items()))
            O[r] = [d2.get(j, np.inf) for j in portal]
        # keep only arcs that are not the sum of two shorter ones, for both metrics: O (this unit and calm streets
        # only) and D (everything on the menu built). A D arc shorter than O leans on units not paid for.
        for M, own in ((O, True), (D, False)):
            for r in range(k):
                for s in range(k):
                    if r == s or not np.isfinite(M[r, s]) or (not own and D[r, s] >= O[r, s] - 1e-6):
                        continue
                    via = M[r] + M[:, s]
                    via[[r, s]] = np.inf
                    if via.min() <= M[r, s] + 1e-7:
                        continue
                    x = -1
                    if not own:
                        n_short += 1
                        need, y = set(), portal[s]
                        while par[r][y] != -1:
                            z = par[r][y]
                            l = full[z][y]
                            if adj[z].get(y, np.inf) > l + 1e-9 and g.get(z, {}).get(y, np.inf) > l + 1e-9:
                                need.add(min(v for v in nodes_units[z] if umap[v].get(z, {}).get(y, np.inf) <= l + 1e-9))
                            y = z
                        x = len(eptr) - 1
                        eunits += sorted(need)
                        eptr.append(len(eunits))
                    A.append(N + r); B.append(N + s); L.append(M[r, s]); P.append(-1); X.append(x)
        own_of += [u] * k
        for r, i in enumerate(portal):
            A.append(node[i]); B.append(N + r); L.append(0.0); P.append(u); X.append(-1)
            A.append(N + r); B.append(node[i]); L.append(0.0); P.append(-1); X.append(-1)
        N += k
    ptr, nbr, ln, pay, ex = _csr(N, A, B, np.asarray(L, float), np.asarray(P, np.int64), np.asarray(X, np.int64))
    a2 = np.repeat(np.arange(N), np.diff(ptr))
    rev = np.empty(len(nbr), dtype=np.int64)
    rev[np.lexsort((ln, a2, nbr))] = np.lexsort((ln, nbr, a2))
    assert (nbr[rev] == a2).all() and (a2[rev] == nbr).all()
    return UnitGraph(ptr, nbr, ln, pay, ex, np.asarray(eptr, np.int64), np.asarray(eunits, np.int64), node,
                     np.sort(menu), rev, np.asarray(own_of, np.int64), {"calm_nodes": len(kept), "nodes": N, "arcs": len(nbr), "optimistic_shortcuts": n_short})


# ---------------------------------------------------------------------------------------- cheapest unlocking set
@njit(cache=True, inline="always")
def _less(c1, l1, c2, l2):
    return c1 < c2 or (c1 == c2 and l1 < l2)


@njit(cache=True)
def _hpush(hc, hl, hi, size, c, l, i):
    k = size
    while k > 0:
        p = (k - 1) >> 1
        if not _less(c, l, hc[p], hl[p]):
            break
        hc[k] = hc[p]; hl[k] = hl[p]; hi[k] = hi[p]
        k = p
    hc[k] = c; hl[k] = l; hi[k] = i
    return size + 1


@njit(cache=True)
def _hpop(hc, hl, hi, size):
    size -= 1
    c, l, i = hc[size], hl[size], hi[size]
    k = 0
    while True:
        q = 2 * k + 1
        if q >= size:
            break
        if q + 1 < size and _less(hc[q + 1], hl[q + 1], hc[q], hl[q]):
            q += 1
        if not _less(hc[q], hl[q], c, l):
            break
        hc[k] = hc[q]; hl[k] = hl[q]; hi[k] = hi[q]
        k = q
    hc[k] = c; hl[k] = l; hi[k] = i
    return size


@njit(cache=True)
def _ball(ptr, nbr, ln, root, lim, h, seen, hc, hl, hi, other):
    """Shortest lengths from ``root`` (whole menu open) where length + ``other`` stays within ``lim``."""
    size = _hpush(hc, hl, hi, 0, 0.0, 0.0, root)
    h[root] = 0.0
    seen[0] = root
    k = 1
    while size > 0:
        d, u = hc[0], hi[0]
        size = _hpop(hc, hl, hi, size)
        if d > h[u]:
            continue
        for q in range(ptr[u], ptr[u + 1]):
            v = nbr[q]
            nd = d + ln[q]
            if nd < h[v] and nd + (0.0 if len(other) == 0 else other[v]) <= lim:
                if h[v] == np.inf:
                    seen[k] = v
                    k += 1
                h[v] = nd
                size = _hpush(hc, hl, hi, size, nd, 0.0, v)
    return k


@njit(cache=True)
def _to_source(ptr, nbr, ln, pay, rev, price, root, lam, ell, ne, hd, h, L, p, pcost, plen, hc, hl, hi):
    """Least price + ``lam`` x length from every node of the trip's ellipse to the source, and that path's two parts."""
    for j in range(ne):
        p[ell[j]] = np.inf
    size = _hpush(hc, hl, hi, 0, 0.0, 0.0, root)
    p[root] = 0.0; pcost[root] = 0.0; plen[root] = 0.0
    while size > 0:
        d, u = hc[0], hi[0]
        size = _hpop(hc, hl, hi, size)
        if d > p[u]:
            continue
        for q in range(ptr[u], ptr[u + 1]):
            v = nbr[q]
            if hd[v] + h[v] > L:  # also true outside the ellipse, where hd is inf
                continue
            r = pay[rev[q]]
            c = 0.0 if r < 0 else price[r]
            nd = d + c + lam * ln[q]
            if nd < p[v]:
                p[v] = nd
                pcost[v] = pcost[u] + c
                plen[v] = plen[u] + ln[q]
                size = _hpush(hc, hl, hi, size, nd, 0.0, v)


@njit(cache=True)
def _labels(ptr, nbr, ln, pay, price, root, d0, L, C, h, floors, pc, pl, lam, cap, mn, mt, ln_node, ln_pred, ln_arc,
            ln_c, hc, hl, hi):
    """Label-setting from ``d0`` to ``root`` in order of (price + floor, length). Returns end label (-1 none, -2 capped),
    a lower bound on the price, and the number of labels made."""
    nm, nl = 0, 1
    f0 = pc[d0] if floors else 0.0
    if f0 >= C:
        return -1, C, 1
    ln_node[0] = d0; ln_pred[0] = -1; ln_arc[0] = -1; ln_c[0] = 0.0
    size = _hpush(hc, hl, hi, 0, f0, 0.0, 0)
    end, low = -1, C
    while size > 0:
        fc, l, i = hc[0], hl[0], hi[0]
        if nl > cap:
            end, low = -2, fc
            break
        size = _hpop(hc, hl, hi, size)
        u = ln_node[i]
        if l >= mn[u]:
            continue
        if mn[u] == np.inf:
            mt[nm] = u
            nm += 1
        mn[u] = l
        c = ln_c[i]
        if u == root:
            end, low = i, c
            break
        for q in range(ptr[u], ptr[u + 1]):
            v = nbr[q]
            nd = l + ln[q]
            if nd >= mn[v] or nd + h[v] > L:
                continue
            nc = c if pay[q] < 0 else c + price[pay[q]]
            fv = nc
            if floors:
                fv = nc + pc[v]
                if nc + pl[v] - lam * (L - nd) >= C:
                    continue
            if fv >= C:
                continue
            ln_node[nl] = v; ln_pred[nl] = i; ln_arc[nl] = q; ln_c[nl] = nc
            size = _hpush(hc, hl, hi, size, max(fv, fc), nd, nl)
            nl += 1
    for j in range(nm):
        mn[mt[j]] = np.inf
    return end, low, nl


@njit(cache=True)
def _labels_exact(ptr, nbr, ln, pay, extra, owner, price, crit, cprice, root, d0, L, C, h, pc, pl, lam, cap, first, mt, nxt,
                  lmask, ln_node, ln_pred, ln_arc, ln_c, ln_l, hc, hl, hi):
    """As ``_labels``, but each label remembers which ``crit`` units it has paid, so coming back to one is free and
    shortcuts that lean on unpaid units are closed. A label is dropped only if another at the same node is no longer
    and would stay no dearer even after paying for everything this one has already paid."""
    nm, nl = 0, 1
    if pc[d0] >= C:
        return -1, C, 1
    ln_node[0] = d0; ln_pred[0] = -1; ln_arc[0] = -1; ln_c[0] = 0.0; ln_l[0] = 0.0; lmask[0] = 0
    size = _hpush(hc, hl, hi, 0, pc[d0], 0.0, 0)
    end, low = -1, C
    while size > 0:
        fc, l, i = hc[0], hl[0], hi[0]
        if nl > cap:
            end, low = -2, fc
            break
        size = _hpop(hc, hl, hi, size)
        u, c, m = ln_node[i], ln_c[i], lmask[i]
        j, dom = first[u], False
        while j >= 0:
            if ln_l[j] <= l:
                d = m & ~lmask[j]
                z = ln_c[j]
                b = 0
                while d:
                    if d & 1:
                        z += cprice[b]
                    d >>= 1
                    b += 1
                if z <= c + 1e-13:
                    dom = True
                    break
            j = nxt[j]
        if dom:
            continue
        if first[u] < 0:
            mt[nm] = u
            nm += 1
        nxt[i] = first[u]
        first[u] = i
        if u == root:
            end, low = i, c
            break
        for q in range(ptr[u], ptr[u + 1]):
            v = nbr[q]
            nd = l + ln[q]
            if nd + h[v] > L or (extra[q] >= 0 and crit[owner[u]] >= 0):
                continue
            nc, m2 = c, m
            if pay[q] >= 0:
                b = crit[pay[q]]
                if b < 0:
                    nc += price[pay[q]]
                elif not (m >> b) & 1:
                    nc += cprice[b]
                    m2 = m | (np.int64(1) << b)
            fv = nc + pc[v]
            if fv >= C or nc + pl[v] - lam * (L - nd) >= C:
                continue
            ln_node[nl] = v; ln_pred[nl] = i; ln_arc[nl] = q; ln_c[nl] = nc; ln_l[nl] = nd; lmask[nl] = m2
            size = _hpush(hc, hl, hi, size, max(fv, fc), nd, nl)
            nl += 1
    for j in range(nm):
        first[mt[j]] = -1
    return end, low, nl


@njit(cache=True)
def _floors(ptr, nbr, ln, pay, rev, price, root, d0, et, ne, hd, h, L, C, p0, p1, p2, pcost, plen, hc, hl, hi):
    """Two price floors for one trip: ignoring length (``p0``), and the best Lagrangian mix (``p1``, ``lam``)."""
    _to_source(ptr, nbr, ln, pay, rev, price, root, 0.0, et, ne, hd, h, L, p0, pcost, plen, hc, hl, hi)
    lam, theta = 0.0, p0[d0]
    c0, l0 = pcost[d0], plen[d0]
    for j in range(ne):
        p1[et[j]] = p0[et[j]]
    c1, l1 = np.inf, 0.0
    if l0 > L and c0 < C:
        for it in range(7):
            la = min(C, 1e3) / 20.0 if it == 0 else (c1 - c0) / (l0 - l1)
            _to_source(ptr, nbr, ln, pay, rev, price, root, la, et, ne, hd, h, L, p2, pcost, plen, hc, hl, hi)
            th = p2[d0] - la * L
            cc, ll = pcost[d0], plen[d0]
            if th > theta:
                theta, lam = th, la
                for j in range(ne):
                    p1[et[j]] = p2[et[j]]
            if ll <= L:
                done = cc >= c1 - 1e-12
                c1, l1 = cc, ll
            else:
                done = cc <= c0 + 1e-12
                c0, l0 = cc, ll
            if c1 == np.inf or done or c1 <= c0:
                break
    return lam, theta, c1


@njit(cache=True)
def _trace(end, ln_pred, ln_arc, pay, extra, eptr, eunits, owner, nbr, rev, price, mark, stamp, out, lean):
    """Units on a label's route (with those its shortcuts need), their total price, and the units whose shortcuts
    leaned on something not paid for."""
    i, c, nlean, tot = end, 0, 0, 0.0
    while ln_pred[i] >= 0:
        q = ln_arc[i]
        if pay[q] >= 0 and mark[pay[q]] != stamp:
            mark[pay[q]] = stamp
            tot += price[pay[q]]
            if c < len(out):
                out[c] = pay[q]
            c += 1
        i = ln_pred[i]
    i = end
    while ln_pred[i] >= 0:
        q = ln_arc[i]
        if extra[q] >= 0:
            z = 0.0
            for y in range(eptr[extra[q]], eptr[extra[q] + 1]):
                u = eunits[y]
                if mark[u] != stamp:
                    mark[u] = stamp
                    z += price[u]
                    if c < len(out):
                        out[c] = u
                    c += 1
            tot += z
            if z > 0 and nlean < len(lean):
                lean[nlean] = owner[nbr[q]]
                nlean += 1
        i = ln_pred[i]
    return c, tot, nlean


@njit(cache=True, parallel=True)
def _price(ptr, nbr, ln, pay, rev, extra, eptr, eunits, owner, src, dst, lmax, cmax, sptr, price0, pr_ptr, pr_unit, pr_val,
           cap_u, cap_quick, cap_lab, n_threads):
    """For every trip, the least total unit price of a route no longer than ``lmax``.

    Trips are grouped by source, ``sptr``. A trip's own prices ``pr_val`` override ``price0``.
      1. Quick search. Trips that need more than ``cap_quick`` labels get price floors and a second, smaller search.
      2. The small graph lets a rider who has paid for a unit leave it and return by a shortcut that may use other
         units for free. If the winning route did that, the search is repeated with those units handled exactly.
    ``best`` is the true price of the route found (inf when none is under ``cmax``); ``low`` is always a valid lower
    bound on the price of every route (the optimum when the search finished, never more than ``cmax``).
    """
    n = len(ptr) - 1
    nt = len(src)
    best = np.full(nt, np.inf)
    low = cmax.copy()
    cnt = np.zeros(nt, dtype=np.int64)
    units = np.empty((nt, cap_u), dtype=np.int32)
    nlab = np.zeros(nt, dtype=np.int64)
    status = np.zeros(nt, dtype=np.int64)  # 0 quick, 1 floors, 2 exact pass used, 3 stopped early (low < optimum)
    ns = len(sptr) - 1
    none = np.empty(0)
    for th in prange(n_threads):
        h, hd, mn = np.full(n, np.inf), np.full(n, np.inf), np.full(n, np.inf)
        ht, et, mt = np.empty(n, np.int64), np.empty(n, np.int64), np.empty(n, np.int64)
        p0, p1, pcost, plen = np.empty(n), np.empty(n), np.empty(n), np.empty(n)
        p2 = np.empty(n)
        first = np.full(n, -1, np.int64)
        price = price0.copy()
        crit = np.full(len(price0), -1, np.int64)
        cprice, clist = np.zeros(62), np.zeros(62, np.int64)
        cap = max(cap_lab, len(nbr)) + 100000
        hc, hl, hi = np.empty(cap), np.empty(cap), np.empty(cap, np.int64)
        ln_node, ln_pred, ln_arc, ln_c = np.empty(cap, np.int64), np.empty(cap, np.int64), np.empty(cap, np.int64), np.empty(cap)
        ln_l, nxt, lmask = np.empty(cap), np.empty(cap, np.int64), np.empty(cap, np.int64)
        mark = np.zeros(len(price0), np.int64)
        stamp = 0
        out, lean = np.zeros(cap_u, np.int32), np.zeros(62, np.int64)
        for s in range(th, ns, n_threads):
            a, b = sptr[s], sptr[s + 1]
            if a == b:
                continue
            root = src[a]
            nh = _ball(ptr, nbr, ln, root, lmax[a:b].max(), h, ht, hc, hl, hi, none)
            for k in range(a, b):
                d0, L, C = dst[k], lmax[k], cmax[k]
                if h[d0] > L or C <= 0:
                    continue
                for q in range(pr_ptr[k], pr_ptr[k + 1]):
                    price[pr_unit[q]] = pr_val[q]
                ne = 0
                end, lo, nl = _labels(ptr, nbr, ln, pay, price, root, d0, L, C, h, False, p0, p1, 0.0, cap_quick, mn, mt,
                                      ln_node, ln_pred, ln_arc, ln_c, hc, hl, hi)
                nlab[k] = nl
                if end == -2:
                    status[k] = 1
                    ne = _ball(ptr, nbr, ln, d0, L, hd, et, hc, hl, hi, h)
                    lam, theta, c1 = _floors(ptr, nbr, ln, pay, rev, price, root, d0, et, ne, hd, h, L, C, p0, p1, p2, pcost,
                                             plen, hc, hl, hi)
                    if theta >= C:
                        end, lo = -1, C
                    else:
                        end, lo, nl = _labels(ptr, nbr, ln, pay, price, root, d0, L, min(C, c1 + 1e-9), h, True, p0, p1, lam,
                                              cap_lab, mn, mt, ln_node, ln_pred, ln_arc, ln_c, hc, hl, hi)
                        nlab[k] += nl
                        lo = max(lo, theta)
                        if end == -2:
                            status[k] = 3
                known = np.inf
                nc = 0
                for tries in range(20):
                    if end < 0:
                        break
                    stamp += 1
                    c0, tot, nlean = _trace(end, ln_pred, ln_arc, pay, extra, eptr, eunits, owner, nbr, rev, price, mark, stamp,
                                            out, lean)
                    if tot < known and tot < C:
                        known = tot
                        best[k] = tot
                        cnt[k] = c0
                        units[k, : min(c0, cap_u)] = out[: min(c0, cap_u)]
                    if tot <= lo + 1e-10 or lo >= min(C, known) - 1e-10:
                        break
                    status[k] = 2
                    grew = False
                    for j in range(nlean):
                        if crit[lean[j]] < 0 and nc < 62:
                            crit[lean[j]] = nc
                            clist[nc] = lean[j]
                            cprice[nc] = price[lean[j]]
                            nc += 1
                            grew = True
                    if not grew:
                        status[k] = 3
                        break
                    if ne == 0:
                        ne = _ball(ptr, nbr, ln, d0, L, hd, et, hc, hl, hi, h)
                    for j in range(nc):  # a unit that may already be paid must be free in the floors
                        price[clist[j]] = 0.0
                    C2 = min(C, known + 1e-9)
                    lam, theta, c1 = _floors(ptr, nbr, ln, pay, rev, price, root, d0, et, ne, hd, h, L, C2, p0, p1, p2, pcost,
                                             plen, hc, hl, hi)
                    for j in range(nc):
                        price[clist[j]] = cprice[j]
                    if theta >= C2:
                        end, l2 = -1, C2
                    else:
                        end, l2, nl = _labels_exact(ptr, nbr, ln, pay, extra, owner, price, crit, cprice, root, d0, L, C2, h, p0,
                                                    p1, lam, cap_lab, first, mt, nxt, lmask, ln_node, ln_pred, ln_arc, ln_c, ln_l,
                                                    hc, hl, hi)
                        nlab[k] += nl
                    lo = max(lo, max(l2, theta))
                    if end == -2:
                        status[k] = 3
                for j in range(nc):
                    crit[clist[j]] = -1
                for j in range(ne):
                    hd[et[j]] = np.inf
                low[k] = min(min(lo, known), cmax[k])
                for q in range(pr_ptr[k], pr_ptr[k + 1]):
                    price[pr_unit[q]] = price0[pr_unit[q]]
            for j in range(nh):
                h[ht[j]] = np.inf
    return best, low, cnt, units, nlab, status


# --------------------------------------------------------------------------------------------- the trips that matter
@dataclass
class Trips:
    """Trips of one fold that are locked at the start and can be unlocked by the whole menu. Weights are in J points."""

    src: np.ndarray
    dst: np.ndarray
    lmax: np.ndarray
    w: np.ndarray
    sptr: np.ndarray
    j0: float      # J at the start
    j1: float      # J with the whole menu built
    name: np.ndarray
    row: np.ndarray


def open_trips(prob: Problem, menu: np.ndarray, fold: int | None) -> Trips:
    op0, op1 = prob.open_edges(None), prob.open_edges(menu)
    S, D, Lm, W, NM, RW = [], [], [], [], [], []
    j0 = j1 = 0.0
    for q, nm in enumerate(("commute", "everyday")):
        t = prob.trips[nm]
        m = np.ones(len(t.w), bool) if fold is None else t.fold == fold
        w = 50.0 * t.w / t.w[m].sum()
        a, b = prob.unlocked(nm, op0), prob.unlocked(nm, op1)
        j0 += w[m & a].sum()
        j1 += w[m & b].sum()
        k = np.flatnonzero(m & b & ~a)
        S.append(t.src[k]); D.append(t.dst[k]); Lm.append(t.direct[k] * DETOUR_MAX); W.append(w[k])
        NM.append(np.full(len(k), q)); RW.append(k)
    S, D, Lm, W, NM, RW = map(np.concatenate, (S, D, Lm, W, NM, RW))
    o = np.lexsort((D, S))
    S, D, Lm, W, NM, RW = (x[o] for x in (S, D, Lm, W, NM, RW))
    cut = np.flatnonzero(np.diff(S)) + 1
    return Trips(S, D, Lm, W, np.concatenate([[0], cut, [len(S)]]).astype(np.int64), j0, j1, NM, RW)


def price(g: UnitGraph, t: Trips, price0: np.ndarray, own=None, cmax=None, *, slack: float = 1e-6, cap_labels: int = 2_000_000):
    """Cheapest unlocking set per trip. ``own`` = (ptr, unit, value) overrides ``price0`` trip by trip."""
    nt = len(t.src)
    if own is None:
        own = (np.zeros(nt + 1, np.int64), np.zeros(0, np.int64), np.zeros(0))
    cmax = np.full(nt, np.inf) if cmax is None else cmax
    return _price(g.indptr, g.nbr, g.length, g.pay, g.rev, g.extra, g.extra_ptr, g.extra_units, g.owner, g.node[t.src], g.node[t.dst],
                  t.lmax + slack, cmax, t.sptr, price0.astype(float), *own, CAP_UNITS, 2000, cap_labels, THREADS)
# ------------------------------------------------------------------------------------------- pool of routes, as arrays
class Pool:
    """For each trip, the sets of units that would unlock it (supersets removed)."""

    def __init__(self, n_trips: int):
        self.sets: list[list[frozenset]] = [[] for _ in range(n_trips)]

    def add(self, best, cnt, units) -> int:
        """Add one new set per trip; returns how many were new."""
        n = 0
        for k in np.flatnonzero(np.isfinite(best) & (cnt <= CAP_UNITS)).tolist():
            s = frozenset(units[k, : cnt[k]].tolist())
            old = self.sets[k]
            if any(q <= s for q in old):
                continue
            self.sets[k] = [q for q in old if not s <= q] + [s]
            n += 1
        return n

    def arrays(self) -> "PoolArrays":
        flat = [(k, sorted(s)) for k, q in enumerate(self.sets) for s in q]
        ptrip = np.array([k for k, _ in flat], dtype=np.int64)
        plen = np.array([len(s) for _, s in flat], dtype=np.int64)
        unit = np.array([u for _, s in flat for u in s], dtype=np.int64)
        path = np.repeat(np.arange(len(flat)), plen)
        nt = len(self.sets)
        key = ptrip[path] * 1_000_000 + unit
        uk, row = np.unique(key, return_inverse=True)
        return PoolArrays(
            tptr=np.searchsorted(ptrip, np.arange(nt + 1)).astype(np.int64), ptrip=ptrip,
            pptr=np.concatenate([[0], np.cumsum(plen)]).astype(np.int64), punit=unit, prow=row.astype(np.int64),
            rtrip=(uk // 1_000_000).astype(np.int64), runit=(uk % 1_000_000).astype(np.int64),
        )


@dataclass
class PoolArrays:
    tptr: np.ndarray   # trip -> routes
    ptrip: np.ndarray
    pptr: np.ndarray   # route -> units (and rows)
    punit: np.ndarray
    prow: np.ndarray
    rtrip: np.ndarray  # one row per (trip, unit) pair in the pool
    runit: np.ndarray


# ----------------------------------------------------------------------------------------- the linear relaxation (PDHG)
@njit(cache=True)
def _lp_values(tptr, pptr, prow, rtrip, runit, w, mi, B, f, x, y, mu):
    """Value of the nearest feasible (fractional) package, and the ceiling given by the unit prices, over the pool."""
    nt, nr, nu = len(tptr) - 1, len(rtrip), len(mi)
    use = 0.0
    for u in range(nu):
        use += mi[u] * x[u]
    sc = min(1.0, B / use) if use > 0 else 1.0
    load = np.zeros(nr)
    for p in range(len(f)):
        for q in range(pptr[p], pptr[p + 1]):
            load[prow[q]] += f[p]
    th = np.ones(nt)
    for r in range(nr):
        cap = x[runit[r]] * sc
        if load[r] > cap and load[r] > 0:
            th[rtrip[r]] = min(th[rtrip[r]], cap / load[r])
    lo = 0.0
    up = mu * B
    for t in range(nt):
        s, c = 0.0, np.inf
        for p in range(tptr[t], tptr[t + 1]):
            s += f[p]
            z = 0.0
            for q in range(pptr[p], pptr[p + 1]):
                z += y[prow[q]]
            c = min(c, z)
        lo += w[t] * min(s, 1.0) * th[t]
        up += w[t] * max(0.0, 1.0 - c)
    tot = np.zeros(nu)
    for r in range(nr):
        tot[runit[r]] += w[rtrip[r]] * y[r]
    for u in range(nu):
        up += max(0.0, tot[u] - mu * mi[u])
    return lo, up


@njit(cache=True)
def _pdhg(tptr, pptr, prow, rtrip, runit, w, mi, can, B, f, x, y, mu, mu0, tol, max_iter, om):
    """Restarted primal-dual iterations. ``y`` are unit prices per trip as a fraction of the trip's weight."""
    nt, npth, nr, nu = len(tptr) - 1, len(f), len(rtrip), len(mi)
    deg = np.zeros(nr)
    tau_t = np.ones(nt)
    for t in range(nt):
        m = 1
        for p in range(tptr[t], tptr[t + 1]):
            m = max(m, pptr[p + 1] - pptr[p])
            for q in range(pptr[p], pptr[p + 1]):
                deg[prow[q]] += 1.0
        tau_t[t] = 1.0 / m
    sig = 1.0 / (deg + 1.0)
    wu = mu0 * mi.copy()
    for r in range(nr):
        wu[runit[r]] += w[rtrip[r]]
    tau_u = 1.0 / np.maximum(wu, 1e-15)
    summ = (mi * can).sum()
    fa, xa, ya, mua = np.zeros(npth), np.zeros(nu), np.zeros(nr), 0.0
    f0, x0, y0, m0 = f.copy(), x.copy(), y.copy(), mu
    lo, up = _lp_values(tptr, pptr, prow, rtrip, runit, w, mi, B, f, x, y, mu)
    best_lo, best_up = lo, up
    bf, bx, by, bm = f.copy(), x.copy(), y.copy(), mu
    gap_restart = up - lo
    gap_prev = np.inf
    n_avg, it = 0, 0
    tot = np.zeros(nu)
    load = np.zeros(nr)
    v = np.zeros(4096)
    while it < max_iter:
        tot[:] = 0.0
        for r in range(nr):
            tot[runit[r]] += w[rtrip[r]] * y[r]
        load[:] = 0.0
        for t in range(nt):
            a, b = tptr[t], tptr[t + 1]
            s = 0.0
            for p in range(a, b):
                z = 1.0
                for q in range(pptr[p], pptr[p + 1]):
                    z -= y[prow[q]]
                g = max(0.0, f[p] + om * tau_t[t] * z)
                v[p - a] = f[p] + om * tau_t[t] * z
                s += g
            if s > 1.0:  # project onto {sum <= 1}
                k = b - a
                o = np.sort(v[:k])[::-1]
                c, th = 0.0, 0.0
                for j in range(k):
                    c += o[j]
                    if o[j] - (c - 1.0) / (j + 1) > 0:
                        th = (c - 1.0) / (j + 1)
                for j in range(k):
                    v[j] = max(0.0, v[j] - th)
            for p in range(a, b):
                nf = max(0.0, v[p - a])
                e = 2.0 * nf - f[p]
                f[p] = nf
                for q in range(pptr[p], pptr[p + 1]):
                    load[prow[q]] += e
        use = 0.0
        for u in range(nu):
            if not can[u]:
                continue
            nx = min(1.0, max(0.0, x[u] + om * tau_u[u] * (tot[u] - mu * mi[u])))
            tot[u] = 2.0 * nx - x[u]
            x[u] = nx
            use += mi[u] * tot[u]
        for r in range(nr):
            y[r] = max(0.0, y[r] + sig[r] / om * (load[r] - tot[runit[r]]))
        mu = max(0.0, mu + mu0 * (use - B) / summ / om)
        it += 1
        n_avg += 1
        fa += f; xa += x; ya += y; mua += mu
        if it % 100 == 0:
            i1 = 1.0 / n_avg
            fm, xm, ym, mm = fa * i1, xa * i1, ya * i1, mua * i1
            l1, u1 = _lp_values(tptr, pptr, prow, rtrip, runit, w, mi, B, f, x, y, mu)
            l2, u2 = _lp_values(tptr, pptr, prow, rtrip, runit, w, mi, B, fm, xm, ym, mm)
            avg = u2 - l2 < u1 - l1
            for l_, u_, a_ in ((l1, u1, False), (l2, u2, True)):
                if l_ > best_lo:
                    best_lo = l_
                    bf[:] = fm if a_ else f
                    bx[:] = xm if a_ else x
                if u_ < best_up:
                    best_up = u_
                    by[:] = ym if a_ else y
                    bm = mm if a_ else mu
            if best_up - best_lo < tol:
                break
            gap = min(u2 - l2, u1 - l1)
            if gap < 0.3 * gap_restart or (gap < 0.8 * gap_restart and gap > gap_prev) or n_avg >= 0.4 * it:
                if avg:
                    f[:] = fm; x[:] = xm; y[:] = ym; mu = mm
                dp = np.sqrt((((x - x0) ** 2) * wu).sum())
                dq, dd = 0.0, ((mu - m0) / mu0) ** 2 * mu0 * summ
                for t in range(nt):
                    for p in range(tptr[t], tptr[t + 1]):
                        dq += w[t] / tau_t[t] * (f[p] - f0[p]) ** 2
                for r in range(nr):
                    dd += w[rtrip[r]] / sig[r] * (y[r] - y0[r]) ** 2
                dp = np.sqrt(dp * dp + dq)
                dd = np.sqrt(dd)
                if dp > 1e-12 and dd > 1e-12:
                    om = np.exp(0.5 * np.log(om) + 0.5 * np.log(dp / dd))
                f0[:] = f; x0[:] = x; y0[:] = y; m0 = mu
                fa[:] = 0; xa[:] = 0; ya[:] = 0; mua = 0.0
                n_avg = 0
                gap_restart = gap
                gap_prev = np.inf
            else:
                gap_prev = gap
    return best_lo, best_up, bf, bx, by, bm, it, om


@njit(cache=True, parallel=True)
def _reach(ptr, nbr, ln, pay, src, dst, lmax, w, sptr, nu, n_threads):
    """Trip weight that could conceivably use each unit: the unit lies on some route within the trip's length limit."""
    n = len(ptr) - 1
    out = np.zeros((n_threads, nu))
    none = np.empty(0)
    for th in prange(n_threads):
        h, hd = np.full(n, np.inf), np.full(n, np.inf)
        ht, et = np.empty(n, np.int64), np.empty(n, np.int64)
        cap = len(nbr) + 1000
        hc, hl, hi = np.empty(cap), np.empty(cap), np.empty(cap, np.int64)
        mark = np.full(nu, -1, np.int64)
        for s in range(th, len(sptr) - 1, n_threads):
            a, b = sptr[s], sptr[s + 1]
            nh = _ball(ptr, nbr, ln, src[a], lmax[a:b].max(), h, ht, hc, hl, hi, none)
            for k in range(a, b):
                ne = _ball(ptr, nbr, ln, dst[k], lmax[k], hd, et, hc, hl, hi, h)
                for j in range(ne):
                    for q in range(ptr[et[j]], ptr[et[j] + 1]):
                        if pay[q] >= 0 and mark[pay[q]] != k:
                            mark[pay[q]] = k
                            out[th, pay[q]] += w[k]
                    hd[et[j]] = np.inf
            for j in range(nh):
                h[ht[j]] = np.inf
    return out


def reach_weight(g: UnitGraph, t: Trips, nu: int) -> np.ndarray:
    return _reach(g.indptr, g.nbr, g.length, g.pay, g.node[t.src], g.node[t.dst], t.lmax + 1e-6, t.w, t.sptr, nu, THREADS).sum(0)


class Relaxation:
    """Fractional packages over a growing pool of routes, and the ceiling they imply for every package.

    The ceiling at budget B, from unit prices ``y`` (per trip, as a share of the trip's weight) and a price ``mu`` per
    mile, is

        j0 + mu B + sum_u max(0, sum_t w_t y_tu - mu miles_u) + sum_t w_t max(0, 1 - c_t),

    where c_t is the least total price of any route that unlocks trip t. If c_t is taken over all routes (``price``)
    and not only those in the pool, this holds for every package whatever ``y`` and ``mu`` are (weak duality).
    """

    def __init__(self, prob: Problem, g: UnitGraph, t: Trips):
        self.g, self.t = g, t
        self.mi = prob.units["miles"].to_numpy(float)
        self.can = np.zeros(len(self.mi), bool)
        self.can[g.menu] = True
        self.pool = Pool(len(t.src))
        self.reach = reach_weight(g, t, len(self.mi))
        self.keys = np.zeros(0, np.int64)
        self.y = np.zeros(0)
        self.x = np.zeros(len(self.mi))
        self.mu, self.om = 0.3, 1.0

    def seed(self, rounds: int = 20, seed: int = 1, sd: float = 0.8) -> None:
        """Start the pool with the fewest-miles set and the best sets under randomly re-priced units."""
        rng = np.random.default_rng(seed)
        for r in range(rounds):
            c = (self.mi + 1e-3) * (np.exp(rng.normal(0, sd, len(self.mi))) if r else 1.0)
            b, _, cnt, un, _, _ = price(self.g, self.t, c)
            self.pool.add(b, cnt, un)

    def _spare(self, y, mu, A: PoolArrays) -> np.ndarray:
        """Unit cost not yet charged to any trip, spread over the other trips that could use the unit."""
        w = self.t.w
        paid = np.bincount(A.runit, weights=w[A.rtrip] * y, minlength=len(self.mi))
        seen = np.bincount(A.runit, weights=w[A.rtrip], minlength=len(self.mi))
        other = np.maximum(self.reach - seen, 0.0)
        out = np.maximum(mu * self.mi - paid, 0.0) / np.maximum(other, 1e-12)
        return np.where(other > 1e-9, out, 1.0) * 0.999999 * self.can

    def solve(self, B: float, tol: float = 0.01, max_iter: int = 6000):
        A = self.pool.arrays()
        key = A.rtrip * 1_000_000 + A.runit
        y = np.zeros(len(key))
        if len(self.keys):
            i = np.minimum(np.searchsorted(self.keys, key), len(self.keys) - 1)
            hit = self.keys[i] == key
            y[hit] = self.y[i[hit]]
        low = np.minimum.reduceat(self.x[A.punit], A.pptr[:-1]) if len(A.punit) else np.zeros(0)
        s = np.bincount(A.ptrip, weights=low, minlength=len(self.t.w))
        f = low / np.maximum(s, 1.0)[A.ptrip]
        lo, up, f, x, y, mu, it, om = _pdhg(A.tptr, A.pptr, A.prow, A.rtrip, A.runit, self.t.w, self.mi, self.can, float(B), f,
                                            self.x.copy(), y, self.mu, 0.2, tol, max_iter, self.om)
        self.keys, self.y, self.x, self.mu, self.om = key, y, x, mu, float(np.clip(om, 0.05, 50))
        return self.t.j0 + lo, self.t.j0 + up, A, y, mu, it

    def ceiling(self, B: float, A: PoolArrays, y, mu, *, tie: float = 0.0, cap_labels: int = 2_000_000):
        """The bound at ``B`` with every route priced, plus the routes that broke the pool's version of it."""
        w, nt = self.t.w, len(self.t.w)
        spare = self._spare(y, mu, A)
        cp = np.bincount(np.repeat(np.arange(len(A.ptrip)), np.diff(A.pptr)), weights=y[A.prow], minlength=len(A.ptrip))
        c = np.full(nt, np.inf)
        np.minimum.at(c, A.ptrip, cp)
        ptr = np.searchsorted(A.rtrip, np.arange(nt + 1)).astype(np.int64)
        t_ = tie * self.mi
        b, low, cnt, un, nl, st = price(self.g, self.t, spare + t_, (ptr, A.runit, y + t_[A.runit]), np.minimum(1.0, c), cap_labels=cap_labels)
        c = np.minimum(c, low)
        # prices handed out per unit: those in the pool plus the spare ones, never more than mu x miles unless counted
        paid = np.bincount(A.runit, weights=w[A.rtrip] * y, minlength=len(self.mi))
        seen = np.bincount(A.runit, weights=w[A.rtrip], minlength=len(self.mi))
        paid += spare * np.maximum(self.reach - seen, 0.0)
        over = np.maximum(paid - mu * self.mi, 0.0)[self.can].sum()
        const = self.t.j0 + over + (w * np.maximum(1.0 - c, 0.0)).sum()
        return const + mu * B, const, (b, cnt, un), (nl, st)

    def generate(self, B: float, *, rounds: int = 25, close: float = 0.03, log=print):
        """Add routes until the all-routes ceiling meets the pool's fractional optimum (within ``close`` points)."""
        best = (np.inf, 0.0, 0.0)
        for r in range(rounds):
            lo, up, A, y, mu, it = self.solve(B)
            ub, const, (b, cnt, un), (nl, st) = self.ceiling(B, A, y, mu, tie=1e-7)
            if ub < best[0]:
                best = (ub, mu, const)
            n = self.pool.add(b, cnt, un)
            log(f"    B={B:g} round {r}: relaxed {lo:.3f}..{up:.3f}, ceiling {ub:.3f} (best {best[0]:.3f}), mu {mu:.4f}, "
                f"routes {len(A.ptrip)}, new {n}, iters {it}, labels max {nl.max()}, exact pass {(st == 2).sum()}, cut short {(st == 3).sum()}")
            if best[0] - lo < close or n == 0:
                break
        return lo, best


# ------------------------------------------------------------------------------------------ whole packages (integer)
@njit(cache=True)
def _flip(u, built, uptr, upath, ptrip, miss, nopen, w):
    """Build or drop one unit; returns the change in trip weight unlocked."""
    dv = 0.0
    if built[u]:
        built[u] = False
        for q in range(uptr[u], uptr[u + 1]):
            p = upath[q]
            if miss[p] == 0:
                t = ptrip[p]
                nopen[t] -= 1
                if nopen[t] == 0:
                    dv -= w[t]
            miss[p] += 1
    else:
        built[u] = True
        for q in range(uptr[u], uptr[u + 1]):
            p = upath[q]
            miss[p] -= 1
            if miss[p] == 0:
                t = ptrip[p]
                nopen[t] += 1
                if nopen[t] == 1:
                    dv += w[t]
    return dv


@njit(cache=True)
def _anneal(tptr, ptrip, pptr, punit, uptr, upath, w, mi, cand, start, B, lam, t0, t1, steps, seed):
    """Simulated annealing over packages of at most ``B`` miles, scored on the route pool.

    Moves: flip a unit, swap units, or complete a random locked trip's route; whatever no longer fits is paid for by
    dropping the weakest of three random built units.
    """
    np.random.seed(seed)
    nu, npth, nt = len(mi), len(ptrip), len(w)
    built = np.zeros(nu, np.bool_)
    miss = pptr[1:] - pptr[:-1]
    nopen = np.zeros(nt, np.int64)
    val, use = 0.0, 0.0
    lst, where = np.empty(nu, np.int64), np.full(nu, -1, np.int64)  # list of built units
    nb = 0
    for u in start:
        val += _flip(u, built, uptr, upath, ptrip, miss, nopen, w)
        use += mi[u]
        lst[nb] = u; where[u] = nb; nb += 1
    best, bestb = val, built.copy()
    ch = np.empty(4096, np.int64)
    for it in range(steps):
        T = t0 * (t1 / t0) ** (it / steps)
        n, dv, dm = 0, 0.0, 0.0
        r = np.random.random()
        if r < 0.5:
            u = cand[np.random.randint(len(cand))]
            dm += -mi[u] if built[u] else mi[u]
            dv += _flip(u, built, uptr, upath, ptrip, miss, nopen, w)
            ch[n] = u; n += 1
        elif r < 0.9:
            t = np.random.randint(nt)
            if nopen[t] > 0:
                continue
            p = tptr[t] + np.random.randint(tptr[t + 1] - tptr[t])
            for q in range(pptr[p], pptr[p + 1]):
                u = punit[q]
                if not built[u]:
                    dm += mi[u]
                    dv += _flip(u, built, uptr, upath, ptrip, miss, nopen, w)
                    ch[n] = u; n += 1
        elif nb > 0:
            u = lst[np.random.randint(nb)]
            dm -= mi[u]
            dv += _flip(u, built, uptr, upath, ptrip, miss, nopen, w)
            ch[n] = u; n += 1
        tries = 0
        while use + dm > B and tries < 200 and nb > 0:
            tries += 1
            bu, bs = -1, np.inf
            for j in range(3):
                u = lst[np.random.randint(nb)]
                if not built[u]:
                    continue
                z = -_flip(u, built, uptr, upath, ptrip, miss, nopen, w)
                _flip(u, built, uptr, upath, ptrip, miss, nopen, w)
                z = z / mi[u]
                if z < bs:
                    bu, bs = u, z
            if bu >= 0:
                dm -= mi[bu]
                dv += _flip(bu, built, uptr, upath, ptrip, miss, nopen, w)
                ch[n] = bu; n += 1
        gain = dv - lam * dm
        if use + dm <= B and (gain >= 0 or np.random.random() < np.exp(gain / T)):
            val += dv
            use += dm
            for j in range(n):
                u = ch[j]
                if built[u] and where[u] < 0:
                    lst[nb] = u; where[u] = nb; nb += 1
                elif not built[u] and where[u] >= 0:
                    k = where[u]
                    nb -= 1
                    lst[k] = lst[nb]; where[lst[k]] = k
                    where[u] = -1
            if val > best + 1e-12:
                best = val
                bestb[:] = built
        else:
            for j in range(n - 1, -1, -1):
                _flip(ch[j], built, uptr, upath, ptrip, miss, nopen, w)
    return best, bestb


def anneal(A: PoolArrays, w, mi, cand, start, B, lam, *, steps=3_000_000, seed=0, t0=0.02, t1=0.0003):
    path = np.repeat(np.arange(len(A.ptrip)), np.diff(A.pptr))
    uptr, upath = _csr(len(mi), A.punit, path)[:2]
    keep, left = [], B
    for u in start:
        if mi[u] <= left:
            keep.append(int(u)); left -= mi[u]
    v, b = _anneal(A.tptr, A.ptrip, A.pptr, A.punit, uptr, upath, w, mi, np.asarray(cand, np.int64), np.asarray(keep, np.int64),
                   float(B), float(lam), t0, t1, int(steps), int(seed))
    return v, np.flatnonzero(b)


# --------------------------------------------------------------------------------------------- true routing and driver
def true_gain(prob: Problem, t: Trips, built) -> float:
    """J points unlocked by ``built`` on these trips, by the referee's own routing."""
    d = pp.trip_distances(prob.indptr, prob.nbr, prob.arc_edge, prob.edge_len, prob.open_edges(np.asarray(built, np.int64)),
                          t.src[t.sptr[:-1]], t.sptr, t.dst, t.lmax, THREADS)
    return float(t.w[d < t.lmax].sum())


def improve(prob: Problem, rx: Relaxation, B: float, lam: float, *, rounds: int = 3, n_true: int = 25, seed: int = 0, log=print):
    """Whole package at ``B`` miles: anneal from the fractional optimum, re-route around the result, then try the
    closest swaps under true routing and keep any that help."""
    t, mi, cand = rx.t, rx.mi, rx.g.menu
    base = np.argsort(-rx.x, kind="stable")
    start = base[rx.x[base] > 0.3]
    best, pack = -1.0, start
    for r in range(rounds):
        A = rx.pool.arrays()
        got = [(best, pack)] if best > 0 else []
        for k, (t0, t1, n) in enumerate(((1e-6, 1e-7, 400_000), (1e-3, 1e-5, 1_000_000), (5e-3, 1e-5, 1_500_000))):
            _, b = anneal(A, t.w, mi, cand, pack if r else start, B, 0.9 * lam, steps=n, seed=seed + 10 * r + k, t0=t0, t1=t1)
            got.append((true_gain(prob, t, b), b))
        new, b = max(got, key=lambda z: z[0])
        log(f"    B={B:g} package round {r}: true J {t.j0 + new:.4f}, {mi[b].sum():.2f} mi, {len(b)} units")
        done = r and new <= best + 1e-4
        best, pack = new, b
        if done:
            break
        # routes that finish locked trips cheaply given this package, and fallbacks that avoid parts of it
        have = np.zeros(len(mi), bool)
        have[pack] = True
        rng = np.random.default_rng(seed + r)
        for z in range(4):
            c = np.where(have, 1e-4 * mi if z < 2 else mi * rng.random(len(mi)), mi) * (np.exp(rng.normal(0, 0.4, len(mi))) if z else 1.0)
            bb, _, cnt, un, _, _ = price(rx.g, t, c + 1e-6)
            rx.pool.add(bb, cnt, un)
    # true-routing pass over the swaps the pool rates closest
    A = rx.pool.arrays()
    path = np.repeat(np.arange(len(A.ptrip)), np.diff(A.pptr))
    uptr, upath = _csr(len(mi), A.punit, path)[:2]
    n_try = n_ok = 0
    while n_try < n_true:
        moves = _swaps(A.tptr, A.ptrip, A.pptr, A.punit, uptr, upath, t.w, mi, cand, np.asarray(pack, np.int64), float(B))
        moves = moves[np.argsort(-moves[:, 2])][: n_true - n_try]
        hit = False
        for out, into, _ in moves:
            n_try += 1
            b = np.setdiff1d(pack, [int(out)])
            if into >= 0:
                b = np.append(b, int(into))
            v = true_gain(prob, t, b)
            if v > best + 1e-6:
                best, pack, hit = v, b, True
                n_ok += 1
                break
        if not hit:
            break
    log(f"    B={B:g} true-routing swaps tried {n_try}, kept {n_ok}: J {t.j0 + best:.4f}")
    return best, np.sort(np.asarray(pack, np.int64))


@njit(cache=True)
def _swaps(tptr, ptrip, pptr, punit, uptr, upath, w, mi, cand, pack, B):
    """Every one-out one-in swap (and plain add) that fits, with its change in weight on the pool; best 400 kept."""
    built = np.zeros(len(mi), np.bool_)
    miss = pptr[1:] - pptr[:-1]
    nopen = np.zeros(len(w), np.int64)
    use = 0.0
    for u in pack:
        _flip(u, built, uptr, upath, ptrip, miss, nopen, w)
        use += mi[u]
    out = np.full((400, 3), -1e9)
    lo = 0
    for i in range(-1, len(pack)):
        o = pack[i] if i >= 0 else -1
        d0 = _flip(o, built, uptr, upath, ptrip, miss, nopen, w) if o >= 0 else 0.0
        room = B - use + (mi[o] if o >= 0 else 0.0)
        for u in cand:
            if built[u] or u == o or mi[u] > room:
                continue
            d = d0
            for q in range(uptr[u], uptr[u + 1]):
                p = upath[q]
                if miss[p] == 1 and nopen[ptrip[p]] == 0:
                    t = ptrip[p]
                    dup = False  # count a trip once even if two of its routes end in this unit
                    for p2 in range(tptr[t], p):
                        if miss[p2] == 1:
                            for z in range(pptr[p2], pptr[p2 + 1]):
                                if punit[z] == u:
                                    dup = True
                    if not dup:
                        d += w[t]
            if d > out[lo, 2]:
                out[lo, 0] = o; out[lo, 1] = u; out[lo, 2] = d
                lo = np.argmin(out[:, 2])
        if o >= 0:
            _flip(o, built, uptr, upath, ptrip, miss, nopen, w)
    return out[out[:, 2] > -1e8]


BUDGETS = (10, 25, 50, 75, 100, 150, 200)


def run(menu: str = "plan", budgets=BUDGETS, folds=(0, 1), *, resume: bool = False, log=print) -> dict:
    """Packages and ceilings for one menu. Writes packages.json (fold 0) and results_<menu>.json as it goes."""
    import json
    import pickle
    import time

    from atx_bike.config import load_config

    pp.N_THREADS = THREADS
    prob = pp.load_problem()
    can = R.eligible(prob, menu)
    out = load_config().outputs_dir / "packages" / "opt_mincut"
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    trips = {f: open_trips(prob, can, f) for f in folds}
    ends = np.unique(np.concatenate([x for t in trips.values() for x in (t.src, t.dst)]))
    g = build_unit_graph(prob, can, ends)
    log(f"[{time.time() - t0:.0f}s] graph {g.info}")
    res = {}
    for f in folds:
        t = trips[f]
        rx = Relaxation(prob, g, t)
        old = out / f"pool_{menu}_{f}.pkl"
        if resume and old.exists():  # routes found by an earlier run stay valid; they only save time
            with old.open("rb") as fh:
                rx.pool.sets, rx.x = pickle.load(fh)
        else:
            rx.seed()
        log(f"[{time.time() - t0:.0f}s] fold {f}: {len(t.w)} trips to unlock, J {t.j0:.3f} to {t.j1:.3f}")
        lines, rows = [], {}
        for B in budgets:
            lo, (_, mu, _) = rx.generate(B, log=log)
            # final certificate: no tie-breaking, no label limit reached
            _, up, A, y, mu, _ = rx.solve(B)
            ub, const, (b, cnt, un), (nl, st) = rx.ceiling(B, A, y, mu)
            rx.pool.add(b, cnt, un)
            lines.append((mu, const))
            v, pack = improve(prob, rx, B, mu, log=log)
            rows[B] = {"units": pack.tolist(), "miles": float(rx.mi[pack].sum()), "J": t.j0 + v, "relaxed_pool": lo, "mu": mu,
                       "cut_short": int((st == 3).sum())}
            log(f"[{time.time() - t0:.0f}s] fold {f} B={B}: J {t.j0 + v:.3f}, ceiling {ub:.3f}")
            res[f] = {str(b_): {**r_, "ceiling": min(c + m * b_ for m, c in lines)} for b_, r_ in rows.items()}
            (out / f"results_{menu}.json").write_text(json.dumps({"start": {q: trips[q].j0 for q in folds}, "all": {q: trips[q].j1 for q in folds}, "folds": res}))
            with (out / f"pool_{menu}_{f}.pkl").open("wb") as fh:
                pickle.dump((rx.pool.sets, rx.x), fh)
        if f == 0:
            path = out / "packages.json"
            d = json.loads(path.read_text()) if path.exists() else {}
            d[menu] = {b_: r_["units"] for b_, r_ in res[0].items()}
            path.write_text(json.dumps(d))
    return res



def check(n: int = 40, menu: str = "plan", *, seed: int = 7, log=print) -> float:
    """Independent test of ``price``, the step the ceiling rests on. For random trips and unit prices, find the cheapest
    unlocking set a second way that shares no code with it: guess the cheapest set that hits every known "still locked"
    certificate (a small integer program), test it with the referee's router, and add a certificate when it fails."""
    from scipy.optimize import Bounds, LinearConstraint, milp

    prob = pp.load_problem()
    can = R.eligible(prob, menu)
    t = open_trips(prob, can, 0)
    g = build_unit_graph(prob, can, np.unique(np.concatenate([t.src, t.dst])))
    rng = np.random.default_rng(seed)
    mi, xy = prob.units["miles"].to_numpy(), prob.units[["x", "y"]].to_numpy()[can]
    c = (mi + 0.02) * np.exp(rng.normal(0, 1.0, len(mi)))
    _, low, _, _, _, st = price(g, t, c)
    pick = np.concatenate([rng.choice(np.flatnonzero(st == q), n // 2, replace=False) for q in (0, 2)])
    worst = 0.0
    for k in pick:
        a, b, m = t.src[k : k + 1], t.dst[k : k + 1], t.lmax[k : k + 1]

        def ok(z) -> bool:
            op = prob.open_edges(np.asarray(z, np.int64))
            return bool(pp.trip_distances(prob.indptr, prob.nbr, prob.arc_edge, prob.edge_len, op, a, np.array([0, 1]), b, m, 1)[0] < m[0])

        far = np.hypot(*(xy - prob.node_xy[a[0]]).T) + np.hypot(*(xy - prob.node_xy[b[0]]).T)
        near, cuts = can[far <= m[0] + 1500.0], []
        while True:
            sel = near[:0]
            if cuts:
                r = milp(c[near], constraints=LinearConstraint(np.array(cuts, float), 1, np.inf), integrality=np.ones(len(near)),
                         bounds=Bounds(0, 1), options={"mip_rel_gap": 0})
                sel = near[r.x > 0.5]
            if ok(sel):
                break
            locked, stack = list(sel), [[u for u in near if u not in set(sel)]]
            while stack:  # grow to a maximal set that still leaves the trip locked
                z = stack.pop()
                if z and not ok(locked + z):
                    locked += z
                elif len(z) > 1:
                    stack += [z[len(z) // 2 :], z[: len(z) // 2]]
            cuts.append(~np.isin(near, locked))
        worst = max(worst, abs(c[sel].sum() - low[k]))
    log(f"check: {len(pick)} trips, largest disagreement {worst:.2e}")
    return worst


# ------------------------------------------------------------------------------------------------------- the report
def _removable(prob: Problem, built: np.ndarray) -> np.ndarray:
    """Units that can all be dropped together without losing a single commute or everyday trip (greedy, longest first)."""
    mi = prob.units["miles"].to_numpy()
    sub = []
    for nm in ("commute", "everyday"):  # only trips this package unlocks can be lost
        t = prob.trips[nm]
        k = np.flatnonzero(prob.unlocked(nm, prob.open_edges(built)) & ~prob.unlocked(nm, prob.open_edges(None)))
        cut = np.concatenate([[0], np.flatnonzero(np.diff(t.src[k])) + 1, [len(k)]])
        sub.append((t.src[k][cut[:-1]].astype(np.int64), cut.astype(np.int64), t.dst[k], t.direct[k] * DETOUR_MAX))

    def same(b) -> bool:
        op = prob.open_edges(np.asarray(b, np.int64))
        return all((pp.trip_distances(prob.indptr, prob.nbr, prob.arc_edge, prob.edge_len, op, a, c, d, m, THREADS) < m).all()
                   for a, c, d, m in sub)

    left = np.asarray(built, np.int64)
    gone: list[int] = []
    stack = [list(left[np.argsort(-mi[left])])]
    while stack:  # try to drop whole blocks, split those that matter
        blk = stack.pop()
        b = np.setdiff1d(left, blk)
        if same(b):
            left, gone = b, gone + blk
        elif len(blk) > 1:
            h = len(blk) // 2
            stack += [blk[h:], blk[:h]]
    return np.asarray(gone, np.int64)


def report(menu: str = "plan", *, log=print) -> None:
    """Score packages, baselines and ceilings; write scores_<menu>.csv, streets_<menu>.csv and facts_<menu>.json."""
    import json

    import pandas as pd

    from atx_bike.config import load_config

    pp.N_THREADS = THREADS
    prob = pp.load_problem()
    out = load_config().outputs_dir / "packages" / "opt_mincut"
    res = json.loads((out / f"results_{menu}.json").read_text())["folds"]
    u, mi = prob.units, prob.units["miles"].to_numpy()
    budgets = [int(b) for b in res["0"]]
    orders = R.baseline_orders(prob, menu=menu)
    packs = {("package", b): np.array(res["0"][str(b)]["units"]) for b in budgets}
    if "1" in res:
        packs |= {("package_fold1", int(b)): np.array(r["units"]) for b, r in res["1"].items()}
    packs |= {(k, b): R.take(prob, orders[k], b) for k in ("site_ranking", "city_scenario3", "site_ranking_unweighted") for b in budgets}
    for sd in range(5):
        o = R.baseline_orders(prob, menu=menu, seed=sd)["random"]
        packs |= {(f"random{sd}", b): R.take(prob, o, b) for b in budgets}
    rows, hits = [], {}
    names = ("commute", "everyday", "commute_2022")
    for (k, b), pk in packs.items():
        nm = names if not k.startswith("random") else names[:2]
        s = R.score(prob, pk, trips=nm)
        rows.append({"who": k, "budget_mi": b, **s, "J_fold0": R.objective(s, fold=0), "J_fold1": R.objective(s, fold=1), "J_all": R.objective(s)})
        if k in ("package", "site_ranking", "city_scenario3"):
            op = prob.open_edges(pk)
            hits[k, b] = {q: prob.unlocked(q, op) for q in names[:2]}
        log(f"  {k} {b}: J fold1 {rows[-1]['J_fold1']:.2f}")
    d = pd.DataFrame(rows)
    for f in res:
        d[f"ceiling_fold{f}"] = d["budget_mi"].map({int(b): r["ceiling"] for b, r in res[f].items()})
    d.to_csv(out / f"scores_{menu}.csv", index=False)

    # spread of the fold-1 lead over each baseline: resample start nodes (all trips of a start node move together)
    facts: dict = {"lead": {}, "overlap": {}, "rank": {}, "removable": {}}
    rng = np.random.default_rng(0)
    for k in ("site_ranking", "city_scenario3"):
        for b in budgets:
            tot = np.zeros(1000)
            for q in names[:2]:
                t = prob.trips[q]
                m = t.fold == 1
                _, inv = np.unique(t.src[m], return_inverse=True)
                n = inv.max() + 1
                w = np.bincount(inv, t.w[m], n)
                x = np.bincount(inv, t.w[m] * (hits["package", b][q][m].astype(float) - hits[k, b][q][m]), n)
                c = rng.multinomial(n, np.full(n, 1 / n), size=1000)
                tot += 50.0 * (c @ x) / (c @ w)
            facts["lead"][f"{k}|{b}"] = [float(z) for z in np.percentile(tot, [2.5, 50, 97.5])]

    def shared(a, b):
        s = mi[np.intersect1d(a, b)].sum()
        return [float(s / min(mi[a].sum(), mi[b].sum())), float(s / mi[np.union1d(a, b)].sum())]

    for a, b in zip(budgets[:-1], budgets[1:]):
        facts["overlap"][f"{a}->{b}"] = shared(packs["package", a], packs["package", b])
    rk = u["bike_first_prop_rank"].to_numpy(float)
    for b in budgets:
        a = packs["package", b]
        if ("package_fold1", b) in packs:
            facts["overlap"][f"fold0 vs fold1 @{b}"] = shared(a, packs["package_fold1", b])
        for k in ("package", "site_ranking", "city_scenario3"):
            z = packs[k, b]
            sh = lambda m: float(mi[z[m]].sum() / mi[z].sum())  # noqa: E731
            facts["rank"][f"{k}|{b}"] = {
                "unranked": sh(np.isnan(rk[z])), "top100": sh(rk[z] <= 100), "top200": sh(rk[z] <= 200), "top400": sh(rk[z] <= 400),
                "below800": sh(rk[z] > 800), "in_site_package": shared(z, packs["site_ranking", b])[0], "units": len(z),
                "txdot": float((mi[z] * u["txdot_share"].to_numpy()[z]).sum() / mi[z].sum()), "median_unit_mi": float(np.median(mi[z])),
                "unnamed_mi": float(mi[z[(u["kind"].to_numpy()[z] == "unnamed")]].sum()),
                "districts": (pd.Series(mi[z]).groupby(u["council_district"].to_numpy()[z]).sum()).round(2).to_dict(),
            }
        for k in ("package", "site_ranking"):
            if b in (25, 50, 100):
                z = _removable(prob, packs[k, b])
                facts["removable"][f"{k}|{b}"] = float(mi[z].sum()) if len(z) else 0.0
        log(f"  facts {b} done")
    # how far is a locked trip from working?
    t = open_trips(prob, R.eligible(prob, menu), None)
    ends = np.unique(np.concatenate([t.src, t.dst]))
    g = build_unit_graph(prob, R.eligible(prob, menu), ends)
    need, _, cnt, _, _, _ = price(g, t, mi)
    o = np.argsort(need)
    cw = np.cumsum(t.w[o]) / t.w.sum()
    facts["need_miles_quantiles"] = {q: float(need[o][np.searchsorted(cw, q / 100)]) for q in (10, 25, 50, 75, 90)}
    facts["need_one_unit"] = float(t.w[cnt == 1].sum() / t.w.sum())
    facts["need_over_1_mile"] = float(t.w[need > 1].sum() / t.w.sum())
    (out / f"facts_{menu}.json").write_text(json.dumps(facts, indent=1))

    # streets in each package
    st = []
    for k in ("package", "site_ranking"):
        for b in budgets:
            z = packs[k, b]
            q = u.loc[z].assign(name=u.loc[z, "street"].replace("", None).fillna("(short unnamed links)"))
            q.loc[q["kind"] == "unnamed", "name"] = "(short unnamed links)"
            y = q.groupby("name").agg(miles=("miles", "sum"), units=("miles", "size"), best_rank=("bike_first_prop_rank", "min"),
                                      median_rank=("bike_first_prop_rank", "median"), txdot=("txdot_share", "mean")).reset_index()
            st.append(y.assign(who=k, budget_mi=b))
    pd.concat(st).sort_values(["who", "budget_mi", "miles"], ascending=[True, True, False]).to_csv(out / f"streets_{menu}.csv", index=False)


if __name__ == "__main__":
    import sys

    todo = sys.argv[1:] or ["plan"]  # e.g. "plan", "plan resume", "plan report", "plan check"
    if "check" in todo:
        check()
        sys.exit()
    if "report" not in todo:
        run(todo[0], resume="resume" in todo)
    report(todo[0])
