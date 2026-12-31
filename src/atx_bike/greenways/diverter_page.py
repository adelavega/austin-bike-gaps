"""Data files for the South 5th page: streets, plans, curb-level ground map, aerial tiles and the traffic model.

The page is turned so South 5th runs straight up the screen. Units are feet from Mary Street.
Run in parts: python -m atx_bike.greenways.diverter_page page|trim|ground|streets|aerial|plans|model
"page" copies the hand-written files from south_5th_page/ next to the data.
"""
import json
import shutil
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from shapely.affinity import affine_transform
from shapely.geometry import LineString, box
from shapely.geometry.polygon import orient

from atx_bike.greenways.diverter_model import Model
from atx_bike.greenways.diverter_net import FT, S5
from atx_bike.greenways.diverter_plans import Plans

OUT = Path("data/outputs/greenways/south_5th")
TURN = 27.0  # degrees; the grid here leans this far east of north
TILE = 800


class Frame:
    """Turns State Plane feet into page feet: x to the right, y down the page (roughly south)."""

    def __init__(self, P, o=None, turn=TURN):
        self.o = np.array(P.m.pts[P.node("5", "West Mary Street")[0]] if o is None else o)
        c, s = np.cos(np.radians(turn)), np.sin(np.radians(turn))
        self.R = np.array([[c, -s], [-s, -c]])
        a, b, d, e = self.R.ravel()
        self.M = [a, b, d, e, -(self.R @ self.o)[0], -(self.R @ self.o)[1]]

    def geom(self, g):
        return affine_transform(g, self.M)

    def xy(self, p):
        return self.R @ (np.asarray(p)[:2] - self.o)


def ints(c, k=1):
    """Coordinates as whole numbers, first point then steps."""
    q = np.round(np.asarray(c)[:, :2] * k).astype(int)
    keep = np.r_[True, np.any(np.diff(q, axis=0) != 0, axis=1)]
    q = q[keep]
    return np.r_[q[:1], np.diff(q, axis=0)].ravel().tolist()


