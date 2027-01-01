"""Small, fast shortest-path kernels (numba) for judging many build packages on the same street network.

The network never changes between packages; only which edges a calm rider may use does. So the graph is
stored once as a CSR structure and every call passes a per-edge ``open`` flag.
"""

from __future__ import annotations

import numpy as np
from numba import njit, prange


@njit(cache=True, inline="always")
def _push(hd, hn, size, d, n):
    i = size
    while i > 0:
        p = (i - 1) >> 1
        if hd[p] <= d:
            break
        hd[i] = hd[p]
        hn[i] = hn[p]
        i = p
    hd[i] = d
    hn[i] = n
    return size + 1


@njit(cache=True, inline="always")
def _pop(hd, hn, size):
    d0, n0 = hd[0], hn[0]
    size -= 1
    d, n = hd[size], hn[size]
    i = 0
    while True:
        c = 2 * i + 1
        if c >= size:
            break
        if c + 1 < size and hd[c + 1] < hd[c]:
            c += 1
        if hd[c] >= d:
            break
        hd[i] = hd[c]
        hn[i] = hn[c]
        i = c
    hd[i] = d
    hn[i] = n
    return d0, n0, size


@njit(cache=True, parallel=True)
def trip_distances(indptr, nbr, arc_edge, edge_cost, edge_open, src_nodes, src_ptr, dst, dmax, n_threads):
    """Shortest open-network distance for every trip (``inf`` when longer than that trip's ``dmax``).

    Trips are grouped by source: trips ``src_ptr[s]:src_ptr[s+1]`` start at ``src_nodes[s]``.
    """
    n_nodes = len(indptr) - 1
    n_src = len(src_nodes)
    out = np.full(len(dst), np.inf)
    for t in prange(n_threads):
        dist = np.full(n_nodes, np.inf)
        touched = np.empty(n_nodes, dtype=np.int64)
        cap = 4 * n_nodes
        hd = np.empty(cap, dtype=np.float64)
        hn = np.empty(cap, dtype=np.int64)
        want = np.zeros(n_nodes, dtype=np.int32)
        for s in range(t, n_src, n_threads):
            a, b = src_ptr[s], src_ptr[s + 1]
            lim = 0.0
            left = 0
            for k in range(a, b):
                if dmax[k] > lim:
                    lim = dmax[k]
                if want[dst[k]] == 0:
                    left += 1
                want[dst[k]] += 1
            root = src_nodes[s]
            nt = 0
            dist[root] = 0.0
            touched[0] = root
            nt = 1
            size = _push(hd, hn, 0, 0.0, root)
            while size > 0 and left > 0:
                d, u, size = _pop(hd, hn, size)
                if d > dist[u]:
                    continue
                if want[u] > 0:
                    left -= 1
                    want[u] = -want[u]
                for q in range(indptr[u], indptr[u + 1]):
                    e = arc_edge[q]
                    if not edge_open[e]:
                        continue
                    v = nbr[q]
                    nd = d + edge_cost[e]
                    if nd <= lim and nd < dist[v]:
                        if dist[v] == np.inf:
                            touched[nt] = v
                            nt += 1
                        dist[v] = nd
                        if size < cap:
                            size = _push(hd, hn, size, nd, v)
            for k in range(a, b):
                dd = dist[dst[k]]
                if want[dst[k]] <= 0 and dd <= dmax[k]:
                    out[k] = dd
            for k in range(a, b):
                want[dst[k]] = 0
            for j in range(nt):
                dist[touched[j]] = np.inf
    return out
