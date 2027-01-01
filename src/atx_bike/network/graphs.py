"""Fast igraph-based network views for Graphs A (Existing), B (Planned), and C (Ideal).

Uses ``python-igraph`` (C-backed) + ``scipy.spatial.cKDTree`` so city-wide connected components,
detour ratios, accessibility matrices, and weighted betweenness run in seconds on Austin's full graph.
"""

from __future__ import annotations

from dataclasses import dataclass

import geopandas as gpd
import igraph as ig
import numpy as np
import pandas as pd
import shapely
from scipy.spatial import cKDTree

from atx_bike.config import StudyConfig


def calm_edges(edges: pd.DataFrame, lts_col: str, max_lts: int = 2) -> pd.Series:
    """Edges a calm route may use: low-stress ones, plus the few meters between the two halves of an offset corner."""
    return (edges[lts_col] <= max_lts) | edges["is_corner_gap"]


def _edge_ends(edges: gpd.GeoDataFrame, node_id_to_idx: dict[int, int], end: str) -> pd.DataFrame:
    """One row per edge at its ``u`` or ``v`` end: the node, and the compass heading in which the edge leaves it."""
    g = edges.geometry.to_numpy()
    a, b = (0, 1) if end == "u" else (-1, -2)
    p, q = shapely.get_point(g, a), shapely.get_point(g, b)
    out = pd.DataFrame({
        "node": edges[end].map(node_id_to_idx).to_numpy(), "end": end,
        "heading": np.degrees(np.arctan2(shapely.get_y(q) - shapely.get_y(p), shapely.get_x(q) - shapely.get_x(p))) % 360.0,
        "bridge": edges["bridge"].to_numpy(), "tunnel": edges["tunnel"].to_numpy(),
    })
    if "_i" in edges:
        out["_i"] = edges["_i"].to_numpy()
    return out


class MainNetworkTree:
    """Nearest-corner lookup that only offers corners on the connected street network.

    About one trip in ten used to start or end on a scrap of street cut off from everything else (a gated loop, a piece of
    freeway), so no route existed and the trip was dropped. ``query`` returns positions in the full node table.
    """

    def __init__(self, node_xy: np.ndarray, on_network: np.ndarray) -> None:
        self.positions = np.flatnonzero(on_network)
        self.tree = cKDTree(node_xy[self.positions])

    def query(self, xy: np.ndarray, workers: int = -1) -> tuple[np.ndarray, np.ndarray]:
        dist, i = self.tree.query(xy, workers=workers)
        return dist, self.positions[i]


def on_main_network(edges: pd.DataFrame, node_id_to_idx: dict[int, int], n_nodes: int) -> np.ndarray:
    """True for nodes in the largest connected piece of the non-freeway street and trail network."""
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import connected_components

    e = edges.loc[edges["is_traversable_ideal"], ["u", "v"]]
    u = e["u"].map(node_id_to_idx).to_numpy()
    v = e["v"].map(node_id_to_idx).to_numpy()
    _, piece = connected_components(csr_matrix((np.ones(len(u)), (u, v)), shape=(n_nodes, n_nodes)), directed=False)
    return piece == np.bincount(piece).argmax()