def rows(path, items):
    """A JSON list with one record on each line."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[\n" + ",\n".join(json.dumps(i, separators=(",", ":"), default=lambda x: x.item()) for i in items) + "\n]\n")
    print(path.name, f"{path.stat().st_size / 1e6:.2f} MB", len(items))


def window(P, F):
    """Part of the page drawn in full detail."""
    r = F.geom(P.line).bounds
    return box(-1500, r[1] - 250, 2300, r[3] + 250)


def ground(P, F, w=None, folder=S5, out_dir=OUT):
    """Buildings, pavement, trees and house numbers inside the window w, cut into tiles."""
    w = window(P, F) if w is None else w
    g = gpd.read_parquet(folder / "PLANNINGCADASTRE_impervious_cover_2025_0.parquet")[["FEATURE", "geometry"]].to_crs(FT)
    kind = {"Paved Road": "r", "Bridge": "r", "Structure": "b", "Sidewalk": "s", "Trail": "s", "Paved Driveway": "d", "Unpaved Driveway": "d", "Pavement": "p", "Paved Parking": "p", "Unpaved Parking": "p", "Paved Alley": "p", "Unpaved Alley": "p", "Recreation Court/Ball Field": "p", "Median > 10 Feet": "m", "In Ground Pool": "w", "Above Ground Pool": "w"}
    g["k"] = g.FEATURE.map(kind)
    g = g[g.k.notna()].copy()
    g["geometry"] = [F.geom(x) for x in shapely.make_valid(g.geometry.values)]
    g = g[g.intersects(w)].explode(index_parts=False)
    g = g[g.geom_type == "Polygon"]
    small = g.k.isin(["b", "s", "d", "m", "w"]) & (g.area < 40)
    g = g[~small]
    g["geometry"] = g.geometry.simplify(0.6)
    old = gpd.read_parquet(folder / "tree_canopy_2022_0.parquet")[["geometry"]].to_crs(FT)
    old = gpd.GeoSeries([F.geom(x) for x in shapely.make_valid(old.geometry.values)]).clip(w).explode(index_parts=False)
    old = old[(old.geom_type == "Polygon") & (old.area > 150)].simplify(3)
    ad = gpd.read_parquet(folder / "LOCATION_address_points_0.parquet").to_crs(FT)
    ad["geometry"] = [F.geom(x) for x in ad.geometry]
    ad = ad[ad.within(w)]
    num = next(c for c in ("ADDRESS", "ADDRESS_NUMBER", "HOUSE_NUMBER", "ADDRESS_NUM") if c in ad.columns)
    x0, y0, x1, y1 = w.bounds
    tiles = []
    ix = g.sindex
    for ty in np.arange(np.floor(y0 / TILE), np.ceil(y1 / TILE)):
        for tx in np.arange(np.floor(x0 / TILE), np.ceil(x1 / TILE)):
            b = box(tx * TILE, ty * TILE, (tx + 1) * TILE, (ty + 1) * TILE)
            grown = b.buffer(1, join_style=2)
            rec = {"x": int(tx), "y": int(ty)}
            q = g.iloc[ix.query(grown, predicate="intersects")]
            for k, h in q.groupby("k"):
                part = shapely.intersection(h.geometry.values, grown) if k in "rps" else h.geometry[h.geometry.representative_point().within(b)].values
                out = []
                for p in shapely.get_parts(part):
                    if p.geom_type == "Polygon" and p.area > 5:
                        p = orient(p)
                        out += [ints(p.exterior.coords)] + [ints(i.coords) for i in p.interiors if i.length > 25]
                if out:
                    rec[k] = out
            a = ad[ad.within(b)]
            if len(a):
                rec["n"] = [[int(p.x), int(p.y), str(v).split()[0].split(".")[0]] for p, v in zip(a.geometry, a[num])]
            t = [p for p in shapely.get_parts(shapely.intersection(old[old.intersects(grown)].values, grown)) if p.geom_type == "Polygon"]
            if t:
                rec["t"] = [ints(p.exterior.coords) for p in t]
            if len(rec) > 2:
                tiles.append(rec)
    rows(out_dir / "ground.json", tiles)
    return g


def curbs(P, F, roads, blocks, step=15, w=None, most=40):
    """Left and right curb along blocks, seen looking down the page, from the City's pavement outline."""
    s = P.m.s
    road = shapely.union_all(roads[roads.intersects(window(P, F) if w is None else w)].values)
    shapely.prepare(road)
    edge = road.boundary
    out = {}
    for b in blocks:
        q = s[s.block == b].sort_values("half")
        line = shapely.line_merge(shapely.union_all([F.geom(x) for x in q.geometry.values]))
        if line.geom_type != "LineString":
            continue
        if line.coords[0][1] > line.coords[-1][1]:
            line = line.reverse()
        rec, last = [], None
        for d in np.arange(0, line.length + step, step):
            d = min(d, line.length)
            p, a, z = (np.array(line.interpolate(v).coords[0]) for v in (d, max(d - 4, 0), min(d + 4, line.length)))
            u = (z - a) / np.hypot(*(z - a))
            n = np.array([u[1], -u[0]])
            hit = []
            for side in (-1, 1):
                ray = LineString([p, p + side * n * 40]).intersection(edge)
                ds = [np.hypot(*(np.array(c) - p)) for x in shapely.get_parts(ray) for c in x.coords]
                hit.append(side * min(ds) if ds else np.nan)
            wide = hit[1] - hit[0]
            ok = np.isfinite(wide) and 16 < wide < most
            rec.append((d, *p, *n, *(hit if ok else (np.nan, np.nan))))
        r = pd.DataFrame(rec, columns=["d", "x", "y", "nx", "ny", "l", "r"])
        ends = r.l.notna()
        if ends.sum() < 2:
            continue
        r["gap"] = ~ends
        r[["l", "r"]] = r[["l", "r"]].interpolate(limit_direction="both").rolling(3, center=True, min_periods=1).median()
        out[int(b)] = [[round(float(v), 1) for v in (k.x + k.nx * k.l, k.y + k.ny * k.l, k.x + k.nx * k.r, k.y + k.ny * k.r)] + [int(k.gap)] for k in r.itertuples()]
    return out


