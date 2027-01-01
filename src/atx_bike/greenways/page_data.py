"""Map data for the greenways page: each chosen route as SVG lines, with its new links, crossings and facts.

Reuses the frame of the $40M page: map units of 10 m from the north-west corner of the city's bounding box.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import shapely

from atx_bike.greenways import network as gn


def frame():
    from atx_bike.config import load_config
    from atx_bike.spatial import load_austin_boundary
    x0, _, _, y1 = load_austin_boundary(load_config()).to_crs("EPSG:32614").geometry.iloc[0].bounds
    return x0, y1


def svg(gs, x0, y1, tol=3.0, unit=1.0) -> str:
    """Lines as SVG path data in whole steps of ``unit`` metres."""
    if not len(gs):
        return ""
    g = shapely.line_merge(shapely.union_all(gs))
    out = []
    for p in getattr(g, "geoms", [g]):
        a = shapely.get_coordinates(p.simplify(tol))
        a = (np.column_stack([a[:, 0] - x0, y1 - a[:, 1]]) / unit).round().astype(int)
        d = np.diff(a, axis=0)
        d = d[d.any(axis=1)]
        if len(d):
            out.append(f"M{a[0][0]} {a[0][1]}l" + " ".join(f"{i} {j}" for i, j in d).replace(" -", "-"))
    return "".join(out)


def route_row(net, r, at, mark=0.5) -> dict:
    """One route: q quiet street to treat, n new links, e already there, x crossings to build, o middle and size.
    ``mark``: how far along the route its number sits."""
    p, x0, y1 = net.piece, *at
    g, kind = p.geometry.to_numpy(), p["kind"].to_numpy()
    pc = np.unique(r["pieces"])
    todo = p["price"].to_numpy()[pc] > 0
    b = shapely.total_bounds(g[pc])
    X = net.cross.iloc[r["crosses"]]
    mid = shapely.get_coordinates(shapely.line_interpolate_point(g[pc[kind[pc] == gn.LINK]], 0.5, normalized=True))
    unit = lambda x, y: [round(float(x - x0) / 10, 1), round(float(y1 - y) / 10, 1)]
    L = p["len"].to_numpy()[r["pieces"]]
    half = np.asarray(r["pieces"])[min(np.searchsorted(np.cumsum(L), L.sum() * mark), len(L) - 1)]
    m = shapely.get_coordinates(shapely.line_interpolate_point(g[half], 0.5, normalized=True))[0]
    return {"q": svg(g[pc[(kind[pc] == gn.QUIET) & todo]], x0, y1), "n": svg(g[pc[kind[pc] == gn.LINK]], x0, y1, 1.0),
            "e": svg(g[pc[np.isin(kind[pc], [gn.PATH, gn.LANE]) | ((kind[pc] == gn.QUIET) & ~todo)]], x0, y1), "j": svg(g[pc[kind[pc] == gn.BUSY]], x0, y1),
            "x": [unit(a, c) for a, c in zip(X["x"], X["y"])], "l": [unit(*c) for c in mid],
            "b": unit(*m), "o": [round(((b[0] + b[2]) / 2 - x0) / 10), round((y1 - (b[1] + b[3]) / 2) / 10), round(max(b[2] - b[0], b[3] - b[1]) / 10)]}


def calm_today(net, at) -> str:
    """Paths and finished or funded lanes: the calm network the greenways plug into."""
    p = net.piece
    m = p["austin"] & (p["kind"].isin([gn.PATH, gn.LANE]) | ((p["kind"] == gn.QUIET) & (p["price"] == 0) & (p["now"] <= 0.86 * p["len"] * p["hill"])))
    g = shapely.line_merge(shapely.union_all(p.geometry[m].to_numpy()))
    return svg([q for q in g.geoms if q.length > 400], *at, tol=12.0, unit=10.0)


def write(net, rows: list[dict], base: Path, out: Path):
    """``base``: data.js of the $40M page, for the city outline, lake and freeways."""
    src = base.read_text()
    D = json.loads(src[src.index("{"):src.rindex("}") + 1])
    at = frame()
    D = {k: D[k] for k in ("w", "h", "city", "lake", "fw", "at")} | {"calm": calm_today(net, at), "list": rows}
    out.write_text("const D=" + json.dumps(D, separators=(",", ":")).replace('},{"', '},\n{"') + ";\n")
    return D