@dataclass
class NetworkBundle:
    """Container holding Austin nodes, edges, and fast spatial/graph lookup structures."""

    nodes: gpd.GeoDataFrame
    edges: gpd.GeoDataFrame
    node_id_to_idx: dict[int, int]
    idx_to_node_id: np.ndarray
    node_xy: np.ndarray
    kdtree: MainNetworkTree

    def snap_points(self, gdf: gpd.GeoDataFrame, max_dist_m: float = 500.0) -> tuple[np.ndarray, np.ndarray]:
        """Snap point/polygon centroids (in metric CRS) to the nearest node on the connected street network.

        Returns ``(node_indices, distances_m)`` with ``-1`` where distance exceeds ``max_dist_m``.
        """
        pts = gdf.geometry.centroid
        xy = np.column_stack([pts.x.to_numpy(), pts.y.to_numpy()])
        dists, idxs = self.kdtree.query(xy, workers=-1)
        idxs = np.where(dists <= max_dist_m, idxs, -1)
        return idxs, dists

    def build_igraph(
        self,
        edge_mask: pd.Series | np.ndarray,
        *,
        weight_col: str = "length_m",
        enforce_signalized_arterial_crossings: bool = False,
        crossing_lts_col: str = "lts_existing",
        arterial_lts_threshold: int = 3,
    ) -> ig.Graph:
        """Build an undirected weighted igraph from a boolean mask over ``self.edges``.

        When ``enforce_signalized_arterial_crossings=True``, nobody can cross a street with
        ``crossing_lts_col >= arterial_lts_threshold`` at a corner without a signal. Riders may still turn there or pass
        along their own side: each such corner is split into one node per side of the street. The extra nodes come after
        the ``len(self.nodes)`` real ones. A corner with a bridge or tunnel is left whole, and an offset corner needs a
        signal at one of its two halves.
        """
        sub = self.edges.loc[edge_mask].copy()
        u_idx = sub["u"].map(self.node_id_to_idx).to_numpy()
        v_idx = sub["v"].map(self.node_id_to_idx).to_numpy()
        n_nodes = len(self.nodes)
        if enforce_signalized_arterial_crossings:
            u_idx, v_idx, n_nodes = self._split_unsignalized_corners(sub, u_idx, v_idx, crossing_lts_col, arterial_lts_threshold)
        valid = (~np.isnan(u_idx)) & (~np.isnan(v_idx))
        u_idx = u_idx[valid].astype(np.int64)
        v_idx = v_idx[valid].astype(np.int64)
        weights = sub[weight_col].to_numpy()[valid].astype(np.float64)
        edge_ids = sub["edge_id"].to_numpy()[valid].astype(np.int64)

        g = ig.Graph(n=n_nodes, edges=list(zip(u_idx.tolist(), v_idx.tolist())), directed=False)
        g.es["weight"] = weights.tolist()
        g.es["edge_id"] = edge_ids.tolist()
        return g

    def _split_unsignalized_corners(self, sub, u_idx, v_idx, lts_col: str, threshold: int):
        """Give each side of a busy street its own node at corners without a signal. Returns new ends and the node count.

        Ends of short corner pieces that may not be used come back as NaN.
        """
        busy = self.edges[self.edges[lts_col] >= threshold]
        signal = self.nodes["is_signalized"].to_numpy()
        # Offset corners: a signal at either half serves both. Without one, the piece between them is just busy street.
        gap = busy["is_corner_gap"].to_numpy()
        gu, gv = (busy[k].map(self.node_id_to_idx).to_numpy() for k in ("u", "v"))
        served = gap & (signal[gu] | signal[gv])
        closed = sub["edge_id"].isin(busy.loc[gap & ~served, "edge_id"]).to_numpy()
        u_idx, v_idx = np.where(closed, np.nan, u_idx), np.where(closed, np.nan, v_idx)
        sub = sub.assign(_i=np.arange(len(sub)))[~closed]
        b = pd.concat([_edge_ends(busy, self.node_id_to_idx, "u"), _edge_ends(busy, self.node_id_to_idx, "v")])
        c = pd.concat([_edge_ends(sub, self.node_id_to_idx, "u"), _edge_ends(sub, self.node_id_to_idx, "v")])
        level = c["bridge"].isna() & c["tunnel"].isna()
        whole = set(np.flatnonzero(signal)) | set(gu[served]) | set(gv[served]) | set(c.loc[~level, "node"])
        arms = {n: np.sort(g.to_numpy()) for n, g in b.groupby("node")["heading"] if len(g) >= 2 and n not in whole}
        c = c[c["node"].isin(arms.keys())]
        # which gap between two arms of the busy street each calm edge leaves through
        c["side"] = [int(np.searchsorted(arms[n], h)) % len(arms[n]) for n, h in zip(c["node"], c["heading"])]
        first = c.groupby("node")["side"].transform("min")
        extra = c[c["side"] != first]
        key = pd.MultiIndex.from_frame(extra[["node", "side"]])
        code, uniq = pd.factorize(key)
        u_new, v_new = u_idx.astype(np.float64), v_idx.astype(np.float64)
        at_u = (extra["end"] == "u").to_numpy()
        i = extra["_i"].to_numpy()
        u_new[i[at_u]] = len(self.nodes) + code[at_u]
        v_new[i[~at_u]] = len(self.nodes) + code[~at_u]
        return u_new, v_new, len(self.nodes) + len(uniq)

    def graph_a_existing_low_stress(
        self, max_lts: int = 2, *, enforce_crossings: bool = False
    ) -> ig.Graph:
        """Graph A: Today's low-stress bike network (LTS <= max_lts)."""
        return self.build_igraph(
            calm_edges(self.edges, "lts_existing", max_lts),
            enforce_signalized_arterial_crossings=enforce_crossings,
            crossing_lts_col="lts_existing",
        )

    def graph_b_planned_low_stress(
        self, max_lts: int = 2, *, enforce_crossings: bool = False
    ) -> ig.Graph:
        """Graph B: Planned Austin low-stress network (Existing + Planned AAA + Urban Trails)."""
        return self.build_igraph(
            calm_edges(self.edges, "lts_planned", max_lts),
            enforce_signalized_arterial_crossings=enforce_crossings,
            crossing_lts_col="lts_planned",
        )

    def graph_c_ideal(self) -> ig.Graph:
        """Graph C: Unconstrained traversable street/trail network (all non-freeway links)."""
        return self.build_igraph(self.edges["is_traversable_ideal"])

    def build_csr_matrix(
        self,
        edge_mask: pd.Series | np.ndarray,
        *,
        weight_col: str = "length_m",
    ):
        """Build an exact undirected scipy CSR adjacency matrix (minimum weight on parallel edges)
        plus a dict mapping ``(min(u,v), max(u,v)) -> edge_id`` for blazing-fast bounded Dijkstra."""
        from scipy.sparse import csr_matrix

        sub = self.edges.loc[edge_mask, ["u", "v", weight_col, "edge_id"]].copy()
        u = sub["u"].map(self.node_id_to_idx).to_numpy()
        v = sub["v"].map(self.node_id_to_idx).to_numpy()
        valid = (~np.isnan(u)) & (~np.isnan(v)) & (u != v)
        u = u[valid].astype(np.int64)
        v = v[valid].astype(np.int64)
        w = sub[weight_col].to_numpy(dtype=np.float64)[valid]
        eids = sub["edge_id"].to_numpy(dtype=np.int64)[valid]

        # Canonical undirected endpoints; keep shortest parallel edge so CSR never sums weights
        a = np.minimum(u, v)
        b = np.maximum(u, v)
        df = pd.DataFrame({"a": a, "b": b, "w": w, "eid": eids})
        df = df.sort_values("w").drop_duplicates(subset=["a", "b"], keep="first")

        n = len(self.nodes)
        rows = np.concatenate([df["a"].to_numpy(), df["b"].to_numpy()])
        cols = np.concatenate([df["b"].to_numpy(), df["a"].to_numpy()])
        vals = np.concatenate([df["w"].to_numpy(), df["w"].to_numpy()])
        mat = csr_matrix((vals, (rows, cols)), shape=(n, n))
        pair_to_eid = dict(zip(zip(df["a"].tolist(), df["b"].tolist()), df["eid"].tolist()))
        return mat, pair_to_eid


def load_network_bundle(cfg: StudyConfig) -> NetworkBundle:
    """Load processed Austin nodes and edges into a NetworkBundle ready for routing & island analysis."""
    nodes = gpd.read_parquet(cfg.processed_dir / "austin_network_nodes.parquet").reset_index(drop=True)
    edges = gpd.read_parquet(cfg.processed_dir / "austin_network_edges.parquet").reset_index(drop=True)

    node_ids = nodes["node_id"].to_numpy()
    node_id_to_idx = {int(nid): i for i, nid in enumerate(node_ids)}
    node_xy = np.column_stack([nodes.geometry.x.to_numpy(), nodes.geometry.y.to_numpy()])
    kdtree = MainNetworkTree(node_xy, on_main_network(edges, node_id_to_idx, len(nodes)))

    return NetworkBundle(
        nodes=nodes,
        edges=edges,
        node_id_to_idx=node_id_to_idx,
        idx_to_node_id=node_ids,
        node_xy=node_xy,
        kdtree=kdtree,
    )