def streets(P, F, roads):
    """Every block in the model: shape, name, class, and curbs where the plans change something."""
    from atx_bike.greenways.diverter_options import OPTIONS
    from atx_bike.greenways.diverter_search import near_mask, side_masks

    m = P.m
    s = m.s
    near, _ = near_mask(P)
    loc, _ = side_masks(P)
    names = sorted(set(s.name) - {""})
    show = set(s.block[P.route]) | {i[1] for v in OPTIONS.values() for i in v if i[0] in ("block", "enter")}
    cb = curbs(P, F, roads, sorted(show))
    units = np.round(m.z.units.values).astype(int)
    y = s.geometry.interpolate(0.5, normalized=True).y.values
    north_of = {i for i in P.route if y[i] > P.y("5", "Cumberland Road") and s.name[i] in ("South 5th Street", "Dawson Road")}
    boul = {i for i in np.flatnonzero(s.name == "Bouldin Avenue") if y[i] > P.y("B", "West Annie Street")}
    line = shapely.line_merge(P.line)
    line = line if line.coords[0][1] > line.coords[-1][1] else line.reverse()  # from Barton Springs to Banister
    out = []
    for i, r in enumerate(s.itertuples()):
        g = F.geom(r.geometry).simplify(1.5)
        k = 4 if m.rank[i] >= 4 else (0 if i in set(P.route) else (1 if near[i] else (2 if loc[i] else 3)))
        north = i in north_of
        rec = {"n": r.name, "b": int(r.block), "h": int(r.half), "k": k, "g": int(r.gate != ""), "ow": int(r.ow), "u": int(units[i]), "m": round(r.m, 1), "o": 1 if north else (2 if i in boul else (3 if k == 0 else 0)), "p": ints(g.coords)}
        if k == 0:  # how far along the route it starts and ends, in feet
            rec["r"] = sorted(int(line.project(shapely.Point(c))) for c in (r.geometry.coords[0], r.geometry.coords[-1]))
        if int(r.block) in cb and r.half != 2:
            rec["c"] = cb[int(r.block)]
        out.append(rec)
    rows(OUT / "streets.json", out)


def plans(P, F):
    from atx_bike.greenways.diverter_options import OPTIONS

    s = P.m.s
    recs = []
    for c in ("2015", "recent"):
        o = json.loads((S5 / f"options_{c}.json").read_text())
        for k, a in o.items():
            stat = {q: a[q] for q in ("north_mean", "north_max", "south_mean", "south_max", "route_mean", "all1500", "under1000", "under1500", "bouldin", "first", "local0", "local_miles", "over", "sec_p50", "sec_p90", "sec_max", "homes_60s", "homes_120s", "homes")}
            stat = {q: (np.round(v, 3).tolist() if isinstance(v, list) else round(float(v), 3)) for q, v in stat.items()}
            stat["sections"] = [[v[0], v[1], v[2], v[3]] for v in a["sections"].values()]
            stat["up"] = a["local_up"]
            stat["coll"] = [x for x in a["coll_up"] if x[2] - x[1] > 100]
            recs.append({"case": c, "plan": k, "v": a["volumes"], "add": [round(float(x), 1) for x in a["added"]], "stat": stat})
    sites = {}
    for k, items in OPTIONS.items():
        ft, fs, _ = P.build(items)
        cuts = [int(i[1]) for i in items if i[0] == "block"]
        one = sorted({int(x) for x in np.flatnonzero(fs) ^ 1})
        E, T = P.m.T["E"], P.m.T["F"]
        bans = [[int(a), int(b)] for a, b in zip(E[ft], T[ft])] if any(i[0] == "ban" for i in items) else []
        enter = []  # half closures: the half block, and direction, that cars may not turn into
        for i in items:
            if i[0] == "enter":
                n = P.upstream(i[1], i[2])
                j = next(q for q in np.flatnonzero(s.block == i[1]) if n in (s.a[q], s.b[q]))
                enter.append(int(2 * j + (s.a[j] != n)))
        spots = [np.round(F.xy(p)).astype(int).tolist() for kind, p, i in P.build(items)[2] if kind == "ban"]
        sites[k] = {"cut": cuts, "one": one, "ban": bans, "spots": spots, "enter": enter}
    rows(OUT / "plans.json", [{"plans": sites, "homes": [int(x) for x in P.m.homes]}] + recs)


def model(P):
    m = P.m
    T = m.T
    head = {"par": m.par, "draws": m.draws, "slow": np.round(m.slow, 7).tolist(), "gates": int(m.ng)}
    recs = [head, {"t": np.round(T["t"][::2], 5).tolist()}, {"big": m.big[::2].astype(int).tolist(), "rank": m.rank.tolist()}]
    recs += [{"E": T["E"].tolist()}, {"F": T["F"].tolist()}, {"C": np.round(T["C"], 3).tolist()}, {"S": T["sigturn"].astype(int).tolist()}]
    recs += [{"src": m.src.ravel().tolist()}, {"dst": m.dst.ravel().tolist()}, {"zone": m.zone_seg.tolist()}]
    recs += [{"noise": np.round(z, 6).tolist()} for z in m.seg_noise]
    rows(OUT / "model.json", recs)
    for c, n in (("2015", "2015"), ("recent", "2023")):
        od = np.load(S5 / f"od_page_{c}.npy")
        out = []
        for i in range(len(od)):
            j = np.flatnonzero(od[i])
            out.append([np.diff(np.r_[0, j]).tolist(), np.round(od[i][j] * 100).astype(int).tolist()])
        rows(OUT / f"trips-{n}.json", out)


def trim(case):
    """Drop trip pairs of less than one car every 20 days so the page can carry the whole table."""
    od = np.load(S5 / f"od10_{case}.npy").astype(float)
    np.fill_diagonal(od, 0)
    k = np.where(od >= 0.05, od, 0)
    k = np.round(k * od.sum() / k.sum(), 2)
    np.save(S5 / f"od_page_{case}.npy", k)
    print(case, "pairs", (k > 0).sum(), "trips", od.sum().round(), k.sum().round())


def aerial(P, F, size=1024):
    """The 2022 aerial photo, turned to match the page, in square tiles one foot per pixel."""
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    src = Path(sys.argv[2])
    x0, y1, px = np.load(src / "ortho_geo.npy")
    im = Image.open(src / "ortho.jpg")
    w = window(P, F).bounds
    inv = np.linalg.inv(F.R)
    (OUT / "photo").mkdir(parents=True, exist_ok=True)
    listed = []
    for ty in range(int(np.floor(w[1] / size)), int(np.ceil(w[3] / size))):
        for tx in range(int(np.floor(-1100 / size)), int(np.ceil(1900 / size))):
            c = np.array([tx * size, ty * size], float)
            o = inv @ c + F.o
            a = [inv[0, 0] / px, inv[0, 1] / px, (o[0] - x0) / px, -inv[1, 0] / px, -inv[1, 1] / px, (y1 - o[1]) / px]
            t = im.transform((size, size), Image.AFFINE, a, resample=Image.BICUBIC)
            if np.asarray(t.resize((32, 32))).mean() < 3:
                continue
            t.save(OUT / "photo" / f"{tx}_{ty}.jpg", quality=72, optimize=True, progressive=True)
            listed.append([tx, ty])
    print("photo tiles", len(listed), sum(f.stat().st_size for f in (OUT / "photo").glob("*.jpg")) / 1e6, "MB")
    (OUT / "photo.json").write_text(json.dumps(listed))


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "page":
        shutil.copytree(Path(__file__).parent / "south_5th_page", OUT, dirs_exist_ok=True)
        sys.exit()
    if what == "trim":
        trim("2015"), trim("recent")
        sys.exit()
    P = Plans(Model(draws=10))
    F = Frame(P)
    print("route bounds", [round(v) for v in F.geom(P.line).bounds])
    if what == "ground":
        g = ground(P, F)
        streets(P, F, g[g.k == "r"].geometry)
    elif what == "streets":  # only the street file, when the plans touch new blocks
        g = gpd.read_parquet(S5 / "PLANNINGCADASTRE_impervious_cover_2025_0.parquet")[["FEATURE", "geometry"]]
        g = g[g.FEATURE.isin(["Paved Road", "Bridge"])].to_crs(FT)
        streets(P, F, gpd.GeoSeries([F.geom(x) for x in shapely.make_valid(g.geometry.values)]))
    elif what == "aerial":
        aerial(P, F)
    elif what == "plans":
        plans(P, F)
    elif what == "model":
        model(P)
